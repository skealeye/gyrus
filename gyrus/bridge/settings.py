"""Per-session Claude settings file: Gyrus's hooks plus a status-line wrapper.

Passed to claude with --settings so ~/.claude/settings.json is never edited.
"""

import json
import re
import shutil
import time
from pathlib import Path

# Each hook starts a Python process (~0.5 s), so only events that fire about once per turn are used.
# PreToolUse (fires before every tool call) waits for the permission-card plan to find a cheaper route.
# StopFailure (a turn ended on an API error) is rare; Gyrus watches it for the usage limit (auto-resume).
HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Notification",
               "SubagentStart", "SubagentStop", "SessionEnd")


def write_session_settings(sid: str, home: Path, bridge_command: list[str], auto_resume: bool = True) -> Path:
    """bridge_command: gyrus.frozen.hook_command(...), the program to run; the mode and session id follow.
    auto_resume False turns Claude Code's own automatic continue at the usage limit off for this session. (Claude Code
    honours it from this file, read at launch only; on, the key is left out, so its default or the user's own applies.)"""
    bridge = " ".join(f'"{part}"' for part in bridge_command)  # Claude runs hooks through bash: unquoted backslashes get eaten
    hook = {"hooks": [{"type": "command", "command": f"{bridge} hook {sid}"}]}
    settings = {
        "hooks": {event: [hook] for event in HOOK_EVENTS},
        "statusLine": {"type": "command", "command": f"{bridge} statusline {sid}"},
    }
    if not auto_resume:
        settings["autoContinueAtUsageLimit"] = False
    folder = home / "sessions" / sid
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "settings.json"
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return path


_SID = re.compile(r"^[0-9A-Za-z_-]+$")


def remove_session_settings(sid: str, home: Path) -> None:
    """Delete a forgotten session's settings folder (quiet when it is already gone or sid isn't a session id)."""
    if isinstance(sid, str) and _SID.match(sid):
        shutil.rmtree(home / "sessions" / sid, ignore_errors=True)


def prune_session_settings(home: Path, max_age_days: float = 7, now: float | None = None) -> int:
    """Delete settings folders last written more than max_age_days ago (left by sessions that were never closed
    cleanly). Returns how many were removed."""
    root = home / "sessions"
    cutoff = (now if now is not None else time.time()) - max_age_days * 86400
    removed = 0
    try:
        folders = [e for e in root.iterdir() if e.is_dir()]
    except OSError:
        return 0
    for folder in folders:
        try:
            newest = max([folder.stat().st_mtime] + [f.stat().st_mtime for f in folder.iterdir()])
        except OSError:
            continue
        if newest < cutoff:
            shutil.rmtree(folder, ignore_errors=True)
            removed += not folder.exists()
    return removed


def user_statusline_command(claude_home: Path) -> str | None:
    try:
        data = json.loads((claude_home / "settings.json").read_text(encoding="utf-8"))
        command = data["statusLine"]["command"]
        return command if isinstance(command, str) and command.strip() else None
    except Exception:
        return None
