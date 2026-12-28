import { describe, it, expect } from "vitest";
import { DEFAULT_SETTINGS } from "../theme/settings";
import { applyStyleAttrs, bootStyles, cacheStyles, styleAttrs } from "./styles";

describe("styles", () => {
  it("styles map to data attributes", () => {
    expect(styleAttrs(DEFAULT_SETTINGS)).toEqual({ "data-frame": "thick", "data-corners": "rounded", "data-density": "compact", "data-alert": "pulse" });
    expect(styleAttrs({ ...DEFAULT_SETTINGS, frame: "strip", corners: "square", density: "roomy", alert: "glow" }))
      .toEqual({ "data-frame": "strip", "data-corners": "square", "data-density": "roomy", "data-alert": "glow" });
  });
  it("applies them to the root element", () => {
    const set: Record<string, string> = {};
    applyStyleAttrs({ ...DEFAULT_SETTINGS, frame: "thin", alert: "color" }, { setAttribute: (k, v) => { set[k] = v; } });
    expect(set).toEqual({ "data-frame": "thin", "data-corners": "rounded", "data-density": "compact", "data-alert": "color" });
  });
  it("caches the attributes for the next first paint and ignores junk", () => {
    const store: Record<string, string> = {};
    const storage = { setItem: (k: string, v: string) => { store[k] = v; }, getItem: (k: string) => store[k] ?? null };
    cacheStyles({ ...DEFAULT_SETTINGS, frame: "strip" }, storage);
    const set: Record<string, string> = {};
    bootStyles(storage, { setAttribute: (k, v) => { set[k] = v; } });
    expect(set["data-frame"]).toBe("strip");
    store["gyrus.styles"] = JSON.stringify({ "data-frame": "bogus", "data-x": "1" });
    const set2: Record<string, string> = {};
    bootStyles(storage, { setAttribute: (k, v) => { set2[k] = v; } });
    expect(set2).toEqual({});
  });
});
