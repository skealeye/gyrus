"""Region screenshots: drag a box, save it as a PNG, return the path."""
import logging
from datetime import datetime
from pathlib import Path
from typing import Callable

from gyrus.capture.core import Region, capture_dir, crop_box, new_capture_path
from gyrus.capture.overlay import load_winforms, physical_pixels, select_frozen

log = logging.getLogger(__name__)


def grab_png(r: Region, out: Path) -> None:
    """Copy the screen rectangle r (physical virtual-desktop pixels) to a PNG at out."""
    load_winforms()
    from System.Drawing import Bitmap, Graphics, Size
    from System.Drawing.Imaging import ImageFormat, PixelFormat

    with physical_pixels():
        bmp = Bitmap(r.w, r.h, PixelFormat.Format24bppRgb)
        try:
            g = Graphics.FromImage(bmp)
            try:
                g.CopyFromScreen(r.x, r.y, 0, 0, Size(r.w, r.h))
            finally:
                g.Dispose()
            bmp.Save(str(out), ImageFormat.Png)
        finally:
            bmp.Dispose()


class FrozenScreen:
    """One frozen-screen pick: select() runs the frozen overlay and keeps what the user saw; save_png() crops the
    PNG from that snapshot, so menus and tooltips the overlay's focus dismissed still end up in it."""

    def __init__(self, select=None):
        self._select = select or select_frozen  # looked up per instance, so tests can stand in for the overlay
        self._bitmap = None
        self._origin = (0, 0)

    def select(self) -> Region | None:
        picked = self._select()
        if picked is None:
            return None
        region, self._bitmap, self._origin = picked
        return region

    def save_png(self, r: Region, out: Path) -> None:
        if self._bitmap is None:
            raise RuntimeError("nothing frozen")
        from System.Drawing import Rectangle
        from System.Drawing.Imaging import ImageFormat, PixelFormat

        box = crop_box(r, self._origin, (self._bitmap.Width, self._bitmap.Height))
        if box is None:
            raise ValueError(f"{r} is off the frozen screen")
        crop = self._bitmap.Clone(Rectangle(box.x, box.y, box.w, box.h), PixelFormat.Format24bppRgb)
        try:
            crop.Save(str(out), ImageFormat.Png)
        finally:
            crop.Dispose()

    def close(self) -> None:
        if self._bitmap is not None:
            self._bitmap.Dispose()
            self._bitmap = None


def take_screenshot(select: Callable[[], Region | None] | None = None,
                    grab: Callable[[Region, Path], None] | None = None, folder: Path | None = None,
                    now: Callable[[], datetime] = datetime.now) -> str | None:
    """Let the user pick a region and save it; the PNG's path, or None on cancel or failure (no file left).

    By default the pick runs on a frozen screen and the PNG is cropped from that snapshot (FrozenScreen); an injected
    select without a grab saves with grab_png, a live re-grab.
    """
    frozen = None
    if select is None:
        frozen = FrozenScreen()
        select, grab = frozen.select, grab or frozen.save_png
    try:
        return _shoot(select, grab or grab_png, folder, now)
    finally:
        if frozen is not None:
            frozen.close()


def _shoot(select, grab, folder, now) -> str | None:
    try:
        region = select()
    except Exception:
        log.exception("screenshot: region selection failed")
        return None
    if region is None:
        return None
    path = new_capture_path("shot", now(), capture_dir(folder))
    try:
        grab(region, path)
    except Exception:
        log.exception("screenshot: grab failed")
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    return str(path)
