// Pure helpers for the Catch up cards: looked-at bookkeeping, card text, highlight segments and the history cache.
import type { Exchange, SessionStatus } from "../net/hubClient";
import type { Range, Summary } from "./model";

/** Unix seconds the user last looked at each session (in memory for the run). */
export type LookedAt = Record<string, number>;

/**
 * A session first seen this run counts as looked at up to its current activity, so nothing is NEW at launch until
 * something actually changes. Sessions already seen keep their time. Returns `looked` itself when nothing was added.
 */
export function seedLooked(looked: LookedAt, items: Summary[]): LookedAt {
  let out = looked;
  for (const s of items) {
    if (s.sid in out) continue;
    if (out === looked) out = { ...looked };
    out[s.sid] = s.activity;
  }
  return out;
}

/** Looked at up to `at` (only ever moves forward). Returns `looked` itself when nothing changes. */
export function markLooked(looked: LookedAt, sid: string, at: number): LookedAt {
  return (looked[sid] ?? -Infinity) >= at ? looked : { ...looked, [sid]: at };
}

/** Where the session is, from its slot index (-1 when it isn't on the layout). */
export function whereText(slot: number): string {
  return slot >= 0 ? `open · slot ${slot + 1}` : "minimized";
}

/** Time since the last activity (both Unix seconds); "" before any activity. */
export function agoText(now: number, at: number): string {
  if (!at) return "";
  const min = (now - at) / 60;
  if (min < 1) return "just now";
  if (min < 60) return `${Math.round(min)} min ago`;
  if (min < 1440) return `${Math.round(min / 60)} h ago`;
  return `${Math.round(min / 1440)} d ago`;
}

export type PillKind = "waiting" | "working" | "idle" | "ended";

export function pillOf(s: SessionStatus | undefined): { kind: PillKind; label: string } {
  if (s?.ended) return { kind: "ended", label: "Ended" };
  switch (s?.state) {
    case "your_turn":
    case "permission":
      return { kind: "waiting", label: "Needs you" };
    case "working":
    case "starting":
      return { kind: "working", label: "Working" };
    default:
      return { kind: "idle", label: "Idle" };
  }
}

export function headerText(sessions: number, needYou: number, changed: number, outside = 0): string {
  const base = `${sessions} ${sessions === 1 ? "session" : "sessions"} · ${needYou} ${needYou === 1 ? "needs" : "need"} you · ${changed} changed since you last looked`;
  return outside > 0 ? `${base} · ${outside} running outside Gyrus` : base;
}

export type Segment = { t: string; m: boolean };

/** Split text at the (sorted, non-overlapping) match ranges, for <mark>. */
export function segments(text: string, ranges: Range[]): Segment[] {
  const out: Segment[] = [];
  let at = 0;
  for (const [s0, e0] of ranges) {
    const s = Math.min(Math.max(s0, at), text.length);
    const e = Math.min(e0, text.length);
    if (e <= s) continue;
    if (s > at) out.push({ t: text.slice(at, s), m: false });
    out.push({ t: text.slice(s, e), m: true });
    at = e;
  }
  if (at < text.length) out.push({ t: text.slice(at), m: false });
  return out;
}

export function firstLine(text: string): string {
  return text.split("\n").map((l) => l.trim()).find((l) => l) ?? "";
}

/**
 * Identity of a session's transcript as far as History shows it: its cached history is good until this changes.
 * Not `activity`: a status change bumps that without touching the transcript, and refetching on every one made
 * filtered cards blink out.
 */
export function summaryVersion(s: Summary | undefined): string {
  return s ? `${s.count}|${s.at}|${s.question}|${s.answer}` : "";
}

/** The cards area's text when no card shows. */
export function emptyText(sessions: number, filter: string, searching: boolean): string {
  if (!sessions) return "No sessions yet";
  return searching ? "Searching…" : `Nothing matches “${filter}”`;
}

export type HistoryEntry = { state: "loading" } | { state: "ready"; exchanges: Exchange[] } | { state: "failed" };
/** What a card can show of a session's history: the newest ready list (perhaps an older version's), and whether
 * this version is still to come (not asked for yet, or loading) or failed. */
export type HistoryView = { exchanges: Exchange[] | undefined; pending: boolean; failed: boolean };
type Slot = { sid: string; version: string; entry: HistoryEntry; priority: boolean; stale?: Exchange[] };

/**
 * Per-session history, fetched on demand and kept until the session's summary version changes.
 * One request is in flight at a time: the hub reads transcripts one message at a time per connection, so 20 at
 * once would hold up keystrokes behind them. A priority get (an expanded card) jumps the queue.
 * A reply that doesn't come within `timeoutMs` of being asked for (the hub went away) marks the entry failed, so
 * the overlay never hangs on it; the next get tries again.
 */
export class HistoryCache {
  private entries = new Map<string, Slot>();
  private queue: Slot[] = [];
  private busy = false;
  private inFlight: { sid: string; abandon: () => void } | null = null;
  private listeners = new Set<() => void>();
  private fetch: (sid: string) => Promise<Exchange[]>;
  private timeoutMs: number;

  constructor(fetch: (sid: string) => Promise<Exchange[]>, timeoutMs: number) {
    this.fetch = fetch;
    this.timeoutMs = timeoutMs;
  }

  /** The entry for this version, if any, without fetching. */
  peek(sid: string, version: string): HistoryEntry | undefined {
    const e = this.entries.get(sid);
    return e && e.version === version ? e.entry : undefined;
  }

  /** Stale-while-revalidate: the last ready history keeps showing while a newer version loads (or fails). */
  view(sid: string, version: string): HistoryView {
    const e = this.entries.get(sid);
    if (!e) return { exchanges: undefined, pending: true, failed: false };
    const ready = e.entry.state === "ready" ? e.entry.exchanges : e.stale;
    const current = e.version === version;
    return { exchanges: ready, pending: !current || e.entry.state === "loading", failed: current && e.entry.state === "failed" };
  }

  /** The entry for this version, fetching it when missing, stale or failed. */
  get(sid: string, version: string, priority = false): HistoryEntry {
    const cur = this.entries.get(sid);
    if (cur && cur.version === version && cur.entry.state !== "failed") {
      const at = this.queue.indexOf(cur);
      if (priority) cur.priority = true;
      if (priority && at > 0) this.queue.unshift(...this.queue.splice(at, 1));
      return cur.entry;
    }
    const stale = cur ? (cur.entry.state === "ready" ? cur.entry.exchanges : cur.stale) : undefined;
    const slot: Slot = { sid, version, entry: { state: "loading" }, priority, stale };
    this.entries.set(sid, slot);
    if (priority) this.queue.unshift(slot);
    else this.queue.push(slot);
    this.pump();
    return slot.entry;
  }

  /** Catch up closed: forget the queued background fetches (the filter's), so they aren't sent for nothing. */
  dropQueued(): void {
    const drop = this.queue.filter((q) => !q.priority);
    this.queue = this.queue.filter((q) => q.priority);
    for (const q of drop) if (this.entries.get(q.sid) === q) this.entries.delete(q.sid);
  }

  /** The session closed: drop its entry and any queued fetch (a reply still in flight is ignored). */
  forget(sid: string): void {
    this.entries.delete(sid);
    this.queue = this.queue.filter((q) => q.sid !== sid);
    // The client drops a closed session's waiters, so its reply never comes: don't hold the queue until the timeout.
    if (this.inFlight?.sid === sid) this.inFlight.abandon();
  }

  subscribe(cb: () => void): () => void {
    this.listeners.add(cb);
    return () => { this.listeners.delete(cb); };
  }

  private pump(): void {
    if (this.busy) return;
    let slot: Slot | undefined;
    while ((slot = this.queue.shift()) && this.entries.get(slot.sid) !== slot) { /* superseded while queued */ }
    if (!slot) return;
    this.busy = true;
    const s = slot;
    let done = false;
    const settle = (entry: HistoryEntry) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      this.busy = false;
      this.inFlight = null;
      if (this.entries.get(s.sid) === s) {
        s.entry = entry;
        for (const l of [...this.listeners]) l();
      }
      this.pump();
    };
    const timer = setTimeout(() => settle({ state: "failed" }), this.timeoutMs);
    this.inFlight = { sid: s.sid, abandon: () => settle({ state: "failed" }) };
    this.fetch(s.sid).then((exchanges) => settle({ state: "ready", exchanges }), () => settle({ state: "failed" }));
  }
}
