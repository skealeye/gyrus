"""Pure state machine turning Claude Code hook events into a tile status."""
from __future__ import annotations

from dataclasses import dataclass, replace

MAX_MESSAGE = 300


@dataclass(frozen=True)
class Status:
    state: str
    since: float
    message: str
    ended: bool = False


def initial(now: float) -> Status:
    return Status("starting", now, "")


def _to(s: Status, state: str, now: float, message: str | None = None) -> Status:
    if message is not None:
        message = message[:MAX_MESSAGE]
    else:
        message = s.message
    since = s.since if state == s.state else now
    return replace(s, state=state, since=since, message=message)


def _text(v) -> str | None:
    return v if isinstance(v, str) else None


def on_hook(s: Status, event: dict, now: float) -> Status:
    if s.ended:
        return s
    name = event.get("hook_event_name")
    if name == "SessionStart":
        if event.get("source") in ("resume", "clear"):  # /resume or /clear switched conversation in place
            return _to(s, "idle", now, "")
        return _to(s, "idle", now) if s.state == "starting" else s  # (compact can run mid-turn: no change)
    if name == "UserPromptSubmit":
        return _to(s, "working", now)
    if name in ("Stop", "StopFailure"):  # StopFailure: the turn ended on an API error (e.g. the usage limit)
        return _to(s, "your_turn", now, _text(event.get("last_assistant_message")))
    if name == "Notification":
        kind = event.get("notification_type")
        if kind == "permission_prompt":
            return _to(s, "permission", now, _text(event.get("message")))
        if kind in ("idle_prompt", "agent_needs_input"):
            return _to(s, "your_turn", now)
        if kind == "quota_auto_resume_fired":  # the usage limit reset and Claude Code carries on with the task
            return _to(s, "working", now)
        return s
    # SessionEnd is not the tile ending: /resume and /clear fire it for the old conversation while the
    # process lives on. Only the pty exiting ends a tile (on_exit).
    return s


def on_input(s: Status, data: str, now: float) -> Status:
    if s.ended or s.state != "permission":
        return s
    if data == "\x1b":  # Esc alone rejects the prompt
        return _to(s, "working", now)
    if data.startswith("\x1b"):  # arrows, focus reports and other escape sequences
        return s
    if any(c in data for c in "\r\n123456789"):
        return _to(s, "working", now)
    return s


def on_interrupt(s: Status, now: float) -> Status:
    """Esc (or Ctrl+C) stopped the turn. Claude Code fires no Stop hook then; the hub sees it on screen."""
    if s.ended or s.state not in ("working", "permission"):
        return s
    return _to(s, "your_turn", now)


def on_focus(s: Status, now: float) -> Status:
    if s.ended or s.state != "your_turn":
        return s
    return _to(s, "idle", now)


def dismiss(s: Status, now: float) -> Status:
    return on_focus(s, now)


def on_exit(s: Status, now: float) -> Status:
    return replace(s, ended=True)
