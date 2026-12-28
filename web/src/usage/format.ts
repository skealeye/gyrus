// Pure helpers for the limit meters and the stats line. Times are Unix seconds.
import type { Limits, LimitWindow } from "../net/hubClient";
export type { Limits, LimitWindow };


export type MeterView = { pct: number | null; label: string; warn: boolean; stale: boolean; reset: boolean; asOf: string };

const STALE_AFTER = 10 * 60;
const WARN_ABOVE = 80;

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function clock(sec: number): string {
  return new Date(sec * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

export function meterView(window: LimitWindow, at: number | null, now: number): MeterView {
  const age = isNum(at) ? Math.max(0, now - at) : 0;
  const stale = isNum(at) && age > STALE_AFTER;
  const asOf = !isNum(at) ? "" : stale ? `As of ${clock(at)} (${Math.floor(age / 60)} min ago)` : `As of ${clock(at)} · usage can lag a few minutes`;
  const none = { pct: null, label: "—", warn: false, stale, reset: false, asOf };
  if (!window || !isNum(window.pct)) return none;
  if (isNum(window.resets_at) && window.resets_at <= now) return { ...none, label: "reset", reset: true };
  const pct = Math.max(0, Math.min(100, window.pct));
  return { pct, label: `${Math.round(pct)}%`, warn: pct > WARN_ABOVE, stale, reset: false, asOf };
}

export function resetsLabel(resets_at: number | null, now: number): string {
  if (!isNum(resets_at) || resets_at <= now) return "";
  const left = resets_at - now;
  if (left < 24 * 3600) {
    const h = Math.floor(left / 3600);
    const m = Math.floor((left % 3600) / 60);
    return h > 0 ? `resets in ${h}h ${m}m` : `resets in ${m}m`;
  }
  const d = new Date(resets_at * 1000);
  const wd = d.toLocaleDateString("en-US", { weekday: "short" });
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", ...(d.getMinutes() ? { minute: "2-digit" } : {}) });
  return `resets ${wd} ${time}`;
}

export function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${+(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1000) return `${+(n / 1000).toFixed(1)}k`;
  return String(Math.round(n));
}
