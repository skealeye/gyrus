import { describe, expect, it } from "vitest";
import css from "./Tile.css?raw";

// A grid tile exactly fills the grid when few tiles are open. If the focus bounce scales it above 1 it overflows the
// grid's padding, the grid briefly gets a scrollbar, every column narrows, and every terminal refits and resizes its pty.
describe("tile-bounce keyframes", () => {
  const body = css.match(/@keyframes tile-bounce\s*\{([\s\S]*?\})\s*\}/)?.[1] ?? "";
  it("exist", () => expect(body).not.toBe(""));
  it("never scale the tile above its grid box", () => {
    const scales = [...body.matchAll(/scale\(([\d.]+)\)/g)].map((m) => Number(m[1]));
    expect(scales.length).toBeGreaterThan(0);
    for (const s of scales) expect(s).toBeLessThanOrEqual(1);
  });
  it("dip gently: v0.4.4 cut the v0.4.2 amplitude by 20% (0.9875 / 0.996 became 0.99 / 0.9968)", () => {
    const scales = [...body.matchAll(/scale\(([\d.]+)\)/g)].map((m) => Number(m[1]));
    expect(scales).toEqual([1, 0.99, 1, 0.9968]);
  });
  it("use an easing that cannot overshoot past the keyframe values", () => {
    const rule = css.match(/\.tile\[data-focused\]\s*\{[^}]*animation:\s*tile-bounce[^;]*;/)?.[0] ?? "";
    expect(rule).not.toBe("");
    const bez = rule.match(/cubic-bezier\(([^)]*)\)/);
    if (bez) {
      const [, y1, , y2] = bez[1].split(",").map(Number);
      expect(Math.max(y1, y2)).toBeLessThanOrEqual(1);
      expect(Math.min(y1, y2)).toBeGreaterThanOrEqual(0);
    }
  });
});
