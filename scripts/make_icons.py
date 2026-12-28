"""Make Gyrus's icons from one square-ish source PNG.

    python scripts/make_icons.py <source.png> <outdir> [--small <head.png>] [--web <dir>]

Writes to <outdir>: gyrus.ico (16, 24, 32, 48, 64, 256 px), icon-16/32/64/256.png and
titlebar.png (48 px: the title-bar logo shown at 24 CSS px, sharp on 2x screens).
--small: a simpler image (the head-only icon) used for the 16-32 px sizes and the title bar,
where a full emblem turns to mush. --web: also copy the PNGs there (web/public, so the page can load them).

The art is pixel art, so scaling up by a whole number uses nearest-neighbor (crisp blocks);
anything else is an area average (BOX), which keeps the shapes without ringing.
"""

import argparse
import shutil
from pathlib import Path

from PIL import Image

ICO_SIZES = (16, 24, 32, 48, 64, 256)
PNG_SIZES = (16, 32, 64, 256)
TITLEBAR = 48
SMALL_MAX = 32  # sizes at or below this come from --small when given


def square(img: Image.Image) -> Image.Image:
    """The image centered on a transparent square, so nothing is stretched."""
    img = img.convert("RGBA")
    side = max(img.size)
    if img.size == (side, side):
        return img
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    return out


def scaled(img: Image.Image, size: int) -> Image.Image:
    """img at size x size: nearest-neighbor for whole-number enlargements, area average otherwise."""
    if img.width == size:
        return img.copy()
    if size > img.width and size % img.width == 0:
        return img.resize((size, size), Image.Resampling.NEAREST)
    return img.resize((size, size), Image.Resampling.BOX)


def make_icons(source: Path, outdir: Path, small: Path | None = None, web: Path | None = None) -> list[Path]:
    big = square(Image.open(source))
    little = square(Image.open(small)) if small else big
    pick = lambda size: scaled(little if size <= SMALL_MAX else big, size)  # noqa: E731
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    frames = [pick(s) for s in ICO_SIZES]
    ico = outdir / "gyrus.ico"
    frames[-1].save(ico, format="ICO", sizes=[(s, s) for s in ICO_SIZES], append_images=frames[:-1])
    written.append(ico)
    for size in PNG_SIZES:
        path = outdir / f"icon-{size}.png"
        pick(size).save(path)
        written.append(path)
    bar = outdir / "titlebar.png"
    scaled(little, TITLEBAR).save(bar)
    written.append(bar)
    if web is not None:
        web.mkdir(parents=True, exist_ok=True)
        for path in written[1:]:
            shutil.copyfile(path, web / path.name)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--small", type=Path, help="simpler image for 16-32 px")
    parser.add_argument("--web", type=Path, help="also copy the PNGs here")
    args = parser.parse_args(argv)
    for path in make_icons(args.source, args.outdir, args.small, args.web):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
