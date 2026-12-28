"""Most-recently-opened session folders, persisted as a small JSON list."""

import json
import os
import threading
from pathlib import Path

from gyrus import jsonio


class RecentFolders:
    def __init__(self, path: Path, limit: int = 10):
        self.path = Path(path)
        self.limit = limit
        self._lock = threading.Lock()  # add() runs on a worker thread, load() on the API's threads

    def load(self) -> list[str]:
        try:
            with self._lock:
                return self._read()
        except OSError:
            return []

    def _read(self, backup: bool = False) -> list[str]:
        """The saved list. A missing or corrupt file reads as empty (a corrupt one is kept as .bak when backup is set,
        as the caller is about to rewrite it); a file that exists but can't be read right now raises OSError."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except ValueError:  # includes a bad UTF-8 decode
            if backup:
                jsonio.backup_corrupt(self.path)
            return []
        if not isinstance(data, list):
            if backup:
                jsonio.backup_corrupt(self.path)
            return []
        return [x for x in data if isinstance(x, str)][: self.limit]

    def add(self, folder: str) -> None:
        """Move folder to the front. Raises OSError (leaving the file as it was) when it can't be read or written."""
        key = os.path.normcase(folder)
        with self._lock:
            items = [folder] + [f for f in self._read(backup=True) if os.path.normcase(f) != key]
            jsonio.write_json_atomic(self.path, items[: self.limit])
