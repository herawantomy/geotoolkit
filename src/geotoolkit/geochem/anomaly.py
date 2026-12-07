"""Anomaly thresholds and classed anomaly maps.

Two common ways to set thresholds on one element:

* **Percentiles** of the data (e.g. P75, P90, P95, P98) - distribution-free and easy to explain.
* **Mean + k x SD on log values** (e.g. k = 1, 2, 3), back-transformed to concentration - the classical
  log-normal background model.

:func:`classify` turns a threshold set into classes (0 = below the first threshold) for maps and tables.

Errors: thresholds raise :class:`~geotoolkit.common.DataError` when there are no finite values, when any value
is zero or negative (replace below-detection codes first) or, for ``mean_sd``, when fewer than two values exist.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from geotoolkit.common import DataError

from ._plot import finish_map, new_axes

# background grey followed by warm colours for increasing anomaly classes
CLASS_COLOURS = ("#c8c8c8", "#fde725", "#fdae61", "#f46d43", "#d73027", "#7f0000")


@dataclass(frozen=True)
class Thresholds:
    """Ordered anomaly thresholds for one element.

    Attributes:
        element: element name, e.g. ``"Au"``.
        unit: reporting unit, e.g. ``"ppb"``.
        method: ``"percentile"`` or ``"mean_sd"``.
        names: short name per threshold, e.g. ``("P90", "P95")`` or ``("mean+1SD", "mean+2SD")``.
        values: threshold concentrations, increasing.
    """

    element: str
    unit: str
    method: str
    names: tuple[str, ...]
    values: tuple[float, ...]

    def to_frame(self) -> pd.DataFrame:
        """Thresholds as a table.

        Returns:
            One row per threshold with ``element``, ``unit``, ``method``, ``threshold`` (name) and ``value``.
        """
        return pd.DataFrame({"element": self.element, "unit": self.unit, "method": self.method,
                             "threshold": list(self.names), "value": list(self.values)})


def _positive(values: Sequence[float] | np.ndarray | pd.Series) -> np.ndarray:
    try:
        v = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise DataError("threshold values must be numbers; convert text codes such as '<0.01' first") from exc
    v = v[np.isfinite(v)]
    if v.size == 0:
        raise DataError("no finite values to set thresholds on (the column is empty or all NaN)")
    if (v <= 0).any():
        raise DataError("thresholds need positive values; replace below-detection codes first")
    return v


def percentile_thresholds(values: Sequence[float] | np.ndarray | pd.Series,
                          percentiles: Sequence[float] = (75, 90, 95, 98), element: str = "",
                          unit: str = "") -> Thresholds:
    """Thresholds at the given percentiles of the (positive, finite) values.

    Args:
        values: concentrations (positive; NaN and infinite values are ignored).
        percentiles: percentiles (0-100) to use, sorted increasing.
        element: element name stored with the thresholds.
        unit: reporting unit stored with the thresholds, e.g. ``"ppb"``.

    Returns:
        Thresholds named ``P75``, ``P90`` ... in the units of ``values``.

    Raises:
        DataError: the values are text, have no finite value, or include zero or negative values.
    """
    v = _positive(values)
    pct = sorted(float(p) for p in percentiles)
    vals = tuple(float(t) for t in np.percentile(v, pct))
    return Thresholds(element, unit, "percentile", tuple(f"P{p:g}" for p in pct), vals)


def mean_sd_thresholds(values: Sequence[float] | np.ndarray | pd.Series, k: Sequence[float] = (1, 2, 3),
                       element: str = "", unit: str = "") -> Thresholds:
    """Thresholds ``10 ** (mean + k * SD)`` of the log10 values (log-normal background model).

    Args:
        values: concentrations (positive; NaN and infinite values are ignored).
        k: multiples of the log10 standard deviation, sorted increasing.
        element: element name stored with the thresholds.
        unit: reporting unit stored with the thresholds, e.g. ``"ppb"``.

    Returns:
        Thresholds named ``mean+1SD``, ``mean+2SD`` ... in the units of ``values``.

    Raises:
        DataError: the values are text, have fewer than two finite values, or include zero or negative values.
    """
    logs = np.log10(_positive(values))
    if logs.size < 2:
        raise DataError("mean + k x SD thresholds need at least two values")
    mean, sd = float(logs.mean()), float(logs.std(ddof=1))
    ks = sorted(float(x) for x in k)
    vals = tuple(float(10 ** (mean + x * sd)) for x in ks)
    return Thresholds(element, unit, "mean_sd", tuple(f"mean+{x:g}SD" for x in ks), vals)


def classify(values: Sequence[float] | np.ndarray | pd.Series, thresholds: Thresholds) -> np.ndarray:
    """Anomaly class per value: 0 below the first threshold, ``i`` at or above threshold ``i``; -1 for NaN.

    Args:
        values: concentrations, in the units of ``thresholds``.
        thresholds: threshold set from :func:`percentile_thresholds` or :func:`mean_sd_thresholds`.

    Returns:
        Integer class per value.
    """
    v = np.asarray(values, dtype=float)
    classes = np.searchsorted(np.asarray(thresholds.values), v, side="right")
    return np.where(np.isfinite(v), classes, -1).astype(int)


def _fmt(value: float) -> str:
    return f"{value:.3g}"


def class_labels(thresholds: Thresholds) -> list[str]:
    """Legend label per class, with units, e.g. ``"< 12.3 ppb"``, ``"12.3 - 25 ppb (P90)"``, ``">= 80 ppb (P98)"``.

    Args:
        thresholds: threshold set.

    Returns:
        One label per class, ``len(thresholds.values) + 1`` labels.
    """
    u = f" {thresholds.unit}" if thresholds.unit else ""
    vals, names = thresholds.values, thresholds.names
    labels = [f"< {_fmt(vals[0])}{u}"]
    for i in range(len(vals) - 1):
        labels.append(f"{_fmt(vals[i])} - {_fmt(vals[i + 1])}{u} ({names[i]})")
    labels.append(f">= {_fmt(vals[-1])}{u} ({names[-1]})")
    return labels


def plot_anomaly_map(x: Sequence[float] | np.ndarray | pd.Series, y: Sequence[float] | np.ndarray | pd.Series,
                     values: Sequence[float] | np.ndarray | pd.Series, thresholds: Thresholds, ax: Axes | None = None,
                     title: str | None = None) -> Figure:
    """Classed anomaly map: symbol colour and size grow with the anomaly class; legend shows the class limits.

    Args:
        x: sample eastings (m).
        y: sample northings (m).
        values: concentrations, in the units of ``thresholds``.
        thresholds: threshold set that defines the classes.
        ax: axes to draw on; a new figure is created when ``None``.
        title: map title; defaults to the element and threshold method.

    Returns:
        The figure holding the map.

    Raises:
        ValueError: there are more thresholds than class colours (at most five).
    """
    if len(thresholds.values) > len(CLASS_COLOURS) - 1:
        raise ValueError(f"at most {len(CLASS_COLOURS) - 1} thresholds can be mapped")
    fig, ax = new_axes(ax)
    x, y = np.asarray(x, float), np.asarray(y, float)
    classes = classify(values, thresholds)
    labels = class_labels(thresholds)
    colours = CLASS_COLOURS[:1] + CLASS_COLOURS[1:][-len(thresholds.values):]
    handles = []
    for c, label in enumerate(labels):
        sel = classes == c
        size = 8 + 10 * c
        ax.scatter(x[sel], y[sel], s=size, c=colours[c], edgecolors="k" if c else "none", linewidths=0.3,
                   zorder=2 + c)
        handles.append(Line2D([], [], marker="o", ls="", markersize=np.sqrt(size) + 1, markerfacecolor=colours[c],
                              markeredgecolor="k" if c else "none", label=f"{label}  n={int(sel.sum())}"))
    ax.legend(handles=handles, title=f"{thresholds.element} ({thresholds.unit})" if thresholds.unit
              else thresholds.element, loc="upper left", fontsize=7.5, title_fontsize=8.5, framealpha=0.9)
    finish_map(ax, title or f"{thresholds.element} anomaly classes ({thresholds.method})")
    return fig

