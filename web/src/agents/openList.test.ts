import { afterEach, describe, expect, it, vi } from "vitest";
import { anyListOpen, closeAnyList, listClosed, listOpened } from "./openList";

afterEach(() => closeAnyList());

describe("one agents list open app-wide", () => {
  it("opening a second list closes the first", () => {
    const a = vi.fn(), b = vi.fn();
    listOpened(a);
    expect(anyListOpen()).toBe(true);
    listOpened(b);
    expect(a).toHaveBeenCalledOnce();
    expect(b).not.toHaveBeenCalled();
  });
  it("a closed list is forgotten, and a stale close does not forget the open one", () => {
    const a = vi.fn(), b = vi.fn();
    listOpened(a);
    listOpened(b);
    listClosed(a); // a's unmount, after b took over
    expect(anyListOpen()).toBe(true);
    listClosed(b);
    expect(anyListOpen()).toBe(false);
  });
  it("closeAnyList closes the open one", () => {
    const a = vi.fn();
    listOpened(a);
    closeAnyList();
    expect(a).toHaveBeenCalledOnce();
    expect(anyListOpen()).toBe(false);
  });
});
