"""Parsing, numbering, cross-references, layout and PDF output of the manuscript builder."""

import argparse
import importlib.util
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from geotoolkit.manuscript_pdf import (  # noqa: E402
    BulletList,
    Figure,
    Heading,
    PageStyle,
    Paragraph,
    TextMeasure,
    build_from_config,
    build_pdf,
    compose,
    parse_markdown,
    parse_table,
    plain_text,
    resolve_references,
)
from geotoolkit.manuscript_pdf.cli import register_cli  # noqa: E402
from geotoolkit.manuscript_pdf.layout import ImageOp, TextOp  # noqa: E402

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "manuscript_pdf"

DOC = """# A short test manuscript

A. Author, B. Author

## Abstract

Results are in @fig:second and [@tbl:main].

**Keywords:** testing; layout

## Introduction

See @fig:first, then @fig:second and @tbl:main. A bad one: @fig:nothing.

- first *item* with `code`
- second item
  continued here

![First caption](a.png){#fig:first}

### Detail

![Second caption refers to @tbl:main](b.png){#fig:second}

Table: Main table {#tbl:main}

| Name | Value |
|---|---:|
| a | 1.5 |
| b \\| c | 20 |

## Methods

| x | y |
|---|---|
| 1 | 2 |

Table: Caption written after the table {#tbl:after}

## References

Some reference.
"""


def count_pdf_pages(path: Path) -> int:
    return path.read_bytes().count(b"/Type /Page\n") or path.read_bytes().count(b"/Type /Page ")


@pytest.fixture(scope="module")
def ms():
    return parse_markdown(DOC)


def test_front_matter(ms):
    assert ms.title == "A short test manuscript"
    assert ms.authors == "A. Author, B. Author"
    assert ms.keywords == "testing; layout"
    assert ms.abstract == ["Results are in Fig. 2 and Table 1."]


def test_heading_numbering(ms):
    heads = [(h.number, h.text) for h in ms.blocks if isinstance(h, Heading)]
    assert heads == [("1", "Introduction"), ("1.1", "Detail"), ("2", "Methods"), ("", "References")]


def test_figure_and_table_numbering(ms):
    assert ms.figure_numbers == {"fig:first": 1, "fig:second": 2}
    assert ms.table_numbers == {"tbl:main": 1, "tbl:after": 2}
    assert [t.caption for t in ms.tables] == ["Main table", "Caption written after the table"]


def test_cross_references_resolved(ms):
    intro = next(b for b in ms.blocks if isinstance(b, Paragraph))
    assert intro.text == "See Fig. 1, then Fig. 2 and Table 1. A bad one: Fig. ??."
    assert ms.figures[1].caption == "Second caption refers to Table 1"
    assert ms.warnings == ["unresolved reference @fig:nothing"]


def test_bullets_plain_text_and_continuation(ms):
    (bl,) = [b for b in ms.blocks if isinstance(b, BulletList)]
    assert bl.items == ["first item with code", "second item continued here"]


def test_table_parsing_alignment_row_and_escaped_pipe(ms):
    main = ms.tables[0]
    assert main.header == ["Name", "Value"]
    assert main.rows == [["a", "1.5"], ["b | c", "20"]]


def test_parse_table_pads_short_rows_and_rejects_missing_separator():
    t = parse_table(["| a | b | c |", "|---|---|---|", "| 1 | 2 |"])
    assert t.rows == [["1", "2", ""]]
    with pytest.raises(ValueError):
        parse_table(["| a | b |", "| 1 | 2 |"])


def test_resolve_references_standalone():
    warnings = []
    out = resolve_references("@fig:a, [@tbl:b] and @tbl:zz.", {"fig:a": 3}, {"tbl:b": 7}, warnings)
    assert out == "Fig. 3, Table 7 and Table ??."
    assert warnings == ["unresolved reference @tbl:zz"]


def test_unlabelled_figures_are_numbered():
    doc = parse_markdown("# T\n\n![one](x.png)\n\n![two](y.png)\n")
    assert [(f.label, f.number) for f in doc.figures] == [("fig:1", 1), ("fig:2", 2)]


def test_plain_text_strips_inline_markup():
    assert plain_text("**bold**, *it*, `code`, [link](http://x) and snake_case_name") == \
        "bold, it, code, link and snake_case_name"


def test_wrap_respects_width():
    m = TextMeasure("DejaVu Serif")
    lines = m.wrap("lorem ipsum dolor sit amet " * 20, 150, 9)
    assert len(lines) > 5 and all(m.width(ln, 9) <= 150 + 1e-6 for ln in lines)
    assert m.wrap("x" * 200, 50, 9)[0] != "x" * 200          # over-long words are split


def test_compose_places_every_figure_and_page_furniture(ms, tmp_path):
    pages = compose(ms, PageStyle(columns=2), base_dir=tmp_path)
    images = [op for p in pages for op in p.ops if isinstance(op, ImageOp)]
    assert len(images) == 2 and all(op.image is None for op in images)      # images missing -> placeholders
    assert sum("image not found" in w for w in ms.warnings) == 2
    style = PageStyle()
    for page in pages:
        for op in page.ops:
            if isinstance(op, TextOp):
                assert 0 < op.x <= style.width and 0 < op.y <= style.height


def test_long_document_flows_over_pages_and_columns():
    body = "\n\n".join(f"Paragraph {k}. " + "Text that fills the column. " * 30 for k in range(40))
    doc = parse_markdown("# Long\n\nNobody\n\n## Body\n\n" + body)
    two = compose(doc, PageStyle(columns=2))
    one = compose(doc, PageStyle(columns=1))
    assert len(two) > 2 and len(one) > 2

    def body_x(pages):
        return {round(op.x) for op in pages[1].ops if isinstance(op, TextOp) and op.ha == "left" and op.size == 9}

    assert len(body_x(two)) == 2 and len(body_x(one)) == 1                  # two columns vs one
    style = PageStyle()
    body = [op for p in two for op in p.ops if isinstance(op, TextOp) and op.ha == "left"]
    assert max(op.y for op in body) <= style.height - style.margin_bottom   # nothing runs into the margin


def test_columns_must_be_one_or_two():
    with pytest.raises(ValueError):
        PageStyle(columns=3)


def _example_copy(tmp_path: Path) -> Path:
    shutil.copy(EXAMPLE / "manuscript.md", tmp_path / "manuscript.md")
    shutil.copy(EXAMPLE / "config.yaml", tmp_path / "config.yaml")
    spec = importlib.util.spec_from_file_location("make_figures", EXAMPLE / "make_figures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.make_figures(tmp_path / "figures")
    return tmp_path


def test_example_manuscript_builds_pdf(tmp_path):
    folder = _example_copy(tmp_path)
    result = build_pdf(folder / "manuscript.md", folder / "out.pdf", columns=2)
    assert result.path.is_file() and result.path.read_bytes().startswith(b"%PDF")
    assert result.n_pages > 0 and count_pdf_pages(result.path) == result.n_pages
    assert result.figure_numbers == {"fig:map": 1, "fig:variograms": 2}
    assert result.table_numbers == {"tbl:stats": 1, "tbl:search": 2}
    assert result.warnings == []


def test_example_config_and_cli(tmp_path, capsys):
    folder = _example_copy(tmp_path)
    result = build_from_config(folder / "config.yaml")
    assert result.path == (folder / "build" / "manuscript.pdf").resolve() and result.n_pages > 0
    parser = argparse.ArgumentParser()
    register_cli(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(["manuscript-pdf", str(folder / "manuscript.md"), "--out", str(folder / "one.pdf"),
                              "--columns", "1", "--strict"])
    assert args.func(args) == 0 and (folder / "one.pdf").is_file()
    assert "pages" in capsys.readouterr().out


def test_build_is_reproducible(tmp_path):
    folder = _example_copy(tmp_path)
    a = build_pdf(folder / "manuscript.md", folder / "a.pdf").path.read_bytes()
    b = build_pdf(folder / "manuscript.md", folder / "b.pdf").path.read_bytes()
    assert a == b


def test_figure_block_fields():
    doc = parse_markdown("# T\n\n![Cap *x*](dir/img.png){#fig:k}\n")
    assert doc.blocks == [Figure("Cap x", "dir/img.png", "fig:k", 1)]
