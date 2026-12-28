"""Saved field layouts and placement (custom layouts, active layout, sideline state, swap-out, fill empty slots, slots, pins) as a small JSON file.

Validation mirrors validLayout in web/src/layout/layouts.ts.
"""

import json
import math
import os
import re
import threading
from pathlib import Path

from gyrus import jsonio

MAX_TRACKS = 6
MIN_FR = 0.2
MAX_FR = 20
TRACK_MIN_FR = 0.02  # dragged divider sizes may go lower than a layout's MIN_FR: TRACK_MIN_FR in web/src/layout/resize.ts
MAX_NAME = 40
BUILTIN_IDS = ("auto", "side", "stacked", "quad", "main2", "qbs", "priority")  # same ids as BUILTINS in layouts.ts


def _defaults() -> dict:
    return {"custom": [], "active": "auto", "sidelineOpen": True, "swapOut": "auto", "fill": True, "trackFr": {}, "slots": {}, "pinned": []}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x):
    """An integer value (3 or 3.0, like JS Number.isInteger) as int, else None."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    if isinstance(x, float) and not (math.isfinite(x) and x.is_integer()):
        return None
    return int(x)


def _tracks(x, lowest: float = MIN_FR):
    if not isinstance(x, list) or not 1 <= len(x) <= MAX_TRACKS:
        return None
    return list(x) if all(_num(n) and lowest <= n <= MAX_FR for n in x) else None


_TRACK_KEY = re.compile(r"(.+)\|(?:cols|rows):([1-6])")  # "<layoutId>|cols:<count>", as trackKey in layout/resize.ts


def _track_fr(x, known: set) -> dict:
    """Dragged divider sizes: only keys of a layout that exists, whose weights match the count in the key."""
    out: dict = {}
    if not isinstance(x, dict):
        return out
    for k, v in x.items():
        m = _TRACK_KEY.fullmatch(k) if isinstance(k, str) else None
        if m and m.group(1) in known and (t := _tracks(v, TRACK_MIN_FR)) is not None and len(t) == int(m.group(2)):
            out[k] = t
    return out


def _overlap(a: dict, b: dict) -> bool:
    return a["c"] < b["c"] + b["cs"] and b["c"] < a["c"] + a["cs"] and a["r"] < b["r"] + b["rs"] and b["r"] < a["r"] + a["rs"]


def valid_layout(x) -> dict | None:
    """A checked copy of a custom layout (zones sorted row then column), or None if it breaks any limit."""
    if not isinstance(x, dict):
        return None
    lid, name = x.get("id"), x.get("name")
    if not isinstance(lid, str) or not lid.startswith("c-") or not isinstance(name, str):
        return None
    name = name.strip()
    if not 1 <= len(name.encode("utf-16-le", "surrogatepass")) // 2 <= MAX_NAME:  # JS length counts UTF-16 units
        return None
    cols, rows = _tracks(x.get("cols")), _tracks(x.get("rows"))
    raw_zones = x.get("zones")
    if cols is None or rows is None or not isinstance(raw_zones, list) or not raw_zones:
        return None
    zones: list[dict] = []
    for raw in raw_zones:
        if not isinstance(raw, dict):
            return None
        vals = [_int(raw.get(k)) for k in ("c", "r", "cs", "rs")]
        if any(v is None for v in vals):
            return None
        c, r, cs, rs = vals
        if c < 0 or r < 0 or cs < 1 or rs < 1 or c + cs > len(cols) or r + rs > len(rows):
            return None
        zone = {"c": c, "r": r, "cs": cs, "rs": rs}
        if any(_overlap(o, zone) for o in zones):
            return None
        zones.append(zone)
    zones.sort(key=lambda q: (q["r"], q["c"]))
    return {"id": lid, "name": name, "cols": cols, "rows": rows, "zones": zones}


def _clean(data) -> dict:
    out = _defaults()
    if not isinstance(data, dict):
        return out
    custom = data.get("custom")
    if isinstance(custom, list):
        out["custom"] = [v for v in map(valid_layout, custom) if v is not None]
    active = data.get("active")
    if isinstance(active, str) and (active in BUILTIN_IDS or any(c["id"] == active for c in out["custom"])):
        out["active"] = active
    if data.get("swapOut") == "manual":
        out["swapOut"] = "manual"
    if isinstance(data.get("sidelineOpen"), bool):
        out["sidelineOpen"] = data["sidelineOpen"]
    if isinstance(data.get("fill"), bool):  # "Fill empty slots"
        out["fill"] = data["fill"]
    out["trackFr"] = _track_fr(data.get("trackFr"), set(BUILTIN_IDS) | {c["id"] for c in out["custom"]})
    slots = data.get("slots")
    if isinstance(slots, dict):
        for k, v in slots.items():
            n = _int(v)
            if isinstance(k, str) and n is not None and n >= 0:
                out["slots"][os.path.normcase(k)] = n
    pinned = data.get("pinned")
    if isinstance(pinned, list):
        for k in pinned:
            if isinstance(k, str) and (key := os.path.normcase(k)) not in out["pinned"]:
                out["pinned"].append(key)
    return out


class LayoutStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()  # pywebview calls arrive on worker threads

    def load(self) -> dict:
        """The full state with defaults filled in. A missing, corrupt or pathological file reads as defaults; a file
        that exists but can't be read right now (a lock, antivirus) raises OSError, so nobody saves defaults over it."""
        with self._lock:
            return self._load()

    def _load(self) -> dict:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return _defaults()
        try:
            return _clean(json.loads(text))
        except Exception:  # corrupt, wrong shape or deeply nested (RecursionError): defaults
            return _defaults()

    def save(self, state: dict) -> dict:
        """Validate, write atomically and return what was stored. Raises OSError, leaving the old file as it was, when
        the write fails or when the existing file can't be read (it may hold layouts this run never saw)."""
        clean = _clean(state)
        with self._lock:
            try:
                json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
            except ValueError:  # readable but corrupt (or bad UTF-8): overwriting is fine, after keeping a copy
                jsonio.backup_corrupt(self.path)
            jsonio.write_json_atomic(self.path, clean)
        return clean
