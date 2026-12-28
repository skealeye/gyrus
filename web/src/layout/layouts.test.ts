import { describe, expect, it } from "vitest";
import { BUILTINS, MIN_TILE_H, MIN_TILE_W, MINIMIZE_H, MINIMIZE_W, addZone, evenSizes, fillCells, grid, removeZone, resizeTrack, setTrackCount, usableZones, validLayout, zonePx, type Layout } from "./layouts";

const base: Layout = { id: "c-1", name: "T", cols: [1, 1], rows: [1, 1], zones: [{ c: 0, r: 0, cs: 1, rs: 1 }] };
const byId = (id: string) => BUILTINS.find((b) => b.id === id)!;

describe("grid", () => {
  it("auto picks 3x2, 2x2 and one column", () => {
    const a = (w: number, h: number) => grid(byId("auto"), w, h);
    expect([a(1600, 900).cols.length, a(1600, 900).rows.length]).toEqual([3, 2]);
    expect([a(1200, 760).cols.length, a(1200, 760).rows.length]).toEqual([2, 2]);
    expect(a(500, 900).cols.length).toBe(1);
    expect(a(1600, 900).zones).toHaveLength(6);
  });
  it("side by side and stacked are one row / one column, max 4", () => {
    expect(grid(byId("side"), 1600, 900).cols).toHaveLength(4);
    expect(grid(byId("side"), 1600, 900).rows).toHaveLength(1);
    expect(grid(byId("stacked"), 1600, 1000).rows).toHaveLength(4);
    expect(grid(byId("stacked"), 1600, 900).cols).toHaveLength(1);
    expect(grid(byId("side"), 500, 900).cols).toHaveLength(1);
  });
  it("every built-in gives at least one in-bounds zone at every size", () => {
    for (const b of BUILTINS)
      for (const [w, h] of [[1600, 900], [1200, 760], [500, 900]]) {
        const g = grid(b, w, h);
        expect(g.zones.length).toBeGreaterThan(0);
        for (const z of g.zones) {
          expect(z.c + z.cs).toBeLessThanOrEqual(g.cols.length);
          expect(z.r + z.rs).toBeLessThanOrEqual(g.rows.length);
        }
      }
  });
  it("fixed built-ins pass through", () => {
    expect(grid(byId("quad"), 500, 500).zones).toHaveLength(4);
    expect(grid(byId("main2"), 500, 500).zones).toHaveLength(3);
    expect(grid(byId("qbs"), 500, 500).zones).toHaveLength(6);
    expect(grid(byId("priority"), 500, 500).cols).toEqual([1, 2, 1]);
  });
});

describe("validLayout", () => {
  it("accepts a good layout and sorts zones row then column", () => {
    const v = validLayout({ ...base, zones: [{ c: 1, r: 1, cs: 1, rs: 1 }, { c: 1, r: 0, cs: 1, rs: 1 }, { c: 0, r: 0, cs: 1, rs: 1 }] });
    expect(v!.zones.map((z) => [z.r, z.c])).toEqual([[0, 0], [0, 1], [1, 1]]);
  });
  it("trims the name", () => expect(validLayout({ ...base, name: "  Hi  " })!.name).toBe("Hi"));
  it.each([
    ["non-object", 5],
    ["0 columns", { ...base, cols: [] }],
    ["7 columns", { ...base, cols: [1, 1, 1, 1, 1, 1, 1] }],
    ["fr too small", { ...base, cols: [0.1, 1] }],
    ["fr too big", { ...base, rows: [1, 21] }],
    ["no zones", { ...base, zones: [] }],
    ["out of bounds", { ...base, zones: [{ c: 1, r: 0, cs: 2, rs: 1 }] }],
    ["zero span", { ...base, zones: [{ c: 0, r: 0, cs: 0, rs: 1 }] }],
    ["overlap", { ...base, zones: [{ c: 0, r: 0, cs: 2, rs: 1 }, { c: 1, r: 0, cs: 1, rs: 1 }] }],
    ["500-char name", { ...base, name: "x".repeat(500) }],
    ["empty name", { ...base, name: "  " }],
    ["bad id", { ...base, id: "quad" }],
  ])("rejects %s", (_n, x) => expect(validLayout(x)).toBeNull());
});

describe("editor operations", () => {
  it("addZone replaces overlapping zones", () => {
    const l = addZone(base, { c: 0, r: 0, cs: 2, rs: 1 });
    expect(l.zones).toEqual([{ c: 0, r: 0, cs: 2, rs: 1 }]);
    expect(addZone(l, { c: 1, r: 1, cs: 1, rs: 1 }).zones).toHaveLength(2);
  });
  it("removeZone drops by index", () => {
    expect(removeZone(fillCells(base), 0).zones).toHaveLength(3);
  });
  it("setTrackCount clips spans and drops zones outside", () => {
    const l: Layout = { ...base, zones: [{ c: 0, r: 0, cs: 2, rs: 1 }, { c: 1, r: 1, cs: 1, rs: 1 }] };
    const s = setTrackCount(l, "cols", 1);
    expect(s.cols).toEqual([1]);
    expect(s.zones).toEqual([{ c: 0, r: 0, cs: 1, rs: 1 }]);
    expect(setTrackCount(base, "rows", 3).rows).toEqual([1, 1, 1]);
    expect(setTrackCount(base, "cols", 9).cols).toHaveLength(6);
  });
  it("resizeTrack moves the border, keeps the sum and clamps at 0.2", () => {
    expect(resizeTrack(base, "cols", 0, 0.5).cols).toEqual([1.5, 0.5]);
    const c = resizeTrack(base, "cols", 0, 5);
    expect(c.cols[1]).toBeCloseTo(0.2);
    expect(c.cols[0] + c.cols[1]).toBeCloseTo(2);
    expect(resizeTrack(base, "cols", 0, -5).cols[0]).toBeCloseTo(0.2);
  });
  it("fillCells and evenSizes", () => {
    expect(fillCells(base).zones).toHaveLength(4);
    expect(evenSizes({ ...base, cols: [3, 1] }).cols).toEqual([1, 1]);
  });
});

describe("minimum tile size", () => {
  it("is 320 x 220", () => expect([MIN_TILE_W, MIN_TILE_H]).toEqual([320, 220]));
  it("zonePx splits fr tracks after the 10 px gaps and adds the gaps a span covers", () => {
    const quad = grid(byId("quad"), 1010, 610);
    expect(zonePx(quad, 1010, 610)).toEqual([{ w: 500, h: 300 }, { w: 500, h: 300 }, { w: 500, h: 300 }, { w: 500, h: 300 }]);
    const main2 = grid(byId("main2"), 1010, 610); // cols 3:2 of 1000 px = 600 + 400; the big slot spans both rows
    expect(zonePx(main2, 1010, 610)).toEqual([{ w: 600, h: 610 }, { w: 400, h: 300 }, { w: 400, h: 300 }]);
  });
  it("minimizes only below 200 x 140, well under the dynamic-layout minimum", () => {
    expect([MINIMIZE_W, MINIMIZE_H]).toEqual([200, 140]);
    const quad = grid(byId("quad"), 1000, 600);
    expect(usableZones(quad, 1000, 600)).toEqual([true, true, true, true]);
    expect(usableZones(quad, 640, 600)).toEqual([true, true, true, true]); // 315 px wide: narrow but kept
    expect(usableZones(quad, 400, 600)).toEqual([false, false, false, false]); // 195 px wide
    expect(usableZones(quad, 1000, 280)).toEqual([false, false, false, false]); // 135 px tall
    expect(usableZones(quad, 410, 290)).toEqual([true, true, true, true]); // exactly 200 x 140
    const main2 = grid(byId("main2"), 480, 600); // 282 + 188: the right column is too narrow
    expect(usableZones(main2, 480, 600)).toEqual([true, false, false]);
  });
  it("dynamic layouts never make a slot under the minimum when the field can hold one", () => {
    for (const b of BUILTINS.filter((l) => "dynamic" in l))
      for (let w = 320; w <= 2600; w += 37)
        for (let h = 220; h <= 1500; h += 41) {
          const g = grid(b, w, h);
          expect(usableZones(g, w, h).every(Boolean), `${b.id} ${w}x${h}`).toBe(true);
        }
  });
  it("a dynamic layout in a field smaller than one tile has one unusable slot", () => {
    const g = grid(byId("auto"), 190, 130);
    expect(g.zones).toHaveLength(1);
    expect(usableZones(g, 190, 130)).toEqual([false]);
  });
});
