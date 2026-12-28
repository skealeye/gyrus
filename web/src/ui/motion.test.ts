import { describe, expect, it } from "vitest";
import { DEFAULT_MOTION, MOTION_KEY, readMotionPref, resolveMotion } from "./motion";

describe("resolveMotion", () => {
  it.each([
    ["on", true, "on"], ["on", false, "on"],
    ["reduced", true, "reduced"], ["reduced", false, "reduced"],
    ["system", true, "reduced"], ["system", false, "on"],
  ] as const)("%s with systemReduced=%s -> %s", (pref, sys, want) => {
    expect(resolveMotion(pref, sys)).toBe(want);
  });
});

describe("readMotionPref", () => {
  const store = (v: string | null) => ({ getItem: (k: string) => (k === MOTION_KEY ? v : null) });
  it("defaults to on", () => {
    expect(DEFAULT_MOTION).toBe("on");
    expect(readMotionPref(store(null))).toBe("on");
  });
  it("reads a stored value and ignores junk", () => {
    expect(readMotionPref(store("reduced"))).toBe("reduced");
    expect(readMotionPref(store("system"))).toBe("system");
    expect(readMotionPref(store("bogus"))).toBe("on");
  });
  it("survives a throwing storage", () => {
    expect(readMotionPref({ getItem: () => { throw new Error("x"); } })).toBe("on");
  });
});
