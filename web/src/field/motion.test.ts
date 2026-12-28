import { describe, expect, it } from "vitest";
import { MAX_MORPHING_TILES, SWAP_EASE, moversBetween, onlyCss, shrinkCss, shuffleCss, tooManyToMorph, vtName } from "./motion";

describe("vtName", () => {
  it("is one name per session, shared by its tile and its chip", () => {
    expect(vtName(7)).toBe("s-7");
  });
});

describe("shuffleCss", () => {
  it("lifts the mover over the top and dips the other under it", () => {
    const css = shuffleCss(3, 5);
    expect(css).toContain("::view-transition-group(s-3) { z-index: 3; animation-timing-function: cubic-bezier(.34,1.225,.5,1); }");
    expect(css).toContain("::view-transition-image-pair(s-3) { animation: vt-lift 380ms cubic-bezier(.3,.7,.3,1); }");
    expect(css).toContain("::view-transition-group(s-5) { z-index: 1; animation-timing-function: cubic-bezier(.34,1.225,.5,1); }");
    expect(css).toContain("::view-transition-image-pair(s-5) { animation: vt-dip 380ms cubic-bezier(.3,.7,.3,1); }");
  });
  it("keeps the swap's own travel easing (overshoot .25), apart from the open / minimize bounce", () => {
    expect(SWAP_EASE).toBe("cubic-bezier(.34,1.225,.5,1)");
  });
  it("with no other session, only the mover lifts", () => {
    const css = shuffleCss(3, null);
    expect(css).toContain("vt-lift");
    expect(css).not.toContain("vt-dip");
    // A place (onto an empty slot, a chip included) is no swap: it travels with the open / minimize bounce.
    expect(css).not.toContain("animation-timing-function");
  });
  it("with nobody named, nothing", () => {
    expect(shuffleCss(null, null)).toBe("");
  });
});

describe("shrinkCss", () => {
  it("gives only the shrinking sessions whole-box scaling and a late fade", () => {
    const css = shrinkCss([2, 7]);
    expect(css).toContain("::view-transition-old(s-2), ::view-transition-new(s-2) { height: 100%; object-fit: fill;");
    expect(css).toContain("::view-transition-new(s-7)");
    expect(css).toContain("cubic-bezier(.7, 0, .9, .45)");
    expect(css).not.toContain("(*)");
  });
  it("is empty when nothing shrinks", () => {
    expect(shrinkCss([])).toBe("");
  });
});

describe("what a move names", () => {
  it("morphs up to 8 field tiles, then cross-fades the page instead", () => {
    expect(tooManyToMorph(0)).toBe(false);
    expect(tooManyToMorph(MAX_MORPHING_TILES)).toBe(false);
    expect(tooManyToMorph(MAX_MORPHING_TILES + 1)).toBe(true);
    expect(MAX_MORPHING_TILES).toBe(8);
  });
  it("names only the sessions whose slot changed, entering and leaving the field included", () => {
    // a and b swap; c stays; d leaves the field; e comes onto it
    expect([...moversBetween([1, 2, 3, 4, null], [2, 1, 3, null, 5])].sort()).toEqual([1, 2, 4, 5]);
    expect(moversBetween([1, 2], [1, 2]).size).toBe(0);
  });
  it("a place onto an empty slot moves just that session", () => {
    expect([...moversBetween([1, null, 3], [1, 2, 3])]).toEqual([2]);
  });
  it("renames only the movers: everything else gets view-transition-name none, and a cheap move overrides it", () => {
    const css = onlyCss(new Set([3]));
    expect(css).toContain("html[data-moving][data-vt-only] [data-vtn] { view-transition-name: none; }");
    expect(css).toContain('.tile[data-tile-key="3"]');
    expect(css).toContain('.sl-chip[data-chip-key="3"]');
    expect(css).toContain(":not([data-vt-cheap])");
    expect(onlyCss(new Set())).not.toContain("var(--vtn)");
  });
});
