"""A console with no window for the app process, made before the first terminal starts.

pywinpty's ConPTY backend needs the calling process to have a console. When it has none (pythonw from source, the
windowed Gyrus.exe) it calls AllocConsole and then hides the new window with ShowWindow, but by then Windows
has already shown it: a blank white console window flashes over the app every launch, as the restored tiles start
their terminals. If the process already has a console, AllocConsole fails and pywinpty skips all of that, so this
gives the process one that never has a window.
"""

import ctypes
import subprocess
import sys
import threading
import time

ALLOC_CONSOLE_MODE_NO_WINDOW = 2  # ALLOC_CONSOLE_MODE, Windows 11 24H2+ (AllocConsoleWithOptions)
CREATE_NO_WINDOW = 0x08000000
ATTACH_TRIES = 50

_lock = threading.Lock()  # two tiles starting at once allocate one console


class _AllocOptions(ctypes.Structure):
    _fields_ = [("mode", ctypes.c_int), ("useShowWindow", ctypes.c_int), ("showWindow", ctypes.c_ushort)]


def _has_console(kernel32) -> bool:
    procs = (ctypes.c_ulong * 4)()
    return kernel32.GetConsoleProcessList(procs, 4) > 0


def _alloc_no_window(kernel32) -> bool:
    """AllocConsoleWithOptions(NO_WINDOW). False when the call doesn't exist (older Windows) or fails."""
    try:
        alloc = kernel32.AllocConsoleWithOptions
    except AttributeError:
        return False
    alloc.restype = ctypes.c_long  # HRESULT
    result = ctypes.c_int(0)
    return alloc(ctypes.byref(_AllocOptions(ALLOC_CONSOLE_MODE_NO_WINDOW, 0, 0)), ctypes.byref(result)) >= 0


def _attach_hidden(kernel32, popen, sleep=time.sleep) -> bool:
    """Older Windows: start a helper in a console made with CREATE_NO_WINDOW (it has no window), attach to that
    console, then end the helper. The console stays while this process is attached. The helper's console takes a
    moment to come up (AttachConsole fails with ERROR_INVALID_HANDLE until then), so try for up to a second."""
    try:
        helper = popen(["cmd.exe", "/q", "/k"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    except OSError:
        return False
    try:
        for _ in range(ATTACH_TRIES):
            if kernel32.AttachConsole(helper.pid):
                return True
            sleep(0.02)
        return False
    finally:
        try:
            helper.kill()
        except OSError:
            pass


def ensure_windowless_console(kernel32=None, popen=subprocess.Popen, sleep=time.sleep) -> str:
    """Give the process a console without a window if it has none. Returns what happened: "skipped" (not
    Windows), "existing" (it already had a console), "no-window" (AllocConsoleWithOptions), "attached" (the helper
    fallback) or "failed" (pywinpty will flash its console as before). Never raises."""
    with _lock:
        if kernel32 is None:
            if sys.platform != "win32":
                return "skipped"
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        try:
            if _has_console(kernel32):
                return "existing"
            if _alloc_no_window(kernel32):
                outcome = "no-window"
            elif _attach_hidden(kernel32, popen, sleep):
                outcome = "attached"
            else:
                return "failed"
        except Exception:
            return "failed"
        return outcome
