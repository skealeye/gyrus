/** Which session sits in which field slot. Every other session is on the sideline. Pure: functions return new objects. */

export type Key = number;
export type SwapOut = "auto" | "manual";
export type Placement = {
  /** One entry per slot, in the layout's fill order; null = empty. */
  slots: (Key | null)[];
  pinned: Set<Key>;
  /** Higher = used more recently; never focused = absent (0). */
  lastFocus: Record<Key, number>;
  /** Sessions a shrinking layout sent to the sideline; they return first when slots come back. */
  bumped: Key[];
  /** Old slot index of each bumped session. */
  bumpedSlot: Record<Key, number>;
  /** Slot indexes whose zone is too small for a tile (under MIN_TILE_W x MIN_TILE_H): nothing is put there. */
  tooSmall: number[];
  /** Bumped sessions whose slot became too small; each returns to that slot when it is big enough again. */
  squeezed: Key[];
};
export type Result = { p: Placement; refused?: string };

export const empty = (): Placement => ({ slots: [], pinned: new Set(), lastFocus: {}, bumped: [], bumpedSlot: {}, tooSmall: [], squeezed: [] });

const FULL = "No free slot: minimize a session, drag onto a slot, or switch to auto swap-out";
const ALL_PINNED = "Every slot is pinned: unpin one first";
const TOO_SMALL = "The window is too small to show another session: make it bigger or minimize one";

function copy(p: Placement, slotCount = p.slots.length): Placement {
  const slots = p.slots.slice(0, Math.max(slotCount, 0));
  while (slots.length < slotCount) slots.push(null);
  return { slots, pinned: new Set(p.pinned), lastFocus: { ...p.lastFocus }, bumped: [...p.bumped], bumpedSlot: { ...p.bumpedSlot }, tooSmall: [...p.tooSmall], squeezed: [...p.squeezed] };
}

/** Forget that `key` was bumped by a resize (the user moved, closed or placed it). */
function unbump(p: Placement, key: Key): void {
  p.bumped = p.bumped.filter((k) => k !== key);
  p.squeezed = p.squeezed.filter((k) => k !== key);
  delete p.bumpedSlot[key];
}

/** An empty slot a session may be put in (not too small). */
const free = (p: Placement, i: number) => i >= 0 && i < p.slots.length && p.slots[i] == null && !p.tooSmall.includes(i);
const firstFree = (p: Placement) => p.slots.findIndex((_, i) => free(p, i));

function touch(p: Placement, key: Key): void {
  p.lastFocus[key] = Math.max(0, ...Object.values(p.lastFocus)) + 1;
}

export function onField(p: Placement, key: Key): boolean {
  return p.slots.includes(key);
}

/** The field session with the highest lastFocus, or null. */
function focusedKey(p: Placement): Key | null {
  let best: Key | null = null;
  for (const k of p.slots) if (k != null && (best === null || (p.lastFocus[k] ?? 0) > (p.lastFocus[best] ?? 0))) best = k;
  return best;
}

/** Slot to give up: the unpinned field session used longest ago, not the focused one unless nothing else is left. -1 = none. */
function evictIndex(p: Placement): number {
  const on = p.slots.map((k, i) => ({ k, i })).filter((c): c is { k: Key; i: number } => c.k != null && !p.tooSmall.includes(c.i));
  const focused = focusedKey(p);
  const unpinned = on.filter((c) => !p.pinned.has(c.k));
  const pool = unpinned.filter((c) => c.k !== focused);
  const use = pool.length ? pool : unpinned;
  if (!use.length) return -1;
  return use.reduce((a, b) => ((p.lastFocus[b.k] ?? 0) < (p.lastFocus[a.k] ?? 0) ? b : a)).i;
}

/** Put a sideline (or new) session on the field the way a chip click does. */
function intoField(p: Placement, key: Key, slotCount: number, swapOut: SwapOut, preferred?: number): Result {
  const q = copy(p, Math.max(slotCount, p.slots.length)); // only fit() may shrink
  if (onField(q, key)) {
    touch(q, key);
    return { p: q };
  }
  let at = preferred !== undefined && preferred < slotCount && free(q, preferred) ? preferred : firstFree(q);
  if (at < 0) {
    if (q.slots.length && q.slots.every((_, i) => q.tooSmall.includes(i))) return { p, refused: TOO_SMALL };
    if (swapOut === "manual") return { p, refused: FULL };
    at = evictIndex(q);
    if (at < 0) return { p, refused: ALL_PINNED };
  }
  q.slots[at] = key;
  unbump(q, key);
  touch(q, key);
  return { p: q };
}

/** Bring a session onto the field: first empty slot, else (auto) replace the least recently used. */
export function promote(p: Placement, key: Key, slotCount: number, swapOut: SwapOut): Result {
  return intoField(p, key, slotCount, swapOut);
}

/** A new session: like promote, but tries `preferredSlot` first (a folder's saved slot). A refusal leaves it on the sideline. */
export function land(p: Placement, key: Key, slotCount: number, swapOut: SwapOut, preferredSlot?: number): Result {
  return intoField(p, key, slotCount, swapOut, preferredSlot);
}

/** Drop a session on slot `slot`: from another slot the two swap; from the sideline the occupant goes to the sideline, unpinned. */
export function place(p: Placement, key: Key, slot: number): Result {
  const from = p.slots.indexOf(key);
  if (from === slot) return { p };
  const q = copy(p, Math.max(p.slots.length, slot + 1));
  const there = q.slots[slot];
  if (from >= 0) q.slots[from] = there;
  else if (there != null) q.pinned.delete(there);
  q.slots[slot] = key;
  unbump(q, key);
  touch(q, key);
  return { p: q };
}

/** Send a field session back to the sideline (unpinned). */
export function toSideline(p: Placement, key: Key): Result {
  const q = copy(p);
  const i = q.slots.indexOf(key);
  if (i >= 0) q.slots[i] = null;
  q.pinned.delete(key);
  unbump(q, key);
  return { p: q };
}

/** A session closed: its slot is left empty and nothing is pulled in. */
export function close(p: Placement, key: Key): Result {
  const q = toSideline(p, key).p;
  delete q.lastFocus[key];
  return { p: q };
}

/** The session's tile took keyboard focus. */
export function focus(p: Placement, key: Key): Result {
  const q = copy(p);
  touch(q, key);
  return { p: q };
}

/**
 * Adapt to a new slot count. A bumped session keeps its pin and gets it back on return.
 * Fewer: the sessions that leave are the ones used longest ago; `protect` (the popped-out / full-screen tile) leaves
 * last of all, then pinned sessions, then the most recently used (the focused one). Ties keep the lower slot. Those
 * that stay but sit in removed slots move into free slots in range; the rest go to the sideline, remembered as bumped
 * with their old slot. More: bumped sessions return first: all whose old slot is free go there, then the rest fill
 * the first free slots.
 */
export function fit(p: Placement, slotCount: number, protect: readonly Key[] = []): Result {
  const q = copy(p, slotCount);
  const on = p.slots.map((k, i) => ({ k, i })).filter((c): c is { k: Key; i: number } => c.k != null);
  const rank = (c: { k: Key; i: number }) => [protect.includes(c.k) ? 0 : 1, p.pinned.has(c.k) ? 0 : 1, -(p.lastFocus[c.k] ?? 0), c.i];
  const before = (a: number[], b: number[]) => { for (let j = 0; j < a.length; j++) if (a[j] !== b[j]) return a[j] - b[j]; return 0; };
  const keep = new Set([...on].sort((a, b) => before(rank(a), rank(b))).slice(0, Math.max(slotCount, 0)).map((c) => c.k));
  q.slots = q.slots.map((k) => (k != null && keep.has(k) ? k : null));
  for (const c of on) {
    if (!keep.has(c.k)) {
      q.bumped.push(c.k);
      q.bumpedSlot[c.k] = c.i;
    } else if (c.i >= slotCount) { // kept, so an empty slot exists; fitZones bumps it again if that one is too small
      const at = firstFree(q);
      q.slots[at >= 0 ? at : q.slots.indexOf(null)] = c.k;
    }
  }
  for (const k of [...q.bumped]) {
    const old = q.bumpedSlot[k];
    if (!free(q, old)) continue;
    q.slots[old] = k;
    unbump(q, k);
  }
  for (const k of [...q.bumped]) {
    const at = firstFree(q);
    if (at < 0) break;
    q.slots[at] = k;
    unbump(q, k);
  }
  return { p: q };
}

/**
 * Slots too small for a tile (`usable[i]` false). Their sessions go to the sideline, remembered as bumped and squeezed
 * with their slot, pins kept; pinned and focused sessions are not exempt, only `protect` (the popped-out / full-screen
 * tile, which isn't in its slot while out). A squeezed session returns to its own slot once that is usable and empty;
 * nothing else is put in a too-small slot meanwhile. The same placement comes back when nothing changes.
 */
export function fitZones(p: Placement, usable: readonly boolean[], protect: readonly Key[] = []): Result {
  const tooSmall = p.slots.map((_, i) => i).filter((i) => usable[i] === false);
  const leaving = p.slots.map((k, i) => ({ k, i })).filter((c): c is { k: Key; i: number } => c.k != null && tooSmall.includes(c.i) && !protect.includes(c.k));
  const returning = p.squeezed.filter((k) => {
    const old = p.bumpedSlot[k];
    return old !== undefined && old < p.slots.length && usable[old] === true && p.slots[old] == null;
  });
  const same = tooSmall.length === p.tooSmall.length && tooSmall.every((i, j) => p.tooSmall[j] === i);
  if (same && !leaving.length && !returning.length) return { p };
  const q = copy(p);
  q.tooSmall = tooSmall;
  for (const k of returning) {
    q.slots[q.bumpedSlot[k]] = k;
    unbump(q, k);
  }
  for (const { k, i } of leaving) {
    q.slots[i] = null;
    q.bumped.push(k);
    q.bumpedSlot[k] = i;
    q.squeezed.push(k);
  }
  return { p: q };
}
