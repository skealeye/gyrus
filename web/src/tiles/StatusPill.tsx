import type { SessionStatus } from "../net/hubClient";
import { pillLabel, STATE_COLOR } from "./tileModel";
import { useClock } from "../util/clock";

export function StatusPill({ status }: { status: SessionStatus | null }) {
  const label = useClock((now) => (status ? pillLabel(status, now) : "")); // re-renders when the text changes, once a second at most
  if (!status) return <span className="pill" style={{ color: "var(--muted)" }}>Starting…</span>;
  const color = status.ended ? "var(--muted)" : STATE_COLOR[status.state];
  return (
    <span className="pill" style={{ color, background: `color-mix(in srgb, ${color} 16%, transparent)` }}>
      {label}
    </span>
  );
}
