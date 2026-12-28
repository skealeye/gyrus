import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionStatus, Summary } from "../net/hubClient";
import { closeAction, closeCopy, doingText, FLUSH_WAIT_MS, quitWith, workingOf, type Working } from "./closeModel";

const w = (name: string): Working => ({ name, color: "#228be6", doing: "Working" });
const st = (state: SessionStatus["state"], message = "", ended = false): SessionStatus => ({ state, since: 0, message, ended });
const sum = (answer: string | null): Summary => ({ sid: "s", question: "q", answer, at: 1, count: 1, activity: 1 });

describe("closeAction", () => {
  it("no sessions quits", () => {
    expect(closeAction(0, [], "ask")).toEqual({ kind: "quit", keep: true });
    expect(closeAction(0, [], "close")).toEqual({ kind: "quit", keep: true });
  });

  it("remembered keep skips dialog", () => {
    expect(closeAction(3, [], "keep")).toEqual({ kind: "quit", keep: true });
  });

  it("remembered close skips dialog", () => {
    expect(closeAction(3, [], "close")).toEqual({ kind: "quit", keep: false });
  });

  it("working forces dialog even when remembered", () => {
    expect(closeAction(2, [w("api")], "keep")).toEqual({ kind: "ask", working: [w("api")], defaultChoice: "keep" });
    expect(closeAction(2, [w("api")], "close")).toMatchObject({ kind: "ask", working: [w("api")] });
  });

  it("default choice follows remembered", () => {
    expect(closeAction(2, [], "ask")).toEqual({ kind: "ask", working: [], defaultChoice: "keep" });
    expect(closeAction(2, [w("a")], "close")).toMatchObject({ defaultChoice: "close" });
    expect(closeAction(2, [w("a")], "keep")).toMatchObject({ defaultChoice: "keep" });
  });
});

describe("doingText and workingOf", () => {
  it("prefers the status message, then the last answer's first line, then Working", () => {
    expect(doingText(st("working", "Running tests"), sum("Done.\nMore"))).toBe("Running tests");
    expect(doingText(st("working", "  "), sum("\n  Fixed the bug.\nMore"))).toBe("Fixed the bug.");
    expect(doingText(st("working"), sum(null))).toBe("Working");
    expect(doingText(st("working"), undefined)).toBe("Working");
  });

  it("lists only live working sessions, in tile order", () => {
    const tiles = [{ key: 0, name: "a", color: "#1" }, { key: 1, name: "b", color: "#2" }, { key: 2, name: "c", color: "#3" }, { key: 3, name: "d", color: "#4" }];
    const sids = new Map([[0, "s0"], [1, "s1"], [2, "s2"]]);
    const statuses = { s0: st("working", "Reading"), s1: st("your_turn"), s2: st("working", "x", true) };
    expect(workingOf(tiles, sids, statuses, {})).toEqual([{ name: "a", color: "#1", doing: "Reading" }]);
  });
});

describe("closeCopy", () => {
  it("counts sessions and switches the confirm button when some are working", () => {
    expect(closeCopy(1, 0)).toEqual({ open: "1 session is open.", working: "", confirm: "Close", danger: false });
    expect(closeCopy(4, 2)).toEqual({ open: "4 sessions are open.", working: "2 sessions are still working", confirm: "Close anyway", danger: true });
    expect(closeCopy(3, 1).working).toBe("1 session is still working");
  });
});

describe("quitWith", () => {
  afterEach(() => vi.useRealTimers());

  it("close all flushes an empty list, then quits", async () => {
    const flush = vi.fn(() => Promise.resolve(true));
    const quit = vi.fn();
    await quitWith(false, [{ sid: "s1", name: "a", slot: 0, minimized: false, pinned: false }], flush, quit);
    expect(flush).toHaveBeenCalledWith([]);
    expect(quit).toHaveBeenCalledTimes(1);
  });

  it("keep flushes the current list, then quits", async () => {
    const cur = [{ sid: "s1", name: "a", slot: 0, minimized: false, pinned: false }];
    const flush = vi.fn(() => Promise.resolve(true));
    const quit = vi.fn();
    await quitWith(true, cur, flush, quit);
    expect(flush).toHaveBeenCalledWith(cur);
    expect(quit).toHaveBeenCalledTimes(1);
  });

  it("quits anyway when the flush fails", async () => {
    const quit = vi.fn();
    await quitWith(true, [], () => Promise.reject(new Error("x")), quit);
    await quitWith(true, [], () => Promise.resolve(false), quit);
    expect(quit).toHaveBeenCalledTimes(2);
  });

  it("quits after FLUSH_WAIT_MS when the hub never answers", async () => {
    vi.useFakeTimers();
    const quit = vi.fn();
    const done = quitWith(true, [], () => new Promise<boolean>(() => {}), quit);
    await vi.advanceTimersByTimeAsync(FLUSH_WAIT_MS - 1);
    expect(quit).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    await done;
    expect(quit).toHaveBeenCalledTimes(1);
  });
});
