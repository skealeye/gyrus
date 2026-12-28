import { BUILTIN_THEMES, DEFAULT_THEME_NAME, TOKEN_NAMES, type Theme } from "../theme/themes";

// --- Hover preview ----------------------------------------------------------------------------------------
// One state machine for the Theme card and the theme chip's popover: hover previews, leaving restores, a click
// applies, and Esc restores first (a second Esc closes the page or the popover).

export type PreviewEvent = { type: "hover"; name: string } | { type: "leave" } | { type: "escape" } | { type: "pick"; name: string };
export type PreviewStep = { previewing: string | null; apply?: string; close?: boolean };

export function stepPreview(previewing: string | null, e: PreviewEvent, applied: string): PreviewStep {
  switch (e.type) {
    case "hover": return { previewing: e.name === applied ? null : e.name };
    case "leave": return { previewing: null };
    case "escape": return previewing !== null ? { previewing: null } : { previewing: null, close: true };
    case "pick": return { previewing: null, apply: e.name };
  }
}

/** The theme on screen: the previewed one, else the applied one. */
export const shownTheme = (applied: string, previewing: string | null) => previewing ?? applied;

// --- Custom themes ----------------------------------------------------------------------------------------

const isBuiltin = (name: string) => BUILTIN_THEMES.some((t) => t.name === name);

/** `base`, or `base 2`, `base 3`… so it matches no built-in and no custom theme ("X copy 2" taken → "X copy 3"). */
export function uniqueName(base: string, custom: Theme[]): string {
  const taken = new Set([...BUILTIN_THEMES, ...custom].map((t) => t.name));
  if (!taken.has(base)) return base;
  const m = /^(.*\S) (\d+)$/.exec(base);
  const stem = m ? m[1] : base;
  for (let n = m ? Number(m[2]) + 1 : 2; ; n++) if (!taken.has(`${stem} ${n}`)) return `${stem} ${n}`;
}

/** Duplicate and edit: a copy named "<name> copy" that remembers the built-in it came from. */
export function duplicateTheme(src: Theme, custom: Theme[]): Theme {
  const from = isBuiltin(src.name) && !custom.some((t) => t.name === src.name) ? src.name : src.from;
  return { ...pick(src), name: uniqueName(`${src.name} copy`, custom), from };
}

/** Renames a custom theme (a blank name changes nothing); the applied theme follows it. */
export function renameTheme(custom: Theme[], applied: string, oldName: string, newName: string): { customThemes: Theme[]; theme: string } {
  const trimmed = newName.trim();
  if (!trimmed || trimmed === oldName) return { customThemes: custom, theme: applied };
  const name = uniqueName(trimmed, custom.filter((t) => t.name !== oldName));
  return { customThemes: custom.map((t) => (t.name === oldName ? { ...t, name } : t)), theme: applied === oldName ? name : applied };
}

/** Deletes a custom theme. If it was applied: the built-in it was copied from, else the default. */
export function deleteTheme(custom: Theme[], applied: string, name: string): { customThemes: Theme[]; theme: string } {
  const gone = custom.find((t) => t.name === name);
  const customThemes = custom.filter((t) => t.name !== name);
  if (applied !== name) return { customThemes, theme: applied };
  return { customThemes, theme: gone?.from && isBuiltin(gone.from) ? gone.from : DEFAULT_THEME_NAME };
}

/** Changes one token of a custom theme. */
export function setToken(custom: Theme[], name: string, token: (typeof TOKEN_NAMES)[number], value: string): Theme[] {
  return custom.map((t) => (t.name === name ? { ...t, [token]: value } : t));
}

// --- Theme files: JSON with name, light and the 12 tokens -------------------------------------------------------

const HEX = /^#[0-9a-f]{6}$/i;
/** Only the file format's keys, in its order. */
const pick = (t: Theme): Theme => ({ name: t.name, light: t.light, ...Object.fromEntries(TOKEN_NAMES.map((k) => [k, t[k]])) }) as Theme;

export const themeFile = (t: Theme) => `${JSON.stringify(pick(t), null, 2)}\n`;
/** `<name>.gyrus-theme.json`, with characters Windows won't take in a file name replaced. */
export const themeFileName = (t: Theme) => `${t.name.replace(/[\\/:*?"<>|]/g, "-").trim() || "theme"}.gyrus-theme.json`;

/** Reads a theme file. A name already in use gets a unique one; anything wrong gives an error and no theme. */
export function parseThemeFile(text: string, custom: Theme[]): { theme: Theme } | { error: string } {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { error: "That file isn't a theme: it isn't valid JSON." };
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return { error: "That file isn't a theme: it should hold one theme object." };
  const r = raw as Record<string, unknown>;
  if (typeof r.name !== "string" || !r.name.trim()) return { error: "That theme has no name." };
  if (typeof r.light !== "boolean") return { error: "That theme's \"light\" must be true or false." };
  for (const k of TOKEN_NAMES) {
    if (typeof r[k] !== "string" || !HEX.test(r[k] as string)) return { error: `That theme's "${k}" must be a color like #rrggbb.` };
  }
  const t = pick(r as unknown as Theme);
  return { theme: { ...t, name: uniqueName(t.name.trim(), custom) } };
}
