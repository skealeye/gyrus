"""Shared file helpers for the app's small JSON stores: an atomic write, and a backup of a file about to be replaced."""

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

REPLACE_TRIES = 6
REPLACE_DELAY = 0.05  # first retry delay (doubles each time): antivirus or an indexer may hold the target briefly


def write_json_atomic(path: Path, data) -> None:
    """Write data as JSON so a reader sees the old file or the new one, never a partial one: a uniquely named temp file
    in the same folder (no clash with another writer), flushed and fsynced, then os.replace, retried a few times
    on PermissionError (Windows refuses while another process has the target open). The temp file never outlives a
    failure. Raises OSError, leaving the old file as it was."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(data))
            f.flush()
            os.fsync(f.fileno())
        delay = REPLACE_DELAY
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(delay)
                delay *= 2
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def backup_corrupt(path: Path) -> None:
    """Keep a copy of a file that can't be parsed (as <name>.bak) before it is replaced, so nothing is silently lost."""
    path = Path(path)
    try:
        if path.is_file():
            shutil.copyfile(path, path.with_name(path.name + ".bak"))
    except OSError:
        pass
