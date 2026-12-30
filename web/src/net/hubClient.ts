// Talks to the Python hub over one WebSocket. Message shapes mirror gyrus/server/protocol.py.

export interface SocketLike {
  readyState: number;
  onopen: (() => void) | null;
  onmessage: ((ev: { data: string }) => void) | null;
  onclose: (() => void) | null;
  send(data: string): void;
  close(): void;
}

export type SessionState = "starting" | "working" | "your_turn" | "permission" | "idle";
export type SessionStatus = { state: SessionState; since: number; message: string; ended: boolean };

export type LimitWindow = { pct: number; resets_at: number | null } | null;
export type Limits = { five_hour: LimitWindow; seven_day: LimitWindow; at: number | null };
export type SessionStats = {
  model_id: string | null; model_name: string | null; effort: string | null; tokens_in: number | null; tokens_out: number | null;
  context_pct: number | null; cost_usd: number | null; share_5h: number | null;
};
export type ControlKind = "model" | "effort" | "remote" | "verbose" | "cancel" | "autoresume";
/** Why a change is pending: Claude is busy, or the user has unsent text in the prompt. */
export type Waiting = "busy" | "draft" | null;
/** restarting: the hub is relaunching the session for a Verbose change (--verbose is a launch flag). */
export type SessionControls = {
  pending: Partial<Record<ControlKind, string>>; waiting: Waiting; restarting: boolean; remote: boolean; verbose: boolean;
} & Partial<ResumeState>;
/** Why Gyrus didn't resume a session after a usage limit: text in the prompt, Claude busy, the limit hit again for a
 * reset already used, or no reset time known. */
export type ResumeNote = "draft" | "busy" | "again" | "unknown";
/** Auto-resume (v1.0.43): the switch, and the wait for the usage limit to reset (Unix s; by Claude Code or Gyrus). */
export type ResumeState = { autoResume: boolean; resumeAt: number | null; resumeBy: "claude" | "gyrus" | null; resumeNote: ResumeNote | null };

/** Something a tile should tell the user: a control that failed, or Claude waiting on them in the terminal. */
export type Notice = { kind: "error" | "attention"; message: string };

export type Exchange = { question: string; answer: string; tools: number; at: number; last: string };

/** One session's latest question/answer. question/answer/at are null before any exchange; answer is "" while the latest question is unanswered. activity is Unix seconds. */
export type Summary = { sid: string; question: string | null; answer: string | null; at: number | null; count: number; activity: number };

/** One earlier conversation in a folder, newest first. tag: in a tile here (with its sid), probably running elsewhere, or neither. */
export type ConversationRow = {
  id: string; first: string; last: string; at: number | null; mtime: number; count: number; questions: string[];
  tag: "open" | "outside" | null; sid?: string;
};
/** A conversation that changed lately and isn't Gyrus's own. */
export type OutsideRow = { id: string; cwd: string; at: number | null; question: string | null; answer: string | null };
/** What the restore file needs from the UI for one tile. */
export type SnapshotSession = { sid: string; name: string; slot: number | null; minimized: boolean; pinned: boolean };
/** One record of the restore file (gyrus/sessions.py valid_session). */
export type SavedRecord = {
  cwd: string; name: string; claudeId: string | null; model: string | null; effort: string | null; verbose: boolean;
  slot: number | null; minimized: boolean; pinned: boolean;
  asleep?: boolean; sleptAt?: number | null; // a sleeping tab (v1.0.37): kept asleep, never spawned by the restore; Unix ms
  autoResume?: boolean; // v1.0.43: false = Auto-resume off (on is the default, left out)
};
/** What the hub hands back when a tab sleeps: enough to resume it. */
export type SleepRecord = { cwd: string; claudeId: string | null; model: string | null; effort: string | null; verbose: boolean; autoResume?: boolean };
/** A tile with a live session, or one that couldn't reopen (kept in the file as its record). */
export type SnapshotItem = SnapshotSession | { saved: SavedRecord };
/** Resume a Claude conversation by id, with the settings the session had. */
export type ResumeSpec = { id: string; model?: string; effort?: string; verbose?: boolean; autoResume?: boolean };
/** A running agent, background command or workflow in a session (gyrus/agents.py). started is Unix seconds;
 * now is what it's doing ("Reading x.py", or the command's last output line). */
export type AgentRow = { id: string; kind: "agent" | "command" | "workflow"; task: string; type: string; started: number; now: string };
/** Why a spawn failed: the folder is gone, the conversation can't be found, or Claude didn't start. */
export type SpawnFailReason = "folder" | "conversation" | "start" | "claude";

export class SpawnError extends Error {
  reason: SpawnFailReason;
  constructor(reason: SpawnFailReason, message: string) {
    super(message);
    this.reason = reason;
    this.name = "SpawnError";
  }
}

type ServerMsg =
  | { t: "conversation"; sid: string; exchanges: Exchange[] }
  | { t: "conversation_changed"; sid: string }
  | { t: "summaries"; items: Summary[] }
  | ({ t: "summary" } & Summary)
  | { t: "history"; sid: string; exchanges: Exchange[] }
  | { t: "spawned"; sid: string; req: string }
  | { t: "spawn_failed"; req: string; reason?: SpawnFailReason; message: string }
  | { t: "saved"; req: string; ok: boolean }
  | { t: "slept"; req: string; record: SleepRecord | null }
  | { t: "ids"; sid: string; claudeId: string }
  | { t: "open_folder"; cwd?: string | null }
  | { t: "conversations"; req: string; items: ConversationRow[] }
  | { t: "outside"; req: string; items: OutsideRow[] }
  | { t: "status"; sid: string; state: SessionState; since: number; message: string; ended: boolean }
  | { t: "limits"; five_hour: LimitWindow; seven_day: LimitWindow; at: number | null }
  | ({ t: "stats"; sid: string } & SessionStats)
  | { t: "controls"; sid: string; pending: SessionControls["pending"]; waiting?: string | null; restarting?: boolean; remote: boolean; verbose: boolean;
      autoResume?: boolean; resumeAt?: unknown; resumeBy?: unknown; resumeNote?: unknown }
  | { t: "restarted"; sid: string }
  | { t: "output"; sid: string; data: string }
  | { t: "exit"; sid: string; code: number | null }
  | { t: "reclaimed"; sids: string[] }
  | { t: "error"; sid: string | null; message: string; kind?: ControlKind }
  | { t: "attention"; sid: string; message: string }
  | { t: "agents"; sid: string; rows?: AgentRow[] };

const OPEN = 1;
const OUTSIDE_TIMEOUT_MS = 10_000;
const DISCONNECTED = "Disconnected from Gyrus";
const RECONNECT_DELAY_MS = 1000;
// Tries, one a second: under the hub's 60 s grace for an orphaned session. Counted in tries, not by the clock: a drop
// as the PC goes to sleep is retried on wake, and the hours asleep must not count (the hub doesn't count them either).
const RECONNECT_TRIES = 55;
type Waiter<T> = { resolve: (v: T) => void; reject: (e: Error) => void };

export class HubClient {
  private sock: SocketLike;
  private pending: string[] = [];
  private spawnWaiters = new Map<string, { resolve: (sid: string) => void; reject: (e: Error) => void }>();
  private nextReq = 0;
  private statusListeners = new Map<string, (s: SessionStatus) => void>();
  private lastStatus = new Map<string, SessionStatus>();
  private anyStatusListeners: Array<(sid: string, s: SessionStatus) => void> = [];
  private limitsListeners: Array<(l: Limits) => void> = [];
  private lastLimits: Limits | null = null;
  private statsListeners = new Map<string, (s: SessionStats) => void>();
  private lastStats = new Map<string, SessionStats>();
  private controlsListeners = new Map<string, (c: SessionControls) => void>();
  private lastControls = new Map<string, SessionControls>();
  private anyControlsListeners: Array<(sid: string, c: SessionControls) => void> = [];
  private disconnectListeners: Array<() => void> = [];
  private outputListeners = new Map<string, (data: string) => void>();
  private exitListeners = new Map<string, (code: number | null) => void>();
  private restartedListeners = new Map<string, () => void>();
  private convWaiters = new Map<string, Array<Waiter<Exchange[]>>>();
  private convChanged = new Map<string, Set<() => void>>();
  private noticeListeners = new Map<string, (n: Notice) => void>();
  private summariesWaiters: Array<Waiter<Summary[]>> = [];
  private historyWaiters = new Map<string, Array<Waiter<Exchange[]>>>();
  private summaryListeners: Array<(s: Summary) => void> = [];
  private idsListeners: Array<(sid: string, claudeId: string) => void> = [];
  private openFolderListeners: Array<(cwd: string | null) => void> = [];
  private agentsListeners: Array<(sid: string, rows: AgentRow[]) => void> = [];
  private reqWaiters = new Map<string, Waiter<never[]>>();
  private savedWaiters = new Map<string, (ok: boolean) => void>();
  private sleptWaiters = new Map<string, (r: SleepRecord | null) => void>();
  private lastIds = new Map<string, string>();
  private closed = false; // the socket is gone: nothing more will be answered

  private url: string;
  private factory: (url: string) => SocketLike;
  private live = new Set<string>(); // sessions the hub has started for this page and not reported exited
  private reconnecting: { tries: number; timer: ReturnType<typeof setTimeout> | null } | null = null;

  constructor(url: string, socketFactory: (url: string) => SocketLike = (u) => new WebSocket(u) as unknown as SocketLike) {
    this.url = url;
    this.factory = socketFactory;
    this.sock = this.attach(socketFactory(url));
  }

  private attach(sock: SocketLike, reclaim = false): SocketLike {
    sock.onopen = () => {
      if (reclaim) {
        this.reconnecting = null;
        sock.send(JSON.stringify({ t: "reclaim", sids: [...this.live] }));
      }
      for (const m of this.pending) sock.send(m);
      this.pending = [];
    };
    sock.onmessage = (ev) => this.dispatch(JSON.parse(ev.data) as ServerMsg);
    sock.onclose = () => {
      if (sock !== this.sock) return; // a replaced socket's late close
      // The hub keeps sessions for a minute after a drop (PC sleep, a stalled page): retry and reclaim them.
      if (this.live.size > 0 && this.tryReconnect()) return;
      this.fail();
    };
    return sock;
  }

  private tryReconnect(): boolean {
    const state = this.reconnecting ?? (this.reconnecting = { tries: 0, timer: null });
    if (++state.tries > RECONNECT_TRIES) return false;
    this.rejectAsks();
    state.timer = setTimeout(() => {
      state.timer = null;
      this.sock = this.attach(this.factory(this.url), true);
    }, RECONNECT_DELAY_MS);
    return true;
  }

  private rejectAsks(): void {
    // Nothing pending will be answered now: spawns fail (reason start), queries reject.
    const spawns = [...this.spawnWaiters.values()];
    this.spawnWaiters.clear();
    for (const w of spawns) w.reject(new SpawnError("start", DISCONNECTED));
    const asks: Array<Waiter<never>> = [...this.reqWaiters.values(), ...[...this.historyWaiters.values()].flat(), ...[...this.convWaiters.values()].flat(), ...this.summariesWaiters];
    this.reqWaiters.clear();
    this.historyWaiters.clear();
    this.convWaiters.clear();
    this.summariesWaiters = [];
    for (const w of asks) w.reject(new Error(DISCONNECTED));
    const saves = [...this.savedWaiters.values()];
    this.savedWaiters.clear();
    for (const done of saves) done(false);
    const sleeps = [...this.sleptWaiters.values()];
    this.sleptWaiters.clear();
    for (const done of sleeps) done(null);
  }

  private fail(): void {
    this.closed = true;
    this.reconnecting = null;
    this.rejectAsks();
    for (const cb of this.disconnectListeners) cb();
  }

  // resume "continue" starts Claude with --continue (most recent conversation in cwd); a ResumeSpec resumes that
  // conversation by id. autoResume (else the spec's): false turns Auto-resume off. Rejects with a SpawnError ({reason, message}).
  spawn(cwd: string, cols: number, rows: number, resume?: "continue" | ResumeSpec, autoResume?: boolean): Promise<string> {
    return new Promise((resolve, reject) => {
      if (this.closed) return reject(new SpawnError("start", DISCONNECTED));
      const req = `r${++this.nextReq}`;
      this.spawnWaiters.set(req, { resolve, reject });
      let extra: object = {};
      if (resume === "continue") extra = { resume };
      else if (resume) {
        const { id, model, effort, verbose } = resume;
        extra = { resume: id, ...(model ? { model } : {}), ...(effort ? { effort } : {}), ...(verbose !== undefined ? { verbose } : {}) };
      }
      const auto = autoResume ?? (typeof resume === "object" ? resume.autoResume : undefined);
      if (auto === false) extra = { ...extra, autoResume: false };
      this.post({ t: "spawn", cwd, cols, rows, req, ...extra });
    });
  }

  /**
   * What the restore file needs. While enabled is false the hub writes nothing. With `flush` (quitting) the hub writes
   * it now and the promise says whether it did; it resolves false, never hangs, once the socket is gone.
   */
  snapshot(enabled: boolean, sessions: SnapshotItem[], opts?: { flush: true }): Promise<boolean> {
    if (!opts?.flush) {
      this.post({ t: "snapshot", enabled, sessions });
      return Promise.resolve(true);
    }
    if (this.closed) return Promise.resolve(false);
    return new Promise((resolve) => {
      const req = `r${++this.nextReq}`;
      this.savedWaiters.set(req, resolve);
      this.post({ t: "snapshot", enabled, sessions, req, flush: true });
    });
  }

  /**
   * Put a session to sleep: the hub answers what resuming it needs, then ends it (its Claude and only its own
   * descendants). Resolves null when the hub doesn't know the sid or the socket is gone. The sid is forgotten here.
   */
  sleep(sid: string): Promise<SleepRecord | null> {
    this.forget(sid);
    if (this.closed) return Promise.resolve(null);
    return new Promise((resolve) => {
      const req = `r${++this.nextReq}`;
      this.sleptWaiters.set(req, resolve);
      this.post({ t: "sleep", sid, req });
    });
  }

  /** The folder's earlier conversations, newest first, tagged open or outside. */
  conversations(cwd: string): Promise<ConversationRow[]> {
    return this.ask<ConversationRow>({ t: "conversations", cwd });
  }

  /** Conversations that changed lately outside Gyrus. Rejects after 10 s, so a slow hub never holds a caller. */
  outside(): Promise<OutsideRow[]> {
    return this.ask<OutsideRow>({ t: "outside" }, OUTSIDE_TIMEOUT_MS);
  }

  /** A session's Claude id, whenever the hub learns it or it changes (e.g. /resume or /clear). */
  onIds(cb: (sid: string, claudeId: string) => void): () => void {
    this.idsListeners.push(cb);
    return () => {
      this.idsListeners = this.idsListeners.filter((x) => x !== cb);
    };
  }

  /** A second launch handed its folder over (null: nothing to open, just come to the front). */
  onOpenFolder(cb: (cwd: string | null) => void): () => void {
    this.openFolderListeners.push(cb);
    return () => {
      this.openFolderListeners = this.openFolderListeners.filter((x) => x !== cb);
    };
  }

  private ask<T>(msg: object, timeoutMs?: number): Promise<T[]> {
    return new Promise((resolve, reject) => {
      if (this.closed) return reject(new Error(DISCONNECTED));
      const req = `r${++this.nextReq}`;
      const timer = timeoutMs === undefined ? undefined : setTimeout(() => {
        this.reqWaiters.delete(req); // a late reply finds no waiter and is dropped
        reject(new Error("The hub didn't answer in time"));
      }, timeoutMs);
      this.reqWaiters.set(req, {
        resolve: (items) => { clearTimeout(timer); (resolve as (items: never[]) => void)(items); },
        reject: (e) => { clearTimeout(timer); reject(e); },
      });
      this.post({ ...msg, req });
    });
  }

  send(sid: string, data: string): void {
    this.post({ t: "input", sid, data });
  }

  resize(sid: string, cols: number, rows: number): void {
    this.post({ t: "resize", sid, cols, rows });
  }

  kill(sid: string): void {
    this.post({ t: "kill", sid });
  }

  // Tile closed or restarted: the hub kills the session if it is alive and frees everything it kept for the sid.
  release(sid: string): void {
    this.post({ t: "forget", sid });
    this.forget(sid);
  }

  // Tile closed: drop its listeners and cached status so nothing keeps firing into an unmounted component.
  forget(sid: string): void {
    this.live.delete(sid);
    this.statusListeners.delete(sid);
    this.lastStatus.delete(sid);
    this.outputListeners.delete(sid);
    this.statsListeners.delete(sid);
    this.lastStats.delete(sid);
    this.controlsListeners.delete(sid);
    this.lastControls.delete(sid);
    this.exitListeners.delete(sid);
    this.restartedListeners.delete(sid);
    this.failConversation(sid, "Session closed");
    this.convChanged.delete(sid);
    this.noticeListeners.delete(sid);
    this.historyWaiters.delete(sid);
    this.lastIds.delete(sid);
  }

  /** The session's Claude id as last reported (ids), if the hub has told us one. */
  claudeId(sid: string): string | undefined {
    return this.lastIds.get(sid);
  }

  /** Every session's summary, served from the hub's cache. */
  summaries(): Promise<Summary[]> {
    return new Promise((resolve, reject) => {
      if (this.closed) return reject(new Error(DISCONNECTED));
      this.summariesWaiters.push({ resolve, reject });
      this.post({ t: "summaries" });
    });
  }

  /** The latest 200 exchanges of a session, oldest first. */
  history(sid: string): Promise<Exchange[]> {
    return new Promise((resolve, reject) => {
      if (this.closed) return reject(new Error(DISCONNECTED));
      const list = this.historyWaiters.get(sid) ?? [];
      list.push({ resolve, reject });
      this.historyWaiters.set(sid, list);
      this.post({ t: "history", sid });
    });
  }

  /** Pushed on every transcript or status change of any session. */
  onSummary(cb: (s: Summary) => void): () => void {
    this.summaryListeners.push(cb);
    return () => {
      this.summaryListeners = this.summaryListeners.filter((x) => x !== cb);
    };
  }

  /** A session's whole conversation. Rejects if the hub reports an error for the session, the session is forgotten, or the socket closes: a caller never hangs. */
  conversation(sid: string): Promise<Exchange[]> {
    return new Promise((resolve, reject) => {
      if (this.closed) return reject(new Error(DISCONNECTED));
      const list = this.convWaiters.get(sid) ?? [];
      list.push({ resolve, reject });
      this.convWaiters.set(sid, list);
      this.post({ t: "conversation", sid });
    });
  }

  onConversationChanged(sid: string, cb: () => void): () => void {
    const set = this.convChanged.get(sid) ?? new Set();
    set.add(cb);
    this.convChanged.set(sid, set);
    return () => {
      set.delete(cb);
    };
  }

  focus(sid: string): void {
    this.post({ t: "focus", sid });
  }

  dismiss(sid: string): void {
    this.post({ t: "dismiss", sid });
  }

  // The hub sends status right after spawned, so a listener registered a moment later gets the latest value replayed.
  onStatus(sid: string, cb: (s: SessionStatus) => void): void {
    this.statusListeners.set(sid, cb);
    const last = this.lastStatus.get(sid);
    if (last) cb(last);
  }

  control(sid: string, kind: ControlKind, value: string | null): void {
    this.post({ t: "control", sid, kind, value });
  }

  // Limits are account-wide; the hub sends them after auth and on change, so a late subscriber gets the last one.
  onLimits(cb: (l: Limits) => void): () => void {
    this.limitsListeners.push(cb);
    if (this.lastLimits) cb(this.lastLimits);
    return () => {
      this.limitsListeners = this.limitsListeners.filter((x) => x !== cb);
    };
  }

  onStats(sid: string, cb: (s: SessionStats) => void): void {
    this.statsListeners.set(sid, cb);
    const last = this.lastStats.get(sid);
    if (last) cb(last);
  }

  onControls(sid: string, cb: (c: SessionControls) => void): void {
    this.controlsListeners.set(sid, cb);
    const last = this.lastControls.get(sid);
    if (last) cb(last);
  }

  // Every session's controls, replayed on subscribe (used for the top bar's "N remote" chip).
  onAnyControls(cb: (sid: string, c: SessionControls) => void): () => void {
    this.anyControlsListeners.push(cb);
    for (const [sid, c] of this.lastControls) cb(sid, c);
    return () => {
      this.anyControlsListeners = this.anyControlsListeners.filter((x) => x !== cb);
    };
  }

  onAnyStatus(cb: (sid: string, s: SessionStatus) => void): () => void {
    this.anyStatusListeners.push(cb);
    return () => {
      this.anyStatusListeners = this.anyStatusListeners.filter((x) => x !== cb);
    };
  }

  onDisconnect(cb: () => void): () => void {
    this.disconnectListeners.push(cb);
    return () => {
      this.disconnectListeners = this.disconnectListeners.filter((x) => x !== cb);
    };
  }

  // A model/remote control the hub couldn't finish, or Claude's own dialog waiting on the user.
  onNotice(sid: string, cb: (n: Notice) => void): void {
    this.noticeListeners.set(sid, cb);
  }

  onOutput(sid: string, cb: (data: string) => void): void {
    this.outputListeners.set(sid, cb);
  }

  onExit(sid: string, cb: (code: number | null) => void): void {
    this.exitListeners.set(sid, cb);
  }

  /** The hub relaunched the session in place (same sid): the terminal starts over. */
  onRestarted(sid: string, cb: () => void): void {
    this.restartedListeners.set(sid, cb);
  }

  /** A session's agent rows, whenever they change (an empty list once they all finish, or its Claude exits). */
  onAgents(cb: (sid: string, rows: AgentRow[]) => void): () => void {
    this.agentsListeners.push(cb);
    return () => {
      this.agentsListeners = this.agentsListeners.filter((x) => x !== cb);
    };
  }

  private failConversation(sid: string, message: string): void {
    const list = this.convWaiters.get(sid) ?? [];
    this.convWaiters.delete(sid);
    for (const w of list) w.reject(new Error(message));
  }

  private post(msg: object): void {
    const raw = JSON.stringify(msg);
    if (this.sock.readyState === OPEN) this.sock.send(raw);
    else this.pending.push(raw);
  }

  private dispatch(msg: ServerMsg): void {
    switch (msg.t) {
      case "conversation": {
        const list = this.convWaiters.get(msg.sid) ?? [];
        this.convWaiters.delete(msg.sid);
        for (const w of list) w.resolve(msg.exchanges);
        break;
      }
      case "summaries": {
        const list = this.summariesWaiters;
        this.summariesWaiters = [];
        for (const w of list) w.resolve(msg.items);
        break;
      }
      case "summary": {
        const { t: _t, ...sum } = msg;
        for (const cb of [...this.summaryListeners]) cb(sum);
        break;
      }
      case "history": {
        const list = this.historyWaiters.get(msg.sid) ?? [];
        this.historyWaiters.delete(msg.sid);
        for (const w of list) w.resolve(msg.exchanges);
        break;
      }
      case "conversation_changed":
        for (const cb of [...(this.convChanged.get(msg.sid) ?? [])]) cb();
        break;
      case "spawned": {
        const w = this.spawnWaiters.get(msg.req);
        this.spawnWaiters.delete(msg.req);
        if (w) this.live.add(msg.sid);
        w?.resolve(msg.sid);
        break;
      }
      case "spawn_failed": {
        const w = this.spawnWaiters.get(msg.req);
        this.spawnWaiters.delete(msg.req);
        w?.reject(new SpawnError(msg.reason ?? "start", msg.message));
        break;
      }
      case "saved": {
        const done = this.savedWaiters.get(msg.req);
        this.savedWaiters.delete(msg.req);
        done?.(msg.ok === true);
        break;
      }
      case "slept": {
        const done = this.sleptWaiters.get(msg.req);
        this.sleptWaiters.delete(msg.req);
        done?.(msg.record && typeof msg.record === "object" ? msg.record : null);
        break;
      }
      case "ids":
        this.lastIds.set(msg.sid, msg.claudeId);
        for (const cb of [...this.idsListeners]) cb(msg.sid, msg.claudeId);
        break;
      case "agents": {
        const rows = Array.isArray(msg.rows) ? msg.rows : [];
        for (const cb of [...this.agentsListeners]) cb(msg.sid, rows);
        break;
      }
      case "open_folder": {
        const cwd = typeof msg.cwd === "string" && msg.cwd ? msg.cwd : null;
        for (const cb of [...this.openFolderListeners]) cb(cwd);
        break;
      }
      case "conversations":
      case "outside": {
        const w = this.reqWaiters.get(msg.req);
        this.reqWaiters.delete(msg.req);
        w?.resolve(msg.items as never[]);
        break;
      }
      case "status": {
        const s: SessionStatus = { state: msg.state, since: msg.since, message: msg.message, ended: msg.ended };
        this.lastStatus.set(msg.sid, s);
        this.statusListeners.get(msg.sid)?.(s);
        for (const cb of this.anyStatusListeners) cb(msg.sid, s);
        break;
      }
      case "limits": {
        const l: Limits = { five_hour: msg.five_hour, seven_day: msg.seven_day, at: msg.at };
        this.lastLimits = l;
        for (const cb of [...this.limitsListeners]) cb(l);
        break;
      }
      case "stats": {
        const { t: _t, sid, ...stats } = msg;
        this.lastStats.set(sid, stats);
        this.statsListeners.get(sid)?.(stats);
        break;
      }
      case "controls": {
        const waiting: Waiting = msg.waiting === "busy" || msg.waiting === "draft" ? msg.waiting : null;
        const c: SessionControls = { pending: msg.pending ?? {}, waiting, restarting: !!msg.restarting, remote: !!msg.remote, verbose: !!msg.verbose,
          autoResume: msg.autoResume !== false,
          resumeAt: typeof msg.resumeAt === "number" && Number.isFinite(msg.resumeAt) ? msg.resumeAt : null,
          resumeBy: msg.resumeBy === "claude" || msg.resumeBy === "gyrus" ? msg.resumeBy : null,
          resumeNote: msg.resumeNote === "draft" || msg.resumeNote === "busy" || msg.resumeNote === "again" || msg.resumeNote === "unknown" ? msg.resumeNote : null };
        this.lastControls.set(msg.sid, c);
        this.controlsListeners.get(msg.sid)?.(c);
        for (const cb of [...this.anyControlsListeners]) cb(msg.sid, c);
        break;
      }
      case "output":
        this.outputListeners.get(msg.sid)?.(msg.data);
        break;
      case "restarted":
        this.restartedListeners.get(msg.sid)?.();
        break;
      case "reclaimed": {
        const got = new Set(msg.sids);
        for (const sid of [...this.live]) {
          if (got.has(sid)) continue;
          this.live.delete(sid); // gone from the hub (expired, or it restarted): the tile shows it ended
          this.exitListeners.get(sid)?.(null);
        }
        break;
      }
      case "exit":
        this.live.delete(msg.sid);
        this.exitListeners.get(msg.sid)?.(msg.code);
        break;
      case "attention":
        this.noticeListeners.get(msg.sid)?.({ kind: "attention", message: msg.message });
        break;
      case "error":
        if (msg.sid !== null && msg.kind) {
          this.noticeListeners.get(msg.sid)?.({ kind: "error", message: msg.message });
          break;
        }
        if (msg.sid !== null) this.failConversation(msg.sid, msg.message); // a conversation read that failed, or for a session the hub no longer has: its caller must not wait forever
        // The server forgets ended sessions, so focus/dismiss after exit is expected to fail.
        if (msg.message === "unknown session" && msg.sid !== null && this.lastStatus.get(msg.sid)?.ended) break;
        console.warn("hub error", msg.sid, msg.message);
        break;
    }
  }
}
