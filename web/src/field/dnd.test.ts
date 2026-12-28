import { describe, expect, it } from "vitest";
import { empty, type Placement } from "../layout/placement";
import { canDropOnSideline, dropLabel, readDragKey, stableOrder, DRAG_MIME } from "./dnd";

const at = (slots: (number | null)[]): Placement => ({ ...empty(), slots });
const names = { 1: "api", 2: "web", 3: "docs", 4: "infra" };

describe("dropLabel", () => {
  it("a sideline session over an empty slot: Place here", () => {
    expect(dropLabel(at([1, null, 2]), 3, 1, names)).toBe("Place here");
  });
  it("a sideline session over an occupied slot: Swap with its name", () => {
    expect(dropLabel(at([1, null, 2]), 3, 2, names)).toBe("Swap with web");
  });
  it("a field tile over another field tile: Swap with its name", () => {
    expect(dropLabel(at([1, null, 2]), 1, 2, names)).toBe("Swap with web");
  });
  it("a field tile over an empty slot: Place here", () => {
    expect(dropLabel(at([1, null, 2]), 2, 1, names)).toBe("Place here");
  });
  it("a field tile over its own slot: no label (the drop does nothing)", () => {
    expect(dropLabel(at([1, null, 2]), 2, 2, names)).toBe("");
  });
  it("pinned slots and the occupant's pin don't change the label: dropping always works", () => {
    const p = { ...at([1, 2]), pinned: new Set([2]) };
    expect(dropLabel(p, 4, 1, names)).toBe("Swap with web");
  });
  it("a slot past the end of the placement counts as empty", () => {
    expect(dropLabel(at([1]), 2, 3, names)).toBe("Place here");
  });
  it("an occupant with no known name still gets a label", () => {
    expect(dropLabel(at([9]), 1, 0, names)).toBe("Swap with session");
  });
  it("nothing being dragged: no label", () => {
    expect(dropLabel(at([1, null]), null, 1, names)).toBe("");
  });
});

describe("canDropOnSideline", () => {
  it("only a field tile can be dropped on the sideline", () => {
    expect(canDropOnSideline(at([1, null]), 1)).toBe(true);
    expect(canDropOnSideline(at([1, null]), 2)).toBe(false);
    expect(canDropOnSideline(at([1, null]), null)).toBe(false);
  });
});

describe("readDragKey", () => {
  it("reads our own drag type only", () => {
    const dt = (data: Record<string, string>) => ({ types: Object.keys(data), getData: (t: string) => data[t] ?? "" });
    expect(readDragKey(dt({ [DRAG_MIME]: "4" }))).toBe(4);
    expect(readDragKey(dt({ "text/plain": "4" }))).toBe(null);
    expect(readDragKey(dt({ [DRAG_MIME]: "x" }))).toBe(null);
    expect(readDragKey(null)).toBe(null);
  });
});

describe("stableOrder", () => {
  it("keeps the order a drag started with, so no node moves under the pointer", () => {
    expect(stableOrder([3, 1, 2], [1, 2, 3])).toEqual([3, 1, 2]);
  });
  it("drops keys that left and appends new ones at the end", () => {
    expect(stableOrder([3, 1, 2], [2, 4, 3])).toEqual([3, 2, 4]);
  });
  it("with no frozen order, uses the new one", () => {
    expect(stableOrder(null, [2, 1])).toEqual([2, 1]);
  });
});
