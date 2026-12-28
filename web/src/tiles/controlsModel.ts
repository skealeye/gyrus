// Pure helpers for the controls row: what the Model / Thinking / Verbose dropdowns show and send, and the stats line.
import type { SessionControls, SessionStats } from "../net/hubClient";
import { formatTokens } from "../usage/format";

// The /model picker's entries, in its order (Claude Code v2.1.326; must match MODEL_LABELS in gyrus/menus.py).
// The hub opens the picker, moves to the chosen row and presses "s", so the change is for this session only.
// Values are the picker's labels.
const MODEL_LABELS = [
  "Default (recommended)", "Opus 5.5", "Fable 5.2", "Sonnet 5.5", "Haiku 5.5",
  "Fable 5.1", "Haiku 4.5", "Sonnet 5", "Opus 5", "Fable 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 4.6",
] as const;
export const MODELS = MODEL_LABELS.map((l) => ({ value: l, label: l }));
export const MODEL_TOP = 5; // the rest are listed under OLDER_MODELS
export const OLDER_MODELS = "Older models";
export const EFFORTS = ["low", "medium", "high", "xhigh", "max"] as const;
export const VERBOSE = [{ value: "on", label: "On" }, { value: "off", label: "Off" }] as const;
export const MODEL_HINT = "Switching model re-reads the conversation without the cache discount.";

const EFFORT_LABELS: Record<string, string> = { low: "Low", medium: "Medium", high: "High", xhigh: "X-high", max: "Max" };
const DASH = "—";
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isStr = (v: unknown): v is string => typeof v === "string" && v.length > 0;

const NAMED: readonly string[] = MODEL_LABELS.slice(1); // "Default" is never what a session reports

/** The picker label for the session's model: its display name, else its id ("claude-haiku-4-5-2025…" ->
 *  "Haiku 4.5"), or null when it isn't one of the picker's models. */
export function currentModel(stats: SessionStats | null | undefined): string | null {
  const name = stats?.model_name;
  if (isStr(name)) {
    const hit = NAMED.find((l) => l.toLowerCase() === name.trim().toLowerCase());
    if (hit) return hit;
  }
  const id = stats?.model_id;
  if (!isStr(id)) return null;
  const m = /(opus|sonnet|haiku|fable)-(\d+)(?:-(\d{1,2}))?(?!\d)/i.exec(id);
  if (!m) return null;
  const label = `${m[1][0].toUpperCase()}${m[1].slice(1).toLowerCase()} ${m[2]}${m[3] ? `.${m[3]}` : ""}`;
  return NAMED.includes(label) ? label : null;
}

export function modelLabel(value: string): string {
  return MODELS.find((m) => m.value === value)?.label ?? value;
}

/** What the Model dropdown shows: the picker label, else the display name, else a dash. */
export function modelShown(stats: SessionStats | null | undefined): string {
  const m = currentModel(stats);
  if (m) return modelLabel(m);
  return isStr(stats?.model_name) ? stats.model_name : DASH;
}

export function effortLabel(value: string | null | undefined): string {
  if (!isStr(value)) return DASH;
  return EFFORT_LABELS[value] ?? value;
}

export function pendingLabel(kind: "model" | "effort", value: string): string {
  return `→ ${kind === "model" ? modelLabel(value) : effortLabel(value)} (pending)`;
}

const WHY = {
  busy: "Waiting for Claude to finish",
  draft: "Waiting: the prompt box has text (Enter or Ctrl+C to clear)",
} as const;

/** The tooltip for a pending change: what it waits for before the hub types it. "" with nothing pending. */
export function pendingWhy(controls: SessionControls | null | undefined): string {
  if (!controls || Object.keys(controls.pending).length === 0) return "";
  return WHY[controls.waiting ?? "busy"];
}

/** The satellite's label and tooltip (also its menu item): its state, and while a toggle is queued, what it waits for. */
export function satelliteLabel(controls: SessionControls | null | undefined): string {
  const want = controls?.pending.remote;
  if (want === undefined) return `Remote access: ${remoteOn(controls) ? "on" : "off"}`;
  return `Remote access: turning ${want === "on" ? "on" : "off"}, not typed yet. ${pendingWhy(controls)}`;
}

function pct(n: number): string {
  return n > 0 && n < 10 ? String(+n.toFixed(1)) : String(Math.round(n));
}

/** The stats line at a detail level, 0 = full, each step shorter for a narrower tile (STATS_DETAILS levels):
 *  "58.2k in · 9.4k out · context 34% · ≈3% of 5h", "58.2k/9.4k · ctx 34% · 5h ≈3%", "ctx 34% · 5h ≈3%", "ctx 34%".
 *  Missing parts are dashes, and the 5h part is left out without data. */
export function statsLine(stats: SessionStats | null | undefined, detail = 0): string {
  const tin = isNum(stats?.tokens_in) ? formatTokens(stats.tokens_in) : DASH;
  const tout = isNum(stats?.tokens_out) ? formatTokens(stats.tokens_out) : DASH;
  const ctx = isNum(stats?.context_pct) ? `${Math.round(stats.context_pct)}%` : DASH;
  const share = isNum(stats?.share_5h) ? pct(stats.share_5h) : null;
  const parts =
    detail <= 0 ? [`${tin} in`, `${tout} out`, `context ${ctx}`, share !== null && `≈${share}% of 5h`]
    : detail === 1 ? [`${tin}/${tout}`, `ctx ${ctx}`, share !== null && `5h ≈${share}%`]
    : detail === 2 ? [`ctx ${ctx}`, share !== null && `5h ≈${share}%`]
    : [`ctx ${ctx}`];
  return parts.filter(Boolean).join(" · ");
}
export const STATS_DETAILS = 4;

/** Pixels a longer stats line needs beyond its own width before the line steps back up to it. */
export const STATS_SLACK = 8;

/** The first (most detailed) line whose width fits the room; the shortest when none does. Given the `current` detail,
 *  a shorter line is taken as soon as the current one stops fitting, but a longer one only once it fits with `slack`
 *  to spare, so a width on the edge of a threshold doesn't flip the line back and forth. */
export function fittingDetail(widths: readonly number[], room: number, current?: number, slack = 0): number {
  const first = (r: number) => {
    const i = widths.findIndex((w) => w <= r);
    return i < 0 ? widths.length - 1 : i;
  };
  const best = first(room);
  if (current === undefined || best >= current) return best;
  return Math.min(first(room - slack), current);
}

/** The stats line plus the model id and the API-equivalent cost. */
export function statsTooltip(stats: SessionStats | null | undefined): string {
  const id = isStr(stats?.model_id) ? stats.model_id : DASH;
  const cost = isNum(stats?.cost_usd) ? `$${stats.cost_usd.toFixed(2)}` : DASH;
  return `${statsLine(stats)}\n${id} · ${cost} API-equivalent`;
}

/** True when a choice would change nothing: it equals the pending value, or, with nothing pending, the current one. */
export function sameChoice(chosen: string, current: string | null, pending: string | undefined): boolean {
  return chosen === (pending ?? current);
}

export const VERBOSE_HINT = "Restarts this session with or without --verbose (full tool output inline); the conversation is resumed.";

/** Verbose is a restart, so it is asked for only when the choice differs from the pending value, else the current one
 *  (controls not yet in = off). Choosing the current value while a change is pending cancels it. */
export function verboseChange(controls: SessionControls | null | undefined, chosen: "on" | "off"): "on" | "off" | null {
  const now = controls?.verbose ? "on" : "off";
  const pending = controls?.pending.verbose;
  return sameChoice(chosen, now, pending) ? null : chosen;
}

/** What the Verbose dropdown shows. */
export function verboseShown(controls: SessionControls | null | undefined): string {
  if (controls?.restarting) return "Restarting…";
  const p = controls?.pending.verbose;
  if (p) return `→ ${p === "on" ? "On" : "Off"} (pending)`;
  return controls?.verbose ? "On" : "Off";
}

/** The value the satellite button asks for: the opposite of the effective state (a pending change counts). */
export function remoteTarget(controls: SessionControls | null | undefined): "on" | "off" {
  return remoteOn(controls) ? "off" : "on";
}

/** Whether remote is (or is about to be) on; controls not yet in = off. */
export function remoteOn(controls: SessionControls | null | undefined): boolean {
  const p = controls?.pending.remote;
  return p !== undefined ? p === "on" : !!controls?.remote;
}
