import { describe, expect, it } from "vitest";
import { cleanName, projectKey } from "./names";

describe("names", () => {
  it("cleanName rejects blank and trims to 40", () => {
    expect(cleanName("   ")).toBeNull();
    expect(cleanName("")).toBeNull();
    expect(cleanName("  Hello  ")).toBe("Hello");
    expect(cleanName("x".repeat(80))).toBe("x".repeat(40));
    expect(cleanName(" " + "y".repeat(45) + " ")).toBe("y".repeat(40));
  });
  it("projectKey matches os.path.normcase on Windows", () => {
    expect(projectKey("D:/Git/Gyrus")).toBe("d:\\git\\gyrus");
    expect(projectKey("D:\\Git\\Gyrus")).toBe("d:\\git\\gyrus");
  });
});
