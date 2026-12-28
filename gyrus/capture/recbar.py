"""The recording chrome: a red outline just outside the recorded area and a small bar with the time and Stop.

The windows run on their own STA thread with a message loop, per-monitor-v2 DPI aware like the overlay, so their
coordinates are the same physical pixels gdigrab records. They never take focus, the outline is click-through, and
all of them are excluded from screen capture where Windows supports it (Windows 10 2004+).
"""
import ctypes
import ctypes.wintypes as wt
import logging
import threading
import time

from gyrus.capture.core import Region
from gyrus.capture.overlay import load_winforms, physical_pixels

log = logging.getLogger(__name__)

OUTLINE = 2  # px, drawn outside the region
GAP = 8  # px between the region and the bar (clears the outline)
INSET = 8  # px from the region's corner when the bar has to go inside it
BAR_W, BAR_H = 150, 34  # at 100% scaling

_GWL_EXSTYLE = -20
_WS_EX_TOPMOST, _WS_EX_TRANSPARENT, _WS_EX_TOOLWINDOW = 0x8, 0x20, 0x80
_WS_EX_LAYERED, _WS_EX_NOACTIVATE = 0x80000, 0x8000000
_LWA_ALPHA = 0x2
_SW_SHOWNOACTIVATE = 4
_HWND_TOPMOST = -1
_SWP_NOACTIVATE, _SWP_SHOWWINDOW = 0x10, 0x40
_WDA_EXCLUDEFROMCAPTURE = 0x11


def bar_position(region: Region, screens: list[Region], bar_w: int, bar_h: int) -> tuple[int, int]:
    """Where the bar's top-left goes: below the region, else above it, else on a monitor the region doesn't touch,
    else inside the region's top-right corner (it is then in the video). screens are monitor work areas."""
    def inside(s: Region, x: int, y: int) -> bool:
        return s.x <= x and s.y <= y and x + bar_w <= s.x + s.w and y + bar_h <= s.y + s.h

    right = region.x + region.w
    for y in (region.y + region.h + GAP, region.y - GAP - bar_h):
        for s in screens:
            if s.x >= right or s.x + s.w <= region.x:  # not under/over the region
                continue
            x = min(max(right - bar_w, s.x), s.x + s.w - bar_w)  # right-aligned with the region, kept on s
            if inside(s, x, y):
                return x, y
    for s in screens:
        clear = s.x >= right or s.x + s.w <= region.x or s.y >= region.y + region.h or s.y + s.h <= region.y
        if clear and s.w >= bar_w and s.h >= bar_h:
            return s.x + (s.w - bar_w) // 2, s.y + min(3 * GAP, s.h - bar_h)
    return max(right - bar_w - INSET, region.x), region.y + INSET


def outline_rects(r: Region) -> list[Region]:
    """The four thin strips framing r from outside: top, bottom, left, right."""
    t = OUTLINE
    return [Region(r.x - t, r.y - t, r.w + 2 * t, t), Region(r.x - t, r.y + r.h, r.w + 2 * t, t),
            Region(r.x - t, r.y, t, r.h), Region(r.x + r.w, r.y, t, r.h)]


def elapsed_text(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _work_areas() -> list[Region]:
    """Every monitor's work area in the calling thread's DPI context (physical pixels inside physical_pixels())."""
    user32 = ctypes.windll.user32
    areas: list[Region] = []
    proc_t = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

    def each(hmon, hdc, rect, lparam):
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            w = mi.rcWork
            areas.append(Region(w.left, w.top, w.right - w.left, w.bottom - w.top))
        return 1

    user32.EnumDisplayMonitors(None, None, proc_t(each), 0)
    return areas


def _scale_at(x: int, y: int) -> float:
    """The monitor scale (1.0 = 96 dpi) at a physical point."""
    try:
        hmon = ctypes.windll.user32.MonitorFromPoint(wt.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
        dx, dy = ctypes.c_uint(), ctypes.c_uint()
        if ctypes.windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
            return dx.value / 96
    except Exception:
        pass
    return 1.0


def _prepare(hwnd: int, click_through: bool) -> None:
    """Make a not-yet-shown window topmost, non-activating, taskbar-less and invisible to screen capture."""
    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int)
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)
    ex = user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE)
    ex |= _WS_EX_TOPMOST | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE
    if click_through:
        ex |= _WS_EX_LAYERED | _WS_EX_TRANSPARENT
    user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ex)
    if click_through:
        user32.SetLayeredWindowAttributes(wt.HWND(hwnd), 0, 255, _LWA_ALPHA)
    if not user32.SetWindowDisplayAffinity(wt.HWND(hwnd), _WDA_EXCLUDEFROMCAPTURE):
        log.info("recording chrome: capture exclusion unavailable (error %d)", ctypes.GetLastError())


def _show(hwnd: int, r: Region, has_children: bool = False) -> None:
    """Show without activating, topmost at r.

    A window with child controls needs ShowWindow: its WM_SHOWWINDOW makes WinForms create them. Windows may swap a
    process's first ShowWindow for STARTUPINFO's show mode (hidden when started without a console), so it is called
    twice. SetWindowPos shows the plain outline strips and pins the bounds.
    """
    user32 = ctypes.windll.user32
    if has_children:
        for _ in range(2):
            user32.ShowWindow(wt.HWND(hwnd), _SW_SHOWNOACTIVATE)
    user32.SetWindowPos(wt.HWND(hwnd), wt.HWND(_HWND_TOPMOST), r.x, r.y, r.w, r.h, _SWP_NOACTIVATE | _SWP_SHOWWINDOW)


class RecChrome:
    """Shows the outline and the bar for region until close(); on_stop runs (on the chrome thread) on Stop."""

    def __init__(self, region: Region, on_stop):
        self._region, self._on_stop = region, on_stop
        self._forms: list = []
        self._bar = self._timer = None
        self._closed = False
        self._ready, self._ended = threading.Event(), threading.Event()
        self._ui_thread: int | None = None
        self._error: list = []
        load_winforms()
        from System.Threading import ApartmentState, Thread, ThreadStart

        thread = Thread(ThreadStart(self._run))
        thread.SetApartmentState(ApartmentState.STA)
        thread.IsBackground = True
        thread.Start()
        self._ready.wait(10)
        if self._error:
            raise RuntimeError(f"recording chrome failed: {self._error[0]!r}")

    def close(self) -> None:
        """Remove the outline and the bar. Safe from any thread, and more than once; from another thread it waits
        (briefly) until the windows are gone."""
        if self._closed:
            return
        self._closed = True
        bar = self._bar
        if bar is None:
            return
        from System import Action

        try:
            bar.BeginInvoke(Action(self._teardown))
        except Exception:  # the window is already gone
            return
        if threading.get_ident() != self._ui_thread:
            self._ended.wait(5)

    def _run(self) -> None:
        self._ui_thread = threading.get_ident()
        try:
            from System.Windows.Forms import Application, ApplicationContext

            with physical_pixels():
                self._build()
                self._ready.set()
                Application.Run(ApplicationContext())
        except Exception as exc:
            log.exception("recording chrome thread failed")
            self._error.append(exc)
        finally:
            self._ready.set()
            self._ended.set()

    def _form(self, r: Region):
        from System.Drawing import Color, Rectangle
        from System.Windows.Forms import AutoScaleMode, Form, FormBorderStyle, FormStartPosition

        form = Form()
        form.FormBorderStyle = getattr(FormBorderStyle, "None")
        form.AutoScaleMode = getattr(AutoScaleMode, "None")
        form.StartPosition = FormStartPosition.Manual
        form.ShowInTaskbar = False
        form.Bounds = Rectangle(r.x, r.y, r.w, r.h)
        form.BackColor = Color.FromArgb(232, 17, 35)
        self._forms.append(form)
        return form

    def _build(self) -> None:
        from System.Drawing import Color, ContentAlignment, Font, FontStyle, GraphicsUnit, Point, Size
        from System.Windows.Forms import Button, FlatStyle, Label, Timer

        for strip in outline_rects(self._region):
            form = self._form(strip)
            hwnd = form.Handle.ToInt64()
            _prepare(hwnd, click_through=True)
            _show(hwnd, strip)

        r = self._region
        scale = _scale_at(r.x + r.w // 2, r.y + r.h // 2)
        bw, bh = round(BAR_W * scale), round(BAR_H * scale)
        x, y = bar_position(r, _work_areas(), bw, bh)
        bar = self._form(Region(x, y, bw, bh))
        bar.BackColor = Color.FromArgb(32, 32, 32)
        font = Font("Segoe UI", 13 * scale, FontStyle.Regular, GraphicsUnit.Pixel)
        pad = round(8 * scale)

        dot = Label()
        dot.Text = "\u25cf"
        dot.ForeColor = Color.FromArgb(232, 17, 35)
        dot.Font = font
        dot.AutoSize = False
        dot.Location, dot.Size = Point(pad, 0), Size(round(16 * scale), bh)
        dot.TextAlign = ContentAlignment.MiddleLeft

        clock = Label()
        clock.Text = "0:00"
        clock.ForeColor = Color.FromArgb(230, 230, 230)
        clock.Font = font
        clock.AutoSize = False
        clock.Location, clock.Size = Point(pad + round(16 * scale), 0), Size(round(48 * scale), bh)
        clock.TextAlign = ContentAlignment.MiddleLeft

        stop = Button()
        stop.Text = "Stop"
        stop.Font = font
        stop.FlatStyle = FlatStyle.Flat
        stop.FlatAppearance.BorderColor = Color.FromArgb(90, 90, 90)
        stop.BackColor = Color.FromArgb(55, 55, 55)
        stop.ForeColor = Color.White
        stop.TabStop = False
        sw, sh = round(62 * scale), bh - 2 * round(5 * scale)
        stop.Location, stop.Size = Point(bw - sw - round(5 * scale), round(5 * scale)), Size(sw, sh)

        for c in (dot, clock, stop):
            bar.Controls.Add(c)

        started = time.monotonic()
        timer = Timer()
        timer.Interval = 250

        def on_tick(sender, e):
            try:
                text = elapsed_text(time.monotonic() - started)
                if clock.Text != text:
                    clock.Text = text
            except Exception:
                log.exception("recording bar: tick failed")
                timer.Stop()

        def on_click(sender, e):
            try:
                stop.Enabled = False
                stop.Text = "\u2026"
                self._on_stop()
            except Exception:
                log.exception("recording bar: stop failed")
                self._teardown()

        timer.Tick += on_tick
        stop.Click += on_click
        self._timer = timer

        hwnd = bar.Handle.ToInt64()
        _prepare(hwnd, click_through=False)
        _show(hwnd, Region(x, y, bw, bh), has_children=True)
        timer.Start()
        self._bar = bar

    def _teardown(self) -> None:
        from System.Windows.Forms import Application

        try:
            if self._timer is not None:
                self._timer.Stop()
                self._timer.Dispose()
            for form in self._forms:
                form.Close()
                form.Dispose()
            self._forms.clear()
        except Exception:
            log.exception("recording chrome: teardown failed")
        finally:
            Application.ExitThread()

