"""The Codemander logo (user, 2026-10-30): the user's own drawing of the commander's head only (from the original
emblem; no snakes, no cobra outline, no spark), skin in the Claude mascot's orange, a four-point star on the hood in
that orange. The emblem isn't drawn on an exact pixel grid, so the head is snapped to a 56-pixel grid, reduced to a
fixed palette, cleared of stray specks and mirrored so both sides match.

    python scripts/compose_logo.py                 -> codemander-logo-pixels.png (56 px, to hand-edit) + codemander-logo.png
    python scripts/compose_logo.py --from-pixels   -> codemander-logo.png rebuilt from the hand-edited pixel file
Then: python scripts/make_icons.py docs/design/logo/codemander-logo.png assets/icons --web web/public
"""
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).absolute().parent))
import placeholder_head as ph  # noqa: E402

REPO = Path(__file__).absolute().parent.parent
GRID = 56
ORANGE = (215, 119, 87)  # the Claude mascot's orange
SHADE = (181, 92, 64)  # skin shade above the eyes
STAR = ["..XX..", "..XX..", ".XXXX.", "XXXXXX", ".XXXX.", "..XX..", "..XX.."]  # even width: centered on the even grid

# The finished palette: each snapped pixel takes the nearest of these.
PALETTE = {
    "outline": (8, 8, 12),
    "deep": (0, 30, 100),
    "shade": (0, 46, 150),
    "blue": (0, 70, 208),
    "light": (16, 118, 248),
    "rim": (60, 150, 250),
    "skin": ORANGE,
    "skin shade": SHADE,
    "eye": (250, 240, 216),
}


def head_source() -> Image.Image:
    """The emblem's head, recolored: tan band -> SHADE, the cream frame beside the eyes -> ORANGE, star on the hood."""
    im = Image.open(REPO / "docs/design/logo/emblem-transparent.png").convert("RGBA").crop(ph.CROP)
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if not a:
                continue
            if ph.is_mark(r, g, b) and y < h * 0.4:
                px[x, y] = ph.PANEL
            elif ph.is_red(r, g, b):
                px[x, y] = (0, 0, 0, 0)
            elif ph.is_skin(r, g, b):
                px[x, y] = SHADE + (255,)
            elif r > 225 and g > 215 and b > 185 and 320 <= y + ph.CROP[1] <= 710 and not (170 <= x <= 500):
                px[x, y] = ORANGE + (255,)  # the frame around the eyes (cream outside the eye whites)
    x0, y0, x1, y1 = ph.MARK_BOX
    for y in range(y0, y1):
        for x in range(x0, x1):
            px[x, y] = ph.PANEL
    full = Image.open(REPO / "docs/design/logo/emblem-transparent.png").convert("RGBA")
    full.paste(im, ph.CROP[:2])
    tmp = REPO / "build" / "logo-head-src.png"
    tmp.parent.mkdir(exist_ok=True)
    full.save(tmp)
    hd = ph.placeholder(tmp, recolor=False)
    return hd.crop(hd.getbbox())


def nearest(rgb: tuple) -> tuple:
    return min(PALETTE.values(), key=lambda p: sum((a - b) ** 2 for a, b in zip(p, rgb)))


def snap(src: Image.Image) -> list[list[tuple | None]]:
    """Majority color per grid cell, then the nearest palette color."""
    side = max(src.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(src, ((side - src.width) // 2, (side - src.height) // 2))
    px = sq.load()
    cell = side / GRID
    grid: list[list[tuple | None]] = []
    for j in range(GRID):
        row: list[tuple | None] = []
        for i in range(GRID):
            votes = Counter()
            for y in range(int(j * cell), int((j + 1) * cell)):
                for x in range(int(i * cell), int((i + 1) * cell)):
                    r, g, b, a = px[x, y]
                    votes[nearest((r, g, b)) if a > 127 else None] += 1
            row.append(votes.most_common(1)[0][0])
        grid.append(row)
    return grid


def mirror(grid):
    """Both sides match: the left half, mirrored."""
    for row in grid:
        for i in range(GRID // 2):
            row[GRID - 1 - i] = row[i]
    return grid


def clusters(grid, color):
    """Groups of touching cells of one color."""
    seen, groups = set(), []
    for j in range(GRID):
        for i in range(GRID):
            if grid[j][i] != color or (i, j) in seen:
                continue
            group, stack = [], [(i, j)]
            seen.add((i, j))
            while stack:
                x, y = stack.pop()
                group.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < GRID and 0 <= ny < GRID and (nx, ny) not in seen and grid[ny][nx] == color:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            groups.append(group)
    return groups


def despeckle(grid):
    """Small eye- or skin-colored leftovers (3 cells or fewer) become outline; the eyes and the skin band stay."""
    for color in (PALETTE["eye"], PALETTE["skin"], PALETTE["skin shade"]):
        for group in clusters(grid, color):
            if len(group) <= 3:
                for i, j in group:
                    grid[j][i] = PALETTE["outline"]
    return grid


def star(grid):
    """Draw the star crisply in the middle of the hood panel: the dark rectangle on the hood's center line, above
    the skin band. Any orange left from the old star inside it is painted over first."""
    c = GRID // 2 - 1
    band = min(j for j in range(GRID) if any(grid[j][i] == PALETTE["skin shade"] for i in range(GRID)))
    rows = [j for j in range(band) if grid[j][c] == PALETTE["shade"]]
    top, bottom = min(rows), max(rows)
    left = c
    while left > 0 and grid[(top + bottom) // 2][left - 1] == PALETTE["shade"]:
        left -= 1
    for j in range(top, bottom + 1):
        for i in range(left, GRID - left):
            if grid[j][i] in (PALETTE["skin"], PALETTE["skin shade"]):
                grid[j][i] = PALETTE["shade"]
    cy = (top + bottom) // 2
    for dj, row in enumerate(STAR):
        for di, ch in enumerate(row):
            if ch == "X":
                grid[cy - len(STAR) // 2 + dj][GRID // 2 - len(row) // 2 + di] = ORANGE
    return grid


def render(grid, size: int = 1024) -> Image.Image:
    small = Image.new("RGBA", (len(grid[0]), len(grid)), (0, 0, 0, 0))
    for j, row in enumerate(grid):
        for i, c in enumerate(row):
            if c is not None:
                small.putpixel((i, j), c + (255,))
    small = small.crop(small.getbbox())
    scale = (size - 32) // max(small.size)
    big = small.resize((small.width * scale, small.height * scale), Image.Resampling.NEAREST)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(big, ((size - big.width) // 2, (size - big.height) // 2))
    return out


PIXELS = REPO / "docs/design/logo/codemander-logo-pixels.png"  # 1 image pixel = 1 logo pixel: the file to hand-edit


def to_pixels(grid) -> Image.Image:
    small = Image.new("RGBA", (GRID, GRID), (0, 0, 0, 0))
    for j, row in enumerate(grid):
        for i, c in enumerate(row):
            if c is not None:
                small.putpixel((i, j), c + (255,))
    return small


def from_pixels(img: Image.Image) -> list[list[tuple | None]]:
    """A hand-edited pixel file back into a grid (any size; alpha below 128 is empty)."""
    img = img.convert("RGBA")
    return [[(lambda p: p[:3] if p[3] >= 128 else None)(img.getpixel((i, j))) for i in range(img.width)]
            for j in range(img.height)]


def main(argv: list[str]) -> int:
    """No argument: build from the emblem and write the pixel file. --from-pixels: rebuild the 1024 px logo from the
    (hand-edited) pixel file instead."""
    out = REPO / "docs/design/logo/codemander-logo.png"
    if "--from-pixels" in argv:
        grid = from_pixels(Image.open(PIXELS))
    else:
        grid = mirror(star(despeckle(mirror(snap(head_source())))))
        to_pixels(grid).save(PIXELS)
    render(grid).save(out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
