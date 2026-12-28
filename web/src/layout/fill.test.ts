import { describe, expect, it } from "vitest";
import { fillZones } from "./fill";
import { BUILTINS, grid, type Grid, type Zone } from "./layouts";

const z = (c: number, r: number, cs = 1, rs = 1): Zone => ({ c, r, cs, rs });
const g = (id: string): Grid => grid(BUILTINS.find((b) => b.id === id)!, 1600, 900);
const occ = (n: number, ...on: number[]) => Array.from({ length: n }, (_, i) => on.includes(i));

/** Every shown zone is inside the grid and no two overlap; every cell is covered at most once. */
function sane(grid: Grid, shown: (Zone | null)[]) {
  const cells = new Set<string>();
  for (const s of shown) {
    if (!s) continue;
    expect(s.c).toBeGreaterThanOrEqual(0);
    expect(s.r).toBeGreaterThanOrEqual(0);
    expect(s.c + s.cs).toBeLessThanOrEqual(grid.cols.length);
    expect(s.r + s.rs).toBeLessThanOrEqual(grid.rows.length);
    for (let c = s.c; c < s.c + s.cs; c++)
      for (let r = s.r; r < s.r + s.rs; r++) {
        expect(cells.has(`${c},${r}`)).toBe(false);
        cells.add(`${c},${r}`);
      }
  }
}

describe("fillZones", () => {
  it("Quad with the top row taken: each fills its column", () => {
    const q = g("quad");
    const s = fillZones(q, occ(4, 0, 1));
    expect(s).toEqual([z(0, 0, 1, 2), z(1, 0, 1, 2), null, null]);
    sane(q, s);
  });
  it("Quad with only slot 1 fills everything", () => {
    const q = g("quad");
    expect(fillZones(q, occ(4, 0))).toEqual([z(0, 0, 2, 2), null, null, null]);
  });
  it("Quad with the diagonal taken: each grows to a half, deterministically", () => {
    const q = g("quad");
    const s = fillZones(q, occ(4, 0, 3));
    expect(s).toEqual([z(0, 0, 2, 1), null, null, z(0, 1, 2, 1)]);
    expect(fillZones(q, occ(4, 0, 3))).toEqual(s);
    sane(q, s);
  });
  it("Quad with three taken: the one beside the gap takes it", () => {
    const q = g("quad");
    const s = fillZones(q, occ(4, 0, 1, 2));
    expect(s).toEqual([z(0, 0), z(1, 0, 1, 2), z(0, 1), null]);
  });
  it("Main + 2 with only the big slot fills the whole width", () => {
    const m = g("main2");
    expect(fillZones(m, occ(3, 0))).toEqual([z(0, 0, 2, 2), null, null]);
  });
  it("Main + 2 with the big slot and the top right: the top right takes the bottom", () => {
    const m = g("main2");
    expect(fillZones(m, occ(3, 0, 1))).toEqual([z(0, 0, 1, 2), z(1, 0, 1, 2), null]);
  });
  it("Quad + bar + side: the tall side alone fills everything", () => {
    const q = g("qbs");
    expect(fillZones(q, occ(6, 2))).toEqual([null, null, z(0, 0, 3, 3), null, null, null]);
  });
  it("Quad + bar + side: the bar grows up through the 2x2 when only it and the side are taken", () => {
    const q = g("qbs");
    const s = fillZones(q, occ(6, 2, 5));
    expect(s).toEqual([null, null, z(2, 0, 1, 3), null, null, z(0, 0, 2, 3)]);
    sane(q, s);
  });
  it("Quad + bar + side: every combination is sane and leaves no fillable gap", () => {
    const q = g("qbs");
    for (let m = 0; m < 64; m++) {
      const o = occ(6, ...[0, 1, 2, 3, 4, 5].filter((i) => m & (1 << i)));
      const s = fillZones(q, o);
      sane(q, s);
      o.forEach((on, i) => { if (on) expect(s[i]).not.toBeNull(); });
    }
  });
  it("every built-in at every occupancy is sane", () => {
    for (const b of BUILTINS) {
      const gr = grid(b, 1600, 900);
      const n = gr.zones.length;
      for (let m = 0; m < 1 << n; m++) {
        const o = Array.from({ length: n }, (_, i) => !!(m & (1 << i)));
        const s = fillZones(gr, o);
        sane(gr, s);
        if (o.some(Boolean)) expect(s.filter(Boolean).length).toBeLessThanOrEqual(n);
      }
    }
  });
  it("nothing taken, or everything taken: the grid as drawn", () => {
    const q = g("quad");
    expect(fillZones(q, occ(4))).toEqual(q.zones);
    expect(fillZones(q, occ(4, 0, 1, 2, 3))).toEqual(q.zones);
  });
  it("an empty slot that can't merge stays shown", () => {
    // 3 columns; the middle one empty between two taken ones that are taller than it.
    const gr: Grid = { cols: [1, 1, 1], rows: [1, 1], zones: [z(0, 0, 1, 2), z(1, 0), z(2, 0, 1, 2), z(1, 1)] };
    const s = fillZones(gr, [true, false, true, true]);
    // slot 3 (bottom middle) grows up into slot 1.
    expect(s).toEqual([z(0, 0, 1, 2), null, z(2, 0, 1, 2), z(1, 0, 1, 2)]);
    // Both middle slots empty: the first side column takes the whole middle column.
    expect(fillZones(gr, [true, false, true, false])).toEqual([z(0, 0, 2, 2), null, z(2, 0, 1, 2), null]);
    // A pinwheel: no neighbor of the empty center can grow into it as a rectangle, so it stays shown.
    const pin: Grid = { cols: [1, 1, 1], rows: [1, 1, 1], zones: [z(0, 0, 2, 1), z(2, 0, 1, 2), z(0, 1, 1, 2), z(1, 1), z(1, 2, 2, 1)] };
    expect(fillZones(pin, [true, true, true, false, true])).toEqual(pin.zones);
  });
});
