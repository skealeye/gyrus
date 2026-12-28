import { describe, expect, it } from "vitest";
import { dotState } from "./Sideline";
import type { SessionStatus } from "../net/hubClient";

const st = (state: SessionStatus["state"], ended = false): SessionStatus => ({ state, since: 0, message: "", ended });

describe("dotState", () => {
  it("glows green while working", () => expect(dotState(st("working"))).toBe("working"));
  it("glows green on your turn while subagents still run", () => expect(dotState(st("your_turn"), 2)).toBe("working"));
  it("is amber on your turn with no agents", () => expect(dotState(st("your_turn"), 0)).toBe("waiting"));
  it("keeps a permission ask red even with agents", () => expect(dotState(st("permission"), 1)).toBe("permission"));
  it("is idle once ended", () => expect(dotState(st("working", true), 3)).toBe("idle"));
});
