import { describe, expect, it } from "vitest";
import type { SessionStatus } from "../net/hubClient";
import { alertLevel, needsStopConfirm, pillLabel, projectColor, tileColor, tileName } from "./tileModel";

const COLORS = ["#4dabf7", "#69db7c", "#ffa94d", "#da77f2", "#ff8787", "#3bc9db"];
const st = (state: SessionStatus["state"], since = 1000, ended = false): SessionStatus => ({ state, since, message: "", ended });

describe("tileModel", () => {
  it("projectColor is stable and case-insensitive", () => {
    const a = projectColor("D:\\Git\\Gyrus");
    expect(COLORS).toContain(a);
    expect(projectColor("D:\\Git\\Gyrus")).toBe(a);
    expect(projectColor("d:/git/gyrus/")).toBe(a);
  });

  it("tileName dedupes same folder", () => {
    expect(tileName("D:\\Git\\Gyrus", [])).toBe("Gyrus");
    expect(tileName("D:\\Git\\Gyrus", ["Gyrus"])).toBe("Gyrus · 2");
    expect(tileName("D:\\Git\\Gyrus", ["Gyrus", "Gyrus · 2"])).toBe("Gyrus · 3");
  });

  it("tileName honours custom base", () => {
    expect(tileName("D:\\Git\\Gyrus", [], "Hub")).toBe("Hub");
    expect(tileName("D:\\Git\\Gyrus", ["Hub"], "Hub")).toBe("Hub · 2");
  });

  it("tileColor prefers saved color", () => {
    const f = "D:\\Git\\Gyrus";
    expect(tileColor(f, {})).toBe(projectColor(f));
    expect(tileColor(f, { "d:\\git\\gyrus": { folder: f, color: "#9aa1ad" } })).toBe("#9aa1ad");
    expect(tileColor("d:/git/gyrus", { "d:\\git\\gyrus": { folder: f, color: "#ffd43b" } })).toBe("#ffd43b");
    expect(tileColor(f, { "d:\\git\\gyrus": { folder: f, name: "Hub" } })).toBe(projectColor(f));
  });

  it("pillLabel formats each state", () => {
    expect(pillLabel(st("starting"), 1000)).toBe("Starting…");
    expect(pillLabel(st("working"), 1134)).toBe("Working · 2m 14s");
    expect(pillLabel(st("working"), 1045)).toBe("Working · 45s");
    expect(pillLabel(st("your_turn"), 1180)).toBe("Your turn · 3m");
    expect(pillLabel(st("permission"), 1500)).toBe("Needs permission");
    expect(pillLabel(st("idle"), 1000 + 24 * 60), ).toBe("Idle · 24m");
    expect(pillLabel(st("working"), 1000 + 3600 + 5 * 60 + 9)).toBe("Working · 1h 5m");
    expect(pillLabel(st("idle", 1000, true), 5000)).toBe("Session ended");
  });

  it("alertLevel pulses then glows after 120s", () => {
    expect(alertLevel(st("your_turn"), 1000 + 119)).toBe("pulse");
    expect(alertLevel(st("permission"), 1000 + 120)).toBe("glow");
    expect(alertLevel(st("working"), 1010)).toBe("none");
    expect(alertLevel(st("idle"), 1010)).toBe("none");
  });

  it("alertLevel none when ended", () => {
    expect(alertLevel(st("your_turn", 1000, true), 1010)).toBe("none");
  });
});

describe("needsStopConfirm", () => {
  it("asks only while a turn is in flight or blocked on permission", () => {
    expect(needsStopConfirm(st("working"))).toBe(true);
    expect(needsStopConfirm(st("permission"))).toBe(true);
    for (const state of ["starting", "your_turn", "idle"] as const) expect(needsStopConfirm(st(state))).toBe(false);
  });
  it("never asks for an ended or unknown session", () => {
    expect(needsStopConfirm({ ...st("working"), ended: true })).toBe(false);
    expect(needsStopConfirm(null)).toBe(false);
  });
});
