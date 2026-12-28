"""Pre-render the splash art (the startup window, gyrus/splash.py) from the full-colour logo.

    python scripts/make_splash.py <source.png> <outdir>

Writes <outdir>/splash-<height>.bin for each height in HEIGHTS (the splash picks the one closest to 360 logical px
times the screen's scale): the transparent margin cropped off, scaled with nearest-neighbor (crisp blocks, like the
source), as a 16-byte header (b"GSPL", width, height, 4 spare bytes) then zlib-compressed premultiplied BGRA rows,
top-down: the form AlphaBlend wants, so the splash needs no image library at run time.
"""

import argparse
import struct
import zlib
from pathlib import Path

from PIL import Image

HEIGHTS = (360, 540, 720, 1080)  # 100%, 150%, 200%, 300% display scaling
MAGIC = b"GSPL"


def render(img: Image.Image, height: int) -> tuple[int, int, bytes]:
    """(width, height, premultiplied BGRA bytes) of img cropped to its visible part and scaled to height."""
    img = img.convert("RGBA")
    box = img.getchannel("A").getbbox()
    if box:
        img = img.crop(box)
    width = max(1, round(img.width * height / img.height))
    img = img.resize((width, height), Image.Resampling.NEAREST)
    r, g, b, a = img.convert("RGBa").split()  # RGBa: premultiplied
    return width, height, Image.merge("RGBA", (b, g, r, a)).tobytes()  # the bytes are B, G, R, A per pixel


def pack(width: int, height: int, bgra: bytes) -> bytes:
    return MAGIC + struct.pack("<II", width, height) + b"\0\0\0\0" + zlib.compress(bgra, 9)


def make_splash(source: Path, outdir: Path, heights=HEIGHTS) -> list[Path]:
    img = Image.open(source)
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    for h in heights:
        path = outdir / f"splash-{h}.bin"
        path.write_bytes(pack(*render(img, h)))
        written.append(path)
    return written


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("source", type=Path)
    p.add_argument("outdir", type=Path)
    a = p.parse_args()
    for path in make_splash(a.source, a.outdir):
        print(path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
