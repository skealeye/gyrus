"""Localhost WebSocket server that owns PTY sessions and streams them to the UI."""

import asyncio
import codecs
import logging
import secrets
import os
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from gyrus import autoresume as ar
from gyrus import status as st
from gyrus.agents import AgentTracker
from gyrus.claude_detect import ClaudeMissing
from gyrus.conversations import OUTSIDE_SECONDS, find_transcript, list_conversations, outside
from gyrus.controls import SLASH_STATES, ControlQueue, Draft, is_remote_command
from gyrus.menus import (EFFORT_ORDER, MODEL_LABELS, Picker, confirm_dialog, interrupted, model_confirmed,
                         panel_cursor_on_disconnect, panel_moves, picker_effort, picker_more_moves, picker_moves,
                         picker_on_more, picker_pos, prompt_text, read_picker, remote_marker, set_line)
from gyrus.projects import ProjectStore
from gyrus.screen import LazyScreen, Screen
from gyrus.transcript import conversation, history, summary
from gyrus.pty.session import PtySession
from gyrus.server.protocol import UNAUTHORIZED, decode, encode
from gyrus.sessions import RanLog, SessionStore, valid_session
from gyrus.spool import SpoolTailer
from gyrus.usage import Limits, LimitsStore, SessionStats, limits_from, merge_limits, session_stats

log = logging.getLogger(__name__)
PUMP_MAX_FAILURES = 20  # consecutive unexplained errors after which a session's output pump gives up (and reports exit)
FRAME_SECONDS = 0.016  # coalesce output into at most ~60 messages/s per session
SPOOL_POLL_SECONDS = 0.25
SLASH_GAP_SECONDS = 0.5  # minimum time from one slash command's Enter to the next command
# A slash command's Enter goes as its own write this long after the body: Claude Code takes one burst
# ending in Enter as a paste and doesn't submit it. Matches SUBMIT_DELAY_MS in web/src/tiles/compose.ts.
SUBMIT_DELAY_SECONDS = 0.04
FOCUS_REPORTS = ("\x1b[I", "\x1b[O")  # sent by the terminal on focus changes, not typed
SUBMIT_HOLD_SECONDS = 3.0  # how long a submitted prompt may wait for its UserPromptSubmit hook
# The model and remote controls drive Claude Code's own menus, reading them off the session's recent output.
FLOW_STEP_SECONDS = 3.0  # each step must be confirmed on screen within this, or the hub sends Esc and reports it
FLOW_POLL_SECONDS = 0.03
ARROW_GAP_SECONDS = 0.03  # arrow keys go one per write, spaced out
NAV_HOPS = 20  # picker moves re-read between hops (rows scrolled out of view): more than the list is long
RECENT_OUTPUT_CHARS = 256 * 1024  # per session; read only by those two flows
REMOTE_WATCH_SECONDS = 60.0  # after a /remote-control runs, its "active"/"disconnected" line sets the satellite
CONSENT_WATCH_SECONDS = 600.0  # ... longer while Claude's own dialog waits for the user
UP, DOWN, ESC = "\x1b[A", "\x1b[B", "\x1b"
RIGHT, LEFT = "\x1b[C", "\x1b[D"  # move the picker's effort setting
KILL_WAIT_SECONDS = 5.0  # a verbose restart waits this long for the old process to go
# Whether the user has unsent text is read off the prompt box on screen; the keystrokes are only the fallback
# (they can't see Backspace, Esc Esc, history recall or keys typed into Claude's dialogs).
DRAFT_SETTLE_SECONDS = 0.4  # an empty box counts only once the user's last key is this old (Claude has echoed it)
DRAFT_RECHECK_SECONDS = 0.5  # while a change waits on unsent text, look at the box again this often
INTERRUPT_WATCH_SECONDS = 10.0  # after Esc or Ctrl+C on a running turn, how long to look for "Interrupted"
# /resume and /clear end one conversation (SessionEnd) and start another (SessionStart) in the same process,
# ~0.3-1 s apart. Controls are held in between, at most this long (a late SessionEnd from a killed process
# must not hold them for good).
SWITCH_HOLD_SECONDS = 5.0
SUMMARY_DEBOUNCE_SECONDS = 0.25  # a session's summary is re-read at most this soon after its transcript changes
# Claude can write a turn's final text to the transcript after its Stop hook (and so after the first read):
# one more read this long after each Stop catches it, so an idle session's summary shows its last answer.
SUMMARY_LATE_SECONDS = 1.5
EMPTY_SUMMARY = {"question": None, "answer": None, "at": None, "count": 0}  # no transcript (or no question) yet
SAVE_DEBOUNCE_SECONDS = 0.3  # changes this close together share one write of the restore file
# Agents: listed rows refresh this often; a Working session's transcript is scanned every 2nd tick (and once on Stop).
AGENT_POLL_SECONDS = 1.0
# Auto-resume (v1.0.43). What Gyrus types at the reset when Claude Code's own continue gave up.
RESUME_TEXT = "resume"
# Claude Code's own wait not over this long after the reset (no notice came: its continue is off in the user's own
# settings, or an older Claude Code): Gyrus resumes it instead.
BACKSTOP_SECONDS = 300.0
ESC_WATCH_SECONDS = 20.0  # switch off: how long after a limit stop to look for Claude Code's wait line (at least)


def _open_picker(lines: list[str]) -> Picker | None:
    """The /model picker once it is drawn whole with its cursor (on a model row or on "More models")."""
    p = read_picker(lines)
    return p if p is not None and (p.cursor is not None or p.on_more) else None


class Watch:
    """A screen replayed from one session's output since a point in time."""

    def __init__(self, hub: "Hub", sid: str, seconds: float = 0.0):
        cols, rows = hub._size.get(sid, (120, 32))
        self.screen = Screen(cols, rows)
        self.pos = hub._recent_end.get(sid, 0)
        self.deadline = time.monotonic() + seconds
        self._hub, self._sid = hub, sid

    def lines(self) -> list[str]:
        text, self.pos = self._hub._recent_since(self._sid, self.pos)
        if text:
            self.screen.feed(text)
        return self.screen.lines()


ORPHAN_GRACE_SECONDS = 60.0  # of awake time: see awake_seconds
HELD_OUTPUT_CHARS = 1024 * 1024  # output kept per orphaned session, newest wins


def awake_seconds() -> float:
    """Seconds the PC has been awake: time asleep or hibernating is not counted. time.monotonic (and so asyncio's
    timers) counts it on Windows, where it is QueryPerformanceCounter: after a night asleep a 60 s timer set just
    before sleep fires the instant the PC wakes. QueryUnbiasedInterruptTime leaves sleep out."""
    if os.name == "nt":
        import ctypes
        t = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t)):
            return t.value / 10_000_000
    return time.monotonic()


class Hub:
    def __init__(self, argv_factory: Callable[..., list[str]], token: str, env: dict | None = None,
                 spool: Path | None = None, on_spawn: Callable[[str], None] | None = None,
                 limits: LimitsStore | None = None, projects: ProjectStore | None = None,
                 sessions: SessionStore | None = None, ran: RanLog | None = None, claude_root: Path | None = None,
                 on_front: Callable[[], None] | None = None, agent_poll: float = AGENT_POLL_SECONDS,
                 on_forget: Callable[[str], None] | None = None, awake_clock: Callable[[], float] = awake_seconds):
        self.argv_factory = argv_factory
        self._awake = awake_clock
        self.token = token
        self.env = env
        self.sessions: dict[str, PtySession] = {}
        self._pumps: dict[str, asyncio.Task] = {}
        self._owners: dict[str, ServerConnection] = {}
        # Sessions whose connection dropped (PC sleep, a page reload): kept for ORPHAN_GRACE_SECONDS of awake time
        # so a reconnecting page can reclaim them. Output meanwhile is held in _held, capped.
        self._orphans: dict[str, asyncio.TimerHandle] = {}
        self._orphan_deadline: dict[str, float] = {}  # on the awake clock
        self._held: dict[str, list[str]] = {}
        self._reclaimers: set[ServerConnection] = set()
        self.statuses: dict[str, st.Status] = {}
        self._transcripts: dict[str, Path] = {}
        self.stats: dict[str, SessionStats] = {}
        self._projects = projects
        self._queues: dict[str, ControlQueue] = {}
        self._drafts: dict[str, Draft] = {}
        self._remote: dict[str, bool] = {}
        self._verbose: dict[str, bool] = {}
        self._cwds: dict[str, str] = {}
        self._ctl_sent: dict[str, dict] = {}
        self._last_slash: dict[str, float] = {}
        self._submit_at: dict[str, float] = {}
        self._submitting: dict[str, dict] = {}  # a slash command whose body is written, Enter not yet
        self._flows: dict[str, dict] = {}  # a model/remote command whose menu the hub is driving
        self._recent: dict[str, str] = {}  # the last RECENT_OUTPUT_CHARS of output
        self._recent_end: dict[str, int] = {}  # characters of output so far
        self._size: dict[str, tuple[int, int]] = {}
        self._remote_watch: dict[str, Watch] = {}
        self._screens: dict[str, LazyScreen] = {}  # each session's screen, replayed lazily when read, for its prompt box
        self._last_key: dict[str, float] = {}  # when the user last sent input (monotonic)
        self._interrupt_watch: dict[str, Watch] = {}
        self._held_logged: dict[str, str] = {}  # the last hold reason logged per session, so a hold logs once
        self._waiting: dict[str, str | None] = {}  # why a change is pending: "busy" (Claude) or "draft" (unsent text)
        self._claude_ids: dict[str, str] = {}  # Claude's own session id, from hooks and the status line (for --resume)
        self._switching: dict[str, float] = {}  # SessionEnd seen, SessionStart not yet: hold controls until (monotonic)
        self._others_worked: dict[str, bool] = {}  # another session worked since this one's last status record
        self._refresh: dict[str, asyncio.TimerHandle] = {}
        # Catch up: each session's summary of its latest exchange, kept current so opening Catch up reads nothing
        self._summaries: dict[str, dict] = {}
        self._activity: dict[str, float] = {}  # last transcript change or status change (Unix seconds)
        self._summary_timers: dict[str, asyncio.TimerHandle] = {}
        self._summary_late: dict[str, asyncio.TimerHandle] = {}  # the extra read after a Stop
        self._summary_gen: dict[str, int] = {}  # only the newest read of a session's summary is kept
        self._tasks: set[asyncio.Task] = set()
        # Transcript reads for history/conversation, one at a time per (kind, sid): replies carry no request id, so
        # they must go out in request order. Other sessions and the message loop don't wait on them.
        self._read_locks: dict[tuple[str, str], asyncio.Lock] = {}
        self._limits_store = limits
        self._limits: Limits | None = None
        self._conns: set[ServerConnection] = set()
        self._on_front = on_front  # a second launch asks this copy to come to the front
        self._spool = spool
        self._on_spawn = on_spawn
        self._on_forget = on_forget  # a sid is gone for good (its per-session files can go)
        self._spool_task: asyncio.Task | None = None
        self._server = None
        # Restore file: the UI's latest snapshot (names and places) merged with what the hub knows of each sid.
        # Nothing is written until a snapshot says enabled (the UI has read last time's file by then).
        self._session_store = sessions
        self._ran = ran  # every Claude id Gyrus has run, so its own conversations never count as outside
        self._claude_root = claude_root if claude_root is not None else Path.home() / ".claude" / "projects"
        self._snapshot: dict | None = None
        self._snapshot_ws: ServerConnection | None = None
        self._save_timer: asyncio.TimerHandle | None = None
        self._save_lock = asyncio.Lock()
        self._saved: list[dict] | None = None  # the last list written (a failed write leaves it, so the next change retries)
        self._launch: dict[str, dict] = {}  # model/effort a session was launched with, until its status line says
        # Agents: one tracker for every tile. Its file reads run on a thread, one at a time (the lock).
        self._agents = AgentTracker()
        self._agent_poll = agent_poll
        self._agent_lock = asyncio.Lock()
        self._agent_task: asyncio.Task | None = None
        # Auto-resume after a usage limit (v1.0.43), per session
        self._auto: dict[str, bool] = {}  # the Auto-resume switch
        self._cc_auto: dict[str, bool] = {}  # Claude Code's own automatic continue was on at launch (read only then)
        self._limited: dict[str, float | None] = {}  # a usage limit ended the last turn: its reset (Unix s) if known
        self._resume: dict[str, dict] = {}  # the wait the tile shows: {"at": Unix s or None, "by": "claude"|"gyrus"}
        self._resume_note: dict[str, str] = {}  # why Gyrus didn't resume: "draft", "busy", "again", "unknown"
        self._resume_timer: dict[str, asyncio.TimerHandle] = {}
        self._resume_reset: dict[str, float | None] = {}  # the reset a scheduled Gyrus resume is for
        self._resumed_for: dict[str, float | None] = {}  # the reset Gyrus last typed "resume" for
        self._esc_until: dict[str, float] = {}  # switch off: Esc cancels Claude Code's wait once drawn (monotonic)

    async def serve(self, host: str = "127.0.0.1", port: int = 0) -> int:
        # Loopback only, so no compression (it costs CPU on every terminal frame and saves nothing) and no
        # keepalive pings: a ping timeout (PC sleep, a stalled WebView) would close the socket, and _handle's
        # finally then kills every session. A dead peer is noticed when its socket closes.
        self._server = await serve(self._handle, host, port, max_size=None, ping_interval=None, compression=None)
        if self._spool is not None:
            self._spool_task = asyncio.create_task(self._poll_spool(SpoolTailer(self._spool, from_end=True)))
        self._agent_task = asyncio.create_task(self._poll_agents())
        return self._server.sockets[0].getsockname()[1]

    async def close(self) -> None:
        await self._save_now()
        if self._spool_task is not None:
            self._spool_task.cancel()
            self._spool_task = None
        if self._agent_task is not None:
            self._agent_task.cancel()
            self._agent_task = None
        for timers in (self._summary_timers, self._summary_late):
            for handle in timers.values():
                handle.cancel()
            timers.clear()
        for task in self._pumps.values():
            task.cancel()
        for task in list(self._tasks):
            task.cancel()
        for s in self.sessions.values():
            s.kill()
        self.sessions.clear()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(self, ws: ServerConnection) -> None:
        query = parse_qs(urlparse(ws.request.path).query)
        if not secrets.compare_digest(query.get("token", [""])[0], self.token):
            await ws.close(UNAUTHORIZED, "bad token")
            return
        self._conns.add(ws)
        try:
            lim = self._current_limits()
            if lim is not None:
                await ws.send(encode("limits", **asdict(lim)))
            async for raw in ws:
                try:
                    msg = decode(raw)
                    await self._dispatch(ws, msg)
                except Exception as e:  # one bad message must not kill the connection
                    await ws.send(encode("error", sid=None, message=str(e)))
        finally:
            self._conns.discard(ws)
            if self._snapshot_ws is ws:
                # A change still waiting goes out now; after that the snapshot is gone, so ending the sessions
                # below never writes them out of the file (a reload restores them from it).
                await self._save_now()
                self._snapshot, self._snapshot_ws = None, None
            self._reclaimers.discard(ws)
            # Nobody can see these sessions now. Keep them for a grace period: a reconnecting page reclaims
            # them; a reloaded page (which doesn't) ends them, as does the timer.
            log.info("connection closed (code %s, reason %r)", getattr(ws, "close_code", None), getattr(ws, "close_reason", None))
            for sid in [sid for sid, owner in self._owners.items() if owner is ws]:
                self._orphan(sid)

    def _orphan(self, sid: str) -> None:
        if sid in self._orphans:
            return
        self._orphan_deadline[sid] = self._awake() + ORPHAN_GRACE_SECONDS
        self._orphans[sid] = asyncio.get_running_loop().call_later(ORPHAN_GRACE_SECONDS, self._expire, sid)
        self._held.setdefault(sid, [])

    def _expire(self, sid: str) -> None:
        # The loop's timer counts time asleep; the grace doesn't. Woken early by that: wait out the awake remainder.
        left = self._orphan_deadline.get(sid, 0.0) - self._awake()
        if left > 0 and sid in self._orphans:
            self._orphans[sid] = asyncio.get_running_loop().call_later(left, self._expire, sid)
            return
        log.info("session %s ended: its page didn't reclaim it within %.0f s", sid, ORPHAN_GRACE_SECONDS)
        self._orphans.pop(sid, None)
        self._orphan_deadline.pop(sid, None)
        self._held.pop(sid, None)
        self._end(sid)

    def _end_orphans(self) -> None:
        for sid in list(self._orphans):
            handle = self._orphans.pop(sid)
            handle.cancel()
            self._orphan_deadline.pop(sid, None)
            log.info("session %s ended: a fresh page connected instead of reclaiming it", sid)
            self._held.pop(sid, None)
            self._end(sid)

    async def _reclaim(self, ws: ServerConnection, sids: list) -> None:
        self._reclaimers.add(ws)
        got = []
        for sid in sids:
            handle = self._orphans.pop(sid, None) if isinstance(sid, str) else None
            if handle is None or sid not in self.sessions:
                continue
            handle.cancel()
            self._orphan_deadline.pop(sid, None)
            self._owners[sid] = ws
            self._ctl_sent.pop(sid, None)
            got.append(sid)
        log.info("reclaim: asked for %s, got %s", sids, got)
        await ws.send(encode("reclaimed", sids=got))
        for sid in got:
            for chunk in self._held.pop(sid, []):
                await ws.send(encode("output", sid=sid, data=chunk))
            await self._send_status(sid)
            await self._send_controls(sid, force=True)

    def _end(self, sid: str) -> None:
        handle = self._orphans.pop(sid, None)
        if handle is not None:
            handle.cancel()
        self._orphan_deadline.pop(sid, None)
        self._held.pop(sid, None)
        task = self._pumps.pop(sid, None)
        if task is not None:
            task.cancel()
        session = self.sessions.pop(sid, None)
        if session is not None:
            session.kill()
        self._owners.pop(sid, None)
        self.statuses.pop(sid, None)
        self.stats.pop(sid, None)
        self._transcripts.pop(sid, None)
        for d in (self._summaries, self._activity, self._summary_gen):
            d.pop(sid, None)
        for kind in ("history", "conversation"):
            self._read_locks.pop((kind, sid), None)
        for timers in (self._summary_timers, self._summary_late):
            handle = timers.pop(sid, None)
            if handle is not None:
                handle.cancel()
        self._discard_controls(sid)
        if self._on_forget is not None:
            try:
                asyncio.get_running_loop().run_in_executor(None, self._forget_files, sid)  # file work: off the loop
            except RuntimeError:  # no loop running
                self._forget_files(sid)

    def _forget_files(self, sid: str) -> None:
        try:
            self._on_forget(sid)
        except Exception:  # noqa: BLE001 - leftover files are pruned at the next start
            log.exception("could not clean up after session %s", sid)

    def _discard_controls(self, sid: str) -> None:
        for d in (self._queues, self._drafts, self._remote, self._verbose, self._cwds, self._ctl_sent,
                  self._last_slash, self._submit_at, self._submitting, self._flows, self._recent, self._recent_end,
                  self._size, self._remote_watch, self._others_worked, self._screens, self._last_key,
                  self._interrupt_watch, self._waiting, self._held_logged, self._claude_ids, self._switching, self._launch,
                  self._auto, self._cc_auto, self._limited, self._resumed_for):
            d.pop(sid, None)
        self._cancel_resume(sid)
        self._agents.forget(sid)
        handle = self._refresh.pop(sid, None)
        if handle is not None:
            handle.cancel()

    def _schedule_flush(self, sid: str, delay: float) -> None:
        handle = self._refresh.pop(sid, None)
        if handle is not None:
            handle.cancel()
        loop = asyncio.get_running_loop()

        def fire():
            self._refresh.pop(sid, None)
            task = loop.create_task(self._flush(sid))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        self._refresh[sid] = loop.call_later(max(delay, 0.01), fire)

    def _controls_state(self, sid: str) -> dict:
        pending = self._queues[sid].pending()
        for sub in (self._submitting.get(sid), self._flows.get(sid)):
            if sub is not None and sub["kind"] not in pending:  # still pending until Claude confirms it
                pending = {sub["kind"]: sub["value"], **pending}
        waiting = (self._waiting.get(sid) or "busy") if pending else None
        flow = self._flows.get(sid)
        restarting = flow is not None and flow["kind"] == "verbose"
        wait = self._resume.get(sid)
        return {"pending": pending, "waiting": waiting, "restarting": restarting, "remote": self._remote[sid],
                "verbose": self._verbose[sid], "autoResume": self._auto.get(sid, True),
                "resumeAt": wait["at"] if wait else None, "resumeBy": wait["by"] if wait else None,
                "resumeNote": self._resume_note.get(sid)}

    async def _send_controls(self, sid: str, force: bool = False) -> None:
        ws = self._owners.get(sid)
        if ws is None or sid not in self._queues:
            return
        state = self._controls_state(sid)
        if not force and self._ctl_sent.get(sid) == state:
            return
        self._ctl_sent[sid] = state
        try:
            await ws.send(encode("controls", sid=sid, **state))
        except Exception:  # connection already gone; _handle's cleanup ends the session
            pass

    def _write(self, sid: str, data: str) -> None:
        """Every write to a pty goes through here. (Ctrl+O typed in the terminal is a plain key: Verbose is a
        launch flag now, so nothing is tracked from keys. Remote follows Claude's own confirmation lines.)"""
        self.sessions[sid].write(data)

    # ---- recent output, and the remote state read from it ----

    def _on_output(self, sid: str, text: str) -> None:
        if sid not in self._recent_end:
            return
        buf = self._recent.get(sid, "") + text
        self._recent[sid] = buf[-RECENT_OUTPUT_CHARS:]
        self._recent_end[sid] += len(text)
        screen = self._screens.get(sid)
        if screen is not None:
            screen.feed(text)
        self._check_remote(sid)
        self._check_interrupt(sid)
        self._check_esc(sid)

    def _recent_since(self, sid: str, pos: int) -> tuple[str, int]:
        """Output after position pos (as much of it as is still kept), and the new end position."""
        buf, end = self._recent.get(sid, ""), self._recent_end.get(sid, 0)
        start = end - len(buf)
        return buf[max(pos, start) - start:], end

    def _arm_remote(self, sid: str, seconds: float = REMOTE_WATCH_SECONDS) -> None:
        """A /remote-control is about to run: its confirmation line, once it appears, sets the satellite."""
        self._remote_watch[sid] = Watch(self, sid, seconds)

    def _check_remote(self, sid: str) -> None:
        w = self._remote_watch.get(sid)
        if w is None or sid not in self._remote:
            return
        now = time.monotonic()
        if now > w.deadline:
            self._remote_watch.pop(sid, None)
            return
        # The lowest sign on screen is the newest; one that matches the tracked state is an old line redrawn.
        m = remote_marker(w.lines())
        if m in ("consent", "panel"):
            w.deadline = max(w.deadline, now + CONSENT_WATCH_SECONDS)  # Claude is waiting on the user
        elif m in ("on", "off") and (m == "on") != self._remote[sid]:
            self._remote_watch.pop(sid, None)
            self._remote[sid] = m == "on"
            self._spawn_task(self._remote_changed(sid))

    def _arm_interrupt(self, sid: str) -> None:
        """Esc or Ctrl+C is about to reach a running turn. Claude Code fires no Stop hook when a turn is
        interrupted, so its "Interrupted" line, once drawn, ends the turn instead."""
        status = self.statuses.get(sid)
        if status is not None and status.state in ("working", "permission"):
            self._interrupt_watch[sid] = Watch(self, sid, INTERRUPT_WATCH_SECONDS)

    def _check_interrupt(self, sid: str) -> None:
        w = self._interrupt_watch.get(sid)
        if w is None:
            return
        if time.monotonic() > w.deadline:
            self._interrupt_watch.pop(sid, None)
        elif interrupted(w.lines()) or self._prompt_restored(sid):
            self._interrupt_watch.pop(sid, None)
            if sid in self.statuses:
                self._spawn_task(self._apply(sid, st.on_interrupt))

    def _prompt_restored(self, sid: str) -> bool:
        """Ctrl+C before any reply undoes the turn without an "Interrupted" line: the prompt goes back in the box."""
        draft, screen = self._drafts.get(sid), self._screens.get(sid)
        last = draft.last_line.strip() if draft is not None else ""
        return bool(last) and screen is not None and prompt_text(screen.lines(dim=False)) == last

    def _draft_empty(self, sid: str, now: float) -> bool:
        """Whether the prompt is free for a slash command. The prompt box on screen wins over the keystroke
        guess: text in it holds commands back, and an empty box clears a draft the keys can't see erased
        (once the user's last key has had time to show up)."""
        draft = self._drafts[sid]
        screen = self._screens.get(sid)
        text = prompt_text(screen.lines(dim=False)) if screen is not None else None
        if text:
            draft.empty = False
        elif text == "" and not draft.empty and now - self._last_key.get(sid, 0.0) >= DRAFT_SETTLE_SECONDS:
            draft.clear()
        return draft.empty

    async def _remote_changed(self, sid: str) -> None:
        await self._save_remote_default(sid)
        await self._send_controls(sid)

    async def _save_remote_default(self, sid: str) -> None:
        if self._projects is None or sid not in self._remote:
            return
        try:
            await asyncio.to_thread(self._projects.set_remote, self._cwds[sid], self._remote[sid])
        except OSError:
            pass  # the default isn't saved this time; the session's state is still right

    def _spawn_task(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---- auto-resume after a usage limit (v1.0.43) ----
    # Claude Code waits out the limit and continues by itself (its "automatic continue"); the tile shows that wait.
    # When it gives up (stale: the PC slept through the reset; disabled: the reset is over 24 h away, or the continued
    # task hit the limit again) and the switch is on, Gyrus types "resume" at the reset it knows, only into an idle
    # session with an empty prompt. Off: the settings file turns Claude Code's continue off at launch; a session
    # switched off while running gets Esc once the wait is drawn (Claude Code reads that setting only at launch).

    def _cancel_resume(self, sid: str, note: str | None = None) -> None:
        """Drop the wait, Gyrus's timer and the Esc watch; note: why Gyrus didn't resume (else any old note goes)."""
        handle = self._resume_timer.pop(sid, None)
        if handle is not None:
            handle.cancel()
        self._resume.pop(sid, None)
        self._resume_reset.pop(sid, None)
        self._esc_until.pop(sid, None)
        if note is None:
            self._resume_note.pop(sid, None)
        else:
            self._resume_note[sid] = note

    def _reset_for(self, sid: str) -> float | None:
        reset = ar.reset_at(self._current_limits(), time.time())
        return reset if reset is not None else self._limited.get(sid)

    def _schedule_resume(self, sid: str, reset: float | None) -> None:
        """Gyrus types "resume" at the grace after reset (or after now, when it has passed)."""
        if reset is not None and sid in self._resumed_for and self._resumed_for[sid] == reset:
            # Resumed for this reset already and the task hit the limit again: the next reset isn't known yet.
            self._cancel_resume(sid, note="again")
            return
        at = ar.fallback_at(reset, time.time())
        if at is None:
            self._cancel_resume(sid, note="unknown")
            return
        self._cancel_resume(sid)
        self._resume[sid] = {"at": at, "by": "gyrus"}
        self._resume_reset[sid] = reset
        self._resume_timer[sid] = asyncio.get_running_loop().call_later(max(0.0, at - time.time()), self._resume_due, sid)
        log.info("session %s: Gyrus resumes it at %s", sid, time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at)))

    def _resume_due(self, sid: str) -> None:
        self._resume_timer.pop(sid, None)
        wait = self._resume.get(sid)
        if wait is None or wait["by"] != "gyrus":
            return
        left = wait["at"] - time.time()
        if left > 0.5:  # the loop's clock ran ahead of the wall clock (a clock change): wait out the rest
            self._resume_timer[sid] = asyncio.get_running_loop().call_later(left, self._resume_due, sid)
            return
        self._spawn_task(self._type_resume(sid))

    def _prompt_free(self, sid: str, now: float) -> bool:
        """The prompt box is on screen and empty. With no box drawn (a menu or dialog is open) it is not: typed
        letters would filter that menu and Enter would pick from it."""
        screen = self._screens.get(sid)
        if screen is None or prompt_text(screen.lines(dim=False)) is None:
            return False
        return self._draft_empty(sid, now)

    def _claude_overdue(self, sid: str) -> None:
        self._resume_timer.pop(sid, None)
        wait = self._resume.get(sid)
        if wait is None or wait["by"] != "claude" or not self._auto.get(sid, True) or not self._alive(sid):
            return
        log.info("session %s: Claude Code didn't continue after the usage limit reset; Gyrus will", sid)
        self._schedule_resume(sid, wait["at"])
        self._spawn_task(self._send_controls(sid))

    def _mid_command(self, sid: str, now: float) -> bool:
        switch_until = self._switching.get(sid)
        return (sid in self._submitting or sid in self._flows or sid in self._submit_at
                or (switch_until is not None and now < switch_until))

    async def _type_resume(self, sid: str) -> None:
        """The reset has come: type "resume" and Enter if the session can take it, else skip and say why."""
        if sid not in self._resume or not self._alive(sid) or not self._auto.get(sid, True) or sid not in self._drafts:
            self._cancel_resume(sid)
            return
        now = time.monotonic()
        screen = self._screens.get(sid)
        if screen is None or prompt_text(screen.lines(dim=False)) is None:
            why = "busy"  # no prompt box drawn: a menu or dialog is open
        else:
            why = ar.blocked(self.statuses[sid].state, self._draft_empty(sid, now), self._mid_command(sid, now))
        if why is not None:
            log.info("session %s: auto-resume skipped (%s)", sid, why)
            self._cancel_resume(sid, note=why)
            await self._send_controls(sid)
            return
        reset = self._resume_reset.get(sid)
        key_at = self._last_key.get(sid)
        try:
            self._drafts[sid].empty = False  # "resume" is in the box now: nothing queued may go in after it
            self._write(sid, RESUME_TEXT)
            await asyncio.sleep(SUBMIT_DELAY_SECONDS)  # Enter as its own write: one burst ending in Enter is a paste
            if self._last_key.get(sid) != key_at or not self._alive(sid) or sid not in self._resume:
                # The user typed meanwhile (their keys follow "resume" in the box), or the wait was cancelled: no Enter.
                if sid in self._drafts:
                    self._drafts[sid].empty = False
                self._cancel_resume(sid, note="draft" if self._alive(sid) else None)
                await self._send_controls(sid)
                return
            self._write(sid, "\r")
            self._drafts[sid].empty = True
        except Exception:  # the pty went away under us; _pump reports the exit
            self._cancel_resume(sid)
            return
        log.info("session %s: auto-resumed after the usage limit", sid)
        self._submit_at[sid] = time.monotonic()  # held controls wait for the turn, as after any prompt
        self._resumed_for[sid] = reset
        self._limited.pop(sid, None)
        self._cancel_resume(sid)
        await self._send_controls(sid)

    async def _resume_hook(self, sid: str, data: dict) -> None:
        """A hook record, after the status has taken it: limit stops, Claude Code's continue reporting, new turns."""
        if sid not in self._queues:
            return
        before = self._controls_state(sid)
        name = data.get("hook_event_name")
        kind = ar.notice(data)
        if ar.is_limit_stop(data):
            self._limit_stop(sid)
        elif name == "UserPromptSubmit" or kind == "fired":  # a turn started (the user's, Gyrus's or Claude Code's)
            self._limited.pop(sid, None)
            self._cancel_resume(sid)
        elif kind in ("stale", "disabled"):
            if self._auto.get(sid, True) and self._alive(sid):
                self._schedule_resume(sid, self._reset_for(sid))
            else:
                self._cancel_resume(sid)  # switched off: Claude Code giving up is what was asked
        if self._controls_state(sid) != before:
            await self._send_controls(sid)

    def _limit_stop(self, sid: str) -> None:
        now = time.time()
        reset = ar.reset_at(self._current_limits(), now)
        self._limited[sid] = reset
        self._cancel_resume(sid)
        if self._auto.get(sid, True):
            if self._cc_auto.get(sid, True):
                self._resume[sid] = {"at": reset, "by": "claude"}  # Claude Code waits and continues by itself
                if reset is not None:  # ... or should: if nothing has come by well after the reset, Gyrus does it
                    self._resume_timer[sid] = asyncio.get_running_loop().call_later(
                        max(0.0, reset + BACKSTOP_SECONDS - now), self._claude_overdue, sid)
            else:
                self._schedule_resume(sid, reset)  # launched with Claude Code's continue off: Gyrus does it
        elif self._cc_auto.get(sid, True):
            self._watch_for_wait(sid, reset)

    def _watch_for_wait(self, sid: str, reset: float | None) -> None:
        """Switched off, but Claude Code's continue was on at launch: Esc its wait once drawn (until the reset)."""
        left = (reset - time.time()) if reset is not None else 0.0
        self._esc_until[sid] = time.monotonic() + max(ESC_WATCH_SECONDS, left)
        self._check_esc(sid)

    def _check_esc(self, sid: str) -> None:
        until = self._esc_until.get(sid)
        if until is None:
            return
        now = time.monotonic()
        if now > until or self._auto.get(sid, True) or not self._alive(sid):
            self._esc_until.pop(sid, None)
            return
        screen = self._screens.get(sid)
        if screen is None or not ar.waiting_on_screen(screen.lines()):
            return
        if ar.blocked(self.statuses[sid].state, self._prompt_free(sid, now), self._mid_command(sid, now)) is not None:
            return  # Esc with text in the box wouldn't cancel; looked at again on the next output (e.g. the box cleared)
        self._esc_until.pop(sid, None)
        try:
            self._write(sid, ESC)
        except Exception:  # the pty went away under us; _pump reports the exit
            return
        log.info("session %s: auto-resume is off, so Claude Code's wait for the usage limit was cancelled", sid)

    def _set_auto(self, sid: str, on: bool) -> None:
        self._auto[sid] = on
        self._persist_soon()
        wait = self._resume.get(sid)
        if on:
            self._esc_until.pop(sid, None)
            self._resume_note.pop(sid, None)
            if sid in self._limited and wait is None and self._alive(sid):
                # A limit already stopped it and nobody waits on it (launched off, or its wait was cancelled): Gyrus does.
                self._schedule_resume(sid, self._reset_for(sid))
            return
        self._cancel_resume(sid)
        if wait is not None and wait["by"] == "claude":
            self._watch_for_wait(sid, wait["at"])

    def _resume_input(self, sid: str, data: str) -> None:
        """A key from the user: Gyrus's resume is off (they're here). Esc or Ctrl+C at an empty prompt also cancels
        Claude Code's own wait."""
        if data.startswith(ESC) and data != ESC:
            return  # escape sequences: arrows, and replies the terminal sends by itself (cursor reports, mouse)
        wait = self._resume.get(sid)
        self._resume_note.pop(sid, None)
        if wait is None:
            return
        if wait["by"] == "gyrus":
            self._cancel_resume(sid)
        elif data in (ESC, "\x03") and self._drafts[sid].empty:
            self._cancel_resume(sid)

    # ---- driving Claude's menus ----

    def _alive(self, sid: str) -> bool:
        status = self.statuses.get(sid)
        return sid in self.sessions and status is not None and not status.ended

    async def _wait_for(self, sid: str, watch: Watch, pred):
        """pred(lines) once it is truthy, or None after FLOW_STEP_SECONDS (or once the session ends)."""
        deadline = time.monotonic() + FLOW_STEP_SECONDS
        while self._alive(sid):
            got = pred(watch.lines())
            if got:
                return got
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(FLOW_POLL_SECONDS)
        return None

    async def _arrows(self, sid: str, moves: int) -> None:
        for _ in range(abs(moves)):
            if not self._alive(sid):
                return
            self._write(sid, DOWN if moves > 0 else UP)
            await asyncio.sleep(ARROW_GAP_SECONDS)

    async def _flow_failed(self, sid: str, kind: str, message: str, esc: bool = True) -> None:
        if not self._alive(sid):
            return  # the session is gone: nothing to close, nobody to tell
        log.info("session %s: %s change failed: %s", sid, kind, message)
        if esc:
            try:
                self._write(sid, ESC)  # closes Claude's menu without choosing anything
            except Exception:
                pass
        ws = self._owners.get(sid)
        if ws is not None:
            try:
                await ws.send(encode("error", sid=sid, kind=kind, message=message))
            except Exception:
                pass

    async def _goto(self, sid: str, watch: Watch, target: str) -> str | None:
        """The picker is open: put its cursor on target's row. Rows are placed by where they are drawn, so each
        hop moves to target when it is on screen (or a top row), else one row past the edge of the view, then
        reads the picker again; an older model folded under "More models" is reached by moving there and pressing
        Enter, which only expands it. None once the cursor is on target, else why it couldn't get there."""
        for _ in range(NAV_HOPS):
            p = _open_picker(watch.lines())
            if p is None:
                return "the picker closed."
            if p.cursor is not None and p.rows.get(p.cursor) == target:
                return None
            to_more = picker_more_moves(p, target)
            if to_more == 0 and p.on_more and p.more == "collapsed":
                self._write(sid, "\r")  # expands "More models"; the cursor stays on that row
                if not await self._wait_for(sid, watch, lambda lines: picker_on_more(lines, "expanded")):
                    return "More models didn't open."
                continue
            moves = to_more if to_more is not None else picker_moves(p, target)
            if not moves:
                return f"{target} isn't in Claude's model picker."
            want = picker_pos(watch.lines())
            if want is None:
                return "the picker closed."
            want += moves
            await self._arrows(sid, moves)
            if not await self._wait_for(sid, watch, lambda lines: picker_pos(lines) == want):
                return f"the picker didn't land on {target}."
        return f"the picker didn't land on {target}."

    async def _model_flow(self, sid: str, target: str, watch: Watch) -> None:
        """/model is open: move to target's row and press "s" (this session only). Never Enter on a model row: in
        the picker it saves the model as the user's default. (Enter on "More models" only expands it.)"""
        def fail(why: str, esc: bool = True):
            return self._flow_failed(sid, "model", f"Couldn't switch model: {why}", esc=esc)
        p = await self._wait_for(sid, watch, _open_picker)
        if p is None:
            return await fail("Claude's model picker didn't open.")
        default_model = p.default_model
        why = await self._goto(sid, watch, target)
        if why is not None:
            return await fail(why)
        self._write(sid, "s")
        confirmed = lambda lines: model_confirmed(lines, target, default_model)
        got = await self._wait_for(sid, watch, lambda lines: "ok" if confirmed(lines) else confirm_dialog(lines))
        if isinstance(got, tuple):
            kind, offered = got
            if kind != "model" or (offered != target and target != MODEL_LABELS[0]):  # Default offers what it stands for
                return await fail(f"Claude offered to switch to {offered}, not {target}.")
            self._write(sid, "1")
            got = "ok" if await self._wait_for(sid, watch, confirmed) else None
        if got != "ok":
            still_open = read_picker(watch.lines()) is not None or confirm_dialog(watch.lines()) is not None
            await fail(f"Claude didn't confirm the switch to {target}.", esc=still_open)

    async def _effort_flow(self, sid: str, level: str, watch: Watch) -> None:
        """/model is open: keep the current model's row, move the effort with ←/→ and press "s", which is
        for this session only. (/effort <level> saves the level as the default for new sessions.)"""
        def fail(why: str, esc: bool = True):
            return self._flow_failed(sid, "effort", f"Couldn't change thinking: {why}", esc=esc)
        p = await self._wait_for(sid, watch, _open_picker)
        if p is None:
            return await fail("Claude's model picker didn't open.")
        if p.current is not None and p.cursor != p.current:
            row = p.rows.get(p.current)
            if row is None or await self._goto(sid, watch, row) is not None:
                return await fail("the picker didn't go back to the current model.")
        now = await self._wait_for(sid, watch, picker_effort)
        if now is None:
            return await fail("Claude's picker has no effort setting for this model.")
        steps = EFFORT_ORDER.index(level) - EFFORT_ORDER.index(now)
        if steps == 0:
            self._write(sid, ESC)  # already there: close the picker without choosing
            return
        for _ in range(abs(steps)):
            if not self._alive(sid):
                return
            self._write(sid, RIGHT if steps > 0 else LEFT)
            await asyncio.sleep(ARROW_GAP_SECONDS)
        if not await self._wait_for(sid, watch, lambda lines: picker_effort(lines) == level):
            return await fail(f"this model doesn't offer {level}.")
        self._write(sid, "s")
        done = lambda lines: read_picker(lines) is None and (sl := set_line(lines)) is not None and sl[1] == level
        got = await self._wait_for(sid, watch, lambda lines: "ok" if done(lines) else confirm_dialog(lines))
        if isinstance(got, tuple):  # "Change effort level?" with a warm cache: yes, as for "Switch model?"
            kind, offered = got
            if kind != "effort" or offered.lower() != level:
                return await fail(f"Claude offered {offered}, not {level}.")
            self._write(sid, "1")
            got = "ok" if await self._wait_for(sid, watch, done) else None
        if got != "ok":
            still_open = read_picker(watch.lines()) is not None or confirm_dialog(watch.lines()) is not None
            await fail(f"Claude didn't confirm {level}.", esc=still_open)

    async def _remote_flow(self, sid: str, want: str, watch: Watch) -> None:
        """/remote-control is running. Off -> on connects at once (or asks first-time consent, which is left
        to the user); on -> off opens a panel where the hub picks "Disconnect this session"."""
        wanted = want == "on"
        if wanted:
            got = await self._wait_for(sid, watch, lambda lines: (
                "on" if self._remote.get(sid) else (m if (m := remote_marker(lines)) in ("consent", "panel") else None)))
            if got == "consent":  # first time: Claude asks; the user answers in the terminal
                self._arm_remote(sid, CONSENT_WATCH_SECONDS)
                ws = self._owners.get(sid)
                if ws is not None:
                    try:
                        await ws.send(encode("attention", sid=sid,
                                             message="Claude is asking to enable Remote Control. Answer it in the terminal."))
                    except Exception:
                        pass
            elif got == "panel":  # it was on already: close the panel ("Esc to continue")
                self._write(sid, ESC)
                self._remote[sid] = True
                await self._save_remote_default(sid)
            elif got == "on":
                await self._save_remote_default(sid)
            else:
                await self._flow_failed(sid, "remote", "Claude didn't confirm Remote Control is on.")
            return
        if not await self._wait_for(sid, watch, lambda lines: remote_marker(lines) == "panel"):
            return await self._flow_failed(sid, "remote", "Couldn't turn Remote Control off: its panel didn't open.")
        moves = panel_moves(watch.lines())
        if moves is None:
            return await self._flow_failed(sid, "remote", "Couldn't turn Remote Control off: its panel looked different.")
        await self._arrows(sid, moves)
        if not await self._wait_for(sid, watch, panel_cursor_on_disconnect):
            return await self._flow_failed(sid, "remote", "Couldn't turn Remote Control off: Disconnect wasn't selected.")
        self._write(sid, "\r")
        if await self._wait_for(sid, watch, lambda lines: self._remote.get(sid) is False):
            await self._save_remote_default(sid)
        else:
            still_open = remote_marker(watch.lines()) == "panel"
            await self._flow_failed(sid, "remote", "Claude didn't confirm Remote Control is off.", esc=still_open)

    def _log_hold(self, sid: str, state: str, holds: list[str], draft_empty: bool) -> None:
        """Say in the log why a queued control isn't being typed: once when it starts waiting and again when the
        reason changes (the flush runs every ~0.5 s while a draft holds it, so not every time)."""
        if not holds:
            return
        reason = "; ".join(holds)
        if self._held_logged.get(sid) == reason:
            return
        self._held_logged[sid] = reason
        screen = self._screens.get(sid)
        text = prompt_text(screen.lines(dim=False)) if screen is not None else None
        log.info("session %s: queued control %s held (%s); state=%s draft.empty=%s prompt_text=%r",
                 sid, sorted(self._queues[sid].pending()), reason, state, draft_empty, text)

    async def _flush(self, sid: str, force: bool = False) -> None:
        """Send the queued controls the session can take now; once it has ended, drop them unwritten."""
        status = self.statuses.get(sid)
        queue = self._queues.get(sid)
        if status is None or queue is None:
            return
        if status.ended or sid not in self.sessions:
            queue.clear()
            await self._send_controls(sid, force)
            return
        for kind, tracked in (("remote", self._remote), ("verbose", self._verbose)):
            want = queue.pending_value(kind)
            if want is not None and (want == "on") == tracked[sid]:
                queue.drop(kind)  # already in the wanted state
        now = time.monotonic()
        wait = 0.0  # how long until a held slash command may be tried again
        draft_empty = typed_empty = self._draft_empty(sid, now)
        holds: list[str] = [] if typed_empty else ["draft"]
        submit_at = self._submit_at.get(sid)
        if submit_at is not None:
            # The prompt Enter just sent hasn't started a turn yet (its hook arrives ~0.25 s later).
            wait = submit_at + SUBMIT_HOLD_SECONDS - now
            if wait <= 0:  # no turn started: it was a local command, so the prompt is free
                self._submit_at.pop(sid, None)
                wait = 0.0
            else:
                draft_empty = False
                holds.append("prompt just submitted")
        last = self._last_slash.get(sid)
        if last is not None and now - last < SLASH_GAP_SECONDS:
            wait = max(wait, last + SLASH_GAP_SECONDS - now)
            draft_empty = False
            holds.append("gap after the last slash command")
        if sid in self._submitting or sid in self._flows:
            draft_empty = False
            holds.append("another command is mid-submit or in its menu")  # one command is mid-submit or in its menu; _submit flushes again when done
        switch_until = self._switching.get(sid)
        if switch_until is not None:
            if now < switch_until:  # the conversation is switching (or the process is about to exit)
                wait = max(wait, switch_until - now)
                draft_empty = False
                holds.append("conversation switching")
            else:
                self._switching.pop(sid, None)
        for kind, value, keys in queue.ready_items(status.state, draft_empty):
            if kind == "verbose":  # no keys: relaunch with or without --verbose
                self._flows[sid] = {"kind": kind, "value": value}
                self._spawn_task(self._restart(sid, value == "on"))
            elif keys.endswith("\r"):  # a slash command: body now, Enter as its own write shortly after
                watch = Watch(self, sid) if kind in ("model", "remote", "effort") else None  # reads Claude's reply
                if kind == "remote":
                    self._arm_remote(sid)
                self._write(sid, keys[:-1])
                self._submitting[sid] = {"kind": kind, "value": value, "typed": False, "watch": watch}
                self._spawn_task(self._submit(sid))
            else:
                self._write(sid, keys)
        if queue.pending():
            if status.state not in SLASH_STATES:
                holds.insert(0, f"state {status.state}")
            self._log_hold(sid, status.state, holds, draft_empty=self._drafts[sid].empty)
        else:
            self._held_logged.pop(sid, None)
        held = status.state in SLASH_STATES and not typed_empty  # only the user's unsent text holds it
        self._waiting[sid] = "draft" if held else "busy"
        if queue.pending() and wait > 0:
            self._schedule_flush(sid, wait)
        elif queue.pending() and held:
            self._schedule_flush(sid, DRAFT_RECHECK_SECONDS)  # look at the prompt box again
        await self._send_controls(sid, force)

    async def _submit(self, sid: str) -> None:
        """Write the Enter for the slash command _flush just typed. Skipped if the session ended, or if
        the user typed meanwhile: their text now sits after the command body, so the command is dropped
        and the draft counts as non-empty until they submit or clear it."""
        await asyncio.sleep(SUBMIT_DELAY_SECONDS)
        sub = self._submitting.pop(sid, None)
        if sub is None:  # the session was cleaned up
            return
        status = self.statuses.get(sid)
        if sub["typed"]:
            self._drafts[sid].empty = False
        elif sid in self.sessions and status is not None and not status.ended:
            try:
                self._write(sid, "\r")
                self._last_slash[sid] = time.monotonic()  # the gap to the next command starts here
            except Exception:  # the pty went away under us; _pump reports the exit
                sub["watch"] = None
            if sub["watch"] is not None:
                self._flows[sid] = sub  # still pending while the hub drives Claude's menu
                try:
                    if sub["kind"] == "model":
                        await self._model_flow(sid, sub["value"], sub["watch"])
                    elif sub["kind"] == "effort":
                        await self._effort_flow(sid, sub["value"], sub["watch"])
                    else:
                        await self._remote_flow(sid, sub["value"], sub["watch"])
                except Exception:  # the pty went away under us; _pump reports the exit
                    pass
                finally:
                    if self._flows.get(sid) is sub:
                        self._flows.pop(sid, None)
                        self._last_slash[sid] = time.monotonic()  # the gap starts once the menu is done
        await self._flush(sid)

    async def _restart(self, sid: str, verbose: bool) -> None:
        """Relaunch the session with or without --verbose, resuming its own conversation (--resume <id>, never
        --continue: that can pick another tile's conversation in the same folder) on the same model and effort.
        With no conversation saved yet, a fresh launch. The sid, the tile and its terminal stay."""
        flow = self._flows.get(sid)
        ws = self._owners.get(sid)
        await self._send_controls(sid)  # "restarting"
        task = self._pumps.pop(sid, None)
        if task is not None:
            task.cancel()
        old = self.sessions.get(sid)
        try:
            if old is not None:
                old.kill()
                deadline = time.monotonic() + KILL_WAIT_SECONDS
                while old.is_alive() and time.monotonic() < deadline:
                    await asyncio.sleep(0.05)
                await self._clear_agents(sid)  # the old process took its agents and commands with it
            extra: dict = {}
            cid, tp = self._claude_ids.get(sid), self._transcripts.get(sid)
            if cid and tp is not None and tp.is_file():
                extra["resume"] = cid
            if self._remote.get(sid):
                extra["remote"] = True
            extra["verbose"] = verbose
            if not self._auto.get(sid, True):
                extra["auto_resume"] = False
            stats = self.stats.get(sid)
            if stats is not None and stats.model_id:
                extra["model"] = stats.model_id
            if stats is not None and stats.effort:
                extra["effort"] = stats.effort
            cols, rows = self._size.get(sid, (120, 32))
            s = await self._start_session(sid, self._cwds[sid], extra, cols, rows)
        except Exception as e:
            if self._flows.get(sid) is flow:
                self._flows.pop(sid, None)
            self.sessions.pop(sid, None)
            if sid in self.statuses:
                await self._apply(sid, st.on_exit)
            if ws is not None:
                try:
                    await ws.send(encode("error", sid=sid, kind="verbose", message=f"Couldn't restart Claude: {e}"))
                    await ws.send(encode("exit", sid=sid, code=None))
                except Exception:
                    pass
            return
        if sid not in self._queues:  # the tile went away meanwhile
            s.kill()
            return
        self.sessions[sid] = s
        self.statuses[sid] = st.initial(time.time())
        self._drafts[sid] = Draft()
        self._screens[sid] = LazyScreen(cols, rows)
        # A relaunch ends any wait of Claude Code's ("relaunched during the wait"); the new one reads the switch.
        self._cancel_resume(sid)
        self._limited.pop(sid, None)
        self._cc_auto[sid] = self._auto.get(sid, True)
        for d in (self._submit_at, self._last_slash, self._interrupt_watch, self._remote_watch):
            d.pop(sid, None)
        self._verbose[sid] = verbose
        self._persist_soon()
        if self._flows.get(sid) is flow:
            self._flows.pop(sid, None)
        if self._projects is not None:
            try:
                await asyncio.to_thread(self._projects.set_verbose, self._cwds[sid], verbose)
            except OSError:
                pass
        if ws is not None:
            try:
                await ws.send(encode("restarted", sid=sid))  # the tile clears its terminal for the new session
            except Exception:
                pass
            self._pumps[sid] = asyncio.create_task(self._pump(ws, sid, s))
        await self._send_status(sid)
        await self._flush(sid)

    async def _control(self, sid: str, msg: dict) -> None:
        kind, value = msg.get("kind"), msg.get("value")
        if isinstance(value, bool) and kind in ("remote", "verbose", "autoresume"):
            value = "on" if value else "off"
        if not isinstance(kind, str) or not (value is None or isinstance(value, str)):
            raise ValueError("control needs a string kind and value")
        if kind == "autoresume":  # not a keystroke: the hub's own switch
            if value not in ("on", "off"):
                raise ValueError(f"bad control: {kind!r} {value!r}")
            self._set_auto(sid, value == "on")
            await self._send_controls(sid, force=True)
            return
        if kind == "cancel":
            self._arm_interrupt(sid)
        self._queues[sid].request(kind, value)  # raises ValueError on an unknown kind or value
        # (the remote default is saved once Claude confirms the change, not here)
        await self._flush(sid, force=True)  # always answer the client, even when nothing changed
        if kind == "cancel" and sid in self.statuses:
            await self._apply(sid, st.on_input, "\x1b")  # Esc answers a permission prompt, like typed Esc

    async def _send_status(self, sid: str) -> None:
        """Called on every status change: the session's last activity moves, so its summary goes out too."""
        self._touch(sid)
        ws = self._owners.get(sid)
        if ws is None:
            return
        try:
            await ws.send(encode("status", sid=sid, **asdict(self.statuses[sid])))
        except Exception:  # connection already gone; _handle's cleanup ends the session
            pass
        await self._send_summary(sid)

    # ---- Catch up summaries ----

    def _touch(self, sid: str) -> None:
        self._activity[sid] = max(time.time(), self._activity.get(sid, 0.0))

    def _summary_item(self, sid: str) -> dict:
        return {"sid": sid, **self._summaries.get(sid, EMPTY_SUMMARY), "activity": self._activity.get(sid, 0.0)}

    async def _send_summary(self, sid: str) -> None:
        ws = self._owners.get(sid)
        if ws is None:
            return
        try:
            await ws.send(encode("summary", **self._summary_item(sid)))
        except Exception:  # connection already gone; _handle's cleanup ends the session
            pass

    def _schedule_summary(self, sid: str) -> None:
        """Re-read the summary SUMMARY_DEBOUNCE_SECONDS from now; changes meanwhile share that one read (it
        reads whichever transcript the session has by then)."""
        if sid in self._summary_timers:
            return
        loop = asyncio.get_running_loop()

        def fire():
            self._summary_timers.pop(sid, None)
            self._spawn_task(self._refresh_summary(sid))

        self._summary_timers[sid] = loop.call_later(SUMMARY_DEBOUNCE_SECONDS, fire)

    def _schedule_late_summary(self, sid: str) -> None:
        """After a Stop: one more read SUMMARY_LATE_SECONDS later (a newer Stop moves it), for a final text
        Claude flushes after the first read. It goes through the same generation guard."""
        handle = self._summary_late.pop(sid, None)
        if handle is not None:
            handle.cancel()

        def fire():
            self._summary_late.pop(sid, None)
            self._spawn_task(self._refresh_summary(sid))

        self._summary_late[sid] = asyncio.get_running_loop().call_later(SUMMARY_LATE_SECONDS, fire)

    async def _refresh_summary(self, sid: str) -> None:
        if sid not in self.statuses:
            return
        gen = self._summary_gen[sid] = self._summary_gen.get(sid, 0) + 1
        path = self._transcripts.get(sid)
        try:
            got = await asyncio.to_thread(summary, path) if path is not None else None
        except Exception:
            return
        if sid not in self.statuses or self._summary_gen.get(sid) != gen:
            return  # the session ended, or a newer read started meanwhile
        self._summaries[sid] = got if got is not None else dict(EMPTY_SUMMARY)
        await self._send_summary(sid)

    async def _send(self, sid: str, t: str) -> None:
        ws = self._owners.get(sid)
        if ws is None:
            return
        try:
            await ws.send(encode(t, sid=sid))
        except Exception:  # connection already gone; _handle's cleanup ends the session
            pass

    def _current_limits(self) -> Limits | None:
        if self._limits is None and self._limits_store is not None:
            self._limits = self._limits_store.load()
        return self._limits

    # ---- restore file, ran log and conversation queries ----

    def _learned_id(self, sid: str, cid: str) -> None:
        """A sid's Claude id is new or changed: tell its tile, log it as ours, and save it in the restore file."""
        self._spawn_task(self._send_fields(sid, "ids", claudeId=cid))
        if self._ran is not None:
            self._spawn_task(self._add_ran(cid))
        self._persist_soon()

    async def _send_fields(self, sid: str, t: str, **fields) -> None:
        ws = self._owners.get(sid)
        if ws is None:
            return
        try:
            await ws.send(encode(t, sid=sid, **fields))
        except Exception:  # connection already gone; _handle's cleanup ends the session
            pass

    async def _add_ran(self, cid: str) -> None:
        try:
            await asyncio.to_thread(self._ran.add, cid)
        except OSError:
            pass  # not logged this time; at worst the conversation can show as running outside

    def _set_snapshot(self, ws: ServerConnection, msg: dict) -> None:
        items = msg.get("sessions")
        if not isinstance(msg.get("enabled"), bool) or not isinstance(items, list):
            raise ValueError("snapshot needs enabled and sessions")
        self._snapshot = {"enabled": msg["enabled"], "sessions": [x for x in items if isinstance(x, dict)]}
        self._snapshot_ws = ws
        self._persist_soon()

    def _records(self) -> list[dict]:
        """The restore file's list: the snapshot's order and places, with what the hub knows of each sid.
        Sids the hub doesn't know (gone, or never spawned here) are left out. An item {"saved": record} is a tile
        with no live session (one that couldn't reopen): its record is kept as given, if valid."""
        out = []
        for x in self._snapshot["sessions"] if self._snapshot else []:
            if "saved" in x:
                rec = valid_session(x["saved"])
                if rec is not None:
                    out.append(rec)
                continue
            sid = x.get("sid")
            if not isinstance(sid, str) or sid not in self._cwds:
                continue
            r = self._resume_record(sid)
            rec = {"cwd": r["cwd"], "name": x.get("name"), "claudeId": r["claudeId"], "model": r["model"],
                   "effort": r["effort"], "verbose": r["verbose"], "slot": x.get("slot"),
                   "minimized": x.get("minimized", False), "pinned": x.get("pinned", False)}
            if not r["autoResume"]:
                rec["autoResume"] = False  # on is the default, left out
            out.append(rec)
        return out

    def _resume_record(self, sid: str) -> dict:
        """What resuming the session needs: its folder, Claude id, model, effort and verbose (sid must be known)."""
        stats, launch = self.stats.get(sid), self._launch.get(sid, {})
        return {"cwd": self._cwds[sid], "claudeId": self._claude_ids.get(sid),
                "model": (stats.model_id if stats is not None else None) or launch.get("model"),
                "effort": (stats.effort if stats is not None else None) or launch.get("effort"),
                "verbose": self._verbose.get(sid, False), "autoResume": self._auto.get(sid, True)}

    async def _sleep(self, ws: ServerConnection, sid, req) -> None:
        """Sleep a tab: answer what resuming it needs, then end the session like forget (its job object takes the
        Claude process and only its own descendants). Another connection's or an unknown sid: record null, nothing ends."""
        if not isinstance(sid, str) or self._owners.get(sid) is not ws or sid not in self._cwds:
            await ws.send(encode("slept", req=req, record=None))
            return
        record = self._resume_record(sid)
        await self._clear_agents(sid)  # its agents go with its process: the top bar must not keep their rows
        self._end(sid)
        self._persist_soon()
        await ws.send(encode("slept", req=req, record=record))

    def _persist_soon(self) -> None:
        """Something in the restore file may have changed: write it SAVE_DEBOUNCE_SECONDS from now (changes
        meanwhile share the write). Never before the UI's snapshot says enabled."""
        if self._session_store is None or not (self._snapshot and self._snapshot["enabled"]) or self._save_timer:
            return

        def fire():
            self._save_timer = None
            self._spawn_task(self._save())

        self._save_timer = asyncio.get_running_loop().call_later(SAVE_DEBOUNCE_SECONDS, fire)

    async def _save(self) -> bool:
        """True when the file holds the current list (written now, or already)."""
        async with self._save_lock:  # one write at a time, in order
            if self._session_store is None or not (self._snapshot and self._snapshot["enabled"]):
                return False
            records = self._records()
            if records == self._saved:
                return True
            try:
                await asyncio.to_thread(self._session_store.save, records)
            except OSError:
                return False  # the file is left as it was; the next change tries again
            self._saved = records
            return True

    async def _flush_snapshot(self, ws: ServerConnection, msg: dict) -> None:
        """Quitting: the snapshot is written now (any debounce cancelled) and the UI is told when it is."""
        self._set_snapshot(ws, msg)
        if self._save_timer is not None:
            self._save_timer.cancel()
            self._save_timer = None
        ok = await self._save()
        await ws.send(encode("saved", req=msg.get("req"), ok=ok))

    async def _save_now(self) -> None:
        """A write still waiting on its debounce goes out now."""
        if self._save_timer is not None:
            self._save_timer.cancel()
            self._save_timer = None
            await self._save()

    async def _send_conversations(self, ws: ServerConnection, req, cwd) -> None:
        """New session's list for a folder, tagged open (in a tile here) or outside (probably running elsewhere)."""
        try:
            if not isinstance(cwd, str) or not cwd:
                raise ValueError("conversations needs a cwd")
            rows = await asyncio.to_thread(list_conversations, self._claude_root, cwd)
            ran = await asyncio.to_thread(self._ran.ids) if self._ran is not None else set()
            live = {cid: sid for sid, cid in self._claude_ids.items()}
            now = time.time()
            for r in rows:
                if r["id"] in live:
                    r["tag"], r["sid"] = "open", live[r["id"]]
                elif now - r["mtime"] <= OUTSIDE_SECONDS and r["id"] not in ran:
                    r["tag"] = "outside"
                else:
                    r["tag"] = None
        except Exception:  # noqa: BLE001 - an unreadable folder lists as empty
            rows = []
        try:
            await ws.send(encode("conversations", req=req, items=rows))
        except Exception:  # noqa: BLE001 - the connection closed while reading
            pass

    async def _send_outside(self, ws: ServerConnection, req) -> None:
        try:
            ran = await asyncio.to_thread(self._ran.ids) if self._ran is not None else set()
            exclude = ran | set(self._claude_ids.values())
            items = await asyncio.to_thread(outside, self._claude_root, time.time(), exclude)
        except Exception:  # noqa: BLE001 - nothing readable: nothing outside
            items = []
        try:
            await ws.send(encode("outside", req=req, items=items))
        except Exception:  # noqa: BLE001 - the connection closed while reading
            pass

    def _note_ids(self, sid: str, data: dict) -> None:
        cid, tp = data.get("session_id"), data.get("transcript_path")
        if isinstance(cid, str) and cid and self._claude_ids.get(sid) != cid:
            self._claude_ids[sid] = cid
            self._learned_id(sid, cid)
        if isinstance(tp, str) and tp and self._transcripts.get(sid) != Path(tp):
            self._transcripts[sid] = Path(tp)  # first seen, or /clear or /resume switched it: the summary follows
            self._touch(sid)
            self._schedule_summary(sid)
            self._spawn_task(self._watch_agents(sid, Path(tp)))

    async def _on_status_record(self, sid: str, at, data: dict) -> None:
        self._note_ids(sid, data)
        if not isinstance(at, (int, float)) or isinstance(at, bool):
            at = time.time()
        prev = self.stats.get(sid)
        others_now = any(o != sid and s.state == "working" and not s.ended for o, s in self.statuses.items())
        others = self._others_worked.get(sid, False) or others_now
        self._others_worked[sid] = others_now  # anyone working now is still working after this record
        new = session_stats(data, prev, others_worked=others)
        if new != prev:
            self.stats[sid] = new
            self._persist_soon()
            ws = self._owners.get(sid)
            if ws is not None:
                fields = asdict(new)
                fields.pop("_last_5h", None)
                try:
                    await ws.send(encode("stats", sid=sid, **fields))
                except Exception:  # connection already gone; _handle's cleanup ends the session
                    pass
        lim = limits_from(data, at)
        cur = self._current_limits()
        if lim is None or (cur is not None and lim.at < cur.at):
            return
        lim = merge_limits(lim, cur)
        changed = (cur is None or (lim.five_hour, lim.seven_day) != (cur.five_hour, cur.seven_day)
                   or lim.at - cur.at >= 30)
        self._limits = lim
        if not changed:
            return
        if self._limits_store is not None:
            await asyncio.to_thread(self._limits_store.save, lim)
        msg = encode("limits", **asdict(lim))
        for c in list(self._conns):
            try:
                await c.send(msg)
            except Exception:
                pass

    async def _apply(self, sid: str, fn, *args) -> None:
        old = self.statuses[sid]
        new = fn(old, *args, time.time())
        if fn in (st.on_hook, st.on_interrupt) and new.state in ("idle", "your_turn") and sid in self._drafts:
            self._submit_at.pop(sid, None)  # the submitted prompt's turn is over
        if new.state == "working" and old.state != "working":
            for other in self.statuses:
                if other != sid:
                    self._others_worked[other] = True
        if new != old:
            self.statuses[sid] = new
            await self._send_status(sid)
            await self._flush(sid)

    async def _poll_spool(self, tailer: SpoolTailer) -> None:
        while True:
            await asyncio.sleep(SPOOL_POLL_SECONDS)
            try:
                records = await asyncio.to_thread(tailer.poll)
            except Exception:
                continue
            for r in records:
                try:
                    await self._on_record(r)
                except Exception:  # a bad record must not stop status updates, nor drop the rest of the batch
                    continue

    async def _on_record(self, r: dict) -> None:
        sid, data = r.get("sid"), r.get("data")
        if r.get("kind") == "status" and sid in self.statuses and isinstance(data, dict):
            await self._on_status_record(sid, r.get("at"), data)
            return
        if r.get("kind") == "hook" and sid in self.statuses and isinstance(data, dict):
            self._note_ids(sid, data)  # a SessionStart after /resume or /clear brings the new id and transcript
            name = data.get("hook_event_name")
            if name == "SessionEnd":
                self._switching[sid] = time.monotonic() + SWITCH_HOLD_SECONDS
            elif name == "SessionStart":
                self._switching.pop(sid, None)
            await self._apply(sid, st.on_hook, data)
            if name in ("SubagentStart", "SubagentStop"):
                self._spawn_task(self._agent_hook(sid, data))  # never hold the spool loop on the tracker's lock
            elif name == "Stop":  # one scan for launches and ends written during the turn
                self._spawn_task(self._scan_agents(self._working() | {sid}))
            if name in ("UserPromptSubmit", "Stop", "SessionStart"):
                self._touch(sid)
                self._schedule_summary(sid)
                if name == "Stop":
                    self._schedule_late_summary(sid)
                await self._send(sid, "conversation_changed")
            if name == "SessionStart":
                await self._flush(sid)  # anything held over the switch can go now
            await self._resume_hook(sid, data)

    # ---- agents ----
    # Tracker work (which reads files) runs on a thread holding _agent_lock; the loop reads the tracker only while
    # holding it too, so the two never meet. Nothing on the spool loop waits for the lock: those calls are tasks.

    def _working(self) -> set[str]:
        return {sid for sid, s in self.statuses.items() if s.state == "working" and not s.ended}

    def _live(self, sid: str) -> bool:
        status = self.statuses.get(sid)
        return status is not None and not status.ended

    async def _send_agents(self, sid: str, rows: list[dict]) -> None:
        ws = self._owners.get(sid)
        if ws is None:
            return
        try:
            await ws.send(encode("agents", sid=sid, rows=rows))
        except Exception:  # connection already gone; _handle's cleanup ends the session
            pass

    async def _agent_hook(self, sid: str, data: dict) -> None:
        async with self._agent_lock:
            if not self._live(sid):  # a late hook must not list rows on a tile whose Claude has exited
                return
            try:
                changed = await asyncio.to_thread(self._agents.on_hook, sid, data)
            except Exception:
                return
            if sid not in self.statuses:  # the tile went away during the read: don't keep what it made
                self._agents.forget(sid)
                return
            rows = self._agents.rows(sid) if changed else None
        if rows is not None:
            await self._send_agents(sid, rows)

    async def _watch_agents(self, sid: str, path: Path, outside: bool = False) -> None:
        async with self._agent_lock:
            if not self._live(sid):
                return  # the tile went away meanwhile
            try:
                await asyncio.to_thread(self._agents.watch_transcript, sid, path, outside)
            except Exception:
                pass
            if sid not in self.statuses:
                self._agents.forget(sid)

    async def _clear_agents(self, sid: str) -> None:
        async with self._agent_lock:  # after any scan in flight, so it can't bring a row back
            cleared = self._agents.clear(sid)
        if cleared:
            await self._send_agents(sid, [])

    async def _scan_agents(self, working: set[str]) -> None:
        async with self._agent_lock:
            try:
                changed = await asyncio.to_thread(self._agents.poll, working)
            except Exception:
                return
            snaps = {sid: self._agents.rows(sid) for sid in changed}
        for sid, rows in snaps.items():
            await self._send_agents(sid, rows)

    async def _poll_agents(self) -> None:
        """Every tick refreshes listed rows; every 2nd also scans Working sessions' transcripts for background
        launches and ends, and lists their subagents folders for new agents. With no rows and nothing Working it
        does nothing at all. (Any transcript with open rows, in any status and including a tile's older ones after
        /clear or /resume, is scanned every tick, and a tile with agent rows lists its folder every tick; the Stop
        scan also covers every session Working at the time.)"""
        tick = 0
        while True:
            await asyncio.sleep(self._agent_poll)
            tick += 1
            try:
                working = self._working()
                async with self._agent_lock:
                    busy = bool(working) or self._agents.has_rows()
                if busy:
                    await self._scan_agents(working if tick % 2 == 0 else set())
            except Exception:  # one bad tick must not stop the agents list for good
                continue

    def _remote_default(self, cwd: str, field: str = "remote") -> bool:
        if self._projects is None:
            return False
        try:
            return self._projects.all().get(os.path.normcase(cwd), {}).get(field) is True
        except Exception:
            return False

    async def _start_session(self, sid: str, cwd: str, extra: dict, cols: int, rows: int) -> PtySession:
        """Build the argv and start the process on a worker thread: finding claude and creating the pty cost
        ~150 ms, and on the event loop twenty restored tiles froze everything for seconds. If this task is
        cancelled meanwhile (the thread can't be), the session it started is killed instead of leaking."""
        def work() -> PtySession:
            s = PtySession(self.argv_factory(sid, cwd, **extra), cwd=cwd, cols=cols, rows=rows, env=self.env)
            s.start()
            return s

        fut = asyncio.ensure_future(asyncio.to_thread(work))
        try:
            return await asyncio.shield(fut)
        except asyncio.CancelledError:
            def reap(f: asyncio.Future) -> None:
                if f.cancelled():
                    return
                if f.exception() is None:
                    f.result().kill()
            fut.add_done_callback(reap)
            raise

    async def _spawn(self, ws: ServerConnection, msg: dict, req, answered: dict) -> None:
        """Start a session for a spawn message; every early failure is answered with spawn_failed and a reason."""
        sid = secrets.token_hex(6)
        cwd, resume = msg["cwd"], msg.get("resume")
        resume_id = resume if isinstance(resume, str) and resume and resume != "continue" else None
        if not isinstance(cwd, str) or not await asyncio.to_thread(os.path.isdir, cwd):
            await ws.send(encode("spawn_failed", req=req, reason="folder",
                                 message=f"The folder {cwd} isn't there anymore."))
            return
        transcript = None
        if resume_id is not None:
            transcript = await asyncio.to_thread(find_transcript, self._claude_root, resume_id)
            if transcript is None:
                await ws.send(encode("spawn_failed", req=req, reason="conversation",
                                     message="Its conversation can't be found on disk anymore."))
                return
        launch = {k: msg[k] for k in ("model", "effort") if isinstance(msg.get(k), str) and msg[k]}
        try:
            extra: dict = {"cont": True} if resume == "continue" else {}
            if resume_id is not None:
                extra["resume"] = resume_id
            extra.update(launch)
            remote = self._remote_default(cwd)
            if remote:
                extra["remote"] = True
            # An explicit verbose (a restored session's own setting) wins over the folder's default.
            verbose = msg["verbose"] if isinstance(msg.get("verbose"), bool) else self._remote_default(cwd, "verbose")
            if verbose:
                extra["verbose"] = True
            auto = msg.get("autoResume") is not False  # v1.0.43: on unless the tile says off
            if not auto:
                extra["auto_resume"] = False
            s = await self._start_session(sid, cwd, extra, msg.get("cols", 120), msg.get("rows", 32))
        except ClaudeMissing:
            await ws.send(encode("spawn_failed", req=req, reason="claude", message="Claude Code isn't installed."))
            return
        except Exception as e:
            await ws.send(encode("spawn_failed", req=req, reason="start", message=f"Could not start Claude: {e}"))
            return
        if self._on_spawn is not None:
            try:
                await asyncio.to_thread(self._on_spawn, msg["cwd"])  # a file write: not on the event loop
            except Exception:  # recording a recent folder must never break a session
                pass
        self.sessions[sid] = s
        self._owners[sid] = ws
        self.statuses[sid] = st.initial(time.time())
        self._queues[sid] = ControlQueue()
        self._drafts[sid] = Draft()
        self._remote[sid] = remote
        self._verbose[sid] = verbose
        self._auto[sid] = self._cc_auto[sid] = auto
        self._cwds[sid] = msg["cwd"]
        self._recent[sid], self._recent_end[sid] = "", 0
        self._size[sid] = (s.cols, s.rows)
        self._screens[sid] = LazyScreen(s.cols, s.rows)
        self._summaries[sid] = dict(EMPTY_SUMMARY)
        if launch:
            self._launch[sid] = launch
        answered["spawned"] = True  # from here on the spawn has its answer; a later error is a plain one
        await ws.send(encode("spawned", sid=sid, req=req))
        if resume_id is not None:  # known before Claude's first hook: the tile and the ran log have it now
            self._claude_ids[sid] = resume_id
            self._transcripts[sid] = transcript
            self._schedule_summary(sid)
            ran = await asyncio.to_thread(self._ran.ids) if self._ran is not None else set()
            self._spawn_task(self._watch_agents(sid, transcript, resume_id not in ran))  # never ran here: from outside
            self._learned_id(sid, resume_id)
        await self._send_status(sid)
        await self._send_controls(sid, force=True)
        self._pumps[sid] = asyncio.create_task(self._pump(ws, sid, s))

    async def _front(self) -> None:
        try:
            await asyncio.to_thread(self._on_front)
        except Exception:  # a window that won't raise must not fail the handoff
            pass

    async def _dispatch(self, ws: ServerConnection, msg: dict) -> None:
        t = msg["t"]
        if t == "reclaim":
            sids = msg.get("sids")
            await self._reclaim(ws, sids if isinstance(sids, list) else [])
            return
        # open_folder is a second launch handing off (gyrus/instance.py), not a page: it leaves orphans alone.
        if self._orphans and ws not in self._reclaimers and t != "open_folder":
            self._end_orphans()  # a fresh page (a reload) restores from the file; the old sessions would duplicate
        if t == "open_folder":
            fwd = encode("open_folder", cwd=msg.get("cwd"))
            for c in list(self._conns):
                if c is not ws:
                    try:
                        await c.send(fwd)
                    except Exception:
                        pass
            await ws.send(encode("open_folder_ok"))  # first: raising the window may wait on the UI thread
            if self._on_front is not None:
                task = asyncio.create_task(self._front())
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
        elif t == "spawn":
            req = msg.get("req")
            answered = {"spawned": False}
            try:
                await self._spawn(ws, msg, req, answered)
            except Exception as e:  # whatever went wrong, the spawn is answered (the tile must not wait forever)
                if answered["spawned"]:
                    raise
                await ws.send(encode("spawn_failed", req=req, reason="start", message=f"Could not start Claude: {e}"))
            return
        if t == "snapshot":
            if msg.get("flush") is True:
                await self._flush_snapshot(ws, msg)
            else:
                self._set_snapshot(ws, msg)
            return
        if t == "conversations":  # transcripts are read off the message loop
            self._spawn_task(self._send_conversations(ws, msg.get("req"), msg.get("cwd")))
            return
        if t == "outside":
            self._spawn_task(self._send_outside(ws, msg.get("req")))
            return
        if t == "summaries":  # Catch up opening: straight from the cache, no transcript is read
            items = [self._summary_item(sid) for sid in self.statuses if self._owners.get(sid) is ws]
            await ws.send(encode("summaries", items=items))
            return
        sid = msg.get("sid")
        if t == "history" and sid in self.statuses:  # also for a tile whose Claude has exited
            self._spawn_task(self._send_exchanges(ws, "history", sid, history))
            return
        if t == "sleep":  # v1.0.37: the tab stays in the sideline, asleep; its Claude exits
            await self._sleep(ws, sid, msg.get("req"))
            return
        if t == "forget":  # the tile is closed or restarted: free everything kept for its sid (quiet if unknown)
            if self._owners.get(sid) is ws:
                self._end(sid)
                self._persist_soon()
            return
        if sid not in self.sessions:
            await ws.send(encode("error", sid=sid, message="unknown session"))
            return
        if t == "input":
            sub = self._submitting.get(sid)
            if sub is not None and msg["data"] not in FOCUS_REPORTS:
                sub["typed"] = True  # the user typed after a slash command's body: don't submit it
            if msg["data"] not in FOCUS_REPORTS:
                self._last_key[sid] = time.monotonic()
                self._resume_input(sid, msg["data"])
            if msg["data"] in (ESC, "\x03"):
                self._arm_interrupt(sid)
            draft = self._drafts[sid]
            draft.feed(msg["data"])
            if "\r" in msg["data"] and is_remote_command(draft.last_line):
                self._arm_remote(sid)  # the user ran /remote-control: its reply sets the satellite
            self._write(sid, msg["data"])
            if draft.submitted:
                draft.submitted = False
                self._submit_at[sid] = time.monotonic()
            await self._apply(sid, st.on_input, msg["data"])
            await self._flush(sid)
        elif t == "control":
            try:
                await self._control(sid, msg)
            except ValueError as e:
                await ws.send(encode("error", sid=sid, message=str(e)))
        elif t == "resize":
            self.sessions[sid].resize(msg["cols"], msg["rows"])
            self._size[sid] = (msg["cols"], msg["rows"])
            self._screens[sid] = LazyScreen(msg["cols"], msg["rows"])  # Claude redraws the whole screen on a resize
        elif t == "kill":
            self.sessions[sid].kill()
        elif t == "focus":
            await self._apply(sid, st.on_focus)
        elif t == "dismiss":
            await self._apply(sid, st.dismiss)
        elif t == "conversation":
            self._spawn_task(self._send_exchanges(ws, "conversation", sid, conversation))

    async def _send_exchanges(self, ws: ServerConnection, kind: str, sid: str, read: Callable) -> None:
        """Read a transcript and send its exchanges, off the connection's message loop: keystrokes and resizes
        must not wait behind a long transcript read. Reads of one kind for one session queue on a lock (asyncio
        locks wake waiters in order), so their replies go out in request order. A closed socket drops the reply."""
        lock = self._read_locks.setdefault((kind, sid), asyncio.Lock())
        async with lock:
            path = self._transcripts.get(sid)
            try:
                exchanges = await asyncio.to_thread(read, path) if path is not None else []
                reply = encode(kind, sid=sid, exchanges=[asdict(e) for e in exchanges])
            except Exception as e:  # noqa: BLE001 - as the message loop did: tell the client, keep the connection
                reply = encode("error", sid=sid, message=str(e))
            try:
                await ws.send(reply)
            except Exception:  # noqa: BLE001 - the connection closed while reading
                pass

    async def _pump(self, ws: ServerConnection, sid: str, s: PtySession) -> None:
        """Forward a session's output to its tile until the process is gone, then report the exit. An error in
        the hub's own bookkeeping, or in one send, is logged and the pump goes on; a closed connection ends it.
        Cancelling it (the tile was forgotten or the session restarted) reports nothing."""
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        failures = 0
        cancelled = False
        try:
            while True:
                try:
                    data = await asyncio.to_thread(s.read, FRAME_SECONDS)
                    if data:
                        text = decoder.decode(data)
                        try:
                            self._on_output(sid, text)
                        except Exception:  # noqa: BLE001 - screen/remote/interrupt tracking must not stop the output
                            log.exception("output bookkeeping failed for session %s", sid)
                        if sid in self._orphans:
                            self._hold(sid, text)
                        else:
                            try:
                                await self._owners.get(sid, ws).send(encode("output", sid=sid, data=text))
                            except ConnectionClosed:
                                self._orphan(sid)
                                self._hold(sid, text)
                    elif s.finished():
                        break
                    failures = 0
                except asyncio.CancelledError:
                    cancelled = True
                    raise
                except Exception:  # noqa: BLE001
                    failures += 1
                    log.exception("output pump for session %s failed (%d in a row)", sid, failures)
                    if failures >= PUMP_MAX_FAILURES:
                        break
                    await asyncio.sleep(0.05)
        finally:
            if not cancelled:
                await self._pump_ended(ws, sid, s)

    def _hold(self, sid: str, text: str) -> None:
        chunks = self._held.setdefault(sid, [])
        chunks.append(text)
        total = sum(len(c) for c in chunks)
        while total > HELD_OUTPUT_CHARS and len(chunks) > 1:
            total -= len(chunks.pop(0))

    async def _pump_ended(self, ws: ServerConnection, sid: str, s: PtySession) -> None:
        try:
            if sid in self.statuses:
                await self._apply(sid, st.on_exit)
            self._cancel_resume(sid)  # nothing to resume in a session whose Claude has exited
            self._limited.pop(sid, None)
            await self._clear_agents(sid)
        except Exception:  # noqa: BLE001 - the exit is still reported
            log.exception("could not finish session %s's status", sid)
        try:
            await self._owners.get(sid, ws).send(encode("exit", sid=sid, code=s.exit_code))
        except Exception:  # noqa: BLE001 - the connection is gone
            pass
        self.sessions.pop(sid, None)
