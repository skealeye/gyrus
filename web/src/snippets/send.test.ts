import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SessionStatus } from "../net/hubClient";
import { SUBMIT_DELAY_MS } from "../tiles/compose";
import { snippetsFor, type Snippet } from "./model";
import { sendSnippet, type SendGuard } from "./send";

const sn = (o: Partial<Snippet>): Snippet => ({ id: "a", name: "A", text: "hello", mode: "send", project: null, ...o });
const st = (state: string) => ({ state }) as unknown as SessionStatus;
const MENU = ["Do you want to proceed?", "❯ 1. Yes", "  2. No"];
const guard = (state: string | null, o: { live?: boolean; screen?: string[] } = {}): SendGuard & { lines: { current: string[] } } => {
  const lines = { current: o.screen ?? ["> "] };
  return { status: { current: state ? st(state) : null }, live: { current: o.live ?? true }, screen: () => lines.current, lines };
};

describe("sendSnippet", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("does not send once permission arrives after the list was rendered", () => {
    const write = vi.fn(() => true);
    const g = guard("working");
    g.status.current = st("permission"); // arrived while the list was open
    expect(sendSnippet(sn({}), g, write).result).toBe("blocked");
    vi.advanceTimersByTime(500);
    expect(write).not.toHaveBeenCalled();
  });

  it("does not send when the session is not live", () => {
    const write = vi.fn(() => true);
    expect(sendSnippet(sn({}), guard("your_turn", { live: false }), write).result).toBe("blocked");
    expect(write).not.toHaveBeenCalled();
  });

  it("does not send while starting (folder-trust dialog)", () => {
    const write = vi.fn(() => true);
    expect(sendSnippet(sn({}), guard("starting"), write).result).toBe("blocked");
    expect(write).not.toHaveBeenCalled();
  });

  it("does not send when the screen shows a choice menu the status hasn't reported yet", () => {
    const write = vi.fn(() => true);
    expect(sendSnippet(sn({}), guard("working", { screen: MENU }), write).result).toBe("blocked");
    expect(sendSnippet(sn({ mode: "insert" }), guard("working", { screen: MENU }), write).result).toBe("blocked");
    vi.advanceTimersByTime(500);
    expect(write).not.toHaveBeenCalled();
  });

  it("send mode writes the body, then Enter as a separate write", () => {
    const write = vi.fn(() => true);
    const settled = vi.fn();
    expect(sendSnippet(sn({}), guard("your_turn"), write, settled).result).toBe("typed");
    expect(write).toHaveBeenCalledTimes(1);
    expect(write).toHaveBeenLastCalledWith("hello");
    expect(settled).not.toHaveBeenCalled();
    vi.advanceTimersByTime(SUBMIT_DELAY_MS);
    expect(write).toHaveBeenCalledTimes(2);
    expect(write).toHaveBeenLastCalledWith("\r");
    expect(settled).toHaveBeenCalledWith("sent");
  });

  it("skips the Enter when a menu appears between the body and the Enter", () => {
    const write = vi.fn(() => true);
    const settled = vi.fn();
    const g = guard("working");
    expect(sendSnippet(sn({}), g, write, settled).result).toBe("typed");
    g.lines.current = MENU; // the permission prompt is drawn; the hook hasn't reported it yet
    vi.advanceTimersByTime(SUBMIT_DELAY_MS);
    expect(write).toHaveBeenCalledTimes(1); // the typed text stays, no Enter
    expect(settled).toHaveBeenCalledWith("blocked");
  });

  it("skips the Enter when the status turns to permission before it", () => {
    const write = vi.fn(() => true);
    const settled = vi.fn();
    const g = guard("working");
    sendSnippet(sn({}), g, write, settled);
    g.status.current = st("permission");
    vi.advanceTimersByTime(SUBMIT_DELAY_MS);
    expect(write).toHaveBeenCalledTimes(1);
    expect(settled).toHaveBeenCalledWith("blocked");
  });

  it("cancel (unmount) stops the pending Enter", () => {
    const write = vi.fn(() => true);
    const settled = vi.fn();
    const r = sendSnippet(sn({}), guard("your_turn"), write, settled);
    r.cancel();
    vi.advanceTimersByTime(500);
    expect(write).toHaveBeenCalledTimes(1);
    expect(settled).not.toHaveBeenCalled();
  });

  it("insert mode writes the body only", () => {
    const write = vi.fn(() => true);
    const settled = vi.fn();
    expect(sendSnippet(sn({ mode: "insert" }), guard(null), write, settled).result).toBe("typed");
    expect(settled).toHaveBeenCalledWith("sent");
    vi.advanceTimersByTime(500);
    expect(write).toHaveBeenCalledTimes(1);
    expect(write).toHaveBeenCalledWith("hello");
  });

  it("reports none when the write fails", () => {
    expect(sendSnippet(sn({}), guard("your_turn"), () => false).result).toBe("none");
  });
});

describe("list order", () => {
  it("lists the project's snippets first, then the global ones", () => {
    const all = [sn({ id: "g", project: null }), sn({ id: "p", project: String.raw`C:\Work\App` })];
    expect(snippetsFor(all, "c:/work/app/").map((s) => s.id)).toEqual(["p", "g"]);
  });
});
