import type { Settings, TextSize } from "./settings";

export const MIN_FONT = 8;
export const MAX_FONT = 32;

const SCALES: Record<TextSize, number> = { small: 0.9, normal: 1, large: 1.15, larger: 1.3 };
/** The multiplier every interface font size is built on (terminals are not affected). */
export const textScale = (size: TextSize): number => SCALES[size];

const quote = (name: string) => `"${name.replace(/["\;{}\n\r]/g, "")}"`;
const stack = (first: string, fallbacks: string[]) => {
  const q = quote(first);
  return [q, ...fallbacks.filter((f) => f !== q)].join(", ");
};
/** The interface family: the chosen font, then Segoe UI and the system fonts. */
export const uiStack = (font: string) =>
  font === "system-ui" ? 'system-ui, "Segoe UI", sans-serif' : stack(font, ['"Segoe UI"', "system-ui", "sans-serif"]);
/** The terminal/code family: the chosen font, then Cascadia Mono, Consolas and any monospace. */
export const monoStack = (font: string) => stack(font, ['"Cascadia Code"', '"Cascadia Mono"', "Consolas", "monospace"]);

/** The CSS variables on <html> that the font settings drive. */
export function fontVars(s: Pick<Settings, "uiFont" | "textSize" | "monoFont">): Record<string, string> {
  return { "--text-scale": String(textScale(s.textSize)), "--font-ui": uiStack(s.uiFont), "--font-mono": monoStack(s.monoFont) };
}

const clamp = (n: number) => Math.max(MIN_FONT, Math.min(MAX_FONT, n));
/** One wheel notch: up (negative deltaY) grows by 1, down shrinks by 1, within 8 to 32. */
export const zoomStep = (size: number, deltaY: number): number => clamp(size + (deltaY < 0 ? 1 : deltaY > 0 ? -1 : 0));

/** Per-tile zoom as offsets from the saved size, keyed by tile; never saved. */
export type ZoomMap = Readonly<Record<string, number>>;
export const tileFontSize = (base: number, map: ZoomMap, id: string): number => clamp(base + (map[id] ?? 0));
export function zoomTile(map: ZoomMap, id: string, deltaY: number, base: number): ZoomMap {
  const next = zoomStep(tileFontSize(base, map, id), deltaY);
  return { ...map, [id]: next - base };
}
export function resetZoom(map: ZoomMap, id: string): ZoomMap {
  const { [id]: _drop, ...rest } = map;
  return rest;
}

/** Resolves true once the browser has loaded the font stack at that size (the terminal must be measured again then); false when it could not or need not. */
export async function whenFontLoaded(fonts: { load(spec: string): Promise<unknown> } | undefined, size: number, family: string): Promise<boolean> {
  if (!fonts) return false;
  try {
    await fonts.load(`${size}px ${family}`);
    return true;
  } catch {
    return false;
  }
}

/**
 * Makes a terminal measure its cells again. xterm ignores an option set to the value it already has, so the family is
 * first set to a different stack and then to the real one; each real change clears its character-size cache. Then refit.
 */
export function remeasureTerminal(term: { options: { fontFamily?: string } }, family: string, refit: () => void): void {
  term.options.fontFamily = family === "monospace" ? "sans-serif" : "monospace";
  term.options.fontFamily = family;
  refit();
}

/**
 * True when the stack can be measured right now: every face of it that the page knows is loaded (a system font, or one
 * the browser has no @font-face for, counts as loaded). Then a terminal's first measure is already right and needs no
 * forced re-measure; false means a bundled face is still to arrive, and the terminal must measure again once it has.
 */
export function fontUsable(fonts: { check?(spec: string): boolean } | undefined, size: number, family: string): boolean {
  if (!fonts?.check) return true;
  try {
    return fonts.check(`${size}px ${family}`);
  } catch {
    return true; // a spec the browser cannot parse: nothing to wait for
  }
}
