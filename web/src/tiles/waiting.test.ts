import { describe, expect, it } from "vitest";
import type { SessionStatus } from "../net/hubClient";
import { nextWaiting, waitingCount } from "./waiting";

const st = (state: SessionStatus["state"], ended = false): SessionStatus => ({ state, since: 0, message: "", ended });

describe("waiting", () => {
  it("waitingCount ignores ended", () => {
    expect(waitingCount({ a: st("your_turn"), b: st("permission"), c: st("your_turn", true), d: st("working"), e: st("idle") })).toBe(2);
  });
  it("nextWaiting cycles after current", () => {
    const s = { a: st("your_turn"), b: st("working"), c: st("permission") };
    expect(nextWaiting(["a", "b", "c"], s, "a")).toBe("c");
    expect(nextWaiting(["a", "b", "c"], s, "c")).toBe("a");
    expect(nextWaiting(["a", "b", "c"], s, null)).toBe("a");
    expect(nextWaiting(["a", "b", "c"], s, "b")).toBe("c");
  });
  it("nextWaiting null when none", () => {
    expect(nextWaiting(["a", "b"], { a: st("idle"), b: st("your_turn", true) }, null)).toBeNull();
  });
});
