"""Per-folder project settings (custom name, color, remote and verbose defaults), persisted as a small JSON file."""

import json
import os
import threading
from pathlib import Path

from gyrus import jsonio

SWATCHES = ["#4dabf7", "#69db7c", "#ffa94d", "#da77f2", "#ff8787", "#3bc9db", "#ffd43b", "#9aa1ad"]


class ProjectStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()  # pywebview calls arrive on worker threads

    def all(self) -> dict[str, dict]:
        """Saved settings keyed by normcase(folder). A missing or corrupt file reads as empty."""
        try:
            with self._lock:  # not while a writer is replacing the file
                return self._read()
        except OSError:
            return {}

    def _read(self, backup: bool = False) -> dict[str, dict]:
        """Like all(), but only a missing file or invalid JSON reads as empty; any other OSError propagates.
        backup: the caller is about to rewrite the file, so a corrupt one is first kept as .bak."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except ValueError:  # includes a bad UTF-8 decode
            if backup:
                jsonio.backup_corrupt(self.path)
            return {}
        if not isinstance(data, dict):
            if backup:
                jsonio.backup_corrupt(self.path)
            return {}
        out = {}
        for key, entry in data.items():
            if isinstance(entry, dict) and isinstance(entry.get("folder"), str):
                out[key] = {k: v for k, v in entry.items() if k == "folder" or (k in ("name", "color") and isinstance(v, str))
                            or (k in ("remote", "verbose") and isinstance(v, bool))}
        return out

    def set_name(self, folder: str, name: str | None) -> None:
        self._set(folder, "name", name)

    def set_color(self, folder: str, color: str | None) -> None:
        self._set(folder, "color", color)

    def set_remote(self, folder: str, remote: bool) -> None:
        self._set(folder, "remote", bool(remote))

    def set_verbose(self, folder: str, verbose: bool) -> None:
        self._set(folder, "verbose", bool(verbose))

    def _set(self, folder: str, field: str, value: str | bool | None) -> None:
        with self._lock:
            self._set_locked(folder, field, value)

    def _set_locked(self, folder: str, field: str, value: str | bool | None) -> None:
        data = self._read(backup=True)  # a transient read failure aborts the save instead of wiping every saved name/colour
        key = os.path.normcase(folder)
        entry = data.get(key, {"folder": folder})
        if value is not None and value != "":  # False is a real remote/verbose setting
            entry[field] = value
        else:
            entry.pop(field, None)
        if entry.keys() - {"folder"}:
            data[key] = entry
        else:
            data.pop(key, None)
        jsonio.write_json_atomic(self.path, data)
