import { describe, expect, it } from "vitest";
import { shouldRestoreFocus } from "./focus";
describe("shouldRestoreFocus", () => {
  it("never restores after an outside-pointer dismissal", () => {
    expect(shouldRestoreFocus("outside", "body")).toBe(false);
    expect(shouldRestoreFocus("outside", "menu")).toBe(false);
  });
  it("restores after Esc or an action only if focus is still on body or in the closing menu", () => {
    for (const r of ["escape", "action"] as const) {
      expect(shouldRestoreFocus(r, "body")).toBe(true);
      expect(shouldRestoreFocus(r, "menu")).toBe(true);
      expect(shouldRestoreFocus(r, "other")).toBe(false);
    }
  });
});

import { focusSelector } from "./focus";
describe("focusSelector", () => {
  it("targets the terminal whenever it is shown", () => {
    expect(focusSelector(true)).toBe(".xterm-helper-textarea");
  });
  it("targets the Conversation input box when the terminal is hidden", () => {
    expect(focusSelector(false)).toBe(".convo-input textarea");
  });
});
