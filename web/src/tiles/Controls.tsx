import { useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { ControlKind, SessionControls, SessionStats } from "../net/hubClient";
import { Dropdown } from "../ui/Dropdown";
import { SnippetsButton, type SettingsJump } from "../snippets/SnippetsButton";
import type { SessionStatus } from "../net/hubClient";
import {
  currentModel, effortLabel, EFFORTS, MODEL_HINT, MODEL_TOP, MODELS, modelShown, OLDER_MODELS, pendingLabel, pendingWhy, remoteOn, satelliteLabel, sameChoice, fittingDetail, STATS_DETAILS, STATS_SLACK, statsLine, statsTooltip,
  VERBOSE, VERBOSE_HINT, verboseChange, verboseShown,
} from "./controlsModel";

const EFFORT_OPTIONS = EFFORTS.map((e) => ({ value: e, label: effortLabel(e) }));
const MODEL_DIVIDER = { before: MODEL_TOP, label: OLDER_MODELS };

interface Props {
  stats: SessionStats | null;
  controls: SessionControls | null;
  disabled?: boolean;
  placement?: "up" | "down";
  onControl: (kind: ControlKind, value: string) => void;
  onCancel: () => void; // Esc to Claude: stops a turn, or answers a permission prompt with No
  onDone: () => void; // a choice was made (sent or not): hand the keyboard back to the terminal
  snippets?: { // the Snippets button; left out where there is no session to write to
    folder: string | null; status: SessionStatus | null; live: boolean;
    write: (data: string) => boolean; visibleLines: () => string[]; onOpenSettings: (jump: SettingsJump) => void;
  };
}

/** Model / Thinking / Verbose dropdowns, Cancel, then the stats line. The hub queues slash commands; this only asks.
 *  The model changes for this session only (the hub picks it in /model's picker with "s"). */
export function Controls({ stats, controls, disabled, placement = "up", onControl, onCancel, onDone, snippets }: Props) {
  const model = currentModel(stats);
  const effort = typeof stats?.effort === "string" ? stats.effort : null;
  const pModel = controls?.pending.model;
  const pEffort = controls?.pending.effort;
  const why = pendingWhy(controls);
  const pick = (kind: "model" | "effort", current: string | null, pending: string | undefined) => (v: string) => {
    if (!sameChoice(v, current, pending)) onControl(kind, v);
    onDone();
  };
  return (
    <div className="ctl-row">
      <Dropdown label="Model" options={MODELS} selected={pModel ?? model} placement={placement} disabled={disabled}
        shown={pModel ? pendingLabel("model", pModel) : modelShown(stats)} pending={!!pModel} note={pModel ? why : undefined}
        footer={MODEL_HINT} divider={MODEL_DIVIDER} onChoose={pick("model", model, pModel)} />
      <Dropdown label="Thinking" options={EFFORT_OPTIONS} selected={pEffort ?? effort} placement={placement} disabled={disabled}
        shown={pEffort ? pendingLabel("effort", pEffort) : effortLabel(effort)} pending={!!pEffort} note={pEffort ? why : undefined}
        onChoose={pick("effort", effort, pEffort)} />
      <Dropdown label="Verbose" options={VERBOSE} selected={controls?.pending.verbose ?? (controls?.verbose ? "on" : "off")}
        placement={placement} disabled={disabled || !!controls?.restarting} shown={verboseShown(controls)}
        pending={!!controls?.pending.verbose} note={controls?.pending.verbose && !controls.restarting ? why : undefined}
        footer={VERBOSE_HINT}
        onChoose={(v) => {
          const send = verboseChange(controls, v as "on" | "off");
          if (send) onControl("verbose", send);
          onDone();
        }} />
      {snippets && <SnippetsButton {...snippets} placement={placement} onDone={onDone} />}
      <button type="button" className="ctl-cancel" title="Stop Claude (Esc)" disabled={disabled}
        onMouseDown={(e) => e.preventDefault() /* the terminal keeps the keyboard */}
        onClick={() => { onCancel(); onDone(); }}>
        <svg width="11" height="11" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor" /></svg>
        Cancel
      </button>
      {placement !== "up" && <span className="ctl-spacer" />}
      <StatsText stats={stats} fit={placement === "up"} />
    </div>
  );
}

/** With `fit`, shows the most detailed stats line that fits the room the rest of the row leaves (the panel under the
 *  terminal spans the tile, so that room follows the tile's width). The row wraps when the controls don't fit on one
 *  line: the stats then sit after the last control on its line, or, when even the shortest line doesn't fit there,
 *  on a line of their own (data-own-line), and take that line's width. Without `fit` (full-screen header), the full line.
 *  Every line sits in its own hidden probe, and one ResizeObserver watches the row, the other controls and the probes,
 *  so a new window size, dropdown label or stats value all re-pick. The callback only reads layout that is already
 *  done (writing probe text there forced a reflow per line, per tile, every frame of a window drag) and applies the
 *  choice with flushSync, before that frame paints, instead of one frame late. */
export function StatsText({ stats, fit }: { stats: SessionStats | null; fit?: boolean }) {
  const ref = useRef<HTMLSpanElement>(null);
  const probes = useRef<HTMLSpanElement>(null);
  const [detail, setDetail] = useState(0);
  const detailRef = useRef(detail);
  detailRef.current = detail;
  const [ownLine, setOwnLine] = useState(false);
  const ownLineRef = useRef(ownLine);
  ownLineRef.current = ownLine;
  const lines = Array.from({ length: STATS_DETAILS }, (_, d) => statsLine(stats, d));
  useLayoutEffect(() => {
    const el = ref.current, row = el?.parentElement, box = probes.current;
    if (!fit || !el || !row || !box) return;
    const others = Array.from(row.children).filter((c): c is HTMLElement => c !== el && !c.classList.contains("ctl-spacer"));
    const last = others[others.length - 1];
    const pick = () => {
      const gap = parseFloat(getComputedStyle(row).columnGap) || 0;
      // The room after the last control on its line (the row wraps, so that's not the row minus every control).
      // The stats item has flex-basis 0, so it never moves a control to another line and this stays the same either way.
      const end = last ? last.offsetLeft - row.offsetLeft + last.offsetWidth + gap : 0;
      const lineRoom = row.clientWidth - end;
      const widths = Array.from(box.children, (p) => (p as HTMLElement).offsetWidth);
      const own = widths[widths.length - 1] > lineRoom; // not even the shortest line fits there: a line of its own
      const next = fittingDetail(widths, own ? row.clientWidth : lineRoom, own === ownLineRef.current ? detailRef.current : undefined, STATS_SLACK);
      if (next !== detailRef.current || own !== ownLineRef.current) {
        detailRef.current = next;
        ownLineRef.current = own;
        flushSync(() => { setDetail(next); setOwnLine(own); });
      }
    };
    const ro = new ResizeObserver(pick);
    for (const t of [row, ...others, ...Array.from(box.children)]) ro.observe(t);
    return () => ro.disconnect();
  }, [fit]);
  return (
    <span ref={ref} className="ctl-stats" title={statsTooltip(stats)} data-fit={fit ? "" : undefined} data-own-line={fit && ownLine ? "" : undefined}>
      {lines[fit ? detail : 0]}
      {fit && (
        <span ref={probes} className="ctl-stats-probes" aria-hidden>
          {lines.map((t, d) => <span key={d} className="ctl-stats-probe">{t}</span>)}
        </span>
      )}
    </span>
  );
}

/** Header button: the dish icon, green while remote access is on (or about to be). */
export function SatelliteButton({ controls, disabled, onToggle }: { controls: SessionControls | null; disabled?: boolean; onToggle: () => void }) {
  const on = remoteOn(controls);
  const pending = controls?.pending.remote !== undefined;
  const label = satelliteLabel(controls);
  return (
    <button className="chip sat-chip" aria-label={label} title={label} aria-pressed={on} disabled={disabled}
      data-on={on ? "" : undefined} data-pending={pending ? "" : undefined} onClick={onToggle}>
      <DishIcon />
    </button>
  );
}

export function DishIcon({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 10a7 7 0 0 0 10 10z" /><path d="M9 15l3-3" /><path d="M14 4a6 6 0 0 1 6 6" /><path d="M14 8a2 2 0 0 1 2 2" />
    </svg>
  );
}
