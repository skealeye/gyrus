import { describe, expect, it } from "vitest";
import { matchShortcut } from "../field/shortcuts";
import { SHORTCUTS, TERMINAL_SHORTCUTS } from "./shortcuts";

describe("shortcut table matches handlers", () => {
  it("every app row's sample key press gives that row's action through matchShortcut", () => {
    for (const s of SHORTCUTS) {
      for (const [e, action] of s.samples) expect(matchShortcut(e), `${s.id} ${s.keys}`).toEqual(action);
    }
  });
  it("lists every shortcut the app handles, once", () => {
    const ids = [...SHORTCUTS, ...TERMINAL_SHORTCUTS].map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(SHORTCUTS.map((s) => s.keys)).toEqual(expect.arrayContaining([
      "Ctrl+Shift+K", "Ctrl+Shift+H", "Ctrl+J", "Ctrl+N", "Ctrl+Shift+B", "Ctrl+Shift+L", "Ctrl+Alt+1–9", "Ctrl+,",
    ]));
    expect(TERMINAL_SHORTCUTS.map((s) => s.keys)).toEqual(["Ctrl+scroll", "Ctrl+0"]);
  });
});
