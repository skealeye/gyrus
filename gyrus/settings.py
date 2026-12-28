"""User settings (settings.json): a flat JSON object of top-level keys. Unknown keys are kept as they are."""

import json
import re
import threading
from pathlib import Path

from gyrus import jsonio


class SettingsStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()  # pywebview calls arrive on worker threads

    def load(self) -> dict:
        """The stored settings. A missing or corrupt file reads as {}; a file that exists but can't be read right now
        (a lock, antivirus) raises OSError, so nobody saves defaults over it."""
        with self._lock:
            data, _ = self._read()
            return data

    def _read(self) -> tuple[dict, bool]:
        """(data, corrupt). Raises OSError when the file exists but can't be read."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}, False
        except UnicodeDecodeError:
            return {}, True
        try:
            data = json.loads(text)
        except Exception:  # corrupt or deeply nested (RecursionError)
            return {}, True
        return (data, False) if isinstance(data, dict) else ({}, True)

    def update(self, patch: dict) -> dict:
        """Shallow-merge patch into the stored settings (a None value deletes the key), write atomically and return
        what is stored. Raises OSError, leaving the file as it was, when the write fails or when the existing file is
        unreadable or corrupt (it may hold settings this run never saw)."""
        with self._lock:
            data, corrupt = self._read()
            if corrupt:
                raise OSError(f"{self.path} exists but can't be parsed; not overwriting it")
            for k, v in patch.items():
                if v is None:
                    data.pop(k, None)
                else:
                    data[k] = v
            jsonio.write_json_atomic(self.path, data)
            return data


def load_with_migration(store: SettingsStore, app_prefs) -> dict:
    """Load settings; if onClose is absent, copy it once from the old app.json prefs (app_prefs.on_close()).
    app.json is left untouched. An unreadable settings file raises OSError."""
    data = store.load()
    if "onClose" not in data and app_prefs is not None:
        old = app_prefs.on_close()
        if old != "ask":  # "ask" is the default; nothing to carry over
            try:
                data = store.update({"onClose": old})
            except OSError:
                pass  # retried at the next launch
    return data


DEFAULT_WINDOW_BACKGROUND = "#0c0d10"
_HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")


def window_background(data) -> str:
    """The native window's color before the page paints: the page color the frontend saved (windowBackground) when it
    is a valid #rrggbb, else the dark default."""
    v = data.get("windowBackground") if isinstance(data, dict) else None
    return v if isinstance(v, str) and _HEX6.match(v) else DEFAULT_WINDOW_BACKGROUND


def startup_window_background(store: SettingsStore, app_prefs) -> str:
    """Loads settings at launch (with the onClose migration) and returns the window background. An unreadable
    settings file gives the default, and nothing is written over it."""
    try:
        data = load_with_migration(store, app_prefs)
    except OSError:
        data = {}
    return window_background(data)
