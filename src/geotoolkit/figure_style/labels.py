"""Standard axis labels with units, written the same way on every figure: ``Quantity (unit)``."""

from __future__ import annotations

from matplotlib.axes import Axes
from matplotlib.text import Text

# Default units for quantities that appear often in exploration figures.
UNITS: dict[str, str] = {
    "Easting": "m",
    "Northing": "m",
    "Elevation": "m",
    "Depth": "m",
    "Distance": "m",
    "Au": "g/t",
    "Ag": "g/t",
    "Cu": "%",
    "Pb": "%",
    "Zn": "%",
    "TMI": "nT",
    "Density": "t/m³",
}


def axis_label(quantity: str, unit: str | None = None) -> str:
    """Return ``"quantity (unit)"``; the unit defaults to :data:`UNITS`, no brackets if there is none.

    Args:
        quantity: quantity name, e.g. ``"Au"`` or ``"Easting"``.
        unit: unit text; ``None`` looks it up in :data:`UNITS`, ``""`` gives no unit.

    Returns:
        The axis label text.
    """
    unit = UNITS.get(quantity) if unit is None else unit
    return f"{quantity} ({unit})" if unit else quantity


def set_axis_labels(ax: Axes, x: str | tuple[str, str | None] | None = None,
                    y: str | tuple[str, str | None] | None = None) -> tuple[Text | None, Text | None]:
    """Set x and y labels from a quantity name or a ``(quantity, unit)`` pair and return the label artists.

    Args:
        ax: axes to label.
        x: x-axis quantity or ``(quantity, unit)``; ``None`` leaves the label unchanged.
        y: y-axis quantity or ``(quantity, unit)``; ``None`` leaves the label unchanged.

    Returns:
        The x and y label artists (``None`` where not set).
    """
    out: list[Text | None] = []
    for spec, setter in ((x, ax.set_xlabel), (y, ax.set_ylabel)):
        if spec is None:
            out.append(None)
            continue
        quantity, unit = (spec, None) if isinstance(spec, str) else spec
        out.append(setter(axis_label(quantity, unit)))
    return out[0], out[1]


def label_map_axes(ax: Axes, unit: str = "m", equal: bool = True) -> tuple[Text | None, Text | None]:
    """Label a plan-view map with Easting / Northing and (by default) an equal aspect ratio.

    Args:
        ax: map axes.
        unit: coordinate unit shown in the labels.
        equal: set an equal aspect ratio.

    Returns:
        The x and y label artists.
    """
    if equal:
        ax.set_aspect("equal", adjustable="box")
    return set_axis_labels(ax, ("Easting", unit), ("Northing", unit))
