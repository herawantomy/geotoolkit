"""QA/QC charts in the geotoolkit figure style: CRM control chart, blank chart and duplicate scatter.

Every function draws on a given axes (or a new figure) and returns the :class:`~matplotlib.figure.Figure`,
so charts can be combined into panels or saved with :func:`geotoolkit.figure_style.save_figure`.
"""

from __future__ import annotations

from typing import cast

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from geotoolkit.figure_style import STATUS_COLOURS, axis_label, style_context

_MARKERS = {"pass": "o", "warning": "s", "fail": "X", "not_assessed": "."}


def _axes(ax: Axes | None, figsize: tuple[float, float]) -> tuple[Figure, Axes]:
    if ax is not None:
        return cast(Figure, ax.figure), ax       # a SubFigure is not used for these charts
    fig = Figure(figsize=figsize)
    return fig, fig.add_subplot()


def _scatter_by_status(ax: Axes, x: np.ndarray, y: np.ndarray, status: pd.Series) -> None:
    for st, marker in _MARKERS.items():
        m = (status == st).to_numpy()
        if m.any():
            ax.scatter(x[m], y[m], marker=marker, color=STATUS_COLOURS.get(st, STATUS_COLOURS["limit"]), s=22, zorder=3,
                       label=f"{st.replace('_', ' ')} ({int(m.sum())})")


def _batch_ticks(ax: Axes, x: np.ndarray, batches: pd.Series, max_ticks: int = 25) -> None:
    step = max(1, int(np.ceil(len(x) / max_ticks)))
    ax.set_xticks(x[::step])
    ax.set_xticklabels(batches.to_numpy()[::step], rotation=90)


def plot_crm_control(results: pd.DataFrame, qc_name: str, element: str, unit: str | None = None,
                     ax: Axes | None = None) -> Figure:
    """Control chart of one CRM and element: results in sequence with certified value and ±2 / ±3 SD lines.

    ``results`` is the output of :func:`geotoolkit.qaqc.crm_results`.

    Args:
        results: CRM results table.
        qc_name: CRM name to plot.
        element: element to plot.
        unit: unit for the axis label, e.g. ``"g/t"``.
        ax: axes to draw on; a new figure is created when ``None``.

    Returns:
        The figure holding the chart.

    Raises:
        ValueError: there are no results for this CRM and element.
    """
    data = results[(results["qc_name"] == qc_name) & (results["element"] == element)].sort_values("seq")
    if data.empty:
        raise ValueError(f"no results for CRM {qc_name!r} and element {element!r}")
    certified, sd = float(data["certified"].iloc[0]), float(data["sd"].iloc[0])
    with style_context():
        fig, ax = _axes(ax, (7.2, 3.6))
        x = np.arange(len(data))
        ax.plot(x, data["value"], color=STATUS_COLOURS["limit"], linewidth=0.6, zorder=2)
        _scatter_by_status(ax, x, data["value"].to_numpy(), data["status"])
        ax.axhline(certified, color=STATUS_COLOURS["reference"], linewidth=1.0)
        for k, colour, style in ((2, STATUS_COLOURS["warning"], "--"), (3, STATUS_COLOURS["fail"], "-")):
            for sign in (1, -1):
                ax.axhline(certified + sign * k * sd, color=colour, linestyle=style, linewidth=0.8)
            ax.text(1.01, certified + k * sd, f"+{k} SD", transform=ax.get_yaxis_transform(), va="center",
                    fontsize="small", color=colour)
            ax.text(1.01, certified - k * sd, f"-{k} SD", transform=ax.get_yaxis_transform(), va="center",
                    fontsize="small", color=colour)
        ax.text(1.01, certified, f"certified {certified:g}", transform=ax.get_yaxis_transform(), va="center",
                fontsize="small", color=STATUS_COLOURS["reference"])
        ax.set_ylim(min(data["value"].min() - 0.5 * sd, certified - 3.5 * sd),
                    max(data["value"].max() + 0.5 * sd, certified + 3.5 * sd))
        _batch_ticks(ax, x, data["batch"])
        ax.set_xlabel("Batch (analytical sequence)")
        ax.set_ylabel(axis_label(element, unit))
        ax.set_title(f"CRM {qc_name} - {element} (certified {certified:g} ± {sd:g})")
        ax.legend(loc="upper left")
    return fig


def plot_blanks(results: pd.DataFrame, element: str, fail_multiple: float = 5.0,
                warn_multiple: float | None = None, unit: str | None = None, ax: Axes | None = None) -> Figure:
    """Blank chart of one element in sequence with detection limit and failure threshold.

    ``results`` is the output of :func:`geotoolkit.qaqc.blank_results`.

    Args:
        results: blank results table.
        element: element to plot.
        fail_multiple: failure multiple of the detection limit (drawn as a line).
        warn_multiple: warning multiple of the detection limit; ``None`` draws no warning line.
        unit: unit for the axis label, e.g. ``"g/t"``.
        ax: axes to draw on; a new figure is created when ``None``.

    Returns:
        The figure holding the chart (log value axis).

    Raises:
        ValueError: there are no blank results for this element.
    """
    data = results[results["element"] == element].sort_values("seq")
    if data.empty:
        raise ValueError(f"no blank results for element {element!r}")
    dl = float(data["detection_limit"].iloc[0])
    with style_context():
        fig, ax = _axes(ax, (7.2, 3.2))
        x = np.arange(len(data))
        _scatter_by_status(ax, x, data["value"].to_numpy(), data["status"])
        ax.axhline(dl, color=STATUS_COLOURS["reference"], linewidth=0.8, label=f"detection limit {dl:g}")
        ax.axhline(fail_multiple * dl, color=STATUS_COLOURS["fail"], linewidth=0.9,
                   label=f"fail > {fail_multiple:g} x DL")
        if warn_multiple is not None:
            ax.axhline(warn_multiple * dl, color=STATUS_COLOURS["warning"], linestyle="--", linewidth=0.8,
                       label=f"warning > {warn_multiple:g} x DL")
        ax.set_yscale("log")
        _batch_ticks(ax, x, data["batch"])
        ax.set_xlabel("Batch (analytical sequence)")
        ax.set_ylabel(axis_label(element, unit))
        ax.set_title(f"Blanks - {element}")
        ax.legend(loc="upper left")
    return fig


def plot_duplicates(assessed: pd.DataFrame, element: str, qc_type: str, metric: str = "hard",
                    unit: str | None = None, ax: Axes | None = None) -> Figure:
    """Scatter of original vs duplicate (log axes) with the 1:1 line and the precision limit lines.

    ``assessed`` is the output of :func:`geotoolkit.qaqc.assess_pairs`. The limit lines are drawn exactly where
    a pair reaches the limit of its metric (e.g. ±20 % HARD).

    Args:
        assessed: assessed duplicate pairs.
        element: element to plot.
        qc_type: duplicate type to plot, e.g. ``"FDUP"``.
        metric: ``"hard"`` or ``"rd"``, the metric of the limit lines.
        unit: unit for the axis labels, e.g. ``"g/t"``.
        ax: axes to draw on; a new figure is created when ``None``.

    Returns:
        The figure holding the chart.

    Raises:
        ValueError: there are no pairs with positive original and duplicate values.
    """
    data = assessed[(assessed["element"] == element) & (assessed["qc_type"] == qc_type)].dropna(
        subset=["original", "duplicate"])
    data = data[(data["original"] > 0) & (data["duplicate"] > 0)]
    if data.empty:
        raise ValueError(f"no {qc_type} pairs with positive values for element {element!r}")
    limit = float(data["limit_pct"].iloc[0])
    h = limit / 100.0 if metric == "hard" else limit / 200.0
    lo = min(data["original"].min(), data["duplicate"].min()) / 2
    hi = max(data["original"].max(), data["duplicate"].max()) * 2
    line = np.geomspace(lo, hi, 50)
    with style_context():
        fig, ax = _axes(ax, (4.0, 4.0))
        _scatter_by_status(ax, data["original"].to_numpy(), data["duplicate"].to_numpy(), data["status"])
        ax.plot(line, line, color=STATUS_COLOURS["reference"], linewidth=0.9, label="1:1")
        if h < 1:
            ax.plot(line, line * (1 + h) / (1 - h), color=STATUS_COLOURS["fail"], linestyle="--", linewidth=0.8,
                    label=f"±{limit:g} % {metric.upper()}")
            ax.plot(line, line * (1 - h) / (1 + h), color=STATUS_COLOURS["fail"], linestyle="--", linewidth=0.8)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect("equal")
        ax.set_xlabel(f"Original {axis_label(element, unit)}")
        ax.set_ylabel(f"Duplicate {axis_label(element, unit)}")
        ax.set_title(f"{qc_type} - {element}")
        ax.legend(loc="upper left")
    return fig
