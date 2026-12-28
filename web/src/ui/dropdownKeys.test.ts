import { describe, expect, it } from "vitest";
import { dropdownKey } from "./dropdownKeys";

const closed = { open: false, active: 0 };
const open = (active: number) => ({ open: true, active });

describe("dropdownKey when closed", () => {
  it("opens on ArrowDown, ArrowUp, Enter and Space at the selected option", () => {
    for (const k of ["ArrowDown", "ArrowUp", "Enter", " "]) {
      expect(dropdownKey(closed, k, 3, 2)).toEqual({ state: open(2), handled: true });
    }
  });
  it("starts at the first option when nothing is selected", () => {
    expect(dropdownKey(closed, "ArrowDown", 3, -1).state).toEqual(open(0));
  });
  it("leaves other keys alone", () => {
    expect(dropdownKey(closed, "Escape", 3, 0).handled).toBe(false);
    expect(dropdownKey(closed, "a", 3, 0).handled).toBe(false);
  });
});

describe("dropdownKey when open", () => {
  it("moves with the arrows and stops at the ends", () => {
    expect(dropdownKey(open(0), "ArrowDown", 3, 0)).toEqual({ state: open(1), handled: true });
    expect(dropdownKey(open(2), "ArrowDown", 3, 0).state).toEqual(open(2));
    expect(dropdownKey(open(1), "ArrowUp", 3, 0).state).toEqual(open(0));
    expect(dropdownKey(open(0), "ArrowUp", 3, 0).state).toEqual(open(0));
    expect(dropdownKey(open(1), "Home", 3, 0).state).toEqual(open(0));
    expect(dropdownKey(open(0), "End", 3, 0).state).toEqual(open(2));
  });
  it("chooses the active option on Enter and closes", () => {
    expect(dropdownKey(open(1), "Enter", 3, 0)).toEqual({ state: { open: false, active: 1 }, handled: true, choose: 1 });
  });
  it("closes on Esc and consumes it, so it never reaches the terminal", () => {
    expect(dropdownKey(open(1), "Escape", 3, 0)).toEqual({ state: { open: false, active: 1 }, handled: true });
  });
  it("closes on Tab but lets focus move on", () => {
    expect(dropdownKey(open(1), "Tab", 3, 0)).toEqual({ state: { open: false, active: 1 }, handled: false });
  });
});
