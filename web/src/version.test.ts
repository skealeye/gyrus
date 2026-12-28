import { describe, it, expect } from "vitest";
import { VERSION } from "./version";
import pkg from "../package.json?raw";

// The top bar shows VERSION. The 1.0.38 build still said 1.0.37 because only package.json was bumped.
describe("VERSION", () => {
  it("is the package version", () => {
    expect(VERSION).toBe((JSON.parse(pkg) as { version: string }).version);
  });
});
