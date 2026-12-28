"""Reads Claude Code's own menus off a replayed screen (see screen.py): the /model picker, the Remote
Control panel and the remote-control status lines. Pure functions over screen lines.

Measured on Claude Code v2.1.312, v2.1.326, v2.1.327 and v2.1.353. The picker's rows are read from the screen and placed by
where they are drawn; the order below only places top rows scrolled out of view, and only when the visible rows
agree with it.

Claude Code draws its glyphs plainly unless it thinks the terminal is Windows Terminal (WT_SESSION and the like):
">" for the cursor and "√" for the current model instead of "❯" and "✔". Gyrus's sessions get the plain ones
(Gyrus is not started from a terminal), so every reader here takes both."""

import re
from dataclasses import dataclass, field

MODEL_LABELS = (
    "Default (recommended)", "Opus 5.5", "Fable 5.2", "Sonnet 5.5", "Haiku 5.5",
    "Fable 5.1", "Haiku 4.5", "Sonnet 5", "Opus 5", "Fable 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 4.6",
)
MODEL_TOP = 5  # the rest go under "Older models" in the dropdown, and under the picker's "More models" row

CURSOR = "❯"
CURSORS = ("❯", ">")  # Windows Terminal glyph, plain glyph
CHECK = "✔"
CHECKS = ("✔", "√")
_ROW = re.compile(r"^\s*(?P<cur>[❯>])?\s*[↑↓]?\s*(?P<n>\d{1,2})\.\s+(?P<rest>\S.*)$")
_MORE = re.compile(r"^\s*(?P<cur>[❯>])?\s*(?P<arrow>[▸▾])\s+More models\s*$")  # v2.1.326: older models fold here
_SCROLL = re.compile(r"^\s*(?P<dir>[↑↓])\s+(?P<n>\d+) more\s*$")  # a scrolled list: "↑ 3 more" / "↓ 5 more"
# Against some endpoints the rows are model families ("Opus") whose description names the model ("Opus 5.5 · ...").
_FAMILIES = ("Opus", "Sonnet", "Haiku", "Fable")
_FAMILY_MODEL = re.compile(r"^((?:Opus|Sonnet|Haiku|Fable) \d+(?:\.\d+)?)\b")
_SET = re.compile(r"Set model to (.+?) for this session only(?: with (\w+) effort)?")
_DEFAULT_MARK = re.compile(r"\s*\(default\)$")
MORE_ROW = "More models"  # its entry in Picker.order


@dataclass
class Picker:
    rows: dict[int, str]  # row number -> label
    cursor: int | None  # row number under ❯
    current: int | None  # row number marked ✔
    default_model: str | None  # what "Default (recommended)" resolves to, from its description
    more: str | None = None  # the "More models" row: "collapsed" (▸), "expanded" (▾), or None when not on screen
    on_more: bool = False  # the cursor is on the "More models" row
    order: list[str] = field(default_factory=list)  # the rows on screen top to bottom: labels and MORE_ROW
    above: int = 0  # rows scrolled away above the first one shown ("↑ 3 more")
    below: int = 0  # ... and below the last one ("↓ 5 more")


def _picker_lines(lines: list[str]) -> list[str] | None:
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "Select model":
            start = i
    if start is None:
        return None
    body = lines[start + 1:]
    for i, line in enumerate(body):
        # "Esc to cancel", lower-case since v2.1.353; a narrow tile wraps the footer, maybe inside it
        low, nxt = line.rstrip().lower(), (body[i + 1].strip().lower() if i + 1 < len(body) else "")
        if "esc to cancel" in low or (low.endswith(("esc", "esc to")) and nxt.startswith(("to cancel", "cancel"))):
            return body[:i]
    return None  # the footer isn't drawn yet: not a whole picker


def read_picker(lines: list[str]) -> Picker | None:
    body = _picker_lines(lines)
    if body is None:
        return None
    rows: dict[int, str] = {}
    order: list[str] = []
    cursor = current = None
    default_model = more = None
    on_more = False
    above = below = 0
    for line in body:
        sm = _SCROLL.match(line)
        if sm is not None:
            if sm.group("dir") == "↑":
                above = int(sm.group("n"))
            else:
                below = int(sm.group("n"))
            continue
        mm = _MORE.match(line)
        if mm is not None:
            more, on_more = ("collapsed" if mm.group("arrow") == "▸" else "expanded"), bool(mm.group("cur"))
            order.append(MORE_ROW)
            continue
        m = _ROW.match(line)
        if m is None:
            continue
        n, rest = int(m.group("n")), m.group("rest")
        check = next((c for c in CHECKS if c in rest), None)
        if check is not None:
            label, desc = (part.strip() for part in rest.split(check, 1))
            current = n
        else:
            parts = re.split(r"\s{2,}", rest.strip(), maxsplit=1)
            label, desc = parts[0], (parts[1] if len(parts) > 1 else "")
        if label in _FAMILIES and (fm := _FAMILY_MODEL.match(desc)):
            label = fm.group(1)  # "Opus" described as "Opus 5.5 · ...": the row picks Opus 5.5
        rows[n] = label
        order.append(label)
        if m.group("cur"):
            cursor = n
        if label == MODEL_LABELS[0] and desc:
            default_model = desc
    if not order:  # (a short tile may show "More models" alone)
        return None
    return Picker(rows, cursor, current, default_model, more, on_more, order, above, below)


# Moving the cursor. Claude Code's list holds the top rows 1-MODEL_TOP (always these, in this order), then the
# current model when it is an older one (row 6), then "More models", then (expanded) the older models. Rows on
# screen are placed by where they are drawn; rows scrolled out of view by that layout when it is certain, else
# the move only goes one row past the edge of the view and the hub looks again (see Hub._goto).

def _cursor_pos(p: Picker) -> int | None:
    """The cursor's place in the whole list (rows scrolled away above count)."""
    here = MORE_ROW if p.on_more else p.rows.get(p.cursor) if p.cursor is not None else None
    return None if here is None or here not in p.order else p.above + p.order.index(here)


def _top_known(p: Picker) -> bool:
    """The top rows on screen are the ones we know, in our order: then those scrolled away can be placed too."""
    return all(MODEL_LABELS[n - 1] == label for n, label in p.rows.items() if n <= MODEL_TOP)


def _more_pos(p: Picker) -> int | None:
    """Where "More models" sits in the whole list, on screen or not; None when that can't be known."""
    if MORE_ROW in p.order:
        return p.above + p.order.index(MORE_ROW)
    if p.below == 0 or p.current is None or not _top_known(p):
        return None
    return MODEL_TOP if p.current <= MODEL_TOP else MODEL_TOP + 1  # an older current model sits above it


def _rank(label: str, current: str | None = None) -> float | None:
    """A row's place in the list's order: the top rows, an older current model, "More models", the older ones."""
    if label == MORE_ROW:
        return MODEL_TOP + 0.5
    if label not in MODEL_LABELS:
        return None
    i = MODEL_LABELS.index(label)
    if i < MODEL_TOP:
        return i
    return MODEL_TOP if label == current else 2 * MODEL_TOP + i  # an older current model sits above "More models"


def _toward(p: Picker, here: int, target: str) -> int | None:
    """target is off screen: one row past the edge of the view on its side, or None when it isn't there."""
    rank = _rank(target)
    current = p.rows.get(p.current) if p.current is not None else None
    ranks = [r for label in p.order if (r := _rank(label, current)) is not None]
    if rank is None or not ranks:
        return None
    if p.below and rank > max(ranks):
        return p.above + len(p.order) - here
    if p.above and rank < min(ranks):
        return p.above - 1 - here
    return None


def picker_moves(p: Picker | None, target: str) -> int | None:
    """Rows to move (negative = up) from the cursor toward target: exact when target is on screen or is a top
    row, else a step past the edge of the view (the hub moves, reads the picker again and goes on). None when it
    can't be known, or target is folded under a collapsed "More models" (see picker_more_moves)."""
    if p is None or (here := _cursor_pos(p)) is None:
        return None
    if target in p.order and target != MORE_ROW:
        return p.above + p.order.index(target) - here
    if target not in MODEL_LABELS or not _top_known(p):
        return None  # the picker isn't in the order we know: don't guess
    n = MODEL_LABELS.index(target) + 1
    if n <= MODEL_TOP:
        return n - 1 - here
    if p.more == "collapsed" or (p.more is None and _more_pos(p) is not None):
        return None  # folded under "More models"
    return _toward(p, here, target)


def picker_more_moves(p: Picker | None, target: str) -> int | None:
    """Rows to move to the collapsed "More models" row when target is folded under it (Enter there expands it);
    None when nothing needs expanding, or it can't be known."""
    if p is None or p.more == "expanded" or target in p.rows.values() or (here := _cursor_pos(p)) is None:
        return None
    if target not in MODEL_LABELS[MODEL_TOP:] or not _top_known(p) or (to := _more_pos(p)) is None:
        return None
    return to - here


def picker_pos(lines: list[str]) -> int | None:
    """The cursor's place in the whole list of the open picker, or None."""
    p = read_picker(lines)
    return None if p is None else _cursor_pos(p)


def picker_on_more(lines: list[str], state: str) -> bool:
    """The cursor is on the "More models" row and it is in state ("collapsed" or "expanded")."""
    p = read_picker(lines)
    return p is not None and p.on_more and p.more == state


def picker_cursor_on(lines: list[str], target: str) -> bool:
    p = read_picker(lines)
    return p is not None and p.cursor is not None and p.rows.get(p.cursor) == target


def _set_match(lines: list[str]) -> re.Match | None:
    """The lowest "Set model to X for this session only[ with <level> effort]". In a narrow tile it wraps
    ("... for this session only" / "with high effort"), so each line is read together with the next."""
    for i in range(len(lines) - 1, -1, -1):
        if "Set model to" not in lines[i]:
            continue
        joined = " ".join(line.strip() for line in lines[i:i + 3])
        m = _SET.search(re.sub(r"\s+", " ", joined))
        if m:
            return m
    return None


def model_confirmed(lines: list[str], target: str, default_model: str | None) -> bool:
    """The picker has closed and the lowest "Set model to … for this session only" line names target."""
    if read_picker(lines) is not None:
        return False
    m = _set_match(lines)
    if m is None:
        return False
    name = m.group(1).strip()
    if _DEFAULT_MARK.sub("", name) == target:  # the default model's row prints "Fable 5.1 (default)"
        return True
    return target == MODEL_LABELS[0] and (name == default_model or "default" in name.lower())


def set_line(lines: list[str]) -> tuple[str, str | None] | None:
    """The lowest "Set model to X for this session only[ with <level> effort]": (X, level or None)."""
    m = _set_match(lines)
    if m is None:
        return None
    return _DEFAULT_MARK.sub("", m.group(1).strip()), (m.group(2).lower() if m.group(2) else None)


_CONFIRM_TITLES = {"Switch model?": "model", "Change effort level?": "effort"}
_SWITCH_YES = re.compile(r"1\.\s+Yes, switch to (.+?)\s*$")


def confirm_dialog(lines: list[str]) -> tuple[str, str] | None:
    """With the prompt cache warm, "s" in the picker asks first: "Switch model?" or "Change effort level?"
    (1. Yes, switch to X / 2. No, go back). ("model" or "effort", X), else None."""
    kind = next((_CONFIRM_TITLES[t] for line in lines if (t := line.strip()) in _CONFIRM_TITLES), None)
    if kind is None:
        return None
    for line in reversed(lines):
        m = _SWITCH_YES.search(line)
        if m:
            return kind, m.group(1)
    return None


def switch_dialog(lines: list[str]) -> str | None:
    """The model the "Switch model?" dialog offers to switch to, else None."""
    d = confirm_dialog(lines)
    return d[1] if d is not None and d[0] == "model" else None


EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")  # the picker's ←/→ order
# "◐ Medium effort (default) ←/→ to adjust" (v2.1.326, v2.1.353: "◉ xHigh", "◈ Max") or "● High effort" (v2.1.327,
# the hint is in the footer); a model without effort shows "○ Effort not supported for Haiku 4.5".
_EFFORT_LINE = re.compile(r"^\s*\S\s+(Low|Medium|High|xHigh|Max) effort\b")


def picker_effort(lines: list[str]) -> str | None:
    """The effort the open picker shows, lower-cased; None if absent."""
    body = _picker_lines(lines)
    for line in reversed(body if body is not None else []):
        m = _EFFORT_LINE.match(line)
        if m:
            return m.group(1).lower()
    return None


def remote_marker(lines: list[str]) -> str | None:
    """The lowest remote-control sign on screen: "panel" (the on-state menu), "consent" (first-time
    dialog), "on" ("/remote-control is active") or "off" ("Remote Control disconnected.")."""
    for line in reversed(lines):
        if "Disconnect this session" in line:
            return "panel"
        if "Never mind" in line:
            return "consent"
        if "Remote Control disconnected" in line:
            return "off"
        if "/remote-control is active" in line:
            return "on"
    return None


_PANEL_ITEMS = ("Disconnect this session", "Show QR code", "Continue")


def _panel(lines: list[str]) -> tuple[list[int], int | None] | None:
    top = None
    for i, line in enumerate(lines):
        if line.strip() == "Remote Control":
            top = i
    if top is None:
        return None
    found: dict[str, tuple[int, bool]] = {}
    for i, line in enumerate(lines[top + 1:]):
        s = line.strip()
        cur = s.startswith(CURSORS)
        s = s.lstrip("".join(CURSORS)).strip()
        for k, item in enumerate(_PANEL_ITEMS):
            if s == item or (item != "Continue" and s.startswith(item)):
                found[item] = (k, cur)
    if len(found) != len(_PANEL_ITEMS):
        return None
    cursor = next((k for k, cur in found.values() if cur), None)
    return [found[i][0] for i in _PANEL_ITEMS], cursor


def panel_moves(lines: list[str]) -> int | None:
    """Rows to move (negative = up) from the panel's cursor to "Disconnect this session"."""
    p = _panel(lines)
    if p is None or p[1] is None:
        return None
    return 0 - p[1]


def panel_cursor_on_disconnect(lines: list[str]) -> bool:
    p = _panel(lines)
    return p is not None and p[1] == 0




def _is_rule(line: str) -> bool:
    """A full-width line above or below the prompt box; the top one may carry a label ("─── History 3/27 ───")."""
    return line.startswith("───") and line.endswith("───") and line.count("─") >= 20

PROMPT_BOX_LINES = 40  # a taller draft than this isn't read; the keystroke tracking decides then


_PLACEHOLDER = re.compile(r'(?:Try|ry) ".*"')  # Claude Code's suggestion; "ry" when the cursor cell ate the T


def prompt_text(lines: list[str]) -> str | None:
    """What the prompt box holds: the text after its ❯ and on the rows under it, up to the closing rule.
    "" when it is empty (pass Screen.lines(dim=False), so the dim placeholder doesn't count). None when no
    whole box is on screen: a menu or the transcript view is open, or the box is still being drawn."""
    for i in range(len(lines) - 1, 0, -1):
        if not (lines[i].startswith(CURSORS) and _is_rule(lines[i - 1])):
            continue
        body = [lines[i][1:]]  # after the one-character ❯ or >
        for line in lines[i + 1:i + PROMPT_BOX_LINES]:
            if _is_rule(line):
                text = "\n".join(row.strip() for row in body).strip()
                # the placeholder drawn in some way the screen doesn't see as dim still isn't a draft
                return "" if _PLACEHOLDER.fullmatch(text) else text
            body.append(line)
        return None
    return None


_INTERRUPTED = re.compile(r"⎿\s*Interrupted\b")


def interrupted(lines: list[str]) -> bool:
    """Claude's "⎿ Interrupted · What should Claude do instead?": Esc stopped the turn (no Stop hook fires)."""
    return any(_INTERRUPTED.search(line) for line in lines)
