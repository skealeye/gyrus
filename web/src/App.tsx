import { Suspense, startTransition, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { HubClient } from "./net/hubClient";
import type { AgentRow, Limits, ResumeSpec, SessionStatus, Summary } from "./net/hubClient";
import { UsageMeter, RemoteChip } from "./usage/UsageMeter";
import { Tile, type TileCalls, type TileFns } from "./tiles/Tile";
import { tileColor, tileName } from "./tiles/tileModel";
import type { Projects, ProjectsApi } from "./tiles/tileModel";
import { projectKey } from "./tiles/names";
import { focusTileBySid, shouldRestoreFocus } from "./tiles/focus";
import { nextWaiting, waitingCount } from "./tiles/waiting";
import { Toast } from "./ui/Toast";
import { showToast } from "./ui/toastStore";
import { tileFor } from "./picker/conversationsModel";
import type { PickerApi } from "./picker/FolderPicker";
import { openView, viewOf, type OutState, type ViewAction } from "./tiles/views";
import type { Layout } from "./layout/layouts";
import { fillZones } from "./layout/fill";
import { clearTrackFr, trackKey, type Axis } from "./layout/resize";
import { Dividers } from "./field/Dividers";
import { draftFor, galleryOrder, removeCustom, saveDraft } from "./layout/galleryModel";
import { close as closeIn, focus as focusIn, land, onField, place, promote, toSideline, type Result } from "./layout/placement";
import { gridArea, layoutById, mostRecentOnField, renderOrder, sidelineOrder, togglePin } from "./field/fieldState";
import { matchShortcut } from "./field/shortcuts";
import { Sideline, SidelineToggle, type SidelineActions } from "./field/Sideline";
import { asleepOrder, autoSleepDue, autoSleepMs } from "./field/sleep";
import type { LayoutsApi } from "./field/savedLayouts";
import { REFUSED_MS, useField, type LayoutPrefs } from "./field/useField";
import { canDropOnSideline, DRAG_MIME, dropLabel, stableOrder } from "./field/dnd";
import { move, moversBetween, vtName, type MoveOpts } from "./field/motion";
import { VERSION } from "./version";
import { UpdateNote } from "./updates/UpdateNote";
import type { CatchUpSession } from "./catchup/CatchUp";
import { searchTextFor } from "./catchup/model";
import { RESIZE_SETTLE_MS, type Finder } from "./TerminalPane";
import { HistoryCache, markLooked, seedLooked, type LookedAt } from "./catchup/cards";
import { cleared, loadRestore, openFolderTarget, pinRestored, planRestore, restoreMessage, resumeOf, seatRestored, shouldSnapshot, snapshotOf, type CloseChoice, type RestoreApi, type SavedSession } from "./persist/restore";
import { RestoreNote } from "./persist/RestoreNote";
import { CloseDialog, type CloseChoiceMade } from "./persist/CloseDialog";
import { AgentChip } from "./agents/AgentChip";
import { AgentList, type ListCloseReason, type ListedRow } from "./agents/AgentList";
import { allRows, listTitle, sameListed } from "./agents/model";
import { anyListOpen, closeAnyList } from "./agents/openList";
import { closeAction, FLUSH_WAIT_MS, quitWith, workingOf } from "./persist/closeModel";
import { CatchUp, Editor, FolderPicker, Gallery, SettingsPage, preload } from "./overlays";
import { useSettings } from "./theme/SettingsContext";
import { shouldNotify } from "./tiles/alerts";
import { playSound } from "./ui/sounds";
import { CLOSE_PREF_EVENT } from "./settings/closePref";
import { CLAUDE_MISSING_EVENT, claudeMissing, type ClaudeApi } from "./claude/claudeModel";
import { ClaudeNeeded } from "./claude/ClaudeNeeded";

/** `restored`: reopened from last time (`resume`: the conversation its first terminal resumes). */
/** `saved`: a restored tile that couldn't reopen keeps its record in the restore file until removed or replaced. */
/** A sleeping tab (v1.0.37): `saved` with asleep set; it has no Tile and no session, and isn't in the field placement. */
/** `woke`: woken from sleep (a failed resume is a gray tile offering Wake fresh; `wokeFrom` is its sleep record). */
/** `autoOff`: a restored record with Auto-resume off but no conversation to resume (so no `resume` to carry it). */
interface TileSpec { key: number; cwd: string; name: string; restored?: boolean; resume?: ResumeSpec; gen?: number; saved?: SavedSession; woke?: boolean; wokeFrom?: SavedSession; autoOff?: boolean }
const isAsleep = (t: TileSpec) => t.saved?.asleep === true;
/** A waking tab's record until its session starts (so a quit meanwhile keeps it): awake now; `fresh` drops the conversation. */
function wakingRecord(rec: SavedSession, fresh: boolean): SavedSession {
  const { asleep: _a, sleptAt: _s, ...plain } = rec;
  return fresh ? { ...plain, claudeId: null } : plain;
}
const AUTO_SLEEP_CHECK_MS = 30_000; // how often sideline sessions are checked for auto-sleep
/** The layout gallery or editor, when one is open (one modal at a time). */
type LayoutModalState = null | { kind: "gallery" } | { kind: "editor"; draft: Layout };
/** The Settings page, when open; `focus` is a card action to open at (e.g. "theme-rename"); `initial` a section id to
 *  scroll to; `newSnippet` asks the snippets card to start a new snippet. */
type SettingsState = null | { focus?: string; initial?: string; newSnippet?: boolean };
/** Catch up, when open; `expand` is the session whose card opens expanded (Ctrl+Shift+H). */
type CatchUpState = null | { expand: string | null };
/** A history reply that hasn't come in this long (the hub went away) stops its spinner; the card keeps its summary. */
const HISTORY_TIMEOUT_MS = 8000;
const OPEN_FALLBACK_MS = 1500; // search anyway if the move never reports back
const DESKTOP_API_WAIT_MS = 10_000; // the desktop window whose api never arrives starts fresh, saving nothing

/** Last time's sessions as read at launch. `offline`: the desktop api never came, so nothing is restored or saved. */
type RestoreRead = { saved: SavedSession[]; unreadable: boolean; remembered: CloseChoice; offline?: boolean };
/** The desktop window (WebView2) has chrome.webview from the start; pywebview's api can arrive a moment later. */
const inDesktop = () => !!window.pywebview || !!(window as { chrome?: { webview?: unknown } }).chrome?.webview;

declare global {
  interface Window { pywebview?: { api?: PickerApi & ProjectsApi & LayoutsApi & RestoreApi & ClaudeApi & { flash_taskbar?: () => Promise<boolean> } }; __gyrusClose?: () => void }
}

const isWaiting = (s: SessionStatus | undefined) => !!s && !s.ended && (s.state === "your_turn" || s.state === "permission");
export default function App() {
  const params = new URLSearchParams(window.location.search);
  const port = params.get("port");
  const token = params.get("token") ?? "";
  const cwd = params.get("cwd") ?? "";
  const explicit = params.get("explicit") === "1";
  const client = useMemo(() => (port ? new HubClient(`ws://127.0.0.1:${port}/?token=${token}`) : null), [port, token]);
  const historyCache = useMemo(() => new HistoryCache((sid) => (client ? client.history(sid) : Promise.resolve([])), HISTORY_TIMEOUT_MS), [client]);
  // In the desktop window no tile mounts until last time's sessions have been read; a plain browser starts at once.
  const [desktop] = useState(inDesktop);
  // A tile's name is fixed when it is created, so closing a sibling never renames a live session.
  const [tiles, setTiles] = useState<TileSpec[]>(() => (desktop ? [] : [{ key: 0, cwd, name: tileName(cwd, []) }]));
  const nextKey = useRef(desktop ? 0 : 1);
  const [statuses, setStatuses] = useState<Record<string, SessionStatus>>({});
  const [agentCounts, setAgentCounts] = useState<Record<string, number>>({}); // running subagents per session, for the sideline chips
  const [limits, setLimits] = useState<Limits | null>(null);
  const [agentsBySid, setAgentsBySid] = useState<Record<string, AgentRow[]>>({}); // sessions with agents working
  const [agentsAt, setAgentsAt] = useState<HTMLElement | null>(null); // the top bar's open agents list: its chip
  const [remoteBySid, setRemoteBySid] = useState<Record<string, boolean>>({});
  // Auto-resume (v1.0.43) per live session: the switch, and whether it waits for a usage limit to reset.
  const [resumeBySid, setResumeBySid] = useState<Record<string, { on: boolean; waiting: boolean }>>({});
  const sidByKey = useRef(new Map<number, string>());
  const finders = useRef(new Map<number, Finder>()); // each mounted terminal's scrollback search
  const live = useRef<TileCalls | null>(null); // the current handlers; each tile gets a stable set that calls them (tileFns)
  const [fnCache] = useState(() => new Map<number, TileFns>());
  const [agentRowsKept, setAgentRowsKept] = useState<ListedRow[]>([]); // the rows while they stay the same, so AgentList is not handed a new array every render
  const lastJumped = useRef<string | null>(null);
  const [focusedKey, setFocusedKey] = useState<number | null>(desktop ? null : 0); // the first tile grabs focus on mount
  const [out, setOut] = useState<OutState>(null); // the one tile that is popped out or full screen
  const outRef = useRef(out);
  outRef.current = out;
  const [pickerOpen, setPickerOpen] = useState(false);
  const pickerOpenRef = useRef(false);
  const [layoutModal, setLayoutModal] = useState<LayoutModalState>(null);
  const layoutModalRef = useRef(layoutModal);
  layoutModalRef.current = layoutModal;
  const [catchUp, setCatchUp] = useState<CatchUpState>(null);
  const catchUpRef = useRef(catchUp);
  catchUpRef.current = catchUp;
  // Settings is one overlay among Catch up, the layout gallery/editor and the picker: opening one closes the others.
  const [settingsOpen, setSettingsOpen] = useState<SettingsState>(null);
  const settingsRef = useRef(settingsOpen);
  settingsRef.current = settingsOpen;
  /** Closes Settings without moving focus (another overlay is opening). */
  const dropSettings = useCallback(() => {
    settingsRef.current = null;
    setSettingsOpen(null);
  }, []);
  // Catch up's data: every session's summary (kept current by the hub's pushes) and when you last looked at each.
  const [summaries, setSummaries] = useState<Record<string, Summary>>({});
  const summariesRef = useRef(summaries);
  summariesRef.current = summaries;
  const [lookedAt, setLookedAt] = useState<LookedAt>({});
  const [win, setWin] = useState(() => ({ w: window.innerWidth, h: window.innerHeight }));
  useEffect(() => {
    const onResize = () => setWin({ w: window.innerWidth, h: window.innerHeight });
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  // Saved per-folder names/colours, keyed by projectKey(folder). Without the desktop api (plain browser) this
  // stays in memory for the session and nothing is saved.
  const [projects, setProjects] = useState<Projects>({});
  const projectsRef = useRef(projects);
  projectsRef.current = projects;

  // --- Reopening last time's sessions (persist/restore.ts) ---------------------------------------------------
  const [restoreRead, setRestoreRead] = useState<RestoreRead | null>(null);
  const restoreReadRef = useRef(restoreRead);
  restoreReadRef.current = restoreRead;
  const restoreApplied = useRef(!desktop); // the restored tiles are in (a plain browser has nothing to restore)
  // Every restored tile has started or failed: only then do snapshots go out, so a half-started restore never
  // writes a shorter list over last time's file.
  const [restoreDone, setRestoreDone] = useState(false);
  const unsettled = useRef(new Set<number>()); // restored tiles still starting
  const restoredCount = useRef(0);
  const restoredSids = useRef(new Set<string>()); // not NEW in Catch up on their first summary
  const restoredFocus = useRef<number | null>(null); // the restored tile that takes the keyboard as it mounts
  const seated = useRef(new Set<number>()); // restored keys: a late layouts.json never moves them to their folder's slot
  const queuedFolder = useRef<string | null>(null); // handed off before the restore was in
  const [toOpen, setToOpen] = useState<string[]>([]); // folders to focus or open once the restored tiles are rendered
  const [note, setNote] = useState<{ text: string; askAgain: boolean } | null>(null);
  const [sidVersion, setSidVersion] = useState(0); // sidByKey changed: the snapshot is due again
  const restoreDoneRef = useRef(restoreDone);
  restoreDoneRef.current = restoreDone;

  // --- Claude Code missing: a full-window screen until "Check again" finds it ---------------------------------
  const [needClaude, setNeedClaude] = useState(false);
  useEffect(() => {
    let stop = false;
    const check = () => {
      const api = window.pywebview?.api;
      if (!api?.claude_status) return false;
      claudeMissing(api).then((m) => { if (!stop && m) setNeedClaude(true); });
      return true;
    };
    const onMissing = () => setNeedClaude(true); // a session could not start for lack of it
    window.addEventListener(CLAUDE_MISSING_EVENT, onMissing);
    const off = () => { stop = true; window.removeEventListener(CLAUDE_MISSING_EVENT, onMissing); };
    if (check()) return off;
    const onReady = () => { check(); };
    window.addEventListener("pywebviewready", onReady, { once: true });
    return () => { off(); window.removeEventListener("pywebviewready", onReady); };
  }, []);

  // --- Closing the window (persist/closeModel.ts) -------------------------------------------------------------
  const [closing, setClosing] = useState<{ defaultChoice: CloseChoiceMade } | null>(null); // the dialog, when open
  const closingRef = useRef(closing);
  closingRef.current = closing;
  const quitting = useRef(false); // the restore file has its last snapshot: nothing more goes out
  const remembered = useRef<CloseChoice | null>(null); // changed this run (Remember my choice, Ask me again on close, Settings)
  useEffect(() => { // Settings > Sessions & startup changed it
    const on = (e: Event) => { remembered.current = (e as CustomEvent<CloseChoice>).detail; };
    window.addEventListener(CLOSE_PREF_EVENT, on);
    return () => window.removeEventListener(CLOSE_PREF_EVENT, on);
  }, []);

  // --- Field and sideline -------------------------------------------------------------------------------------
  const awakeTiles = useMemo(() => tiles.filter((t) => !isAsleep(t)), [tiles]); // sleeping tabs aren't in the placement
  const { prefs, setPrefs, prefsRef, dock, g, layoutId, usable, slotCountRef, placement, placementRef, commit, saved, ready } = useField(awakeTiles, win, out?.key ?? null, seated);

  const tilesRef = useRef(tiles);
  tilesRef.current = tiles;
  const focusedKeyRef = useRef(focusedKey);
  focusedKeyRef.current = focusedKey;
  const statusesRef = useRef(statuses);
  statusesRef.current = statuses;

  useEffect(() => {
    let stop = false;
    const load = () => {
      const api = window.pywebview?.api;
      if (!api?.projects) return false;
      api.projects().then((p) => {
        if (stop || !p) return;
        setProjects((cur) => ({ ...p, ...cur })); // changes made before the load finished win
        // The first tile was named before the saved names arrived; give it its folder's saved base name.
        const saved = p[projectKey(cwd)]?.name;
        if (saved) setTiles((ts) => ts.map((t) => (t.key === 0 && !t.restored && t.name === tileName(cwd, []) ? { ...t, name: saved } : t)));
      }).catch(() => {});
      return true;
    };
    if (load()) return () => { stop = true; };
    window.addEventListener("pywebviewready", load, { once: true });
    return () => { stop = true; window.removeEventListener("pywebviewready", load); };
  }, [cwd]);

  // A tile that leaves the field (evicted, sent to the sideline) can't stay popped out or full screen.
  useEffect(() => {
    if (out && !onField(placement, out.key)) setOut(null);
  }, [out, placement]);

  const focusKey = useCallback((key: number | null) => {
    setFocusedKey(key);
    // After the re-render, when the tile is on the field and shown.
    requestAnimationFrame(() => focusTileBySid(key === null ? null : sidByKey.current.get(key)));
  }, []);

  // A shrinking field bumped the focused tile (only when more sessions are protected than there are slots):
  // the keyboard goes to the most recently used tile still on the field.
  useEffect(() => {
    const f = focusedKeyRef.current;
    if (f !== null && !onField(placement, f) && placement.bumped.includes(f)) focusKey(mostRecentOnField(placement));
  }, [placement, focusKey]);

  /**
   * Apply a placement change as one animated move (field/motion.ts). A refusal is a toast and changes nothing.
   * `make` runs again inside the move, against the placement current then; `after` runs once the DOM has changed;
   * `also` is other state to change in the same update (it runs even when the placement doesn't change).
   */
  const moveTo = useCallback((make: () => Result, opts: MoveOpts = {}, after?: () => void, also?: () => void, onDone?: () => void): boolean => {
    const r = make();
    if (r.refused) {
      also?.();
      return commit(r);
    }
    if (r.p === placementRef.current) {
      also?.();
      after?.();
      onDone?.();
      return true;
    }
    // Sessions leaving the field in this move shrink into chips (whole-tile scaling, see shrinkCss).
    const shrink = placementRef.current.slots.filter((k): k is number => k != null && !onField(r.p, k));
    // Only the sessions that change slot are named for the morph, unless Fill is on and the set of empty slots changed:
    // then the other tiles resize too (fillZones) and must morph with them.
    const occupied = (slots: readonly (number | null)[]) => slots.map((k) => (k != null ? 1 : 0)).join("");
    const only = !prefsRef.current.fill || occupied(placementRef.current.slots) === occupied(r.p.slots) ? moversBetween(placementRef.current.slots, r.p.slots) : undefined;
    move(() => {
      also?.(); // other state that changes with this move (a drag's look ending), in the same animated update
      commit(make());
      after?.();
    }, { only, ...opts, shrink }, onDone);
    return true;
  }, [commit, placementRef, prefsRef]);

  /** Give a field session the keyboard, and tell the hub. */
  const focusSession = useCallback((key: number) => {
    focusKey(key);
    const sid = sidByKey.current.get(key);
    if (sid && client && !statusesRef.current[sid]?.ended) client.focus(sid);
  }, [client, focusKey]);

  /**
   * Bring a session onto the field (a chip click, Ctrl+J, pop-out from the sideline) and give it the keyboard.
   * `animate: false` applies it now, for a caller that changes the view right after (pop-out, full screen).
   */
  const promoteKey = useCallback((key: number, animate = true, onDone?: () => void): boolean => {
    const make = () => promote(placementRef.current, key, slotCountRef.current, prefsRef.current.swapOut);
    if (animate && !onField(placementRef.current, key)) return moveTo(make, {}, () => focusSession(key), undefined, onDone);
    if (!commit(make())) return false;
    focusSession(key);
    onDone?.();
    return true;
  }, [commit, focusSession, moveTo, placementRef, prefsRef, slotCountRef]);

  const benchKey = useCallback((key: number, also?: () => void) => {
    moveTo(() => toSideline(placementRef.current, key), {}, () => {
      if (focusedKeyRef.current === key) focusKey(mostRecentOnField(placementRef.current));
    }, also);
  }, [focusKey, moveTo, placementRef]);

  /**
   * Wake a sleeping tab: a new Tile generation resuming its conversation (`fresh`: a new session in the same folder,
   * no history), brought onto the field like a chip click. With no Claude id saved there is nothing to resume.
   */
  const wakeKey = useCallback((key: number, fresh = false) => {
    const t = tilesRef.current.find((x) => x.key === key);
    if (!t || !isAsleep(t) || !t.saved) return;
    const rec = t.saved;
    const resume = !fresh && rec.claudeId ? resumeOf(rec) : undefined;
    const wake = () => setTiles((ts) => ts.map((x) => (x.key === key
      ? { key, cwd: x.cwd, name: x.name, gen: (x.gen ?? 0) + 1, resume, woke: !!resume, wokeFrom: resume ? rec : undefined, saved: wakingRecord(rec, !resume) } : x)));
    moveTo(() => promote(placementRef.current, key, slotCountRef.current, prefsRef.current.swapOut), {}, () => focusKey(key), wake);
    if (!fresh && !rec.claudeId) showToast(`${t.name}: no conversation to resume yet, so it starts fresh`);
  }, [focusKey, moveTo, placementRef, prefsRef, slotCountRef]);

  // --- Drag and drop: grab a tile header or a chip; drop on a slot, or a field tile on the sideline ------------
  const dragRef = useRef<number | null>(null); // what is being dragged, for the event handlers (set at once)
  const [dragKey, setDragKey] = useState<number | null>(null); // the same, for the look (dimmed source, targets)
  const [dropAt, setDropAt] = useState<number | "sideline" | null>(null);
  const frozenChips = useRef<number[] | null>(null); // chip order when the drag began: a moved source node cancels it
  const chipKeysRef = useRef<number[]>([]);

  /** The drag's look: the dimmed source, the drop targets, and (with "Fill empty slots") the unfilled slots. */
  const clearDragLook = useCallback(() => {
    setDragKey(null);
    setDropAt(null);
  }, []);

  /** A drag ended without a drop of ours (dragend). After a drop, the drop's move already ends the look. */
  const endDrag = useCallback(() => {
    if (dragRef.current === null) return;
    dragRef.current = null;
    frozenChips.current = null;
    // With fill on, the slots fill again as a move, not a jump.
    if (prefsRef.current.fill) move(clearDragLook);
    else clearDragLook();
  }, [clearDragLook, prefsRef]);

  /** A drop of ours: the drag is over now, and its look ends inside the move the drop makes (or at once, if none). */
  const takeDrop = useCallback((): number | null => {
    const key = dragRef.current;
    dragRef.current = null;
    frozenChips.current = null;
    return key;
  }, []);

  const startDrag = useCallback((key: number, e: DragEvent<HTMLElement>, ghost?: Element | null) => {
    if (outRef.current) { // popped out or full screen: no drags
      e.preventDefault();
      return;
    }
    dragRef.current = key;
    frozenChips.current = chipKeysRef.current;
    e.dataTransfer.setData(DRAG_MIME, String(key)); // not text/plain: a stray drop must never type into a terminal
    e.dataTransfer.effectAllowed = "move";
    if (ghost) e.dataTransfer.setDragImage(ghost, 40, 16);
    // A frame later, so the dimming isn't in the drag image (and a drag that already ended stays ended).
    requestAnimationFrame(() => { if (dragRef.current === key) setDragKey(key); });
  }, []);

  const dropOnSlot = useCallback((slot: number) => {
    const key = takeDrop();
    const p = placementRef.current;
    if (key === null || p.slots.indexOf(key) === slot) { // your own slot: nothing to do
      if (prefsRef.current.fill) move(clearDragLook);
      else clearDragLook();
      return;
    }
    const under = p.slots[slot] ?? null;
    moveTo(() => place(placementRef.current, key, slot), { over: key, under }, () => focusSession(key), clearDragLook);
  }, [clearDragLook, focusSession, moveTo, placementRef, prefsRef, takeDrop]);

  const slotDrop = (slot: number) => ({
    onDragOver: (e: DragEvent<HTMLElement>) => {
      const key = dragRef.current;
      if (key === null || placementRef.current.slots.indexOf(key) === slot) return; // not ours, or its own slot
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      setDropAt(slot);
    },
    onDragLeave: (e: DragEvent<HTMLElement>) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropAt((d) => (d === slot ? null : d));
    },
    onDrop: (e: DragEvent<HTMLElement>) => {
      e.preventDefault();
      dropOnSlot(slot);
    },
  });

  const sidelineDrop = {
    onOver: (e: DragEvent<HTMLElement>) => {
      if (!canDropOnSideline(placementRef.current, dragRef.current)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      setDropAt("sideline");
    },
    onLeave: (e: DragEvent<HTMLElement>) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropAt((d) => (d === "sideline" ? null : d));
    },
    onDrop: (e: DragEvent<HTMLElement>) => {
      e.preventDefault();
      const key = takeDrop();
      if (key !== null && canDropOnSideline(placementRef.current, key)) benchKey(key, clearDragLook);
      else clearDragLook();
    },
  };

  /** The session counts as looked at up to now (or its latest activity, if that is later). */
  const lookAt = useCallback((sid: string | undefined) => {
    if (!sid) return;
    const at = Math.max(Date.now() / 1000, summariesRef.current[sid]?.activity ?? 0);
    setLookedAt((l) => markLooked(l, sid, at));
  }, []);

  const tileFocused = useCallback((key: number) => {
    setFocusedKey(key);
    lookAt(sidByKey.current.get(key)); // keyboard focus on a tile clears its NEW
    const p = placementRef.current;
    const top = Math.max(0, ...Object.values(p.lastFocus));
    if (!onField(p, key) || (top > 0 && p.lastFocus[key] === top)) return; // already the most recent: no re-render
    commit(focusIn(p, key));
  }, [commit, placementRef, lookAt]);

  const patchProject = (folder: string, patch: { name?: string; color?: string }) =>
    setProjects((cur) => {
      const k = projectKey(folder);
      return { ...cur, [k]: { ...cur[k], folder, ...patch } };
    });

  const recolor = (folder: string, color: string) => {
    patchProject(folder, { color });
    window.pywebview?.api?.set_project_color?.(folder, color)?.catch(() => {});
  };

  const renameTile = (key: number, folder: string, name: string) => {
    setTiles((ts) => ts.map((t) => (t.key === key ? { ...t, name } : t)));
    patchProject(folder, { name });
    window.pywebview?.api?.set_project_name?.(folder, name)?.catch(() => {});
  };

  const openFolder = (folder: string) => {
    const api = window.pywebview?.api;
    if (!api?.open_folder) return showToast("Open folder needs the desktop app");
    api.open_folder(folder).then((ok) => { if (!ok) showToast("Couldn't open that folder"); }).catch(() => showToast("Couldn't open that folder"));
  };

  // A new your-turn/permission while Gyrus isn't focused on that session: the chosen sound, and the taskbar flash.
  const { settings: appSettings } = useSettings();
  const appSettingsRef = useRef(appSettings);
  appSettingsRef.current = appSettings;
  useEffect(() => {
    if (!client) return;
    return client.onAgents((sid, rows) => setAgentCounts((c) => (c[sid] ?? 0) === rows.length ? c : { ...c, [sid]: rows.length }));
  }, [client]);
  useEffect(() => {
    if (!client) return;
    const last = new Map<string, SessionStatus>(); // the previous status per session, so repeats and restores don't alert
    return client.onAnyStatus((sid, s) => {
      const prev = last.get(sid);
      last.set(sid, s);
      const { sound, flash } = appSettingsRef.current;
      if (sound || flash) {
        const windowFocused = document.hasFocus() && document.visibilityState === "visible";
        const fk = focusedKeyRef.current;
        if (shouldNotify(prev, s, { sid, windowFocused, focusedSid: fk === null ? null : sidByKey.current.get(fk) ?? null })) {
          playSound(sound);
          if (flash && !windowFocused) window.pywebview?.api?.flash_taskbar?.()?.catch?.(() => {});
        }
      }
      setStatuses((p) => ({ ...p, [sid]: s }));
    });
  }, [client]);

  useEffect(() => (client ? client.onLimits(setLimits) : undefined), [client]);

  useEffect(() => {
    if (!client) return;
    return client.onAgents((sid, rows) => setAgentsBySid((prev) => {
      if (!rows.length && !(sid in prev)) return prev;
      const next = { ...prev };
      if (rows.length) next[sid] = rows;
      else delete next[sid];
      return next;
    }));
  }, [client]);

  // Summaries for Catch up. A session first seen counts as looked at up to its current activity, so nothing is NEW
  // at launch. A summary for the session that has the keyboard right now moves its looked-at time along with it.
  const takeSummaries = useCallback((items: Summary[]) => {
    if (!items.length) return;
    setSummaries((prev) => {
      const next = { ...prev };
      for (const s of items) next[s.sid] = s;
      return next;
    });
    const owner = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>(".tile[data-sid]")?.dataset.sid;
    setLookedAt((l) => {
      let out = seedLooked(l, items);
      for (const s of items) {
        // A restored session's first summary counts as looked at, whatever resuming did to its activity.
        const first = restoredSids.current.delete(s.sid);
        if (s.sid === owner || first) out = markLooked(out, s.sid, Math.max(Date.now() / 1000, s.activity));
      }
      return out;
    });
  }, []);
  useEffect(() => {
    if (!client) return;
    const off = client.onSummary((s) => takeSummaries([s]));
    client.summaries().then(takeSummaries).catch(() => {});
    return off;
  }, [client, takeSummaries]);
  useEffect(() => {
    if (!client) return;
    return client.onAnyControls((sid, c) => {
      setRemoteBySid((prev) => (prev[sid] === c.remote ? prev : { ...prev, [sid]: c.remote }));
      const on = c.autoResume !== false;
      const waiting = typeof c.resumeAt === "number" || !!c.resumeBy;
      setResumeBySid((prev) => (prev[sid]?.on === on && prev[sid]?.waiting === waiting ? prev : { ...prev, [sid]: { on, waiting } }));
    });
  }, [client]);

  /** A session that is gone (closed, or replaced by a restart): drop what Catch up kept for it. */
  const forgetSession = useCallback((sid: string) => {
    historyCache.forget(sid);
    const drop = <T,>(prev: Record<string, T>) => {
      if (!(sid in prev)) return prev;
      const rest = { ...prev };
      delete rest[sid];
      return rest;
    };
    setSummaries(drop);
    setLookedAt(drop);
  }, [historyCache]);

  /** Every restored tile has started or failed (or there were none): snapshots may go out, and the message shows. */
  const finishRestore = useCallback(() => {
    const r = restoreReadRef.current;
    if (!r || r.offline) return;
    setRestoreDone(true);
    if (r.unreadable) client?.snapshot(false, []); // this run saves nothing over the file it couldn't read
    setNote(restoreMessage(restoredCount.current, r.saved.filter((s) => !s.asleep).length, r.remembered, r.unreadable)); // sleepers aren't picked up
  }, [client]);

  /** A restored tile started, failed or was closed before either. */
  const settleRestored = useCallback((key: number) => {
    if (!unsettled.current.delete(key)) return;
    if (!unsettled.current.size) finishRestore();
  }, [finishRestore]);

  const closeTile = useCallback((key: number) => move(() => {
    setOut((o) => (o?.key === key ? null : o));
    const sid = sidByKey.current.get(key);
    sidByKey.current.delete(key);
    settleRestored(key);
    setSidVersion((v) => v + 1);
    if (sid) {
      setStatuses((prev) => {
        const rest = { ...prev };
        delete rest[sid];
        return rest;
      });
      forgetSession(sid);
    }
    commit(closeIn(placementRef.current, key)); // its slot is left empty; nothing is pulled in from the sideline
    const next = focusedKeyRef.current === key ? mostRecentOnField(placementRef.current) : focusedKeyRef.current;
    setFocusedKey(next);
    setTiles((ts) => ts.filter((t) => t.key !== key));
    // The element that had the keyboard (the clicked close button, or the closed terminal) is gone, so focus has
    // fallen to <body>. Hand it to the tile that now shows as focused, or the glow and the keyboard part ways.
    requestAnimationFrame(() => {
      const a = document.activeElement;
      if (next === null || !shouldRestoreFocus("action", !a || a === document.body ? "body" : "other")) return;
      focusTileBySid(sidByKey.current.get(next));
    });
  }), [commit, forgetSession, placementRef, settleRestored]);

  /**
   * Put a session to sleep: the hub ends its Claude (and only that process tree) and hands back what resuming needs;
   * the tab stays in the sideline, asleep, with its name, color (by folder), folder and Claude id. Like a close for
   * the field: its slot is left empty and the keyboard goes to the most recent field tile.
   */
  const sleepKey = useCallback((key: number) => {
    const t = tilesRef.current.find((x) => x.key === key);
    const sid = sidByKey.current.get(key);
    if (!client || !t || isAsleep(t)) return;
    if (!sid) { showToast(`${t.name} is still starting: sleep it once it has started`); return; }
    const sleptAt = Date.now();
    const rec: SavedSession = { cwd: t.cwd, name: t.name, claudeId: client.claudeId(sid) ?? null, model: null, effort: null, verbose: false,
      slot: null, minimized: true, pinned: false, asleep: true, sleptAt }; // the Claude id is read before sleep() forgets the sid
    let placed = false; // the asleep tab is in the tiles (move() below runs a frame or more later)
    client.sleep(sid).then((r) => {
      if (!r) { client.release(sid); return; } // the hub didn't take it: make sure it ends all the same (quiet if unknown)
      if (!placed) { // answered before the tab went to sleep: the record move() puts in carries it
        Object.assign(rec, { claudeId: r.claudeId ?? rec.claudeId, model: r.model, effort: r.effort, verbose: r.verbose },
          r.autoResume === false ? { autoResume: false } : {});
        return;
      }
      setTiles((ts) => ts.map((x) => (x.key === key && x.saved?.asleep && x.saved.sleptAt === sleptAt
        ? { ...x, saved: { ...x.saved, claudeId: r.claudeId ?? x.saved.claudeId, model: r.model, effort: r.effort, verbose: r.verbose,
          ...(r.autoResume === false ? { autoResume: false } : {}) } } : x)));
    });
    const dropSid = <T,>(prev: Record<string, T>) => {
      if (!(sid in prev)) return prev;
      const rest = { ...prev };
      delete rest[sid];
      return rest;
    };
    move(() => {
      setOut((o) => (o?.key === key ? null : o));
      sidByKey.current.delete(key);
      setSidVersion((v) => v + 1);
      setStatuses(dropSid);
      setAgentCounts(dropSid);
      setAgentsBySid(dropSid);
      forgetSession(sid);
      commit(closeIn(placementRef.current, key));
      const next = focusedKeyRef.current === key ? mostRecentOnField(placementRef.current) : focusedKeyRef.current;
      setFocusedKey(next);
      placed = true;
      setTiles((ts) => ts.map((x) => (x.key === key ? { key, cwd: x.cwd, name: x.name, gen: x.gen, saved: { ...rec } } : x)));
      requestAnimationFrame(() => {
        const a = document.activeElement;
        if (next === null || !shouldRestoreFocus("action", !a || a === document.body ? "body" : "other")) return;
        focusTileBySid(sidByKey.current.get(next));
      });
    });
    showToast(`${t.name} is asleep: its memory is freed. Click its tab to wake it`, 2500);
  }, [client, commit, forgetSession, placementRef]);

  /** A sleeping tab's Close tab: there is no session to stop. */
  const closeAsleep = useCallback((key: number) => {
    setTiles((ts) => ts.filter((t) => !(t.key === key && isAsleep(t))));
  }, []);

  /** The gray tile of a failed wake: Wake fresh starts a new session in its folder (same tile, slot and name). */
  const wakeFresh = useCallback((key: number) => {
    setTiles((ts) => ts.map((x) => (x.key === key ? { key, cwd: x.cwd, name: x.name, gen: (x.gen ?? 0) + 1, saved: x.saved && wakingRecord(x.saved, true) } : x)));
    setFocusedKey(key);
  }, []);

  // A restarted tile reports a new sid; drop the old session's (ended) status so it can't linger.
  const registerSid = useCallback((key: number, sid: string) => {
    const old = sidByKey.current.get(key);
    sidByKey.current.set(key, sid);
    setSidVersion((v) => v + 1);
    // A woken (or woken-fresh) tab's stand-in record goes now: its live session is what the restore file keeps.
    setTiles((ts) => (ts.some((t) => t.key === key && t.saved && !isAsleep(t) && !unsettled.current.has(key))
      ? ts.map((t) => (t.key === key ? { ...t, saved: undefined, woke: undefined, wokeFrom: undefined } : t)) : ts));
    if (unsettled.current.has(key)) { // a restored session is back: not NEW in Catch up
      restoredCount.current++;
      restoredSids.current.add(sid);
      setLookedAt((l) => markLooked(l, sid, Date.now() / 1000));
      settleRestored(key);
    }
    if (old && old !== sid) {
      setStatuses((prev) => {
        const rest = { ...prev };
        delete rest[old];
        return rest;
      });
      forgetSession(old);
    }
  }, [forgetSession, settleRestored]);

  const replaceKey = useRef<number | null>(null); // the gray tile whose Pick another folder opened the picker
  const newSession = useCallback(() => {
    if (pickerOpenRef.current || !restoreApplied.current) return; // last time's sessions come first
    dropSettings();
    pickerOpenRef.current = true;
    setOut(null); // the picker sits in the field layer: bring any popped-out/full-screen tile back first
    startTransition(() => setPickerOpen(true)); // a transition: if its code is not loaded yet, the screen stays as it is until it is (no fallback, no 300 ms hold-back)
  }, [dropSettings]);

  /** Hand the keyboard back to the focused tile's terminal (not the button that opened the picker or a layout modal). */
  const focusField = useCallback(() => {
    requestAnimationFrame(() => {
      const key = onField(placementRef.current, focusedKeyRef.current ?? -1) ? focusedKeyRef.current : mostRecentOnField(placementRef.current);
      focusTileBySid(key === null ? null : sidByKey.current.get(key));
    });
  }, [placementRef]);

  // --- Catch up ---------------------------------------------------------------------------------------------
  /** Opens over everything (a popped-out tile included). Not while the picker or a layout modal is open. */
  const openCatchUp = useCallback((expand: string | null) => {
    if (pickerOpenRef.current || layoutModalRef.current || catchUpRef.current) return;
    dropSettings();
    closeAnyList(); // Catch up covers it
    catchUpRef.current = { expand };
    startTransition(() => setCatchUp({ expand }));
    // It renders at once from the summaries in memory; this only catches up anything a push missed.
    client?.summaries().then(takeSummaries).catch(() => {});
  }, [client, dropSettings, takeSummaries]);

  /** `restoreFocus`: back to the focused tile's terminal (Esc, the backdrop, the shortcut). Opening a session focuses it instead. */
  const closeCatchUp = useCallback((restoreFocus: boolean) => {
    catchUpRef.current = null;
    setCatchUp(null);
    if (restoreFocus) focusField();
  }, [focusField]);

  const closePicker = useCallback((restoreFocus: boolean) => {
    replaceKey.current = null;
    pickerOpenRef.current = false;
    setPickerOpen(false);
    if (restoreFocus) focusField(); // cancelled: back to the terminal
  }, [focusField]);

  // --- Settings and the theme chip -------------------------------------------------------------------------------
  /** Ctrl+, and the gear: covers the window; Catch up, the picker, a layout modal and any list close first. */
  const openSettings = useCallback((focus?: string, at?: { initial?: string; newSnippet?: boolean }) => {
    if (pickerOpenRef.current) closePicker(false);
    if (catchUpRef.current) closeCatchUp(false);
    layoutModalRef.current = null;
    setLayoutModal(null);
    closeAnyList();
    setAgentsAt(null);
    settingsRef.current = { focus, ...at };
    startTransition(() => setSettingsOpen({ focus, ...at }));
  }, [closeCatchUp, closePicker]);

  const closeSettings = useCallback((restoreFocus: boolean) => {
    dropSettings();
    if (restoreFocus) focusField();
  }, [dropSettings, focusField]);

  /**
   * `picked`: chosen in the picker (which may have been opened by a gray tile's Pick another folder).
   * `resume`: the new tile resumes that conversation instead of starting a fresh one.
   */
  const openSession = useCallback((folder: string, picked = false, resume?: ResumeSpec) => {
    const f = projectKey(folder);
    const replace = picked ? replaceKey.current : null;
    if (replace !== null && tilesRef.current.some((t) => t.key === replace)) {
      // A gray tile's Pick another folder: the new session takes that tile's place (a fresh Tile, same key and slot).
      closePicker(false);
      setTiles((ts) => ts.map((t) => (t.key === replace
        ? { key: replace, cwd: folder, name: tileName(folder, ts.filter((x) => x.key !== replace).map((x) => x.name), projectsRef.current[f]?.name), gen: (t.gen ?? 0) + 1, resume }
        : t)));
      setFocusedKey(replace);
      return;
    }
    const key = nextKey.current++;
    const siblings = tilesRef.current.filter((t) => projectKey(t.cwd) === f);
    const add = () => setTiles((ts) => [...ts, { key, cwd: folder, name: tileName(folder, ts.map((t) => t.name), projectsRef.current[f]?.name), resume }]);
    // Like a promotion, but into the folder's saved slot when that is free. Manual swap-out on a full field: sideline.
    const pref = saved.current.slots[f];
    const make = () => land(placementRef.current, key, slotCountRef.current, prefsRef.current.swapOut, pref);
    const r = make();
    // Landed: the new terminal takes the keyboard as it mounts. Refused: hand it back to the tile that had it.
    closePicker(!!r.refused);
    if (r.refused) {
      add();
      showToast(`${r.refused}. The new session is minimized.`, REFUSED_MS);
      return;
    }
    const apply = () => {
      add();
      let p = make().p;
      const pinnedSibling = siblings.some((t) => p.pinned.has(t.key));
      if (saved.current.pinned.includes(f) && !pinnedSibling && pref !== undefined && p.slots[pref] === key) p = togglePin(p, key);
      commit({ p });
      setFocusedKey(key); // the new tile's terminal takes keyboard focus as it mounts
    };
    // With "Fill empty slots", a stretched session gives the slot back as a move; without, nothing else moves.
    if (prefsRef.current.fill) move(apply);
    else apply();
  }, [closePicker, commit, placementRef, prefsRef, saved, slotCountRef]);

  /** A new tile in `cwd` resuming conversation `id`, placed like any new session (Resume, Bring into Gyrus). */
  const openConversation = useCallback((cwd: string, id: string) => {
    const sleeper = tilesRef.current.find((t) => isAsleep(t) && t.saved?.claudeId === id);
    if (sleeper) { // its sleeping tab wakes: never a second copy of the conversation
      closePicker(false);
      return wakeKey(sleeper.key);
    }
    openSession(cwd, pickerOpenRef.current, { id }); // from the picker, it may replace a gray tile like any pick
  }, [closePicker, openSession, wakeKey]);

  const loadOutside = useMemo(() => (client ? () => client.outside() : undefined), [client]);
  /** An outside conversation's card takes the name and color its tile would have. */
  const outsideInfo = useCallback((folder: string) => ({
    name: tileName(folder, [], projectsRef.current[projectKey(folder)]?.name),
    color: tileColor(folder, projectsRef.current),
  }), []);

  /** Go to its tile: the session already showing this conversation, promoted if minimized, then the keyboard. */
  const goToSession = useCallback((sid: string | undefined, cwd: string, id: string) => {
    const key = tileFor(sidByKey.current, sid, id, (s) => client?.claudeId(s));
    if (key === undefined) return openConversation(cwd, id); // its tile closed meanwhile: no copy to collide with
    closePicker(false);
    if (outRef.current && outRef.current.key !== key) setOut(null);
    if (!promoteKey(key)) focusField(); // refused (Manual swap-out, every slot pinned): the keyboard goes back
  }, [client, closePicker, focusField, openConversation, promoteKey]);

  // One function per hub connection: the picker loads a folder's conversations once, not on every App render.
  const loadConversations = useMemo(() => (client ? (f: string) => client.conversations(f) : undefined), [client]);

  /** A folder handed over (a second launch, or this launch's own folder): focus a session open there, else open one. */
  const openFolderHere = useCallback((folder: string) => {
    const key = openFolderTarget(tilesRef.current.map((t) => ({ key: t.key, cwd: t.cwd, asleep: isAsleep(t) })), folder);
    if (key === null) return openSession(folder);
    if (tilesRef.current.some((t) => t.key === key && isAsleep(t))) return wakeKey(key);
    if (catchUpRef.current) closeCatchUp(false);
    if (outRef.current && outRef.current.key !== key) setOut(null);
    promoteKey(key); // promoted if minimized, then the keyboard
  }, [closeCatchUp, openSession, promoteKey, wakeKey]);

  // Read last time's sessions once the desktop api is there (never in a plain browser).
  useEffect(() => {
    if (!desktop) return;
    let stop = false;
    const start = () => {
      const api = window.pywebview?.api;
      if (!api?.restore_state) return false; // pywebview fills its api in a moment after the page starts
      loadRestore(api).then((r) => { if (!stop) setRestoreRead((cur) => cur ?? r); });
      return true;
    };
    if (start()) return () => { stop = true; };
    const onReady = () => { start(); };
    window.addEventListener("pywebviewready", onReady, { once: true });
    const fallback = setTimeout(() => {
      if (!stop && !window.pywebview?.api?.restore_state) setRestoreRead((cur) => cur ?? { saved: [], unreadable: false, remembered: "ask", offline: true });
    }, DESKTOP_API_WAIT_MS);
    return () => { stop = true; clearTimeout(fallback); window.removeEventListener("pywebviewready", onReady); };
  }, [desktop]);

  // Bring the restored tiles in once the layout is known (saved slots are slots of the saved layout).
  useEffect(() => {
    if (!restoreRead || !(ready || restoreRead.offline) || restoreApplied.current) return;
    restoreApplied.current = true;
    const plan = planRestore(restoreRead.saved, { cwd, explicit });
    nextKey.current = plan.tiles.length;
    for (const t of plan.tiles) {
      if (t.asleep) continue; // a sleeping tab is never spawned: it stays asleep in the sideline
      seated.current.add(t.key);
      unsettled.current.add(t.key);
    }
    restoredFocus.current = plan.focus;
    setTiles(plan.tiles.map((t) => (t.asleep ? { key: t.key, cwd: t.cwd, name: t.name, saved: t.asleep }
      : { key: t.key, cwd: t.cwd, name: t.name, restored: true, resume: t.resume ? resumeOf(t.resume) : undefined,
        ...(restoreRead.saved[t.key]?.autoResume === false ? { autoOff: true } : {}) })));
    const n = slotCountRef.current;
    let p = pinRestored(seatRestored(cleared(placementRef.current), plan.open, n), plan.pinned);
    if (plan.focus !== null) {
      if (!onField(p, plan.focus)) { // the launch folder's session was minimized: it comes forward
        const r = promote(p, plan.focus, n, prefsRef.current.swapOut);
        if (!r.refused) p = r.p;
      }
      if (onField(p, plan.focus)) p = focusIn(p, plan.focus).p;
    }
    commit({ p });
    setFocusedKey(plan.focus);
    const next = [...(plan.openNewIn ? [plan.openNewIn] : []), ...(queuedFolder.current ? [queuedFolder.current] : [])];
    queuedFolder.current = null;
    if (next.length) setToOpen(next);
    if (!unsettled.current.size) finishRestore();
  }, [restoreRead, ready, cwd, explicit, commit, finishRestore, placementRef, prefsRef, slotCountRef]);

  // After the restored tiles are rendered (openSession reads them for names and siblings).
  useEffect(() => {
    if (!toOpen.length) return;
    setToOpen([]);
    for (const f of toOpen) openFolderHere(f);
  }, [toOpen, openFolderHere]);

  useEffect(() => (client ? client.onOpenFolder((folder) => {
    if (!folder) return; // just come to the front: the hub already did
    if (!restoreApplied.current) queuedFolder.current = folder;
    else openFolderHere(folder);
  }) : undefined), [client, openFolderHere]);

  // Keep the hub's restore file current: every tile, placement, pin, name or sid change (once restore is done).
  const lastSnapshot = useRef("");
  useEffect(() => {
    if (!client || quitting.current || !shouldSnapshot(restoreDone, !!restoreRead?.unreadable)) return;
    const sessions = snapshotOf(tiles, placement, sidByKey.current, Object.fromEntries(tiles.map((t) => [t.key, t.name])));
    const raw = JSON.stringify(sessions);
    if (raw === lastSnapshot.current) return; // a focus change alone moves nothing the file keeps
    lastSnapshot.current = raw;
    client.snapshot(true, sessions);
  }, [client, restoreDone, restoreRead, tiles, placement, sidVersion]);

  /** A restored tile's spawn failed; a gray tile keeps last time's record (it is saved as that until removed or replaced). */
  const spawnFailed = useCallback((key: number, gray: boolean) => {
    const rec = restoreReadRef.current?.saved[key];
    if (gray && rec && unsettled.current.has(key)) setTiles((ts) => ts.map((t) => (t.key === key && t.restored ? { ...t, saved: rec } : t)));
    const woke = tilesRef.current.find((t) => t.key === key && t.woke && t.wokeFrom);
    if (gray && woke?.wokeFrom) { // kept in the restore file as a plain record, like a restored tile that couldn't reopen
      const { asleep: _a, sleptAt: _s, ...plain } = woke.wokeFrom;
      setTiles((ts) => ts.map((t) => (t.key === key ? { ...t, saved: plain } : t)));
      showToast(`Couldn't wake ${woke.name}: its conversation can't be found. Wake fresh starts a new one in its folder`, 5000);
    }
    settleRestored(key);
  }, [settleRestored]);

  /** A gray tile's Pick another folder: New session, whose pick replaces this tile. */
  const pickFolderFor = useCallback((key: number) => {
    if (pickerOpenRef.current) return;
    newSession();
    replaceKey.current = key;
  }, [newSession]);

  const jumpToWaiting = useCallback(() => {
    if (!client) return;
    const order = tilesRef.current.map((t) => sidByKey.current.get(t.key)).filter((s): s is string => !!s);
    const focused = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>("[data-sid]")?.dataset.sid ?? null;
    const target = nextWaiting(order, statusesRef.current, focused ?? lastJumped.current);
    if (!target) {
      showToast("No sessions waiting");
      return;
    }
    lastJumped.current = target;
    setOut(null); // a tile that is out of the field returns first, then we jump
    for (const [key, id] of sidByKey.current) if (id === target) promoteKey(key); // the sideline included
  }, [client, promoteKey]);

  /** Pop-out / full screen / close for a tile; a sideline session is promoted first. */
  const tileView = useCallback((key: number, a: ViewAction) => {
    if (a !== "close" && !onField(placementRef.current, key) && !promoteKey(key, false)) return;
    setFocusedKey(key);
    setOut((o) => openView(o, key, a));
  }, [placementRef, promoteKey]);

  /** Open from Catch up (Enter, a click, Open): promoted if minimized, then the keyboard; it counts as looked at. */
  const openFromCatchUp = useCallback((key: number, onDone?: () => void) => {
    closeCatchUp(false);
    lookAt(sidByKey.current.get(key));
    if (outRef.current && outRef.current.key !== key) setOut(null); // a popped-out tile would cover it
    if (!promoteKey(key, true, onDone)) focusField(); // refused (Manual swap-out, every slot pinned): the keyboard goes back
  }, [closeCatchUp, focusField, lookAt, promoteKey]);

  /** A question in a card's history: open the session as Open does, then scroll its terminal to the question. */
  const onOpenAtQuestion = useCallback((key: number, question: string) => {
    const layoutChanges = !onField(placementRef.current, key) || (!!outRef.current && outRef.current.key !== key);
    let ran = false;
    const run = () => {
      if (ran) return;
      ran = true;
      const find = finders.current.get(key);
      // Closed or restarted meanwhile, or the promotion was refused and the tile is still minimized: nothing to do.
      if (!find || !onField(placementRef.current, key)) return;
      const text = searchTextFor(question);
      if (text && find(text)) return;
      find(""); // no text: clears the highlight and scrolls to the bottom
      showToast("That part is no longer in the terminal; showing the latest");
    };
    // Search once the move has finished and the terminal's re-fit has settled, or the re-fit would move the view off the match.
    const afterMove = () => requestAnimationFrame(() => setTimeout(run, layoutChanges ? RESIZE_SETTLE_MS + 40 : 0));
    openFromCatchUp(key, afterMove);
    setTimeout(afterMove, OPEN_FALLBACK_MS); // in case no transition ever reports back
  }, [openFromCatchUp, placementRef]);

  /** Pop out from Catch up: promoted first if minimized (tileView does), popped out, the overlay closed. */
  const popOutFromCatchUp = useCallback((key: number) => {
    closeCatchUp(false);
    lookAt(sidByKey.current.get(key));
    tileView(key, "popout");
    focusKey(key); // already popped out means no view change, so the tile wouldn't take the keyboard by itself
  }, [closeCatchUp, focusKey, lookAt, tileView]);

  /** The restore message closed (OK, its timer, Ask me again): a click on it hands the keyboard back to the terminal. */
  const closeNote = useCallback(() => {
    const inNote = !!(document.activeElement as HTMLElement | null)?.closest?.(".restore-note");
    setNote(null);
    if (inNote) focusField();
  }, [focusField]);

  /**
   * Quit for real. Keep: the restore file gets the current list first. Close all: it gets an empty one. Nothing is
   * written by a run that couldn't read last time's file, and Keep before the restore is done leaves the file as it was.
   */
  const finishQuit = useCallback((keep: boolean, first: Promise<unknown> = Promise.resolve()) => {
    quitting.current = true;
    // `first` (a remembered choice being saved) goes out before the window does, but never holds it up for long.
    const quit = () => {
      void Promise.race([first.catch(() => {}), new Promise((r) => setTimeout(r, FLUSH_WAIT_MS))])
        .then(() => window.pywebview?.api?.quit?.()?.catch(() => {}));
    };
    const r = restoreReadRef.current;
    if (!client || !r || r.offline || r.unreadable || (keep && !restoreDoneRef.current)) return quit();
    const ts = tilesRef.current;
    const current = snapshotOf(ts, placementRef.current, sidByKey.current, Object.fromEntries(ts.map((t) => [t.key, t.name])));
    void quitWith(keep, current, (sessions) => client.snapshot(true, sessions, { flush: true }), quit);
  }, [client, placementRef]);

  // The window's close button (desktop_main.py): take the close over at once, then quit or ask.
  const closeData = useRef({ statuses, summaries, projects });
  closeData.current = { statuses, summaries, projects };
  useEffect(() => {
    window.__gyrusClose = () => {
      window.pywebview?.api?.close_ack?.()?.catch(() => {});
      if (quitting.current) { window.pywebview?.api?.quit?.()?.catch(() => {}); return; } // quit again in case the first failed
      if (closingRef.current) return; // already asking
      const { statuses: st, summaries: sm, projects: pr } = closeData.current;
      const ts = tilesRef.current;
      const working = workingOf(ts.map((t) => ({ key: t.key, name: t.name, color: tileColor(t.cwd, pr) })), sidByKey.current, st, sm);
      const a = closeAction(ts.length, working, remembered.current ?? restoreReadRef.current?.remembered ?? "ask");
      if (a.kind === "quit") return finishQuit(a.keep);
      // The dialog comes up alone: other overlays close (their own keys would fight its Esc).
      if (pickerOpenRef.current) closePicker(false);
      if (catchUpRef.current) closeCatchUp(false);
      setLayoutModal(null);
      dropSettings();
      closingRef.current = { defaultChoice: a.defaultChoice };
      setClosing(closingRef.current);
    };
    return () => { delete window.__gyrusClose; };
  }, [closeCatchUp, closePicker, dropSettings, finishQuit]);

  const confirmClose = useCallback((choice: CloseChoiceMade, remember: boolean) => {
    let saving: Promise<unknown> | undefined;
    if (remember) {
      remembered.current = choice;
      saving = window.pywebview?.api?.set_close_prefs?.(choice);
    }
    closingRef.current = null;
    setClosing(null);
    finishQuit(choice === "keep", saving);
  }, [finishQuit]);

  const cancelClose = useCallback(() => {
    closingRef.current = null;
    setClosing(null);
    window.pywebview?.api?.close_cancelled?.()?.catch(() => {}); // Gyrus stays open: a pending update doesn't install
    focusField();
  }, [focusField]);

  const toggleSideline = useCallback(() => setPrefs((s) => ({ ...s, sidelineOpen: !s.sidelineOpen })), [setPrefs]);

  // --- Layouts: switching, the gallery and the editor -------------------------------------------------------
  /** Change the active layout (and anything with it) as one animated move: fit() runs in the same update. */
  const applyLayout = useCallback((next: (s: LayoutPrefs) => LayoutPrefs, name: string) => {
    move(() => setPrefs(next));
    showToast(`Layout: ${name}`);
  }, [setPrefs]);

  /** Ctrl+Alt+1–9 and a gallery card. The layout already in use changes nothing. */
  const switchLayout = useCallback((id: string) => {
    const s = prefsRef.current;
    const l = layoutById(s.custom, id);
    if (l.id === s.active) return;
    applyLayout((p) => ({ ...p, active: l.id }), l.name);
  }, [applyLayout, prefsRef]);

  const openGallery = useCallback(() => {
    if (pickerOpenRef.current) return;
    dropSettings();
    startTransition(() => setLayoutModal({ kind: "gallery" }));
  }, [dropSettings]);

  const closeLayoutModal = useCallback(() => {
    setLayoutModal(null);
    focusField();
  }, [focusField]);

  const pickLayout = useCallback((id: string) => {
    closeLayoutModal();
    switchLayout(id);
  }, [closeLayoutModal, switchLayout]);

  const editLayout = useCallback((src: Layout | null) => {
    setLayoutModal({ kind: "editor", draft: draftFor(src, prefsRef.current.custom, Date.now()) });
  }, [prefsRef]);

  /** "Save and use": refused (a toast; the editor stays open) with no slots or no name. */
  const saveLayout = useCallback((draft: Layout) => {
    const r = saveDraft(prefsRef.current.custom, draft);
    if (r.refused || !r.custom || !r.layout) {
      showToast(r.refused ?? "That layout isn't valid", REFUSED_MS);
      return;
    }
    const { custom, layout } = r;
    closeLayoutModal();
    applyLayout((p) => ({ ...p, custom, active: layout.id, trackFr: clearTrackFr(p.trackFr, layout.id) }), layout.name);
  }, [applyLayout, closeLayoutModal, prefsRef]);

  /** 🗑 a custom layout. If it was in use, the field moves to Auto. The gallery stays open. */
  const deleteLayout = useCallback((id: string) => {
    const s = prefsRef.current;
    const r = removeCustom(s.custom, s.active, id);
    if (r.active !== s.active) applyLayout((p) => ({ ...p, ...removeCustom(p.custom, p.active, id) }), layoutById(r.custom, r.active).name);
    else setPrefs((p) => ({ ...p, custom: removeCustom(p.custom, p.active, id).custom }));
  }, [applyLayout, prefsRef, setPrefs]);

  useEffect(() => {
    // Capture phase on window so the shortcuts work while an xterm has focus and never reach the terminal.
    const onKey = (e: KeyboardEvent) => {
      const action = matchShortcut(e);
      if (!action || closingRef.current) return; // the close dialog owns the keyboard (its own Esc cancels it)
      if (action === "closeView") {
        // Plain Esc, and Shift+Esc with nothing out, go to the terminal. The picker and the layout modals handle their own Esc.
        if (!outRef.current || pickerOpenRef.current || layoutModalRef.current || catchUpRef.current || settingsRef.current
          || anyListOpen()) return; // an agents list's own Esc closes it (Settings too)
        e.preventDefault();
        e.stopPropagation();
        setOut(null);
        return;
      }
      if (action === "settings") { // Ctrl+, from anywhere (never sent to the terminal): opens Settings, or closes it
        e.preventDefault();
        e.stopPropagation();
        if (e.repeat) return;
        if (settingsRef.current) closeSettings(true);
        else openSettings();
        return;
      }
      if (settingsRef.current) {
        if (typeof action === "object") return; // Ctrl+Alt+digit: an AltGr character typed into the search box
        closeSettings(false); // another overlay or action takes over from Settings
      }
      const modal = layoutModalRef.current;
      // In a layout modal or Catch up, Ctrl+Alt+digit is left alone (an AltGr character typed into a text box).
      if ((modal || catchUpRef.current) && typeof action === "object") return;
      e.preventDefault();
      e.stopPropagation();
      if (e.repeat || pickerOpenRef.current) return; // holding the key must not repeat; the picker owns the keyboard
      if (modal) { // the modal owns the keyboard; Ctrl+Shift+L closes the gallery again (Ctrl+Shift+K does nothing)
        if (action === "gallery" && modal.kind === "gallery") closeLayoutModal();
        return;
      }
      if (catchUpRef.current) { // Catch up owns the keyboard; only Ctrl+Shift+K (closing it) gets through
        if (action === "catchUp") closeCatchUp(true);
        return;
      }
      if (action === "catchUp") openCatchUp(null);
      else if (action === "catchUpHistory") {
        const f = focusedKeyRef.current;
        openCatchUp(f === null ? null : sidByKey.current.get(f) ?? null);
      } else if (action === "nextWaiting") jumpToWaiting();
      else if (action === "newSession") newSession();
      else if (action === "sideline") toggleSideline();
      else if (action === "gallery") openGallery();
      else {
        const l = galleryOrder(prefsRef.current.custom)[action.layout - 1];
        if (l) switchLayout(l.id);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [closeCatchUp, closeLayoutModal, closeSettings, jumpToWaiting, newSession, openCatchUp, openGallery, openSettings, prefsRef, switchLayout, toggleSideline]);

  // Each tile's callbacks go through here, so they always run against the current state.
  useLayoutEffect(() => {
    const spec = (key: number) => tiles.find((t) => t.key === key);
    live.current = {
      bench: benchKey, pin: (key) => commit({ p: togglePin(placementRef.current, key) }), view: tileView, focus: tileFocused, sid: registerSid,
      rename: (key, n) => { const t = spec(key); if (t) renameTile(key, t.cwd, n); },
      recolor: (key, c) => { const t = spec(key); if (t) recolor(t.cwd, c); },
      folder: (key) => { const t = spec(key); if (t) openFolder(t.cwd); },
      close: closeTile, failed: spawnFailed, pick: pickFolderFor,
      dragStart: (key, e) => startDrag(key, e, e.currentTarget.closest(".tile")),
      settings: (j) => openSettings(undefined, j),
      sleep: sleepKey, fresh: wakeFresh,
    };
  });

  // --- Auto-sleep: a sideline session idle (not working, not waiting on you, no agents) for the chosen time sleeps ---
  const offFieldAt = useRef(new Map<number, number>()); // when each awake session last left the field (Unix ms)
  useEffect(() => {
    const now = Date.now();
    const m = offFieldAt.current;
    for (const t of awakeTiles) {
      if (onField(placement, t.key)) m.delete(t.key);
      else if (!m.has(t.key)) m.set(t.key, now);
    }
    for (const k of [...m.keys()]) if (!awakeTiles.some((t) => t.key === k)) m.delete(k);
  }, [awakeTiles, placement]);
  const autoSleepRef = useRef({ statuses, agentCounts, sleepKey, resumeBySid });
  autoSleepRef.current = { statuses, agentCounts, sleepKey, resumeBySid };
  const autoSleep = appSettings.autoSleep;
  useEffect(() => {
    const delayMs = autoSleepMs(autoSleep);
    if (delayMs === null) return;
    const check = () => {
      if (quitting.current || closingRef.current) return;
      const { statuses: st, agentCounts: ac, sleepKey: sleep, resumeBySid: rs } = autoSleepRef.current;
      const now = Date.now();
      for (const t of tilesRef.current) {
        const sid = sidByKey.current.get(t.key);
        if (!sid || isAsleep(t) || dragRef.current === t.key || outRef.current?.key === t.key) continue;
        if (rs[sid]?.waiting) continue; // waiting out a usage limit to carry on: sleeping it would end the wait
        if (autoSleepDue({ status: st[sid] ?? null, agents: ac[sid] ?? 0, onField: onField(placementRef.current, t.key), now, delayMs,
          offFieldAt: offFieldAt.current.get(t.key) })) sleep(t.key);
      }
    };
    const id = setInterval(check, AUTO_SLEEP_CHECK_MS);
    return () => clearInterval(id);
  }, [autoSleep, placementRef]);

  const sidelineActions: SidelineActions = {
    onPromote: promoteKey,
    onSleep: sleepKey,
    onCloseSession: (key) => {
      const sid = sidByKey.current.get(key);
      if (sid) client?.release(sid); // kills it if alive, and the hub forgets the sid
      closeTile(key);
    },
    onWake: wakeKey,
    onCloseTab: closeAsleep,
    onAutoResume: (key, on) => {
      const t = tilesRef.current.find((x) => x.key === key);
      if (t && isAsleep(t)) { // remembered in its record; its next wake starts with it
        setTiles((ts) => ts.map((x) => {
          if (x.key !== key || !x.saved) return x;
          const { autoResume: _a, ...rest } = x.saved;
          return { ...x, saved: on ? rest : { ...rest, autoResume: false } };
        }));
        return;
      }
      const sid = sidByKey.current.get(key);
      if (sid) client?.control(sid, "autoresume", on ? "on" : "off");
    },
  };

  if (!client) return <p style={{ color: "var(--err)", fontFamily: "var(--font-ui)" }}>Missing hub port: start Gyrus with python -m gyrus</p>;
  const waiting = waitingCount(statuses);
  const needsPermission = Object.values(statuses).some((s) => !s.ended && s.state === "permission");
  // Count only sessions that are still live (a closed tile's status is dropped from `statuses`).
  const remoteCount = Object.entries(remoteBySid).filter(([sid, on]) => on && statuses[sid] && !statuses[sid].ended).length;
  const waitColor = needsPermission ? "var(--err)" : "var(--warn)";
  const statusOf = (key: number): SessionStatus | null => {
    const sid = sidByKey.current.get(key);
    return (sid && statuses[sid]) || null;
  };
  const agentsOf = (key: number): number => {
    const sid = sidByKey.current.get(key);
    return (sid && agentCounts[sid]) || 0;
  };
  const keys = renderOrder(awakeTiles, placement);
  const sleeperKeys = asleepOrder(tiles.filter(isAsleep).map((t) => ({ key: t.key, sleptAt: t.saved?.sleptAt })));
  const byKey = new Map(tiles.map((t) => [t.key, t]));
  // While a drag runs, chips keep the order it began with: a status change re-sorting them would move the source node.
  const chipKeys = stableOrder(frozenChips.current, sidelineOrder(keys, placement, (k) => isWaiting(statusOf(k) ?? undefined)));
  chipKeysRef.current = chipKeys;
  const names: Record<number, string> = Object.fromEntries(tiles.map((t) => [t.key, t.name]));
  const dragEnabled = out === null; // no drags while something is popped out or full screen
  const sidelineWaiting = chipKeys.filter((k) => isWaiting(statusOf(k) ?? undefined)).length;
  const fieldHasFocus = focusedKey !== null && onField(placement, focusedKey);
  const activeLayout = layoutById(prefs.custom, prefs.active);
  // "Fill empty slots": taken slots grow over empty ones (display only). A drag shows the real slots, so every
  // empty slot is a drop target.
  // Catch up's sessions: every tile with a session, under the name and color its tile shows.
  const catchUpSessions: CatchUpSession[] = catchUp ? tiles.flatMap((t) => {
    const sid = sidByKey.current.get(t.key);
    return sid ? [{ sid, key: t.key, name: t.name, color: tileColor(t.cwd, projects), slot: placement.slots.indexOf(t.key) }] : [];
  }) : [];
  // Each tile's callbacks, one stable set per key (calling whatever is current), so a memoised Tile re-renders only for a real change.
  const tileFns = (key: number): TileFns => {
    let f = fnCache.get(key);
    if (!f) {
      const L = () => live.current!; // set by the layout effect above, long before any tile calls back
      f = {
        onBench: () => L().bench(key), onPin: () => L().pin(key), onView: (a) => L().view(key, a), onFocusTile: () => L().focus(key), onSid: (sid) => L().sid(key, sid),
        onRename: (n) => L().rename(key, n), onRecolor: (c) => L().recolor(key, c), onOpenFolder: () => L().folder(key), onClose: () => L().close(key),
        onSpawnFailed: (gray) => L().failed(key, gray), onPickFolder: () => L().pick(key), onDragStart: (e) => L().dragStart(key, e), onOpenSettings: (j) => L().settings(j),
        onSleep: () => L().sleep(key), onWakeFresh: () => L().fresh(key),
        onFinder: (find) => { if (find) finders.current.set(key, find); else finders.current.delete(key); },
      };
      fnCache.set(key, f);
    }
    return f;
  };
  // The top bar's agents: every session's, in the order the tiles render (minimized ones included).
  const agentSessions: Record<string, { name: string; color: string; key: number }> = {};
  const agentOrder: string[] = [];
  for (const k of keys) {
    const sid = sidByKey.current.get(k);
    const t = byKey.get(k);
    if (!sid || !t) continue;
    agentOrder.push(sid);
    agentSessions[sid] = { name: t.name, color: tileColor(t.cwd, projects), key: k };
  }
  const rows = allRows(agentsBySid, agentOrder);
  if (!sameListed(agentRowsKept, rows)) setAgentRowsKept(rows); // React re-renders at once; AgentList takes a new array to mean new rows
  const agentRows = agentRowsKept;
  const closeAgents = (reason: ListCloseReason) => {
    setAgentsAt(null);
    if (reason === "escape") focusField();
  };
  const resizeTracks = (axis: Axis, w: number[]) => setPrefs((p) => ({ ...p, trackFr: { ...p.trackFr, [trackKey(layoutId, axis, w.length)]: w } }));
  const resetTracks = () => setPrefs((p) => ({ ...p, trackFr: clearTrackFr(p.trackFr, layoutId) }));
  const shown = prefs.fill && dragKey === null ? fillZones(g, g.zones.map((_, i) => placement.slots[i] != null)) : g.zones;
  return (
    <div className="app" data-fullscreen={out?.view === "fullscreen" ? "" : undefined}>
      {/* Settings covers the window: what it covers is inert, so Tab can't reach a hidden terminal. */}
      <header className="topbar" inert={!!settingsOpen}>
        <SidelineToggle open={prefs.sidelineOpen} waiting={sidelineWaiting} onToggle={toggleSideline} />
        <img className="app-logo" src={`${import.meta.env.BASE_URL}titlebar.png`} alt="" width={24} height={24} />
        <span className="app-name">Gyrus <span className="app-version">{VERSION}</span></span>
        <span className="topbar-sep" />
        <UsageMeter label="5-hour" window={limits?.five_hour ?? null} at={limits?.at ?? null} />
        <UsageMeter label="Weekly" window={limits?.seven_day ?? null} at={limits?.at ?? null} />
        <RemoteChip count={remoteCount} />
        <UpdateNote />
        {waiting > 0 && (
          <button className="waiting-pill" title="Open the next session waiting on you" onClick={jumpToWaiting}
            style={{ background: `color-mix(in srgb, ${waitColor} 14%, transparent)`, borderColor: `color-mix(in srgb, ${waitColor} 50%, transparent)` }}>
            <span className="waiting-dot" style={{ background: waitColor }} />
            {waiting} waiting
            <kbd>Ctrl+J</kbd>
          </button>
        )}
        <span className="topbar-spacer" />
        <AgentChip place="top" count={agentRows.length} title="Agents working in every session" open={!!agentsAt}
          onClick={(e) => { const el = e.currentTarget; setAgentsAt((a) => (a ? null : el)); }} />
        <button className="layout-btn" title="Every session at a glance (Ctrl+Shift+K)" aria-haspopup="dialog" onClick={() => openCatchUp(null)}
          onPointerEnter={() => preload("catchUp")} onFocus={() => preload("catchUp")}>
          Catch up <kbd>Ctrl+Shift+K</kbd>
        </button>
        <button className="layout-btn" title="Pick or edit a layout (Ctrl+Shift+L)" aria-haspopup="dialog" onClick={openGallery}
          onPointerEnter={() => { preload("gallery"); preload("editor"); }} onFocus={() => { preload("gallery"); preload("editor"); }}>
          Layout: {activeLayout.name} ▾
        </button>
        <button className="new-session" onClick={newSession} onPointerEnter={() => preload("picker")} onFocus={() => preload("picker")}>
          + New session <kbd>Ctrl+N</kbd>
        </button>
        <button className="settings-btn" aria-label="Settings" title="Settings (Ctrl+,)" aria-haspopup="dialog" onClick={() => openSettings()}
          onPointerEnter={() => preload("settings")} onFocus={() => preload("settings")}>
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
          </svg>
        </button>
      </header>
      {out?.view === "popout" && <div className="pop-backdrop" aria-hidden onClick={() => setOut(null)} />}
      <main className="stage" data-dock={dock} inert={!!settingsOpen}>
        <Sideline dock={dock} open={prefs.sidelineOpen} actions={sidelineActions}
          sleepers={sleeperKeys.map((k) => {
            const t = byKey.get(k)!;
            return { key: k, name: t.name, color: tileColor(t.cwd, projects), sleptAt: t.saved?.sleptAt ?? null, autoResume: t.saved?.autoResume !== false };
          })}
          drag={{ enabled: dragEnabled, dragging: dragKey, hot: dropAt === "sideline", onStart: startDrag, onEnd: endDrag, ...sidelineDrop }}
          chips={chipKeys.map((k) => {
            const t = byKey.get(k)!;
            // A closed sideline's chips don't take part in a move: the session just appears on the field.
            const sid = sidByKey.current.get(k);
            return { key: k, name: t.name, color: tileColor(t.cwd, projects), status: statusOf(k), agents: agentsOf(k), vtn: prefs.sidelineOpen ? vtName(k) : undefined,
              autoResume: (sid ? resumeBySid[sid]?.on : undefined) ?? true };
          })} />
        <div className="field" data-has-focus={fieldHasFocus ? "" : undefined}
          style={{ gridTemplateColumns: g.cols.map((f) => `minmax(0, ${f}fr)`).join(" "), gridTemplateRows: g.rows.map((f) => `minmax(0, ${f}fr)`).join(" ") }}>
          {/* Every session's Tile, always in open order: a move only changes its grid-area or hides it. */}
          {keys.map((key) => {
            const t = byKey.get(key)!;
            const slot = placement.slots.indexOf(key);
            const { onDragStart, onWakeFresh, ...cbs } = tileFns(key);
            const zone = slot >= 0 ? shown[slot] ?? undefined : undefined;
            return (
              <Tile key={t.gen ? `${key}.${t.gen}` : key} client={client} cwd={t.cwd} name={t.name} color={tileColor(t.cwd, projects)} focused={focusedKey === key} covered={!!catchUp || !!settingsOpen}
                area={zone ? gridArea(zone) : undefined} pinned={placement.pinned.has(key)} vtn={zone ? vtName(key) : undefined}
                drag={{ enabled: dragEnabled, dragging: dragKey === key && !!zone, onStart: onDragStart, onEnd: endDrag }}
                {...cbs} view={viewOf(out, key)} waiting={{ count: waiting, color: waitColor }} onJumpWaiting={jumpToWaiting}
                tileKey={String(key)} restored={t.restored} resume={t.resume} autoFocus={!t.restored || restoredFocus.current === key}
                woke={t.woke} onWakeFresh={t.woke ? onWakeFresh : undefined} autoResume={t.resume?.autoResume ?? t.saved?.autoResume ?? (t.autoOff ? false : undefined)} />
            );
          })}
          {/* A slot too small for a tile (its session is minimized until it fits again) is a quiet outline, not a drop target. */}
          {shown.map((z, i) => (z && placement.slots[i] == null ? (usable[i] ? (
            <div key={`empty-${i}`} className="slot-empty" data-slot={i} style={{ gridArea: gridArea(z) }}>Empty slot — drag a session here</div>
          ) : <div key={`small-${i}`} className="slot-small" data-slot-small={i} aria-hidden style={{ gridArea: gridArea(z) }} />) : null))}
          {/* Drop targets, one per slot, over the tiles while a drag runs. The hovered one carries the dashed label. */}
          {dragKey !== null && dragEnabled && g.zones.map((z, i) => {
            if (!usable[i]) return null;
            const label = dropAt === i ? dropLabel(placement, dragKey, i, names) : "";
            return (
              <div key={`drop-${i}`} className="slot-drop" data-slot-drop={i} data-drop={label || undefined} style={{ gridArea: gridArea(z) }} {...slotDrop(i)}>
                {label && <span>{label}</span>}
              </div>
            );
          })}
          {/* Drag handles in the gaps between tiles; away while a session is being dragged (the drop targets own the field then). */}
          {dragKey === null && <Dividers g={g} zones={shown} onResize={resizeTracks} onReset={resetTracks} />}
        </div>
      </main>
      <Suspense fallback={null}>{/* each overlay loads its code on first use (overlays.ts); nothing to show meanwhile */}
      {layoutModal?.kind === "gallery" && (
        <Gallery layouts={galleryOrder(prefs.custom)} active={activeLayout.id} swapOut={prefs.swapOut} fill={prefs.fill} onUse={pickLayout}
          onEdit={editLayout} onNew={() => editLayout(null)} onDelete={deleteLayout}
          onSwapOut={(swapOut) => setPrefs((s) => ({ ...s, swapOut }))}
          onFill={(fill) => { if (fill !== prefsRef.current.fill) move(() => setPrefs((s) => ({ ...s, fill }))); }} onClose={closeLayoutModal} />
      )}
      {layoutModal?.kind === "editor" && (
        <Editor key={layoutModal.draft.id} initial={layoutModal.draft} onSave={saveLayout}
          onCancel={() => setLayoutModal({ kind: "gallery" })} onClose={closeLayoutModal} />
      )}
      {catchUp && (
        <CatchUp sessions={catchUpSessions} summaries={summaries} statuses={statuses} lookedAt={lookedAt} cache={historyCache}
          expandSid={catchUp.expand} onOpen={openFromCatchUp} onPopOut={popOutFromCatchUp} onOpenAtQuestion={onOpenAtQuestion}
          loadOutside={loadOutside} outsideInfo={outsideInfo} onBring={openConversation} onClose={() => closeCatchUp(true)} />
      )}
      {settingsOpen && <SettingsPage focus={settingsOpen.focus} initial={settingsOpen.initial} newSnippet={settingsOpen.newSnippet} onClose={() => closeSettings(true)} />}
      {pickerOpen && <FolderPicker api={window.pywebview?.api} onPick={(f) => openSession(f, true)} onClose={() => closePicker(true)}
        conversations={loadConversations} onResume={openConversation} onGoTo={goToSession} />}
      </Suspense>
      {agentsAt && (
        <AgentList anchor={agentsAt} title={listTitle(null)} rows={agentRows} sessions={agentSessions} onClose={closeAgents}
          onRow={(sid) => { const k = agentSessions[sid]?.key; if (k !== undefined) openFromCatchUp(k); }} />
      )}
      <Toast />
      {needClaude && <ClaudeNeeded api={window.pywebview?.api} onFound={() => setNeedClaude(false)} />}
      {note && <RestoreNote text={note.text} askAgain={note.askAgain} onClose={closeNote}
        onAskAgain={() => { remembered.current = "ask"; window.pywebview?.api?.set_close_prefs?.("ask")?.catch(() => {}); }} />}
      {closing && <CloseDialog sessions={tiles.length} defaultChoice={closing.defaultChoice} onConfirm={confirmClose} onCancel={cancelClose}
        working={workingOf(tiles.map((t) => ({ key: t.key, name: t.name, color: tileColor(t.cwd, projects) })), sidByKey.current, statuses, summaries)} />}
    </div>
  );
}
