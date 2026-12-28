import { describe, expect, it } from "vitest";
import { composeSend } from "./compose";

describe("composeSend", () => {
  it("sends a single line as-is, with Enter as a separate write", () => {
    expect(composeSend("hello")).toEqual({ body: "hello", submit: "\r" });
  });
  it("wraps multi-line text in a bracketed paste", () => {
    expect(composeSend("a\r\nb\nc")).toEqual({ body: "\x1b[200~a\nb\nc\x1b[201~", submit: "\r" });
  });
  it("sends nothing for blank text", () => {
    expect(composeSend("")).toBeNull();
    expect(composeSend(" \n ")).toBeNull();
  });
});

import { vi } from "vitest";
import { submitText, SUBMIT_DELAY_MS } from "./compose";
describe("submitText", () => {
  it("writes the body, then Enter after SUBMIT_DELAY_MS, and reports it sent", () => {
    vi.useFakeTimers();
    const writes: string[] = [];
    expect(submitText("hi", (d) => { writes.push(d); return true; })).toBe(true);
    expect(writes).toEqual(["hi"]);
    vi.advanceTimersByTime(SUBMIT_DELAY_MS);
    expect(writes).toEqual(["hi", "\r"]);
    vi.useRealTimers();
  });
  it("sends nothing for blank text or when the first write is refused", () => {
    vi.useFakeTimers();
    const writes: string[] = [];
    expect(submitText("  ", (d) => { writes.push(d); return true; })).toBe(false);
    expect(submitText("hi", () => false)).toBe(false);
    vi.advanceTimersByTime(SUBMIT_DELAY_MS * 2);
    expect(writes).toEqual([]);
    vi.useRealTimers();
  });
});
