"""One-time copy of the old data folder (Codemander's, else Mainframe's) to Gyrus's. Runs at startup, before any store
opens. The old folder is never changed beyond a note and never deleted."""

import fnmatch
import logging
import os
import secrets
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Sequence

from gyrus.instance import read_instance

NOTE_NAME = "MOVED-TO-GYRUS.txt"
_OLD_NOTES = ("MOVED-TO-CODEMANDER.txt",)  # the note the Mainframe -> Codemander copy left in a Mainframe folder
MARKER_NAME = ".migrated"
_SKIP = ("instance.json", "*.lock")  # a running old copy's handoff files must never leak into the new folder
STILL_OPEN = ("Codemander (or Mainframe) is still open. Close it, then start Gyrus again to bring your sessions "
              "and settings over.")
COPY_FAILED = ("Gyrus couldn't bring over your Codemander data. Close any open Codemander, Mainframe or Gyrus windows "
               "and try again.")
MIGRATION_MUTEX = "Local\\GyrusMigration"  # one copy at a time: a second first launch waits for the first
LOCK_WAIT_MS = 120_000
_TEMP = ".migrating"
log = logging.getLogger(__name__)


def _skipped(name: str) -> bool:
    return any(fnmatch.fnmatch(name.lower(), p) for p in _SKIP)


def _has_data(folder: Path) -> bool:
    """A folder with something in it besides our own notes, marker, handoff files and copy temps."""
    try:
        return folder.is_dir() and any(not _skipped(c.name) and c.name not in (NOTE_NAME, MARKER_NAME, *_OLD_NOTES)
                                       and not _is_temp(c.name) for c in folder.iterdir())
    except OSError:
        return False


def pick_old(candidates: Sequence[Path]) -> Path | None:
    """The folder to bring over: the first of `candidates` (newest app name first) that holds data. Never merges two:
    the newer one already holds whatever it took from the older, minus what the user deleted since."""
    return next((c for c in candidates if _has_data(c)), None)


def _is_temp(name: str) -> bool:
    """A copy in progress, or one a crash left behind: `<name>.migrating-<pid>-<random>` (or the old fixed name)."""
    return name.endswith(_TEMP) or (_TEMP + "-") in name


def _temp_for(dest: Path) -> Path:
    """A temp sibling no other process can be using: its name carries this pid and a random part."""
    return dest.with_name(f"{dest.name}{_TEMP}-{os.getpid()}-{secrets.token_hex(4)}")


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def _sweep_temps(root: Path) -> None:
    """Delete temps a crashed copy left in root. Only call while holding the migration lock: then none are live."""
    if not root.is_dir():
        return
    for child in list(root.iterdir()):
        if _is_temp(child.name):
            _remove(child)
        elif child.is_dir() and not child.is_symlink():
            _sweep_temps(child)


def _copy_item(src: Path, dest: Path) -> None:
    """Copy one file or folder to dest through a temp sibling, so a half copy never looks complete."""
    tmp = _temp_for(dest)
    try:
        if src.is_dir():
            shutil.copytree(src, tmp, ignore=lambda _d, names: [n for n in names if _skipped(n) or _is_temp(n)])
        else:
            shutil.copy2(src, tmp)
        tmp.rename(dest)
    except BaseException:
        _remove(tmp)
        raise


def _merge(src: Path, dest: Path) -> None:
    """Copy what dest lacks; a folder that exists on both sides is merged item by item. Never overwrites."""
    if not dest.exists():
        _copy_item(src, dest)
    elif src.is_dir() and dest.is_dir():
        for child in src.iterdir():
            if not _skipped(child.name) and not _is_temp(child.name):
                _merge(child, dest / child.name)


def migrate_data(old: Path, new: Path) -> str:
    """Bring `old` into `new` once. Returns "copied", "skipped-exists" (already marked done), "no-old" or "failed".

    Anything already in `new` is kept as is. The marker is written only after everything is copied, so an error
    retries on the next start."""
    if (new / MARKER_NAME).exists():
        return "skipped-exists"
    if not old.is_dir():
        return "no-old"
    try:
        new.mkdir(parents=True, exist_ok=True)
        _sweep_temps(new)
        for src in old.iterdir():
            # a Codemander folder holds its own marker: copying it would mark this copy done before it is
            if _skipped(src.name) or src.name in (NOTE_NAME, MARKER_NAME, *_OLD_NOTES) or _is_temp(src.name):
                continue
            _merge(src, new / src.name)
        (new / MARKER_NAME).write_text("", encoding="utf-8")
    except OSError:
        log.exception("could not copy %s to %s; will retry at the next start", old, new)
        return "failed"
    try:
        (old / NOTE_NAME).write_text(
            f"Gyrus (formerly Codemander and Mainframe) copied your data to:\n{new}\n\n"
            "This folder is kept as a backup. Gyrus no longer reads or changes it.\n"
            "You can delete it once you are happy with the new one.\n", encoding="utf-8")
    except OSError:
        log.exception("could not write the note in %s", old)
    return "copied"


def pid_alive(pid) -> bool:
    """True if a process with this id is running (Windows). Unknown or unreadable: False."""
    try:
        import ctypes
        pid = int(pid)
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    except Exception:
        return False


def message_box(text: str) -> None:
    from gyrus import splash
    splash.close()  # the startup splash is topmost: it would sit on top of this box
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Gyrus", 0x40)  # MB_ICONINFORMATION
    except Exception:
        log.warning(text)


def tcp_answers(port, timeout: float = 0.3) -> bool:
    """True if something accepts a connection on 127.0.0.1:port."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except (OSError, ValueError, TypeError):
        return False


def pid_is_python(pid) -> bool:
    """True if the process runs python.exe or pythonw.exe (Windows). Unknown: False."""
    try:
        import ctypes
        from ctypes import wintypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and Path(buf.value).name.lower() in ("python.exe", "pythonw.exe")
    except Exception:
        return False


@contextmanager
def migration_lock(name: str = MIGRATION_MUTEX, wait_ms: int = LOCK_WAIT_MS):
    """Hold a named mutex for the copy. Yields True once held (also when its last owner died mid-copy: the copy is
    safe to redo), False if another process kept it past wait_ms. If the mutex can't be made at all, runs unlocked."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k32.ReleaseMutex.argtypes = (wintypes.HANDLE,)
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = k32.CreateMutexW(None, False, name)
    if not handle:
        log.warning("could not create the migration mutex (error %s); copying without it", ctypes.get_last_error())
        yield True
        return
    try:
        got = k32.WaitForSingleObject(handle, wait_ms) in (0, 0x80)  # WAIT_OBJECT_0, WAIT_ABANDONED
        try:
            yield got
        finally:
            if got:
                k32.ReleaseMutex(handle)
    finally:
        k32.CloseHandle(handle)


def migrate_at_startup(old: Path | Sequence[Path], new: Path, *, alive=pid_alive, notify=message_box,
                       hub_answers=tcp_answers, image_ok=pid_is_python, lock=migration_lock) -> bool:
    """Migrate unless an old copy (Codemander or Mainframe) is still open. False means: tell the user and exit without
    starting. `old` is one folder or several, newest app name first; the first one with data is copied.

    Open means its recorded pid is alive and its hub answers on the recorded port (a stale file with a reused pid
    does not count). With no port recorded, the pid must run python instead. Only one process copies at a time; a
    second one waits and then finds the marker. A copy that fails (or a wait that times out) never starts the app on
    a partial folder: the user is told and the next start retries."""
    if (new / MARKER_NAME).exists():
        return True
    with lock(MIGRATION_MUTEX) as got:
        if not got:
            notify(COPY_FAILED)
            return False
        if (new / MARKER_NAME).exists():  # another first launch finished while this one waited
            return True
        olds = [old] if isinstance(old, Path) else list(old)
        for folder in olds:  # any old copy still running blocks it, whichever folder is copied
            info = read_instance(folder / "instance.json")
            if info is not None and alive(info.get("pid")):
                port = info.get("port")
                if (hub_answers(port) if port is not None else image_ok(info.get("pid"))):
                    notify(STILL_OPEN)
                    return False
        source = pick_old(olds)
        if source is not None and migrate_data(source, new) == "failed":
            notify(COPY_FAILED)
            return False
    return True
