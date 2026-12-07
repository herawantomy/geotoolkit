"""Save figures at publication resolution in one or more formats."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from matplotlib.figure import Figure

PUBLICATION_DPI = 300   # raster figures for journals and reports
LINE_ART_DPI = 600      # line drawings and maps with fine text


def save_figure(fig: Figure, path: str | Path, dpi: int = PUBLICATION_DPI,
                formats: Iterable[str] | None = None, transparent: bool = False) -> list[Path]:
    """Save ``fig`` and return the written paths.

    ``path`` may carry an extension (``map.png``). Give ``formats`` (e.g. ``("png", "pdf")``) to write the
    same figure in several formats next to each other; the extension of ``path`` is then replaced. Missing
    parent folders are created.

    Args:
        fig: figure to save.
        path: output file; its extension is the format unless ``formats`` is given (default ``png``).
        dpi: raster resolution in dots per inch.
        formats: optional formats to write, e.g. ``("png", "pdf")``.
        transparent: save with a transparent background.

    Returns:
        The written file paths, one per format.
    """
    path = Path(path)
    exts = [f.lstrip(".") for f in formats] if formats else [path.suffix.lstrip(".") or "png"]
    path.parent.mkdir(parents=True, exist_ok=True)
    written = []
    for ext in exts:
        out = path.with_suffix(f".{ext}")
        fig.savefig(out, dpi=dpi, bbox_inches="tight", transparent=transparent)
        written.append(out)
    return written
