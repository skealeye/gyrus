import { describe, expect, it, vi } from "vitest";
import { GlyphRepaint, REPAINT_AGAIN_MS, REPAINT_DELAY_MS } from "./glyphRepaint";

function fakeClock() {
  let now = 0;
  let next = 0;
  const timers = new Map<number, { at: number; fn: () => void }>();
  return {
    schedule: (fn: () => void, ms: number) => { timers.set(++next, { at: now + ms, fn }); return next; },
    cancel: (h: unknown) => { timers.delete(h as number); },
    advance(ms: number) {
      now += ms;
      for (const [h, t] of [...timers].sort((a, b) => a[1].at - b[1].at)) {
        if (t.at <= now && timers.has(h)) { timers.delete(h); t.fn(); }
      }
    },
    pending: () => timers.size,
  };
}

describe("GlyphRepaint", () => {
  it("a request repaints every terminal shortly after, and once more later", () => {
    const c = fakeClock();
    const r = new GlyphRepaint(c.schedule, c.cancel);
    const a = vi.fn(), b = vi.fn();
    r.subscribe(a);
    r.subscribe(b);
    r.request();
    expect(a).not.toHaveBeenCalled();
    c.advance(REPAINT_DELAY_MS);
    expect([a.mock.calls.length, b.mock.calls.length]).toEqual([1, 1]);
    c.advance(REPAINT_AGAIN_MS);
    expect([a.mock.calls.length, b.mock.calls.length]).toEqual([2, 2]);
    expect(c.pending()).toBe(0);
  });

  it("requests close together are merged", () => {
    const c = fakeClock();
    const r = new GlyphRepaint(c.schedule, c.cancel);
    const a = vi.fn();
    r.subscribe(a);
    r.request();
    c.advance(100);
    r.request(); // e.g. the desktop app's restored event and visibilitychange together
    c.advance(REPAINT_AGAIN_MS);
    expect(a).toHaveBeenCalledTimes(2);
  });

  it("repaints when the page comes back from hidden, not on a visible page", () => {
    const c = fakeClock();
    const r = new GlyphRepaint(c.schedule, c.cancel);
    const a = vi.fn();
    r.subscribe(a);
    r.visibility(false); // visible with no hidden spell before it
    c.advance(REPAINT_AGAIN_MS);
    expect(a).not.toHaveBeenCalled();
    r.visibility(true);
    c.advance(REPAINT_AGAIN_MS);
    expect(a).not.toHaveBeenCalled(); // nothing while hidden
    r.visibility(false);
    c.advance(REPAINT_DELAY_MS);
    expect(a).toHaveBeenCalledTimes(1);
  });

  it("an unsubscribed terminal is left alone, and one that throws doesn't stop the rest", () => {
    const c = fakeClock();
    const r = new GlyphRepaint(c.schedule, c.cancel);
    const gone = vi.fn(), after = vi.fn();
    r.subscribe(() => { throw new Error("disposed"); });
    r.subscribe(gone)();
    r.subscribe(after);
    r.request();
    c.advance(REPAINT_DELAY_MS);
    expect(gone).not.toHaveBeenCalled();
    expect(after).toHaveBeenCalledTimes(1);
  });
});

describe("watchGlyphCanvas", () => {
  it("listens once per canvas and event", async () => {
    const { watchGlyphCanvas } = await import("./glyphRepaint");
    const canvas = { addEventListener: vi.fn() } as unknown as HTMLCanvasElement;
    watchGlyphCanvas(canvas, "contextrestored");
    watchGlyphCanvas(canvas, "contextrestored");
    watchGlyphCanvas(canvas, "webglcontextrestored");
    watchGlyphCanvas(null, "contextrestored");
    expect((canvas.addEventListener as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual(["contextrestored", "webglcontextrestored"]);
  });
});
