"""The drag-a-box overlay (WinForms via pythonnet), shown on its own STA thread.

Coordinates are physical virtual-desktop pixels: the overlay thread (and any thread that grabs the screen) switches
itself to per-monitor-v2 DPI awareness first, whatever the process chose (pywebview makes the app process only
system-aware, and a dev shell is DPI-unaware), so negative and mixed-scale monitors line up with gdigrab and
CopyFromScreen.
"""
import ctypes
import logging
import os
import threading
from contextlib import contextmanager

from gyrus.capture.core import Region, region_from_drag

log = logging.getLogger(__name__)

_PER_MONITOR_V2 = -4  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
_DIM_ALPHA = 102  # the 40% black wash over the frozen image
_LIVE_OPACITY = 0.35
_lock = threading.Lock()  # one overlay at a time


def load_winforms():
    """Load pythonnet and the WinForms/Drawing assemblies the way pywebview does (netfx, else coreclr)."""
    try:
        import clr
    except Exception:
        os.environ["PYTHONNET_RUNTIME"] = "coreclr"
        import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")


@contextmanager
def physical_pixels():
    """Run the block with this thread per-monitor-v2 DPI aware, then restore the thread's previous context."""
    user32 = ctypes.windll.user32
    fn = user32.SetThreadDpiAwarenessContext
    fn.restype, fn.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
    old = fn(ctypes.c_void_p(_PER_MONITOR_V2))
    try:
        yield
    finally:
        if old:
            fn(ctypes.c_void_p(old))


def guarded(fn, on_error):
    """Wrap a WinForms event handler: an exception is logged and on_error() runs, instead of reaching
    Application.ThreadException, whose dialog would open behind the topmost overlay and lock the user out."""
    def handler(*args):
        try:
            return fn(*args)
        except Exception:
            log.exception("capture overlay handler %s failed", getattr(fn, "__name__", fn))
            try:
                on_error()
            except Exception:
                log.exception("capture overlay: closing after the failure failed")
    return handler


def _wait_for_compositor() -> None:
    """Let DWM present a couple of frames so a just-closed overlay is off the screen before anyone grabs it."""
    try:
        for _ in range(2):
            ctypes.windll.dwmapi.DwmFlush()
    except Exception:
        pass


def _run_overlay(frozen_image: bool, result: list, keep_frozen: bool = False) -> None:
    """Build the Form and pump it until the user finishes; store the Region (or None) in result[0].

    With keep_frozen (frozen_image only) and a Region picked, the frozen bitmap goes to result[1] and the virtual
    screen's origin to result[2] instead of being disposed: the caller owns it then.
    """
    import clr
    from System.Drawing import Bitmap, Color, Graphics, GraphicsUnit, Pen, Rectangle, SolidBrush
    from System.Drawing.Imaging import PixelFormat
    from System.Reflection import BindingFlags
    from System.Windows.Forms import (
        Application, Control, Cursors, FormBorderStyle, FormStartPosition, Form, Keys, MouseButtons,
        SystemInformation, AutoScaleMode,
    )

    vs = SystemInformation.VirtualScreen
    result[2] = (vs.X, vs.Y)
    frozen = dimmed = None
    if frozen_image:  # snapshot before the overlay exists, so it never contains the overlay
        frozen = Bitmap(vs.Width, vs.Height, PixelFormat.Format32bppPArgb)  # premultiplied: fastest to repaint
        g = Graphics.FromImage(frozen)
        g.CopyFromScreen(vs.X, vs.Y, 0, 0, frozen.Size)
        g.Dispose()
        dimmed = Bitmap(frozen)
        g = Graphics.FromImage(dimmed)
        wash = SolidBrush(Color.FromArgb(_DIM_ALPHA, 0, 0, 0))
        g.FillRectangle(wash, 0, 0, vs.Width, vs.Height)
        wash.Dispose()
        g.Dispose()

    form = Form()
    form.FormBorderStyle = getattr(FormBorderStyle, "None")  # "None" is a Python keyword
    form.AutoScaleMode = getattr(AutoScaleMode, "None")
    form.StartPosition = FormStartPosition.Manual
    form.Bounds = vs
    form.TopMost = True
    form.ShowInTaskbar = False
    form.KeyPreview = True
    form.Cursor = Cursors.Cross
    form.BackColor = Color.Black
    if not frozen_image:
        form.Opacity = _LIVE_OPACITY
    # DoubleBuffered is protected; set it through reflection rather than subclassing a .NET type from Python
    clr.GetClrType(Control).GetProperty("DoubleBuffered", BindingFlags.NonPublic | BindingFlags.Instance).SetValue(form, True)

    outline = Pen(Color.White if frozen_image else Color.Red, 2 if frozen_image else 3)
    state = {"start": None, "rect": None}

    def client_rect(x0, y0, x1, y1):
        return Rectangle(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))

    def finish(region):
        result[0] = region
        form.Close()

    def on_paint(sender, e):
        g = e.Graphics
        if dimmed is not None:
            clip = e.ClipRectangle
            g.DrawImage(dimmed, clip, clip, GraphicsUnit.Pixel)
        r = state["rect"]
        if r is not None and r.Width > 0 and r.Height > 0:
            if frozen is not None:
                g.DrawImage(frozen, r, r, GraphicsUnit.Pixel)
            g.DrawRectangle(outline, r)

    def invalidate(old, new):
        for r in (old, new):
            if r is not None:
                box = Rectangle(r.X, r.Y, r.Width, r.Height)
                box.Inflate(4, 4)
                form.Invalidate(box)

    def on_down(sender, e):
        if e.Button == MouseButtons.Right:
            finish(None)
        elif e.Button == MouseButtons.Left:
            state["start"] = (e.X, e.Y)

    def on_move(sender, e):
        if state["start"] is None:
            return
        x0, y0 = state["start"]
        old, state["rect"] = state["rect"], client_rect(x0, y0, e.X, e.Y)
        invalidate(old, state["rect"])

    def on_up(sender, e):
        if e.Button != MouseButtons.Left or state["start"] is None:
            return
        x0, y0 = state["start"]
        finish(region_from_drag(x0 + vs.X, y0 + vs.Y, e.X + vs.X, e.Y + vs.Y))

    def on_key(sender, e):
        if e.KeyCode == Keys.Escape:
            finish(None)

    def on_shown(sender, e):
        form.Activate()  # take the keyboard so Esc works

    cancel = lambda: finish(None)
    form.Paint += guarded(on_paint, cancel)
    form.MouseDown += guarded(on_down, cancel)
    form.MouseMove += guarded(on_move, cancel)
    form.MouseUp += guarded(on_up, cancel)
    form.KeyDown += guarded(on_key, cancel)
    form.Shown += guarded(on_shown, cancel)
    try:
        Application.Run(form)
    finally:
        form.Dispose()
        outline.Dispose()
        if dimmed is not None:
            dimmed.Dispose()
        if frozen is not None:
            if keep_frozen and result[0] is not None:
                result[1] = frozen
            else:
                frozen.Dispose()


def select_region(frozen_image: bool = True) -> Region | None:
    """Show the overlay and block the calling thread until the user drags a box (its Region) or cancels (None).

    frozen_image=True: freeze the whole virtual screen, show it dimmed, the dragged box undimmed (screenshots).
    frozen_image=False: a translucent dim layer over the live screen with the box outlined (recordings).
    Esc, a right-click or a too-small drag cancels. The overlay is off the screen by the time this returns.
    """
    return _select(frozen_image, keep_frozen=False)[0]


def select_frozen():
    """Like select_region(frozen_image=True), but also hand back what the user saw.

    Returns (Region, frozen System.Drawing.Bitmap of the whole virtual screen, (origin_x, origin_y)) or None on
    cancel. The caller must Dispose the bitmap.
    """
    region, frozen, origin = _select(True, keep_frozen=True)
    if region is None:
        return None
    return region, frozen, origin


def _select(frozen_image: bool, keep_frozen: bool) -> tuple:
    """Run the overlay on its own STA thread; (Region | None, kept frozen bitmap | None, virtual-screen origin)."""
    if not _lock.acquire(blocking=False):  # an overlay is already up (a double click): don't queue a second one
        log.info("capture overlay already open; ignoring the request")
        return None, None, None
    try:
        return _select_locked(frozen_image, keep_frozen)
    finally:
        _lock.release()


def _select_locked(frozen_image: bool, keep_frozen: bool) -> tuple:
    load_winforms()
    from System.Threading import ApartmentState, Thread, ThreadStart

    result: list = [None, None, None]
    error: list = []
    done = threading.Event()

    def body():
        try:
            with physical_pixels():
                _run_overlay(frozen_image, result, keep_frozen)
        except Exception as exc:  # report on the caller's side; a broken overlay is a cancel
            error.append(exc)
        finally:
            done.set()

    thread = Thread(ThreadStart(body))
    thread.SetApartmentState(ApartmentState.STA)
    thread.IsBackground = True
    thread.Start()
    done.wait()
    if error:
        log.error("capture overlay failed: %r", error[0])
        if result[1] is not None:
            result[1].Dispose()
        return None, None, None
    _wait_for_compositor()
    return result[0], result[1], result[2]
