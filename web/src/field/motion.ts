/**
 * Moves on the field animate with the View Transitions API: each session has one view-transition-name, shared by
 * its tile (on the field) and its chip (on the sideline), so it morphs between them. Values from the approved
 * prototype, docs/design/prototypes/stage-dock.html (shuffle(), go()).
 *
 * The names are applied only while a move runs (html[data-moving], see Tile.css). A view-transition-name makes its
 * element a stacking context, which would otherwise trap a tile's context menu under the next tile.
 */
import { flushSync } from "react-dom";
import type { Key } from "../layout/placement";

export const vtName = (key: Key): string => `s-${key}`;

const LIFT = "380ms cubic-bezier(.3,.7,.3,1)";
/** A swap's two sessions travel with a stronger overshoot (.225; the original .25 toned down 10% on 2026-10-30). Every other move (open, minimize, close, a layout
 *  switch) uses the softer one in index.css, ::view-transition-group(*): cubic-bezier(.34, 1.18, .5, 1). */
export const SWAP_EASE = "cubic-bezier(.34,1.225,.5,1)";
const LAND_MS = 600; // the 520 ms glow, plus a little

/** The card shuffle: `over` lifts across the top, `under` dips beneath it. */
export function shuffleCss(over: Key | null, under: Key | null): string {
  const parts: string[] = [];
  // Only a real swap (two sessions trading places) keeps SWAP_EASE; a place onto an empty slot moves like any other.
  const ease = over !== null && under !== null ? ` animation-timing-function: ${SWAP_EASE};` : "";
  if (over !== null) parts.push(`::view-transition-group(${vtName(over)}) { z-index: 3;${ease} } ::view-transition-image-pair(${vtName(over)}) { animation: vt-lift ${LIFT}; }`);
  if (under !== null) parts.push(`::view-transition-group(${vtName(under)}) { z-index: 1;${ease} } ::view-transition-image-pair(${vtName(under)}) { animation: vt-dip ${LIFT}; }`);
  return parts.join(" ");
}

/** Sessions shrinking from a tile into a chip: their snapshots fill the moving box (so the tile scales as a whole
 *  instead of being cropped at the bottom) and crossfade late (so the chip's snapshot is never seen stretched to tile
 *  size). Opening keeps the default look: there the big picture is the new one, and a late fade would stretch the chip. */
export function shrinkCss(keys: readonly Key[]): string {
  return keys.map((k) => `::view-transition-old(${vtName(k)}), ::view-transition-new(${vtName(k)}) { height: 100%; object-fit: fill;`
    + ` animation-duration: 380ms; animation-timing-function: cubic-bezier(.7, 0, .9, .45); }`).join(" ");
}

/** Above this many field tiles taking part, a move skips the per-tile morph (no tile gets a view-transition-name, so the
 *  page cross-fades as one picture). Every named tile is its own snapshot, WebGL canvas included: 16 of them made a layout
 *  switch cost ~600 ms of main thread against ~340 ms without names. Up to 8 keeps the look. */
export const MAX_MORPHING_TILES = 8;
export const tooManyToMorph = (tiles: number): boolean => tiles > MAX_MORPHING_TILES;

/** The sessions whose slot differs between two placements (one entering or leaving the field counts): the only ones a move needs to name. */
export function moversBetween(before: readonly (Key | null)[], after: readonly (Key | null)[]): Set<Key> {
  const out = new Set<Key>();
  for (const k of [...before, ...after]) if (k !== null && before.indexOf(k) !== after.indexOf(k)) out.add(k);
  return out;
}

/** Rules that leave every session unnamed except `only`, their tiles and chips (the default naming is in index.css, html[data-moving] [data-vtn]). */
export function onlyCss(only: ReadonlySet<Key>): string {
  const on = [...only].flatMap((k) => [`html[data-moving][data-vt-only]:not([data-vt-cheap]) .tile[data-tile-key="${k}"]`, `html[data-moving][data-vt-only]:not([data-vt-cheap]) .sl-chip[data-chip-key="${k}"]`]);
  return `html[data-moving][data-vt-only] [data-vtn] { view-transition-name: none; }${on.length ? ` ${on.join(", ")} { view-transition-name: var(--vtn); }` : ""}`;
}

export interface MoveOpts { over?: Key | null; under?: Key | null; shrink?: readonly Key[]; /** Name only these sessions (the ones that really change place); default every one. */ only?: ReadonlySet<Key> }

/** How many field tiles would be named: all of them, or just those in `only`. */
function morphingTiles(only?: ReadonlySet<Key>): number {
  let n = 0;
  for (const el of document.querySelectorAll<HTMLElement>(".tile[data-vtn]")) if (!only || only.has(Number(el.dataset.tileKey))) n++;
  return n;
}

const motionOn = () => document.documentElement.dataset.motion !== "reduced" && typeof document.startViewTransition === "function";

/** A short glow in the project color where the session landed: its field tile, or its chip. */
function land(key: Key | null): void {
  if (key === null) return;
  const el = document.querySelector<HTMLElement>(`.tile[data-tile-key="${key}"]:not([data-benched])`) ?? document.querySelector<HTMLElement>(`.sl-chip[data-chip-key="${key}"]`);
  if (!el) return;
  el.dataset.landed = "";
  setTimeout(() => { delete el.dataset.landed; }, LAND_MS);
}

let seq = 0;

/**
 * Run `fn` (React state updates) as one animated move. With `over`/`under`, it's a card shuffle and both glow on
 * landing. Instant when motion is reduced or the API is missing. `onDone` runs when the move has finished.
 */
export function move(fn: () => void, { over = null, under = null, shrink = [], only }: MoveOpts = {}, onDone?: () => void): void {
  if (!motionOn()) {
    fn();
    onDone?.();
    return;
  }
  const root = document.documentElement;
  const id = ++seq;
  root.dataset.moving = "";
  // Too many tiles to morph (before the move, or after it: a switch to a big grid): cross-fade the page instead.
  const setCheap = () => { if (tooManyToMorph(morphingTiles(only))) root.dataset.vtCheap = ""; else delete root.dataset.vtCheap; };
  setCheap();
  if (only) root.dataset.vtOnly = "";
  const css = [shuffleCss(over, under), shrinkCss(shrink), only ? onlyCss(only) : ""].filter(Boolean).join(" ");
  const style = css ? document.head.appendChild(Object.assign(document.createElement("style"), { textContent: css })) : null;
  const done = () => {
    style?.remove();
    if (id === seq) { // a newer move is still running: it keeps the names on
      delete root.dataset.moving;
      delete root.dataset.vtCheap;
      delete root.dataset.vtOnly;
    }
    land(over);
    land(under);
    onDone?.(); // the transition has finished (or was skipped): the layout is final
  };
  // The DOM must change inside the callback: flushSync renders React's update before the new state is captured.
  const t = document.startViewTransition(() => {
    flushSync(fn);
    setCheap(); // the new state is captured after this callback: count its tiles now
  });
  t.ready.catch(() => {}); // skipped (a newer move, a hidden window): fn still ran, nothing to report
  t.finished.then(done, done);
}
