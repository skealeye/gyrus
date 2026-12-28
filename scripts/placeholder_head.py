"""The stand-in icon source until a logo option is picked: the current emblem's head only.

    python scripts/placeholder_head.py [emblem.png] [out.png]

Crops the commander's head out of docs/design/logo/emblem-transparent.png, drops the red
cobra outline, paints the hood mark over with the hood panel's blue, and keeps only the head
itself (what lies on or next to its colored parts), centered on a transparent square.
"""

import sys
from pathlib import Path

from PIL import Image, ImageFilter

REPO = Path(__file__).absolute().parent.parent
CROP = (285, 225, 970, 1085)  # the head and collar, in the 1254 px emblem
PANEL = (0, 50, 142, 255)
SKIN = (215, 119, 87, 255)  # the Claude mascot's orange (user, 2026-10-30)


def is_skin(r, g, b):
    """The tan band of skin above the eyes (about (208, 160, 127) in the emblem)."""
    return 170 <= r <= 235 and 125 <= g <= 190 and 95 <= b <= 160 and r - b > 50
MARK_BOX = (545 - CROP[0], 335 - CROP[1], 692 - CROP[0], 498 - CROP[1])  # the spark, painted over


def is_red(r, g, b):
    return r > 70 and r > 2 * g and r > 2 * b and not is_mark(r, g, b)


def is_mark(r, g, b):
    return r > 150 and 40 < g < 190 and b < 90


def largest_shape(mask: Image.Image) -> Image.Image:
    """Only the biggest connected white area of a black-and-white mask."""
    w, h = mask.size
    mp = mask.load()
    seen, best = set(), []
    for y0 in range(h):
        for x0 in range(w):
            if mp[x0, y0] == 0 or (x0, y0) in seen:
                continue
            region, stack = [], [(x0, y0)]
            seen.add((x0, y0))
            while stack:
                x, y = stack.pop()
                region.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h and mp[nx, ny] and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            if len(region) > len(best):
                best = region
    keep = set(best)
    # and fill its holes: anything the outside can't reach is inside
    outside, stack = set(), [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    while stack:
        x, y = stack.pop()
        if (x, y) in outside or (x, y) in keep or not (0 <= x < w and 0 <= y < h):
            continue
        outside.add((x, y))
        stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    out = Image.new("L", mask.size, 0)
    op = out.load()
    for y in range(h):
        for x in range(w):
            if (x, y) not in outside:
                op[x, y] = 255
    return out


def placeholder(src: Path, recolor: bool = True) -> Image.Image:
    """recolor=False: the source is already cleaned and recolored (compose_logo.py); only cut the head out."""
    im = Image.open(src).convert("RGBA").crop(CROP)
    px = im.load()
    w, h = im.size
    for y in range(h if recolor else 0):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a and is_mark(r, g, b) and y < h * 0.4:
                px[x, y] = PANEL
            elif a and is_skin(r, g, b):
                px[x, y] = SKIN
            elif a and is_red(r, g, b):
                px[x, y] = (0, 0, 0, 0)
    for y in range(MARK_BOX[1], MARK_BOX[3]) if recolor else ():
        for x in range(MARK_BOX[0], MARK_BOX[2]):
            px[x, y] = PANEL
    # keep what lies on or just around the head's colored parts: drops the cobra's black edges
    small = Image.new("L", (w // 4, h // 4), 0)
    sp = small.load()
    for y in range(small.height):
        for x in range(small.width):
            r, g, b, a = px[x * 4 + 2, y * 4 + 2]
            sp[x, y] = 255 if a > 128 and max(r, g, b) > 60 else 0
    small = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.MinFilter(15))  # fill the eye band
    small = largest_shape(small.filter(ImageFilter.MaxFilter(7)))  # room for the black outline
    mask = small.resize((w, h), Image.Resampling.NEAREST)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(Image.new("RGBA", im.size, (0, 0, 0, 255)), (0, 0), mask)  # holes inside the head go black
    out.alpha_composite(im)
    out.putalpha(Image.composite(Image.new("L", im.size, 255), Image.new("L", im.size, 0), mask))
    out = out.crop(out.getbbox())
    side = max(out.size) + 16
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(out, ((side - out.width) // 2, (side - out.height) // 2))
    return square


def main(argv: list[str]) -> int:
    src = Path(argv[1]) if len(argv) > 1 else REPO / "docs/design/logo/emblem-transparent.png"
    dst = Path(argv[2]) if len(argv) > 2 else REPO / "assets/icons/source.png"
    dst.parent.mkdir(parents=True, exist_ok=True)
    placeholder(src).save(dst)
    print(dst)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
