import type { SessionStatus } from "../net/hubClient";

const isWaiting = (s: SessionStatus | undefined): boolean =>
  !!s && !s.ended && (s.state === "your_turn" || s.state === "permission");

export function waitingCount(statuses: Record<string, SessionStatus>): number {
  return Object.values(statuses).filter(isWaiting).length;
}

/** Next waiting session after `current` in tile order, wrapping around; `current` itself is the last candidate. */
export function nextWaiting(order: string[], statuses: Record<string, SessionStatus>, current: string | null): string | null {
  const start = current === null ? -1 : order.indexOf(current);
  for (let i = 1; i <= order.length; i++) {
    const sid = order[(start + i + order.length) % order.length];
    if (isWaiting(statuses[sid])) return sid;
  }
  return null;
}
