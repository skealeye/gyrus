"""App identity and per-user data location. Rename the app here only."""

import os
from pathlib import Path

APP_ID = "Gyrus"
APP_NAME = "Gyrus"


LEGACY_APP_IDS = ("Codemander", "Mainframe")  # data folders this app used before it was Gyrus, newest first; migrate.py copies one once


def appdata_root() -> Path:
    return Path(os.environ["APPDATA"])


def data_dir() -> Path:
    """Return %APPDATA%/<APP_ID>, creating it if needed (never resolve(): mapped drives can be network shares)."""
    path = appdata_root() / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def setup_logging(directory: Path | None = None) -> Path | None:
    """Send the app's log (logging under "gyrus") to gyrus.log in the data dir, kept to ~1 MB x 2: the app runs windowless,
    so there is no console to read. Returns the file, or None if it couldn't be opened (not fatal)."""
    import logging
    from logging.handlers import RotatingFileHandler
    try:
        path = (directory or data_dir()) / "gyrus.log"
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("gyrus")
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return path


def set_taskbar_identity(setter=None) -> bool:
    """Give the process its own AppUserModelID so the taskbar shows Gyrus's icon and groups its windows, instead of
    filing them under python.exe. Call before the window exists. False if it couldn't be set (not fatal)."""
    import sys
    if setter is None:
        if sys.platform != "win32":
            return False
        import ctypes
        setter = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
    try:
        return setter(f"{APP_ID}.{APP_ID}") == 0
    except (OSError, AttributeError):
        return False


APP_MUTEX = "GyrusAppMutex"  # the installer's AppMutex (packaging/gyrus.iss): it asks to close us


ERROR_ALREADY_EXISTS = 183


def _create_named_mutex_ex(name: str) -> tuple[int, bool]:
    """(handle, whether another process had already made the mutex). 0 as the handle if it couldn't be made."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    ctypes.set_last_error(0)
    handle = k32.CreateMutexW(None, False, name) or 0
    return handle, bool(handle) and ctypes.get_last_error() == ERROR_ALREADY_EXISTS


def _create_named_mutex(name: str) -> int:
    return _create_named_mutex_ex(name)[0]


def claim_app_mutex(name: str = APP_MUTEX, creator=None) -> tuple[int, bool]:
    """Create (or open) the named mutex: it is the installer's AppMutex and the one-instance gate. Returns
    (handle, existed): existed means another Gyrus made it first, so this launch only hands off to it. Keep the
    handle for the life of the process; the system closes it when the process ends. (0, False) if it couldn't be
    made (the app still runs, without the gate)."""
    try:
        return (creator or _create_named_mutex_ex)(name)
    except OSError:
        return 0, False


_claim: tuple[int, bool] | None = None  # this process's claim on APP_MUTEX, made once


def claim_instance(argv=None, *, creator=None) -> tuple[int, bool] | None:
    """Claim APP_MUTEX for this process, once; later calls return the same answer. Called first thing in the
    entry point, before the splash and the imports, so two near-simultaneous launches can't both think they are
    first. None, without claiming, for the installer's --integration call and the splash child (neither is the app)."""
    global _claim
    if _claim is None:
        import sys
        argv = sys.argv if argv is None else argv
        if sys.platform != "win32" or argv[1:2] in (["--integration"], ["--splash"]):
            return None
        _claim = claim_app_mutex(creator=creator)
    return _claim


def claimed() -> tuple[int, bool] | None:
    """This process's claim, if it has made one: (handle, another Gyrus already held the mutex)."""
    return _claim
