"""Usage stats and account limits parsed from Claude Code status-line records."""

import json
import threading
from dataclasses import dataclass
from pathlib import Path

from gyrus import jsonio


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _str(v):
    return v if isinstance(v, str) and v else None


def _dig(d, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


@dataclass(frozen=True)
class SessionStats:
    model_id: str | None = None
    model_name: str | None = None
    effort: str | None = None
    tokens_in: float | None = None
    tokens_out: float | None = None
    context_pct: float | None = None
    cost_usd: float | None = None
    share_5h: float | None = None
    _last_5h: tuple | None = None  # (pct, resets_at) of the previous record; never sent to the UI


def _window(data, name):
    w = _dig(data, "rate_limits", name)
    if not isinstance(w, dict):
        return None
    pct, resets = _num(w.get("used_percentage")), _num(w.get("resets_at"))
    if pct is None:
        return None
    return {"pct": pct, "resets_at": resets}


def session_stats(data: dict, prev: SessionStats | None, others_worked: bool = False) -> SessionStats:
    """others_worked: another session was working since this session's previous record, so a rise in
    the account-wide 5-hour % can't be pinned on this one; it re-baselines without adding."""
    if not isinstance(data, dict):
        data = {}
    share = prev.share_5h if prev else None
    last = prev._last_5h if prev else None
    w = _window(data, "five_hour")
    if w is not None:
        cur = (w["pct"], w["resets_at"])
        if last is None or last[1] != cur[1]:
            share = 0.0
        elif not others_worked:
            share = (share or 0.0) + max(0.0, cur[0] - last[0])
        last = cur
    return SessionStats(
        model_id=_str(_dig(data, "model", "id")),
        model_name=_str(_dig(data, "model", "display_name")),
        effort=_str(_dig(data, "effort", "level")),
        tokens_in=_num(_dig(data, "context_window", "total_input_tokens")),
        tokens_out=_num(_dig(data, "context_window", "total_output_tokens")),
        context_pct=_num(_dig(data, "context_window", "used_percentage")),
        cost_usd=_num(_dig(data, "cost", "total_cost_usd")),
        share_5h=share,
        _last_5h=last,
    )


@dataclass(frozen=True)
class Limits:
    five_hour: dict | None
    seven_day: dict | None
    at: float


def limits_from(data: dict, at: float) -> Limits | None:
    five, seven = _window(data, "five_hour"), _window(data, "seven_day")
    if five is None and seven is None:
        return None
    return Limits(five, seven, at)


def merge_limits(new: Limits, cur: Limits | None) -> Limits:
    """v1.0.38: keep the freshest reading, not the highest. An idle session's status line keeps re-rendering an old
    rate_limits value: with no 5-hour window, or an older or lower one (the 5-hour % only climbs within a window).
    Such a reading is ignored whole. A fresh one is taken as is, weekly % included: the server does lower the weekly
    % mid-week (seen 91 -> 74 when a new 5-hour window began), so keeping the highest stuck the meter at 91."""
    def rank(lim):
        f = lim.five_hour
        return None if f is None or f["resets_at"] is None else (f["resets_at"], f["pct"])
    if cur is None:
        return new
    n, c = rank(new), rank(cur)
    if c is not None and (n is None or n < c):
        return Limits(cur.five_hour, cur.seven_day if cur.seven_day is not None else new.seven_day, new.at)
    return new


class LimitsStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()  # saved from a worker thread, loaded on the event loop

    def load(self) -> Limits | None:
        try:
            with self._lock:
                d = json.loads(self.path.read_text(encoding="utf-8"))
            at = _num(d.get("at"))
            if at is None:
                return None
            return Limits(_stored_window(d.get("five_hour")), _stored_window(d.get("seven_day")), at)
        except Exception:
            return None

    def save(self, limits: Limits) -> None:
        try:
            with self._lock:
                jsonio.write_json_atomic(self.path, {"five_hour": limits.five_hour, "seven_day": limits.seven_day,
                                                     "at": limits.at})
        except Exception:
            pass


def _stored_window(w):
    if not isinstance(w, dict) or _num(w.get("pct")) is None:
        return None
    return {"pct": w["pct"], "resets_at": _num(w.get("resets_at"))}
