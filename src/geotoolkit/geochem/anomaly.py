"""Anomaly thresholds and classed anomaly maps.

Two common ways to set thresholds on one element:

* **Percentiles** of the data (e.g. P75, P90, P95, P98) - distribution-free and easy to explain.
* **Mean + k x SD on log values** (e.g. k = 1, 2, 3), back-transformed to concentration - the classical
  log-normal background model.

:func:`classify` turns a threshold set into classes (0 = below the first threshold) for maps and tables.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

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
        return pd.DataFrame({"element": self.element, "unit": self.unit, "method": self.method,
                             "threshold": list(self.names), "value": list(self.values)})


def _positive(values: Sequence[float] | np.ndarray | pd.Series) -> np.ndarray:
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0 or (v <= 0).any():
        raise ValueError("thresholds need positive values; replace below-detection codes first")
    return v


def percentile_thresholds(values: Sequence[float] | np.ndarray | pd.Series,
                          percentiles: Sequence[float] = (75, 90, 95, 98), element: str = "",
                          unit: str = "") -> Thresholds:
    """Thresholds at the given percentiles of the (positive, finite) values."""
    v = _positive(values)
    pct = sorted(float(p) for p in percentiles)
    vals = tuple(float(t) for t in np.percentile(v, pct))
    return Thresholds(element, unit, "percentile", tuple(f"P{p:g}" for p in pct), vals)


def mean_sd_thresholds(values: Sequence[float] | np.ndarray | pd.Series, k: Sequence[float] = (1, 2, 3),
                       element: str = "", unit: str = "") -> Thresholds:
    """Thresholds ``10 ** (mean + k * SD)`` of the log10 values (log-normal background model)."""
    logs = np.log10(_positive(values))
    mean, sd = float(logs.mean()), float(logs.std(ddof=1))
    ks = sorted(float(x) for x in k)
    vals = tuple(float(10 ** (mean + x * sd)) for x in ks)
    return Thresholds(element, unit, "mean_sd", tuple(f"mean+{x:g}SD" for x in ks), vals)


def classify(values: Sequence[float] | np.ndarray | pd.Series, thresholds: Thresholds) -> np.ndarray:
    """Anomaly class per value: 0 below the first threshold, ``i`` at or above threshold ``i``; -1 for NaN."""
    v = np.asarray(values, dtype=float)
    classes = np.searchsorted(np.asarray(thresholds.values), v, side="right")
    return np.where(np.isfinite(v), classes, -1).astype(int)


def _fmt(value: float) -> str:
    return f"{value:.3g}"


def class_labels(thresholds: Thresholds) -> list[str]:
    """Legend label per class, with units, e.g. ``"< 12.3 ppb"``, ``"12.3 - 25 ppb (P90)"``, ``">= 80 ppb (P98)"``."""
    u = f" {thresholds.unit}" if thresholds.unit else ""
    vals, names = thresholds.values, thresholds.names
    labels = [f"< {_fmt(vals[0])}{u}"]
    for i in range(len(vals) - 1):
        labels.append(f"{_fmt(vals[i])} - {_fmt(vals[i + 1])}{u} ({names[i]})")
    labels.append(f">= {_fmt(vals[-1])}{u} ({names[-1]})")
    return labels


def plot_anomaly_map(x: Sequence[float] | np.ndarray, y: Sequence[float] | np.ndarray,
                     values: Sequence[float] | np.ndarray, thresholds: Thresholds, ax: Axes | None = None,
                     title: str | None = None) -> Figure:
    """Classed anomaly map: symbol colour and size grow with the anomaly class; legend shows the class limits."""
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

