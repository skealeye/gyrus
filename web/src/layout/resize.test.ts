import { describe, expect, it } from "vitest";
import { BUILTINS, GRID_GAP, MIN_TILE_H, MIN_TILE_W, grid, zonePx, type Grid } from "./layouts";
import { DRAG_MIN, TRACK_MIN_FR, applyTrackFr, clearTrackFr, dividerSegments, dragTracks, readTrackFr, trackKey } from "./resize";
import { fieldState } from "../field/fieldState";

const byId = (id: string) => BUILTINS.find((b) => b.id === id)!;
const sum = (t: number[]) => t.reduce((a, b) => a + b, 0);
const quad = grid(byId("quad"), 1200, 800);

describe("applyTrackFr", () => {
  it("lays saved sizes over the matching axis only", () => {
    const g = applyTrackFr(quad, "quad", { [trackKey("quad", "cols", 2)]: [1, 3] });
    expect(g.cols).toEqual([1, 3]);
    expect(g.rows).toEqual([1, 1]);
    expect(g.zones).toBe(quad.zones);
  });
  it("ignores sizes for another track count, another layout, or out-of-range values", () => {
    expect(applyTrackFr(quad, "quad", { [trackKey("quad", "cols", 3)]: [1, 1, 1] })).toBe(quad);
    expect(applyTrackFr(quad, "side", { [trackKey("quad", "cols", 2)]: [1, 3] })).toBe(quad);
    expect(applyTrackFr(quad, "quad", { [trackKey("quad", "cols", 2)]: [1, 0.01] })).toBe(quad);
    expect(applyTrackFr(quad, "quad", undefined)).toBe(quad);
  });
  it("brings dynamic layout sizes back when the count returns", () => {
    const fr = { [trackKey("auto", "cols", 3)]: [1, 2, 1] };
    expect(applyTrackFr(grid(byId("auto"), 1600, 900), "auto", fr).cols).toEqual([1, 2, 1]);
    expect(applyTrackFr(grid(byId("auto"), 1200, 900), "auto", fr).cols).toEqual([1, 1]);
  });
});

describe("clearTrackFr / readTrackFr", () => {
  it("clears one layout's sizes", () => {
    const fr = { "a|cols:2": [1, 2], "a|rows:2": [1, 2], "b|cols:2": [1, 2] };
    expect(clearTrackFr(fr, "a")).toEqual({ "b|cols:2": [1, 2] });
    expect(clearTrackFr(fr, "z")).toBe(fr);
  });
  it("drops malformed entries", () => {
    expect(readTrackFr({ "a|cols:2": [1, 2], "a|cols:3": [1, 2], "a|diag:2": [1, 2], "a|rows:1": [0.01] })).toEqual({ "a|cols:2": [1, 2] });
    expect(readTrackFr(null)).toEqual({});
  });
});

describe("dragTracks", () => {
  const field = 1010; // two columns of 500 px + a 10 px gap
  it("moves the line by the dragged pixels and keeps the sum", () => {
    const t = dragTracks([1, 1], 0, 100, field, MIN_TILE_W);
    const px = zonePx({ cols: t, rows: [1], zones: [{ c: 0, r: 0, cs: 1, rs: 1 }, { c: 1, r: 0, cs: 1, rs: 1 }] }, field, 400);
    expect(px[0].w).toBeCloseTo(600, 0);
    expect(px[1].w).toBeCloseTo(400, 0);
    expect(sum(t)).toBeCloseTo(2, 3);
  });
  it("stops at the minimum tile size on either side", () => {
    const right = dragTracks([1, 1], 0, 9999, field, MIN_TILE_W);
    expect(right[1] / sum(right) * (field - GRID_GAP)).toBeCloseTo(MIN_TILE_W, 0);
    const left = dragTracks([1, 1], 0, -9999, field, MIN_TILE_W);
    expect(left[0] / sum(left) * (field - GRID_GAP)).toBeCloseTo(MIN_TILE_W, 0);
    const rows = dragTracks([1, 1], 0, 9999, 610, MIN_TILE_H);
    expect(rows[1] / sum(rows) * 600).toBeCloseTo(MIN_TILE_H, 0);
  });
  it("never goes under TRACK_MIN_FR, even with a tiny min", () => {
    const t = dragTracks([1, 1], 0, 9999, 100000, 1);
    expect(t[1]).toBeGreaterThanOrEqual(TRACK_MIN_FR);
    expect(t[0]).toBeGreaterThanOrEqual(TRACK_MIN_FR);
  });
  it("lets a tile that is already too small grow but not shrink", () => {
    const small = dragTracks([1, 1], 0, -50, 400, MIN_TILE_W); // both ~195 px: already under
    expect(small).toEqual([1, 1]);
    expect(dragTracks([1, 1], 0, 50, 400, MIN_TILE_W)).toEqual([1, 1]);
  });
  it("only moves the two tracks either side of the line", () => {
    const t = dragTracks([1, 2, 1], 1, 50, 2020, MIN_TILE_W);
    expect(t[0]).toBe(1);
    expect(t[1]).toBeGreaterThan(2);
    expect(t[2]).toBeLessThan(1);
    expect(sum(t)).toBeCloseTo(4, 3);
  });
  it("ignores a bad line or field", () => {
    const t = [1, 1];
    expect(dragTracks(t, 1, 10, field, 1)).toBe(t);
    expect(dragTracks(t, 0, 10, 0, 1)).toBe(t);
  });
});

describe("dragTracks range (the 1.0.20 'can only make it even' report)", () => {
  // A wide window: Side by side picks floor(1380 / 340) = 4 equal columns of ~337 px, barely over MIN_TILE_W.
  const field = fieldState(1400, 900, false).fieldSize.w;
  const px = (t: number[]) => t.map((f) => (f / sum(t)) * (field - GRID_GAP * (t.length - 1)));
  it("uses the whole window when the sideline is closed", () => {
    expect(field).toBe(1380);
  });
  it("can make one pane much wider than its even share, following the pointer 1:1", () => {
    const even = [1, 1, 1, 1];
    const t = dragTracks(even, 0, 200, field, DRAG_MIN.cols);
    expect(px(t)[0] - px(even)[0]).toBeCloseTo(200, 0);
    expect(sum(t)).toBeCloseTo(4, 3);
  });
  it("can make one pane much narrower than its even share, from any current ratio", () => {
    const t = dragTracks([1, 1, 1, 1], 2, -130, field, DRAG_MIN.cols);
    expect(px(t)[2] - px([1, 1, 1, 1])[2]).toBeCloseTo(-130, 0);
    const again = dragTracks(t, 2, 130, field, DRAG_MIN.cols); // and back
    expect(again.every((f, k) => Math.abs(f - 1) < 1e-3 || k > 3)).toBe(true);
  });
  it("pushes further tracks down to the minimum, not just the neighbour", () => {
    const t = dragTracks([1, 1, 1, 1], 0, 9999, field, DRAG_MIN.cols);
    px(t).slice(1).forEach((w) => expect(w).toBeCloseTo(DRAG_MIN.cols, 0));
    const l = dragTracks([1, 1, 1, 1], 2, -9999, field, DRAG_MIN.cols);
    px(l).slice(0, 3).forEach((w) => expect(w).toBeCloseTo(DRAG_MIN.cols, 0));
  });
  it("two columns reach the minimum from either side", () => {
    expect(px(dragTracks([1, 1], 0, 9999, field, DRAG_MIN.cols))[1]).toBeCloseTo(DRAG_MIN.cols, 0);
    expect(px(dragTracks([1, 1], 0, -9999, field, DRAG_MIN.cols))[0]).toBeCloseTo(DRAG_MIN.cols, 0);
  });
});

describe("dragTracks with a tile spanning several tracks (1.0.21 'left pane can grow more than the right')", () => {
  // Real case: 2 sessions in the dynamic Side by side at 1400 px: 4 columns, tile A on column 0, tile B filling 1..3.
  const field = 1380;
  const even = [1, 1, 1, 1];
  const spans = [{ start: 0, n: 1 }, { start: 1, n: 3 }];
  const px = (t: number[]) => t.map((f) => (f / sum(t)) * (field - GRID_GAP * (t.length - 1)));
  const paneW = (t: number[]) => [px(t)[0], px(t).slice(1).reduce((a, b) => a + b, 0) + 2 * GRID_GAP];
  it("lets the right tile shrink to the minimum, as the left one can", () => {
    const toRight = paneW(dragTracks(even, 0, 9999, field, DRAG_MIN.cols, spans));
    const toLeft = paneW(dragTracks(even, 0, -9999, field, DRAG_MIN.cols, spans));
    expect(toRight[1]).toBeCloseTo(DRAG_MIN.cols, 0);
    expect(toLeft[0]).toBeCloseTo(DRAG_MIN.cols, 0);
    expect(toRight[0] + toRight[1] + GRID_GAP).toBeCloseTo(field, 0);
  });
  it("keeps the old per-track floor when no tile spans the tracks", () => {
    const t = dragTracks(even, 0, 9999, field, DRAG_MIN.cols, [0, 1, 2, 3].map((start) => ({ start, n: 1 })));
    px(t).slice(1).forEach((w) => expect(w).toBeCloseTo(DRAG_MIN.cols, 0));
  });
});

describe("dividerSegments", () => {
  const all = (g: Grid) => g.zones;
  it("has none for single-track axes", () => {
    expect(dividerSegments(grid(byId("side"), 400, 500), all(grid(byId("side"), 400, 500)))).toEqual([]);
    const stacked = grid(byId("stacked"), 800, 800);
    expect(dividerSegments(stacked, stacked.zones).every((s) => s.axis === "rows")).toBe(true);
  });
  it("gives a quad one full-length line each way", () => {
    expect(dividerSegments(quad, quad.zones)).toEqual([{ axis: "cols", i: 0, from: 0, to: 1 }, { axis: "rows", i: 0, from: 0, to: 1 }]);
  });
  it("splits a line where a zone spans across it", () => {
    const qbs = byId("qbs") as Grid;
    const segs = dividerSegments(qbs, qbs.zones);
    // the bar (cols 0-1, row 2) covers the column-0/1 line on row 2
    expect(segs.filter((s) => s.axis === "cols" && s.i === 0)).toEqual([{ axis: "cols", i: 0, from: 0, to: 1 }]);
    // the tall right zone (col 2, rows 0-2) covers the row lines in column 2 only
    expect(segs.filter((s) => s.axis === "rows" && s.i === 0)).toEqual([{ axis: "rows", i: 0, from: 0, to: 1 }]);
    expect(segs.filter((s) => s.axis === "rows" && s.i === 1)).toEqual([{ axis: "rows", i: 1, from: 0, to: 1 }]);
  });
  it("skips empty-looking filled zones", () => {
    expect(dividerSegments(quad, [null, null, null, null])).toEqual([{ axis: "cols", i: 0, from: 0, to: 1 }, { axis: "rows", i: 0, from: 0, to: 1 }]);
  });
});
