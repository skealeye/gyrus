import { describe, expect, it } from "vitest";
import { matchSettings, visibleSections, type SettingEntry } from "./search";

const entries: SettingEntry[] = [
  { id: "theme", section: "appearance", label: "Theme", help: "Click a theme to apply it across the whole app." },
  { id: "fonts", section: "appearance", label: "Fonts", help: "Ctrl+scroll over a tile zooms only that tile's terminal." },
  { id: "sound", section: "alerts", label: "Play a sound", help: "When a session needs you." },
  { id: "close", section: "sessions", label: "When closing", help: "Ask, keep sessions running, or close all." },
];

describe("matchSettings", () => {
  it("search matches labels and help", () => {
    expect(matchSettings("theme", entries)).toEqual(["theme"]);
    expect(matchSettings("SOUND", entries)).toEqual(["sound"]); // case-insensitive
    expect(matchSettings("zooms", entries)).toEqual(["fonts"]); // help text
    expect(matchSettings("  apply  ", entries)).toEqual(["theme"]);
    expect(matchSettings("tile terminal", entries)).toEqual(["fonts"]); // every word, anywhere
    expect(matchSettings("tile sound", entries)).toEqual([]);
    expect(matchSettings("nothing like this", entries)).toEqual([]);
  });

  it("an empty query shows everything", () => {
    expect(matchSettings("", entries)).toEqual(["theme", "fonts", "sound", "close"]);
    expect(matchSettings("   ", entries)).toEqual(["theme", "fonts", "sound", "close"]);
  });

  it("hides sections with nothing visible", () => {
    const ids = ["appearance", "alerts", "sessions", "shortcuts"];
    expect(visibleSections("sound", ids, entries)).toEqual(["alerts"]);
    expect(visibleSections("theme", ids, entries)).toEqual(["appearance"]);
    expect(visibleSections("", ids, entries)).toEqual(ids); // no search: every section, even one with no entries yet
  });
});
