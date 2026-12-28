import { describe, expect, it } from "vitest";
import { DEFAULT_LAYOUTS, readSaved, savedUnreadable } from "./savedLayouts";

describe("readSaved", () => {
  it("falls back to the defaults for anything that isn't a state", () => {
    expect(readSaved(null)).toEqual(DEFAULT_LAYOUTS);
    expect(readSaved("x")).toEqual(DEFAULT_LAYOUTS);
    expect(readSaved({ active: 3, sidelineOpen: "no", swapOut: "sometimes", slots: [1], pinned: "a", fill: "yes" })).toEqual(DEFAULT_LAYOUTS);
  });
  it("keeps valid fields and drops bad entries", () => {
    const good = { id: "c-1", name: "Mine", cols: [1], rows: [1], zones: [{ c: 0, r: 0, cs: 1, rs: 1 }] };
    const s = readSaved({
      custom: [good, { id: "bad" }], active: "c-1", sidelineOpen: false, swapOut: "manual", fill: false,
      slots: { "c:\\a": 2, "c:\\b": -1, "c:\\c": 1.5 }, pinned: ["c:\\a", 4],
    });
    expect(s).toEqual({ custom: [good], active: "c-1", sidelineOpen: false, swapOut: "manual", fill: false, trackFr: {}, slots: { "c:\\a": 2 }, pinned: ["c:\\a"] });
  });
});

describe("trackFr", () => {
  it("keeps well-formed divider sizes and drops the rest", () => {
    const s = readSaved({ trackFr: { "quad|cols:2": [1, 3], "quad|cols:3": [1, 1], "quad|rows:2": [1, 0.01], x: [1] } });
    expect(s.trackFr).toEqual({ "quad|cols:2": [1, 3] });
    expect(readSaved({ trackFr: [1] }).trackFr).toEqual({});
  });
});

describe("fill empty slots", () => {
  it("is on by default and when missing", () => {
    expect(DEFAULT_LAYOUTS.fill).toBe(true);
    expect(readSaved({}).fill).toBe(true);
    expect(readSaved({ fill: true }).fill).toBe(true);
    expect(readSaved({ fill: false }).fill).toBe(false);
  });
});

describe("savedUnreadable", () => {
  it("is true only for the store's unreadable marker", () => {
    expect(savedUnreadable({ unreadable: true })).toBe(true);
    expect(savedUnreadable({ ...DEFAULT_LAYOUTS })).toBe(false);
    expect(savedUnreadable(null)).toBe(false);
    expect(savedUnreadable({ unreadable: "yes" })).toBe(false);
  });
});
