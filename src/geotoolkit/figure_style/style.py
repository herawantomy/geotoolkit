"""One matplotlib style for every geotoolkit figure: fonts, sizes, colour palette and grid.

The style is a plain ``rcParams`` dictionary, so it can be applied globally with :func:`apply_style` or for a
single block of code with :func:`style_context`. Two contexts are provided: ``"paper"`` (small type for
journal figures, single- or double-column width) and ``"presentation"`` (larger type for slides).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import matplotlib as mpl
from cycler import cycler

# Colour-blind-safe qualitative palette (Okabe-Ito order), used for categories and series.
PALETTE: dict[str, str] = {
    "blue": "#0072B2",
    "orange": "#E69F00",
    "green": "#009E73",
    "vermillion": "#D55E00",
    "sky": "#56B4E9",
    "purple": "#CC79A7",
    "yellow": "#F0E442",
    "black": "#000000",
}

# Semantic colours for QA/QC and status displays.
STATUS_COLOURS: dict[str, str] = {
    "pass": PALETTE["green"],
    "warning": PALETTE["orange"],
    "fail": PALETTE["vermillion"],
    "reference": "#404040",
    "limit": "#808080",
}

# Figure widths in inches for common journal layouts.
WIDTHS: dict[str, float] = {"single": 3.5, "one_half": 5.5, "double": 7.2}

_FONT_SIZES: dict[str, dict[str, float]] = {
    "paper": {"base": 8.0, "title": 9.0, "small": 7.0},
    "presentation": {"base": 14.0, "title": 16.0, "small": 12.0},
}


def style_params(context: str = "paper") -> dict[str, Any]:
    """Return the ``rcParams`` of the geotoolkit style for ``"paper"`` or ``"presentation"``.

    Args:
        context: ``"paper"`` or ``"presentation"``.

    Returns:
        matplotlib ``rcParams`` keys and values.

    Raises:
        ValueError: ``context`` is not a known context.
    """
    if context not in _FONT_SIZES:
        raise ValueError(f"context must be one of {tuple(_FONT_SIZES)}, got {context!r}")
    size = _FONT_SIZES[context]
    return {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": size["base"],
        "axes.titlesize": size["title"],
        "axes.labelsize": size["base"],
        "xtick.labelsize": size["small"],
        "ytick.labelsize": size["small"],
        "legend.fontsize": size["small"],
        "legend.frameon": False,
        "axes.prop_cycle": cycler(color=list(PALETTE.values())),
        "axes.grid": True,
        "grid.color": "#D9D9D9",
        "grid.linewidth": 0.5,
        "grid.linestyle": "-",
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.8,
        "lines.linewidth": 1.2,
        "lines.markersize": 4.0,
        "figure.figsize": (WIDTHS["one_half"], WIDTHS["one_half"] * 0.68),
        "figure.dpi": 100,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.05,
    }


def apply_style(context: str = "paper") -> dict[str, Any]:
    """Apply the geotoolkit style globally and return the parameters that were set.

    Args:
        context: ``"paper"`` or ``"presentation"``.

    Returns:
        The ``rcParams`` keys and values that were applied.
    """
    params = style_params(context)
    mpl.rcParams.update(params)  # type: ignore[arg-type]  # matplotlib stubs accept only literal rcParams keys
    return params


@contextmanager
def style_context(context: str = "paper") -> Iterator[None]:
    """Apply the geotoolkit style only inside a ``with`` block.

    Args:
        context: ``"paper"`` or ``"presentation"``.

    Yields:
        Nothing; the style is active until the block ends.
    """
    with mpl.rc_context(style_params(context)):  # type: ignore[arg-type]  # matplotlib stubs accept only literal rcParams keys
        yield
