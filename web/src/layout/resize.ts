/** Draggable dividers between the field's tiles: the saved per-layout track sizes, the drag math and where the handles go. Pure. */
import { GRID_GAP, MAX_FR, MINIMIZE_H, MINIMIZE_W, type Grid, type Zone } from "./layouts";

export type Axis = "cols" | "rows";
/** "<layoutId>|cols:<track count>" -> fr weights. Keyed by count so sizes come back when the count does (dynamic layouts). */
export type TrackFr = Record<string, number[]>;

export const trackKey = (layoutId: string, axis: Axis, n: number) => `${layoutId}|${axis}:${n}`;

const validFr = (t: unknown, n: number): t is number[] =>
  Array.isArray(t) && t.length === n && t.every((f) => typeof f === "number" && Number.isFinite(f) && f >= TRACK_MIN_FR && f <= MAX_FR);

/** The grid with the user's sizes for this layout laid over its tracks (an axis with no matching saved sizes keeps its own). */
export function applyTrackFr(g: Grid, layoutId: string, trackFr: TrackFr | undefined): Grid {
  if (!trackFr) return g;
  const cols = trackFr[trackKey(layoutId, "cols", g.cols.length)];
  const rows = trackFr[trackKey(layoutId, "rows", g.rows.length)];
  const c = validFr(cols, g.cols.length) ? cols : g.cols;
  const r = validFr(rows, g.rows.length) ? rows : g.rows;
  return c === g.cols && r === g.rows ? g : { ...g, cols: c, rows: r };
}

/** Forget every saved size of a layout (double-click on a divider, or the layout was edited). Returns the same object if none. */
export function clearTrackFr(trackFr: TrackFr, layoutId: string): TrackFr {
  const keep = Object.entries(trackFr).filter(([k]) => !k.startsWith(`${layoutId}|`));
  return keep.length === Object.keys(trackFr).length ? trackFr : Object.fromEntries(keep);
}

/** A checked copy of saved sizes: only well-formed keys whose weights match the count in the key. */
export function readTrackFr(raw: unknown): TrackFr {
  const out: TrackFr = {};
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return out;
  for (const [k, v] of Object.entries(raw)) {
    const m = /^.+\|(?:cols|rows):([1-6])$/.exec(k);
    if (m && validFr(v, Number(m[1]))) out[k] = [...v];
  }
  return out;
}

/**
 * The lightest a saved/dragged track weight may be. Lower than a layout's MIN_FR: a tile spanning several tracks (2 sessions
 * in a 4-slot Side by side) can be dragged to 200 px, which puts each of its tracks well under MIN_FR of the whole.
 */
export const TRACK_MIN_FR = 0.02;

const round4 =(n: number) => Math.round(n * 1e4) / 1e4;

/**
 * The smallest a track may be dragged to: the size under which Gyrus minimizes the session anyway. Not MIN_TILE_W/H: those are
 * what dynamic layouts aim for, so columns they pick are only ~20 px over it and a drag would have no room at all.
 */
export const DRAG_MIN = { cols: MINIMIZE_W, rows: MINIMIZE_H } as const;

/**
 * Drag the divider after track `i` by `deltaPx` in a field `fieldPx` long on that axis, 1:1 with the pointer. Moving it
 * right/down grows track i and takes the room from the tracks after it, nearest first, each down to `minPx`; moving it
 * left/up shrinks track i, then the ones before it, and gives the room to track i+1. The sum is kept. A track already
 * under `minPx` can't shrink further, and no weight leaves TRACK_MIN_FR..MAX_FR.
 */
export function dragTracks(t: number[], i: number, deltaPx: number, fieldPx: number, minPx: number, spans?: readonly TrackSpan[]): number[] {
  const free = fieldPx - GRID_GAP * (t.length - 1);
  if (i < 0 || i + 1 >= t.length || !(free > 0) || !deltaPx) return t;
  const frPerPx = t.reduce((a, b) => a + b, 0) / free;
  const minFr = Math.max(TRACK_MIN_FR, minPx * frPerPx);
  const grow = deltaPx > 0 ? i : i + 1;
  const order = deltaPx > 0 ? t.map((_, k) => k).filter((k) => k > i) : t.map((_, k) => k).filter((k) => k <= i).reverse();
  // Donor groups, nearest first. Tracks a single tile spans together are one pane: they share one minimum (the tile's),
  // not one each. A track that also holds a one-track tile, or that the divider itself separates, stands alone.
  const solo = (k: number) => !spans || spans.some((s) => s.n === 1 && s.start === k);
  const joined = (k: number, j: number) => !!spans && !solo(k) && !solo(j) && (k <= i) === (j <= i) && spans.some((s) => s.n > 1 && s.start <= Math.min(k, j) && Math.max(k, j) < s.start + s.n);
  const groups: number[][] = [];
  for (const k of order) {
    const last = groups[groups.length - 1];
    if (last && joined(last[last.length - 1], k)) last.push(k);
    else groups.push([k]);
  }
  const floor = (g: number[]) => Math.max(g.length * TRACK_MIN_FR, g.length === 1 ? minFr : (minPx - GRID_GAP * (g.length - 1)) * frPerPx);
  const spare = (g: number[]) => Math.max(0, g.reduce((a, k) => a + t[k], 0) - floor(g));
  const amount = Math.min(Math.abs(deltaPx) * frPerPx, groups.reduce((a, g) => a + spare(g), 0), Math.max(0, MAX_FR - t[grow]));
  if (!(amount > 0)) return t;
  const next = [...t];
  next[grow] = round4(t[grow] + amount);
  let left = amount;
  for (const g of groups) {
    const take = Math.min(left, spare(g));
    const room = g.reduce((a, k) => a + t[k] - TRACK_MIN_FR, 0); // a group gives up room in proportion to what each track has over TRACK_MIN_FR
    for (const k of g) next[k] = round4(t[k] - (take * (t[k] - TRACK_MIN_FR)) / (room || 1));
    left -= take;
  }
  return next;
}

/** A live tile's extent along an axis: its first track and how many it spans. */
export type TrackSpan = { start: number; n: number };

export type Segment = { axis: Axis; i: number; from: number; to: number };

/**
 * The visible stretches of every divider: the line after column (or row) `i`, split where a zone spans across it
 * (a handle there would sit on a tile). `from`..`to` are the first and last track along the line. Axes with one track have none.
 */
export function dividerSegments(g: Grid, zones: readonly (Zone | null)[]): Segment[] {
  const out: Segment[] = [];
  const live = zones.filter((z): z is Zone => !!z);
  for (const axis of ["cols", "rows"] as const) {
    const n = g[axis].length;
    const along = g[axis === "cols" ? "rows" : "cols"].length;
    for (let i = 0; i + 1 < n; i++) {
      const crossed = (j: number) =>
        live.some((z) => (axis === "cols" ? z.c <= i && z.c + z.cs >= i + 2 && z.r <= j && j < z.r + z.rs : z.r <= i && z.r + z.rs >= i + 2 && z.c <= j && j < z.c + z.cs));
      let from = -1;
      for (let j = 0; j <= along; j++) {
        const open = j < along && !crossed(j);
        if (open && from < 0) from = j;
        if (!open && from >= 0) { out.push({ axis, i, from, to: j - 1 }); from = -1; }
      }
    }
  }
  return out;
}

/** CSS (a calc) for the start offset and the length of tracks `from`..`to` of `t` along a field edge, gaps included. */
export function trackSpan(t: number[], from: number, to: number): { start: string; size: string } {
  const total = t.reduce((a, b) => a + b, 0);
  const free = `(100% - ${GRID_GAP * (t.length - 1)}px)`;
  const before = t.slice(0, from).reduce((a, b) => a + b, 0);
  const inside = t.slice(from, to + 1).reduce((a, b) => a + b, 0);
  return {
    start: `calc(${free} * ${before / total} + ${GRID_GAP * from}px)`,
    size: `calc(${free} * ${inside / total} + ${GRID_GAP * (to - from)}px)`,
  };
}
