import { meterView, resetsLabel } from "./format";
import type { LimitWindow, MeterView } from "./format";
import { useClock } from "../util/clock";
import "./UsageMeter.css";

interface Props { label: string; window: LimitWindow; at: number | null; }

/** Reads the clock itself, through a selector that returns what is shown: it re-renders only when that text changes (a minute), not every second. */
export function UsageMeter({ label, window, at }: Props) {
  const shown = useClock((now) => { const v = meterView(window, at, now); return JSON.stringify([v, v.reset ? "" : resetsLabel(window?.resets_at ?? null, now)]); });
  const [v, resets] = JSON.parse(shown) as [MeterView, string];
  return (
    <div className="meter" data-stale={v.stale ? "" : undefined} data-warn={v.warn ? "" : undefined} title={v.asOf || undefined}>
      <span className="meter-label">{label}</span>
      <div className="meter-bar" role="progressbar" aria-label={`${label} usage`} aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={v.pct === null ? undefined : Math.round(v.pct)} aria-valuetext={v.label}>
        <div className="meter-fill" style={{ width: `${v.pct ?? 0}%` }} />
      </div>
      <span className="meter-pct">{v.label}</span>
      {resets && <span className="meter-resets">{resets}</span>}
    </div>
  );
}

export function RemoteChip({ count }: { count: number }) {
  if (count <= 0) return null;
  return (
    <button className="remote-chip" title="Sessions with remote access on">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--ok)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M4 10a7 7 0 0 0 10 10z" /><path d="M9 15l3-3" /><path d="M14 4a6 6 0 0 1 6 6" /><path d="M14 8a2 2 0 0 1 2 2" />
      </svg>
      {count} remote
    </button>
  );
}
