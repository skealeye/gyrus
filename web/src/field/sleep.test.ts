import { describe, expect, it } from "vitest";
import { asleepOrder, autoSleepDue, busyReason, autoSleepMs, chipMenu, sleepAge, sleepBusy } from "./sleep";
import type { SessionStatus } from "../net/hubClient";

const st = (state: SessionStatus["state"], since = 0, ended = false): SessionStatus => ({ state, since, message: "", ended });
const MIN = 60_000;

describe("autoSleepMs", () => {
  it("maps each choice", () => {
    expect(autoSleepMs("15m")).toBe(15 * MIN);
    expect(autoSleepMs("30m")).toBe(30 * MIN);
    expect(autoSleepMs("1h")).toBe(60 * MIN);
    expect(autoSleepMs("2h")).toBe(120 * MIN);
    expect(autoSleepMs("off")).toBeNull();
  });
});

describe("sleepBusy", () => {
  it("is busy while working, asking permission or running agents", () => {
    expect(sleepBusy(st("working"), 0)).toBe(true);
    expect(sleepBusy(st("permission"), 0)).toBe(true);
    expect(sleepBusy(st("idle"), 2)).toBe(true);
    expect(sleepBusy(st("your_turn"), 1)).toBe(true);
  });
  it("is not busy when idle, your turn, ended or unknown", () => {
    expect(sleepBusy(st("idle"), 0)).toBe(false);
    expect(sleepBusy(st("your_turn"), 0)).toBe(false);
    expect(sleepBusy(st("working", 0, true), 3)).toBe(false);
    expect(sleepBusy(null, 0)).toBe(false);
  });
});

describe("autoSleepDue", () => {
  const base = { status: st("idle", 1000), agents: 0, onField: false, now: 1000_000 + 30 * MIN, delayMs: 30 * MIN };
  it("fires once an idle sideline session has been idle for the delay", () => {
    expect(autoSleepDue(base)).toBe(true);
    expect(autoSleepDue({ ...base, now: base.now - 1 })).toBe(false);
  });
  it("never fires for a busy, waiting, starting, ended or field session", () => {
    for (const s of ["working", "permission", "your_turn", "starting"] as const) expect(autoSleepDue({ ...base, status: st(s, 1000) })).toBe(false);
    expect(autoSleepDue({ ...base, status: st("idle", 1000, true) })).toBe(false);
    expect(autoSleepDue({ ...base, agents: 1 })).toBe(false);
    expect(autoSleepDue({ ...base, onField: true })).toBe(false);
    expect(autoSleepDue({ ...base, status: null })).toBe(false);
  });
  it("is off with no delay", () => expect(autoSleepDue({ ...base, delayMs: null })).toBe(false));
});

describe("sleepAge", () => {
  it("labels the time asleep", () => {
    expect(sleepAge(0)).toBe("now");
    expect(sleepAge(59_000)).toBe("now");
    expect(sleepAge(40 * MIN)).toBe("40m");
    expect(sleepAge(2 * 60 * MIN + 5 * MIN)).toBe("2h");
    expect(sleepAge(3 * 24 * 60 * MIN)).toBe("3d");
    expect(sleepAge(-5000)).toBe("now");
  });
});

describe("asleepOrder", () => {
  it("puts the most recently slept first; no time sorts last", () => {
    expect(asleepOrder([{ key: 1, sleptAt: 10 }, { key: 2, sleptAt: 30 }, { key: 3, sleptAt: null }, { key: 4, sleptAt: 20 }])).toEqual([2, 4, 1, 3]);
  });
});

describe("chipMenu", () => {
  it("awake: Open, Sleep, Auto-resume, then Close session after a divider", () => {
    expect(chipMenu(false).map((e) => [e.id, e.label, !!e.divider])).toEqual([["open", "Open", false], ["sleep", "Sleep", false], ["autoresume", "Auto-resume", true], ["close", "Close session", true]]);
  });
  it("asleep: Wake, Wake fresh, Auto-resume, then Close tab after a divider", () => {
    expect(chipMenu(true).map((e) => [e.id, e.label, !!e.divider])).toEqual([["wake", "Wake", false], ["fresh", "Wake fresh", false], ["autoresume", "Auto-resume", true], ["close", "Close tab", true]]);
  });
  it("Auto-resume is a checkbox showing the switch (on unless off)", () => {
    expect(chipMenu(false).find((e) => e.id === "autoresume")).toMatchObject({ checkbox: true, checked: true });
    expect(chipMenu(true, false).find((e) => e.id === "autoresume")).toMatchObject({ checkbox: true, checked: false });
  });
});

describe("busyReason", () => {
  it("says why a sleep or close asks first", () => {
    expect(busyReason(st("permission"), 2)).toBe("is waiting for your permission");
    expect(busyReason(st("working"), 0)).toBe("is working");
    expect(busyReason(st("your_turn"), 1)).toBe("has agents running");
    expect(busyReason(st("idle"), 0)).toBeNull();
  });
});

describe("autoSleepDue counts from when it left the field", () => {
  it("a session idle for an hour on the field isn't due the moment it leaves", () => {
    const now = 10_000_000;
    const o = { status: st("idle", (now - 60 * MIN) / 1000), agents: 0, onField: false, now, delayMs: 30 * MIN };
    expect(autoSleepDue({ ...o, offFieldAt: now - 1000 })).toBe(false);
    expect(autoSleepDue({ ...o, offFieldAt: now - 30 * MIN })).toBe(true);
    expect(autoSleepDue(o)).toBe(true); // unknown: idle time alone
  });
});
