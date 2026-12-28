import { describe, expect, it } from "vitest";
import { isCtrlEnter, NEWLINE_SEQUENCE } from "./terminalKeys";

const k = (key: string, m: { ctrl?: boolean; shift?: boolean; alt?: boolean; meta?: boolean; type?: string } = {}) => ({
  key, ctrlKey: !!m.ctrl, shiftKey: !!m.shift, altKey: !!m.alt, metaKey: !!m.meta, type: m.type ?? "keydown",
});

describe("isCtrlEnter", () => {
  it("matches only Ctrl+Enter keydown", () => {
    expect(isCtrlEnter(k("Enter", { ctrl: true }))).toBe(true);
    expect(isCtrlEnter(k("Enter", { ctrl: true, type: "keyup" }))).toBe(false);
    expect(isCtrlEnter(k("Enter"))).toBe(false);
    expect(isCtrlEnter(k("Enter", { ctrl: true, shift: true }))).toBe(false);
    expect(isCtrlEnter(k("j", { ctrl: true }))).toBe(false);
  });
  it("writes ESC+CR", () => expect(NEWLINE_SEQUENCE).toBe("\x1b\r"));
});
