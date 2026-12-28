"""Pure helpers for screen capture: paths, regions and the ffmpeg command."""
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal, NamedTuple


class Region(NamedTuple):
    """A screen rectangle in virtual-desktop pixels (origin may be negative)."""
    x: int
    y: int
    w: int
    h: int


def capture_dir(base: Path | None = None) -> Path:
    """Return the captures folder (temp by default), creating it."""
    folder = base if base is not None else Path(tempfile.gettempdir()) / "gyrus-captures"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def new_capture_path(kind: Literal["shot", "rec"], now: datetime, folder: Path) -> Path:
    """Return an unused timestamped path, adding -2, -3... on a clash."""
    ext = "png" if kind == "shot" else "mp4"
    stem = f"{kind}-{now:%Y%m%d-%H%M%S}"
    path = folder / f"{stem}.{ext}"
    n = 2
    while path.exists():
        path = folder / f"{stem}-{n}.{ext}"
        n += 1
    return path


def prune_captures(folder: Path, now: float, max_age_s: float = 7 * 86400) -> int:
    """Delete files older than max_age_s; return the count. Never raises."""
    deleted = 0
    try:
        for f in folder.iterdir():
            try:
                if f.is_file() and now - f.stat().st_mtime > max_age_s:
                    f.unlink()
                    deleted += 1
            except OSError:
                continue
    except OSError:
        pass
    return deleted


def region_from_drag(x0: int, y0: int, x1: int, y1: int, min_size: int = 4) -> Region | None:
    """Normalize drag corners to a Region; None if either side is under min_size."""
    w, h = abs(x1 - x0), abs(y1 - y0)
    if w < min_size or h < min_size:
        return None
    return Region(min(x0, x1), min(y0, y1), w, h)


def even_region(r: Region) -> Region | None:
    """Round w and h down to even (H.264 needs it); None if under 2."""
    w, h = r.w - r.w % 2, r.h - r.h % 2
    if w < 2 or h < 2:
        return None
    return Region(r.x, r.y, w, h)


def find_ffmpeg(frozen: bool, bundle_dir: Path, which: Callable[[str], str | None] = shutil.which) -> Path | None:
    """Locate ffmpeg: bundled under bundle_dir when frozen, else on PATH."""
    if frozen:
        exe = bundle_dir / "ffmpeg" / "ffmpeg.exe"
        return exe if exe.exists() else None
    found = which("ffmpeg")
    return Path(found) if found else None


def ffmpeg_argv(ffmpeg: Path, r: Region, out: Path, encoder: str = "h264_mf",
                fps: int = 30, max_s: int = 120) -> list[str]:
    """Build the gdigrab region-recording command line."""
    return [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "gdigrab", "-framerate", str(fps),
        "-offset_x", str(r.x), "-offset_y", str(r.y),
        "-video_size", f"{r.w}x{r.h}", "-i", "desktop",
        "-t", str(max_s),
        "-c:v", encoder, "-b:v", "4M", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-an",
        str(out),
    ]


def crop_box(r: Region, origin: tuple[int, int], size: tuple[int, int]) -> Region | None:
    """Map screen Region r into an image of the virtual screen whose top-left is the screen point origin and
    whose pixel size is size; clipped to the image, None if nothing is left."""
    x0, y0 = max(r.x - origin[0], 0), max(r.y - origin[1], 0)
    x1, y1 = min(r.x + r.w - origin[0], size[0]), min(r.y + r.h - origin[1], size[1])
    if x1 <= x0 or y1 <= y0:
        return None
    return Region(x0, y0, x1 - x0, y1 - y0)
