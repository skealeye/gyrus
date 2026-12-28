import { describe, expect, it } from "vitest";
import type { SessionStatus } from "../net/hubClient";
import { alertLevel } from "./tileModel";
import { PULSE_OPTIONS, pulseSeconds, shouldNotify, type NotifyContext } from "./alerts";

const st = (state: SessionStatus["state"], since = 0, ended = false): SessionStatus => ({ state, since, ended, message: "" } as SessionStatus);
const away: NotifyContext = { sid: "a", windowFocused: false, focusedSid: "a" };
const elsewhere: NotifyContext = { sid: "a", windowFocused: true, focusedSid: "b" };
const here: NotifyContext = { sid: "a", windowFocused: true, focusedSid: "a" };

describe("pulse duration options", () => {
  it("offers 30 s, 2 min and until answered", () => {
    expect(PULSE_OPTIONS.map((o) => o.value)).toEqual(["30s", "2m", "until"]);
    expect(pulseSeconds("30s")).toBe(30);
    expect(pulseSeconds("2m")).toBe(120);
    expect(pulseSeconds("until")).toBe(Infinity);
  });
  it("sets how long alertLevel pulses before the steady glow", () => {
    const s = st("your_turn", 0);
    expect(alertLevel(s, 29, pulseSeconds("30s"))).toBe("pulse");
    expect(alertLevel(s, 31, pulseSeconds("30s"))).toBe("glow");
    expect(alertLevel(s, 119, pulseSeconds("2m"))).toBe("pulse");
    expect(alertLevel(s, 121, pulseSeconds("2m"))).toBe("glow");
    expect(alertLevel(s, 100000, pulseSeconds("until"))).toBe("pulse");
    expect(alertLevel(st("working", 0), 5, Infinity)).toBe("none");
  });
});

describe("alert fires once per new waiting", () => {
  it("fires on the change into your turn or permission, not on repeats", () => {
    expect(shouldNotify(st("working"), st("your_turn", 5), away)).toBe(true);
    expect(shouldNotify(st("working"), st("permission", 5), away)).toBe(true);
    expect(shouldNotify(st("idle"), st("your_turn", 5), away)).toBe(true);
    expect(shouldNotify(st("your_turn", 5), st("your_turn", 5), away)).toBe(false);
    expect(shouldNotify(st("your_turn", 5), st("permission", 6), away)).toBe(false);
  });
  it("does not fire for a first status (restore at launch), ended sessions or other states", () => {
    expect(shouldNotify(undefined, st("your_turn"), away)).toBe(false);
    expect(shouldNotify(st("working"), st("your_turn", 0, true), away)).toBe(false);
    expect(shouldNotify(st("your_turn"), st("working"), away)).toBe(false);
    expect(shouldNotify(st("working"), st("idle"), away)).toBe(false);
  });
});

describe("not when focused on that session", () => {
  it("fires when the window is in the background or another tile is focused", () => {
    expect(shouldNotify(st("working"), st("your_turn"), away)).toBe(true);
    expect(shouldNotify(st("working"), st("your_turn"), elsewhere)).toBe(true);
  });
  it("stays quiet when the window is focused on that session", () => {
    expect(shouldNotify(st("working"), st("your_turn"), here)).toBe(false);
  });
});

import { SOUND_CHOICES, SOUND_NOTES, soundLength } from "../ui/sounds";
describe("sounds", () => {
  it("are three short, gentle ones", () => {
    expect(SOUND_CHOICES.map((c) => c.value)).toEqual(["chime", "ping", "knock"]);
    for (const c of SOUND_CHOICES) {
      expect(soundLength(c.value)).toBeLessThan(0.55);
      for (const n of SOUND_NOTES[c.value]) expect(n.gain).toBeLessThanOrEqual(0.3);
    }
  });
});
