import { describe, expect, it } from "vitest";
import { empty, fit, focus, land, place, promote, toSideline, type Placement } from "../layout/placement";
import { BUILTINS } from "../layout/layouts";
import {
  FIELD_PAD, FIELD_GAP, NARROW_PX, SIDELINE_H, SIDELINE_W, TOPBAR_H, fieldState, gridArea, layoutById, renderOrder,
  mostRecentOnField, savedPinned, savedSlots, sidelineOrder, togglePin,
} from "./fieldState";

const tiles = (...keys: number[]) => keys.map((key) => ({ key, cwd: `C:/p/${key}`, name: `t${key}` }));

describe("fieldState", () => {
  it("docks the sideline left at 640 px and wider, across the top below", () => {
    expect(fieldState(NARROW_PX, 800, true).dock).toBe("left");
    expect(fieldState(NARROW_PX - 1, 800, true).dock).toBe("top");
  });
  it("takes the open sideline's 170 px column off the field width", () => {
    const open = fieldState(1200, 800, true).fieldSize;
    const closed = fieldState(1200, 800, false).fieldSize;
    expect(closed.w).toBe(1200 - 2 * FIELD_PAD);
    expect(open.w).toBe(closed.w - SIDELINE_W - FIELD_GAP);
    expect(open.h).toBe(closed.h);
    expect(closed.h).toBe(800 - TOPBAR_H - 2 * FIELD_PAD);
  });
  it("takes the open sideline's 34 px row off the field height when narrow", () => {
    const open = fieldState(500, 800, true).fieldSize;
    const closed = fieldState(500, 800, false).fieldSize;
    expect(open.w).toBe(closed.w);
    expect(open.h).toBe(closed.h - SIDELINE_H - FIELD_GAP);
  });
  it("never reports a negative field", () => {
    const f = fieldState(10, 10, true).fieldSize;
    expect(f.w).toBeGreaterThanOrEqual(0);
    expect(f.h).toBeGreaterThanOrEqual(0);
  });
});

describe("renderOrder", () => {
  it("is the open order and no placement change reorders it (Review Focus 1)", () => {
    const ts = tiles(0, 1, 2, 3, 4);
    let p: Placement = empty();
    for (const t of ts) p = land(p, t.key, 2, "auto").p;
    const before = renderOrder(ts, p);
    expect(before).toEqual([0, 1, 2, 3, 4]);
    p = promote(p, 0, 2, "auto").p;
    expect(renderOrder(ts, p)).toEqual(before);
    p = place(p, 2, 1).p;
    expect(renderOrder(ts, p)).toEqual(before);
    p = place(p, 2, 0).p; // field to field swap
    expect(renderOrder(ts, p)).toEqual(before);
    p = toSideline(p, 2).p;
    expect(renderOrder(ts, p)).toEqual(before);
  });
});

describe("sidelineOrder", () => {
  it("lists only sessions off the field, waiting first, then open order", () => {
    let p = empty();
    p = land(p, 0, 1, "auto").p;
    const order = sidelineOrder([0, 1, 2, 3, 4], p, (k) => k === 3 || k === 4);
    expect(order).toEqual([3, 4, 1, 2]);
    expect(sidelineOrder([0], p, () => false)).toEqual([]);
  });
});

describe("togglePin", () => {
  it("pins and unpins a field session, never a sideline one", () => {
    let p = land(empty(), 0, 2, "auto").p;
    p = togglePin(p, 0);
    expect(p.pinned.has(0)).toBe(true);
    expect(togglePin(p, 0).pinned.has(0)).toBe(false);
    expect(togglePin(p, 9).pinned.has(9)).toBe(false);
  });
});

describe("saved slots and pins", () => {
  const sessions = (...xs: [number, string][]) => xs.map(([key, cwd]) => ({ key, cwd }));
  it("records each open folder's slot by normcase(folder), first session in open order wins", () => {
    let p = empty();
    p = land(p, 0, 3, "auto").p;
    p = land(p, 1, 3, "auto").p;
    p = land(p, 2, 3, "auto").p;
    p = place(p, 0, 2).p; // swap 0 and 2
    const s = savedSlots({}, sessions([0, "C:/Work/A"], [1, "C:\\Work\\B"], [2, "C:/Work/A"]), p);
    expect(s).toEqual({ "c:\\work\\a": 2, "c:\\work\\b": 1 });
  });
  it("keeps closed folders, drops folders whose sessions are all on the sideline", () => {
    let p = land(empty(), 0, 2, "auto").p;
    p = land(p, 1, 2, "auto").p;
    p = toSideline(p, 1).p;
    const s = savedSlots({ "c:\\gone": 1, "c:\\b": 1 }, sessions([0, "C:/a"], [1, "C:/b"]), p);
    expect(s).toEqual({ "c:\\gone": 1, "c:\\a": 0 });
  });
  it("a session bumped by an Auto shrink keeps its folder's slot and pin", () => {
    let p = empty();
    for (const k of [0, 1, 2, 3]) p = land(p, k, 4, "auto").p;
    for (const k of [3, 0, 1]) p = togglePin(p, k);
    p = focus(focus(p, 0).p, 1).p; // pins leave last, then the least recently used: 2 and 3 go, bumped
    p = fit(p, 2).p;
    expect(p.bumped).toEqual([2, 3]);
    const ss = sessions([0, "C:/a"], [1, "C:/b"], [2, "C:/c"], [3, "C:/d"]);
    expect(savedSlots({}, ss, p)).toEqual({ "c:\\a": 0, "c:\\b": 1, "c:\\c": 2, "c:\\d": 3 });
    expect(savedPinned([], ss, p).sort()).toEqual(["c:\\a", "c:\\b", "c:\\d"]);
  });
  it("pins follow open folders and keep closed ones", () => {
    let p = land(empty(), 0, 2, "auto").p;
    p = land(p, 1, 2, "auto").p;
    p = togglePin(p, 0);
    expect(savedPinned(["c:\\gone", "c:\\b"], sessions([0, "C:/a"], [1, "C:/b"]), p).sort()).toEqual(["c:\\a", "c:\\gone"]);
  });
});

describe("layoutById and gridArea", () => {
  it("finds built-ins and custom layouts, falling back to Auto", () => {
    const c = { id: "c-1", name: "Mine", cols: [1], rows: [1], zones: [{ c: 0, r: 0, cs: 1, rs: 1 }] };
    expect(layoutById([c], "quad").id).toBe("quad");
    expect(layoutById([c], "c-1")).toBe(c);
    expect(layoutById([], "c-missing")).toBe(BUILTINS[0]);
  });
  it("turns a zone into a CSS grid-area", () => {
    expect(gridArea({ c: 1, r: 0, cs: 2, rs: 3 })).toBe("1 / 2 / span 3 / span 2");
  });
});

describe("mostRecentOnField", () => {
  it("picks the field session used most recently, skipping one key", () => {
    let p = empty();
    for (const k of [0, 1, 2]) p = land(p, k, 2, "auto").p; // 2 evicts 0
    expect(mostRecentOnField(p)).toBe(2);
    expect(mostRecentOnField(p, 2)).toBe(1);
    expect(mostRecentOnField(toSideline(toSideline(p, 1).p, 2).p)).toBeNull();
  });
});
