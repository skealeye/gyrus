/** Field layouts: the built-ins, the grid each one produces for a field size, validation and the editor operations. Pure. */

export type Zone = { c: number; r: number; cs: number; rs: number };
export type Layout = { id: string; name: string; cols: number[]; rows: number[]; zones: Zone[] };
export type DynamicLayout = { id: string; name: string; dynamic: "auto" | "cols" | "rows" };
export type AnyLayout = Layout | DynamicLayout;
export type Grid = { cols: number[]; rows: number[]; zones: Zone[] };

export const MAX_TRACKS = 6;
export const MIN_FR = 0.2;
export const MAX_FR = 20;
export const MAX_NAME = 40;
/** The smallest tile that still works (header, terminal and controls row): a slot under this is too small to use. */
export const MIN_TILE_W = 320;
export const MIN_TILE_H = 220;
/** A session is minimized only when its slot gets smaller than this, well below the size dynamic layouts aim for
 *  (MIN_TILE_W x MIN_TILE_H): a narrow tile stays put (its header folds buttons into ⋯) until it really can't work. */
export const MINIMIZE_W = 200;
export const MINIMIZE_H = 140;
export const GRID_GAP = 10; // .field gap in index.css

const z = (c: number, r: number, cs = 1, rs = 1): Zone => ({ c, r, cs, rs });

/** Built-in layouts in gallery order. */
export const BUILTINS: AnyLayout[] = [
  { id: "auto", name: "Auto", dynamic: "auto" },
  { id: "side", name: "Side by side", dynamic: "cols" },
  { id: "stacked", name: "Stacked", dynamic: "rows" },
  { id: "quad", name: "Quad", cols: [1, 1], rows: [1, 1], zones: [z(0, 0), z(1, 0), z(0, 1), z(1, 1)] },
  { id: "main2", name: "Main + 2", cols: [3, 2], rows: [1, 1], zones: [z(0, 0, 1, 2), z(1, 0), z(1, 1)] },
  {
    id: "qbs", name: "Quad + bar + side", cols: [1, 1, 1], rows: [2, 2, 1.3],
    zones: [z(0, 0), z(1, 0), z(2, 0, 1, 3), z(0, 1), z(1, 1), z(0, 2, 2, 1)],
  },
  { id: "priority", name: "Priority grid", cols: [1, 2, 1], rows: [1], zones: [z(0, 0), z(1, 0), z(2, 0)] },
];

const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));
const ones = (n: number) => Array<number>(n).fill(1);
const byRowCol = (a: Zone, b: Zone) => a.r - b.r || a.c - b.c;

export function isDynamic(l: AnyLayout): l is DynamicLayout {
  return "dynamic" in l;
}

/** How many tracks of at least `min` px (with the gaps between them) fit in `px`; at least 1. */
const fitCount = (px: number, min: number) => Math.max(1, Math.floor((px + GRID_GAP) / (min + GRID_GAP)));

/**
 * The tracks and zones for a layout in a field of this size (the area left after the sideline). Fixed layouts pass
 * through. Dynamic ones pick their slot count, never making a slot under MIN_TILE_W x MIN_TILE_H unless the whole
 * field is smaller than that (then one slot).
 */
export function grid(layout: AnyLayout, fieldW: number, fieldH: number): Grid {
  if (!isDynamic(layout)) return { cols: layout.cols, rows: layout.rows, zones: layout.zones };
  const maxCols = fitCount(fieldW, MIN_TILE_W);
  const maxRows = fitCount(fieldH, MIN_TILE_H);
  let cols = clamp(Math.floor(fieldW / 460), 1, 3);
  let rows = clamp(Math.floor(fieldH / 330), 1, 2);
  if (layout.dynamic === "rows") {
    cols = 1;
    rows = clamp(Math.floor(fieldH / 200), 1, 4);
  } else if (layout.dynamic === "cols") {
    rows = 1;
    cols = clamp(Math.floor(fieldW / 340), 1, 4);
  } else if (fieldH > fieldW * 1.3) {
    cols = 1;
  }
  cols = Math.min(cols, maxCols);
  rows = Math.min(rows, maxRows);
  const zones: Zone[] = [];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) zones.push(z(c, r));
  return { cols: ones(cols), rows: ones(rows), zones };
}

/** Each track's size in px: `px` less the gaps, split by fr (CSS minmax(0, Nfr) tracks). */
function trackPx(t: number[], px: number): number[] {
  const total = t.reduce((a, b) => a + b, 0);
  const free = Math.max(0, px - GRID_GAP * (t.length - 1));
  return t.map((f) => (free * f) / total);
}

/** Each zone's size in px in a field of this size, by slot index. */
export function zonePx(g: Grid, fieldW: number, fieldH: number): { w: number; h: number }[] {
  const cw = trackPx(g.cols, fieldW);
  const rh = trackPx(g.rows, fieldH);
  const span = (t: number[], from: number, n: number) => t.slice(from, from + n).reduce((a, b) => a + b, 0) + GRID_GAP * (n - 1);
  return g.zones.map((o) => ({ w: span(cw, o.c, o.cs), h: span(rh, o.r, o.rs) }));
}

/**
 * Which zones are big enough to keep a tile (MINIMIZE_W x MINIMIZE_H, half a px of rounding allowed), by slot index.
 * `zones` are the areas actually shown when they differ from the grid's (a taken slot grown over empty ones by "fill
 * empty slots": the tile has that whole area, so that is what must be big enough).
 */
export function usableZones(g: Grid, fieldW: number, fieldH: number, zones: readonly Zone[] = g.zones): boolean[] {
  return zonePx({ ...g, zones: [...zones] }, fieldW, fieldH).map(({ w, h }) => w >= MINIMIZE_W - 0.5 && h >= MINIMIZE_H - 0.5);
}

const isInt = (n: unknown): n is number => typeof n === "number" && Number.isInteger(n);
const overlap = (a: Zone, b: Zone) => a.c < b.c + b.cs && b.c < a.c + a.cs && a.r < b.r + b.rs && b.r < a.r + a.rs;

function tracks(x: unknown): number[] | null {
  if (!Array.isArray(x) || x.length < 1 || x.length > MAX_TRACKS) return null;
  return x.every((n) => typeof n === "number" && Number.isFinite(n) && n >= MIN_FR && n <= MAX_FR) ? (x as number[]) : null;
}

/** A checked copy of a custom layout (zones sorted row then column), or null if it breaks any limit. */
export function validLayout(x: unknown): Layout | null {
  if (typeof x !== "object" || x === null) return null;
  const o = x as Record<string, unknown>;
  if (typeof o.id !== "string" || !o.id.startsWith("c-")) return null;
  if (typeof o.name !== "string") return null;
  const name = o.name.trim();
  if (name.length < 1 || name.length > MAX_NAME) return null;
  const cols = tracks(o.cols);
  const rows = tracks(o.rows);
  if (!cols || !rows || !Array.isArray(o.zones) || o.zones.length < 1) return null;
  const zones: Zone[] = [];
  for (const raw of o.zones) {
    if (typeof raw !== "object" || raw === null) return null;
    const { c, r, cs, rs } = raw as Record<string, unknown>;
    if (!isInt(c) || !isInt(r) || !isInt(cs) || !isInt(rs)) return null;
    if (c < 0 || r < 0 || cs < 1 || rs < 1 || c + cs > cols.length || r + rs > rows.length) return null;
    const zone = { c, r, cs, rs };
    if (zones.some((o2) => overlap(o2, zone))) return null;
    zones.push(zone);
  }
  return { id: o.id, name, cols: [...cols], rows: [...rows], zones: zones.sort(byRowCol) };
}

/** Add a zone; any zone it overlaps is removed. */
export function addZone(l: Layout, zone: Zone): Layout {
  return { ...l, zones: [...l.zones.filter((o) => !overlap(o, zone)), zone].sort(byRowCol) };
}

export function removeZone(l: Layout, index: number): Layout {
  return { ...l, zones: l.zones.filter((_, i) => i !== index) };
}

/** Set the column or row count (1–6); zones are clipped to fit and zones that no longer start inside are dropped. */
export function setTrackCount(l: Layout, key: "cols" | "rows", n: number): Layout {
  const count = clamp(Math.round(n), 1, MAX_TRACKS);
  const cur = l[key];
  const next = count <= cur.length ? cur.slice(0, count) : [...cur, ...ones(count - cur.length)];
  const zones = l.zones
    .filter((o) => (key === "cols" ? o.c : o.r) < count)
    .map((o) => (key === "cols" ? { ...o, cs: Math.min(o.cs, count - o.c) } : { ...o, rs: Math.min(o.rs, count - o.r) }));
  return { ...l, [key]: next, zones };
}

/** Drag the line after track `i`: track i grows by deltaFr and track i+1 shrinks, neither below 0.2; the sum is kept. */
export function resizeTrack(l: Layout, key: "cols" | "rows", i: number, deltaFr: number): Layout {
  const t = l[key];
  if (i < 0 || i + 1 >= t.length) return l;
  const d = clamp(deltaFr, MIN_FR - t[i], t[i + 1] - MIN_FR);
  const next = [...t];
  next[i] = t[i] + d;
  next[i + 1] = t[i + 1] - d;
  return { ...l, [key]: next };
}

/** One 1x1 zone per cell. */
export function fillCells(l: Layout): Layout {
  const zones: Zone[] = [];
  for (let r = 0; r < l.rows.length; r++) for (let c = 0; c < l.cols.length; c++) zones.push(z(c, r));
  return { ...l, zones };
}

export function clearZones(l: Layout): Layout {
  return { ...l, zones: [] };
}

/** Make every column and row the same size. */
export function evenSizes(l: Layout): Layout {
  return { ...l, cols: ones(l.cols.length), rows: ones(l.rows.length) };
}
