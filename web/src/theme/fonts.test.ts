import { describe, it, expect } from "vitest";
import { DEFAULT_SETTINGS } from "./settings";
import { textScale, fontVars, monoStack, uiStack, zoomStep, remeasureTerminal, whenFontLoaded, fontUsable, zoomTile, resetZoom, tileFontSize, MIN_FONT, MAX_FONT } from "./fonts";

describe("text scale values", () => {
  it("maps each text size to its scale", () => {
    expect(textScale("small")).toBe(0.9);
    expect(textScale("normal")).toBe(1);
    expect(textScale("large")).toBe(1.15);
    expect(textScale("larger")).toBe(1.3);
  });
  it("builds the font variables from settings, with fallbacks", () => {
    const v = fontVars({ ...DEFAULT_SETTINGS, textSize: "large", uiFont: "Inter", monoFont: "JetBrains Mono" });
    expect(v["--text-scale"]).toBe("1.15");
    expect(v["--font-ui"]).toBe(uiStack("Inter"));
    expect(v["--font-ui"]).toMatch(/^"Inter", "Segoe UI", system-ui, sans-serif$/);
    expect(v["--font-mono"]).toBe(monoStack("JetBrains Mono"));
    expect(monoStack("JetBrains Mono")).toMatch(/^"JetBrains Mono", /);
  });
  it("does not duplicate the family when it is already a fallback, and quotes safely", () => {
    expect(uiStack("Segoe UI")).toBe('"Segoe UI", system-ui, sans-serif');
    expect(uiStack('Bad"; x: y')).not.toContain('"; x');
  });
});

describe("zoomStep clamps", () => {
  it("scrolling up grows, down shrinks", () => {
    expect(zoomStep(14, -100)).toBe(15);
    expect(zoomStep(14, 100)).toBe(13);
  });
  it("stays within 8 to 32", () => {
    expect(zoomStep(MAX_FONT, -100)).toBe(32);
    expect(zoomStep(MIN_FONT, 100)).toBe(8);
    expect(MIN_FONT).toBe(8);
    expect(MAX_FONT).toBe(32);
  });
  it("a zero delta changes nothing", () => expect(zoomStep(14, 0)).toBe(14));
});

describe("zoom is per tile", () => {
  it("zooming one tile leaves the others alone and the setting untouched", () => {
    let m = zoomTile({}, "a", -100, 14);
    expect(tileFontSize(14, m, "a")).toBe(15);
    expect(tileFontSize(14, m, "b")).toBe(14);
    m = zoomTile(m, "a", -100, 14);
    expect(tileFontSize(14, m, "a")).toBe(16);
    expect(tileFontSize(14, m, "b")).toBe(14);
  });
  it("is an offset on top of the setting: a changed setting moves every tile", () => {
    const m = zoomTile({}, "a", -100, 14);
    expect(tileFontSize(18, m, "a")).toBe(19);
    expect(tileFontSize(18, m, "b")).toBe(18);
  });
  it("clamps the effective size and does not mutate the old map", () => {
    const m0 = {};
    const m = zoomTile(m0, "a", -100, 32);
    expect(tileFontSize(32, m, "a")).toBe(32);
    expect(m0).toEqual({});
  });
  it("reset clears only that tile", () => {
    let m = zoomTile(zoomTile({}, "a", -100, 14), "b", 100, 14);
    m = resetZoom(m, "a");
    expect(tileFontSize(14, m, "a")).toBe(14);
    expect(tileFontSize(14, m, "b")).toBe(13);
  });
});

describe("font load refit", () => {
  it("asks the font set to load the stack at the size, then reports loaded", async () => {
    const calls: string[] = [];
    const fonts = { load: async (spec: string) => { calls.push(spec); return []; } };
    await expect(whenFontLoaded(fonts, 14, '"Cascadia Code", monospace')).resolves.toBe(true);
    expect(calls).toEqual(['14px "Cascadia Code", monospace']);
  });
  it("reports false (no refit needed) when loading fails or the browser has no font set", async () => {
    await expect(whenFontLoaded({ load: async () => { throw new Error("x"); } }, 14, "a")).resolves.toBe(false);
    await expect(whenFontLoaded(undefined, 14, "a")).resolves.toBe(false);
  });
});

describe("font usable", () => {
  it("asks the font set whether the stack at that size is loaded", () => {
    const seen: string[] = [];
    const fonts = { check: (spec: string) => (seen.push(spec), true) };
    expect(fontUsable(fonts, 14, '"Cascadia Code", monospace')).toBe(true);
    expect(seen).toEqual(['14px "Cascadia Code", monospace']);
  });
  it("is false while a bundled face is still loading", () => {
    expect(fontUsable({ check: () => false }, 14, "x")).toBe(false);
  });
  it("is true when there is nothing to wait for: no font set, no check, or a spec it rejects", () => {
    expect(fontUsable(undefined, 14, "x")).toBe(true);
    expect(fontUsable({}, 14, "x")).toBe(true);
    expect(fontUsable({ check: () => { throw new SyntaxError("bad"); } }, 14, "x")).toBe(true);
  });
});

describe("forced re-measure", () => {
  it("changes the family to something else before restoring it, then fits", () => {
    const seen: (string | undefined)[] = [];
    let value: string | undefined = "F";
    const term = { options: { get fontFamily() { return value; }, set fontFamily(v: string | undefined) { seen.push(v); value = v; } } };
    const order: string[] = [];
    remeasureTerminal(term, "F", () => order.push(`fit after ${seen.length} sets, family ${value}`));
    expect(seen).toHaveLength(2);
    expect(seen[0]).not.toBe("F"); // xterm ignores a set to the unchanged value, so this must differ
    expect(seen[1]).toBe("F");
    expect(order).toEqual(["fit after 2 sets, family F"]);
  });
});
