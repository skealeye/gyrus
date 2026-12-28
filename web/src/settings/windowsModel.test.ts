import { describe, expect, it } from "vitest";
import { NOT_INSTALLED, windowsRows } from "./windowsModel";

describe("windowsRows", () => {
  it("section shows state and disables from source", () => {
    const installed = windowsRows({ available: true, contextMenu: true });
    expect(installed.map((r) => [r.name, r.checked, r.disabled, r.note])).toEqual([
      ["contextMenu", true, false, null],
    ]);
    const source = windowsRows({ available: false, contextMenu: true });
    expect(source.every((r) => r.disabled && !r.checked && r.note === NOT_INSTALLED)).toBe(true);
  });

  it("uses the agreed labels", () => {
    const rows = windowsRows({ available: true, contextMenu: false });
    expect(rows).toHaveLength(1);
    const [menu] = rows;
    expect(menu.label).toBe("Add “Open in Gyrus” to the folder right-click menu");
    expect(menu.help).toContain("Show more options");
  });
});
