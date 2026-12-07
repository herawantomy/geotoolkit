# `geotoolkit.manuscript_pdf`

Markdown manuscript to a numbered, cross-referenced multi-page PDF using matplotlib only (no LaTeX).

Usage, configuration and limits are described in the [manuscript_pdf guide](../manuscript_pdf.md). The functions and classes
below are the public API: the names in `geotoolkit.manuscript_pdf.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
from geotoolkit.manuscript_pdf import build_pdf, parse_markdown

text = "# A title\n\n## Introduction\n\nSee @fig:map.\n\n![Collar map](map.png){#fig:map}\n"
ms = parse_markdown(text)
ms.figure_numbers, ms.warnings                 # ({'fig:map': 1}, [])

result = build_pdf("manuscript.md", "manuscript.pdf", columns=2)
result.n_pages, result.figure_numbers, result.warnings
```

## Reference

::: geotoolkit.manuscript_pdf
