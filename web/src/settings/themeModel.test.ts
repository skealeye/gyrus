import { describe, expect, it } from "vitest";
import { BUILTIN_THEMES, TOKEN_NAMES, type Theme } from "../theme/themes";
import { deriveVars } from "../theme/derive";
import { resolveTheme } from "../theme/settings";
import { deleteTheme, duplicateTheme, parseThemeFile, renameTheme, shownTheme, stepPreview, themeFile, themeFileName, uniqueName } from "./themeModel";

const dark = BUILTIN_THEMES[0];
const tokyo = BUILTIN_THEMES.find((t) => t.name === "Tokyo Night")!;

describe("theme preview", () => {
  it("preview restores", () => {
    const applied = dark.name;
    // hover previews; leaving the grid restores
    let s = stepPreview(null, { type: "hover", name: "Dracula" }, applied);
    expect(shownTheme(applied, s.previewing)).toBe("Dracula");
    s = stepPreview(s.previewing, { type: "leave" }, applied);
    expect(s.previewing).toBeNull();
    expect(shownTheme(applied, s.previewing)).toBe(applied);

    // Esc while previewing restores first and keeps the page/popover open; a second Esc closes it
    s = stepPreview(null, { type: "hover", name: "Nord" }, applied);
    s = stepPreview(s.previewing, { type: "escape" }, applied);
    expect(s).toEqual({ previewing: null });
    s = stepPreview(s.previewing, { type: "escape" }, applied);
    expect(s).toEqual({ previewing: null, close: true });

    // a click applies and stops previewing
    s = stepPreview("Nord", { type: "pick", name: "Nord" }, applied);
    expect(s).toEqual({ previewing: null, apply: "Nord" });

    // hovering the applied theme previews nothing (so Esc closes at once)
    expect(stepPreview("Nord", { type: "hover", name: applied }, applied).previewing).toBeNull();
  });

  it("restores exactly the applied look, accent override included", () => {
    const accent = "#f06595";
    const vars = (name: string) => deriveVars(resolveTheme(name, []), { accent });
    const before = vars(shownTheme(dark.name, null));
    let s = stepPreview(null, { type: "hover", name: tokyo.name }, dark.name);
    expect(vars(shownTheme(dark.name, s.previewing))).not.toEqual(before);
    expect(vars(shownTheme(dark.name, s.previewing))["--accent"]).toBe(accent); // previews keep the global accent
    s = stepPreview(s.previewing, { type: "escape" }, dark.name);
    expect(vars(shownTheme(dark.name, s.previewing))).toEqual(before);
  });
});

describe("theme files", () => {
  const good = { name: "Mine", light: false, ...Object.fromEntries(TOKEN_NAMES.map((k) => [k, dark[k]])) } as Theme;

  it("theme import validates", () => {
    const ok = parseThemeFile(JSON.stringify(good), []);
    expect(ok).toEqual({ theme: good });

    const bad = (x: unknown) => parseThemeFile(typeof x === "string" ? x : JSON.stringify(x), []);
    expect(bad("not json {")).toHaveProperty("error");
    expect(bad([good])).toHaveProperty("error");
    expect(bad({ ...good, name: "" })).toHaveProperty("error");
    expect(bad({ ...good, name: "   " })).toHaveProperty("error");
    expect(bad({ ...good, name: 7 })).toHaveProperty("error");
    expect(bad({ ...good, light: "no" })).toHaveProperty("error");
    expect(bad({ ...good, accent: "#12345" })).toHaveProperty("error");
    expect(bad({ ...good, accent: "red" })).toHaveProperty("error");
    expect(bad({ ...good, accent: "#12345g" })).toHaveProperty("error");
    const missing: Record<string, unknown> = { ...good };
    delete missing.err;
    expect((bad(missing) as { error: string }).error).toMatch(/err/);
    expect((bad({ ...good, warn: "#zzz" }) as { error: string }).error).toMatch(/warn/);
  });

  it("an imported name that clashes gets a unique one; extra keys are dropped", () => {
    const r = parseThemeFile(JSON.stringify({ ...good, name: "Dracula", from: "x", extra: 1 }), [{ ...good, name: "Dracula 2" }]);
    expect("theme" in r && r.theme.name).toBe("Dracula 3");
    expect("theme" in r && Object.keys(r.theme).sort()).toEqual(["light", "name", ...TOKEN_NAMES].sort());
  });

  it("exports the file format and a safe file name", () => {
    const custom: Theme = { ...good, name: "My: theme?", from: "Comfy Dark" };
    expect(JSON.parse(themeFile(custom))).toEqual({ ...good, name: "My: theme?" });
    expect(themeFileName(custom)).toBe("My- theme-.gyrus-theme.json");
    expect(parseThemeFile(themeFile(dark), [])).toHaveProperty("theme");
  });
});

describe("custom themes", () => {
  it("unique names count up", () => {
    expect(uniqueName("Nord copy", [])).toBe("Nord copy");
    expect(uniqueName("Nord copy", [{ ...dark, name: "Nord copy" }])).toBe("Nord copy 2");
    expect(uniqueName("Nord", [])).toBe("Nord 2"); // built-ins count as taken
  });

  it("duplicate makes '<name> copy' and remembers the built-in it came from", () => {
    const a = duplicateTheme(tokyo, []);
    expect(a).toMatchObject({ name: "Tokyo Night copy", from: "Tokyo Night", accent: tokyo.accent });
    const b = duplicateTheme(tokyo, [a]);
    expect(b.name).toBe("Tokyo Night copy 2");
    expect(duplicateTheme(a, [a, b])).toMatchObject({ name: "Tokyo Night copy copy", from: "Tokyo Night" });
  });

  it("rename keeps names unique and follows the applied theme", () => {
    const a = duplicateTheme(tokyo, []);
    const b = duplicateTheme(tokyo, [a]);
    const r = renameTheme([a, b], a.name, a.name, "Tokyo Night copy 2");
    expect(r.customThemes.map((t) => t.name)).toEqual(["Tokyo Night copy 3", "Tokyo Night copy 2"]);
    expect(r.theme).toBe("Tokyo Night copy 3");
    expect(renameTheme([a], dark.name, a.name, "  ").customThemes[0].name).toBe(a.name); // blank: unchanged
    expect(renameTheme([a], dark.name, a.name, "Fresh").theme).toBe(dark.name); // another theme is applied: it stays
  });

  it("deleting the applied custom theme falls back to the built-in it was copied from, or the default", () => {
    const a = duplicateTheme(tokyo, []);
    expect(deleteTheme([a], a.name, a.name)).toEqual({ customThemes: [], theme: "Tokyo Night" });
    const imported: Theme = { ...a, name: "Imported", from: undefined };
    expect(deleteTheme([imported], "Imported", "Imported")).toEqual({ customThemes: [], theme: dark.name });
    expect(deleteTheme([a, imported], "Imported", a.name)).toEqual({ customThemes: [imported], theme: "Imported" });
  });
});
