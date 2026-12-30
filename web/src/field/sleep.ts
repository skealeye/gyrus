/** Sideline sleep (v1.0.37): when a session may sleep, auto-sleep timing, the Asleep order, age labels and chip menus. Pure. */
import type { SessionStatus } from "../net/hubClient";

/** Settings › Sessions: how long a sideline session sits idle before it is put to sleep. */
export type AutoSleep = "15m" | "30m" | "1h" | "2h" | "off";
export const AUTO_SLEEP_CHOICES: readonly AutoSleep[] = ["15m", "30m", "1h", "2h", "off"];

const MIN = 60_000;
const DELAYS: Record<AutoSleep, number | null> = { "15m": 15 * MIN, "30m": 30 * MIN, "1h": 60 * MIN, "2h": 120 * MIN, off: null };

export function autoSleepMs(a: AutoSleep): number | null {
  return DELAYS[a];
}

/** Sleeping it would cut something off (working, a permission ask, agents running): a manual Sleep asks first. */
export function sleepBusy(status: SessionStatus | null, agents: number): boolean {
  if (!status || status.ended) return false;
  return status.state === "working" || status.state === "permission" || agents > 0;
}

/**
 * Auto-sleep: a session off the field, idle (not working, not waiting on you, not starting, not ended), with no
 * agents, idle and off the field for at least `delayMs`: counted from the later of its idle state beginning and its
 * leaving the field (`offFieldAt`, when known), so one read on the field for an hour isn't slept the moment it leaves.
 * `now` and `offFieldAt` are Unix ms; status.since is Unix seconds.
 */
export function autoSleepDue(o: { status: SessionStatus | null; agents: number; onField: boolean; now: number; delayMs: number | null; offFieldAt?: number }): boolean {
  const { status, agents, onField, now, delayMs, offFieldAt } = o;
  if (delayMs === null || onField || agents > 0 || !status || status.ended || status.state !== "idle") return false;
  return now - Math.max(status.since * 1000, offFieldAt ?? -Infinity) >= delayMs;
}

/** How long a tab has slept: "now", "40m", "2h", "3d". */
export function sleepAge(ms: number): string {
  const m = Math.floor(Math.max(0, ms) / MIN);
  if (m < 1) return "now";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
}

/** The Asleep group's order: most recently slept first (a record with no time last, in its given order). */
export function asleepOrder(items: readonly { key: number; sleptAt: number | null | undefined }[]): number[] {
  return items.map((x, i) => ({ ...x, i }))
    .sort((a, b) => (b.sleptAt ?? -Infinity) - (a.sleptAt ?? -Infinity) || a.i - b.i)
    .map((x) => x.key);
}

export type ChipAction = "open" | "sleep" | "close" | "wake" | "fresh" | "autoresume";
export type ChipMenuEntry = { id: ChipAction; label: string; divider?: boolean; checkbox?: boolean; checked?: boolean };

/** A sideline tab's right-click menu. `autoResume`: the tab's Auto-resume switch (v1.0.43), shown as a checkbox. */
export function chipMenu(asleep: boolean, autoResume = true): ChipMenuEntry[] {
  const auto: ChipMenuEntry = { id: "autoresume", label: "Auto-resume", divider: true, checkbox: true, checked: autoResume };
  return asleep
    ? [{ id: "wake", label: "Wake" }, { id: "fresh", label: "Wake fresh" }, auto, { id: "close", label: "Close tab", divider: true }]
    : [{ id: "open", label: "Open" }, { id: "sleep", label: "Sleep" }, auto, { id: "close", label: "Close session", divider: true }];
}

/** Why a manual Sleep (or a sideline Close session) asks first, as "<name> …", or null when it needn't. */
export function busyReason(status: SessionStatus | null, agents: number): string | null {
  if (!sleepBusy(status, agents)) return null;
  if (status?.state === "permission") return "is waiting for your permission";
  if (status?.state === "working") return "is working";
  return "has agents running";
}
