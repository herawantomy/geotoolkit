"""Map furniture for plan-view axes in projected (metre) coordinates: north arrow and scale bar.

Both helpers place the element in axes-fraction coordinates, so it stays in the same corner when the map
extent changes. They assume grid north is up (true for projected grids and local mine grids).
"""

from __future__ import annotations

import math

from matplotlib.axes import Axes
from matplotlib.text import Annotation, Text
from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar

_LOCATIONS = ("upper right", "upper left", "lower left", "lower right")


def add_north_arrow(ax: Axes, xy: tuple[float, float] = (0.93, 0.86), length: float = 0.08,
                    label: str = "N", color: str = "black") -> tuple[Annotation, Text]:
    """Draw a north arrow with its tip at ``xy`` (axes fraction) and the label just above the tip.

    Args:
        ax: map axes (grid north up).
        xy: arrow tip position in axes fraction.
        length: arrow length in axes fraction.
        label: text above the tip.
        color: arrow and label colour.

    Returns:
        The arrow (an :class:`~matplotlib.text.Annotation`) and the label text artist.
    """
    tip_x, tip_y = xy
    arrow = ax.annotate(
        "", xy=(tip_x, tip_y), xytext=(tip_x, tip_y - length), xycoords="axes fraction",
        textcoords="axes fraction",
        arrowprops={"arrowstyle": "-|>", "color": color, "linewidth": 1.2, "mutation_scale": 12},
    )
    text = ax.text(tip_x, tip_y + 0.01, label, transform=ax.transAxes, ha="center", va="bottom",
                   fontweight="bold", color=color)
    return arrow, text


def nice_scale_length(span: float, fraction: float = 0.2) -> float:
    """Return a round length (1, 2 or 5 x 10^n) close to ``fraction`` of a map span.

    Args:
        span: map span in data units (m).
        fraction: target fraction of the span.

    Returns:
        The largest round length not above ``span * fraction`` (data units).

    Raises:
        ValueError: ``span`` is not positive.
    """
    if span <= 0:
        raise ValueError("span must be positive")
    target = span * fraction
    magnitude = 10 ** math.floor(math.log10(target))
    for step in (5, 2, 1):
        if step * magnitude <= target:
            return float(step * magnitude)
    return float(magnitude)


def _format_length(length: float, unit: str) -> str:
    if unit == "m" and length >= 1000:
        km = length / 1000
        return f"{km:g} km"
    return f"{length:g} {unit}"


def add_scale_bar(ax: Axes, length: float | None = None, unit: str = "m", loc: str = "lower left",
                  color: str = "black") -> AnchoredSizeBar:
    """Add a scale bar to a map in projected units and return the artist.

    Args:
        ax: map axes in projected coordinates.
        length: bar length in data units (m for projected grids); when omitted a round length near one fifth of
            the x extent is chosen. Lengths of 1000 m or more are labelled in km.
        unit: unit shown in the label.
        loc: ``"upper right"``, ``"upper left"``, ``"lower left"`` or ``"lower right"``.
        color: bar and label colour.

    Returns:
        The scale-bar artist added to ``ax``.

    Raises:
        ValueError: ``loc`` is not one of the four corners.
    """
    if loc not in _LOCATIONS:
        raise ValueError(f"loc must be one of {_LOCATIONS}, got {loc!r}")
    if length is None:
        x0, x1 = ax.get_xlim()
        length = nice_scale_length(abs(x1 - x0))
    bar = AnchoredSizeBar(ax.transData, length, _format_length(length, unit), loc, pad=0.4, sep=3,
                          color=color, frameon=False, size_vertical=0)
    ax.add_artist(bar)
    return bar
