/** Closing Gyrus (spec §3): whether to ask, what the dialog says, and the quit itself. Pure: no React. */
import type { SessionStatus, SnapshotItem, Summary } from "../net/hubClient";
import type { CloseChoice } from "./restore";

/** A session still working, as the dialog's amber box lists it. */
export type Working = { name: string; color: string; doing: string };
export type CloseAction = { kind: "quit"; keep: boolean } | { kind: "ask"; working: Working[]; defaultChoice: "keep" | "close" };

/**
 * No sessions: quit. A remembered choice with nobody working: quit with it. Otherwise ask, starting on the remembered
 * choice (or keep). A working session always asks, remembered or not.
 */
export function closeAction(sessions: number, working: Working[], remembered: CloseChoice): CloseAction {
  if (sessions === 0) return { kind: "quit", keep: true };
  if (remembered !== "ask" && !working.length) return { kind: "quit", keep: remembered === "keep" };
  return { kind: "ask", working, defaultChoice: remembered === "close" ? "close" : "keep" };
}

/** What Claude is doing: its status message, else the first line of its last answer, else "Working". */
export function doingText(status: SessionStatus | undefined, summary: Summary | undefined): string {
  const msg = status?.message.trim();
  if (msg) return msg;
  const line = summary?.answer?.split("\n").map((l) => l.trim()).find(Boolean);
  return line || "Working";
}

/** The tiles whose session is Working (not ended), in tile order. */
export function workingOf(tiles: readonly { key: number; name: string; color: string }[], sidByKey: ReadonlyMap<number, string>,
  statuses: Record<string, SessionStatus>, summaries: Record<string, Summary>): Working[] {
  return tiles.flatMap((t) => {
    const sid = sidByKey.get(t.key);
    const s = sid ? statuses[sid] : undefined;
    if (!sid || !s || s.ended || s.state !== "working") return [];
    return [{ name: t.name, color: t.color, doing: doingText(s, summaries[sid]) }];
  });
}

const n = (k: number, one: string, many: string) => `${k} ${k === 1 ? one : many}`;

/** The dialog's counts and its confirm button. */
export function closeCopy(sessions: number, working: number) {
  return {
    open: `${n(sessions, "session is", "sessions are")} open.`,
    working: working ? `${n(working, "session is", "sessions are")} still working` : "",
    confirm: working ? "Close anyway" : "Close",
    danger: working > 0,
  };
}

export const FLUSH_WAIT_MS = 2000; // past this the hub's own close path saves what is pending

/**
 * Quit: the restore file gets the current list (keep) or an empty one (close all) first, then the window closes. A
 * flush that fails or takes longer than FLUSH_WAIT_MS doesn't hold the quit up.
 */
export async function quitWith(keep: boolean, current: SnapshotItem[], flush: (sessions: SnapshotItem[]) => Promise<boolean>,
  quit: () => void, ms = FLUSH_WAIT_MS): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<void>((r) => { timer = setTimeout(r, ms); });
  await Promise.race([flush(keep ? current : []).catch(() => false), late]);
  clearTimeout(timer);
  quit();
}
