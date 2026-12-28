import { describe, expect, it, vi } from "vitest";
import { LOSS_COOLDOWN_MS, WebglBudget } from "./webglBudget";

describe("WebglBudget", () => {
  it("grants up to max contexts and refuses further tiles", () => {
    const b = new WebglBudget(3);
    expect(["a", "b", "c", "d"].map((id) => b.acquire(id, () => {}))).toEqual([true, true, true, false]);
    expect(b.size).toBe(3);
    b.release("a");
    expect(b.acquire("d", () => {})).toBe(true);
  });

  it("asking again for a held tile is fine and never evicts", () => {
    const b = new WebglBudget(2);
    const dropA = vi.fn();
    b.acquire("a", dropA);
    b.acquire("b", () => {});
    expect(b.acquire("a", dropA)).toBe(true);
    expect(dropA).not.toHaveBeenCalled();
  });

  it("only the focused tile takes a context, from the least recently used holder", () => {
    const b = new WebglBudget(3);
    const drops = { a: vi.fn(), b: vi.fn(), c: vi.fn() };
    b.acquire("a", drops.a);
    b.acquire("b", drops.b);
    b.acquire("c", drops.c);
    b.touch("a"); // b is now the least recently used
    expect(b.acquire("d", () => {})).toBe(false); // not focused: refused, nobody evicted
    expect(drops.b).not.toHaveBeenCalled();
    b.focus("d");
    expect(b.acquire("d", () => {})).toBe(true);
    expect(drops.b).toHaveBeenCalledTimes(1);
    expect(drops.a).not.toHaveBeenCalled();
    expect(b.holds("b")).toBe(false);
    expect(b.size).toBe(3);
  });

  it("the focused holder is never the one evicted", () => {
    const b = new WebglBudget(2);
    const dropA = vi.fn();
    const dropB = vi.fn();
    b.acquire("a", dropA);
    b.acquire("b", dropB);
    b.focus("a"); // a is also the LRU entry... focus moves it to the end, so make it the oldest again
    b.touch("b");
    b.focus("c");
    b.acquire("c", () => {});
    expect(dropA).toHaveBeenCalledTimes(1); // c focused: a was the LRU and no longer focused
    b.focus("b");
    expect(b.acquire("b", dropB)).toBe(true);
    expect(dropB).not.toHaveBeenCalled();
  });

  it("a refused tile that is evicted-then-asks-again does not ping-pong", () => {
    const b = new WebglBudget(2);
    const drops = [vi.fn(), vi.fn(), vi.fn()];
    b.acquire("a", drops[0]);
    b.acquire("b", drops[1]);
    b.focus("c");
    b.acquire("c", drops[2]); // evicts a
    for (let i = 0; i < 20; i++) b.acquire("a", drops[0]); // a keeps asking (resizes): refused, nobody evicted
    expect(drops[1]).not.toHaveBeenCalled();
    expect(drops[2]).not.toHaveBeenCalled();
    expect(b.size).toBe(2);
  });

  it("a lost context blocks that tile for a cooldown, and frees its slot", () => {
    let t = 1000;
    const b = new WebglBudget(2, () => t);
    b.acquire("a", () => {});
    b.markLost("a");
    expect(b.size).toBe(0);
    expect(b.acquire("a", () => {})).toBe(false);
    t += LOSS_COOLDOWN_MS + 1;
    expect(b.acquire("a", () => {})).toBe(true);
  });

  it("forget clears a closed tile completely", () => {
    const b = new WebglBudget(1);
    b.acquire("a", () => {});
    b.markLost("a");
    b.forget("a");
    expect(b.acquire("a", () => {})).toBe(true);
  });
});
