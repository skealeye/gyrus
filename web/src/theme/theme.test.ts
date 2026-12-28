import { describe, expect, it } from "vitest";
import { BUILTIN_THEMES, TOKEN_NAMES } from "./themes";
import { contrast, deriveVars, minimumContrastFor, mix, onColor, terminalTheme } from "./derive";
import { DEFAULT_SETTINGS, THEME_CACHE_KEY, applyVars, bootVars, loadOutcome, migrateMotion, readSettings, shouldCacheVars, windowBackgroundPatch } from "./settings";
import { MOTION_KEY } from "../ui/motion";

const HEX = /^#[0-9a-f]{6}$/i;
const fakeRoot = () => {
  const set: Record<string, string> = {};
  return { set, root: { style: { setProperty: (k: string, v: string) => { set[k] = v; } } } };
};
const store = (init: Record<string, string> = {}) => {
  const m = { ...init };
  return {
    m,
    getItem: (k: string) => (k in m ? m[k] : null),
    setItem: (k: string, v: string) => { m[k] = v; },
  };
};

describe("themes", () => {
  it("ten built-ins with all tokens", () => {
    expect(BUILTIN_THEMES).toHaveLength(10);
    expect(BUILTIN_THEMES[0].name).toBe("Comfy Dark");
    expect(BUILTIN_THEMES.filter((t) => t.light).map((t) => t.name)).toEqual(["GitHub Light", "Solarized Light"]);
    for (const t of BUILTIN_THEMES) for (const k of TOKEN_NAMES) expect(t[k], `${t.name}.${k}`).toMatch(HEX);
  });

  it("default theme derives today's theme.css values", () => {
    const v = deriveVars(BUILTIN_THEMES[0], { accent: null });
    expect(v).toMatchObject({ "--page": "#1a1b1e", "--well": "#141517", "--card": "#25262b", "--border": "#373a40",
      "--text": "#c1c2c5", "--bright": "#e9ecef", "--muted": "#909296", "--accent": "#228be6",
      "--ok": "#69db7c", "--warn": "#ffc078", "--err": "#ff8787" });
  });
});

describe("deriveVars", () => {
  it("on-accent text meets 4.5:1 for every built-in", () => {
    for (const t of BUILTIN_THEMES) {
      const v = deriveVars(t, { accent: null });
      for (const k of ["accent", "ok", "warn", "err"]) {
        expect(contrast(v[`--on-${k}`], v[`--${k}`]), `${t.name} ${k}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("shadow is black on dark themes and lighter on light themes; on-swatch is fixed ink", () => {
    for (const t of BUILTIN_THEMES) {
      const v = deriveVars(t, { accent: null });
      expect(v["--on-swatch"]).toBe("#101113");
      if (t.light) expect(v["--shadow"], t.name).not.toBe("#000000");
      else expect(v["--shadow"], t.name).toBe("#000000");
    }
  });

  it("Catch up scrim keeps text readable on every built-in", () => {
    for (const t of BUILTIN_THEMES) {
      const v = deriveVars(t, { accent: null });
      const eff = mix(v["--page"], v["--scrim"], 0.85); // the 85% scrim over the page
      for (const k of ["text", "muted", "warn"]) expect(contrast(v[`--${k}`], eff), `${t.name} ${k}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("accent override replaces accent everywhere", () => {
    const t = BUILTIN_THEMES[0];
    const base = deriveVars(t, { accent: null });
    const v = deriveVars(t, { accent: "#e64980" });
    expect(v["--accent"]).toBe("#e64980");
    for (const k of ["--accent-hover", "--accent-soft", "--tint-accent"]) expect(v[k], k).not.toBe(base[k]);
    expect(contrast(v["--on-accent"], v["--accent"])).toBeGreaterThanOrEqual(4.5);
    expect(Object.values(v).some((x) => x.toLowerCase() === "#228be6")).toBe(false);
    expect(v["--ok"]).toBe(base["--ok"]);
  });
});

describe("terminalTheme", () => {
  it("terminal theme readable on light themes", () => {
    for (const t of BUILTIN_THEMES) {
      const th = terminalTheme(deriveVars(t, { accent: null }));
      const bg = th.background!;
      expect(contrast(th.foreground!, bg), `${t.name} fg`).toBeGreaterThanOrEqual(4.5);
      for (const k of ["red", "green", "yellow", "blue", "magenta", "cyan", "white", "brightBlack",
        "brightRed", "brightGreen", "brightYellow", "brightBlue", "brightMagenta", "brightCyan", "brightWhite"] as const) {
        expect(contrast(th[k]!, bg), `${t.name} ${k}`).toBeGreaterThanOrEqual(4.5);
      }
      expect(contrast(th.black!, bg), `${t.name} black`).toBeGreaterThanOrEqual(3);
      expect(th.selectionBackground).toMatch(HEX);
    }
  });

  it("uses an imported scheme as given", () => {
    const th = terminalTheme({ name: "S", background: "#000000", foreground: "#ffffff", black: "#010101", red: "#ff0000",
      green: "#00ff00", yellow: "#ffff00", blue: "#0000ff", purple: "#ff00ff", cyan: "#00ffff", white: "#eeeeee",
      brightBlack: "#111111", brightRed: "#ff1111", brightGreen: "#11ff11", brightYellow: "#ffff11", brightBlue: "#1111ff",
      brightPurple: "#ff11ff", brightCyan: "#11ffff", brightWhite: "#ffffff" });
    expect(th).toMatchObject({ background: "#000000", foreground: "#ffffff", magenta: "#ff00ff", brightMagenta: "#ff11ff" });
  });
});

describe("readSettings", () => {
  it("a saved theme that no longer exists falls back to the default; custom themes still count", () => {
    expect(readSettings({ theme: "Renamed Away" }).theme).toBe(DEFAULT_SETTINGS.theme);
    expect(readSettings({ theme: "Mine", customThemes: [{ ...BUILTIN_THEMES[1], name: "Mine" }] }).theme).toBe("Mine");
  });
  it("fills defaults and drops bad values", () => {
    expect(readSettings(undefined)).toEqual(DEFAULT_SETTINGS);
    expect(readSettings({ unreadable: true })).toEqual(DEFAULT_SETTINGS);
    const s = readSettings({ theme: "Nord", accent: "nope", textSize: "huge", frame: "thin", flash: "yes", monoSize: 9999,
      sound: "ping", pulse: "5m", customThemes: [{ name: "x" }, { ...BUILTIN_THEMES[1], name: "Mine" }],
      onClose: "keep", terminalScheme: 7, newSessionFolder: "C:\work" });
    expect(s).toMatchObject({ theme: "Nord", accent: null, textSize: "normal", frame: "thin", flash: true,
      sound: "ping", pulse: "2m", terminalScheme: null, newSessionFolder: "C:\work" });
    expect(s.monoSize).toBeLessThanOrEqual(32);
    expect(s.customThemes.map((t) => t.name)).toEqual(["Mine"]);
    expect(DEFAULT_SETTINGS).toMatchObject({ theme: "Comfy Dark", accent: null, uiFont: "Segoe UI Variable",
      textSize: "normal", monoFont: "Cascadia Code", frame: "thick", corners: "rounded", density: "compact",
      alert: "pulse", motion: "on", pulse: "2m", sound: null, flash: true, newSessionFolder: null, terminalScheme: null });
  });
});

describe("boot", () => {
  it("boot vars come from the cache", () => {
    const { set, root } = fakeRoot();
    const st = store({ [THEME_CACHE_KEY]: JSON.stringify({ "--page": "#123456", "--accent": "#abcdef", bad: 1 }) });
    expect(bootVars(st, root)).toEqual({ "--page": "#123456", "--accent": "#abcdef" });
    expect(set).toEqual({ "--page": "#123456", "--accent": "#abcdef" });
    const empty = fakeRoot();
    expect(bootVars(store(), empty.root)).toBeNull();
    expect(empty.set).toEqual({});
    expect(bootVars(store({ [THEME_CACHE_KEY]: "{oops" }), empty.root)).toBeNull();
  });

  it("applyVars writes each variable", () => {
    const { set, root } = fakeRoot();
    applyVars({ "--a": "1", "--b": "2" }, root);
    expect(set).toEqual({ "--a": "1", "--b": "2" });
  });
});

describe("motion migration", () => {
  it("motion migrates once", () => {
    const st = store({ [MOTION_KEY]: "reduced" });
    expect(migrateMotion({}, st)).toEqual({ motion: "reduced" });
    expect(migrateMotion({ motion: "on" }, st)).toBeNull(); // already moved in: the old place is not read again
    expect(migrateMotion({}, store())).toBeNull();
    expect(migrateMotion({}, store({ [MOTION_KEY]: "junk" }))).toBeNull();
  });
});

describe("on-color contrast sweep", () => {
  it("on-accent/ok/warn/err meet 4.5:1 for any fill", () => {
    const fills: string[] = [];
    for (let v = 0; v <= 255; v += 5) { const h = v.toString(16).padStart(2, "0"); fills.push(`#${h}${h}${h}`); }
    fills.push("#797979", "#e64980", "#228be6", "#f08c00", "#2f9e44", "#7950f2", "#15aabf", "#fa5252", "#808000", "#008080");
    for (const f of fills) expect(contrast(onColor(f), f), f).toBeGreaterThanOrEqual(4.5);
    const v = deriveVars(BUILTIN_THEMES[0], { accent: "#797979" });
    for (const k of ["accent", "ok", "warn", "err"]) expect(contrast(v[`--on-${k}`], v[`--${k}`])).toBeGreaterThanOrEqual(4.5);
  });
});

describe("unreadable or failed load", () => {
  it("uses session-only defaults and does not touch the cache", () => {
    for (const result of [{ unreadable: true }, new Error("rejected")]) {
      const o = loadOutcome(result, store());
      expect(o).toEqual({ settings: DEFAULT_SETTINGS, sessionOnly: true, patch: null });
    }
    const ok = loadOutcome({ theme: "Nord" }, store({ [MOTION_KEY]: "reduced" }));
    expect(ok).toMatchObject({ sessionOnly: false, patch: { motion: "reduced" } });
    expect(ok.settings.theme).toBe("Nord");
    expect(shouldCacheVars({ sessionOnly: true, previewing: false })).toBe(false);
    expect(shouldCacheVars({ sessionOnly: false, previewing: true })).toBe(false);
    expect(shouldCacheVars({ sessionOnly: false, previewing: false })).toBe(true);
  });
});

describe("minimumContrastFor", () => {
  const byName = (n: string) => BUILTIN_THEMES.find((t) => t.name === n)!;
  it("asks xterm to lift low-contrast cells (Claude's truecolor too) on a light terminal background", () => {
    expect(minimumContrastFor({ background: "#ffffff" })).toBe(4.5);
    expect(minimumContrastFor({ background: "#fdf6e3" })).toBe(4.5); // Solarized Light
    expect(minimumContrastFor(terminalTheme(deriveVars(byName("GitHub Light"), { accent: null })))).toBe(4.5);
    expect(minimumContrastFor(terminalTheme(deriveVars(byName("Solarized Light"), { accent: null })))).toBe(4.5);
  });
  it("leaves colors alone on a dark terminal background", () => {
    expect(minimumContrastFor({ background: "#0c0c0c" })).toBe(1); // Campbell
    expect(minimumContrastFor(terminalTheme(deriveVars(BUILTIN_THEMES[0], { accent: null })))).toBe(1);
  });
  it("treats a missing or odd background as dark", () => {
    expect(minimumContrastFor({})).toBe(1);
    expect(minimumContrastFor({ background: "rgb(1,2,3)" })).toBe(1);
  });
});

describe("windowBackgroundPatch", () => {
  const vars = { "--page": "#f6f8fa", "--accent": "#0969da" };
  const live = { sessionOnly: false, previewing: false };
  it("saves the applied page color when it changed", () => {
    expect(windowBackgroundPatch(vars, null, live)).toEqual({ windowBackground: "#f6f8fa" });
    expect(windowBackgroundPatch(vars, "#0c0d10", live)).toEqual({ windowBackground: "#f6f8fa" });
  });
  it("does nothing when unchanged, while previewing, or session-only", () => {
    expect(windowBackgroundPatch(vars, "#f6f8fa", live)).toBeNull();
    expect(windowBackgroundPatch(vars, "#F6F8FA", live)).toBeNull();
    expect(windowBackgroundPatch(vars, null, { sessionOnly: false, previewing: true })).toBeNull();
    expect(windowBackgroundPatch(vars, null, { sessionOnly: true, previewing: false })).toBeNull();
  });
  it("ignores a page color that isn't #rrggbb", () => {
    expect(windowBackgroundPatch({ "--page": "red" }, null, live)).toBeNull();
    expect(windowBackgroundPatch({}, null, live)).toBeNull();
  });
});

describe("autoSleep setting (v1.0.37)", () => {
  it("defaults to 30 minutes and takes only known choices", () => {
    expect(DEFAULT_SETTINGS.autoSleep).toBe("30m");
    expect(readSettings({ autoSleep: "2h" }).autoSleep).toBe("2h");
    expect(readSettings({ autoSleep: "off" }).autoSleep).toBe("off");
    expect(readSettings({ autoSleep: "5m" }).autoSleep).toBe("30m");
  });
});
