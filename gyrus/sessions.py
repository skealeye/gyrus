"""Restore file (open terminals), ran log (Claude session ids that have run) and app prefs (close behavior) as small JSON files.

Writes are atomic and, like LayoutStore, refuse to replace a file that exists but can't be read right now.
"""

import json
import threading
from pathlib import Path

from gyrus import jsonio

RAN_LIMIT = 1000
CLOSE_CHOICES = ("ask", "keep", "close")

_STR_OR_NONE = ("claudeId", "model", "effort")


def _int(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and x >= 0 else None


def valid_session(x) -> dict | None:
    """A checked copy of one restore record (extra keys stripped, missing optional keys defaulted), or None."""
    if not isinstance(x, dict):
        return None
    cwd, name = x.get("cwd"), x.get("name")
    if not isinstance(cwd, str) or not cwd or not isinstance(name, str):
        return None
    out = {"cwd": cwd, "name": name}
    for k in _STR_OR_NONE:
        v = x.get(k)
        if v is not None and not isinstance(v, str):
            return None
        out[k] = v
    slot = x.get("slot")
    if slot is not None and _int(slot) is None:
        return None
    out["slot"] = slot
    for k in ("verbose", "minimized", "pinned"):
        v = x.get(k, False)
        if not isinstance(v, bool):
            return None
        out[k] = v
    rec = {k: out[k] for k in ("cwd", "name", "claudeId", "model", "effort", "verbose", "slot", "minimized", "pinned")}
    # A sleeping tab (v1.0.37): kept asleep across restarts, never spawned by the restore. sleptAt is Unix ms.
    asleep = x.get("asleep", False)
    if not isinstance(asleep, bool):
        return None
    if asleep:
        at = x.get("sleptAt")
        if at is not None and (isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0):
            return None
        rec["asleep"], rec["sleptAt"] = True, at
    # Auto-resume (v1.0.43) is on unless a record says false; only that is written.
    auto = x.get("autoResume", True)
    if not isinstance(auto, bool):
        return None
    if not auto:
        rec["autoResume"] = False
    return rec


def _clean_sessions(items) -> list[dict]:
    if not isinstance(items, list):
        return []
    return [v for v in map(valid_session, items) if v is not None]


class _JsonFile:
    """Shared read/write rules: missing or corrupt reads as nothing, unreadable raises OSError, writes are atomic."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()  # pywebview calls arrive on worker threads

    def _read(self, backup: bool = False):
        """Parsed JSON, or None when the file is missing or corrupt (a corrupt one is kept as .bak when backup is set:
        the caller is about to rewrite it). OSError when it exists but can't be read."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except UnicodeDecodeError:
            if backup:
                jsonio.backup_corrupt(self.path)
            return None
        try:
            return json.loads(text)
        except Exception:  # corrupt or deeply nested (RecursionError)
            if backup:
                jsonio.backup_corrupt(self.path)
            return None

    def _write(self, data) -> None:
        """Atomic write. The caller has read first, so an unreadable file has already raised."""
        jsonio.write_json_atomic(self.path, data)


class SessionStore(_JsonFile):
    def load(self) -> dict:
        """{"sessions": [...]}. A missing or corrupt file reads as empty; one that exists but can't be read right now
        (a lock, antivirus) raises OSError, so nobody saves an empty list over it."""
        with self._lock:
            data = self._read()
        return {"sessions": _clean_sessions(data.get("sessions") if isinstance(data, dict) else None)}

    def save(self, sessions: list[dict]) -> None:
        """Validate and write atomically. Raises OSError, leaving the old file as it was, when the write fails or the
        existing file can't be read (it may hold sessions this run never saw)."""
        clean = _clean_sessions(sessions)
        with self._lock:
            self._read(backup=True)
            self._write({"sessions": clean})


class RanLog(_JsonFile):
    def __init__(self, path: Path, limit: int = RAN_LIMIT):
        super().__init__(path)
        self.limit = limit

    def _ids(self, backup: bool = False) -> list[str]:
        data = self._read(backup)
        ids = data.get("ids") if isinstance(data, dict) else None
        out: list[str] = []
        for i in ids if isinstance(ids, list) else []:
            if isinstance(i, str) and i not in out:
                out.append(i)
        return out

    def add(self, cid: str) -> None:
        """Move cid to newest, drop the oldest beyond the limit. Raises OSError when the file can't be read or written."""
        with self._lock:
            ids = [i for i in self._ids(backup=True) if i != cid] + [cid]
            self._write({"ids": ids[-self.limit:]})

    def ids(self) -> set[str]:
        with self._lock:
            try:
                return set(self._ids())
            except OSError:
                return set()


class AppPrefs(_JsonFile):
    def on_close(self) -> str:
        with self._lock:
            try:
                data = self._read()
            except OSError:
                return "ask"
        v = data.get("onClose") if isinstance(data, dict) else None
        return v if v in CLOSE_CHOICES else "ask"

    def set_on_close(self, v: str) -> None:
        if v not in CLOSE_CHOICES:
            return
        with self._lock:
            data = self._read(backup=True)
            data = dict(data) if isinstance(data, dict) else {}
            data["onClose"] = v
            self._write(data)
