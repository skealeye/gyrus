"""Reads the hook spool that the bridge appends to, handing back only whole, valid records."""

import json
import time
from pathlib import Path

SPOOL_MAX_BYTES = 1024 * 1024  # a spool larger than this is emptied at startup


class SpoolTailer:
    """Tracks a byte offset into spool.jsonl; poll() returns the new complete JSON-object lines."""

    def __init__(self, path: Path, from_end: bool = True):
        self.path = path
        self._offset = self._size() if from_end else 0

    def _size(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0

    def poll(self) -> list[dict]:
        size = self._size()
        if size < self._offset:  # truncated or replaced
            self._offset = 0
        if size == self._offset:
            return []
        try:
            with open(self.path, "rb") as f:
                f.seek(self._offset)
                chunk = f.read()
        except OSError:
            return []
        end = chunk.rfind(b"\n") + 1  # leave a half-written last line for the next poll
        self._offset += end
        records = []
        for raw in chunk[:end].splitlines():
            try:
                record = json.loads(raw.decode("utf-8"))
            except ValueError:  # includes UnicodeDecodeError
                continue
            if isinstance(record, dict):
                records.append(record)
        return records


def rotate_spool(home: Path, max_bytes: int = SPOOL_MAX_BYTES, lock_timeout: float = 2.0) -> bool:
    """Empty a spool.jsonl over max_bytes. Only for the one running Gyrus, at startup: its hub tails from the end, so
    old records are never read again. Takes the same lock the hook processes append under (spool.lock), so no record
    is cut in half; a tailer that still holds an old offset restarts from 0 when it sees the file shrink. Returns True
    when it truncated, False when there was nothing to do or the lock couldn't be had (tried again next start)."""
    import msvcrt

    from gyrus.bridge import _lock

    spool = Path(home) / "spool.jsonl"
    try:
        if spool.stat().st_size <= max_bytes:
            return False
    except OSError:
        return False
    try:
        with open(Path(home) / "spool.lock", "ab") as lock:
            if not _lock(lock, time.monotonic() + lock_timeout):
                return False
            try:
                with open(spool, "r+b") as f:
                    f.truncate(0)
                return True
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        return False
