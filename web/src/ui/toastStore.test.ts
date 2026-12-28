import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { showToast, subscribeToast, TOAST_MS, type ToastState } from "./toastStore";

describe("toast", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows then clears after 1.5 s", () => {
    const seen: Array<ToastState | null> = [];
    const off = subscribeToast((t) => seen.push(t));
    showToast("No sessions waiting");
    expect(seen.at(-1)?.text).toBe("No sessions waiting");
    vi.advanceTimersByTime(TOAST_MS - 1);
    expect(seen.at(-1)).not.toBeNull();
    vi.advanceTimersByTime(1);
    expect(seen.at(-1)).toBeNull();
    off();
  });

  it("a newer toast replaces the old one and restarts the timer", () => {
    const seen: Array<ToastState | null> = [];
    const off = subscribeToast((t) => seen.push(t));
    showToast("a");
    vi.advanceTimersByTime(1000);
    showToast("b");
    const id = seen.at(-1)?.id;
    vi.advanceTimersByTime(1000);
    expect(seen.at(-1)).toMatchObject({ text: "b", id });
    vi.advanceTimersByTime(500);
    expect(seen.at(-1)).toBeNull();
    off();
  });
});
