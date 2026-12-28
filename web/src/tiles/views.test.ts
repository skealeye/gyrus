import { describe, expect, it } from "vitest";
import { nextView, openView, shouldRefocusOnViewChange, terminalVisible, viewOf } from "./views";

describe("views", () => {
  it("nextView opens and closes", () => {
    expect(nextView("grid", "popout")).toBe("popout");
    expect(nextView("grid", "fullscreen")).toBe("fullscreen");
    expect(nextView("popout", "fullscreen")).toBe("fullscreen");
    expect(nextView("popout", "close")).toBe("grid");
    expect(nextView("fullscreen", "close")).toBe("grid");
    expect(nextView("grid", "close")).toBe("grid");
  });
  it("opening a second view returns the first to grid", () => {
    let s = openView(null, 1, "popout");
    expect(viewOf(s, 1)).toBe("popout");
    s = openView(s, 2, "fullscreen");
    expect(viewOf(s, 1)).toBe("grid");
    expect(viewOf(s, 2)).toBe("fullscreen");
    s = openView(s, 2, "close");
    expect(s).toBeNull();
    expect(viewOf(s, 2)).toBe("grid");
  });
  it("terminalVisible: hidden in Conversation mode on the field only", () => {
    expect(terminalVisible("conversation", "grid")).toBe(false);
    expect(terminalVisible("terminal", "grid")).toBe(true);
    expect(terminalVisible("conversation", "popout")).toBe(true);
    expect(terminalVisible("conversation", "fullscreen")).toBe(true);
  });
  it("shouldRefocusOnViewChange only for the focused tile on a real change", () => {
    expect(shouldRefocusOnViewChange(true, "grid", "popout")).toBe(true);
    expect(shouldRefocusOnViewChange(true, "fullscreen", "grid")).toBe(true);
    expect(shouldRefocusOnViewChange(false, "fullscreen", "grid")).toBe(false);
    expect(shouldRefocusOnViewChange(true, "grid", "grid")).toBe(false);
  });
});
