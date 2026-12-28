import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readClock, subscribeClock } from "./clock";

describe("shared clock", () => {
  let run = 0; // the clock module keeps its state between tests, so each test starts later than the last
  let start = 0;
  beforeEach(() => { start = 1_000_000_000 + run++ * 10_000_000; vi.useFakeTimers({ now: start }); });
  afterEach(() => vi.useRealTimers());

  it("ticks once a second for every listener from one timer, and stops when the last leaves", () => {
    const a = vi.fn();
    const b = vi.fn();
    const offA = subscribeClock(a);
    const offB = subscribeClock(b);
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(3000);
    expect(a).toHaveBeenCalledTimes(3);
    expect(b).toHaveBeenCalledTimes(3);
    offA();
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(1000);
    expect(a).toHaveBeenCalledTimes(3);
    expect(b).toHaveBeenCalledTimes(4);
    offB();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("reads the time as of the latest tick, and the same value twice in a row", () => {
    const off = subscribeClock(() => {});
    const t0 = readClock();
    expect(readClock()).toBe(t0);
    vi.advanceTimersByTime(1000);
    expect(readClock()).toBe(t0 + 1);
    off();
  });

  it("re-reads the time when nobody is listening (no tick keeps it fresh)", () => {
    const first = readClock();
    vi.advanceTimersByTime(60_000);
    expect(readClock()).toBe(first + 60);
    expect(readClock()).toBe(first + 60);
  });

  it("starts fresh for a late subscriber", () => {
    const off = subscribeClock(() => {});
    off();
    vi.advanceTimersByTime(90_000);
    const seen: number[] = [];
    const off2 = subscribeClock(() => {});
    seen.push(readClock());
    off2();
    expect(seen[0]).toBe(start / 1000 + 90);
  });
});
