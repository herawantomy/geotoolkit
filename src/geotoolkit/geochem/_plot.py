"""Small matplotlib helpers shared by the geochem plots (object-oriented API, no pyplot state)."""

from __future__ import annotations

from matplotlib.axes import Axes
from matplotlib.figure import Figure


def new_axes(ax: Axes | None, figsize: tuple[float, float] = (7.5, 6.0)) -> tuple[Figure, Axes]:
    """Return ``(figure, axes)``: the given axes and its figure, or a new figure with one axes."""
    if ax is not None:
        return ax.figure, ax  # type: ignore[return-value]
    fig = Figure(figsize=figsize, layout="constrained")
    return fig, fig.add_subplot()


def finish_map(ax: Axes, title: str) -> None:
    """Equal aspect, local-grid axis labels, title and a light grid."""
    ax.set_aspect("equal")
    ax.set_xlabel("Easting (m, local grid)")
    ax.set_ylabel("Northing (m, local grid)")
    ax.set_title(title)
    ax.grid(True, lw=0.3, alpha=0.5)
