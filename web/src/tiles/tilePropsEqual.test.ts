import { describe, expect, it, vi } from "vitest";
import { tilePropsEqual } from "./tilePropsEqual";
import type { TileProps } from "./Tile";

const base = (): TileProps => ({ client: {} as TileProps["client"], cwd: "C:/p", name: "p", color: "#abc", onClose: () => {}, focused: false, area: "1 / 1 / 2 / 2" });

describe("tilePropsEqual", () => {
  it("equal when every prop is the same value", () => {
    const a = base();
    expect(tilePropsEqual(a, { ...a })).toBe(true);
  });
  it("a changed value or a new callback is a change", () => {
    const a = base();
    expect(tilePropsEqual(a, { ...a, focused: true })).toBe(false);
    expect(tilePropsEqual(a, { ...a, area: "2 / 1 / 3 / 2" })).toBe(false);
    expect(tilePropsEqual(a, { ...a, onClose: () => {} })).toBe(false);
  });
  it("a prop added or removed is a change", () => {
    const a = base();
    expect(tilePropsEqual(a, { ...a, pinned: false })).toBe(false);
    expect(tilePropsEqual({ ...a, pinned: false }, a)).toBe(false);
  });
  it("drag and waiting are compared by content, since the parent builds them anew each render", () => {
    const onStart = vi.fn(), onEnd = vi.fn();
    const a: TileProps = { ...base(), drag: { enabled: true, dragging: false, onStart, onEnd }, waiting: { count: 2, color: "red" } };
    expect(tilePropsEqual(a, { ...a, drag: { enabled: true, dragging: false, onStart, onEnd }, waiting: { count: 2, color: "red" } })).toBe(true);
    expect(tilePropsEqual(a, { ...a, drag: { enabled: true, dragging: true, onStart, onEnd } })).toBe(false);
    expect(tilePropsEqual(a, { ...a, drag: { enabled: false, dragging: false, onStart, onEnd } })).toBe(false);
    expect(tilePropsEqual(a, { ...a, drag: { enabled: true, dragging: false, onStart: vi.fn(), onEnd } })).toBe(false);
    expect(tilePropsEqual(a, { ...a, waiting: { count: 3, color: "red" } })).toBe(false);
    expect(tilePropsEqual(a, { ...a, waiting: { count: 2, color: "blue" } })).toBe(false);
  });
});
