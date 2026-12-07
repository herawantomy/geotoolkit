"""Lay out a parsed manuscript on A4 pages and render it to PDF with matplotlib only (no LaTeX).

Layout happens in two steps so it can be tested without drawing:

1. :func:`compose` turns a :class:`~geotoolkit.manuscript_pdf.parse.Manuscript` into pages of simple drawing
   operations (text, rule, image, box) positioned in points from the top-left corner. Text is wrapped with
   real font metrics from matplotlib's font machinery.
2. :func:`render_pages` draws each page on a matplotlib ``Figure`` and writes them through ``PdfPages``.

The layout is a flow: blocks fill the current column top to bottom, then the next column, then the next page.
Figures and tables are placed where they occur (moved to the next column if they do not fit); there is no
float placement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure as MplFigure
from matplotlib.font_manager import FontProperties
from matplotlib.image import imread
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.textpath import TextToPath

from .parse import BulletList, Figure, Heading, Manuscript, Paragraph, Table

A4 = (595.28, 841.89)                 # points


@dataclass
class PageStyle:
    """Page geometry and typography (all sizes in points).

    Raises:
        ValueError: ``columns`` is not 1 or 2.
    """

    columns: int = 2
    width: float = A4[0]
    height: float = A4[1]
    margin_top: float = 64.0
    margin_bottom: float = 62.0
    margin_left: float = 54.0
    margin_right: float = 54.0
    gutter: float = 18.0
    family: str = "DejaVu Serif"
    body_size: float = 9.0
    leading: float = 1.32
    title_size: float = 16.0
    author_size: float = 10.0
    abstract_size: float = 8.8
    heading_sizes: tuple[float, float, float] = (11.0, 9.8, 9.2)
    caption_size: float = 8.0
    table_size: float = 7.8
    min_table_size: float = 7.0
    running_size: float = 7.5
    paragraph_gap: float = 4.0
    figure_max_height: float = 0.55   # fraction of the column height
    figure_min_scale: float = 0.6     # a figure may shrink to this fraction to fit the space left

    def __post_init__(self) -> None:
        if self.columns not in (1, 2):
            raise ValueError("columns must be 1 or 2")

    @property
    def text_width(self) -> float:
        """Width between the left and right margins in points."""
        return self.width - self.margin_left - self.margin_right

    @property
    def column_width(self) -> float:
        """Width of one text column in points."""
        return (self.text_width - (self.columns - 1) * self.gutter) / self.columns


# ------------------------------------------------------------------------------------------ drawing ops


@dataclass
class TextOp:
    x: float
    y: float                          # baseline
    text: str
    size: float
    weight: str = "normal"
    style: str = "normal"
    ha: str = "left"


@dataclass
class RuleOp:
    x0: float
    y0: float
    x1: float
    y1: float
    width: float = 0.5


@dataclass
class ImageOp:
    x: float
    y: float                          # top edge
    w: float
    h: float
    image: np.ndarray | None          # None draws a labelled placeholder box
    label: str = ""


Op = TextOp | RuleOp | ImageOp


@dataclass
class Page:
    """One composed page.

    Attributes:
        ops: drawing operations (text, rules, images) in page coordinates (points from the top left).
    """

    ops: list[Op] = field(default_factory=list)


# ------------------------------------------------------------------------------------------ text metrics


class TextMeasure:
    """Width of text in points from real font metrics (cached per string and font)."""

    def __init__(self, family: str) -> None:
        self.family = family
        self._ttp = TextToPath()
        self._cache: dict[tuple[str, str, str], float] = {}

    def width(self, text: str, size: float, weight: str = "normal", style: str = "normal") -> float:
        """Width of ``text`` in points.

        Args:
            text: text to measure.
            size: font size in points.
            weight: font weight, e.g. ``"normal"`` or ``"bold"``.
            style: font style, e.g. ``"normal"`` or ``"italic"``.

        Returns:
            Width in points.
        """
        key = (text, weight, style)
        if key not in self._cache:
            font_style = cast(Literal["normal", "italic", "oblique"], style)
            prop = FontProperties(family=self.family, weight=weight, style=font_style, size=100)
            self._cache[key] = self._ttp.get_text_width_height_descent(text, prop, ismath=False)[0] / 100
        return self._cache[key] * size

    def space(self, size: float, weight: str = "normal", style: str = "normal") -> float:
        """Width of a word space in points.

        Args:
            size: font size in points.
            weight: font weight.
            style: font style.

        Returns:
            Width in points.
        """
        return self.width("x x", size, weight, style) - self.width("xx", size, weight, style)

    def _split_long(self, word: str, width: float, size: float, weight: str, style: str) -> list[str]:
        pieces, current = [], ""
        for ch in word:
            if current and self.width(current + ch, size, weight, style) > width:
                pieces.append(current)
                current = ""
            current += ch
        return pieces + [current]

    def wrap(self, text: str, width: float, size: float, weight: str = "normal", style: str = "normal",
             first_indent: float = 0.0) -> list[str]:
        """Greedy word wrap. The first line is ``first_indent`` points shorter (room for a bold prefix).

        Args:
            text: text to wrap.
            width: line width in points.
            size: font size in points.
            weight: font weight.
            style: font style.
            first_indent: points taken from the first line.

        Returns:
            The lines; words longer than a line are split.
        """
        space = self.space(size, weight, style)
        lines: list[str] = []
        current, used = "", 0.0
        for word in text.split():
            limit = width - (first_indent if not lines else 0.0)
            w = self.width(word, size, weight, style)
            if current and used + space + w <= limit:
                current, used = f"{current} {word}", used + space + w
                continue
            if current:
                lines.append(current)
                limit = width
            if w > limit:
                *full, word = self._split_long(word, limit, size, weight, style)
                lines += full
                w = self.width(word, size, weight, style)
            current, used = word, w
        if current or not lines:
            lines.append(current)
        return lines


# ------------------------------------------------------------------------------------------ composer


_NUMERIC = re.compile(r"^[<>~+-]?\d[\d,]*(\.\d+)?%?$")


def _load_image(path: Path) -> np.ndarray | None:
    try:
        return imread(path)
    except (OSError, ValueError, SyntaxError):
        return None


class _Composer:
    """Flows blocks through columns and pages, recording drawing operations."""

    def __init__(self, style: PageStyle, base_dir: Path, warnings: list[str]) -> None:
        self.s = style
        self.m = TextMeasure(style.family)
        self.base_dir = base_dir
        self.warnings = warnings
        self.pages: list[Page] = []
        self.col = 0
        self.top = self.y = style.margin_top
        self.new_page()

    # -- frame ---------------------------------------------------------------------------------
    @property
    def bottom(self) -> float:
        return self.s.height - self.s.margin_bottom

    @property
    def x0(self) -> float:
        return self.s.margin_left + self.col * (self.s.column_width + self.s.gutter)

    def new_page(self) -> None:
        self.pages.append(Page())
        self.col, self.top, self.y = 0, self.s.margin_top, self.s.margin_top

    def next_column(self) -> None:
        if self.col + 1 < self.s.columns:
            self.col += 1
            self.y = self.top
        else:
            self.new_page()

    def at_top(self) -> bool:
        return self.y <= self.top + 1e-6

    def ensure(self, height: float) -> None:
        """Move to the next column unless ``height`` fits (a block taller than a column starts at the top)."""
        if self.y + height > self.bottom and not self.at_top():
            self.next_column()

    def add(self, op: Op) -> None:
        self.pages[-1].ops.append(op)

    def gap(self, points: float) -> None:
        if not self.at_top():
            self.y += points

    # -- text ----------------------------------------------------------------------------------
    def line_height(self, size: float) -> float:
        return size * self.s.leading

    def write_lines(self, lines: list[str], size: float, x: float | None = None, weight: str = "normal",
                    style: str = "normal", prefix: tuple[str, str] | None = None, full_width: bool = False) -> None:
        """Write wrapped lines, breaking columns between lines. ``prefix`` = (text, weight) before line 1."""
        lh = self.line_height(size)
        for k, line in enumerate(lines):
            if not full_width:
                self.ensure(lh)
            elif self.y + lh > self.bottom:
                self.new_page()
            left = self.x0 if x is None else x
            base = self.y + 0.85 * size
            if k == 0 and prefix:
                text, pweight = prefix
                self.add(TextOp(left, base, text, size, pweight, style))
                left += self.m.width(text, size, pweight, style) + self.m.space(size)
            self.add(TextOp(left, base, line, size, weight, style))
            self.y += lh

    def paragraph(self, text: str, size: float, prefix: tuple[str, str] | None = None, *,
                  width: float | None = None, x: float | None = None, style: str = "normal",
                  full_width: bool = False) -> None:
        width = width or self.s.column_width
        indent = 0.0
        if prefix:
            indent = self.m.width(prefix[0], size, prefix[1], style) + self.m.space(size)
        lines = self.m.wrap(text, width, size, style=style, first_indent=indent)
        lh = self.line_height(size)
        if not full_width and len(lines) > 2:          # avoid a single orphan line at the column foot
            self.ensure(2 * lh)
        self.write_lines(lines, size, x=x, style=style, prefix=prefix, full_width=full_width)

    # -- blocks --------------------------------------------------------------------------------
    def front_matter(self, ms: Manuscript) -> None:
        s, full = self.s, self.s.text_width
        x = s.margin_left
        title_lines = self.m.wrap(ms.title or "Untitled", full, s.title_size, "bold")
        self.write_lines(title_lines, s.title_size, x=x, weight="bold", full_width=True)
        if ms.authors:
            self.y += 4
            self.paragraph(ms.authors, s.author_size, width=full, x=x, full_width=True)
        self.y += 8
        self.add(RuleOp(x, self.y, x + full, self.y, 0.6))
        self.y += 8
        for k, para in enumerate(ms.abstract):
            prefix = ("Abstract", "bold") if k == 0 else None
            self.paragraph(para, s.abstract_size, prefix, width=full, x=x, full_width=True)
            self.y += 2
        if ms.keywords:
            self.y += 3
            self.paragraph(ms.keywords, s.abstract_size, ("Keywords", "bold"), width=full, x=x, full_width=True)
        if ms.abstract or ms.keywords:
            self.y += 6
            self.add(RuleOp(x, self.y, x + full, self.y, 0.6))
        self.y += 12
        self.top = self.y

    def heading(self, h: Heading) -> None:
        size = self.s.heading_sizes[min(max(h.level, 2), 4) - 2]
        text = f"{h.number} {h.text}" if h.number else h.text
        lines = self.m.wrap(text, self.s.column_width, size, "bold")
        self.gap(size * 0.8)
        self.ensure(len(lines) * self.line_height(size) + 3 * self.line_height(self.s.body_size))
        self.write_lines(lines, size, weight="bold")
        self.y += 2

    def bullets(self, b: BulletList) -> None:
        size, indent = self.s.body_size, 11.0
        for item in b.items:
            lines = self.m.wrap(item, self.s.column_width - indent, size)
            self.ensure(self.line_height(size))
            self.add(TextOp(self.x0 + 2, self.y + 0.85 * size, "•", size))
            self._indented(lines, size, indent)
            self.y += 1
        self.y += self.s.paragraph_gap - 1

    def _indented(self, lines: list[str], size: float, indent: float) -> None:
        lh = self.line_height(size)
        for line in lines:
            self.ensure(lh)
            self.add(TextOp(self.x0 + indent, self.y + 0.85 * size, line, size))
            self.y += lh

    def figure(self, f: Figure) -> None:
        s = self.s
        path = Path(f.path) if Path(f.path).is_absolute() else self.base_dir / f.path
        image = _load_image(path)
        if image is None:
            self.warnings.append(f"figure {f.number}: image not found or unreadable: {f.path}")
            aspect = 0.6
        else:
            aspect = image.shape[0] / image.shape[1]
        width = s.column_width if s.columns == 2 else 0.85 * s.text_width
        max_h = s.figure_max_height * (self.bottom - s.margin_top)
        height = min(width * aspect, max_h)
        width = height / aspect
        prefix = (f"Fig. {f.number}", "bold")
        indent = self.m.width(prefix[0], s.caption_size, "bold") + self.m.space(s.caption_size)
        cap = self.m.wrap(f.caption, s.column_width, s.caption_size, first_indent=indent)
        cap_h = len(cap) * self.line_height(s.caption_size)
        self.gap(6)
        room = self.bottom - self.y - 6 - cap_h
        if height > room >= s.figure_min_scale * height:   # shrink a little rather than leave a large gap
            height, width = room, room / aspect
        self.ensure(height + 6 + cap_h)
        x = self.x0 + (s.column_width - width) / 2
        self.add(ImageOp(x, self.y, width, height, image, f.path))
        self.y += height + 6
        self.write_lines(cap, s.caption_size, prefix=prefix)
        self.y += 8

    def _table_layout(self, t: Table) -> tuple[float, list[float]]:
        """Pick a font size and column widths that fit the column (cells wrap if they must)."""
        avail, pad = self.s.column_width, 3.0
        size = self.s.table_size
        while True:
            natural = [max([self.m.width(h, size, "bold")] + [self.m.width(r[k], size) for r in t.rows]) + 2 * pad
                       for k, h in enumerate(t.header)]
            if sum(natural) <= avail or size <= self.s.min_table_size:
                break
            size = max(size - 0.4, self.s.min_table_size)
        total = sum(natural)
        if total <= avail:
            return size, [w + (avail - total) / len(natural) for w in natural]
        # too wide: every column keeps its longest word (no mid-word breaks), the rest is shared
        # in proportion to how much each column would still like to grow
        minimum = [max(self.m.width(word, size, "bold" if r == 0 else "normal")
                       for r, cell in enumerate([h] + [row[k] for row in t.rows]) for word in (cell.split() or [""]))
                   + 2 * pad for k, h in enumerate(t.header)]
        if sum(minimum) >= avail:
            return size, [w * avail / sum(minimum) for w in minimum]
        stretch = [n - m for n, m in zip(natural, minimum, strict=True)]
        spare = avail - sum(minimum)
        return size, [m + spare * s / sum(stretch) for m, s in zip(minimum, stretch, strict=True)]

    def _table_row(self, cells: list[str], widths: list[float], size: float, weight: str,
                   numeric: list[bool]) -> None:
        pad = 3.0
        wrapped = [self.m.wrap(c, w - 2 * pad, size, weight) for c, w in zip(cells, widths, strict=True)]
        lh = self.line_height(size)
        x = self.x0
        for lines, w, right in zip(wrapped, widths, numeric, strict=True):
            for k, line in enumerate(lines):
                tx = x + w - pad if right else x + pad
                self.add(TextOp(tx, self.y + 2 + 0.85 * size + k * lh, line, size, weight,
                                ha="right" if right else "left"))
            x += w
        self.y += max(len(lines) for lines in wrapped) * lh + 2

    def _row_height(self, cells: list[str], widths: list[float], size: float, weight: str) -> float:
        n = max(len(self.m.wrap(c, w - 6, size, weight)) for c, w in zip(cells, widths, strict=True))
        return n * self.line_height(size) + 2

    def table(self, t: Table) -> None:
        s = self.s
        size, widths = self._table_layout(t)
        numeric = [bool(col) and all(_NUMERIC.match(v.replace(" ", "")) or v in ("", "-") for v in col)
                   and any(v not in ("", "-") for v in col)
                   for col in ([r[k] for r in t.rows] for k in range(len(t.header)))]
        head_h = self._row_height(t.header, widths, size, "bold")
        cap_prefix = (f"Table {t.number}", "bold")
        indent = self.m.width(cap_prefix[0], s.caption_size, "bold") + self.m.space(s.caption_size)
        cap = self.m.wrap(t.caption, s.column_width, s.caption_size, first_indent=indent)
        first_row = self._row_height(t.rows[0], widths, size, "normal") if t.rows else 0
        self.gap(6)
        self.ensure(len(cap) * self.line_height(s.caption_size) + head_h + first_row + 8)
        self.write_lines(cap, s.caption_size, prefix=cap_prefix)
        self.y += 3
        self._table_header(t, widths, size, numeric)
        for row in t.rows:
            h = self._row_height(row, widths, size, "normal")
            if self.y + h > self.bottom:
                self.add(RuleOp(self.x0, self.y, self.x0 + s.column_width, self.y, 0.8))
                self.next_column()
                self._table_header(t, widths, size, numeric)
            self._table_row(row, widths, size, "normal", numeric)
        self.y += 1
        self.add(RuleOp(self.x0, self.y, self.x0 + s.column_width, self.y, 0.8))
        self.y += 10

    def _table_header(self, t: Table, widths: list[float], size: float, numeric: list[bool]) -> None:
        x0, x1 = self.x0, self.x0 + self.s.column_width
        self.add(RuleOp(x0, self.y, x1, self.y, 0.8))
        self.y += 1
        self._table_row(t.header, widths, size, "bold", numeric)
        self.y += 1
        self.add(RuleOp(x0, self.y, x1, self.y, 0.5))
        self.y += 1

    def body(self, ms: Manuscript) -> None:
        for block in ms.blocks:
            if isinstance(block, Heading):
                self.heading(block)
            elif isinstance(block, Paragraph):
                self.paragraph(block.text, self.s.body_size)
                self.y += self.s.paragraph_gap
            elif isinstance(block, BulletList):
                self.bullets(block)
            elif isinstance(block, Figure):
                self.figure(block)
            elif isinstance(block, Table):
                self.table(block)

    def furniture(self, running_head: str) -> None:
        """Running head (pages 2+) and centred page numbers (all pages)."""
        s = self.s
        n = len(self.pages)
        for k, page in enumerate(self.pages, start=1):
            if k > 1 and running_head:
                y = s.margin_top - 22
                page.ops.append(TextOp(s.margin_left, y, running_head, s.running_size, style="italic"))
                page.ops.append(TextOp(s.width - s.margin_right, y, f"{k} / {n}", s.running_size, ha="right"))
                page.ops.append(RuleOp(s.margin_left, y + 5, s.width - s.margin_right, y + 5, 0.4))
            page.ops.append(TextOp(s.width / 2, s.height - s.margin_bottom + 30, str(k), s.running_size, ha="center"))


def default_running_head(title: str, max_chars: int = 70) -> str:
    """Shorten a title to a running head at a word boundary."""
    if len(title) <= max_chars:
        return title
    return title[:max_chars].rsplit(" ", 1)[0] + " ..."


def compose(ms: Manuscript, style: PageStyle | None = None, base_dir: str | Path = ".",
            running_head: str | None = None) -> list[Page]:
    """Lay out a manuscript into pages of drawing operations.

    Layout warnings are appended to ``ms.warnings`` (e.g. missing images).

    Args:
        ms: parsed manuscript.
        style: page style; default :class:`PageStyle`.
        base_dir: folder that relative image paths are resolved against.
        running_head: running head text; default the shortened title.

    Returns:
        The composed pages.
    """
    style = style or PageStyle()
    composer = _Composer(style, Path(base_dir), ms.warnings)
    composer.front_matter(ms)
    composer.body(ms)
    composer.furniture(default_running_head(ms.title) if running_head is None else running_head)
    return composer.pages


# ------------------------------------------------------------------------------------------ renderer


def _draw(fig: MplFigure, op: Op, style: PageStyle) -> None:
    W, H = style.width, style.height
    if isinstance(op, TextOp):
        fig.text(op.x / W, 1 - op.y / H, op.text, fontsize=op.size, fontfamily=style.family,
                 fontweight=op.weight, fontstyle=op.style, ha=op.ha, va="baseline", parse_math=False)
    elif isinstance(op, RuleOp):
        fig.add_artist(Line2D([op.x0 / W, op.x1 / W], [1 - op.y0 / H, 1 - op.y1 / H], lw=op.width,
                              color="black", transform=fig.transFigure))
    elif isinstance(op, ImageOp):
        rect = (op.x / W, 1 - (op.y + op.h) / H, op.w / W, op.h / H)
        ax = fig.add_axes(rect)
        ax.set_axis_off()
        if op.image is not None:
            ax.imshow(op.image, aspect="auto", interpolation="antialiased")
        else:
            ax.add_patch(Rectangle((0, 0), 1, 1, fill=False, lw=0.8, ls="--", transform=ax.transAxes))
            ax.text(0.5, 0.5, f"missing figure\n{op.label}", ha="center", va="center", fontsize=7,
                    transform=ax.transAxes, parse_math=False)


def render_pages(pages: list[Page], out: str | Path, style: PageStyle | None = None,
                 metadata: dict[str, str] | None = None) -> Path:
    """Draw composed pages into a multi-page PDF (no creation date, so rebuilds are reproducible).

    Args:
        pages: pages from :func:`compose`.
        out: output PDF path; parent folders are created.
        style: page style used to compose the pages.
        metadata: PDF metadata such as ``Title`` and ``Author``.

    Returns:
        The PDF path.
    """
    style = style or PageStyle()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {"Creator": "geotoolkit.manuscript_pdf", "CreationDate": None, **(metadata or {})}
    with PdfPages(out, metadata=meta) as pdf:
        for page in pages:
            fig = MplFigure(figsize=(style.width / 72, style.height / 72))
            for op in page.ops:
                _draw(fig, op, style)
            pdf.savefig(fig)
    return out
