import type { Settings } from "../theme/settings";

/** The look settings that CSS reads as data attributes on <html> (Tile.css, index.css). */
export type StyleAttrs = { "data-frame": string; "data-corners": string; "data-density": string; "data-alert": string };
type Root = { setAttribute(name: string, value: string): void };

export const STYLES_CACHE_KEY = "gyrus.styles";

export const styleAttrs = (s: Pick<Settings, "frame" | "corners" | "density" | "alert">): StyleAttrs => ({
  "data-frame": s.frame, "data-corners": s.corners, "data-density": s.density, "data-alert": s.alert,
});

export function applyStyleAttrs(s: Pick<Settings, "frame" | "corners" | "density" | "alert">, root: Root = document.documentElement): void {
  for (const [k, v] of Object.entries(styleAttrs(s))) root.setAttribute(k, v);
}

export function cacheStyles(s: Pick<Settings, "frame" | "corners" | "density" | "alert">, storage: Pick<Storage, "setItem"> = window.localStorage): void {
  try {
    storage.setItem(STYLES_CACHE_KEY, JSON.stringify(styleAttrs(s)));
  } catch {
    // storage unavailable: the next launch starts from the defaults until the saved settings arrive
  }
}

const ALLOWED: Record<string, readonly string[]> = {
  "data-frame": ["thick", "thin", "strip"], "data-corners": ["rounded", "square"],
  "data-density": ["compact", "roomy"], "data-alert": ["pulse", "glow", "color"],
};

/** First paint: the last styles from the cache (only known names and values are applied). */
export function bootStyles(storage: Pick<Storage, "getItem"> = window.localStorage, root: Root = document.documentElement): void {
  try {
    const raw = JSON.parse(storage.getItem(STYLES_CACHE_KEY) ?? "null");
    if (!raw || typeof raw !== "object") return;
    for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
      if (ALLOWED[k]?.includes(v as string)) root.setAttribute(k, v as string);
    }
  } catch {
    // unreadable cache: defaults
  }
}
