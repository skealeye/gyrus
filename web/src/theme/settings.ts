import { BUILTIN_THEMES, DEFAULT_THEME_NAME, TOKEN_NAMES, type Theme } from "./themes";
import type { TerminalScheme } from "./derive";
import { readSnippets, type Snippet } from "../snippets/model";
import { MOTION_KEY, type MotionPref } from "../ui/motion";
import { AUTO_SLEEP_CHOICES, type AutoSleep } from "../field/sleep";

export const THEME_CACHE_KEY = "gyrus.themeVars";

export type TextSize = "small" | "normal" | "large" | "larger";
export type Settings = {
  theme: string;
  accent: string | null; // null = the theme's own accent
  customThemes: Theme[];
  uiFont: string;
  textSize: TextSize;
  monoFont: string;
  monoSize: number;
  terminalScheme: string | null; // null = match the theme, else the name of an imported scheme
  schemes: TerminalScheme[];
  frame: "thick" | "thin" | "strip";
  corners: "rounded" | "square";
  density: "compact" | "roomy";
  alert: "pulse" | "glow" | "color";
  motion: MotionPref;
  pulse: "30s" | "2m" | "until";
  sound: null | "chime" | "ping" | "knock";
  flash: boolean;
  newSessionFolder: string | null;
  snippets: Snippet[];
  snippetsSeeded: boolean;
  updateCheck: boolean; // Settings > Updates: look for a newer Gyrus once a day
  autoSleep: AutoSleep; // Settings > Sessions: a sideline session idle this long is put to sleep
};

export const DEFAULT_SETTINGS: Settings = {
  theme: DEFAULT_THEME_NAME, accent: null, customThemes: [], uiFont: "Segoe UI Variable", textSize: "normal",
  monoFont: "Cascadia Code", monoSize: 14, terminalScheme: null, schemes: [], frame: "thick", corners: "rounded",
  density: "compact", alert: "pulse", motion: "on", pulse: "2m", sound: null, flash: true, newSessionFolder: null,
  snippets: [], snippetsSeeded: false, updateCheck: true, autoSleep: "30m",
};

const HEX = /^#[0-9a-f]{6}$/i;
const isObj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === "object" && !Array.isArray(x);
const oneOf = <T extends string>(v: unknown, allowed: readonly T[], dflt: T): T => (allowed.includes(v as T) ? (v as T) : dflt);
const str = (v: unknown, dflt: string) => (typeof v === "string" && v.trim() ? v : dflt);

export function validTheme(x: unknown): x is Theme {
  return isObj(x) && typeof x.name === "string" && !!x.name.trim() && typeof x.light === "boolean"
    && TOKEN_NAMES.every((k) => typeof x[k] === "string" && HEX.test(x[k] as string));
}
const SCHEME_COLORS = ["background", "foreground", "black", "red", "green", "yellow", "blue", "purple", "cyan", "white",
  "brightBlack", "brightRed", "brightGreen", "brightYellow", "brightBlue", "brightPurple", "brightCyan", "brightWhite"];
export function validScheme(x: unknown): x is TerminalScheme {
  return isObj(x) && typeof x.name === "string" && !!x.name.trim()
    && SCHEME_COLORS.every((k) => typeof x[k] === "string" && HEX.test(x[k] as string));
}

/** Validates what the desktop api returned; anything missing or wrong falls back to its default. */
export function readSettings(raw: unknown): Settings {
  const r = isObj(raw) ? raw : {};
  const d = DEFAULT_SETTINGS;
  const customThemes = Array.isArray(r.customThemes) ? r.customThemes.filter(validTheme) : [];
  // A theme that no longer exists (renamed or deleted) falls back to the default, so Settings shows a real choice.
  const themeName = str(r.theme, d.theme);
  const knownTheme = BUILTIN_THEMES.some((t) => t.name === themeName) || customThemes.some((t) => t.name === themeName);
  const size = typeof r.monoSize === "number" && Number.isFinite(r.monoSize) ? Math.round(r.monoSize) : d.monoSize;
  return {
    theme: knownTheme ? themeName : d.theme,
    accent: typeof r.accent === "string" && HEX.test(r.accent) ? r.accent : null,
    customThemes,
    uiFont: str(r.uiFont, d.uiFont),
    textSize: oneOf(r.textSize, ["small", "normal", "large", "larger"], d.textSize),
    monoFont: str(r.monoFont, d.monoFont),
    monoSize: Math.max(8, Math.min(32, size)),
    terminalScheme: typeof r.terminalScheme === "string" && r.terminalScheme ? r.terminalScheme : null,
    schemes: Array.isArray(r.schemes) ? r.schemes.filter(validScheme) : [],
    frame: oneOf(r.frame, ["thick", "thin", "strip"], d.frame),
    corners: oneOf(r.corners, ["rounded", "square"], d.corners),
    density: oneOf(r.density, ["compact", "roomy"], d.density),
    alert: oneOf(r.alert, ["pulse", "glow", "color"], d.alert),
    motion: oneOf(r.motion, ["on", "reduced", "system"], d.motion),
    pulse: oneOf(r.pulse, ["30s", "2m", "until"], d.pulse),
    sound: r.sound === null || r.sound === undefined ? null : oneOf<"chime" | "ping" | "knock">(r.sound, ["chime", "ping", "knock"], "chime"),
    flash: typeof r.flash === "boolean" ? r.flash : d.flash,
    newSessionFolder: typeof r.newSessionFolder === "string" && r.newSessionFolder ? r.newSessionFolder : null,
    snippets: readSnippets(r.snippets),
    snippetsSeeded: r.snippetsSeeded === true,
    updateCheck: r.updateCheck !== false,
    autoSleep: oneOf(r.autoSleep, AUTO_SLEEP_CHOICES, d.autoSleep),
  };
}

/** The theme a name refers to (a custom one wins over a built-in of the same name; unknown falls back to the default). */
export function resolveTheme(name: string, custom: Theme[]): Theme {
  return custom.find((t) => t.name === name) ?? BUILTIN_THEMES.find((t) => t.name === name) ?? BUILTIN_THEMES[0];
}

type VarRoot = { style: { setProperty(name: string, value: string): void } };
export function applyVars(vars: Record<string, string>, root: VarRoot = document.documentElement): void {
  for (const [k, v] of Object.entries(vars)) root.style.setProperty(k, v);
}

export function cacheVars(vars: Record<string, string>, storage: Pick<Storage, "setItem"> = window.localStorage): void {
  try {
    storage.setItem(THEME_CACHE_KEY, JSON.stringify(vars));
  } catch {
    // storage unavailable: the next launch just starts from the CSS defaults
  }
}

/** Applies the last theme's variables from the cache before the first paint; null when there is none. */
export function bootVars(storage: Pick<Storage, "getItem"> = window.localStorage, root: VarRoot = document.documentElement): Record<string, string> | null {
  try {
    const raw = JSON.parse(storage.getItem(THEME_CACHE_KEY) ?? "null");
    if (!isObj(raw)) return null;
    const vars: Record<string, string> = {};
    for (const [k, v] of Object.entries(raw)) if (k.startsWith("--") && typeof v === "string") vars[k] = v;
    if (!Object.keys(vars).length) return null;
    applyVars(vars, root);
    return vars;
  } catch {
    return null;
  }
}

/** The one-time move of the motion setting from localStorage: a patch while settings has none yet, else null. */
export function migrateMotion(raw: unknown, storage: Pick<Storage, "getItem"> = window.localStorage): { motion: MotionPref } | null {
  if (isObj(raw) && raw.motion !== undefined) return null;
  try {
    const v = storage.getItem(MOTION_KEY);
    return v === "on" || v === "reduced" || v === "system" ? { motion: v } : null;
  } catch {
    return null;
  }
}

/**
 * What the first settings() answer means: `{unreadable:true}` or a rejected call (an Error) gives defaults for this
 * session only (no saving, no cache overwrite); otherwise the validated settings plus any motion migration patch.
 */
export function loadOutcome(result: unknown, storage?: Pick<Storage, "getItem">): { settings: Settings; sessionOnly: boolean; patch: { motion: MotionPref } | null } {
  if (result instanceof Error || (isObj(result) && result.unreadable === true)) {
    return { settings: DEFAULT_SETTINGS, sessionOnly: true, patch: null };
  }
  const patch = migrateMotion(result, storage);
  return { settings: readSettings({ ...(isObj(result) ? result : {}), ...patch }), sessionOnly: false, patch };
}

/** The theme cache keeps the user's real look: never written while previewing or in a session-only run. */
export const shouldCacheVars = (o: { sessionOnly: boolean; previewing: boolean }) => !o.sessionOnly && !o.previewing;

/**
 * The settings.json patch that keeps the native window's background (read by Python at launch) in step with the
 * applied page color, or null: only when it changed, never while previewing or session-only.
 */
export function windowBackgroundPatch(vars: Record<string, string>, saved: string | null, o: { sessionOnly: boolean; previewing: boolean }): { windowBackground: string } | null {
  const page = vars["--page"];
  if (!shouldCacheVars(o) || typeof page !== "string" || !HEX.test(page)) return null;
  return saved !== null && saved.toLowerCase() === page.toLowerCase() ? null : { windowBackground: page };
}

/** The windowBackground stored in a settings() answer, or null. */
export const savedWindowBackground = (raw: unknown): string | null =>
  isObj(raw) && typeof raw.windowBackground === "string" ? raw.windowBackground : null;
