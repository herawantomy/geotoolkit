"""One-call builds: Markdown file (or YAML config) to PDF."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from geotoolkit.common import ConfigError, load_config, resolve

from .layout import PageStyle, compose, render_pages
from .parse import Manuscript, parse_markdown


@dataclass
class BuildResult:
    """What a build produced: the PDF, its page count, the numbering used and any warnings."""

    path: Path
    n_pages: int
    figure_numbers: dict[str, int]
    table_numbers: dict[str, int]
    warnings: list[str] = field(default_factory=list)


def render_manuscript(ms: Manuscript, out: str | Path, style: PageStyle | None = None,
                      base_dir: str | Path = ".", running_head: str | None = None) -> BuildResult:
    """Compose and render an already parsed manuscript. Image paths are resolved against ``base_dir``.

    Args:
        ms: parsed manuscript (see :func:`parse_markdown`).
        out: output PDF path; parent folders are created.
        style: page style; default :class:`PageStyle`.
        base_dir: folder that relative image paths are resolved against.
        running_head: running head text; default the shortened title.

    Returns:
        The PDF path, page count, figure and table numbering and warnings.
    """
    style = style or PageStyle()
    pages = compose(ms, style, base_dir, running_head)
    path = render_pages(pages, out, style, {"Title": ms.title, "Author": ms.authors})
    return BuildResult(path, len(pages), dict(ms.figure_numbers), dict(ms.table_numbers), list(ms.warnings))


def build_pdf(markdown_path: str | Path, out: str | Path | None = None, *, columns: int = 2,
              running_head: str | None = None, style: PageStyle | None = None) -> BuildResult:
    """Build a PDF from a Markdown manuscript file (default output: same name with ``.pdf``).

    Args:
        markdown_path: Markdown manuscript (UTF-8).
        out: output PDF path, or ``None`` for the Markdown name with ``.pdf``.
        columns: 1 or 2 text columns.
        running_head: running head text; default the shortened title.
        style: page style; ``columns`` overrides its column count.

    Returns:
        The PDF path, page count, figure and table numbering and warnings.

    Raises:
        ValueError: ``columns`` is not 1 or 2.
    """
    markdown_path = Path(markdown_path)
    style = replace(style or PageStyle(), columns=columns)
    ms = parse_markdown(markdown_path.read_text(encoding="utf-8"))
    out = Path(out) if out else markdown_path.with_suffix(".pdf")
    return render_manuscript(ms, out, style, markdown_path.parent, running_head)


def build_from_config(config_path: str | Path) -> BuildResult:
    """Build from a YAML config (paths relative to the config file).

    Example (see ``examples/manuscript_pdf/config.yaml``)::

        manuscript: manuscript.md
        output: build/manuscript.pdf
        columns: 2
        running_head: Synthetic grade-shell study

    Args:
        config_path: YAML configuration with ``manuscript`` and optional ``output``, ``columns``,
            ``running_head``.

    Returns:
        The PDF path, page count, figure and table numbering and warnings.

    Raises:
        ConfigError: the configuration cannot be read, lacks ``manuscript``, or ``columns`` is not 1 or 2.
    """
    cfg = load_config(config_path, required=("manuscript",))
    columns = int(cfg.get("columns", 2))
    if columns not in (1, 2):
        raise ConfigError("columns must be 1 or 2")
    source = resolve(cfg, cfg["manuscript"])
    out = resolve(cfg, cfg["output"]) if cfg.get("output") else None
    return build_pdf(source, out, columns=columns, running_head=cfg.get("running_head"))
