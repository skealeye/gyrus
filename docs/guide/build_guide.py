"""Build docs/Gyrus-User-Guide.pdf from docs/guide/user-guide.md.

    python docs/guide/build_guide.py [--out PATH]

Needs reportlab (pip install reportlab) and the Windows fonts Segoe UI, Segoe UI Symbol and Consolas. The version on the
title page comes from gyrus/__init__.py, the date is today's. The diagrams are drawn here as vectors (no screenshots).
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, ListFlowable, ListItem, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = HERE / "user-guide.md"
DEFAULT_OUT = ROOT / "docs" / "Gyrus-User-Guide.pdf"
LOGO = ROOT / "assets" / "icons" / "icon-256.png"
FONTS = Path("C:/Windows/Fonts")

# --- fonts -------------------------------------------------------------------------------------------------------------
pdfmetrics.registerFont(TTFont("Body", str(FONTS / "segoeui.ttf")))
pdfmetrics.registerFont(TTFont("Body-Bold", str(FONTS / "segoeuib.ttf")))
pdfmetrics.registerFont(TTFont("Body-Italic", str(FONTS / "segoeuii.ttf")))
pdfmetrics.registerFont(TTFont("Body-Semi", str(FONTS / "seguisb.ttf")))
pdfmetrics.registerFont(TTFont("Sym", str(FONTS / "seguisym.ttf")))
pdfmetrics.registerFont(TTFont("Mono", str(FONTS / "consola.ttf")))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic", boldItalic="Body-Bold")


def _cmap(name: str) -> set[int]:
    return set(pdfmetrics.getFont(name).face.charToGlyph)


HAS = {"Body": _cmap("Body"), "Mono": _cmap("Mono")}

# --- colours (the app's default theme, Comfy Dark, for the diagrams; a light print palette for the text) ----------
C = {k: colors.HexColor(v) for k, v in {
    "page": "#1a1b1e", "well": "#141517", "card": "#25262b", "hover": "#2c2e33", "border": "#373a40", "text": "#c1c2c5",
    "bright": "#e9ecef", "muted": "#909296", "accent": "#228be6", "ok": "#69db7c", "warn": "#ffc078", "err": "#ff8787",
    "blue": "#4dabf7", "green": "#69db7c", "orange": "#ffa94d", "violet": "#da77f2", "red": "#ff8787", "cyan": "#3bc9db",
    "ink": "#1f2328", "sub": "#57606a", "rule": "#d0d7de", "tint": "#eef4fb", "kbd": "#eef0f3", "head": "#e3ecf7",
    "brand": "#1971c2", "marker": "#e8590c",
}.items()}

# --- styles ------------------------------------------------------------------------------------------------------------
BASE = ParagraphStyle("base", fontName="Body", fontSize=10, leading=14.2, textColor=C["ink"], spaceAfter=6)
S = {
    "body": BASE,
    "h1": ParagraphStyle("h1", parent=BASE, fontName="Body-Bold", fontSize=22, leading=27, textColor=C["brand"], spaceBefore=0, spaceAfter=10),
    "h2": ParagraphStyle("h2", parent=BASE, fontName="Body-Bold", fontSize=13, leading=17, textColor=C["ink"], spaceBefore=10, spaceAfter=4),
    "cell": ParagraphStyle("cell", parent=BASE, fontSize=9, leading=12.2, spaceAfter=0),
    "cellh": ParagraphStyle("cellh", parent=BASE, fontName="Body-Bold", fontSize=9, leading=12.2, spaceAfter=0),
    "note": ParagraphStyle("note", parent=BASE, fontSize=9.5, leading=13.5, spaceAfter=0),
    "li": ParagraphStyle("li", parent=BASE, spaceAfter=2),
    "toc0": ParagraphStyle("toc0", parent=BASE, fontName="Body-Semi", fontSize=11, leading=17, leftIndent=0, spaceAfter=0),
    "toc1": ParagraphStyle("toc1", parent=BASE, fontSize=9.5, leading=13, leftIndent=18, textColor=C["sub"], spaceAfter=0),
}

PAGE_W, PAGE_H = letter
MARGIN = 0.9 * inch
FRAME_W = PAGE_W - 2 * MARGIN


# --- inline markup -----------------------------------------------------------------------------------------------------
def _esc(text: str, font: str = "Body") -> str:
    """Escape for Paragraph XML, and put characters the font lacks (⋯ ▾ ⛶ …) in Segoe UI Symbol."""
    out = []
    for ch in text:
        e = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}.get(ch, ch)
        if ord(ch) > 0x7F and ord(ch) not in HAS[font]:
            e = f'<font name="Sym">{e}</font>'
        out.append(e)
    return "".join(out)


INLINE = re.compile(r"\*\*(.+?)\*\*|`(.+?)`")


def inline(text: str) -> str:
    out, pos = [], 0
    for m in INLINE.finditer(text):
        out.append(_esc(text[pos:m.start()]))
        if m.group(1) is not None:
            out.append(f"<b>{inline(m.group(1))}</b>")
        else:
            out.append(f'<font backColor="#eef0f3">\u2009<font name="Mono" size="8.6" color="#24292f">{_esc(m.group(2), "Mono")}</font>\u2009</font>')
        pos = m.end()
    out.append(_esc(text[pos:]))
    return "".join(out)


def P(text: str, style: str = "body") -> Paragraph:
    return Paragraph(inline(text), S[style])


# --- document with a table of contents and PDF outline ----------------------------------------------------------------
class GuideDoc(BaseDocTemplate):
    def __init__(self, path: str, version: str, **kw):
        super().__init__(path, pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
                         title="Gyrus User Guide", author="Gyrus", subject=f"Gyrus {version} user guide", **kw)
        self.version = version
        frame = Frame(MARGIN, MARGIN, FRAME_W, PAGE_H - 2 * MARGIN, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate("title", [frame], onPage=self._title_page),
                               PageTemplate("body", [frame], onPage=self._body_page)])
        self._n = 0

    def beforeDocument(self):
        self._n = 0  # multiBuild runs several passes: the bookmark keys must be the same in each

    def afterFlowable(self, f):
        level = getattr(f, "toc_level", None)
        if level is None:
            return
        text = f.toc_text
        key = f"h{self._n}"
        self._n += 1
        self.canv.bookmarkPage(key)
        self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
        self.notify("TOCEntry", (level, text, self.page, key))

    def _title_page(self, c, doc):
        c.saveState()
        c.setFillColor(C["page"])
        c.rect(0, PAGE_H * 0.42, PAGE_W, PAGE_H * 0.58, stroke=0, fill=1)
        if LOGO.exists():
            c.drawImage(str(LOGO), PAGE_W / 2 - 70, PAGE_H * 0.62, 140, 140, mask="auto")
        c.setFillColor(C["bright"])
        c.setFont("Body-Bold", 46)
        c.drawCentredString(PAGE_W / 2, PAGE_H * 0.52, "Gyrus")
        c.setFillColor(C["text"])
        c.setFont("Body", 16)
        c.drawCentredString(PAGE_W / 2, PAGE_H * 0.475, "User Guide")
        c.setFillColor(C["ink"])
        c.setFont("Body", 13)
        c.drawCentredString(PAGE_W / 2, PAGE_H * 0.34, "Run many Claude Code sessions side by side, in one window")
        c.setFillColor(C["sub"])
        c.setFont("Body", 11)
        c.drawCentredString(PAGE_W / 2, PAGE_H * 0.30, f"Version {doc.version}  \u00b7  {doc.date}")
        c.restoreState()

    def _body_page(self, c, doc):
        c.saveState()
        c.setStrokeColor(C["rule"])
        c.setLineWidth(0.5)
        c.line(MARGIN, MARGIN - 18, PAGE_W - MARGIN, MARGIN - 18)
        c.setFont("Body", 8.5)
        c.setFillColor(C["sub"])
        c.drawString(MARGIN, MARGIN - 30, f"Gyrus User Guide  \u00b7  version {doc.version}")
        c.drawRightString(PAGE_W - MARGIN, MARGIN - 30, str(doc.page))
        c.restoreState()


class Heading(Paragraph):
    def __init__(self, text: str, level: int, number: str):
        label = f"{number}\u2002{text}" if number else text
        super().__init__(inline(label), S["h1" if level == 0 else "h2"])
        self.toc_level = level
        self.toc_text = f"{number}  {text}" if number else text


# --- diagrams ----------------------------------------------------------------------------------------------------------
def rrect(c, x, y, w, h, r=3, fill=None, stroke=None, width=0.6):
    c.setLineWidth(width)
    if fill is not None:
        c.setFillColor(fill)
    if stroke is not None:
        c.setStrokeColor(stroke)
    c.roundRect(x, y, w, h, r, stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)


def text(c, x, y, s, size=6, color=None, font="Body", anchor="l"):
    """Draw text, falling back to Segoe UI Symbol for characters Segoe UI lacks. Returns the width drawn."""
    runs, cur, cur_font = [], "", None
    for ch in s:
        f = font if (ord(ch) < 0x80 or ord(ch) in HAS.get(font, HAS["Body"])) else "Sym"
        if cur and f != cur_font:
            runs.append((cur_font, cur))
            cur = ""
        cur_font = f
        cur += ch
    if cur:
        runs.append((cur_font, cur))
    total = sum(pdfmetrics.stringWidth(t, f, size) for f, t in runs)
    x0 = x - total / 2 if anchor == "c" else x - total if anchor == "r" else x
    c.setFillColor(color or C["text"])
    for f, t in runs:
        c.setFont(f, size)
        c.drawString(x0, y, t)
        x0 += pdfmetrics.stringWidth(t, f, size)
    return total


def marker(c, x, y, n, r=6.2):
    c.setFillColor(C["marker"])
    c.setStrokeColor(colors.white)
    c.setLineWidth(1)
    c.circle(x, y, r, stroke=1, fill=1)
    text(c, x, y - 2.4, str(n), size=7, color=colors.white, font="Body-Bold", anchor="c")


def leader(c, x1, y1, x2, y2):
    c.setStrokeColor(C["marker"])
    c.setLineWidth(0.8)
    c.line(x1, y1, x2, y2)


def term_lines(c, x, y, w, h, seed=0):
    """A few gray bars standing in for terminal text."""
    widths = [0.62, 0.45, 0.8, 0.35, 0.7, 0.5, 0.58, 0.3, 0.66, 0.42]
    yy = y + h - 9
    i = seed
    while yy > y + 4:
        c.setFillColor(C["muted"] if i % 4 else C["accent"])
        c.rect(x + 6, yy, (w - 12) * widths[i % len(widths)], 2.2, stroke=0, fill=1)
        yy -= 7
        i += 1


def mini_tile(c, x, y, w, h, name, color, state, pill, glow=None, seed=0, buttons=True):
    if glow is not None:
        c.setStrokeColor(glow)
        c.setLineWidth(2.2)
        c.roundRect(x - 1.5, y - 1.5, w + 3, h + 3, 5, stroke=1, fill=0)
    rrect(c, x, y, w, h, 4, fill=C["card"], stroke=C["border"])
    hh = 14
    c.setFillColor(color)
    c.rect(x + 5, y + h - hh + 4, 3, 6, stroke=0, fill=1)
    text(c, x + 11, y + h - hh + 4.5, name, 6, C["bright"], "Body-Semi")
    pw = pdfmetrics.stringWidth(pill, "Body", 5) + 8
    px = x + 14 + pdfmetrics.stringWidth(name, "Body-Semi", 6)
    rrect(c, px, y + h - hh + 3, pw, 8, 4, fill=C["hover"])
    text(c, px + 4, y + h - hh + 5, pill, 5, state)
    if buttons:
        bx = x + w - 8
        text(c, bx, y + h - hh + 4.5, "\u2715", 5.5, C["muted"], anchor="r")
        bx -= 14
        for g in ("\u22ef", "\u26f6", "\u29c9", "\u25be"):
            text(c, bx, y + h - hh + 4.5, g, 5.5, C["muted"], anchor="r")
            bx -= 9
    body_y, body_h = y + 13, h - hh - 13
    c.setFillColor(C["well"])
    c.rect(x + 3, body_y, w - 6, body_h, stroke=0, fill=1)
    term_lines(c, x + 3, body_y, w - 6, body_h, seed)
    # controls bar
    cx = x + 6
    for lab in ("Model \u25be", "Thinking \u25be", "Verbose \u25be"):
        tw = pdfmetrics.stringWidth(lab, "Body", 4.6) + 6
        if cx + tw > x + w - 6:
            break
        rrect(c, cx, y + 3.5, tw, 7, 2, fill=C["hover"])
        text(c, cx + 3, y + 5.6, lab, 4.6, C["text"])
        cx += tw + 3


class WindowDiagram(Flowable):
    """The whole window: title bar, sideline, field of four tiles; numbered to match the table that follows."""

    def __init__(self, version: str):
        super().__init__()
        self.version = version
        self.width, self.height = FRAME_W, 330

    def draw(self):
        c = self.canv
        W, H = self.width, self.height
        top_pad, bot_pad = 22, 4
        wx, wy, ww, wh = 0, bot_pad, W, H - top_pad - bot_pad
        rrect(c, wx, wy, ww, wh, 6, fill=C["page"], stroke=C["border"], width=1)
        # title bar
        tb = 24
        ty = wy + wh - tb
        c.setFillColor(C["well"])
        c.roundRect(wx, ty, ww, tb, 6, stroke=0, fill=1)
        c.rect(wx, ty, ww, 6, stroke=0, fill=1)
        mid = ty + tb / 2 - 2.2
        marks = {}
        # 1 sideline toggle
        rrect(c, 8, ty + 6, 13, 12, 2, stroke=C["muted"])
        c.setFillColor(C["muted"])
        c.rect(10, ty + 8, 3, 8, stroke=0, fill=1)
        marks[1] = 14.5
        x = 27
        if LOGO.exists():
            c.drawImage(str(LOGO), x, ty + 5, 14, 14, mask="auto")
        x += 17
        x += text(c, x, mid, "Gyrus", 7, C["bright"], "Body-Bold") + 3
        x += text(c, x, mid, self.version, 5.5, C["muted"]) + 8
        c.setStrokeColor(C["border"])
        c.line(x, ty + 6, x, ty + 18)
        x += 7
        # 2 meters
        m0 = x
        for lab, pct, col in (("5-hour", 0.42, C["accent"]), ("Weekly", 0.18, C["accent"])):
            x += text(c, x, mid, lab, 5.5, C["muted"]) + 3
            rrect(c, x, ty + 10, 20, 4, 2, fill=C["border"])
            rrect(c, x, ty + 10, 20 * pct, 4, 2, fill=col)
            x += 23
            x += text(c, x, mid, f"{int(pct * 100)}%", 5.5, C["text"]) + 6
        marks[2] = (m0 + x - 8) / 2
        # 3 waiting pill
        wtxt = "2 waiting"
        wpw = pdfmetrics.stringWidth(wtxt, "Body", 5.5) + 33
        rrect(c, x, ty + 5.5, wpw, 13, 6.5, fill=colors.HexColor("#3a3328"), stroke=C["warn"], width=0.5)
        c.setFillColor(C["warn"])
        c.circle(x + 6, ty + 12, 2, stroke=0, fill=1)
        text(c, x + 11, mid, wtxt, 5.5, C["warn"])
        kx = x + 14 + pdfmetrics.stringWidth(wtxt, "Body", 5.5)
        rrect(c, kx, ty + 8, 16, 8, 2, fill=C["card"])
        text(c, kx + 8, ty + 10.2, "Ctrl+J", 4, C["muted"], anchor="c")
        marks[3] = x + wpw / 2
        # right side, from the right edge
        rx = ww - 8
        # 8 gear
        text(c, rx, mid - 0.5, "\u2699", 9, C["text"], anchor="r")
        marks[8] = rx - 4.5
        rx -= 16
        # 7 new session
        ns = "+ New session"
        nw = pdfmetrics.stringWidth(ns, "Body-Semi", 6) + 12
        rrect(c, rx - nw, ty + 5, nw, 14, 3, fill=C["accent"])
        text(c, rx - nw / 2, mid, ns, 6, colors.white, "Body-Semi", anchor="c")
        marks[7] = rx - nw / 2
        rx -= nw + 5
        # 6 layout
        lt = "Layout: Quad \u25be"
        lw = pdfmetrics.stringWidth(lt, "Body", 6) + 14
        rrect(c, rx - lw, ty + 5, lw, 14, 3, fill=C["card"], stroke=C["border"])
        text(c, rx - lw / 2, mid, lt, 6, C["text"], anchor="c")
        marks[6] = rx - lw / 2
        rx -= lw + 5
        # 5 catch up
        ct = "Catch up"
        cw = pdfmetrics.stringWidth(ct, "Body", 6) + 14
        rrect(c, rx - cw, ty + 5, cw, 14, 3, fill=C["card"], stroke=C["border"])
        text(c, rx - cw / 2, mid, ct, 6, C["text"], anchor="c")
        marks[5] = rx - cw / 2
        rx -= cw + 6
        # 4 agents chip
        rrect(c, rx - 24, ty + 6, 24, 12, 6, fill=C["card"], stroke=C["border"])
        text(c, rx - 19, mid, "\U0001f575", 6, C["text"])
        text(c, rx - 9, mid, "3", 6, C["bright"], "Body-Bold")
        c.setFillColor(C["ok"])
        c.circle(rx - 2, ty + 16.5, 1.8, stroke=0, fill=1)
        marks[4] = rx - 12
        for n, mx in marks.items():
            leader(c, mx, ty + tb - 3, mx, H - 9)
            marker(c, mx, H - 9, n)

        # sideline
        sx, sw = 6, 96
        sy0, sy1 = wy + 6, ty - 6
        rrect(c, sx, sy0, sw, sy1 - sy0, 4, fill=C["well"])
        chips = [("api-server", C["green"], C["warn"]), ("docs-site", C["violet"], C["ok"]), ("data-tools", C["orange"], C["muted"]),
                 ("scripts", C["cyan"], C["err"])]
        cy = sy1 - 22
        for name, col, dot in chips:
            rrect(c, sx + 5, cy, sw - 10, 16, 3, fill=C["card"])
            c.setFillColor(col)
            c.rect(sx + 5, cy, 3, 16, stroke=0, fill=1)
            text(c, sx + 12, cy + 5.3, name, 6, C["bright"])
            c.setFillColor(dot)
            c.circle(sx + sw - 12, cy + 8, 2.4, stroke=0, fill=1)
            cy -= 20
        # asleep zone
        ay = sy0 + 40
        c.setStrokeColor(C["border"])
        c.line(sx + 6, ay + 10, sx + sw - 6, ay + 10)
        text(c, sx + 7, ay + 1, "ASLEEP  2", 5, C["muted"], "Body-Bold")
        for i, (name, col, age) in enumerate((("old-notes", C["blue"], "40m"), ("prototype", C["red"], "2d"))):
            yy = ay - 12 - i * 13
            c.setFillColor(col)
            c.rect(sx + 6, yy, 2, 9, stroke=0, fill=1)
            text(c, sx + 11, yy + 1.5, "\u263e", 7.5, C["muted"], "Sym")
            text(c, sx + 21, yy + 2, name, 5.6, C["muted"])
            text(c, sx + sw - 8, yy + 2, age, 5.2, C["muted"], anchor="r")
        marker(c, sx + sw / 2, sy0 + 76, 9)

        # field: quad
        fx, fy = sx + sw + 6, wy + 6
        fw, fh = ww - fx - 6, ty - 6 - fy
        g = 5
        tw, th = (fw - g) / 2, (fh - g) / 2
        tiles = [
            (fx, fy + th + g, "my-project", C["blue"], C["warn"], "Your turn \u00b7 3m", C["warn"]),
            (fx + tw + g, fy + th + g, "website", C["green"], C["accent"], "Working \u00b7 1m 20s", None),
            (fx, fy, "backend", C["orange"], C["err"], "Needs permission", C["err"]),
            (fx + tw + g, fy, "notes", C["violet"], C["muted"], "Idle \u00b7 12m", None),
        ]
        for i, (x0, y0, name, col, st, pill, glow) in enumerate(tiles):
            mini_tile(c, x0, y0, tw, th, name, col, st, pill, glow, seed=i * 3)
        marker(c, fx + tw + g / 2, fy + th + g / 2, 10)
        marker(c, fx + tw / 2 + 22, fy + th + g + th * 0.48, 11)


class TileDiagram(Flowable):
    """One tile, large, with its header buttons named."""

    def __init__(self):
        super().__init__()
        self.width, self.height = FRAME_W, 230

    def draw(self):
        c = self.canv
        W = self.width
        x, y, w, h = 0, 30, W, 150
        c.setStrokeColor(C["warn"])
        c.setLineWidth(2.4)
        c.roundRect(x + 1, y - 1.5, w - 2, h + 3, 6, stroke=1, fill=0)
        rrect(c, x + 2.5, y, w - 5, h, 5, fill=C["card"], stroke=C["border"])
        hh = 22
        hy = y + h - hh
        mid = hy + 7.5
        c.setFillColor(C["blue"])
        c.rect(x + 9, hy + 6, 4, 10, stroke=0, fill=1)
        xx = x + 18
        xx += text(c, xx, mid, "my-project", 8.5, C["bright"], "Body-Semi") + 6
        pill = "Your turn \u00b7 3m"
        pw = pdfmetrics.stringWidth(pill, "Body", 7) + 10
        rrect(c, xx, hy + 4.5, pw, 13, 6.5, fill=colors.HexColor("#3a3328"))
        text(c, xx + 5, mid, pill, 7, C["warn"])
        labels = [("Name", x + 40), ("Status", xx + pw / 2)]
        xx += pw + 6
        rrect(c, xx, hy + 4.5, 26, 13, 6.5, fill=C["hover"], stroke=C["border"])
        text(c, xx + 4, mid, "\U0001f575", 7.5, C["text"])
        text(c, xx + 15, mid, "2", 7.5, C["bright"], "Body-Bold")
        labels.append(("Agents", xx + 13))
        # buttons from the right
        bx = w - 12
        right = []

        def btn(glyph, label, color=C["text"], size=9, extra=0):
            nonlocal bx
            gw = pdfmetrics.stringWidth(glyph, "Sym", size)
            text(c, bx, mid - 0.5, glyph, size, color, "Sym", anchor="r")
            right.append((label, bx - gw / 2))
            bx -= gw + 11 + extra

        btn("\u2715", "Close", C["text"], 8.5, extra=8)
        c.setStrokeColor(C["border"])
        c.line(bx + 12, hy + 5, bx + 12, hy + 17)
        btn("\u22ef", "More")
        btn("\u2715", "Dismiss", C["muted"], 8)
        btn("\u26f6", "Full screen")
        btn("\u29c9", "Pop out")
        btn("\u25be", "Minimize")
        btn("\U0001f4cc", "Pin", C["red"], 8)
        # view switch
        seg_w = 34
        rrect(c, bx - seg_w, hy + 4.5, seg_w, 13, 3, fill=C["well"], stroke=C["border"])
        rrect(c, bx - seg_w + 1, hy + 5.5, seg_w / 2 - 1, 11, 2, fill=C["hover"])
        text(c, bx - seg_w + seg_w / 4, mid, ">_", 6.5, C["bright"], "Mono", anchor="c")
        text(c, bx - seg_w / 4, mid - 0.5, "\U0001f4ac", 7, C["muted"], "Sym", anchor="c")
        right.append(("View", bx - seg_w / 2))
        bx -= seg_w + 10
        btn("\U0001f4e1", "Remote", C["ok"], 8.5)
        btn("\u23fa", "Record", C["text"], 8.5)
        btn("\U0001f4f7", "Screenshot", C["text"], 8.5)
        labels.extend(reversed(right))
        # labels above, alternating two rows
        for i, (lab, lx) in enumerate(labels):
            row = i % 2
            ly = y + h + 14 + row * 12
            c.setStrokeColor(C["marker"])
            c.setLineWidth(0.6)
            c.line(lx, hy + hh - 3, lx, ly - 2)
            text(c, lx, ly, lab, 6.8, C["marker"], "Body-Semi", anchor="c")
        # body
        by, bh = y + 22, h - hh - 24
        c.setFillColor(C["well"])
        c.rect(x + 6, by, w - 12, bh, stroke=0, fill=1)
        term_lines(c, x + 6, by, w - 12, bh, 1)
        # controls bar
        cx = x + 10
        for lab in ("Model: Opus \u25be", "Thinking: High \u25be", "Verbose: Off \u25be", "Snippets \u25be", "\u25a0 Cancel"):
            tw = pdfmetrics.stringWidth(lab, "Body", 6.5) + 10
            rrect(c, cx, y + 6, tw, 12, 3, fill=C["hover"], stroke=C["border"])
            text(c, cx + 5, y + 9.5, lab, 6.5, C["text"])
            cx += tw + 5
        text(c, w - 12, y + 9.5, "58.2k in \u00b7 9.4k out \u00b7 context 34% \u00b7 \u22483% of 5h", 6.5, C["muted"], anchor="r")
        text(c, 4, 14, "Header (top)  \u00b7  Terminal (middle)  \u00b7  Controls bar (bottom). Amber frame: the session is waiting for you.",
             7, C["sub"])


class ControlsDiagram(Flowable):
    """The controls bar, larger, with each part named below."""

    def __init__(self):
        super().__init__()
        self.width, self.height = FRAME_W, 62

    def draw(self):
        c = self.canv
        W = self.width
        y = 26
        rrect(c, 0, y, W, 26, 4, fill=C["card"], stroke=C["border"])
        cx = 8
        names = []
        for lab, name in (("Model: Opus \u25be", "Model"), ("Thinking: High \u25be", "Thinking"), ("Verbose: Off \u25be", "Verbose"),
                          ("Snippets \u25be", "Snippets"), ("\u25a0 Cancel", "Cancel")):
            tw = pdfmetrics.stringWidth(lab, "Body", 7) + 12
            rrect(c, cx, y + 6, tw, 14, 3, fill=C["hover"], stroke=C["border"])
            text(c, cx + 6, y + 10.2, lab, 7, C["text"])
            names.append((name, cx + tw / 2))
            cx += tw + 6
        st = "58.2k in \u00b7 9.4k out \u00b7 context 34% \u00b7 \u22483% of 5h"
        text(c, W - 8, y + 10.2, st, 7, C["muted"], anchor="r")
        names.append(("Stats line", W - 8 - pdfmetrics.stringWidth(st, "Body", 7) / 2))
        for name, nx in names:
            c.setStrokeColor(C["marker"])
            c.setLineWidth(0.6)
            c.line(nx, y + 5, nx, 13)
            text(c, nx, 4, name, 7, C["marker"], "Body-Semi", anchor="c")


# --- markdown -> flowables ---------------------------------------------------------------------------------------------
LIST_RE = re.compile(r"^(\s*)(- |\d+\. )(.*)$")


def make_table(rows: list[list[str]]) -> Table:
    ncol = len(rows[0])
    data = [[Paragraph(inline(cell), S["cellh" if r == 0 else "cell"]) for cell in row] for r, row in enumerate(rows)]
    if ncol == 3 and rows[0][0].strip() == "#":
        widths = [0.32 * inch, 1.25 * inch]
        widths.append(FRAME_W - sum(widths))
    elif ncol == 2:
        longest = max(len(re.sub(r"[`*]", "", r[0])) for r in rows)
        first = min(max(longest * 5.6 + 14, 0.9 * inch), FRAME_W * 0.36)
        widths = [first, FRAME_W - first]
    else:
        widths = [FRAME_W / ncol] * ncol
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), C["head"]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, C["brand"]),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, C["rule"]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for r in range(1, len(rows)):
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#f7f9fb")))
    t.setStyle(TableStyle(style))
    return t


def make_note(text_: str) -> Table:
    t = Table([[Paragraph(inline(text_), S["note"])]], colWidths=[FRAME_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C["tint"]),
        ("LINEBEFORE", (0, 0), (0, -1), 3, C["brand"]),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def make_list(items: list[tuple[int, str, str]]) -> ListFlowable:
    """items: (indent, marker, text). Indented items nest under the item before them."""
    top: list = []
    i = 0
    numbered = items[0][1].strip().endswith(".")
    while i < len(items):
        ind, _, txt = items[i]
        kids = []
        j = i + 1
        while j < len(items) and items[j][0] > ind:
            kids.append(items[j])
            j += 1
        content = [Paragraph(inline(txt), S["li"])]
        if kids:
            content.append(make_list([(k[0] - kids[0][0], k[1], k[2]) for k in kids]))
        top.append(ListItem(content, leftIndent=16 if numbered else 14))
        i = j
    if numbered:
        return ListFlowable(top, bulletType="1", bulletFontName="Body-Bold", bulletFontSize=9.5, leftIndent=16, bulletDedent=14,
                            spaceAfter=4)
    return ListFlowable(top, bulletType="bullet", start="\u2022", bulletFontName="Body", bulletFontSize=9.5, leftIndent=14,
                        bulletColor=C["brand"], spaceAfter=4)


def parse(md: str, version: str) -> list:
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
    lines = md.splitlines()
    story: list = []
    chapter = 0
    section = 0
    i = 0
    first_chapter = True
    para: list[str] = []

    def flush_para():
        if para:
            story.append(P(" ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush_para()
            i += 1
            continue
        if line.startswith("# "):
            flush_para()
            chapter += 1
            section = 0
            if not first_chapter:
                story += [CondPageBreak(3.2 * inch), Spacer(1, 16)]
            first_chapter = False
            story.append(Heading(line[2:].strip(), 0, str(chapter)))
            i += 1
            continue
        if line.startswith("## "):
            flush_para()
            section += 1
            story.append(Heading(line[3:].strip(), 1, f"{chapter}.{section}"))
            i += 1
            continue
        if stripped.startswith("[[diagram:"):
            flush_para()
            kind = stripped[len("[[diagram:"):-2]
            d = {"window": lambda: WindowDiagram(version), "tile": TileDiagram, "controls": ControlsDiagram}[kind]()
            story += [Spacer(1, 4), d, Spacer(1, 8)]
            i += 1
            continue
        if stripped.startswith("|"):
            flush_para()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            t = make_table(rows)
            story += [KeepTogether(t) if len(rows) <= 12 else t, Spacer(1, 8)]
            continue
        if stripped.startswith(">"):
            flush_para()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            story += [Spacer(1, 2), make_note(" ".join(buf)), Spacer(1, 8)]
            continue
        m = LIST_RE.match(line)
        if m:
            flush_para()
            items = []
            while i < len(lines):
                m = LIST_RE.match(lines[i])
                if m:
                    items.append((len(m.group(1)), m.group(2), m.group(3).strip()))
                elif lines[i].strip() and lines[i].startswith("  ") and items:
                    ind, mk, txt = items[-1]
                    items[-1] = (ind, mk, txt + " " + lines[i].strip())
                else:
                    break
                i += 1
            story.append(make_list(items))
            continue
        para.append(line)
        i += 1
    flush_para()
    return story


# --- build -------------------------------------------------------------------------------------------------------------
def app_version() -> str:
    text_ = (ROOT / "gyrus" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text_).group(1)


def build(out: Path) -> None:
    version = app_version()
    doc = GuideDoc(str(out), version)
    doc.date = dt.date.today().strftime("%B %d, %Y").replace(" 0", " ")
    toc = TableOfContents()
    toc.levelStyles = [S["toc0"], S["toc1"]]
    toc.dotsMinLevel = 0
    story: list = [NextPageTemplate("body"), PageBreak(),
                   Paragraph("Contents", S["h1"]), Spacer(1, 4), toc, PageBreak()]
    story += parse(SOURCE.read_text(encoding="utf-8"), version)
    doc.multiBuild(story)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    build(args.out)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
