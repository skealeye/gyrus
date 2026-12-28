/** Pure helpers for the field and sideline: the field's size, render and sideline order, pins, and the saved placement. */
import { BUILTINS, type AnyLayout, type Layout, type Zone } from "../layout/layouts";
import { onField, type Key, type Placement } from "../layout/placement";
import { projectKey } from "../tiles/names";

export const NARROW_PX = 640; // under this window width the sideline is a row across the top
export const SIDELINE_W = 170;
export const SIDELINE_H = 34;
export const TOPBAR_H = 45; // .topbar in index.css: 44 px plus its 1 px bottom border
export const FIELD_PAD = 10; // .stage padding
export const FIELD_GAP = 10; // gap between the sideline and the field

export type Dock = "left" | "top";

/** Where the sideline sits and the room left for the field, from the window size. */
export function fieldState(winW: number, winH: number, sidelineOpen: boolean): { dock: Dock; fieldSize: { w: number; h: number } } {
  const dock: Dock = winW < NARROW_PX ? "top" : "left";
  let w = winW - 2 * FIELD_PAD;
  let h = winH - TOPBAR_H - 2 * FIELD_PAD;
  if (sidelineOpen) {
    if (dock === "left") w -= SIDELINE_W + FIELD_GAP;
    else h -= SIDELINE_H + FIELD_GAP;
  }
  return { dock, fieldSize: { w: Math.max(0, w), h: Math.max(0, h) } };
}

/** The order App renders tiles in: open order, whatever the placement (a tile never moves in the React tree). */
export function renderOrder(tiles: readonly { key: Key }[], _placement: Placement): Key[] {
  return tiles.map((t) => t.key);
}

/** The sideline's chips: sessions off the field, waiting ones first, then in open order. */
export function sidelineOrder(keys: readonly Key[], p: Placement, waiting: (key: Key) => boolean): Key[] {
  const off = keys.filter((k) => !onField(p, k));
  return [...off.filter(waiting), ...off.filter((k) => !waiting(k))];
}

/** The field session that had the keyboard most recently (other than `except`), or null: where focus goes next. */
export function mostRecentOnField(p: Placement, except?: Key): Key | null {
  let best: Key | null = null;
  for (const k of p.slots) {
    if (k == null || k === except) continue;
    if (best === null || (p.lastFocus[k] ?? 0) > (p.lastFocus[best] ?? 0)) best = k;
  }
  return best;
}

/** Pin or unpin a field session (a sideline session can't be pinned). */
export function togglePin(p: Placement, key: Key): Placement {
  const pinned = new Set(p.pinned);
  if (pinned.has(key)) pinned.delete(key);
  else if (onField(p, key)) pinned.add(key);
  else return p;
  return { ...p, pinned };
}

type Session = { key: Key; cwd: string };

/** Open folders, each with its sessions in open order. */
function byFolder(sessions: readonly Session[]): Map<string, Key[]> {
  const m = new Map<string, Key[]>();
  for (const s of sessions) {
    const f = projectKey(s.cwd);
    m.set(f, [...(m.get(f) ?? []), s.key]);
  }
  return m;
}

/**
 * The saved slot per folder: an open folder records its first field session's slot (in open order), else a bumped session's old slot, and is dropped
 * when all its sessions were sent to the sideline; folders with no open session keep what was saved.
 */
export function savedSlots(prev: Record<string, number>, sessions: readonly Session[], p: Placement): Record<string, number> {
  const out = { ...prev };
  for (const [f, keys] of byFolder(sessions)) {
    // A session an Auto shrink bumped is only off the field until the room comes back: it keeps its old slot.
    const slot = keys.map((k) => p.slots.indexOf(k)).find((i) => i >= 0)
      ?? keys.map((k) => p.bumpedSlot[k]).find((i) => i !== undefined);
    if (slot === undefined) delete out[f];
    else out[f] = slot;
  }
  return out;
}

/** The saved pins: an open folder is pinned when any of its sessions is; folders with no open session keep theirs. */
export function savedPinned(prev: readonly string[], sessions: readonly Session[], p: Placement): string[] {
  const out = new Set(prev);
  for (const [f, keys] of byFolder(sessions)) {
    if (keys.some((k) => p.pinned.has(k))) out.add(f);
    else out.delete(f);
  }
  return [...out];
}

export function layoutById(custom: readonly Layout[], id: string): AnyLayout {
  return BUILTINS.find((l) => l.id === id) ?? custom.find((l) => l.id === id) ?? BUILTINS[0];
}

/** CSS grid-area for a zone (grid lines are 1-based). */
export function gridArea(z: Zone): string {
  return `${z.r + 1} / ${z.c + 1} / span ${z.rs} / span ${z.cs}`;
}
