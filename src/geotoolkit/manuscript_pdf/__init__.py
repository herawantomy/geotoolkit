"""Markdown manuscript to a clean multi-page PDF with matplotlib only (no LaTeX).

Parses a small Markdown subset (title, author line, abstract, keywords, headings, paragraphs, bullet lists,
figures, pipe tables), numbers sections, figures and tables, resolves ``@fig:`` / ``@tbl:`` cross-references
and lays the text out on A4 pages in one or two columns with a running head and page numbers.
"""

from .build import BuildResult, build_from_config, build_pdf, render_manuscript
from .layout import Page, PageStyle, TextMeasure, compose, render_pages
from .parse import (
    BulletList,
    Figure,
    Heading,
    Manuscript,
    Paragraph,
    Table,
    parse_markdown,
    parse_table,
    plain_text,
    resolve_references,
)

__all__ = [
    "BuildResult", "BulletList", "Figure", "Heading", "Manuscript", "Page", "PageStyle", "Paragraph", "Table",
    "TextMeasure", "build_from_config", "build_pdf", "compose", "parse_markdown", "parse_table", "plain_text",
    "render_manuscript", "render_pages", "resolve_references",
]
