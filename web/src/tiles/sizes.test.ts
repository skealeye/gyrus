import { describe, expect, it } from "vitest";
import { shouldFit } from "./sizes";

describe("sizes", () => {
  it("shouldFit false for zero-size container", () => {
    expect(shouldFit(0, 0)).toBe(false);
    expect(shouldFit(800, 0)).toBe(false);
    expect(shouldFit(49, 400)).toBe(false);
    expect(shouldFit(400, 49)).toBe(false);
    expect(shouldFit(50, 50)).toBe(true);
    expect(shouldFit(800, 400)).toBe(true);
  });
});

import { ptyResizeToSend } from "./sizes";
describe("ptyResizeToSend", () => {
  it("sends only when visible and at least 20x5", () => {
    expect(ptyResizeToSend(800, 400, 100, 30)).toEqual({ cols: 100, rows: 30 });
    expect(ptyResizeToSend(0, 0, 100, 30)).toBeNull();
    expect(ptyResizeToSend(800, 400, 19, 30)).toBeNull();
    expect(ptyResizeToSend(800, 400, 100, 4)).toBeNull();
    expect(ptyResizeToSend(800, 400, 20, 5)).toEqual({ cols: 20, rows: 5 });
  });
});

describe("ptyResizeToSend with the last size sent", () => {
  it("skips a resize to the size the pty already has", () => {
    expect(ptyResizeToSend(800, 400, 113, 58, { cols: 113, rows: 58 })).toBeNull();
  });
  it("sends when either dimension changed", () => {
    expect(ptyResizeToSend(800, 400, 112, 58, { cols: 113, rows: 58 })).toEqual({ cols: 112, rows: 58 });
    expect(ptyResizeToSend(800, 400, 113, 57, { cols: 113, rows: 58 })).toEqual({ cols: 113, rows: 57 });
  });
});
