/** Pure helpers for the layout gallery and editor (Gallery.tsx, Editor.tsx). */
import { BUILTINS, MAX_NAME, MIN_FR, isDynamic, validLayout, type AnyLayout, type Grid, type Layout, type Zone } from "./layouts";

export const AUTO_ID = "auto";

/** Gallery order, which is also the Ctrl+Alt+1–9 order: the built-ins, then the custom layouts. */
export function galleryOrder(custom: readonly Layout[]): AnyLayout[] {
  return [...BUILTINS, ...custom];
}

export const isCustom = (l: { id: string }): boolean => l.id.startsWith("c-");

/** A new custom id: "c-" plus the time, with a suffix if that id is already taken. */
export function nextCustomId(existing: readonly string[], now: number): string {
  const base = `c-${now}`;
  if (!existing.includes(base)) return base;
  let n = 2;
  while (existing.includes(`${base}-${n}`)) n++;
  return `${base}-${n}`;
}

const copyOf = (l: Layout): Layout => ({ ...l, cols: [...l.cols], rows: [...l.rows], zones: l.zones.map((z) => ({ ...z })) });

/**
 * What the editor starts with: a custom layout edits itself; a built-in edits a copy (new id, "<name> (copy)");
 * nothing makes a new 3x2 layout with no slots.
 */
export function draftFor(src: Layout | null, custom: readonly Layout[], now: number): Layout {
  const id = () => nextCustomId(custom.map((l) => l.id), now);
  if (!src) return { id: id(), name: "My layout", cols: [1, 1, 1], rows: [1, 1], zones: [] };
  if (isCustom(src)) return copyOf(src);
  const suffix = " (copy)";
  return { ...copyOf(src), id: id(), name: src.name.slice(0, MAX_NAME - suffix.length) + suffix };
}

export type SaveResult = { custom?: Layout[]; layout?: Layout; refused?: string };

/** Save the editor's layout: an edited one is replaced in place, a new one is appended. Refused with no slots or no name. */
export function saveDraft(custom: readonly Layout[], draft: Layout): SaveResult {
  if (draft.zones.length === 0) return { refused: "Make at least one slot" };
  if (!draft.name.trim()) return { refused: "Give the layout a name" };
  const layout = validLayout(draft);
  if (!layout) return { refused: "That layout isn't valid" };
  const at = custom.findIndex((l) => l.id === layout.id);
  const next = at >= 0 ? custom.map((l, i) => (i === at ? layout : l)) : [...custom, layout];
  return { custom: next, layout };
}

/** Delete a custom layout. If it was the active one, Auto takes over. Built-ins can't be deleted. */
export function removeCustom(custom: readonly Layout[], active: string, id: string): { custom: Layout[]; active: string } {
  if (!id.startsWith("c-")) return { custom: [...custom], active };
  return { custom: custom.filter((l) => l.id !== id), active: active === id ? AUTO_ID : active };
}

/** The zone spanned by a drag from one cell to another (either direction). */
export function selZone(a: { c: number; r: number }, b: { c: number; r: number }): Zone {
  return { c: Math.min(a.c, b.c), r: Math.min(a.r, b.r), cs: Math.abs(a.c - b.c) + 1, rs: Math.abs(a.r - b.r) + 1 };
}

const round2 = (n: number) => Math.round(n * 100) / 100;

/**
 * Drag the line after track `i` by `dpx` pixels on a canvas `sizePx` long, from the layout as it was when the drag
 * began. Neither neighbor goes below 0.2 fr; their sum is kept; sizes are rounded to 0.01 fr.
 */
export function dragTrack(start: Layout, key: "cols" | "rows", i: number, dpx: number, sizePx: number): Layout {
  const t = start[key];
  if (sizePx <= 0 || i < 0 || i + 1 >= t.length) return start;
  const total = t.reduce((a, b) => a + b, 0);
  const pair = t[i] + t[i + 1];
  const a = round2(Math.max(MIN_FR, Math.min(pair - MIN_FR, t[i] + (dpx / sizePx) * total)));
  const next = [...t];
  next[i] = a;
  next[i + 1] = round2(pair - a);
  return { ...start, [key]: next };
}

/** Where the lines between tracks sit, as percentages of the canvas. */
export function dividerStops(tracks: readonly number[]): number[] {
  const total = tracks.reduce((a, b) => a + b, 0);
  const out: number[] = [];
  let acc = 0;
  for (const f of tracks.slice(0, -1)) {
    acc += f;
    out.push((acc / total) * 100);
  }
  return out;
}

const cells = (cols: number, rows: number): Grid => {
  const zones: Zone[] = [];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) zones.push({ c, r, cs: 1, rs: 1 });
  return { cols: Array<number>(cols).fill(1), rows: Array<number>(rows).fill(1), zones };
};

/** A card's mini preview: dynamic layouts show a sample grid (Auto 2x2, Side by side 3x1, Stacked 1x3). */
export function previewGrid(l: AnyLayout): Grid {
  if (!isDynamic(l)) return { cols: l.cols, rows: l.rows, zones: l.zones };
  return l.dynamic === "auto" ? cells(2, 2) : l.dynamic === "cols" ? cells(3, 1) : cells(1, 3);
}

const DYNAMIC_SUB = { auto: "Fits the window", cols: "One row, as many as fit", rows: "One column, as many as fit" } as const;

/** The line under a card: what it is, and its Ctrl+Alt shortcut for the first nine. */
export function cardSub(l: AnyLayout, index: number): string {
  const what = isDynamic(l) ? DYNAMIC_SUB[l.dynamic] : `${l.zones.length} slot${l.zones.length === 1 ? "" : "s"}`;
  return index < 9 ? `${what} · Ctrl+Alt+${index + 1}` : what;
}
