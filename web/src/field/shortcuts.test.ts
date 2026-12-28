import { describe, expect, it } from "vitest";
import { matchShortcut } from "./shortcuts";

const k = (key: string, mods: { ctrl?: boolean; shift?: boolean; alt?: boolean; meta?: boolean } = {}) => ({
  key, ctrlKey: !!mods.ctrl, shiftKey: !!mods.shift, altKey: !!mods.alt, metaKey: !!mods.meta,
});

describe("matchShortcut", () => {
  it("maps every Gyrus shortcut", () => {
    expect(matchShortcut(k("B", { ctrl: true, shift: true }))).toBe("sideline");
    expect(matchShortcut(k("b", { ctrl: true, shift: true }))).toBe("sideline"); // Caps Lock
    expect(matchShortcut(k("L", { ctrl: true, shift: true }))).toBe("gallery");
    expect(matchShortcut(k("j", { ctrl: true }))).toBe("nextWaiting");
    expect(matchShortcut(k("J", { ctrl: true }))).toBe("nextWaiting");
    expect(matchShortcut(k("n", { ctrl: true }))).toBe("newSession");
    expect(matchShortcut(k("Escape", { shift: true }))).toBe("closeView");
    expect(matchShortcut(k("K", { ctrl: true, shift: true }))).toBe("catchUp");
    expect(matchShortcut(k("k", { ctrl: true, shift: true }))).toBe("catchUp"); // Caps Lock
    expect(matchShortcut(k("H", { ctrl: true, shift: true }))).toBe("catchUpHistory");
    expect(matchShortcut(k("h", { ctrl: true, shift: true }))).toBe("catchUpHistory");
    for (let n = 1; n <= 9; n++) expect(matchShortcut(k(String(n), { ctrl: true, alt: true }))).toEqual({ layout: n });
    expect(matchShortcut(k(",", { ctrl: true }))).toBe("settings");
  });

  it("lets Claude's keys reach the terminal", () => {
    expect(matchShortcut(k("b", { ctrl: true }))).toBeNull();
    expect(matchShortcut(k("l", { ctrl: true }))).toBeNull();
    for (let n = 1; n <= 9; n++) expect(matchShortcut(k(String(n), { ctrl: true }))).toBeNull();
    expect(matchShortcut(k("X", { ctrl: true, shift: true }))).toBeNull();
    expect(matchShortcut(k("J", { ctrl: true, shift: true }))).toBeNull();
    expect(matchShortcut(k("N", { ctrl: true, shift: true }))).toBeNull();
    expect(matchShortcut(k("Escape"))).toBeNull();
    expect(matchShortcut(k("Escape", { ctrl: true, shift: true }))).toBeNull();
    expect(matchShortcut(k("j"))).toBeNull();
  });

  it("leaves plain Ctrl+K and Ctrl+H to Claude (delete to end of line, backspace)", () => {
    expect(matchShortcut(k("k", { ctrl: true }))).toBeNull();
    expect(matchShortcut(k("h", { ctrl: true }))).toBeNull();
    expect(matchShortcut(k("K", { ctrl: true, shift: true, alt: true }))).toBeNull();
    expect(matchShortcut(k("H", { ctrl: true, alt: true }))).toBeNull();
    expect(matchShortcut(k("K", { shift: true }))).toBeNull();
  });

  it("needs exactly the listed modifiers", () => {
    expect(matchShortcut(k("j", { ctrl: true, alt: true }))).toBeNull();
    expect(matchShortcut(k("j", { ctrl: true, meta: true }))).toBeNull();
    expect(matchShortcut(k("B", { ctrl: true, shift: true, alt: true }))).toBeNull();
    expect(matchShortcut(k("1", { ctrl: true, alt: true, shift: true }))).toBeNull();
    expect(matchShortcut(k("0", { ctrl: true, alt: true }))).toBeNull();
    // AltGr arrives as Ctrl+Alt: a character typed with it (here "{" on a German layout) must not pick a layout.
    expect(matchShortcut(k("{", { ctrl: true, alt: true }))).toBeNull();
  });
});
