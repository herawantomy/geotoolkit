"""Figures for the estimation checks.

Functions return a :class:`matplotlib.figure.Figure` built without ``pyplot``, so they work with any backend
(including none) and never open a window. Save with ``fig.savefig(path)``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from scipy import stats

from .variogram import SphericalModel


def plot_log_probability(logprob: pd.DataFrame, grade: str, cap: float | None = None) -> Figure:
    """Log-probability plot (value on a log axis against the normal quantile), with the cap if given."""
    fig = Figure(figsize=(6, 4.5), layout="constrained")
    ax = fig.add_subplot()
    ax.scatter(logprob["z"], logprob["value"], s=8, color="#1f4e79")
    ax.set_yscale("log")
    ticks = np.array([1, 5, 10, 25, 50, 75, 90, 95, 99, 99.9])
    ax.set_xticks(stats.norm.ppf(ticks / 100.0), [f"{t:g}" for t in ticks])
    if cap is not None:
        ax.axhline(cap, color="#c00000", ls="--", lw=1, label=f"cap {cap:.3g}")
        ax.legend(loc="upper left")
    ax.set_xlabel("cumulative probability (%)")
    ax.set_ylabel(grade)
    ax.set_title(f"{grade} log-probability")
    ax.grid(True, which="both", alpha=0.3)
    return fig


def plot_variogram(experimental: pd.DataFrame, model: SphericalModel | None = None, title: str = "") -> Figure:
    """Experimental semivariogram (points sized by pair count) with the fitted model."""
    fig = Figure(figsize=(6, 4.5), layout="constrained")
    ax = fig.add_subplot()
    e = experimental.dropna(subset=["gamma"])
    size = 10 + 60 * e["n_pairs"] / max(e["n_pairs"].max(), 1)
    ax.scatter(e["distance"], e["gamma"], s=size, color="#1f4e79", label="experimental")
    if model is not None:
        h = np.linspace(0, float(e["lag"].max()), 200)
        ax.plot(h, model(h), color="#c00000",
                label=f"spherical: C0={model.nugget:.3g}, C1={model.psill:.3g}, a={model.range:.0f} m")
    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("lag distance (m)")
    ax.set_ylabel("semivariance")
    ax.set_title(title or "experimental variogram")
    ax.legend(loc="lower right")
    ax.grid(True, alpha=0.3)
    return fig


def plot_swaths(swaths: pd.DataFrame, grade: str) -> Figure:
    """One panel per axis: composite and block mean grade per slice, with sample counts as bars."""
    axes_present = list(dict.fromkeys(swaths["axis"]))
    fig = Figure(figsize=(5 * len(axes_present), 4), layout="constrained")
    labels = {"x": "easting", "y": "northing", "z": "elevation"}
    for n, axis in enumerate(axes_present, start=1):
        s = swaths[swaths["axis"] == axis]
        ax = fig.add_subplot(1, len(axes_present), n)
        width = float(np.diff(s["centre"]).min()) if len(s) > 1 else 1.0
        bars = ax.twinx()
        bars.bar(s["centre"], s["composite_n"], width=width * 0.8, color="#d9d9d9", zorder=0)
        bars.set_ylabel("composites (n)")
        ax.set_zorder(bars.get_zorder() + 1)
        ax.patch.set_visible(False)
        ax.plot(s["centre"], s["composite_mean"], "o-", color="#1f4e79", label="composites")
        ax.plot(s["centre"], s["block_mean"], "s--", color="#c00000", label="blocks")
        ax.set_xlabel(f"{labels[axis]} (m)")
        ax.set_ylabel(f"mean {grade}")
        ax.set_title(f"swath by {labels[axis]}")
        ax.legend(loc="upper left")
    return fig


def plot_grade_tonnage(gt: pd.DataFrame, grade: str, tonnes_unit: float = 1e6) -> Figure:
    """Grade-tonnage curve: tonnes (left axis) and mean grade (right axis) against cut-off."""
    fig = Figure(figsize=(6, 4.5), layout="constrained")
    ax = fig.add_subplot()
    ax.plot(gt["cutoff"], gt["tonnes"] / tonnes_unit, "o-", color="#1f4e79")
    ax.set_xlabel(f"cut-off ({grade})")
    ax.set_ylabel("tonnes (Mt)" if tonnes_unit == 1e6 else f"tonnes / {tonnes_unit:g}")
    ax2 = ax.twinx()
    ax2.plot(gt["cutoff"], gt["grade"], "s--", color="#c00000")
    ax2.set_ylabel(f"mean grade above cut-off ({grade})")
    ax.set_title("grade-tonnage")
    ax.grid(True, alpha=0.3)
    return fig
