/**
 * Redraw every terminal's glyphs after the window comes back from minimized (or the GPU recovers).
 *
 * The WebGL renderer draws glyphs from a texture atlas: an offscreen 2D canvas that xterm shares between every terminal
 * with the same font and theme, and caches until the last of them lets go. While the window is minimized or the GPU
 * process resets, Chromium/WebView2 can throw that canvas's pixels (and the GL textures made from it) away, yet the atlas
 * still believes every glyph is drawn, so it never draws them again: cell backgrounds and the cursor (plain rectangles)
 * still show, the text does not. A new WebGL addon reuses the same cached atlas, so only a restart used to clear it.
 * `term.clearTextureAtlas()` empties the atlas and redraws the terminal, so its glyphs are rasterized afresh.
 *
 * Because the atlas is shared, every terminal must repaint together (one clearing it leaves the others pointing at
 * glyphs that are gone): one request runs every listener. A request repaints shortly after and once more a little later,
 * for a GPU that takes a moment to come back; requests close together are merged.
 */
export const REPAINT_DELAY_MS = 250;
export const REPAINT_AGAIN_MS = 2_000;

type Schedule = (fn: () => void, ms: number) => unknown;
type Cancel = (handle: unknown) => void;

export class GlyphRepaint {
  private listeners = new Set<() => void>();
  private wasHidden = false;
  private timers: unknown[] = [];

  private readonly schedule: Schedule;
  private readonly cancel: Cancel;

  constructor(schedule: Schedule = (fn, ms) => setTimeout(fn, ms), cancel: Cancel = (h) => clearTimeout(h as ReturnType<typeof setTimeout>)) {
    this.schedule = schedule;
    this.cancel = cancel;
  }

  /** `repaint` runs on every request; the returned function unsubscribes. */
  subscribe(repaint: () => void): () => void {
    this.listeners.add(repaint);
    return () => { this.listeners.delete(repaint); };
  }

  /** The page's visibility changed: coming back from hidden asks for a repaint. */
  visibility(hidden: boolean): void {
    if (hidden) {
      this.wasHidden = true;
      return;
    }
    if (!this.wasHidden) return;
    this.wasHidden = false;
    this.request();
  }

  /** Repaint every terminal soon, and again a little later (replacing any repaint still to come). */
  request(): void {
    for (const t of this.timers) this.cancel(t);
    this.timers = [
      this.schedule(() => this.run(), REPAINT_DELAY_MS),
      this.schedule(() => { this.timers = []; this.run(); }, REPAINT_AGAIN_MS),
    ];
  }

  private run(): void {
    for (const repaint of [...this.listeners]) {
      try {
        repaint();
      } catch {
        // a terminal torn down mid-repaint: the others still repaint
      }
    }
  }
}

export const glyphRepaint = new GlyphRepaint();

const watched = new WeakMap<HTMLCanvasElement, Set<string>>();
/** Repaint every terminal when `canvas` fires `event` (a context restored). Once per canvas and event: the atlas is shared. */
export function watchGlyphCanvas(canvas: HTMLCanvasElement | null, event: string): void {
  if (!canvas) return;
  const seen = watched.get(canvas) ?? new Set<string>();
  if (seen.has(event)) return;
  seen.add(event);
  watched.set(canvas, seen);
  canvas.addEventListener(event, () => glyphRepaint.request());
}

declare global {
  interface Window {
    __gyrusRestored?: () => void; // the desktop app: the window is back from minimized (desktop_api.on_restored)
  }
}
if (typeof window !== "undefined" && typeof document !== "undefined") {
  window.__gyrusRestored = () => glyphRepaint.request();
  document.addEventListener("visibilitychange", () => glyphRepaint.visibility(document.visibilityState === "hidden"));
}
