import { describe, expect, it } from "vitest";
import { breadcrumbs, filterDirs, folderName, moveSelection, pathFromInput, redirectToFilter } from "./pickerModel";

describe("breadcrumbs", () => {
  it("splits a drive path with a root crumb", () => {
    expect(breadcrumbs("D:\\Git\\Gyrus")).toEqual([
      { label: "This PC", path: null },
      { label: "D:", path: "D:\\" },
      { label: "Git", path: "D:\\Git" },
      { label: "Gyrus", path: "D:\\Git\\Gyrus" },
    ]);
  });
  it("handles a bare drive root, trailing slash and forward slashes", () => {
    expect(breadcrumbs("D:\\").map((c) => c.label)).toEqual(["This PC", "D:"]);
    expect(breadcrumbs("C:\\Users\\me\\").map((c) => c.path)).toEqual([null, "C:\\", "C:\\Users", "C:\\Users\\me"]);
    expect(breadcrumbs("C:/a/b").map((c) => c.path)).toEqual([null, "C:\\", "C:\\a", "C:\\a\\b"]);
  });
  it("null path is just This PC", () => {
    expect(breadcrumbs(null)).toEqual([{ label: "This PC", path: null }]);
  });
});

describe("folderName", () => {
  it("is the last segment", () => {
    expect(folderName("D:\\Git\\Gyrus")).toBe("Gyrus");
    expect(folderName("C:\\")).toBe("C:");
  });
});

describe("filterDirs", () => {
  const dirs = [{ name: "Alpha", path: "a" }, { name: "beta", path: "b" }, { name: "ALPHABET", path: "c" }];
  it("is a case-insensitive substring filter", () => {
    expect(filterDirs(dirs, "alph").map((d) => d.path)).toEqual(["a", "c"]);
    expect(filterDirs(dirs, "  ").length).toBe(3);
    expect(filterDirs(dirs, "zzz")).toEqual([]);
  });
});

describe("moveSelection", () => {
  it("starts at the ends from no selection", () => {
    expect(moveSelection(-1, 3, "down")).toBe(0);
    expect(moveSelection(-1, 3, "up")).toBe(2);
  });
  it("clamps at both ends", () => {
    expect(moveSelection(2, 3, "down")).toBe(2);
    expect(moveSelection(0, 3, "up")).toBe(0);
    expect(moveSelection(0, 3, "down")).toBe(1);
  });
  it("is -1 for an empty list", () => {
    expect(moveSelection(-1, 0, "down")).toBe(-1);
  });
});

describe("redirectToFilter", () => {
  it("sends printable keys from non-input, non-button targets to the filter", () => {
    expect(redirectToFilter("a", false, false, "other")).toBe(true);
    expect(redirectToFilter("a", false, false, "row")).toBe(true);
    expect(redirectToFilter(" ", false, false, "row")).toBe(true);
  });
  it("leaves Space and letters alone on buttons", () => {
    expect(redirectToFilter(" ", false, false, "button")).toBe(false);
    expect(redirectToFilter("a", false, false, "button")).toBe(false);
  });
  it("never redirects from the input, for chords, or for non-printable keys", () => {
    expect(redirectToFilter("a", false, false, "input")).toBe(false);
    expect(redirectToFilter("a", true, false, "other")).toBe(false);
    expect(redirectToFilter("a", false, true, "other")).toBe(false);
    expect(redirectToFilter("Enter", false, false, "other")).toBe(false);
    expect(redirectToFilter("Backspace", false, false, "other")).toBe(false);
  });
});

describe("pathFromInput", () => {
  it("takes drive, UNC and slashed paths; plain filters are not paths", () => {
    expect(pathFromInput("C:\\Users\\me\\Downloads\\some_tool_1.0_for_blender")).toBe("C:\\Users\\me\\Downloads\\some_tool_1.0_for_blender");
    expect(pathFromInput("C:/Users/me/")).toBe("C:\\Users\\me\\");
    expect(pathFromInput('  "D:\\Git\\Gyrus"  ')).toBe("D:\\Git\\Gyrus");
    expect(pathFromInput("\\\\fileserver\\Work")).toBe("\\\\fileserver\\Work");
    expect(pathFromInput("C:")).toBe("C:\\");
    expect(pathFromInput("keen")).toBeNull();
    expect(pathFromInput("my.folder_2")).toBeNull();
  });
});
