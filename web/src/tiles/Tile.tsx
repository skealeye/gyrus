import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type DragEvent } from "react";
import { SpawnError, type AgentRow, type ControlKind, type HubClient, type ResumeSpec, type SessionControls, type SessionStats, type SessionStatus } from "../net/hubClient";
import { TerminalPane, type Finder, type ScreenReader } from "../TerminalPane";
import { StatusPill } from "./StatusPill";
import { alertLevel, needsStopConfirm } from "./tileModel";
import { busyReason } from "../field/sleep";
import { pulseSeconds } from "./alerts";
import { useClock } from "../util/clock";
import { tilePropsEqual } from "./tilePropsEqual";
import { useSettings } from "../theme/SettingsContext";
import { cleanName, MAX_NAME } from "./names";
import { TileMenu } from "./TileMenu";
import { focusTileBySid, shouldRestoreFocus } from "./focus";
import { Conversation } from "./Conversation";
import { shouldRefocusOnViewChange, terminalVisible, type TileMode, type TileView, type ViewAction } from "./views";
import type { SettingsJump } from "../snippets/SnippetsButton";
import { Controls, DishIcon, SatelliteButton } from "./Controls";
import { HeadMenu, type HeadMenuItem } from "./HeadMenu";
import { hiddenButtons, MIN_TEXT_W, type HeadButtonId } from "./headerFit";
import { remoteOn, remoteTarget, satelliteLabel } from "./controlsModel";
import { showToast } from "../ui/toastStore";
import { CLAUDE_MISSING_EVENT } from "../claude/claudeModel";
import { failText, restartResume, SPAWN_DEADLINE_MS } from "../persist/restore";
import { AgentChip } from "../agents/AgentChip";
import { AgentList, type ListCloseReason, type ListedRow } from "../agents/AgentList";
import { SpyIcon } from "../agents/SpyIcon";
import { CameraIcon, RecordIcon } from "./CaptureIcons";
import { onSessionGone, takeScreenshot, toggleRecording } from "../capture";
import { useFfmpeg, useRecordingSid } from "../useCapture";
import { listTitle, menuLabel } from "../agents/model";
import "./Tile.css";
import "../persist/persist.css";

export interface TileProps {
  client: HubClient;
  cwd: string;
  name: string;
  color: string; // saved project colour, else the auto one
  focused?: boolean;
  covered?: boolean; // Catch up is open over the field: no tile menu may stay open under it
  view?: TileView; // field (default), pop-out, or full screen: CSS states of this same element
  area?: string; // CSS grid-area of the tile's field slot; undefined = on the sideline (hidden, terminal still mounted)
  pinned?: boolean;
  onBench?: () => void; // ▾: send to the sideline
  onPin?: () => void; // 📌: toggle the pin
  onView?: (action: ViewAction) => void;
  waiting?: { count: number; color: string }; // shown in the full-screen bar, since the top bar is hidden there
  onJumpWaiting?: () => void;
  onFocusTile?: () => void; // pointer or keyboard focus entered this tile's body
  onFinder?: (find: Finder | null) => void; // the terminal's scrollback search, while it is mounted
  onSid?: (sid: string) => void; // reported once the hub has started the session
  onRename?: (name: string) => void; // already cleaned (non-blank, <= 40)
  onRecolor?: (color: string) => void;
  onOpenFolder?: () => void;
  onClose: () => void;
  tileKey?: string; // stable key, exposed as data-tile-key
  vtn?: string; // view-transition-name while a move runs (field tiles only; a sideline session's chip carries it)
  drag?: TileDrag; // grab by the header; absent or disabled while something is popped out or full screen
  restored?: boolean; // reopened from last time: a failed spawn shows "Can't reopen this session"
  resume?: ResumeSpec; // the restored conversation its first terminal resumes ("Resuming conversation…" until it starts)
  autoFocus?: boolean; // false: a restored tile that isn't the focused one doesn't grab the keyboard as it mounts
  onSpawnFailed?: (gray: boolean) => void; // gray: a restored session that can't reopen (its tile says so)
  onOpenSettings?: (jump: SettingsJump) => void; // Snippets: + New snippet / Edit snippets…
  onPickFolder?: () => void; // the gray tile's Pick another folder
  woke?: boolean; // woken from sleep: a failed resume shows "Can't reopen this session" with Wake fresh
  onSleep?: () => void; // ⋯ › Sleep (already confirmed when busy): Claude exits, the tab stays in the sideline asleep
  onWakeFresh?: () => void; // the gray tile's Wake fresh: a new session in the same folder
  autoResume?: boolean; // v1.0.43: false = its first session starts with Auto-resume off (a restore or a wake)
}

/** What a tile calls back, per session: the App keeps one stable set per key so a memoised Tile does not re-render for them. */
export interface TileFns {
  onBench: () => void; onPin: () => void; onView: (a: ViewAction) => void; onFocusTile: () => void; onSid: (sid: string) => void; onRename: (name: string) => void;
  onRecolor: (color: string) => void; onOpenFolder: () => void; onClose: () => void; onSpawnFailed: (gray: boolean) => void; onPickFolder: () => void;
  onSleep: () => void; onWakeFresh: () => void;
  onFinder: (find: Finder | null) => void; onDragStart: (e: DragEvent<HTMLElement>) => void; onOpenSettings: (jump: SettingsJump) => void;
}
/** The App's current handlers, each taking the session key. */
export interface TileCalls {
  bench: (key: number) => void; pin: (key: number) => void; view: (key: number, a: ViewAction) => void; focus: (key: number) => void; sid: (key: number, sid: string) => void;
  rename: (key: number, name: string) => void; recolor: (key: number, color: string) => void; folder: (key: number) => void; close: (key: number) => void;
  failed: (key: number, gray: boolean) => void; pick: (key: number) => void; dragStart: (key: number, e: DragEvent<HTMLElement>) => void;
  settings: (jump: SettingsJump) => void; sleep: (key: number) => void; fresh: (key: number) => void;
}

export interface TileDrag { enabled: boolean; dragging: boolean; onStart: (e: DragEvent<HTMLElement>) => void; onEnd: () => void }

const NOTICE_MS = 5000; // long enough to read a failed control's reason
const CHIP_W = 22; // .chip, and the ⋯ button
const DEFAULT_W: Partial<Record<string, number>> = { mode: 52, agents: 40 }; // until measured
const AGENTS_TITLE = "Agents working in this session";
const sameIds = (a: readonly string[], b: readonly string[]) => a.length === b.length && a.every((x, i) => x === b[i]);

function TileView({ client, cwd, name, color, focused, view = "grid", area, pinned, onBench, onPin, onView, waiting, onJumpWaiting, onFocusTile, onFinder, onSid, onRename, onRecolor, onOpenFolder, onClose, tileKey, vtn, drag, covered, restored, resume, autoFocus, onSpawnFailed, onPickFolder, onOpenSettings, woke, onSleep, onWakeFresh, autoResume }: TileProps) {
  const [sid, setSid] = useState<string | null>(null);
  const [status, setStatus] = useState<SessionStatus | null>(null);
  const [stats, setStats] = useState<SessionStats | null>(null);
  const [controls, setControls] = useState<SessionControls | null>(null); // null until the hub reports: remote shows off
  // Restart keeps this tile (name, colour, position) and only swaps the terminal: a new generation
  // remounts TerminalPane, which spawns a fresh `claude --continue` in the same folder.
  const [gen, setGen] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [confirmingSleep, setConfirmingSleep] = useState(false);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [mode, setMode] = useState<TileMode>("terminal"); // per tile, this run only
  const [failed, setFailed] = useState<string | null>(null); // a restored session that can't reopen: why
  // What Restart resumes: this tile's own conversation by id when known, so a sibling in the folder is never picked up.
  const [restartWith, setRestartWith] = useState<"continue" | ResumeSpec>("continue");
  const [restartAuto, setRestartAuto] = useState(true); // the Auto-resume switch a Restart keeps
  const renameDone = useRef(false);
  const benched = area === undefined && view === "grid";
  // Header buttons a narrow header has no room for go into the ⋯ menu (headerFit.ts): measured, not guessed.
  const headRef = useRef<HTMLElement>(null);
  const moreRef = useRef<HTMLButtonElement>(null);
  const widths = useRef<Partial<Record<string, number>>>({});
  const [hidden, setHidden] = useState<string[]>([]);
  const [more, setMore] = useState<HTMLElement | null>(null); // the open ⋯ menu's button
  const [agents, setAgents] = useState<AgentRow[]>([]);
  const [agentsAt, setAgentsAt] = useState<HTMLElement | null>(null); // the open agents list's anchor: the chip, or ⋯ when folded

  useEffect(() => {
    if (!sid) return;
    client.onStatus(sid, setStatus);
    client.onStats(sid, setStats);
    client.onControls(sid, setControls);
    client.onNotice(sid, (n) => {
      showToast(n.message, NOTICE_MS);
      if (n.kind === "attention") { // Claude's own dialog: show the terminal, the user answers it there
        setMode("terminal");
        requestAnimationFrame(() => focusTileBySid(sid));
      }
    });
    return () => client.forget(sid);
  }, [client, sid]);
  useEffect(() => {
    setAgents([]); // a restart's new session starts with none
    if (!sid) return;
    return client.onAgents((s, rows) => { if (s === sid) setAgents(rows); });
  }, [client, sid]);

  const busy = needsStopConfirm(status);
  useEffect(() => {
    if (!busy) setConfirming(false);
  }, [busy]);
  const sleepWhy = busyReason(status, agents.length); // working, a permission ask, or agents running
  useEffect(() => {
    if (!sleepWhy) setConfirmingSleep(false);
  }, [sleepWhy]);

  const spawned = (id: string) => {
    setSid(id);
    onSid?.(id);
  };

  const spawnFailed = (err: Error) => {
    if (err instanceof SpawnError && err.reason === "claude") window.dispatchEvent(new Event(CLAUDE_MISSING_EVENT));
    const gray = (!!restored || !!woke) && gen === 0 && err instanceof SpawnError;
    if (gray) setFailed(failText(err.reason, cwd, err.message));
    onSpawnFailed?.(gray);
  };

  const ended = !!status?.ended;
  const pulseFor = pulseSeconds(useSettings().settings.pulse);
  // The tile re-renders when its alert level changes, not every second: the clock is read through a selector.
  const resumeWait = typeof controls?.resumeAt === "number" || !!controls?.resumeBy; // waiting out a usage limit: nothing to answer
  const alert = useClock((now) => (status && !resumeWait ? alertLevel(status, now, pulseFor) : "none"));
  const close = () => {
    if (sid) client.release(sid); // kills it if alive, and the hub forgets the sid
    onClose();
  };
  const restart = () => {
    setRestartWith(restartResume(sid ? client.claudeId(sid) : undefined)); // read before the sid is forgotten
    setRestartAuto(controls ? controls.autoResume !== false : autoResume !== false);
    if (sid) client.release(sid); // the new session gets a new sid; the old one's hub state goes now
    setSid(null);
    setStatus(null);
    setStats(null);
    setControls(null);
    setGen((g) => g + 1);
    onFocusTile?.();
  };
  const closeSession = () => (busy ? setConfirming(true) : close());
  const sleepSession = () => (sleepWhy ? setConfirmingSleep(true) : onSleep?.());
  // The ⋯ button always shows on the field and in a pop-out once Sleep is there (it is the menu's last item).
  const alwaysMore = !!onSleep && view !== "fullscreen";
  const restoreTerminal = (reason: "escape" | "action") =>
    requestAnimationFrame(() => {
      // By now the closed menu/input is unmounted, so focus is on body unless something else grabbed it.
      const a = document.activeElement;
      if (!shouldRestoreFocus(reason, !a || a === document.body ? "body" : "other")) return;
      focusTileBySid(sid);
    });
  const dismissMenu = (reason: "escape" | "action" | "outside") => {
    setMenu(null);
    if (reason !== "outside") restoreTerminal(reason);
  };
  const finishRename = (commit: boolean, raw: string, escaped = false) => {
    if (renameDone.current) return;
    renameDone.current = true;
    setRenaming(false);
    const cleaned = commit ? cleanName(raw) : null;
    if (cleaned) onRename?.(cleaned);
    if (commit || escaped) restoreTerminal(commit ? "action" : "escape");
  };
  const changeMode = (m: TileMode) => {
    setMode(m);
    if (m !== mode) requestAnimationFrame(() => {
      focusTileBySid(sid); // the terminal, or the Conversation input box
    });
  };
  const prevView = useRef(view);
  useEffect(() => { if (covered) { setMenu(null); setMore(null); setAgentsAt(null); } }, [covered]); // its Close session would act on a session behind Catch up
  useEffect(() => { setMenu(null); setMore(null); setAgentsAt(null); }, [view, area]); // a tile menu at stale coordinates must not outlive a view change or a move
  useEffect(() => {
    const prev = prevView.current;
    prevView.current = view;
    if (!shouldRefocusOnViewChange(!!focused, prev, view)) return; // a jump to another tile owns the keyboard
    // Entering or leaving a view: hand the keyboard to this terminal (the settled ResizeObserver refits it).
    const id = requestAnimationFrame(() => {
      focusTileBySid(sid);
    });
    return () => cancelAnimationFrame(id);
  }, [view, sid, focused]);
  const live = !!sid && !ended;
  const recSid = useRecordingSid();
  const ffmpegOk = useFfmpeg();
  const recordingHere = !!sid && recSid === sid;
  const recElsewhere = recSid !== null && !recordingHere;
  // A recording of this session is discarded when it ends or the tile goes (close, restart's new sid, unmount).
  useEffect(() => { if (sid && ended) onSessionGone(sid); }, [sid, ended]);
  useEffect(() => { if (sid) return () => onSessionGone(sid); }, [sid]);
  const shotTitle = "Screenshot to this session";
  const recTitle = recordingHere ? "Stop recording" : recElsewhere ? "Recording in another session" : ffmpegOk === false ? "Recording needs ffmpeg (not found)" : "Record screen to this session";
  const recDisabled = !live || (!recordingHere && (recElsewhere || ffmpegOk === false));
  const onShot = () => { if (sid) takeScreenshot(sid); };
  const onRec = () => { if (sid) toggleRecording(sid); };
  const screenRef = useRef<ScreenReader | null>(null);
  const onScreen = useCallback((read: ScreenReader | null) => { screenRef.current = read; }, []);
  const control = (kind: ControlKind, value: string | null) => { if (sid && live) client.control(sid, kind, value); };
  const cancel = () => control("cancel", null);
  const snippets = {
    folder: cwd, status, live, write: (data: string) => { if (!sid) return false; client.send(sid, data); return true; },
    visibleLines: () => screenRef.current?.() ?? [],
    onOpenSettings: (j: SettingsJump) => onOpenSettings?.(j),
  };
  const backToTerminal = () => requestAnimationFrame(() => { focusTileBySid(sid); });
  const termShown = terminalVisible(mode, view);
  const canDrag = !!drag?.enabled && !renaming && view === "grid";
  const focus = () => {
    onFocusTile?.();
    if (sid && !ended) client.focus(sid); // the hub drops ended sessions
  };

  const canDismiss = status?.state === "your_turn" && !status.ended;
  // The agents chip takes header room only while it shows: agents working, or its list still open (as the last one ends).
  const agentsShown = agents.length > 0 || !!agentsAt;
  // The buttons this view shows that may go into ⋯ (close ✕ always shows). Full screen keeps its own wrapping header.
  // Header order, which is also the ⋯ menu's order: the agents chip sits by the status pill, before the rest.
  const agentsId: HeadButtonId[] = agentsShown ? ["agents"] : [];
  const candidates: HeadButtonId[] = view === "grid"
    ? [...agentsId, "shot", "rec", "satellite", "mode", "pin", "minimize", ...(onSleep ? ["sleep" as const] : []), "popout", "fullscreen", ...(canDismiss ? ["dismiss" as const] : [])]
    : view === "popout" ? [...agentsId, "shot", "rec", "satellite", "fullscreen", ...(canDismiss ? ["dismiss" as const] : [])] : [];
  const candidatesKey = candidates.join(" ");
  const refit = useCallback(() => {
    const head = headRef.current;
    if (!head) return;
    const cs = getComputedStyle(head);
    const avail = head.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    if (avail <= 0) return; // hidden (minimized): keep the last answer
    const gap = parseFloat(cs.columnGap) || 0;
    const ids = candidatesKey ? candidatesKey.split(" ") : [];
    let fixed = MIN_TEXT_W + 2 * gap; // the name and the status pill, each shrinking with an ellipsis
    for (const el of Array.from(head.children) as HTMLElement[]) {
      if (el.hidden) continue; // a hidden agents chip: no width, no gap
      const id = el.dataset.hb;
      if (id) {
        widths.current[id] = el.getBoundingClientRect().width;
        continue;
      }
      if ((el === moreRef.current && !alwaysMore) || el.classList.contains("tile-spacer") || el.classList.contains("tile-name") || el.classList.contains("tile-rename") || el.classList.contains("pill")) continue;
      const m = getComputedStyle(el);
      fixed += el.getBoundingClientRect().width + parseFloat(m.marginLeft) + parseFloat(m.marginRight) + gap;
    }
    const buttons = ids.map((id) => ({ id, w: widths.current[id] ?? DEFAULT_W[id] ?? CHIP_W }));
    const next = hiddenButtons(avail, fixed, buttons, gap, alwaysMore ? 0 : CHIP_W); // an always-shown ⋯ is in `fixed`
    setHidden((cur) => (sameIds(cur, next) ? cur : next));
    if (!next.length && !alwaysMore) setMore(null); // the ⋯ button is gone
  }, [candidatesKey, alwaysMore]);
  useLayoutEffect(() => {
    refit();
  }, [refit, renaming, controls?.restarting, agents.length]);
  useEffect(() => {
    const head = headRef.current;
    if (!head || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => refit());
    ro.observe(head);
    return () => ro.disconnect();
  }, [refit]);
  const shows = (id: HeadButtonId) => candidates.includes(id) && !hidden.includes(id);
  const overflow = candidates.filter((id) => hidden.includes(id));
  const pick = (fn: () => void) => () => {
    setMore(null);
    fn();
  };
  const toggleRemote = () => control("remote", remoteTarget(controls));
  const dismissTurn = () => { if (sid) client.dismiss(sid); };
  const menuItems: HeadMenuItem[] = overflow.flatMap((id): HeadMenuItem[] => {
    switch (id) {
      case "shot":
        return [{ id, icon: <CameraIcon size={12} />, label: "Screenshot", disabled: !live, onSelect: pick(onShot) }];
      case "rec":
        return [{ id, icon: <RecordIcon size={12} />, label: recordingHere ? "Stop recording" : "Record", disabled: recDisabled, onSelect: pick(onRec) }];
      case "satellite":
        return [{ id, icon: <DishIcon size={12} />, label: satelliteLabel(controls), role: "menuitemcheckbox", checked: remoteOn(controls), disabled: !live,
          onSelect: pick(() => { toggleRemote(); restoreTerminal("action"); }) }];
      case "mode":
        return [
          { id: "terminal", icon: ">_", label: "Terminal", role: "menuitemradio", checked: mode === "terminal", onSelect: pick(() => changeMode("terminal")) },
          { id: "conversation", icon: "💬", label: "Conversation", role: "menuitemradio", checked: mode === "conversation", onSelect: pick(() => changeMode("conversation")) },
        ];
      case "pin":
        return [{ id, icon: "📌", label: pinned ? "Unpin" : "Pin: keep it open", role: "menuitemcheckbox", checked: !!pinned,
          onSelect: pick(() => { onPin?.(); restoreTerminal("action"); }) }];
      case "minimize":
        return [{ id, icon: "▾", label: "Minimize", onSelect: pick(() => onBench?.()) }];
      case "sleep":
        return []; // the Sleep item below stands in for it
      case "popout":
        return [{ id, icon: "⧉", label: "Pop out", onSelect: pick(() => onView?.("popout")) }];
      case "fullscreen":
        return [{ id, icon: "⛶", label: "Full screen", onSelect: pick(() => onView?.("fullscreen")) }];
      case "dismiss":
        return [{ id, icon: "✕", label: "Dismiss", onSelect: pick(() => { dismissTurn(); restoreTerminal("action"); }) }];
      case "agents":
        return [{ id, icon: <SpyIcon size={12} />, label: menuLabel(agents.length), onSelect: pick(() => setAgentsAt(more)) }]; // the open menu's ⋯ button
    }
  });
  const autoOn = controls ? controls.autoResume !== false : autoResume !== false;
  if (alwaysMore) menuItems.push({ id: "autoresume", icon: "↻", label: "Auto-resume", role: "menuitemcheckbox", checked: autoOn, divider: menuItems.length > 0,
    disabled: !live, onSelect: pick(() => { control("autoresume", autoOn ? "off" : "on"); restoreTerminal("action"); }) });
  if (alwaysMore && !shows("sleep")) menuItems.push({ id: "sleep", icon: "☾", label: "Sleep", disabled: !sid, onSelect: pick(sleepSession) });
  const toggleAgents = (el: HTMLElement) => setAgentsAt((a) => (a ? null : el));
  const closeAgents = (reason: ListCloseReason) => {
    setAgentsAt(null);
    if (reason === "escape") restoreTerminal("escape");
  };
  const agentRows: ListedRow[] = sid ? agents.map((row) => ({ sid, row })) : [];
  const dismissMore = useCallback((reason: "escape" | "outside" | "tab") => {
    setMore(null);
    if (reason === "escape") moreRef.current?.focus();
  }, []);

  return (
    <section className="tile" tabIndex={-1} data-sid={sid ?? undefined} style={{ ["--pc" as string]: failed ? "var(--muted)" : color, gridArea: area, ["--vtn" as string]: vtn }}
      data-state={status?.state ?? "starting"} data-alert={alert === "none" ? undefined : alert}
      data-focused={focused ? "" : undefined} data-mode={mode} data-view={view} data-tile-key={tileKey}
      data-benched={benched ? "" : undefined} data-term={termShown ? "shown" : "hidden"}
      data-vtn={vtn ? "" : undefined} data-dragging={drag?.dragging ? "" : undefined} data-gone={failed ? "" : undefined}>
      <header ref={headRef} className="tile-head" onContextMenu={(e) => { e.preventDefault(); setMenu({ x: e.clientX, y: e.clientY }); }}
        draggable={canDrag} onDragStart={canDrag ? drag.onStart : undefined} onDragEnd={drag?.onEnd}>
        <span className="tile-swatch" />
        {renaming ? (
          <input className="tile-rename" aria-label="Tile name" defaultValue={name} maxLength={MAX_NAME + 20} autoFocus
            onFocus={(e) => e.currentTarget.select()}
            onKeyDown={(e) => {
              e.stopPropagation();
              if (e.key === "Enter") finishRename(true, e.currentTarget.value);
              else if (e.key === "Escape") finishRename(false, "", true);
            }}
            onBlur={() => finishRename(false, "")} />
        ) : (
          <span className="tile-name" title={cwd}>{name}</span>
        )}
        {!failed && <StatusPill status={status} controls={controls} />}
        {!failed && (
          <AgentChip count={agents.length} title={AGENTS_TITLE} open={agentsAt?.dataset.hb === "agents"}
            hide={view !== "fullscreen" && !shows("agents")} onClick={(e) => toggleAgents(e.currentTarget)} />
        )}
        {controls?.restarting && <span className="tile-restarting" role="status">restarting…</span>}
        {view === "fullscreen" && waiting && waiting.count > 0 && (
          <button className="waiting-pill" title="Back to the grid and jump to the next session waiting on you" onClick={onJumpWaiting}
            style={{ background: `color-mix(in srgb, ${waiting.color} 14%, transparent)`, borderColor: `color-mix(in srgb, ${waiting.color} 50%, transparent)` }}>
            <span className="waiting-dot" style={{ background: waiting.color }} />
            {waiting.count} waiting
          </button>
        )}
        <span className="tile-spacer" />
        {view === "fullscreen" && (
          <div className="fs-controls">
            <Controls stats={stats} controls={controls} disabled={!live} placement="down" onControl={control} onCancel={cancel} onDone={backToTerminal} snippets={snippets} />
          </div>
        )}
        {(view === "fullscreen" || shows("shot")) && (
          <button className="chip" data-hb={view === "fullscreen" ? undefined : "shot"} title={shotTitle} aria-label="Screenshot" disabled={!live} onClick={onShot}><CameraIcon /></button>
        )}
        {(view === "fullscreen" || shows("rec")) && (
          <button className="chip rec-chip" data-hb={view === "fullscreen" ? undefined : "rec"} data-recording={recordingHere ? "" : undefined} aria-pressed={recordingHere}
            title={recTitle} aria-label={recordingHere ? "Stop recording" : "Record"} disabled={recDisabled} onClick={onRec}><RecordIcon /></button>
        )}
        {view === "fullscreen" && <SatelliteButton controls={controls} disabled={!live} onToggle={toggleRemote} />}
        {shows("satellite") && (
          <span className="hb" data-hb="satellite"><SatelliteButton controls={controls} disabled={!live} onToggle={toggleRemote} /></span>
        )}
        {shows("mode") && (
          <div className="mode-seg" role="group" aria-label="Tile view" data-hb="mode">
            <button className="mode-chip" aria-pressed={mode === "terminal"} title="Terminal" aria-label="Terminal" onClick={() => changeMode("terminal")}>&gt;_</button>
            <button className="mode-chip" aria-pressed={mode === "conversation"} title="Conversation" aria-label="Conversation" onClick={() => changeMode("conversation")}>💬</button>
          </div>
        )}
        {shows("pin") && <button className="chip pin-chip" data-hb="pin" aria-pressed={!!pinned} title={pinned ? "Unpin" : "Pin: keep it open"} aria-label="Pin" onClick={onPin}>📌</button>}
        {shows("minimize") && <button className="chip" data-hb="minimize" title="Minimize" aria-label="Minimize" onClick={onBench}>▾</button>}
        {shows("sleep") && <button className="chip" data-hb="sleep" title="Sleep: close Claude, keep the tab" aria-label="Sleep" disabled={!sid} onClick={sleepSession}>☾</button>}
        {view === "fullscreen" && <button className="fs-exit" onClick={() => onView?.("close")}>Exit full screen <kbd>Shift+Esc</kbd></button>}
        {shows("popout") && <button className="chip" data-hb="popout" title="Pop out" aria-label="Pop out" onClick={() => onView?.("popout")}>⧉</button>}
        {shows("fullscreen") && <button className="chip" data-hb="fullscreen" title="Full screen" aria-label="Full screen" onClick={() => onView?.("fullscreen")}>⛶</button>}
        {(view === "fullscreen" ? canDismiss : shows("dismiss")) && (
          <button className="chip" data-hb={view === "fullscreen" ? undefined : "dismiss"} title="Dismiss" aria-label="Dismiss" onClick={dismissTurn}>✕</button>
        )}
        {(overflow.length > 0 || alwaysMore) && (
          <button ref={moreRef} className="chip tile-more" title="More" aria-label="More buttons" aria-haspopup="menu" aria-expanded={!!more}
            onClick={(e) => {
              const el = e.currentTarget;
              if (agentsAt === el) return setAgentsAt(null); // ⋯ again closes the folded agents list
              setMore((m) => (m ? null : el));
            }}>⋯</button>
        )}
        {/* Room between the other buttons and close, so closing a session by mistake is harder. */}
        {view !== "fullscreen" && <span className="tile-sep" aria-hidden />}
        {view === "popout" && <button className="chip" title="Close pop-out (Shift+Esc)" aria-label="Close pop-out" onClick={() => onView?.("close")}>✕</button>}
        {view === "grid" && (
          <button className="chip" title="Close session (ends Claude)" aria-label="Close session" onClick={closeSession}>✕</button>
        )}
      </header>
      {more && menuItems.length > 0 && <HeadMenu anchor={more} items={menuItems} onDismiss={dismissMore} />}
      {agentsAt && <AgentList anchor={agentsAt} title={listTitle(name)} rows={agentRows} onClose={closeAgents} />}
      {menu && (
        <TileMenu x={menu.x} y={menu.y} color={color} onDismiss={dismissMenu}
          onRename={() => { setMenu(null); renameDone.current = false; setRenaming(true); }}
          onColor={(c) => { onRecolor?.(c); dismissMenu("action"); }}
          onOpenFolder={() => { onOpenFolder?.(); dismissMenu("action"); }}
          onCloseSession={() => { setMenu(null); closeSession(); }} />
      )}
      {confirmingSleep && sleepWhy && (
        <div className="tile-confirm" role="group" aria-label="Confirm sleep">
          <span className="tile-confirm-text">Claude {sleepWhy} — sleep anyway?</span>
          <button className="btn btn-danger" onClick={() => { setConfirmingSleep(false); onSleep?.(); }}>Sleep</button>
          <button className="btn" onClick={() => setConfirmingSleep(false)}>Cancel</button>
        </div>
      )}
      {confirming && busy && (
        <div className="tile-confirm" role="group" aria-label="Confirm close">
          <span className="tile-confirm-text">Claude is working — stop and close?</span>
          <button className="btn btn-danger" onClick={close}>Stop &amp; close</button>
          <button className="btn" onClick={() => setConfirming(false)}>Cancel</button>
        </div>
      )}
      <div className="tile-body" onPointerDown={focus} onFocus={focus}>
        <div className="tile-term"><TerminalPane key={gen} client={client} cwd={cwd} resume={gen > 0 ? restartWith : resume} autoResume={gen > 0 ? restartAuto : autoResume}
          deadlineMs={(restored || woke) && gen === 0 ? SPAWN_DEADLINE_MS : undefined} autoFocus={gen > 0 || autoFocus !== false} onSpawned={spawned} onFailed={spawnFailed} onFinder={onFinder} onScreen={onScreen} /></div>
        {resume && gen === 0 && !sid && !failed && (
          <div className="tile-resuming" role="status"><span>Resuming conversation…</span></div>
        )}
        {failed && (
          <div className="tile-gone" role="group" aria-label="Can't reopen this session">
            <b>Can't reopen this session</b>
            <span className="tile-gone-why">{failed}</span>
            <div className="tile-ended-actions">
              {onWakeFresh && <button className="btn btn-primary" onClick={onWakeFresh}>Wake fresh</button>}
              <button className="btn" onClick={onClose}>Remove tile</button>
              <button className="btn" onClick={onPickFolder}>Pick another folder</button>
            </div>
          </div>
        )}
        {view === "grid" && !benched && mode === "conversation" && <Conversation client={client} sid={sid} status={status} />}
        {ended && (
          <div className="tile-ended" role="group" aria-label="Session ended">
            <span className="tile-ended-text">Session ended</span>
            <div className="tile-ended-actions">
              <button className="btn btn-primary" onClick={restart}>Restart</button>
              <button className="btn" onClick={close}>Close tile</button>
            </div>
          </div>
        )}
      </div>
      {termShown && view !== "fullscreen" && !benched && (
        <div className="tile-panel" onPointerDown={focus} onFocus={focus}>
          <Controls stats={stats} controls={controls} disabled={!live} onControl={control} onCancel={cancel} onDone={backToTerminal} snippets={snippets} />
        </div>
      )}
    </section>
  );
}

/** Re-renders only when a prop really changed: the App ticking, or another tile's news, leaves the other tiles alone. */
export const Tile = memo(TileView, tilePropsEqual);
