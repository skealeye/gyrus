import type { ITheme } from "@xterm/xterm";
import type { Theme, TokenName } from "./themes";
import { TOKEN_NAMES } from "./themes";

// Color math on #rrggbb strings.
type Rgb = [number, number, number];
const toRgb = (hex: string): Rgb => {
  const h = hex.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb;
};
const toHex = (c: Rgb) => "#" + c.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("");
/** `t` of the way from a to b. */
export function mix(a: string, b: string, t: number): string {
  const x = toRgb(a), y = toRgb(b);
  return toHex(x.map((v, i) => v + (y[i] - v) * t) as Rgb);
}
function luminance(hex: string): number {
  const [r, g, b] = toRgb(hex).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
/** WCAG contrast ratio, 1 to 21. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (hi + 0.05) / (lo + 0.05);
}
const INK = "#101113"; // dark text on fills; today's button text
/** Text color for a fill: white or ink, whichever reads better; pure black or white when neither reaches 4.5:1. */
export function onColor(fill: string): string {
  const best = contrast("#ffffff", fill) >= contrast(INK, fill) ? "#ffffff" : INK;
  if (contrast(best, fill) >= 4.5) return best;
  return contrast("#000000", fill) >= contrast("#ffffff", fill) ? "#000000" : "#ffffff";
}
/** Moves `color` toward `toward` until it reaches `min` contrast on `bg`. */
function ensure(color: string, bg: string, toward: string, min: number): string {
  let c = color;
  for (let i = 0; i < 20 && contrast(c, bg) < min; i++) c = mix(c, toward, 0.1);
  return c;
}

/** Every CSS variable for a theme. `accent` (a color or null) overrides the theme accent everywhere. */
export function deriveVars(theme: Theme, opts: { accent: string | null }): Record<string, string> {
  const t: Theme = { ...theme, accent: opts.accent ?? theme.accent };
  const v: Record<string, string> = {};
  for (const k of TOKEN_NAMES as readonly TokenName[]) v[`--${k}`] = t[k];
  v["--faint"] = mix(t.muted, t.page, 0.45);
  v["--accent-hover"] = t.light ? mix(t.accent, "#000000", 0.08) : mix(t.accent, t.bright, 0.1);
  v["--accent-soft"] = mix(t.card, t.accent, 0.18);
  v["--chip"] = t.light ? t.card : t.well;
  for (const k of ["accent", "ok", "warn", "err"] as const) {
    v[`--on-${k}`] = onColor(t[k]);
    v[`--tint-${k}`] = mix(t.card, t[k], 0.16);
  }
  v["--shadow"] = t.light ? mix(t.bright, t.page, 0.55) : "#000000"; // shadow/scrim base: black on dark, soft slate on light
  v["--scrim"] = t.light ? t.page : "#000000"; // full-screen backdrop base: a page-colored veil on light, black on dark; use at ~85%
  v["--on-swatch"] = INK; // text on project swatch colors, which are the same in every theme
  v["--color-scheme"] = t.light ? "light" : "dark";
  return v;
}

/** A terminal color scheme in the shape Windows Terminal uses (what Settings imports). */
export type TerminalScheme = {
  name: string; background: string; foreground: string; cursorColor?: string; selectionBackground?: string;
  black: string; red: string; green: string; yellow: string; blue: string; purple: string; cyan: string; white: string;
  brightBlack: string; brightRed: string; brightGreen: string; brightYellow: string; brightBlue: string;
  brightPurple: string; brightCyan: string; brightWhite: string;
};

const isScheme = (s: Record<string, string> | TerminalScheme): s is TerminalScheme => !("--page" in s);

/** The xterm theme: from a scheme as given, or derived from the theme variables so it reads well on dark and light. */
export function terminalTheme(src: Record<string, string> | TerminalScheme): ITheme {
  if (isScheme(src)) {
    return {
      background: src.background, foreground: src.foreground,
      cursor: src.cursorColor ?? src.foreground, cursorAccent: src.background,
      selectionBackground: src.selectionBackground ?? mix(src.background, src.foreground, 0.3),
      black: src.black, red: src.red, green: src.green, yellow: src.yellow, blue: src.blue, magenta: src.purple,
      cyan: src.cyan, white: src.white, brightBlack: src.brightBlack, brightRed: src.brightRed,
      brightGreen: src.brightGreen, brightYellow: src.brightYellow, brightBlue: src.brightBlue,
      brightMagenta: src.brightPurple, brightCyan: src.brightCyan, brightWhite: src.brightWhite,
    };
  }
  const bg = src["--well"], fg = src["--text"], bright = src["--bright"], accent = src["--accent"];
  const base = (c: string) => ensure(c, bg, bright, 4.5);
  const lift = (c: string) => base(mix(c, bright, 0.25));
  const red = base(src["--err"]), green = base(src["--ok"]), yellow = base(src["--warn"]), blue = base(accent);
  const magenta = base(mix(src["--err"], accent, 0.5)), cyan = base(mix(src["--ok"], accent, 0.5));
  return {
    background: bg, foreground: ensure(fg, bg, bright, 4.5), cursor: accent, cursorAccent: bg,
    selectionBackground: mix(bg, accent, 0.35),
    black: ensure(mix(bg, fg, 0.3), bg, bright, 3), red, green, yellow, blue, magenta, cyan, white: base(fg),
    brightBlack: base(src["--muted"]), brightRed: lift(red), brightGreen: lift(green), brightYellow: lift(yellow),
    brightBlue: lift(blue), brightMagenta: lift(magenta), brightCyan: lift(cyan), brightWhite: bright,
  };
}

/**
 * xterm's minimumContrastRatio for a terminal theme: 4.5 on a light background, so xterm lifts cells that would be
 * too faint there (Claude Code draws much of its UI in 24-bit color tuned for dark terminals); 1 (off) on dark.
 */
export function minimumContrastFor(theme: Pick<ITheme, "background">): number {
  const bg = theme.background;
  if (typeof bg !== "string" || !/^#[0-9a-f]{6}$/i.test(bg)) return 1;
  return contrast(bg, "#000000") > contrast(bg, "#ffffff") ? 4.5 : 1;
}
