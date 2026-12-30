import { useCallback, useState, type DragEvent, type MouseEvent } from "react";
import type { SessionStatus } from "../net/hubClient";
import { alertLevel, pillLabel } from "../tiles/tileModel";
import { pulseSeconds } from "../tiles/alerts";
import { useSettings } from "../theme/SettingsContext";
import { useClock } from "../util/clock";
import type { Dock } from "./fieldState";
import { HeadMenu, type HeadMenuItem } from "../tiles/HeadMenu";
import { busyReason, chipMenu, sleepAge, type ChipAction } from "./sleep";
import { ChipConfirm } from "./ChipConfirm";
import "./Sideline.css";

export interface ChipInfo { key: number; name: string; color: string; status: SessionStatus | null; agents?: number; vtn?: string; autoResume?: boolean }
/** A sleeping tab (v1.0.37): no session, only what waking it needs; `sleptAt` is Unix ms. */
export interface SleeperInfo { key: number; name: string; color: string; sleptAt: number | null; autoResume?: boolean }

/** What the sideline's tab menus do. */
export interface SidelineActions {
  onPromote: (key: number) => void; // a click, or Open
  onSleep: (key: number) => void; // already confirmed when busy
  onCloseSession: (key: number) => void; // already confirmed when busy
  onWake: (key: number, fresh: boolean) => void;
  onCloseTab: (key: number) => void; // a sleeping tab: nothing to stop
  onAutoResume: (key: number, on: boolean) => void; // the tab's Auto-resume switch (v1.0.43)
}

const ICONS: Record<ChipAction, string> = { open: "↑", sleep: "☾", close: "✕", wake: "☀", fresh: "＋", autoresume: "↻" };

/** Drag and drop on the sideline: chips are grabbed; a field tile dropped here goes back to the sideline. */
export interface SidelineDrag {
  enabled: boolean; // off while something is popped out or full screen
  dragging: number | null; // the chip being dragged (dimmed)
  hot: boolean; // a field tile is over the sideline
  onStart: (key: number, e: DragEvent<HTMLElement>) => void;
  onEnd: () => void;
  onOver: (e: DragEvent<HTMLElement>) => void;
  onLeave: (e: DragEvent<HTMLElement>) => void;
  onDrop: (e: DragEvent<HTMLElement>) => void;
}

/** A status dot's look: waiting is amber (red for a permission ask); working, or subagents still running, glows green; the rest muted. */
export function dotState(s: SessionStatus | null, agents = 0): string {
  if (!s || s.ended) return "idle";
  if (s.state === "permission") return "permission";
  if (s.state === "working" || agents > 0) return "working";
  return s.state === "your_turn" ? "waiting" : "idle";
}

type MenuAt = { key: number; asleep: boolean; x: number; y: number };
type ConfirmAt = { key: number; kind: "sleep" | "close"; text: string; x: number; y: number };

/**
 * Sessions that aren't on the field, as chips (already sorted: waiting first, then open order). A click promotes.
 * Sleeping tabs (already sorted, most recently slept first) sit under an Asleep label pinned to the bottom (a row's
 * end in the top dock); a click wakes one. Right-click: Open / Sleep / Close session, or Wake / Wake fresh / Close tab.
 */
export function Sideline({ dock, open, chips, sleepers = [], actions, drag }: {
  dock: Dock; open: boolean; chips: ChipInfo[]; sleepers?: SleeperInfo[]; actions: SidelineActions; drag?: SidelineDrag;
}) {
  const [menu, setMenu] = useState<MenuAt | null>(null);
  const [confirm, setConfirm] = useState<ConfirmAt | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);
  const cancelConfirm = useCallback(() => setConfirm(null), []);
  const openMenu = (key: number, asleep: boolean) => (e: MouseEvent) => {
    e.preventDefault();
    setConfirm(null);
    setMenu({ key, asleep, x: e.clientX, y: e.clientY });
  };
  const autoOf = (m: MenuAt) => (m.asleep ? sleepers.find((s) => s.key === m.key) : chips.find((c) => c.key === m.key))?.autoResume !== false;
  const act = (m: MenuAt, id: ChipAction) => {
    setMenu(null);
    if (id === "autoresume") return actions.onAutoResume(m.key, !autoOf(m));
    if (id === "wake" || id === "fresh") return actions.onWake(m.key, id === "fresh");
    if (id === "open") return actions.onPromote(m.key);
    if (m.asleep) return actions.onCloseTab(m.key);
    const c = chips.find((x) => x.key === m.key);
    if (!c) return;
    const why = busyReason(c.status, c.agents ?? 0); // read now: it may have finished since the menu opened
    const go = id === "sleep" ? actions.onSleep : actions.onCloseSession;
    if (!why) return go(m.key);
    setConfirm({ key: m.key, kind: id === "sleep" ? "sleep" : "close", x: m.x, y: m.y,
      text: `${c.name} ${why}. ${id === "sleep" ? "Sleep it anyway? Claude stops." : "Stop it and close the session?"}` });
  };
  const items: HeadMenuItem[] = menu ? chipMenu(menu.asleep, autoOf(menu)).map((e): HeadMenuItem => ({
    id: e.id, icon: ICONS[e.id], label: e.label, divider: e.divider, onSelect: () => act(menu, e.id),
    ...(e.checkbox ? { role: "menuitemcheckbox", checked: !!e.checked } : {}),
    // still starting: nothing to sleep yet, nor a session to switch
    disabled: (e.id === "sleep" || (e.id === "autoresume" && !menu.asleep)) && !chips.find((c) => c.key === menu.key)?.status,
  })) : [];
  return (
    <aside className="sideline" data-dock={dock} data-open={open ? "" : undefined} aria-label="Minimized sessions" aria-hidden={!open} inert={!open}
      data-drop-hot={drag?.hot ? "" : undefined} onDragOver={drag?.onOver} onDragLeave={drag?.onLeave} onDrop={drag?.onDrop}>
      {sleepers.length > 0 && <div className="sl-label sl-section">Active <span className="sl-count">{chips.length}</span></div>}
      {chips.length === 0 && <div className="sl-label sl-empty">All sessions are open</div>}
      {chips.map((c) => <Chip key={c.key} c={c} drag={drag} onPromote={actions.onPromote} onMenu={openMenu(c.key, false)} />)}
      {sleepers.length > 0 && (
        <div className="sl-sleepzone" role="group" aria-label="Asleep">
          <div className="sl-label sl-section">Asleep <span className="sl-count">{sleepers.length}</span></div>
          {sleepers.map((s) => <Sleeper key={s.key} s={s} onWake={() => actions.onWake(s.key, false)} onMenu={openMenu(s.key, true)} />)}
        </div>
      )}
      {menu && items.length > 0 && <HeadMenu anchor={{ x: menu.x, y: menu.y }} items={items} label="Tab" onDismiss={closeMenu} />}
      {confirm && (
        <ChipConfirm x={confirm.x} y={confirm.y} text={confirm.text} action={confirm.kind === "sleep" ? "Sleep" : "Stop & close"} onCancel={cancelConfirm}
          onConfirm={() => {
            setConfirm(null);
            (confirm.kind === "sleep" ? actions.onSleep : actions.onCloseSession)(confirm.key);
          }} />
      )}
    </aside>
  );
}

/** A moon, in place of a sleeping tab's status dot. */
function MoonIcon() {
  return <svg className="sl-moon" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M6 1a7 7 0 1 0 9 9A6 6 0 0 1 6 1z" /></svg>;
}

/** A sleeping tab: a slim row (no card), its color bar, a moon, the name and how long it has slept. A click wakes it. */
function Sleeper({ s, onWake, onMenu }: { s: SleeperInfo; onWake: () => void; onMenu: (e: MouseEvent) => void }) {
  const age = useClock((now) => (s.sleptAt === null ? "" : sleepAge(now * 1000 - s.sleptAt)));
  return (
    <button className="sl-chip sl-asleep" style={{ ["--pc" as string]: s.color }} data-chip-key={s.key} data-asleep=""
      title={`${s.name}: asleep${age ? ` (${age === "now" ? "just now" : age})` : ""}. Click to wake it (resumes the conversation); right-click for more`}
      onClick={onWake} onContextMenu={onMenu}>
      <span className="sl-bar" />
      <MoonIcon />
      <span className="sl-name">{s.name}</span>
      {age && <span className="sl-age">{age}</span>}
    </button>
  );
}

/** One chip. Its alert level and tooltip depend on the clock, so it reads it itself (through selectors) and the sideline needs no tick. */
function Chip({ c, drag, onPromote, onMenu }: { c: ChipInfo; drag?: SidelineDrag; onPromote: (key: number) => void; onMenu: (e: MouseEvent) => void }) {
  const pulseFor = pulseSeconds(useSettings().settings.pulse);
  const alert = useClock((now) => (c.status ? alertLevel(c.status, now, pulseFor) : "none"));
  const label = useClock((now) => (c.status ? pillLabel(c.status, now) : "Starting…"));
  return (
    <button className="sl-chip" style={{ ["--pc" as string]: c.color, ["--vtn" as string]: c.vtn }} data-chip-key={c.key}
      data-vtn={c.vtn ? "" : undefined} data-dragging={drag?.dragging === c.key ? "" : undefined}
      draggable={!!drag?.enabled} onDragStart={drag?.enabled ? (e) => drag.onStart(c.key, e) : undefined} onDragEnd={drag?.onEnd}
      data-alert={alert === "none" ? undefined : alert} data-state={c.status?.state ?? "starting"}
      title={`${c.name} — ${label}${c.agents ? ` · ${c.agents} agent${c.agents === 1 ? "" : "s"} running` : ""}`} onClick={() => onPromote(c.key)} onContextMenu={onMenu}>
      <span className="sl-bar" />
      <span className="sl-dot" data-s={dotState(c.status, c.agents)} />
      <span className="sl-name">{c.name}</span>
    </button>
  );
}

/** A window with a left panel; the panel is filled while it is shown. */
function PanelIcon({ open }: { open: boolean }) {
  return (
    <svg width="16" height="14" viewBox="0 0 16 14" aria-hidden fill="none" stroke="currentColor" strokeWidth="1.4">
      <rect x="0.7" y="0.7" width="14.6" height="12.6" rx="2" />
      <line x1="5.5" y1="1" x2="5.5" y2="13" />
      {open && <rect x="1.4" y="1.4" width="3.6" height="11.2" rx="1" fill="currentColor" stroke="none" />}
    </svg>
  );
}

/** The title-bar toggle (an icon, no text). Closed, it carries an amber count of hidden sessions waiting on you. */
export function SidelineToggle({ open, waiting, onToggle }: { open: boolean; waiting: number; onToggle: () => void }) {
  return (
    <button className="side-toggle" aria-pressed={open} title="Show or hide minimized sessions (Ctrl+Shift+B)" aria-label="Minimized sessions" onClick={onToggle}>
      <PanelIcon open={open} />
      {!open && waiting > 0 && <span className="side-badge" aria-label={`${waiting} waiting`}>{waiting}</span>}
    </button>
  );
}
