/** Reopening last time's sessions (spec §4) and keeping the hub's restore file current. Pure: no React, no I/O. */
import { SpawnError, type ResumeSpec, type SavedRecord, type SnapshotItem } from "../net/hubClient";
import { land, place, type Key, type Placement } from "../layout/placement";
import { togglePin } from "../field/fieldState";
import { projectKey } from "../tiles/names";
import { tileName } from "../tiles/tileModel";

/** One record of the restore file (gyrus/sessions.py valid_session). */
export type SavedSession = SavedRecord;
/** What closing the window does, as remembered in app.json. */
export type CloseChoice = "ask" | "keep" | "close";

/** `asleep`: a sleeping tab's record (v1.0.37); it stays in the sideline and nothing is spawned for it. */
export type RestoreTile = { key: number; cwd: string; name: string; resume: SavedSession | null; asleep?: SavedSession };
export type RestorePlan = {
  tiles: RestoreTile[];
  open: { key: number; slot: number | null }[];
  minimized: number[];
  pinned: number[];
  focus: number | null;
  openNewIn: string | null;
  asleepCount: number;
};

export const UNREADABLE_TEXT = "Couldn't read last time's sessions. They're kept, and this run won't be saved.";

/** The spawn's resume object for a record: its conversation and the settings it ran with. */
export function resumeOf(s: SavedSession): ResumeSpec {
  return { id: s.claudeId ?? "", ...(s.model ? { model: s.model } : {}), ...(s.effort ? { effort: s.effort } : {}), verbose: s.verbose,
    ...(s.autoResume === false ? { autoResume: false } : {}) };
}

/**
 * Which tiles come back and where. Keys are 0..n-1 in saved order. A record without a conversation spawns fresh
 * (resume null). A launch folder given on the command line focuses a restored session there, or opens a new one there;
 * with nothing saved the launch folder opens as it always did.
 */
export function planRestore(saved: SavedSession[], launch: { cwd: string; explicit: boolean }): RestorePlan {
  const names: string[] = [];
  const tiles = saved.map((s, key): RestoreTile => {
    const name = s.name.trim() || tileName(s.cwd, names);
    names.push(name);
    if (s.asleep) return { key, cwd: s.cwd, name, resume: null, asleep: s };
    return { key, cwd: s.cwd, name, resume: s.claudeId ? s : null };
  });
  const awake = (s: SavedSession) => !s.asleep;
  const open = saved.flatMap((s, key) => (awake(s) && !s.minimized ? [{ key, slot: s.slot }] : []));
  const here = launch.explicit ? saved.findIndex((s) => awake(s) && projectKey(s.cwd) === projectKey(launch.cwd)) : -1;
  const focus = here >= 0 ? here : open[0]?.key ?? null;
  return {
    tiles,
    open,
    minimized: saved.flatMap((s, key) => (awake(s) && s.minimized ? [key] : [])),
    pinned: saved.flatMap((s, key) => (awake(s) && s.pinned && !s.minimized ? [key] : [])),
    focus,
    openNewIn: !saved.length || (launch.explicit && here < 0) ? launch.cwd : null,
    asleepCount: saved.filter((s) => s.asleep).length,
  };
}

/**
 * Seat restored sessions: each in its saved slot when that slot exists, is free and isn't too small; the rest then land
 * like a new session. Nothing restored is evicted for another: a session with no room left stays minimized.
 */
export function seatRestored(p: Placement, open: { key: number; slot: number | null }[], slotCount: number): Placement {
  let q = p;
  const later: Key[] = [];
  for (const { key, slot } of open) {
    if (slot !== null && slot < slotCount && q.slots[slot] == null && !q.tooSmall.includes(slot)) q = place(q, key, slot).p;
    else later.push(key);
  }
  for (const key of later) {
    const r = land(q, key, slotCount, "manual");
    if (!r.refused) q = r.p;
  }
  return q;
}

/** The placement restore starts from: the same slots (and too-small ones), with nobody in them. */
export function cleared(p: Placement): Placement {
  return { slots: p.slots.map(() => null), pinned: new Set(), lastFocus: {}, bumped: [], bumpedSlot: {}, tooSmall: [...p.tooSmall], squeezed: [] };
}

/** Pin the restored sessions that were pinned and sit on the field. */
export function pinRestored(p: Placement, pinned: number[]): Placement {
  return pinned.reduce((q, k) => (q.pinned.has(k) ? q : togglePin(q, k)), p);
}

/**
 * What the restore file needs, in open order. A gray tile (`saved`: the record it couldn't reopen) goes in as that
 * record with its current name and place, so it is never dropped silently; other tiles without a sid yet are left out.
 * A session a shrinking window bumped keeps its old slot and isn't minimized: it was only off the field for lack of room.
 */
export function snapshotOf(tiles: readonly { key: number; saved?: SavedSession }[], p: Placement, sidByKey: ReadonlyMap<number, string>,
  names: Record<number, string>): SnapshotItem[] {
  return tiles.flatMap(({ key, saved }): SnapshotItem[] => {
    const sid = sidByKey.get(key);
    if (!sid && !saved) return [];
    const at = p.slots.indexOf(key);
    const bumped = p.bumpedSlot[key];
    const place = { name: names[key] ?? "", slot: at >= 0 ? at : bumped ?? null, minimized: at < 0 && bumped === undefined, pinned: p.pinned.has(key) };
    return [sid ? { sid, ...place } : { saved: { ...saved!, ...place } }];
  });
}

export const SPAWN_DEADLINE_MS = 20_000; // a restored tile whose Claude hasn't started by then is a gray tile
export const LATE_TEXT = "Claude didn't start in time.";

/**
 * A spawn with a deadline: past `ms` it rejects with a start failure, and a session that starts after all is handed to
 * `late` (to be stopped: its tile has given up on it).
 */
export function spawnWithin(spawn: Promise<string>, ms: number, late: (sid: string) => void): Promise<string> {
  return new Promise((resolve, reject) => {
    let over = false;
    const timer = setTimeout(() => {
      over = true;
      reject(new SpawnError("start", LATE_TEXT));
    }, ms);
    spawn.then((sid) => {
      clearTimeout(timer);
      if (over) late(sid);
      else resolve(sid);
    }, (e: Error) => {
      clearTimeout(timer);
      if (!over) reject(e);
    });
  });
}

/** What an ended tile's Restart resumes: its own conversation when its Claude id is known, else the folder's latest. */
export function restartResume(claudeId: string | undefined): "continue" | ResumeSpec {
  return claudeId ? { id: claudeId } : "continue";
}

/** The bottom-right message after a restore, or null when there is nothing to say. */
export function restoreMessage(restored: number, total: number, remembered: CloseChoice, unreadable = false): { text: string; askAgain: boolean } | null {
  const askAgain = remembered !== "ask";
  if (unreadable) return { text: UNREADABLE_TEXT, askAgain };
  if (total > 0) {
    const text = restored === total ? `Picked up ${total} ${total === 1 ? "session" : "sessions"} from last time` : `Picked up ${restored} of ${total} sessions from last time`;
    return { text, askAgain };
  }
  if (remembered === "close") return { text: "Started fresh, as you chose on close", askAgain };
  if (remembered === "keep") return { text: "Closing won't ask, as you chose", askAgain }; // the only way back to the dialog
  return null;
}

/** A note offering Ask me again on close stays until dismissed: it is the only way back to the close dialog. */
export function noteStays(note: { askAgain: boolean }): boolean {
  return note.askAgain;
}

/** Snapshots go out enabled only once last time's file has been read, and never in a run that couldn't read it. */
export function shouldSnapshot(restoreDone: boolean, unreadable: boolean): boolean {
  return restoreDone && !unreadable;
}

/** The tile a handed-off folder goes to: the first one open in that folder, or null (open a new session there). */
export function openFolderTarget(tiles: readonly { key: number; cwd: string; asleep?: boolean }[], cwd: string): number | null {
  const f = projectKey(cwd);
  const here = tiles.filter((t) => projectKey(t.cwd) === f);
  return (here.find((t) => !t.asleep) ?? here[0])?.key ?? null; // an awake one first; else a sleeper there (it wakes)
}

/** The gray tile's reason, worded here (the hub's text is only shown when Claude didn't start). */
export function failText(reason: "folder" | "conversation" | "start" | "claude", cwd: string, message: string): string {
  if (reason === "folder") return `The folder ${cwd} is gone.`;
  if (reason === "conversation") return "Its conversation can't be found.";
  if (reason === "claude") return "Claude Code isn't installed.";
  return message;
}

/** The desktop api calls restore uses (desktop_api.py). */
export interface RestoreApi {
  restore_state?: () => Promise<unknown>;
  close_prefs?: () => Promise<string>;
  set_close_prefs?: (v: string) => Promise<string>;
  close_ack?: () => Promise<void>;
  close_cancelled?: () => Promise<void>;
  quit?: () => Promise<void>;
}

const asChoice = (v: unknown): CloseChoice => (v === "keep" || v === "close" ? v : "ask");
const strOrNull = (v: unknown) => (typeof v === "string" && v ? v : null);

/** restore_state's answer: the saved records (bad ones dropped), or "unreadable" when the file couldn't be read. */
export function readRestore(raw: unknown): SavedSession[] | "unreadable" {
  if (!raw || typeof raw !== "object") return "unreadable";
  const r = raw as { unreadable?: unknown; sessions?: unknown };
  if (r.unreadable === true) return "unreadable";
  if (!Array.isArray(r.sessions)) return [];
  return r.sessions.flatMap((x): SavedSession[] => {
    if (!x || typeof x !== "object") return [];
    const s = x as Record<string, unknown>;
    if (typeof s.cwd !== "string" || !s.cwd) return [];
    const slot = typeof s.slot === "number" && Number.isInteger(s.slot) && s.slot >= 0 ? s.slot : null;
    return [{ cwd: s.cwd, name: typeof s.name === "string" ? s.name : "", claudeId: strOrNull(s.claudeId), model: strOrNull(s.model),
      effort: strOrNull(s.effort), verbose: s.verbose === true, slot, minimized: s.minimized === true, pinned: s.pinned === true,
      ...(s.asleep === true ? { asleep: true, sleptAt: typeof s.sleptAt === "number" && Number.isFinite(s.sleptAt) ? s.sleptAt : null } : {}),
      ...(s.autoResume === false ? { autoResume: false } : {}) }];
  });
}

export const RESTORE_RETRIES = 3;
export const RESTORE_RETRY_MS = 1000;

/**
 * Read last time's sessions and the remembered close choice. An unreadable file (or a failed bridge call) is tried
 * again RESTORE_RETRIES times, RESTORE_RETRY_MS apart; still unreadable, the run starts fresh and saves nothing.
 */
export async function loadRestore(api: RestoreApi, wait: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms))):
  Promise<{ saved: SavedSession[]; unreadable: boolean; remembered: CloseChoice }> {
  const remembered = api.close_prefs ? api.close_prefs().then(asChoice, () => "ask" as const) : Promise.resolve("ask" as const);
  if (!api.restore_state) return { saved: [], unreadable: false, remembered: await remembered };
  for (let attempt = 0; ; attempt++) {
    const got = await api.restore_state().then(readRestore, () => "unreadable" as const);
    if (got !== "unreadable") return { saved: got, unreadable: false, remembered: await remembered };
    if (attempt >= RESTORE_RETRIES) return { saved: [], unreadable: true, remembered: await remembered };
    await wait(RESTORE_RETRY_MS);
  }
}
