import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState, type MouseEvent } from "react";
import type { OutsideRow, SessionStatus } from "../net/hubClient";
import { asking, findRanges, isNew, matchCard, matchOutside, moveSel, order, type Range, type Summary } from "./model";
import { agoText, emptyText, firstLine, headerText, pillOf, segments, summaryVersion, whereText, type HistoryCache, type LookedAt } from "./cards";
import { useNow } from "../util/clock";
import "./catchup.css";

/** One Gyrus session as Catch up shows it: the tile's own name and color, and its slot (-1 minimized). */
export type CatchUpSession = { sid: string; key: number; name: string; color: string; slot: number };
export type CatchUpView = "cards" | "list";

export const VIEW_KEY = "mf-catchup-view";
const FLIP_MS = 340;

function readView(): CatchUpView {
  try {
    return window.localStorage.getItem(VIEW_KEY) === "list" ? "list" : "cards";
  } catch {
    return "cards";
  }
}

const reducedMotion = () => document.documentElement.dataset.motion === "reduced";
const emptySummary = (sid: string): Summary => ({ sid, question: null, answer: null, at: null, count: 0, activity: 0 });

function Marked({ text, ranges }: { text: string; ranges: Range[] }) {
  return <>{segments(text, ranges).map((s, i) => (s.m ? <mark key={i}>{s.t}</mark> : <span key={i}>{s.t}</span>))}</>;
}

interface Props {
  sessions: CatchUpSession[];
  summaries: Record<string, Summary>;
  statuses: Record<string, SessionStatus>;
  lookedAt: LookedAt;
  cache: HistoryCache;
  /** The card to open expanded (Ctrl+Shift+H), if any. */
  expandSid: string | null;
  onOpen: (key: number) => void;
  onPopOut: (key: number) => void;
  /** A question in a card's history was clicked. Task 4 scrolls the terminal to it; for now the caller just opens. */
  onOpenAtQuestion: (key: number, question: string) => void;
  /** Conversations running outside Gyrus, fetched each time Catch up opens (rejects: no group). */
  loadOutside?: () => Promise<OutsideRow[]>;
  /** The project name and color its tile would have for this folder. */
  outsideInfo: (cwd: string) => { name: string; color: string };
  /** Bring into Gyrus: a new tile resuming that conversation. */
  onBring: (cwd: string, id: string) => void;
  /** Esc, the backdrop, Ctrl+Shift+K (the caller) or the title-bar button again: back to the terminal. */
  onClose: () => void;
}

/**
 * The Catch up overlay: every session's state, your last question and Claude's last answer, newest-needs-you first.
 * It owns the keyboard while open: arrows move, Enter opens, Space expands, Esc closes and never reaches Claude.
 * It never sends input to a session.
 */
export function CatchUp({ sessions, summaries, statuses, lookedAt, cache, expandSid, onOpen, onPopOut, onOpenAtQuestion, loadOutside, outsideInfo, onBring, onClose }: Props) {
  const now = useNow(); // the overlay is open on demand, so its own one-second re-render costs nothing while closed
  const [filter, setFilter] = useState("");
  const [view, setViewState] = useState<CatchUpView>(readView);
  const [expanded, setExpanded] = useState<string | null>(expandSid);
  // The selection is a session, not a position: a pushed summary or status that re-sorts the cards keeps it.
  const [selSid, setSelSid] = useState<string | null>(expandSid);
  const [cols, setCols] = useState(1);
  const [rise, setRise] = useState(!reducedMotion());
  const [tick, bump] = useReducer((x: number) => x + 1, 0);
  const backRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const filterRef = useRef<HTMLInputElement>(null);
  const flipFrom = useRef<Map<string, DOMRect> | null>(null);
  // Outside rows arrive after the rest has rendered; null until then (or for good if the hub can't answer).
  const [outside, setOutside] = useState<OutsideRow[] | null>(null);
  const [outRise, setOutRise] = useState(false);
  const [brought, setBrought] = useState<ReadonlySet<string>>(new Set());

  useEffect(() => cache.subscribe(bump), [cache]);
  // Closed: the filter's queued background fetches aren't needed any more.
  useEffect(() => () => cache.dropQueued(), [cache]);

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    loadOutside?.().then((rows) => {
      if (!live) return;
      setOutside(rows);
      if (rows.length && !reducedMotion()) { // the rise plays on their first appearance only
        setOutRise(true);
        timer = setTimeout(() => setOutRise(false), rows.length * 25 + 260);
      }
    }, () => { /* no outside group */ });
    return () => { live = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on open
  }, []);

  // --- What shows, in what order ---------------------------------------------------------------------------
  const f = filter.trim();
  // The caller rebuilds `sessions` on every render (the clock ticks each second): key the work on its content.
  const sessionsKey = sessions.map((s) => `${s.sid}|${s.key}|${s.slot}|${s.color}|${s.name}`).join("\n");
  const cards = useMemo(() => {
    const bySid = new Map(sessions.map((s) => [s.sid, s]));
    const ordered = order(sessions.map((s) => summaries[s.sid] ?? emptySummary(s.sid)), (sid) => statuses[sid]);
    return ordered.map((sum) => {
      const s = bySid.get(sum.sid)!;
      const version = summaryVersion(sum);
      // The last ready history keeps matching while a newer one loads, so a matched card doesn't blink out.
      const hist = cache.view(s.sid, version);
      return { s, sum, version, hist, match: matchCard(f, s.name, sum, hist.exchanges) };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- sessionsKey stands in for sessions; tick for the cache
  }, [sessionsKey, summaries, statuses, f, cache, tick]);
  const shown = cards.filter((c) => c.match.hit);
  const outCards = (outside ?? []).map((row) => {
    const info = outsideInfo(row.cwd);
    return { row, ...info, match: matchOutside(f, row, info.name) };
  }).filter((c) => c.match.hit);
  const outIds = outCards.map((c) => `out:${c.row.id}`);
  // Keyboard selection runs through the Gyrus cards, then the outside ones.
  const navIds = [...shown.map((c) => c.s.sid), ...outIds];
  const found = navIds.indexOf(selSid ?? "");
  const selIdx = found >= 0 ? found : 0; // nothing chosen yet, or the chosen card is filtered out: the first
  const shownSids = navIds.join(",");
  const needYou = cards.filter((c) => pillOf(statuses[c.s.sid]).kind === "waiting").length;
  const changed = cards.filter((c) => isNew(c.sum, lookedAt[c.s.sid])).length;

  // Filtering searches every exchange: fetch each session's history the first time a filter is typed (and again
  // for a session whose summary changed). Until a history arrives, its card matches on the summary alone.
  const versions = cards.map((c) => `${c.s.sid}:${c.version}`).join(",");
  const filterOn = f !== "";
  // A session's older exchanges may still match once its history arrives: until then, don't say "Nothing matches".
  const searchingAny = filterOn && cards.some((c) => c.hist.pending);
  useEffect(() => {
    if (!filterOn) return;
    for (const c of cards) cache.get(c.s.sid, c.version);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- versions stands in for cards
  }, [filterOn, versions, cache]);
  const expandedVersion = expanded ? summaryVersion(summaries[expanded]) : "";
  useEffect(() => {
    if (expanded) cache.get(expanded, expandedVersion, true); // ahead of the filter's background fetches
  }, [expanded, expandedVersion, cache]);

  // --- Selection follows Ctrl+Shift+H's card; the filter box has the keyboard on open --------------------------
  useLayoutEffect(() => {
    filterRef.current?.focus();
    if (!rise) return;
    const id = setTimeout(() => setRise(false), shown.length * 25 + 260);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on open
  }, []);

  // The grid's column count, for Up/Down and for keeping an expanded card in its row.
  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const measure = () => setCols(view === "list" ? 1 : Math.max(1, getComputedStyle(box).gridTemplateColumns.split(" ").filter(Boolean).length));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(box);
    return () => ro.disconnect();
  }, [view]);

  // Pin the highlighted card's session, so a re-sort can't move the highlight onto another one. A card the filter
  // hides can't stay expanded.
  useLayoutEffect(() => {
    const want = navIds[selIdx] ?? null;
    if (want !== selSid) setSelSid(want);
    if (expanded && !shown.some((c) => c.s.sid === expanded)) setExpanded(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- shownSids stands in for shown
  }, [shownSids, selIdx, selSid, expanded]);

  // FLIP: whenever the cards' arrangement changes (a click, the filter, the view, or a pushed summary or status
  // that re-sorts them), the cards slide from where they were. The old positions are read during render, before
  // React touches the DOM; the slide starts in the layout effect after it.
  const snapshot = () => {
    if (reducedMotion() || !boxRef.current) return;
    flipFrom.current = new Map([...boxRef.current.querySelectorAll<HTMLElement>(".cu-card")].map((el) => [el.dataset.sid!, el.getBoundingClientRect()]));
  };
  const arrangement = `${view}|${expanded}|${shownSids}`;
  const lastArrangement = useRef<string | null>(null);
  if (lastArrangement.current !== arrangement) {
    if (lastArrangement.current !== null) snapshot();
    lastArrangement.current = arrangement;
  }
  useLayoutEffect(() => {
    const before = flipFrom.current;
    flipFrom.current = null;
    if (!before || !boxRef.current) return;
    for (const el of boxRef.current.querySelectorAll<HTMLElement>(".cu-card")) {
      const b = before.get(el.dataset.sid!);
      if (!b) continue;
      const a = el.getBoundingClientRect();
      const dx = b.left - a.left;
      const dy = b.top - a.top;
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) continue;
      el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration: FLIP_MS, easing: "cubic-bezier(.3,.85,.3,1)" });
    }
  });

  // Keep the selected card in sight.
  useEffect(() => {
    boxRef.current?.querySelector<HTMLElement>(".cu-card[data-sel]")?.scrollIntoView?.({ block: "nearest" });
  }, [selIdx, selSid, expanded, view]);

  const toggle = (sid: string) => {
    setExpanded((cur) => (cur === sid ? null : sid));
  };
  const setView = (v: CatchUpView) => {
    if (v === view) return;
    setViewState(v);
    try { window.localStorage.setItem(VIEW_KEY, v); } catch { /* not saved */ }
  };

  // --- Keyboard: the overlay owns it while open ----------------------------------------------------------------
  const bring = (row: OutsideRow) => {
    if (brought.has(row.id)) return;
    setBrought((b) => new Set(b).add(row.id));
    onBring(row.cwd, row.id);
  };
  const live = useRef({ shown, outCards, navCount: navIds.length, selIdx, cols, onOpen, onClose, toggle, bring });
  live.current = { shown, outCards, navCount: navIds.length, selIdx, cols, onOpen, onClose, toggle, bring };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const { shown, outCards, navCount, selIdx, cols, onOpen, onClose, toggle, bring } = live.current;
      const a = document.activeElement as HTMLElement | null;
      const inFilter = a === filterRef.current;
      const onButton = !!a && a.tagName === "BUTTON" && !!backRef.current?.contains(a);
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation(); // never reaches Claude
        onClose();
        return;
      }
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.key === "Enter" && !onButton) {
        e.preventDefault();
        if (shown[selIdx]) onOpen(shown[selIdx].s.key);
        else if (outCards[selIdx - shown.length]) bring(outCards[selIdx - shown.length].row);
      } else if (e.key === " " && !onButton && !(inFilter && filterRef.current!.value !== "")) {
        // Space expands, except while typing a filter (a space between words).
        e.preventDefault();
        if (shown[selIdx]) toggle(shown[selIdx].s.sid);
      } else if (e.key.startsWith("Arrow")) {
        e.preventDefault();
        const at = moveSel(selIdx, e.key, navCount, cols);
        const to = shown[at]?.s.sid ?? (outCards[at - shown.length] && `out:${outCards[at - shown.length].row.id}`);
        if (to) setSelSid(to);
      } else if (e.key.length === 1 && !inFilter) {
        filterRef.current?.focus(); // type to filter from anywhere in the overlay; the key lands in the box
      }
    };
    // Focus must not wander to a terminal behind the overlay (Tab, a stray click): pull it back to the filter.
    const onFocusIn = (e: FocusEvent) => {
      if (backRef.current && !backRef.current.contains(e.target as Node)) filterRef.current?.focus();
    };
    window.addEventListener("keydown", onKey, true);
    document.addEventListener("focusin", onFocusIn, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocusIn, true);
    };
  }, []);

  const clickCard = (e: MouseEvent, key: number, sid: string) => {
    const t = e.target as HTMLElement;
    const act = t.closest<HTMLElement>("[data-a]")?.dataset.a;
    if (act === "hist") {
      setSelSid(sid);
      toggle(sid);
      return;
    }
    if (act === "pop") return onPopOut(key);
    const turn = t.closest<HTMLElement>("[data-question]");
    if (turn) return onOpenAtQuestion(key, turn.dataset.question!);
    if (t.closest(".cu-hist")) return; // the history's own space (scrolling, a note): not a click to open
    onOpen(key);
  };

  const clickOutside = (e: MouseEvent, row: OutsideRow) => {
    setSelSid(`out:${row.id}`);
    if ((e.target as HTMLElement).closest('[data-a="bring"]')) bring(row); // the card body does nothing
  };

  return (
    <div ref={backRef} className="cu-back" role="dialog" aria-modal="true" aria-label="Catch up"
      onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="cu-panel">
        <div className="cu-bar">
          <h1>Catch up</h1>
          <span className="cu-sub">{headerText(cards.length, needYou, changed, (outside ?? []).filter((o) => !brought.has(o.id)).length)}</span>
          <span className="cu-sp" />
          <div className="cu-seg" role="group" aria-label="View">
            <button aria-pressed={view === "cards"} onClick={() => setView("cards")}>Cards</button>
            <button aria-pressed={view === "list"} onClick={() => setView("list")}>List</button>
          </div>
          <input ref={filterRef} className="cu-filter" placeholder="Filter sessions, or search what you asked…" autoComplete="off" spellCheck={false}
            aria-label="Filter sessions" value={filter} onChange={(e) => { setFilter(e.target.value); setSelSid(null); }} />
        </div>
        <div ref={boxRef} className="cu-cards" data-view={view}>
          {!shown.length && !outCards.length && <div className="cu-empty">{searchingAny && <span className="cu-spin" />}{emptyText(cards.length, f, searchingAny)}</div>}
          {shown.map(({ s, sum, hist, match }, i) => {
            const status = statuses[s.sid];
            const pill = pillOf(status);
            const isExp = expanded === s.sid;
            const latest = match.shown;
            // Amber "?" is about the latest exchange: an earlier match shows an old answer, which isn't asking now.
            const ask = !match.earlier && !!latest && asking(sum, status);
            const searching = filterOn && hist.pending;
            const list = hist.exchanges;
            return (
              <div key={s.sid} className="cu-card" data-sid={s.sid} data-state={pill.kind} style={{ ["--c" as string]: s.color, gridRow: isExp && view === "cards" ? String(Math.floor(i / cols) + 1) : undefined, animationDelay: rise ? `${i * 25}ms` : undefined }}
                data-rise={rise ? "" : undefined} data-sel={i === selIdx ? "" : undefined} data-expanded={isExp ? "" : undefined}
                onClick={(e) => clickCard(e, s.key, s.sid)}>
                <div className="cu-head">
                  <span className="cu-nm" title={s.name}><Marked text={s.name} ranges={match.ranges.name} /></span>
                  {isNew(sum, lookedAt[s.sid]) && <span className="cu-new">NEW</span>}
                  <span className="cu-sp" />
                  <span className="cu-pill" data-s={pill.kind}>{pill.label}</span>
                  <span className="cu-ago">{agoText(now, sum.activity)}</span>
                </div>
                <div className="cu-q" data-none={latest ? undefined : ""}>
                  <b>You</b>
                  <span>{latest ? <Marked text={latest.question} ranges={match.ranges.question} /> : "No questions yet"}</span>
                </div>
                {latest && latest.answer !== "" && (
                  <div className="cu-a" data-ask={ask ? "" : undefined}>{ask ? "? " : ""}<Marked text={latest.answer} ranges={match.ranges.answer} /></div>
                )}
                <div className="cu-where">
                  {whereText(s.slot)}{match.earlier ? " · match from earlier in this session" : ""}
                  {searching && <span className="cu-spin" title="Searching this session's history" />}
                </div>
                <div className="cu-actions">
                  <button className="cu-btn" data-a="open">Open</button>
                  <button className="cu-btn" data-a="hist" aria-expanded={isExp}>History ({sum.count}) {isExp ? "▴" : "▾"}</button>
                  <button className="cu-btn" data-a="pop">Pop out</button>
                </div>
                {isExp && (
                  <div className="cu-hist">
                    {!list && !hist.failed && <div className="cu-hist-note"><span className="cu-spin" />Loading history…</div>}
                    {!list && hist.failed && <div className="cu-hist-note">Couldn't load the history. Collapse and expand the card to try again.</div>}
                    {list && !list.length && <div className="cu-hist-note">No questions yet</div>}
                    {list?.map((x, k, all) => {
                      const ta = firstLine(x.answer);
                      return (
                        <div key={k} className="cu-turn" data-question={x.question} title="Open this session at this question">
                          <span className="cu-tt">{k === all.length - 1 ? "latest" : `#${k + 1}`}</span>
                          <div className="cu-tq"><Marked text={x.question} ranges={findRanges(x.question, f)} /></div>
                          <div className="cu-ta"><Marked text={ta} ranges={findRanges(ta, f)} /></div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
          {outCards.length > 0 && <h2 className="cu-group">Running outside Gyrus</h2>}
          {outCards.map(({ row, name, color, match }, j) => {
            const i = shown.length + j;
            const latest = match.shown;
            const done = brought.has(row.id);
            return (
              <div key={row.id} className="cu-card cu-out" data-sid={`out:${row.id}`} style={{ ["--c" as string]: color, animationDelay: outRise ? `${j * 25}ms` : undefined }}
                data-rise={outRise ? "" : undefined} data-sel={i === selIdx ? "" : undefined} onClick={(e) => clickOutside(e, row)}>
                <div className="cu-head">
                  <span className="cu-nm" title={name}><Marked text={name} ranges={match.ranges.name} /></span>
                  <span className="cu-sp" />
                  <span className="cu-pill">in another window</span>
                  <span className="cu-ago">{agoText(now, row.at ?? 0)}</span>
                </div>
                <div className="cu-where" title={row.cwd}>{row.cwd}</div>
                <div className="cu-q" data-none={latest ? undefined : ""}>
                  <b>You</b>
                  <span>{latest ? <Marked text={latest.question} ranges={match.ranges.question} /> : "No questions yet"}</span>
                </div>
                {latest && latest.answer !== "" && <div className="cu-a"><Marked text={latest.answer} ranges={match.ranges.answer} /></div>}
                {done
                  ? <div className="cu-remind" role="status">Opened in Gyrus. Close the old cmd window, so the two don't both add to this conversation.</div>
                  : <div className="cu-actions"><button className="cu-btn cu-primary" data-a="bring">Bring into Gyrus</button></div>}
              </div>
            );
          })}
        </div>
        <div className="cu-foot">
          <span>↑↓←→ move</span><span>Enter open or bring in</span><span>Space show history</span><span>Esc close</span><span>Type to filter · searches every question and answer</span>
        </div>
      </div>
    </div>
  );
}
