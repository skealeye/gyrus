import { describe, expect, it, vi } from "vitest";
import { createSliceQueue } from "./slices";

/** A queue whose clock and yields the test drives: each job costs `cost` ms; flush() runs yields until the queue is empty. */
function harness(budgetMs: number, cost: number) {
  let t = 0;
  const pending: (() => void)[] = [];
  const q = createSliceQueue({ budgetMs, now: () => t, yieldFn: (r) => pending.push(r) });
  const log: string[] = [];
  const job = (name: string) => () => { log.push(name); t += cost; };
  const slices = () => { let n = 0; while (pending.length) { pending.shift()!(); n++; } return n; };
  return { q, log, job, slices };
}

describe("slice queue", () => {
  it("does not run anything synchronously", () => {
    const h = harness(12, 5);
    h.q.add(h.job("a"));
    expect(h.log).toEqual([]);
    expect(h.q.size).toBe(1);
  });
  it("yields once the budget is spent, so no slice runs far past it", () => {
    const h = harness(12, 5); // 5 ms jobs, 12 ms budget: 3 jobs per slice (the third crosses it)
    for (let i = 0; i < 7; i++) h.q.add(h.job(String(i)));
    expect(h.slices()).toBe(3); // 3 + 3 + 1
    expect(h.log).toEqual(["0", "1", "2", "3", "4", "5", "6"]);
  });
  it("one slice per job when each job alone exceeds the budget", () => {
    const h = harness(12, 20);
    for (let i = 0; i < 4; i++) h.q.add(h.job(String(i)));
    expect(h.slices()).toBe(4);
  });
  it("runs lower priority numbers first, equal priorities in order", () => {
    const h = harness(100, 1);
    h.q.add(h.job("late1"), 2);
    h.q.add(h.job("plain1"));
    h.q.add(h.job("focus"), 0);
    h.q.add(h.job("plain2"));
    h.q.add(h.job("late2"), 2);
    h.slices();
    expect(h.log).toEqual(["focus", "plain1", "plain2", "late1", "late2"]);
  });
  it("a cancelled job never runs", () => {
    const h = harness(100, 1);
    h.q.add(h.job("a"));
    const b = h.q.add(h.job("b"));
    h.q.add(h.job("c"));
    b.cancel();
    expect(h.q.size).toBe(2);
    h.slices();
    expect(h.log).toEqual(["a", "c"]);
  });
  it("a job added while running joins the queue", () => {
    const h = harness(100, 1);
    h.q.add(() => { h.log.push("outer"); h.q.add(h.job("inner")); });
    h.slices();
    expect(h.log).toEqual(["outer", "inner"]);
  });
  it("a throwing job is reported and does not stop the others", () => {
    const h = harness(100, 1);
    const err = vi.spyOn(console, "error").mockImplementation(() => {});
    h.q.add(() => { throw new Error("boom"); });
    h.q.add(h.job("after"));
    h.slices();
    expect(h.log).toEqual(["after"]);
    expect(err).toHaveBeenCalledTimes(1);
    err.mockRestore();
  });
});
