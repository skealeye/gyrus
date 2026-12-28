import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { overlayEscape, throttleTrailing } from "./overlayKeys";

const key = (k: string, defaultPrevented = false) => ({ key: k, defaultPrevented });

describe("overlayEscape", () => {
  it("Esc works wherever focus is: restores a preview first, then closes", () => {
    expect(overlayEscape(key("Escape"), "Nord")).toBe("restore");
    expect(overlayEscape(key("Escape"), null)).toBe("close");
  });
  it("leaves Esc to an inner control that handled it, and other keys alone", () => {
    expect(overlayEscape(key("Escape", true), "Nord")).toBe("none");
    expect(overlayEscape(key("Escape", true), null)).toBe("none");
    expect(overlayEscape(key("Enter"), null)).toBe("none");
  });
});

describe("throttleTrailing", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("writes at most every interval with the latest value, and flushes at the end", () => {
    const save = vi.fn();
    const t = throttleTrailing(save, 250);
    t.push(1); t.push(2); t.push(3);
    expect(save).not.toHaveBeenCalled();
    vi.advanceTimersByTime(250);
    expect(save.mock.calls).toEqual([[3]]);
    t.push(4);
    t.flush(); // the change ended (picker closed, card unmounted)
    expect(save.mock.calls).toEqual([[3], [4]]);
    vi.advanceTimersByTime(1000);
    expect(save).toHaveBeenCalledTimes(2); // nothing pending: no extra write
    t.flush();
    expect(save).toHaveBeenCalledTimes(2);
  });
});
