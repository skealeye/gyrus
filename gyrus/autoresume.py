"""Auto-resume after a usage limit (v1.0.43): the pure rules the hub follows. No I/O, no clock of its own.

Claude Code continues a limited session itself at the reset ("automatic continue"). Gyrus shows the wait on the tile,
and covers the cases where Claude Code gives up (the PC slept through the reset, or the reset is more than 24 h away):
at the reset it types "resume" and Enter, but only into an idle session with an empty prompt.
"""

import re

from gyrus.usage import Limits

GRACE_SECONDS = 60.0  # after the reset, so the server has surely lifted the limit before Gyrus types
FULL_PCT = 100.0  # a window at this use is the one holding the session back
LIMIT_ERRORS = ("rate_limit",)  # StopFailure's error for a usage limit; other errors never resume
NOTICES = {"quota_auto_resume_fired": "fired", "quota_auto_resume_stale": "stale",
           "quota_auto_resume_disabled": "disabled"}
FREE_STATES = ("idle", "your_turn")

# Claude Code's wait: "Usage limit reached · set to continue automatically at 3:45pm" or
# "Continuing automatically at 3:45pm · esc to cancel". The bare "Continuing automatically" (nothing after it) is the
# continue itself starting, not the wait.
_WAIT_LINE = re.compile(r"continu(?:e|ing) automatically\s+\S", re.IGNORECASE)


def is_limit_stop(event: dict) -> bool:
    """A turn ended by the usage limit (StopFailure with a rate-limit error)."""
    return event.get("hook_event_name") == "StopFailure" and event.get("error") in LIMIT_ERRORS


def notice(event: dict) -> str | None:
    """Claude Code's own automatic continue reporting in: "fired", "stale", "disabled", or None."""
    if event.get("hook_event_name") != "Notification":
        return None
    return NOTICES.get(event.get("notification_type"))


def reset_at(limits: Limits | None, now: float) -> float | None:
    """When the limit holding the session back lifts (Unix seconds), from Gyrus's last known limits. The window at
    100 % (both: the later one, since both must lift); with none at 100 % (a stale reading), the soonest reset still
    ahead. None when nothing is known."""
    if limits is None:
        return None
    windows = [w for w in (limits.five_hour, limits.seven_day) if w is not None and w.get("resets_at") is not None]
    full = [w["resets_at"] for w in windows if w["pct"] >= FULL_PCT]
    if full:
        return max(full)
    ahead = [w["resets_at"] for w in windows if w["resets_at"] > now]
    return min(ahead) if ahead else None


def fallback_at(reset: float | None, now: float) -> float | None:
    """When Gyrus types "resume": the grace after the reset, or after now when the reset is already past."""
    if reset is None:
        return None
    return max(reset, now) + GRACE_SECONDS


def waiting_on_screen(lines: list[str]) -> bool:
    """Claude Code's wait for the reset is drawn (it can be cancelled with Esc at an empty prompt)."""
    return any(_WAIT_LINE.search(line) for line in lines)


def blocked(state: str, prompt_empty: bool, mid_command: bool) -> str | None:
    """Why Gyrus can't type "resume" now: "busy" (Claude is working or asking, or a command is going in), "draft"
    (the user has text in the prompt), or None when it can."""
    if state not in FREE_STATES or mid_command:
        return "busy"
    if not prompt_empty:
        return "draft"
    return None
