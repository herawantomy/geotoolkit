"""Parse a small Markdown subset into a numbered, cross-referenced manuscript.

Supported syntax::

    # Title                                   first level-1 heading
    A. Author, B. Author                      first paragraph after the title = author line
    ## Abstract                               its paragraphs become the abstract
    **Keywords:** a; b; c                     keyword line (anywhere before the first section)
    ## Section / ### Subsection / ####        numbered headings ("{-}" or a back-matter name = unnumbered)
    plain paragraphs, - or * bullet lists
    ![Caption text](figures/map.png){#fig:map}
    Table: Caption text {#tbl:assays}        caption line directly before or after a pipe table
    | a | b |
    |---|---|
    | 1 | 2 |

Cross-references ``@fig:map`` / ``[@fig:map]`` become ``Fig. 1`` and ``@tbl:assays`` becomes ``Table 1``.
Inline emphasis, code and links are reduced to plain text (the renderer draws plain text only).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

UNNUMBERED = {"references", "acknowledgements", "acknowledgments", "declarations", "funding",
              "data availability", "conflict of interest", "appendix"}

_FIGURE = re.compile(r"^!\[(?P<caption>.*)\]\((?P<path>[^)]+)\)\s*(\{#(?P<label>fig:[\w.-]+)\})?\s*$")
_TABLE_CAPTION = re.compile(r"^(Table|:)\s*:?\s*(?P<caption>.*?)\s*(\{#(?P<label>tbl:[\w.-]+)\})?\s*$")
_HEADING = re.compile(r"^(?P<hashes>#{1,4})\s+(?P<text>.+?)\s*$")
_BULLET = re.compile(r"^\s*[-*+]\s+(?P<text>.+)$")
_REF = re.compile(r"\[@(?P<k1>fig|tbl):(?P<l1>[\w.-]+)\]|@(?P<k2>fig|tbl):(?P<l2>[\w.-]*[\w-])")
_KEYWORDS = re.compile(r"^\*{0,2}keywords?\s*(:\*{0,2}|\*{0,2}:)\s*(?P<text>.+)$", re.IGNORECASE)


@dataclass
class Heading:
    """A section heading.

    Attributes:
        level: Markdown level, 1-4 (number of ``#``).
        text: heading text.
        number: section number such as ``"2.1"``; empty when unnumbered.
    """

    level: int
    text: str
    number: str = ""


@dataclass
class Paragraph:
    """A body paragraph of plain text (cross-references resolved).

    Attributes:
        text: paragraph text.
    """

    text: str


@dataclass
class BulletList:
    """A bullet list.

    Attributes:
        items: plain text of each item.
    """

    items: list[str]


@dataclass
class Figure:
    """A figure block.

    Attributes:
        caption: caption text.
        path: image path as written in the Markdown.
        label: cross-reference label such as ``"fig:map"``.
        number: figure number, assigned when parsing.
    """

    caption: str
    path: str
    label: str
    number: int = 0


@dataclass
class Table:
    """A pipe table.

    Attributes:
        header: header cells.
        rows: body rows, each padded or cut to the header length.
        caption: caption text.
        label: cross-reference label such as ``"tbl:assays"``.
        number: table number, assigned when parsing.
    """

    header: list[str]
    rows: list[list[str]]
    caption: str = ""
    label: str = ""
    number: int = 0


Block = Heading | Paragraph | BulletList | Figure | Table


@dataclass
class Manuscript:
    """A parsed manuscript: front matter, body blocks, numbering maps and parse warnings."""

    title: str = ""
    authors: str = ""
    abstract: list[str] = field(default_factory=list)
    keywords: str = ""
    blocks: list[Block] = field(default_factory=list)
    figure_numbers: dict[str, int] = field(default_factory=dict)
    table_numbers: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def figures(self) -> list[Figure]:
        """Figure blocks in document order."""
        return [b for b in self.blocks if isinstance(b, Figure)]

    @property
    def tables(self) -> list[Table]:
        """Table blocks in document order."""
        return [b for b in self.blocks if isinstance(b, Table)]


# ------------------------------------------------------------------------------------------ inline text


def plain_text(text: str) -> str:
    """Strip inline Markdown (bold, italics, code, links, escapes) and collapse whitespace.

    Args:
        text: Markdown text.

    Returns:
        Plain text on one line.
    """
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)          # [text](url) -> text
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])([*_])(?!\s)(.+?)(?<!\s)\1(?![\w*])", r"\2", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def split_row(line: str) -> list[str]:
    """Cells of one pipe-table row (outer pipes optional, ``\\|`` is a literal pipe)."""
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", line)]


def _is_separator(line: str) -> bool:
    cells = split_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)


def parse_table(lines: list[str]) -> Table:
    """Parse pipe-table lines (header, separator, rows) into a :class:`Table`; short rows are padded.

    Args:
        lines: table lines, header first and the ``|---|`` separator second.

    Returns:
        The table, without caption or number.

    Raises:
        ValueError: fewer than two lines, or the second line is not a separator row.
    """
    if len(lines) < 2 or not _is_separator(lines[1]):
        raise ValueError("a pipe table needs a header row followed by a |---| separator row")
    header = [plain_text(c) for c in split_row(lines[0])]
    rows = [[plain_text(c) for c in split_row(ln)] for ln in lines[2:]]
    rows = [(r + [""] * len(header))[: len(header)] for r in rows]
    return Table(header, rows)


# ------------------------------------------------------------------------------------------ block parser


@dataclass
class _State:
    ms: Manuscript = field(default_factory=Manuscript)
    paragraph: list[str] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)
    in_abstract: bool = False
    seen_section: bool = False
    pending_caption: tuple[str, str] | None = None

    def flush(self) -> None:
        if self.paragraph:
            self._add_paragraph(" ".join(self.paragraph))
            self.paragraph = []
        if self.bullets:
            self.ms.blocks.append(BulletList([plain_text(b) for b in self.bullets]))
            self.bullets = []

    def _add_paragraph(self, text: str) -> None:
        kw = _KEYWORDS.match(text)
        if kw and not self.seen_section:
            self.ms.keywords = plain_text(kw.group("text"))
        elif self.in_abstract:
            self.ms.abstract.append(plain_text(text))
        elif self.ms.title and not self.ms.authors and not self.seen_section:
            self.ms.authors = plain_text(text)
        else:
            self.ms.blocks.append(Paragraph(plain_text(text)))


def _caption(line: str) -> tuple[str, str] | None:
    if not line.startswith(("Table:", ": ")):
        return None
    m = _TABLE_CAPTION.match(line)
    return (plain_text(m.group("caption")), m.group("label") or "") if m else None


def _parse_blocks(lines: list[str]) -> Manuscript:
    st = _State()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped or (stripped.startswith("<!--") and stripped.endswith("-->")):
            st.flush()
        elif (h := _HEADING.match(stripped)) is not None:
            st.flush()
            level, text = len(h.group("hashes")), h.group("text")
            if level == 1 and not st.ms.title:
                st.ms.title = plain_text(text)
            elif text.strip().lower() == "abstract":
                st.in_abstract = True
            else:
                st.in_abstract, st.seen_section = False, True
                st.ms.blocks.append(Heading(level, text))
        elif (f := _FIGURE.match(stripped)) is not None:
            st.flush()
            st.ms.blocks.append(Figure(plain_text(f.group("caption")), f.group("path").strip(), f.group("label") or ""))
        elif (cap := _caption(stripped)) is not None and not st.paragraph:
            if st.ms.blocks and isinstance(st.ms.blocks[-1], Table) and not st.ms.blocks[-1].caption:
                st.ms.blocks[-1].caption, st.ms.blocks[-1].label = cap
            else:
                st.pending_caption = cap
        elif stripped.startswith("|"):
            st.flush()
            j = i
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            table = parse_table([ln.strip() for ln in lines[i:j]])
            if st.pending_caption:
                table.caption, table.label = st.pending_caption
                st.pending_caption = None
            st.ms.blocks.append(table)
            i = j
            continue
        elif (b := _BULLET.match(line)) is not None and not st.paragraph:
            st.bullets.append(b.group("text"))
        elif st.bullets and line.startswith((" ", "\t")):
            st.bullets[-1] += " " + stripped                     # continuation of a bullet item
        else:
            if st.bullets:
                st.flush()
            st.paragraph.append(stripped)
        i += 1
    st.flush()
    return st.ms


# ------------------------------------------------------------------------------------------ numbering


def _number_headings(blocks: list[Block]) -> None:
    counters = [0, 0, 0]
    for b in blocks:
        if not isinstance(b, Heading):
            continue
        text = b.text.strip()
        unnumbered = text.endswith("{-}") or plain_text(text).lower() in UNNUMBERED or b.level == 1
        b.text = plain_text(text.removesuffix("{-}"))
        if unnumbered:
            continue
        depth = min(b.level, 4) - 2
        counters[depth] += 1
        for k in range(depth + 1, 3):
            counters[k] = 0
        b.number = ".".join(str(c) for c in counters[: depth + 1])


def _number_floats(ms: Manuscript) -> None:
    for n, fig in enumerate(ms.figures, start=1):
        fig.number, fig.label = n, fig.label or f"fig:{n}"
        if fig.label in ms.figure_numbers:
            ms.warnings.append(f"duplicate figure label {fig.label}")
        ms.figure_numbers.setdefault(fig.label, n)
    for n, tab in enumerate(ms.tables, start=1):
        tab.number, tab.label = n, tab.label or f"tbl:{n}"
        if tab.label in ms.table_numbers:
            ms.warnings.append(f"duplicate table label {tab.label}")
        ms.table_numbers.setdefault(tab.label, n)


def resolve_references(text: str, figure_numbers: dict[str, int], table_numbers: dict[str, int],
                       warnings: list[str] | None = None) -> str:
    """Replace ``@fig:x`` / ``[@tbl:y]`` with ``Fig. N`` / ``Table N``; unknown labels become ``??``.

    Args:
        text: text holding references.
        figure_numbers: figure number per label.
        table_numbers: table number per label.
        warnings: list that unresolved references are appended to, or ``None``.

    Returns:
        The text with references replaced.
    """

    def repl(m: re.Match) -> str:
        kind, label = (m.group("k1"), m.group("l1")) if m.group("k1") else (m.group("k2"), m.group("l2"))
        key = f"{kind}:{label}"
        number = (figure_numbers if kind == "fig" else table_numbers).get(key)
        if number is None:
            if warnings is not None:
                warnings.append(f"unresolved reference @{key}")
            return "Fig. ??" if kind == "fig" else "Table ??"
        return f"Fig. {number}" if kind == "fig" else f"Table {number}"

    return _REF.sub(repl, text)


def _resolve_all(ms: Manuscript) -> None:
    def r(text: str) -> str:
        return resolve_references(text, ms.figure_numbers, ms.table_numbers, ms.warnings)

    ms.abstract = [r(p) for p in ms.abstract]
    for b in ms.blocks:
        if isinstance(b, Paragraph):
            b.text = r(b.text)
        elif isinstance(b, BulletList):
            b.items = [r(t) for t in b.items]
        elif isinstance(b, Figure):
            b.caption = r(b.caption)
        elif isinstance(b, Table):
            b.caption = r(b.caption)
            b.rows = [[r(c) for c in row] for row in b.rows]


def parse_markdown(text: str) -> Manuscript:
    """Parse Markdown text into a :class:`Manuscript` with numbered headings, figures, tables and resolved
    cross-references.

    Problems (unresolved references, duplicate labels, missing title) go to ``warnings``.

    Args:
        text: Markdown manuscript text.

    Returns:
        The parsed manuscript.

    Raises:
        ValueError: a pipe table has no separator row.
    """
    ms = _parse_blocks(text.splitlines())
    if not ms.title:
        ms.warnings.append("no '# Title' line found")
    _number_headings(ms.blocks)
    _number_floats(ms)
    _resolve_all(ms)
    return ms
