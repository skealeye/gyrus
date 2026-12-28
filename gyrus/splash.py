"""The startup splash: a borderless window with the logo, up in a fraction of a second while the app loads.

Two halves in one file, both stdlib-only (the child runs as `python -I -S gyrus/splash.py ...`, or as
`Gyrus.exe --splash ...` in the bundle, so it can import nothing from the app):

* the app side (start_early / close): called at the very top of __main__, before the heavy imports. It skips the
  splash when another Gyrus already runs (that launch is a hand-off, not a start), creates a named event, and starts
  the child. Every failure is swallowed: the app starts the same without a splash.
* the child (child_main): a pure Win32 window made with ctypes (no tkinter, no WebView, no CLR), per-monitor DPI
  aware, on the monitor under the cursor, topmost, never activated (it can't take focus) and with no taskbar button
  (it is transient; the real window brings its own). It closes when the app sets the event, when the app process
  dies, or after TIMEOUT seconds, whichever comes first, so it can never be left behind.
"""

import os
import sys

TIMEOUT = 20.0  # seconds: the child always closes itself after this
APP_MUTEX = "GyrusAppMutex"  # held by a running Gyrus (gyrus.app.APP_MUTEX)
LOGICAL_ART_HEIGHT = 360  # px at 100% scaling
HEIGHTS = (360, 540, 720, 1080)  # the pre-rendered art (scripts/make_splash.py)
DEFAULT_BACKGROUND = "#0c0d10"  # gyrus.settings.DEFAULT_WINDOW_BACKGROUND
DISABLE_ENV = "GYRUS_NO_SPLASH"
TEXT_DARK = ("#e9ecef", "#909296")  # title, version: the dark themes' --bright and --muted
TEXT_LIGHT = ("#1f2328", "#57606a")  # the light themes'

_event = 0  # the handle of the event that closes the child (kept open for the life of the process)


# ---- pure helpers (unit-tested) ----

def hex_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def valid_color(value) -> bool:
    if not (isinstance(value, str) and len(value) == 7 and value[0] == "#"):
        return False
    try:
        int(value[1:], 16)
    except ValueError:
        return False
    return True


def is_light(color: str) -> bool:
    r, g, b = hex_rgb(color)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) > 140


def mix(a: str, b: str, t: float) -> str:
    ra, rb = hex_rgb(a), hex_rgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def palette(background: str) -> dict:
    """Panel, border, title and version colors for a window background (the saved page color)."""
    title, sub = TEXT_LIGHT if is_light(background) else TEXT_DARK
    return {"bg": background, "border": mix(background, title, 0.16), "title": title, "sub": sub}


def read_background(settings_path) -> str:
    """windowBackground from settings.json when it is a valid #rrggbb, else the dark default. Never raises."""
    try:
        import json
        with open(settings_path, encoding="utf-8") as f:
            value = json.load(f).get("windowBackground")
        return value if valid_color(value) else DEFAULT_BACKGROUND
    except Exception:
        return DEFAULT_BACKGROUND


def pick_height(scale: float) -> int:
    """The pre-rendered art height to use at a display scale: the smallest one that is not smaller than what is
    needed (shrinking keeps the blocks crisp better than stretching), else the largest."""
    want = LOGICAL_ART_HEIGHT * scale
    for h in HEIGHTS:
        if h >= want - 0.5:
            return h
    return HEIGHTS[-1]


def layout(scale: float, art_w: int, art_h: int, art_target_h: int) -> dict:
    """Physical-pixel geometry of the window. The art is drawn art_target_h tall (width keeps its ratio)."""
    px = lambda v: round(v * scale)  # noqa: E731
    width = px(440)
    dw = round(art_w * art_target_h / art_h)
    top = px(36)
    title_y = top + art_target_h + px(18)
    sub_y = title_y + px(42)
    return {"w": width, "h": sub_y + px(24) + px(32), "art_x": (width - dw) // 2, "art_y": top, "art_w": dw,
            "art_h": art_target_h, "title_y": title_y, "title_h": px(38), "title_px": px(30),
            "sub_y": sub_y, "sub_h": px(24), "sub_px": px(15)}


def parse_args(argv) -> dict:
    """`--key value` pairs (and the bare flag --no-window) to a dict; unknown or malformed items are ignored."""
    out, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-window":
            out["no_window"] = True
        elif a.startswith("--") and i + 1 < len(argv):
            out[a[2:]] = argv[i + 1]
            i += 1
        i += 1
    return out


def wait_loop(wait, pump, now, deadline: float) -> str:
    """Wait until something closes the splash. wait(ms) blocks up to ms and returns "event" (the app says close),
    "parent" (the app process ended), "message" (window messages to pump) or "timeout". Returns why it ended."""
    while True:
        left = deadline - now()
        if left <= 0:
            return "timeout"
        got = wait(max(1, int(left * 1000)))
        if got == "message":
            pump()
        elif got in ("event", "parent"):
            return got
        # "timeout" from the wait loops around to the deadline check


# ---- the app side ----

def event_name(pid: int) -> str:
    return f"Local\\GyrusSplash-{pid}"


def build_command(*, frozen: bool, executable: str, script: str, event: str, parent: int, version: str,
                  art_dir: str, settings: str, timeout: float = TIMEOUT) -> list[str]:
    args = ["--event", event, "--parent", str(parent), "--version", version, "--art", art_dir,
            "--settings", settings, "--timeout", str(timeout)]
    return [executable, "--splash", *args] if frozen else [executable, "-I", "-S", script, *args]


def _child_python() -> str:
    """The interpreter for the child: the base one (not the venv's redirecting launcher, which would start a
    second process), windowed, since the child needs no site-packages and must never open a console."""
    exe = getattr(sys, "_base_executable", None) or sys.executable
    d, name = os.path.split(exe)
    w = os.path.join(d, "pythonw.exe")
    return w if name.lower() == "python.exe" and os.path.isfile(w) else exe


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenMutexW.restype = wintypes.HANDLE
    k.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    k.CreateEventW.restype = wintypes.HANDLE
    k.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    k.SetEvent.argtypes = (wintypes.HANDLE,)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    return k


def another_instance_running() -> bool:
    """True when a Gyrus holds the app mutex: this launch will only hand off to it. Cheaper than reading
    instance.json (needs the websockets import) and true exactly as long as that process lives. Once this process
    has claimed the mutex itself (gyrus.app.claim_instance), the answer is that claim: it must not see its own."""
    from gyrus import app
    claim = app.claimed()
    if claim is not None:
        return claim[1]
    k = _kernel32()
    h = k.OpenMutexW(0x00100000, False, APP_MUTEX)  # SYNCHRONIZE
    if h:
        k.CloseHandle(h)
        return True
    return False


def start_early(argv=None, *, running=another_instance_running, spawn=None) -> bool:
    """Show the splash for this launch unless it is off, pointless (hand-off, --integration) or impossible.
    Call before anything heavy is imported. Returns whether a splash was started; never raises."""
    global _event
    argv = sys.argv if argv is None else argv
    try:
        if os.environ.get(DISABLE_ENV) or sys.platform != "win32" or argv[1:2] in (["--integration"], ["--splash"]):
            return False
        if running():
            return False
        from gyrus import __version__
        from gyrus.frozen import is_frozen, splash_dir
        k = _kernel32()
        name = event_name(os.getpid())
        handle = k.CreateEventW(None, True, False, name)  # manual-reset; the app holds it so the child can't miss it
        if not handle:
            return False
        cmd = build_command(frozen=is_frozen(), executable=sys.executable if is_frozen() else _child_python(),
                            script=os.path.abspath(__file__), event=name, parent=os.getpid(),
                            version=__version__, art_dir=str(splash_dir()),
                            settings=os.path.join(os.environ.get("APPDATA", ""), "Gyrus", "settings.json"))
        try:
            (spawn or _spawn)(cmd)
        except Exception:
            k.CloseHandle(handle)
            return False
        _event = handle
        return True
    except Exception:
        return False


def _spawn(cmd: list[str]) -> None:
    import subprocess
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, creationflags=0x08000000 | 0x00000200)  # CREATE_NO_WINDOW | NEW_PROCESS_GROUP


def close() -> None:
    """Tell the splash to go (the real window is up, or the app is leaving). Safe to call any time, any number of
    times, with or without a splash."""
    if not _event:
        return
    try:
        _kernel32().SetEvent(_event)
    except Exception:
        pass


# ---- the child ----

def child_main(argv) -> int:
    """Run the splash process. Always returns 0: a failing splash must not matter to anyone."""
    try:
        return _run(parse_args(argv))
    except Exception:
        return 0


def _run(cfg: dict) -> int:
    import time
    deadline = time.monotonic() + min(float(cfg.get("timeout", TIMEOUT)), 120.0)
    k = _kernel32()
    parent = k.OpenProcess(0x00100000, False, int(cfg.get("parent", 0)))  # SYNCHRONIZE
    if not parent:
        return 0  # the app is already gone
    event = k.CreateEventW(None, True, False, cfg["event"])  # the app's event: the same one, by name
    if not event:
        return 0
    win = None if cfg.get("no_window") else _Window(cfg)
    try:
        if win:
            win.show()
        wait_loop(lambda ms: _wait(event, parent, ms), win.pump if win else (lambda: None), time.monotonic, deadline)
    finally:
        if win:
            win.destroy()
    return 0


def _wait(event, parent, ms: int) -> str:
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32")
    u.MsgWaitForMultipleObjects.restype = wintypes.DWORD
    u.MsgWaitForMultipleObjects.argtypes = (wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL,
                                            wintypes.DWORD, wintypes.DWORD)
    handles = (wintypes.HANDLE * 2)(event, parent)
    r = u.MsgWaitForMultipleObjects(2, handles, False, ms, 0x04FF)  # QS_ALLINPUT
    return {0: "event", 1: "parent", 2: "message", 258: "timeout"}.get(r, "event")  # a failed wait: just close


class _Window:
    """The splash window: all the drawing is done once, into a back buffer, before the window is shown."""

    def __init__(self, cfg: dict):
        import ctypes
        from ctypes import wintypes
        self.c, self.w = ctypes, wintypes
        self.cfg = cfg
        u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
        self.u, self.g = u, g
        LRESULT = ctypes.c_ssize_t
        for fn, res, args in (
            ("CreateWindowExW", wintypes.HWND, (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                                wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)),
            ("DefWindowProcW", LRESULT, (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)),
            ("ShowWindow", wintypes.BOOL, (wintypes.HWND, ctypes.c_int)),
            ("UpdateWindow", wintypes.BOOL, (wintypes.HWND,)),
            ("DestroyWindow", wintypes.BOOL, (wintypes.HWND,)),
            ("GetDC", wintypes.HDC, (wintypes.HWND,)),
            ("ReleaseDC", ctypes.c_int, (wintypes.HWND, wintypes.HDC)),
            ("BeginPaint", wintypes.HDC, (wintypes.HWND, ctypes.c_void_p)),
            ("EndPaint", wintypes.BOOL, (wintypes.HWND, ctypes.c_void_p)),
            ("FillRect", ctypes.c_int, (wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH)),
            ("FrameRect", ctypes.c_int, (wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH)),
            ("DrawTextW", ctypes.c_int, (wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT),
                                         wintypes.UINT)),
            ("MonitorFromPoint", wintypes.HANDLE, (wintypes.POINT, wintypes.DWORD)),
            ("GetMonitorInfoW", wintypes.BOOL, (wintypes.HANDLE, ctypes.c_void_p)),
            ("PeekMessageW", wintypes.BOOL, (ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                             wintypes.UINT)),
            ("DispatchMessageW", LRESULT, (ctypes.c_void_p,)),
            ("LoadCursorW", wintypes.HANDLE, (wintypes.HINSTANCE, ctypes.c_void_p)),
        ):
            f = getattr(u, fn)
            f.restype, f.argtypes = res, args
        for fn, res, args in (
            ("CreateCompatibleDC", wintypes.HDC, (wintypes.HDC,)),
            ("CreateCompatibleBitmap", wintypes.HBITMAP, (wintypes.HDC, ctypes.c_int, ctypes.c_int)),
            ("CreateDIBSection", wintypes.HBITMAP, (wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                                    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD)),
            ("SelectObject", wintypes.HANDLE, (wintypes.HDC, wintypes.HANDLE)),
            ("DeleteObject", wintypes.BOOL, (wintypes.HANDLE,)),
            ("DeleteDC", wintypes.BOOL, (wintypes.HDC,)),
            ("CreateSolidBrush", wintypes.HBRUSH, (wintypes.COLORREF,)),
            ("SetBkMode", ctypes.c_int, (wintypes.HDC, ctypes.c_int)),
            ("SetTextColor", wintypes.COLORREF, (wintypes.HDC, wintypes.COLORREF)),
            ("BitBlt", wintypes.BOOL, (wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD)),
        ):
            f = getattr(g, fn)
            f.restype, f.argtypes = res, args
        g.CreateFontW.restype = wintypes.HANDLE
        self.pal = palette(read_background(cfg.get("settings", "")))
        self._dpi_aware()
        self.scale = self._monitor()
        self._build()

    # -- setup --
    def _dpi_aware(self):
        try:  # per-monitor v2: Windows doesn't bitmap-stretch (blur) the window on a scaled display
            self.u.SetProcessDpiAwarenessContext.argtypes = (self.c.c_void_p,)
            self.u.SetProcessDpiAwarenessContext(self.c.c_void_p(-4))
        except Exception:
            pass

    def _monitor(self) -> float:
        """Finds the monitor under the cursor: sets self.work (its work area) and returns its display scale."""
        c, w = self.c, self.w
        pt = w.POINT()
        self.u.GetCursorPos(c.byref(pt))
        mon = self.u.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST

        class MI(c.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]
        mi = MI()
        mi.cbSize = c.sizeof(MI)
        self.u.GetMonitorInfoW(mon, c.byref(mi))
        scale = 1.0
        try:
            dx, dy = w.UINT(), w.UINT()
            sh = c.WinDLL("shcore")
            sh.GetDpiForMonitor.argtypes = (w.HANDLE, c.c_int, c.POINTER(w.UINT), c.POINTER(w.UINT))
            if sh.GetDpiForMonitor(mon, 0, c.byref(dx), c.byref(dy)) == 0 and dx.value:
                scale = dx.value / 96.0
        except Exception:
            pass
        self.work = mi.rcWork
        return float(self.cfg.get("scale", scale))  # --scale: a test override

    def _load_art(self):
        import struct
        import zlib
        h = pick_height(self.scale)
        with open(os.path.join(self.cfg["art"], f"splash-{h}.bin"), "rb") as f:
            data = f.read()
        if data[:4] != b"GSPL":
            raise ValueError("bad splash art")
        aw, ah = struct.unpack("<II", data[4:12])
        bits = zlib.decompress(data[16:])
        if len(bits) != aw * ah * 4:
            raise ValueError("bad splash art size")
        return aw, ah, bits

    def _build(self):
        c, w, u, g = self.c, self.w, self.u, self.g
        colorref = lambda col: (lambda r, gg, b: r | gg << 8 | b << 16)(*hex_rgb(col))  # noqa: E731
        aw, ah, bits = self._load_art()
        L = layout(self.scale, aw, ah, round(LOGICAL_ART_HEIGHT * self.scale))
        self.L = L
        screen = u.GetDC(None)
        self.mem = g.CreateCompatibleDC(screen)
        self.bmp = g.CreateCompatibleBitmap(screen, L["w"], L["h"])
        g.SelectObject(self.mem, self.bmp)
        full = w.RECT(0, 0, L["w"], L["h"])
        bg, border = g.CreateSolidBrush(colorref(self.pal["bg"])), g.CreateSolidBrush(colorref(self.pal["border"]))
        u.FillRect(self.mem, c.byref(full), bg)
        u.FrameRect(self.mem, c.byref(full), border)
        g.DeleteObject(bg)
        g.DeleteObject(border)

        class BIH(c.Structure):
            _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
                        ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                        ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD),
                        ("biClrImportant", w.DWORD)]
        hdr = BIH(c.sizeof(BIH), aw, -ah, 1, 32, 0, 0, 0, 0, 0, 0)  # negative height: rows run top-down
        ptr = c.c_void_p()
        art = g.CreateDIBSection(screen, c.byref(hdr), 0, c.byref(ptr), None, 0)
        c.memmove(ptr, bits, len(bits))
        artdc = g.CreateCompatibleDC(screen)
        g.SelectObject(artdc, art)

        class BLEND(c.Structure):
            _fields_ = [("op", c.c_ubyte), ("flags", c.c_ubyte), ("alpha", c.c_ubyte), ("fmt", c.c_ubyte)]
        msimg = c.WinDLL("msimg32")
        msimg.AlphaBlend.argtypes = (w.HDC, c.c_int, c.c_int, c.c_int, c.c_int, w.HDC, c.c_int, c.c_int, c.c_int,
                                     c.c_int, BLEND)
        msimg.AlphaBlend(self.mem, L["art_x"], L["art_y"], L["art_w"], L["art_h"], artdc, 0, 0, aw, ah,
                         BLEND(0, 0, 255, 1))  # AC_SRC_OVER, per-pixel alpha (AC_SRC_ALPHA)
        g.DeleteDC(artdc)
        g.DeleteObject(art)

        g.SetBkMode(self.mem, 1)  # TRANSPARENT
        for text, y, hgt, px, weight, color in (
            ("Gyrus", L["title_y"], L["title_h"], L["title_px"], 700, self.pal["title"]),
            ("v" + self.cfg.get("version", ""), L["sub_y"], L["sub_h"], L["sub_px"], 400, self.pal["sub"]),
        ):
            font = g.CreateFontW(-px, 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")  # CLEARTYPE_QUALITY
            old = g.SelectObject(self.mem, font)
            g.SetTextColor(self.mem, colorref(color))
            rect = w.RECT(0, y, L["w"], y + hgt)
            u.DrawTextW(self.mem, text, -1, c.byref(rect), 0x1 | 0x20 | 0x4)  # CENTER | SINGLELINE | VCENTER
            g.SelectObject(self.mem, old)
            g.DeleteObject(font)
        u.ReleaseDC(None, screen)

    # -- the window --
    def show(self):
        c, w, u = self.c, self.w, self.u
        L = self.L
        WNDPROC = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        def proc(hwnd, msg, wp, lp):
            if msg == 0x000F:  # WM_PAINT
                ps = c.create_string_buffer(72)  # PAINTSTRUCT
                hdc = u.BeginPaint(hwnd, ps)
                self.g.BitBlt(hdc, 0, 0, L["w"], L["h"], self.mem, 0, 0, 0x00CC0020)  # SRCCOPY
                u.EndPaint(hwnd, ps)
                return 0
            if msg == 0x0014:  # WM_ERASEBKGND: the paint covers everything
                return 1
            return u.DefWindowProcW(hwnd, msg, wp, lp)
        self._proc = WNDPROC(proc)  # keep a reference: the window outlives this call

        class WNDCLASS(c.Structure):
            _fields_ = [("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", c.c_int),
                        ("cbWndExtra", c.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HANDLE),
                        ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR),
                        ("lpszClassName", w.LPCWSTR), ("hIconSm", w.HANDLE)]
        cls = WNDCLASS()
        cls.cbSize = c.sizeof(WNDCLASS)
        cls.lpfnWndProc = self._proc
        cls.hCursor = u.LoadCursorW(None, c.c_void_p(32512))  # IDC_ARROW
        cls.lpszClassName = "GyrusSplash"
        u.RegisterClassExW.argtypes = (c.POINTER(WNDCLASS),)
        u.RegisterClassExW(c.byref(cls))
        work = self.work
        x = work.left + (work.right - work.left - L["w"]) // 2
        y = work.top + (work.bottom - work.top - L["h"]) // 2
        # TOPMOST | TOOLWINDOW (no taskbar button, not in Alt+Tab) | NOACTIVATE (never takes the focus)
        self.hwnd = u.CreateWindowExW(0x8 | 0x80 | 0x08000000, "GyrusSplash", "Gyrus", 0x80000000,  # WS_POPUP
                                      x, y, L["w"], L["h"], None, None, None, None)
        if not self.hwnd:
            raise OSError("CreateWindowExW failed")
        try:  # Windows 11: rounded corners to match the app's panels
            pref = c.c_int(2)  # DWMWCP_ROUND
            c.WinDLL("dwmapi").DwmSetWindowAttribute(w.HWND(self.hwnd), 33, c.byref(pref), 4)
        except Exception:
            pass
        u.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        u.UpdateWindow(self.hwnd)

    def pump(self):
        msg = self.c.create_string_buffer(48)  # MSG
        while self.u.PeekMessageW(msg, None, 0, 0, 1):  # PM_REMOVE
            self.u.DispatchMessageW(msg)

    def destroy(self):
        if getattr(self, "hwnd", None):
            self.u.DestroyWindow(self.hwnd)
            self.hwnd = None


if __name__ == "__main__":
    sys.exit(child_main(sys.argv[1:]))
