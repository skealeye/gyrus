import { describe, expect, it } from "vitest";
import { clockText, resumeLabel, resumePill, skipText } from "./resume";
import type { SessionControls } from "../net/hubClient";

const at = (y: number, mo: number, d: number, h: number, mi: number) => new Date(y, mo - 1, d, h, mi).getTime() / 1000;
const NOW = new Date(2026, 11, 29, 14, 0); // Tue 29 Dec 2026, 2:00pm local
const ctl = (c: Partial<SessionControls>): SessionControls => ({ pending: {}, waiting: null, restarting: false, remote: false, verbose: false, ...c });

describe("clockText", () => {
  it("is 12-hour with am/pm and minutes", () => {
    expect(clockText(new Date(2026, 0, 1, 15, 45))).toBe("3:45pm");
    expect(clockText(new Date(2026, 0, 1, 9, 0))).toBe("9:00am");
    expect(clockText(new Date(2026, 0, 1, 0, 5))).toBe("12:05am");
    expect(clockText(new Date(2026, 0, 1, 12, 0))).toBe("12:00pm");
  });
});

describe("resumeLabel", () => {
  it("today: the time", () => {
    expect(resumeLabel(at(2026, 12, 29, 15, 45), NOW)).toBe("Resuming at 3:45pm");
    expect(resumeLabel(at(2026, 12, 29, 23, 59), NOW)).toBe("Resuming at 11:59pm");
  });
  it("another day: the weekday too", () => {
    expect(resumeLabel(at(2026, 12, 30, 0, 30), NOW)).toBe("Resuming Wed 12:30am");
    expect(resumeLabel(at(2027, 1, 5, 9, 0), NOW)).toBe("Resuming Tue 9:00am");
  });
});

describe("resumePill", () => {
  it("the wait, else why Gyrus didn't resume, else nothing", () => {
    expect(resumePill(ctl({ resumeAt: at(2026, 12, 29, 15, 45), resumeBy: "claude" }), NOW)).toBe("Resuming at 3:45pm");
    expect(resumePill(ctl({ resumeAt: null, resumeBy: "claude" }), NOW)).toBe("Resuming at the reset");
    expect(resumePill(ctl({ resumeNote: "draft" }), NOW)).toBe(skipText("draft"));
    expect(resumePill(ctl({}), NOW)).toBeNull();
    expect(resumePill(null, NOW)).toBeNull();
  });
  it("skip texts say why", () => {
    expect(skipText("draft")).toMatch(/text in the prompt/);
    expect(skipText("busy")).toMatch(/busy/);
    expect(skipText("again")).toMatch(/again/);
    expect(skipText("unknown")).toMatch(/reset time/);
  });
});
