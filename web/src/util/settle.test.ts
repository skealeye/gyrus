import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { settle } from "./settle";

describe("settle", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("runs once, after calls stop for the quiet period", () => {
    const fn = vi.fn();
    const s = settle(fn, 120);
    for (let i = 0; i < 30; i++) {
      s();
      vi.advanceTimersByTime(16); // a drag fires about every frame
    }
    expect(fn).not.toHaveBeenCalled();
    vi.advanceTimersByTime(120);
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("cancel stops a pending run", () => {
    const fn = vi.fn();
    const s = settle(fn, 120);
    s();
    s.cancel();
    vi.advanceTimersByTime(500);
    expect(fn).not.toHaveBeenCalled();
  });
});
