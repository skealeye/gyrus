/** Auto-resume after a usage limit (v1.0.43): what a tile's status pill says while it waits. Pure. */
import type { ResumeNote, SessionControls } from "../net/hubClient";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "3:45pm", "9:00am", "12:05am": local time. */
export function clockText(d: Date): string {
  const h = d.getHours();
  return `${h % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")}${h < 12 ? "am" : "pm"}`;
}

/** "Resuming at 3:45pm" when it is today (local), else "Resuming Tue 9:00am". `at` is Unix seconds. */
export function resumeLabel(at: number, now: Date): string {
  const d = new Date(at * 1000);
  const today = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
  return today ? `Resuming at ${clockText(d)}` : `Resuming ${DAYS[d.getDay()]} ${clockText(d)}`;
}

/** Why Gyrus didn't type "resume" at the reset. */
export function skipText(note: ResumeNote): string {
  switch (note) {
    case "draft": return "Didn't resume: text in the prompt";
    case "busy": return "Didn't resume: Claude was busy";
    case "again": return "Limit hit again: not resumed";
    case "unknown": return "Didn't resume: no reset time known";
  }
}

/** The pill's text for the wait (or a skipped resume), or null when there is none. */
export function resumePill(c: SessionControls | null, now: Date): string | null {
  if (!c) return null;
  if (typeof c.resumeAt === "number") return resumeLabel(c.resumeAt, now);
  if (c.resumeBy) return "Resuming at the reset";
  if (c.resumeNote) return skipText(c.resumeNote);
  return null;
}
