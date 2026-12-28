import { describe, expect, it } from "vitest";
import { BUILTINS, type Layout } from "./layouts";
import {
  cardSub, dividerStops, dragTrack, draftFor, galleryOrder, isCustom, nextCustomId, previewGrid, removeCustom, saveDraft, selZone,
} from "./galleryModel";

const mine: Layout = { id: "c-100", name: "Mine", cols: [1, 1], rows: [1], zones: [{ c: 0, r: 0, cs: 1, rs: 1 }] };
const byId = (id: string) => BUILTINS.find((b) => b.id === id)!;

describe("galleryOrder", () => {
  it("is the built-ins, then the custom layouts in saved order", () => {
    const two = { ...mine, id: "c-200", name: "Two" };
    expect(galleryOrder([mine, two]).map((l) => l.id)).toEqual([...BUILTINS.map((b) => b.id), "c-100", "c-200"]);
    expect(galleryOrder([])).toEqual(BUILTINS);
  });
});

describe("nextCustomId", () => {
  it("is c- plus the time, made unique against existing ids", () => {
    expect(nextCustomId([], 1234)).toBe("c-1234");
    expect(nextCustomId(["c-1234"], 1234)).toBe("c-1234-2");
    expect(nextCustomId(["c-1234", "c-1234-2"], 1234)).toBe("c-1234-3");
    expect(isCustom({ id: nextCustomId([], 5) })).toBe(true);
    expect(isCustom(byId("quad"))).toBe(false);
  });
});

describe("draftFor", () => {
  it("edits a custom layout as itself (a copy of the data)", () => {
    const d = draftFor(mine, [mine], 9);
    expect(d).toEqual(mine);
    d.cols.push(1);
    expect(mine.cols).toEqual([1, 1]);
  });
  it("edits a built-in as a copy with a new id and '(copy)' name", () => {
    const d = draftFor(byId("main2") as Layout, [mine], 9);
    expect(d.id).toBe("c-9");
    expect(d.name).toBe("Main + 2 (copy)");
    expect(d.zones).toHaveLength(3);
    expect(byId("main2")).toMatchObject({ id: "main2", name: "Main + 2" });
  });
  it("keeps a copy's name within 40 characters", () => {
    const long = { ...mine, id: "c-1", name: "x".repeat(40) };
    expect(draftFor({ ...long, id: "quad" }, [], 1).name.length).toBeLessThanOrEqual(40);
  });
  it("starts a new layout as 3x2 with no slots", () => {
    const d = draftFor(null, [mine], 7);
    expect(d).toEqual({ id: "c-7", name: "My layout", cols: [1, 1, 1], rows: [1, 1], zones: [] });
  });
});

describe("saveDraft", () => {
  it("refuses a layout with no slots", () => {
    expect(saveDraft([mine], { ...mine, zones: [] }).refused).toBe("Make at least one slot");
  });
  it("refuses an empty name", () => {
    expect(saveDraft([mine], { ...mine, name: "   " }).refused).toBe("Give the layout a name");
  });
  it("replaces an edited layout in place, trimmed and with zones sorted", () => {
    const other = { ...mine, id: "c-200" };
    const edited = { ...mine, name: "  Renamed  ", zones: [{ c: 1, r: 0, cs: 1, rs: 1 }, { c: 0, r: 0, cs: 1, rs: 1 }] };
    const r = saveDraft([mine, other], edited);
    expect(r.refused).toBeUndefined();
    expect(r.custom!.map((l) => l.id)).toEqual(["c-100", "c-200"]);
    expect(r.layout!.name).toBe("Renamed");
    expect(r.layout!.zones.map((z) => z.c)).toEqual([0, 1]);
  });
  it("appends a new layout", () => {
    const r = saveDraft([mine], { ...mine, id: "c-300" });
    expect(r.custom!.map((l) => l.id)).toEqual(["c-100", "c-300"]);
  });
});

describe("removeCustom", () => {
  it("deletes a layout; the active one falls back to Auto", () => {
    expect(removeCustom([mine], "c-100", "c-100")).toEqual({ custom: [], active: "auto" });
    expect(removeCustom([mine], "quad", "c-100")).toEqual({ custom: [], active: "quad" });
  });
  it("never deletes a built-in", () => {
    expect(removeCustom([mine], "quad", "quad")).toEqual({ custom: [mine], active: "quad" });
  });
});

describe("selZone", () => {
  it("spans the two corners in either direction", () => {
    expect(selZone({ c: 2, r: 1 }, { c: 0, r: 0 })).toEqual({ c: 0, r: 0, cs: 3, rs: 2 });
    expect(selZone({ c: 1, r: 1 }, { c: 1, r: 1 })).toEqual({ c: 1, r: 1, cs: 1, rs: 1 });
  });
});

describe("dragTrack", () => {
  const l: Layout = { ...mine, cols: [1, 1], rows: [1] };
  it("moves the line by the dragged share of the canvas, keeping the sum", () => {
    const d = dragTrack(l, "cols", 0, 100, 400); // a quarter of 2fr = 0.5fr
    expect(d.cols).toEqual([1.5, 0.5]);
  });
  it("stops at 0.2 fr", () => {
    expect(dragTrack(l, "cols", 0, 1000, 400).cols).toEqual([1.8, 0.2]);
    expect(dragTrack(l, "cols", 0, -1000, 400).cols).toEqual([0.2, 1.8]);
  });
  it("rounds to two decimals and ignores a zero-size canvas", () => {
    expect(dragTrack(l, "cols", 0, 1, 3).cols).toEqual([1.67, 0.33]);
    expect(dragTrack(l, "cols", 0, 50, 0)).toBe(l);
  });
});

describe("dividerStops", () => {
  it("puts a line between each pair of tracks, as a percentage", () => {
    expect(dividerStops([1, 1])).toEqual([50]);
    expect(dividerStops([1, 2, 1])).toEqual([25, 75]);
    expect(dividerStops([3])).toEqual([]);
  });
});

describe("previewGrid and cardSub", () => {
  it("previews dynamic layouts with a sample grid and fixed ones as drawn", () => {
    expect(previewGrid(byId("auto")).zones).toHaveLength(4);
    expect(previewGrid(byId("side"))).toMatchObject({ cols: [1, 1, 1], rows: [1] });
    expect(previewGrid(byId("stacked"))).toMatchObject({ cols: [1], rows: [1, 1, 1] });
    expect(previewGrid(byId("main2")).cols).toEqual([3, 2]);
  });
  it("describes the layout and its shortcut (first nine only)", () => {
    expect(cardSub(byId("auto"), 0)).toBe("Fits the window · Ctrl+Alt+1");
    expect(cardSub(byId("quad"), 3)).toBe("4 slots · Ctrl+Alt+4");
    expect(cardSub(mine, 9)).toBe("1 slot");
  });
});
