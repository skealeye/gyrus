import type { SessionStatus } from "../net/hubClient";
import type { Settings } from "../theme/settings";

export const PULSE_OPTIONS: { value: Settings["pulse"]; label: string; seconds: number }[] = [
  { value: "30s", label: "30 seconds", seconds: 30 },
  { value: "2m", label: "2 minutes", seconds: 120 },
  { value: "until", label: "Until answered", seconds: Infinity },
];

/** How long the your-turn pulse runs before the steady glow; Infinity = until the status leaves waiting. */
export function pulseSeconds(pulse: Settings["pulse"]): number {
  return PULSE_OPTIONS.find((o) => o.value === pulse)?.seconds ?? 120;
}

export type NotifyContext = {
  sid: string;
  /** The Gyrus window has the keyboard (document.hasFocus() and visible). */
  windowFocused: boolean;
  /** The session of the focused tile, if any. */
  focusedSid: string | null;
};

const waiting = (s: SessionStatus | undefined) => !!s && !s.ended && (s.state === "your_turn" || s.state === "permission");

/**
 * Whether a status update should play the sound / flash the taskbar: it is the change into your turn or permission
 * (not a repeat, not a first status such as a restore at launch), and Gyrus isn't focused on that session.
 */
export function shouldNotify(prev: SessionStatus | undefined, next: SessionStatus, ctx: NotifyContext): boolean {
  if (!prev || !waiting(next) || waiting(prev)) return false;
  return !ctx.windowFocused || ctx.focusedSid !== ctx.sid;
}
