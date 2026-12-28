import { describe, expect, it } from "vitest";
import { screenShowsChoice } from "./screen";

// Screens as Claude Code draws them (visible rows, trailing spaces trimmed). The bordered variants are the older look.
const PERMISSION_BOXED = [
  "> run the tests",
  "",
  "● Bash(npm test)",
  "",
  "╭──────────────────────────────────────────────────────────────╮",
  "│ Bash command                                                 │",
  "│                                                              │",
  "│   npm test                                                   │",
  "│   Run the test suite                                         │",
  "│                                                              │",
  "│ Do you want to proceed?                                      │",
  "│ ❯ 1. Yes                                                     │",
  "│   2. Yes, and don't ask again for npm test commands in D:\\App │",
  "│   3. No, and tell Claude what to do differently (esc)        │",
  "╰──────────────────────────────────────────────────────────────╯",
];

const PERMISSION_PLAIN = [
  " Edit file",
  " src/app.ts",
  " Do you want to make this edit to app.ts?",
  " ❯ 1. Yes",
  "   2. Yes, allow all edits during this session (shift+tab)",
  "   3. No, and tell Claude what to do differently (esc)",
  "",
  " Esc to cancel",
];

const ASK_USER_QUESTION = [
  "☐ Approach",
  "",
  "Which approach should I take?",
  "",
  "❯ 1. Refactor first",
  "     Clean up the module, then add the feature",
  "  2. Feature first",
  "     Add it now and refactor later",
  "  3. Type something.",
  "",
  "Enter to select · ↑/↓ to navigate · Esc to cancel",
];

const FOLDER_TRUST = [
  "╭──────────────────────────────────────────────────╮",
  "│ Do you trust the files in this folder?           │",
  "│                                                  │",
  "│ D:\\Git\\NewThing                                  │",
  "│                                                  │",
  "│ Claude Code may read files in this folder.       │",
  "│                                                  │",
  "│ ❯ 1. Yes, proceed                                │",
  "│   2. No, exit                                    │",
  "│                                                  │",
  "│ Enter to confirm · Esc to exit                   │",
  "╰──────────────────────────────────────────────────╯",
];

// Menu rows only, no footer (the footer scrolled off or a version without one): the cursor rule still finds it.
const MENU_ONLY = ["  1. Yes", "❯ 2. No"];

const NUMBERED_ANSWER = [
  "● Here is the plan:",
  "",
  "  1. Add the parser",
  "  2. Wire it to the hub",
  "  3. Write the tests",
  "",
  "╭──────────────────────────────────────╮",
  "│ >                                    │",
  "╰──────────────────────────────────────╯",
  "  ? for shortcuts",
];

const WORKING = [
  "● Reading 3 files…",
  "  ⎿  src/app.ts",
  "",
  "✻ Thinking… (12s · esc to interrupt)",
  "",
  "> ",
];

describe("screenShowsChoice", () => {
  it("finds a permission prompt (boxed)", () => expect(screenShowsChoice(PERMISSION_BOXED)).toBe(true));
  it("finds a permission prompt (plain, with the Esc footer)", () => expect(screenShowsChoice(PERMISSION_PLAIN)).toBe(true));
  it("finds an AskUserQuestion menu", () => expect(screenShowsChoice(ASK_USER_QUESTION)).toBe(true));
  it("finds the folder-trust prompt", () => expect(screenShowsChoice(FOLDER_TRUST)).toBe(true));
  it("finds a bare selection menu by its cursor row", () => expect(screenShowsChoice(MENU_ONLY)).toBe(true));
  it("finds a prompt phrase with no cursor row", () =>
    expect(screenShowsChoice(["", " Do you want to proceed?", ""])).toBe(true));

  it("ignores a numbered list in Claude's answer (no selection cursor)", () =>
    expect(screenShowsChoice(NUMBERED_ANSWER)).toBe(false));
  it("ignores ordinary output while Claude works", () => expect(screenShowsChoice(WORKING)).toBe(false));
  it("ignores a lone cursor-like row with no other option", () =>
    expect(screenShowsChoice(["❯ 1. only one row", "plain text"])).toBe(false));
  it("ignores options whose numbers don't follow on", () =>
    expect(screenShowsChoice(["❯ 1. first", "  7. far away"])).toBe(false));
  it("ignores an empty screen", () => expect(screenShowsChoice([])).toBe(false));
  it("ignores prompt phrases that scrolled far above the bottom", () =>
    expect(screenShowsChoice(["Do you want to proceed?", ...Array.from({ length: 20 }, (_, i) => `line ${i}`)])).toBe(false));
});
