"""One Gyrus at a time: the running copy records where its hub listens, a second launch hands its folder over."""

import json
import os
import time
from pathlib import Path

from websockets.sync.client import connect


def write_instance(path: Path, port: int, token: str, pid: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"port": port, "token": token, "pid": pid}), encoding="utf-8")
    os.replace(tmp, path)


def read_instance(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def clear_instance(path: Path, pid: int) -> None:
    info = read_instance(path)
    if info is not None and info.get("pid") == pid:
        try:
            path.unlink()
        except OSError:
            pass


GYRUS_IMAGES = ("gyrus.exe", "python.exe", "pythonw.exe")  # what a running Gyrus's process image can be


def pid_is_gyrus(pid) -> bool:
    """True if a live process with this id runs Gyrus (Gyrus.exe, or python for a source run). A pid a crashed
    Gyrus left in instance.json and Windows has since reused fails this. Unknown or unreadable: False."""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                   ctypes.POINTER(wintypes.DWORD))
        pid = int(pid)
        if pid <= 0 or pid > 0xFFFFFFFF:
            return False
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
                return False
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return False
            return os.path.basename(buf.value).lower() in GYRUS_IMAGES
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return False


def live_instance(path: Path) -> dict | None:
    """The recorded instance, if its process is alive and is Gyrus; a file a crash left behind is no instance."""
    info = read_instance(path)
    return info if info is not None and pid_is_gyrus(info.get("pid")) else None


def hand_off_when_ready(read, hand, *, timeout: float = 15.0, interval: float = 0.1, alive=None,
                        now=time.monotonic, sleep=time.sleep) -> bool:
    """A second launch found the app mutex held: the first Gyrus is running or still starting (it writes
    instance.json only once its hub listens). Poll read() for a live instance and hand(info) to it, for at most
    timeout. True once handed off; False if no live Gyrus took it (then the caller starts as the app itself)."""
    alive = alive or (lambda info: pid_is_gyrus(info.get("pid")))
    deadline = now() + timeout
    while True:
        info = read()
        if info is not None and alive(info) and hand(info):
            return True
        if now() >= deadline:
            return False
        sleep(interval)


def hand_off(info: dict, folder: str | None, timeout: float = 2.0) -> bool:
    """Ask the running Gyrus to come to the front (and open folder, if given). False if it doesn't answer
    within timeout, counted over the whole exchange."""
    deadline = time.monotonic() + timeout
    try:
        url = f"ws://127.0.0.1:{int(info['port'])}/?token={info['token']}"
        with connect(url, open_timeout=timeout, close_timeout=min(timeout, 0.5)) as ws:
            ws.send(json.dumps({"t": "open_folder", "cwd": folder}))
            while (left := deadline - time.monotonic()) > 0:
                msg = json.loads(ws.recv(timeout=left))
                if isinstance(msg, dict) and msg.get("t") == "open_folder_ok":
                    return True
    except Exception:
        pass
    return False


def _user32():
    import ctypes
    return ctypes.windll.user32


def allow_foreground(pid, allow=None) -> None:
    """Let the running copy raise its window: only the process in the foreground may grant that. Never raises."""
    try:
        (allow or _user32().AllowSetForegroundWindow)(int(pid))
    except Exception:
        pass


def hand_off_to(info: dict, folder: str | None, *, allow=None, send=None) -> bool:
    """hand_off, after granting the running copy the right to take the foreground."""
    allow_foreground(info.get("pid"), allow)
    return (send or hand_off)(info, folder)


def window_handle(w) -> int:
    return int(w.native.Handle.ToInt64())


def front_window(w, *, minimized=None, foreground=None) -> None:
    """Bring a window forward: restore it only when minimized (restore() would un-maximize), show, then raise it."""
    if w is None:
        return
    handle = lambda: window_handle(w)
    try:
        iconic = (minimized or (lambda: bool(_user32().IsIconic(handle()))))()
    except Exception:
        iconic = True  # can't tell: restoring is the safe way to make it visible
    if iconic:
        w.restore()
    w.show()
    try:
        (foreground or (lambda: _user32().SetForegroundWindow(handle())))()
    except Exception:
        pass
