"""Draw the three Codemander logo options as pixel art, in code.

    python scripts/draw_logo_options.py [outdir]   (default docs/design/logo/options)

Each option is the hooded commander (blue cowl, white angry eyes in a black band, blue face
mask) with an original snake around it and an original mark on the hood. Drawn on a 64 x 64
grid and enlarged 16x with nearest-neighbor to 1024 px. Each also gets a head-only icon drawn
on a 16 x 16 grid (so it reads at 16 and 32 px), enlarged to 1024 px.
"""

import math
import sys
from pathlib import Path

from PIL import Image

GRID = 64
SCALE = 16  # 64 * 16 = 1024
ICON_GRID = 16

PAL = {
    "K": (8, 8, 12),        # outline
    "L": (40, 145, 255),    # cowl rim light
    "B": (8, 78, 214),      # cowl blue
    "D": (0, 46, 150),      # cowl shade / hood panel
    "N": (0, 28, 82),       # deep shadow inside the cowl
    "H": (30, 112, 246),    # mask highlight
    "S": (181, 92, 64),     # skin shade above the eyes
    "C": (215, 119, 87),    # skin around the eyes: the Claude mascot's orange (user, 2026-10-30)
    "W": (252, 243, 222),   # eyes
}

# Left half of the commander's head, the last column is the center line (mirrored to 31 wide).
HEAD_HALF = [
    "............KKKK",
    "..........KKLLLL",
    ".........KLLBBBB",
    "........KLLKKKKK",
    ".......KLLBKDDDD",
    ".......KLBBKDDDD",
    "......KLLBBKDDDD",
    "......KLBBBKDDDD",
    ".....KLLBBBKDDDD",
    ".....KLBBBBKDDDD",
    "....KLLBBBNKDDDD",
    "....KLBBBNNKDDDD",
    "...KLLBBNNNKKKKK",
    "...KLBBNNKSSSSSS",
    "...KLBBNKCCCCCCC",
    "..KLLBBKCKKKKKKK",
    "..KLBBNKCWKKKKKK",
    "..KLBBNKCWWWKKKK",
    "..KLBBNKCWWWWKKK",
    "..KLBBNKCKWWWKKK",
    "..KLBBNKCKKKKKKK",
    ".KLLBBNKKCCCCCCC",
    ".KLBBBNNNKHHHHHK",
    ".KLBBBNNNKHBBBBK",
    ".KLBBBBNNNKHBBBK",
    "KLLBBBBNNNKHBBBK",
    "KLBBBBBBNNNKHBBK",
    "KLBBBBBBBNNKHBBK",
    "KLBBBBBBBNNNKHBK",
    "KLBBBBBBBBNNKHBK",
    ".KLBBBBBBBBNNKHK",
    ".KLLBBBBBBBBNNKK",
    "..KKLBBBBBBBBNKK",
    "....KKLBBBBBBBNK",
    "......KKKBBBBBNK",
    ".........KKKBBBK",
    "............KKKK",
]
PANEL = (12, 4, 7, 8)  # the hood panel the mark sits on: left, top, width, height (head coordinates)

ICON_HALF = [
    "......KK",
    ".....KKK",
    "....KLDD",
    "...KLBDD",
    "...KLBDD",
    "..KLBNKK",
    "..KLNKCC",
    ".KLBKWKK",
    ".KLBKWWK",
    ".KLBNKKK",
    "KLBBNKHB",
    "KLBBBNKH",
    "KLBBBNNK",
    ".KLBBBNK",
    "..KKBBBK",
    "....KKKK",
]

MARKS = {
    # a ">" prompt chevron
    "chevron": ["XX...", ".XX..", "..XX.", ".XX..", "XX..."],
    # a ring
    "ring": [".XXX.", "X...X", "X...X", "X...X", ".XXX."],
    # a four-point star
    "star": ["..X..", "..X..", ".XXX.", "XXXXX", ".XXX.", "..X..", "..X.."],
}
ICON_MARKS = {"chevron": ["X.", ".X", "X."], "ring": [".XX.", "X..X", ".XX."], "star": [".XX.", "XXXX", ".XX."]}


def mirror(half: list[str], odd: bool = True) -> list[list[str]]:
    """Full rows from left halves (odd: the last column is the center line). The right side loses
    the rim light, so the light comes from the upper left."""
    swap = {"L": "B", "H": "B"}
    rows = []
    for row in half:
        right = [swap.get(c, c) for c in reversed(row[:-1] if odd else row)]
        rows.append(list(row) + right)
    return rows


def put(layer, x: float, y: float, color) -> None:
    x, y = int(x), int(y)
    if 0 <= y < len(layer) and 0 <= x < len(layer):
        layer[y][x] = color


def blank(n: int) -> list[list[tuple | None]]:
    return [[None] * n for _ in range(n)]


def stamp(canvas, rows, x0: int, y0: int, colors: dict) -> None:
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c != "." and c in colors:
                canvas[y0 + y][x0 + x] = colors[c]


def outline(layer) -> None:
    """Black edge on every empty cell that touches a filled one (4 neighbors)."""
    n = len(layer)
    edge = [(x, y) for y in range(n) for x in range(n) if layer[y][x] is None and any(
        0 <= x + dx < n and 0 <= y + dy < n and layer[y + dy][x + dx] is not None
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    for x, y in edge:
        layer[y][x] = PAL["K"]


def fill_pockets(layer, most: int = 10) -> None:
    """Fill tiny enclosed gaps (a few empty cells boxed in by art) with the outline color."""
    n = len(layer)
    seen = set()
    for y0 in range(n):
        for x0 in range(n):
            if layer[y0][x0] is not None or (x0, y0) in seen:
                continue
            region, stack, edge = [], [(x0, y0)], False
            seen.add((x0, y0))
            while stack:
                x, y = stack.pop()
                region.append((x, y))
                edge = edge or x in (0, n - 1) or y in (0, n - 1)
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < n and 0 <= ny < n and layer[ny][nx] is None and (nx, ny) not in seen:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            if not edge and len(region) <= most:
                for x, y in region:
                    layer[y][x] = PAL["K"]


def over(base, top) -> None:
    for y, row in enumerate(top):
        for x, c in enumerate(row):
            if c is not None:
                base[y][x] = c


def head_layer(mark: str, mark_color: tuple, x0: int, y0: int):
    layer = blank(GRID)
    stamp(layer, mirror(HEAD_HALF), x0, y0, PAL)
    rows = MARKS[mark]
    px, py, pw, ph = PANEL
    mx, my = px + (pw - len(rows[0])) // 2, py + (ph - len(rows)) // 2
    stamp(layer, rows, x0 + mx, y0 + my, {"X": mark_color})
    return layer


class Snake:
    """A thick body along sampled center points, shaded across its width, with a head at the end."""

    def __init__(self, points, widths, body, light, dark, tongue, eye=PAL["W"], eye_side=-1, scales_on=True):
        self.scales_on = scales_on
        self.points, self.widths, self.eye_side = points, widths, eye_side
        self.body, self.light, self.dark, self.tongue, self.eye = body, light, dark, tongue, eye

    def layer(self, head: bool = True):
        lay = blank(GRID)
        pts, ws = self.points, self.widths
        arclen = [0.0]
        for a, b in zip(pts, pts[1:]):
            arclen.append(arclen[-1] + math.dist(a, b))
        for py in range(GRID):
            for px in range(GRID):
                cx, cy = px + 0.5, py + 0.5
                best, bi = 1e9, -1
                for i, (x, y) in enumerate(pts):
                    d = math.hypot(cx - x, cy - y) - ws[i]
                    if d < best:
                        best, bi = d, i
                if best > 0:
                    continue
                i2 = min(bi + 1, len(pts) - 1)
                i1 = max(bi - 1, 0)
                tx, ty = pts[i2][0] - pts[i1][0], pts[i2][1] - pts[i1][1]
                tl = math.hypot(tx, ty) or 1
                side = ((cx - pts[bi][0]) * -ty + (cy - pts[bi][1]) * tx) / tl / max(ws[bi], 0.5)
                color = self.body
                if side < -0.45:
                    color = self.light
                elif side > 0.45:
                    color = self.dark
                elif self.scales_on and abs(side) < 0.3 and int(arclen[bi] / 3) % 2 == 0 and ws[bi] > 2:
                    color = self.dark
                lay[py][px] = color
        if head:
            self._head(lay)
        return lay

    def _head(self, lay) -> None:
        """A wedge-shaped head wider than the neck: blunt snout, wide jaw, an eye and a forked tongue."""
        (x1, y1), (x2, y2) = self.points[-6], self.points[-1]
        dx, dy = x2 - x1, y2 - y1
        n = math.hypot(dx, dy)
        dx, dy = dx / n, dy / n
        w = max(self.widths[-1], 2.6)
        a, b = w * 2.1, w * 1.9  # half length, half width
        hx, hy = x2 + dx * a * 0.55, y2 + dy * a * 0.55
        top = -1 if self.eye_side < 0 else 1
        for py in range(GRID):
            for px in range(GRID):
                rx, ry = px + 0.5 - hx, py + 0.5 - hy
                u, v = rx * dx + ry * dy, -rx * dy + ry * dx
                if abs(u) > a:
                    continue
                k = (u + a) / (2 * a)  # 0 at the back of the jaw, 1 at the snout
                half = b * (0.75 + 0.6 * k - 0.85 * k * k) / 0.856
                if abs(v) <= half:
                    s = v * top / half
                    lay[py][px] = self.light if s < -0.4 else (self.dark if s > 0.5 else self.body)
        # eye: a light cell with a dark pupil toward the snout, on the top side
        ex, ey = hx + dx * a * 0.1 + dy * b * 0.45 * top * -1, hy + dy * a * 0.1 - dx * b * 0.45 * top * -1
        put(lay, ex, ey, self.eye)
        if (int(ex + dx * 1.2), int(ey + dy * 1.2)) != (int(ex), int(ey)):
            put(lay, ex + dx * 1.2, ey + dy * 1.2, PAL["K"])
        # forked tongue
        tx, ty = hx + dx * (a + 0.6), hy + dy * (a + 0.6)
        for k in range(3):
            put(lay, tx + dx * k, ty + dy * k, self.tongue)
        fx, fy = tx + dx * 2.6, ty + dy * 2.6
        for sgn in (1, -1):
            put(lay, fx + (dx - sgn * dy) * 1.1, fy + (dy + sgn * dx) * 1.1, self.tongue)


def arc(cx, cy, r, a0, a1, n=400, ry=None):
    ry = ry or r
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy - ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))) for i in range(n)]


def taper(n, w, tail=0.35, start=1.2, neck=0.06):
    """Width along the body: thin at the tail (start), full after `tail` of the length, and a
    slightly narrower neck over the last `neck` of it, so the head stands out."""
    out = []
    for i in range(n):
        width = start + (w - start) * min(1.0, i / (n * tail))
        if i > n * (1 - neck):
            width *= 0.7
        out.append(width)
    return out


RED = dict(body=(226, 30, 38), light=(255, 96, 86), dark=(140, 8, 18), tongue=(255, 200, 60))
GOLD = dict(body=(232, 160, 26), light=(255, 214, 92), dark=(160, 92, 10), tongue=(232, 40, 40))
AMBER = (255, 186, 40)
ORANGE = (255, 120, 40)


def option_a():
    """A red serpent wrapped around the commander in a ring, head rising at the upper right; '>' mark."""
    pts = arc(32, 33, 25, 108, 108 + 290)
    snake = Snake(pts, taper(len(pts), 3.4), **RED)
    return [snake.layer()], head_layer("chevron", AMBER, 17, 14), []


def option_b():
    """A gold snake whose body makes a big C, head at the top end looking in; ring mark."""
    pts = arc(30, 33, 26, -48, -312)
    pts.reverse()  # tail at the bottom end, head at the top end
    pts = pts[::-1]
    snake = Snake(pts, taper(len(pts), 3.8), scales_on=False, eye_side=1, **GOLD)
    return [snake.layer()], head_layer("ring", ORANGE, 19, 14), []


def option_c():
    """Two red snakes crossed under the commander's chin, rising up each side in waves, heads
    turned up and out at the top corners; star mark."""
    n = 500
    one = []
    for i in range(n):
        t = i / (n - 1)
        if t < 0.25:  # from the tail at the lower right, crossing under the chin
            k = t / 0.25
            x, y = 42 - 26 * k, 59 - 8 * k
        else:  # up the left side in a gentle S
            k = (t - 0.25) / 0.75
            x, y = 16 - 7 * math.sin(k * math.pi * 1.1) + 2.5 * math.sin(k * math.pi * 3), 51 - 27 * k
        one.append((x, y))
    hx, hy = one[-1]
    for i in range(1, 25):  # a straight neck, up and out, so the head reads clearly
        a = i / 24
        one.append((hx - 2.5 * a, hy - 5 * a))
    two = [(GRID - x, y) for x, y in one]
    w = taper(len(one), 3.0, tail=0.25)
    s1 = Snake(one, w, eye_side=1, scales_on=False, **RED)
    s2 = Snake(two, w, eye_side=-1, scales_on=False, **RED)
    return [s2.layer(), s1.layer()], head_layer("star", PAL["W"], 17, 12), []


def render(layers_back, head, layers_front):
    canvas = blank(GRID)
    for lay in layers_back:
        outline(lay)
        over(canvas, lay)
    over(canvas, head)
    for lay in layers_front:
        outline(lay)
        over(canvas, lay)
    outline(canvas)
    fill_pockets(canvas)
    return canvas


def to_image(canvas, scale: int) -> Image.Image:
    n = len(canvas)
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    for y, row in enumerate(canvas):
        for x, c in enumerate(row):
            if c is not None:
                img.putpixel((x, y), c + (255,))
    return img.resize((n * scale, n * scale), Image.Resampling.NEAREST)


def head_icon(mark: str, mark_color: tuple, accent: tuple | None = None):
    canvas = blank(ICON_GRID)
    stamp(canvas, mirror(ICON_HALF, odd=False), 0, 0, PAL)
    rows = ICON_MARKS[mark]
    stamp(canvas, rows, 8 - len(rows[0]) // 2, 2, {"X": mark_color})
    return canvas


OPTIONS = {
    "a": (option_a, "chevron", AMBER),
    "b": (option_b, "ring", ORANGE),
    "c": (option_c, "star", PAL["W"]),
}


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else Path(__file__).absolute().parent.parent / "docs/design/logo/options"
    out.mkdir(parents=True, exist_ok=True)
    for key, (draw, mark, color) in OPTIONS.items():
        to_image(render(*draw()), SCALE).save(out / f"option-{key}.png")
        to_image(head_icon(mark, color), 1024 // ICON_GRID).save(out / f"option-{key}-head.png")
        print(out / f"option-{key}.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
