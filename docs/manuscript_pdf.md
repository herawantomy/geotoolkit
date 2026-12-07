# manuscript_pdf - Markdown manuscript to PDF with matplotlib

Builds a clean, numbered, cross-referenced PDF from a Markdown manuscript using only matplotlib (no LaTeX, no
browser, no Word). It is a compact demonstration of reproducible publishing: figures come from scripts, the
text from Markdown, and one command rebuilds the whole document. Status: **beta**.

## Markdown subset

| Element | Syntax |
|---|---|
| Title | first `# Title` line |
| Author line | first paragraph after the title |
| Abstract | paragraphs under `## Abstract` (printed full width on page 1) |
| Keywords | `**Keywords:** a; b; c` |
| Headings | `##`, `###`, `####` - numbered 1, 1.1, 1.1.1; `{-}` or a back-matter name (References, Acknowledgements ...) = unnumbered |
| Paragraphs | plain text; inline `**bold**`, `*italic*`, `` `code` `` and links are printed as plain text |
| Bullet lists | `-`, `*` or `+`; indented lines continue an item |
| Figures | `![Caption](figures/map.png){#fig:map}` (path relative to the Markdown file) |
| Tables | pipe table with a `|---|` separator; caption line `Table: Caption {#tbl:key}` directly before or after |
| Cross-references | `@fig:map` or `[@fig:map]` -> `Fig. 1`; `@tbl:key` -> `Table 1`; unknown labels -> `??` plus a warning |

## Layout

* A4, one or two columns, title block and abstract full width on page 1.
* Running head (shortened title or your text) with `page / total` on pages 2+, page number at the foot of every page.
* Text wrapped with real font metrics (DejaVu Serif, shipped with matplotlib); headings kept with the next lines.
* Figures fit the column width and keep their aspect ratio; captions below (`Fig. N` in bold).
* Tables in booktabs style (three rules), captions above; the font shrinks a little and cells wrap when a
  table is wider than the column; numeric columns are right-aligned; long tables continue in the next column
  with the header repeated.
* No creation date in the PDF metadata, so the same input gives a byte-identical PDF.

## Quick start

```bash
python examples/manuscript_pdf/make_figures.py                       # synthetic figures -> figures/
geotoolkit manuscript-pdf examples/manuscript_pdf/config.yaml         # -> examples/manuscript_pdf/build/
geotoolkit manuscript-pdf examples/manuscript_pdf/manuscript.md --columns 1 --out one_column.pdf
```

From Python:

```python
from geotoolkit.manuscript_pdf import build_pdf, parse_markdown

result = build_pdf("manuscript.md", "manuscript.pdf", columns=2, running_head="Short title")
result.n_pages, result.figure_numbers, result.warnings

ms = parse_markdown(text)          # inspect numbering and references without rendering
ms.figure_numbers                  # {'fig:map': 1, ...}
```

`compose()` returns the pages as drawing operations (text, rules, images) before anything is drawn, which is
how the tests check layout without reading the PDF.

## Command line

`manuscript_pdf/cli.py` provides `register_cli(subparsers)`, adding `manuscript-pdf SOURCE [--out]
[--columns 1|2] [--running-head TEXT] [--strict]`. `SOURCE` is a Markdown file or a YAML config with a
`manuscript` key; `--strict` exits with code 1 if there are warnings (unresolved references, missing images).

## Reproducibility and tests

* The PDF carries no creation date and the layout has no random parts, so the same Markdown, figures and
  environment give a **byte-identical PDF**. This holds for a given environment (matplotlib version and its
  bundled DejaVu fonts); another matplotlib version may write different bytes, so digests are not portable
  across environments.
* `tests/test_end_to_end.py` builds the example through the real command (`geotoolkit manuscript-pdf ...
  --strict`, from the Markdown file and from `config.yaml`) and reads the PDF back without a PDF library: it
  writes one build with `matplotlib.rcParams["pdf.compression"] = 0`, splits the page content streams and joins
  the literal strings of each text object. It checks the page count (`/Type /Page` objects), the title and
  author line on page 1, the running head and `k / n` on pages 2+, a page number on every page, exactly one
  `Fig. 1` / `Fig. 2` / `Table 1` / `Table 2` caption, no unresolved `??` and no raw `@fig:` / `@tbl:` labels,
  and equal SHA-256 digests of two default (compressed) builds in the same run. Digests are compared, never
  hard-coded.
* Ligatures such as "fi" and "fl" are drawn from a separate glyph font, so naive text extraction does not
  return them as letters; this affects text search in the PDF, not the printed page.
* CI runs these tests on Linux and Windows, so the checks above hold on both platforms.

## Limits

* Plain text only: no inline bold/italic inside paragraphs, no equations, no footnotes, no hyphenation,
  ragged-right text.
* Figures and tables are placed where they appear in the text (moved to the next column if they do not fit,
  or shrunk to at least 60 % to use the space left); there is no float placement, so a large figure can leave
  white space at a column foot.
* Figures span one column in two-column mode.
* References are printed as written; there is no citation processing.
* PNG images are read natively; other formats depend on Pillow (installed with matplotlib).
