import type { SessionControls, SessionStatus } from "../net/hubClient";
import { pillLabel, STATE_COLOR } from "./tileModel";
import { resumePill } from "./resume";
import { useClock } from "../util/clock";

/** `controls`: while the session waits for a usage limit to reset (v1.0.43) the pill says when it resumes. */
export function StatusPill({ status, controls }: { status: SessionStatus | null; controls?: SessionControls | null }) {
  // re-renders when the text changes, once a second at most
  const label = useClock((now) => {
    if (!status) return "";
    const wait = status.ended ? null : resumePill(controls ?? null, new Date(now * 1000));
    return wait ?? pillLabel(status, now);
  });
  if (!status) return <span className="pill" style={{ color: "var(--muted)" }}>Starting…</span>;
  const waiting = !status.ended && typeof controls?.resumeAt === "number";
  const color = status.ended ? "var(--muted)" : waiting ? "var(--muted)" : STATE_COLOR[status.state];
  return (
    <span className="pill" style={{ color, background: `color-mix(in srgb, ${color} 16%, transparent)` }}>
      {label}
    </span>
  );
}
