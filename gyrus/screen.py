"""A tiny terminal screen, just enough to read Claude Code's own menus (the /model picker and the
Remote Control panel, and the prompt box) from a session's recent output. Claude Code draws with cursor moves rather than
spaces, so plain ANSI stripping runs words together; replaying onto a grid of cells does not.

Only the hub reads it: its model and remote flows, and whether the prompt box holds unsent text."""

import re

_CSI = re.compile(r"\x1b\[([0-9;?<>=]*)[ -/]*([@-~])")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


class Screen:
    def __init__(self, cols: int = 120, rows: int = 32):
        self.cols = max(1, cols)
        self.rows = max(1, rows)
        self._grid = [[" "] * self.cols for _ in range(self.rows)]
        self._faint = [[False] * self.cols for _ in range(self.rows)]  # drawn dim (SGR 2 or a grey), e.g. a placeholder
        self._rev = [[False] * self.cols for _ in range(self.rows)]  # drawn reverse-video, e.g. the cursor cell
        self._dim = False  # SGR 2
        self._grey = False  # foreground is bright black or a mid grey: how some terminals draw "dim"
        self._reverse = False
        self.x = 0
        self.y = 0
        self._tail = ""  # an escape sequence cut off at the end of the last feed

    def feed(self, data: str) -> None:
        data = self._tail + data
        self._tail = ""
        i, n = 0, len(data)
        while i < n:
            c = data[i]
            if c == "\x1b":
                if i + 1 >= n:
                    self._tail = data[i:]
                    return
                nxt = data[i + 1]
                if nxt == "[":
                    m = _CSI.match(data, i)
                    if m is None:
                        if re.fullmatch(r"\x1b\[[0-9;?<>=]*[ -/]*", data[i:]):
                            self._tail = data[i:]
                            return
                        i += 2
                        continue
                    self._csi(m.group(1), m.group(2))
                    i = m.end()
                elif nxt == "]":
                    m = _OSC.match(data, i)
                    if m is None:
                        self._tail = data[i:]
                        return
                    i = m.end()
                elif nxt in "()*+":
                    i += 3  # charset designation, e.g. ESC ( B
                else:
                    i += 2
                continue
            if c == "\r":
                self.x = 0
            elif c == "\n":
                self._down()
            elif c == "\b":
                self.x = max(0, self.x - 1)
            elif c == "\t":
                self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
            elif c.isprintable() or c == "\xa0":
                if self.x >= self.cols:
                    self.x = 0
                    self._down()
                self._grid[self.y][self.x] = " " if c == "\xa0" else c
                self._faint[self.y][self.x] = self._dim or self._grey
                self._rev[self.y][self.x] = self._reverse
                self.x += 1
            i += 1

    def discard_partial(self) -> None:
        """Output was dropped before the next feed: forget a half-read escape sequence and the dim attribute."""
        self._tail = ""
        self._dim = self._grey = self._reverse = False

    def _down(self) -> None:
        if self.y == self.rows - 1:
            self._grid.pop(0)
            self._grid.append([" "] * self.cols)
            self._faint.pop(0)
            self._faint.append([False] * self.cols)
            self._rev.pop(0)
            self._rev.append([False] * self.cols)
        else:
            self.y += 1

    def _csi(self, params: str, final: str) -> None:
        if params.startswith(("?", "<", ">", "=")):
            return  # private modes
        nums = [int(p) if p.isdigit() else 0 for p in params.split(";")] if params else []
        if final == "m":
            self._sgr(nums or [0])
            return
        a = nums[0] if nums else 0
        n = a or 1
        if final in "Hf":
            self.y = min(self.rows - 1, max(0, (a or 1) - 1))
            self.x = min(self.cols - 1, max(0, ((nums[1] if len(nums) > 1 else 0) or 1) - 1))
        elif final == "A":
            self.y = max(0, self.y - n)
        elif final == "B":
            self.y = min(self.rows - 1, self.y + n)
        elif final == "C":
            self.x = min(self.cols - 1, self.x + n)
        elif final == "D":
            self.x = max(0, self.x - n)
        elif final == "G":
            self.x = min(self.cols - 1, n - 1)
        elif final == "d":
            self.y = min(self.rows - 1, n - 1)
        elif final == "E":
            self.y = min(self.rows - 1, self.y + n)
            self.x = 0
        elif final == "F":
            self.y = max(0, self.y - n)
            self.x = 0
        elif final == "K":
            row = self._grid[self.y]
            lo, hi = {0: (self.x, self.cols), 1: (0, self.x + 1), 2: (0, self.cols)}.get(a, (0, 0))
            for k in range(lo, min(hi, self.cols)):
                row[k] = " "
                self._faint[self.y][k] = False
                self._rev[self.y][k] = False
        elif final == "J":
            if a == 0:
                rows = range(self.y + 1, self.rows)
                self._csi("0", "K")
            elif a == 1:
                rows = range(0, self.y)
                self._csi("1", "K")
            else:
                rows = range(self.rows)
            for r in rows:
                self._grid[r] = [" "] * self.cols
                self._faint[r] = [False] * self.cols
                self._rev[r] = [False] * self.cols

    def _sgr(self, nums: list[int]) -> None:
        i = 0
        while i < len(nums):
            p = nums[i]
            if p in (38, 48, 58):  # extended colour: skip its 5;n or 2;r;g;b parameters
                is_256 = i + 1 < len(nums) and nums[i + 1] == 5
                if p == 38:
                    rest = nums[i + 2:i + 3] if is_256 else nums[i + 2:i + 5]
                    self._grey = _is_grey(is_256, rest)
                i += 3 if is_256 else 5
                continue
            if p == 0:
                self._dim = self._grey = self._reverse = False
            elif p == 22:
                self._dim = False
            elif p == 2:
                self._dim = True
            elif p == 7:
                self._reverse = True
            elif p == 27:
                self._reverse = False
            elif p == 90:
                self._grey = True
            elif p == 39 or 30 <= p <= 37 or 91 <= p <= 97:
                self._grey = False
            i += 1

    def lines(self, dim: bool = True) -> list[str]:
        """The screen's text rows; with dim=False, text drawn dim (like the prompt's placeholder) is left out.
        A reverse-video cell touching dim text is the cursor sitting on the placeholder's first letter: left out too."""
        if dim:
            return ["".join(r).rstrip() for r in self._grid]
        out = []
        for row, faint, rev in zip(self._grid, self._faint, self._rev):
            n = len(row)
            hidden = [f or (v and ((k + 1 < n and faint[k + 1]) or (k > 0 and faint[k - 1])))
                      for k, (f, v) in enumerate(zip(faint, rev))]
            out.append("".join(" " if h else c for c, h in zip(row, hidden)).rstrip())
        return out


def _is_grey(is_256: bool, args: list[int]) -> bool:
    """Whether a 38;5;n or 38;2;r;g;b foreground is the mid grey Claude Code's themes use for faint text. Kept narrow:
    default, white and every coloured text stay "typed"."""
    if is_256:
        return bool(args) and (args[0] == 8 or 238 <= args[0] <= 250)
    if len(args) < 3:
        return False
    lo, hi = min(args), max(args)
    return hi - lo <= 12 and 70 <= lo and hi <= 170


class LazyScreen:
    """A Screen that only replays its output when somebody reads it. A session's output is mostly never read
    (only the model/remote flows, the interrupt watch and the prompt-box check look), and replaying it costs
    ~1 s per 4 MB on the event loop. Output waits in a buffer, fed in full and in order right before a read.

    The buffer is bounded: past 2 x max_pending characters the oldest are dropped down to max_pending (a
    120x32 grid shows only the tail of a burst that size). The cut moves forward to the next escape or
    newline so no half escape sequence is replayed, and the screen forgets any partial sequence and the dim
    attribute it was holding. Below the bound it is exactly a Screen fed eagerly."""

    MAX_PENDING = 256 * 1024

    def __init__(self, cols: int = 120, rows: int = 32, max_pending: int | None = None):
        self._screen = Screen(cols, rows)
        self._max = self.MAX_PENDING if max_pending is None else max_pending
        self._chunks: list[str] = []
        self._size = 0

    def feed(self, data: str) -> None:
        if not data:
            return
        self._chunks.append(data)
        self._size += len(data)
        if self._size > 2 * self._max:
            self._trim()

    def _trim(self) -> None:
        text = "".join(self._chunks)
        text = text[len(text) - self._max:]
        text = text[next((k for k, c in enumerate(text) if c in "\n\x1b"), len(text)):]
        self._screen.discard_partial()
        self._chunks, self._size = [text], len(text)

    def flush(self) -> Screen:
        if self._chunks:
            data = "".join(self._chunks)
            self._chunks, self._size = [], 0
            self._screen.feed(data)
        return self._screen

    def lines(self, dim: bool = True) -> list[str]:
        return self.flush().lines(dim)
