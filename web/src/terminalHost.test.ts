import { describe, expect, it } from "vitest";
import { HOST_STYLE, PAD_STYLE } from "./TerminalPane";

// FitAddon sizes the terminal from its parent's computed height and width. Under box-sizing: border-box those
// include the parent's padding, so a padded host gets up to a row too many and the bottom one is clipped.
describe("terminal host box", () => {
  it("the element xterm opens in has no padding or border (FitAddon would count them as room for rows)", () => {
    expect(HOST_STYLE).not.toHaveProperty("padding");
    expect(HOST_STYLE).not.toHaveProperty("border");
    expect(HOST_STYLE).toMatchObject({ width: "100%", height: "100%" });
  });
  it("the gap around the terminal is on a wrapper outside it", () => {
    expect(PAD_STYLE).toMatchObject({ padding: 6, boxSizing: "border-box", width: "100%", height: "100%" });
  });
});
