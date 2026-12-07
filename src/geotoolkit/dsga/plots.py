"""DSGA figures: equal-area stereonet of the grade axes and structures, plan and face-on projections."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.collections import PathCollection
from matplotlib.colors import Normalize
from matplotlib.figure import Figure

from .analysis import ShapeResult
from .orientation import (
    Line,
    Plane,
    dip_vector,
    equal_area_xy,
    great_circle,
    plane_to_pole,
    strike_vector,
)

AXIS_STYLE = {"a": ("o", "#d62728", "a (shoot axis)"), "b": ("s", "#ff7f0e", "b"),
              "c": ("^", "#1f77b4", "c (pole of grade plane)")}
STRUCTURE_COLOURS = ("#2ca02c", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#7f7f7f")


def _stereonet_frame(ax: Axes) -> None:
    t = np.linspace(0, 2 * np.pi, 361)
    ax.plot(np.cos(t), np.sin(t), color="k", lw=1.0)
    for az in range(0, 360, 10):
        r0 = 0.97 if az % 90 else 0.93
        s, c = np.sin(np.radians(az)), np.cos(np.radians(az))
        ax.plot([r0 * s, s], [r0 * c, c], color="k", lw=0.6)
    ax.plot([-0.03, 0.03], [0, 0], color="0.4", lw=0.6)
    ax.plot([0, 0], [-0.03, 0.03], color="0.4", lw=0.6)
    ax.text(0, 1.05, "N", ha="center", va="bottom", fontsize=11, fontweight="bold")
    ax.set_xlim(-1.15, 1.15)
    ax.set_ylim(-1.15, 1.2)
    ax.set_aspect("equal")
    ax.axis("off")


def _plot_line(ax: Axes, line: Line, marker: str, colour: str, label: str, size: float = 80) -> None:
    x, y = equal_area_xy(*line)
    ax.scatter([x], [y], marker=marker, s=size, c=colour, edgecolors="k", linewidths=0.8, zorder=5,
               label=f"{label}  {line[1]:.0f} -> {line[0]:03.0f}")


def plot_stereonet(shape: ShapeResult, planes: Mapping[str, Plane] | None = None,
                   lines: Mapping[str, Line] | None = None, ax: Axes | None = None,
                   title: str = "High-grade principal axes vs structure") -> Figure:
    """Lower-hemisphere equal-area plot of the grade axes a, b, c, the grade plane and given structures.

    Args:
        shape: principal axes of the high-grade cloud.
        planes: named planes ``{name: (dip_direction, dip)}`` in degrees.
        lines: named lines ``{name: (trend, plunge)}`` in degrees.
        ax: axes to draw on; ``None`` creates a new figure.
        title: plot title (first line).

    Returns:
        The figure holding the stereonet.
    """
    if ax is None:
        fig = Figure(figsize=(7.0, 6.2), layout="constrained")
        ax = fig.add_subplot()
    else:
        fig = ax.figure  # type: ignore[assignment]
    _stereonet_frame(ax)
    gx, gy = great_circle(*shape.plane)
    dd, dip = shape.plane
    ax.plot(gx, gy, color="#d62728", lw=1.8, label=f"grade plane  {dip:.0f} -> {dd:03.0f}")
    for i, key in enumerate("abc"):
        marker, colour, label = AXIS_STYLE[key]
        _plot_line(ax, [shape.long_axis, shape.intermediate_axis, shape.short_axis][i], marker, colour, label)
    colours = iter(STRUCTURE_COLOURS * 3)
    for name, p in (planes or {}).items():
        c = next(colours)
        px, py = great_circle(*p)
        ax.plot(px, py, color=c, lw=1.2, ls="--", label=f"{name}  {p[1]:.0f} -> {p[0]:03.0f}")
        x, y = equal_area_xy(*plane_to_pole(*p))
        ax.scatter([x], [y], marker="x", s=45, c=c, zorder=4)
    for name, ln in (lines or {}).items():
        _plot_line(ax, ln, "D", next(colours), name, size=55)
    ax.legend(loc="upper left", bbox_to_anchor=(0.86, 1.0), fontsize=8, frameon=False)
    ax.set_title(f"{title}\nequal area, lower hemisphere; k = {shape.flinn_k:.2f} ({shape.shape})", fontsize=10)
    return fig


def _grade_scatter(ax: Axes, u: np.ndarray, v: np.ndarray, grade: np.ndarray, hg: np.ndarray,
                   norm: Normalize) -> PathCollection:
    ax.scatter(u[~hg], v[~hg], s=2, c="0.8", edgecolors="none", zorder=1)
    order = np.argsort(grade[hg])
    return ax.scatter(u[hg][order], v[hg][order], s=7, c=grade[hg][order], cmap="plasma", norm=norm,
                      edgecolors="none", zorder=2)


def plot_projections(composites: pd.DataFrame, shape: ShapeResult, threshold: float, grade: str = "grade",
                     unit: str = "", ax: tuple[Axes, Axes] | None = None) -> Figure:
    """Plan view and face-on long section (projected onto the grade plane) with the shoot axis.

    Grey: all composites; coloured: composites at or above ``threshold``. The long section looks
    perpendicular to the grade plane: horizontal = along strike, vertical = up-dip, both in metres from the
    high-grade centroid, so the plunge of the shoot reads directly as the slope of the coloured cloud.

    Args:
        composites: composites with ``x``, ``y``, ``z`` (m) and the grade column.
        shape: principal axes of the high-grade cloud.
        threshold: high-grade threshold (units of the grade column).
        grade: name of the grade column.
        unit: grade unit for the colour-bar label (e.g. ``"g/t"``).
        ax: ``(plan, long_section)`` axes to draw on; ``None`` creates a new figure.

    Returns:
        The figure holding both panels.
    """
    if ax is None:
        fig = Figure(figsize=(13.0, 5.8), layout="constrained")
        ax_plan, ax_long = fig.subplots(1, 2)
    else:
        ax_plan, ax_long = ax
        fig = ax_plan.figure  # type: ignore[assignment]
    xyz = composites[["x", "y", "z"]].to_numpy(float)
    g = composites[grade].to_numpy(float)
    hg = g >= threshold
    norm = Normalize(threshold, float(np.percentile(g[hg], 99)))   # linear stretch over the high grade
    label = f"{grade} ({unit})" if unit else grade

    sc = _grade_scatter(ax_plan, xyz[:, 0], xyz[:, 1], g, hg, norm)
    a = shape.axes[:, 0] * shape.semi_axes[0]
    cx, cy, _ = shape.centroid
    ax_plan.plot([cx - a[0], cx + a[0]], [cy - a[1], cy + a[1]], color="k", lw=2, zorder=3,
                 label=f"shoot axis {shape.long_axis[1]:.0f} -> {shape.long_axis[0]:03.0f}")
    ax_plan.set_aspect("equal")
    ax_plan.set_xlabel("Easting (m, local grid)")
    ax_plan.set_ylabel("Northing (m, local grid)")
    ax_plan.set_title("Plan view")
    ax_plan.legend(loc="upper left", fontsize=8)

    dd, dip = shape.plane
    rel = xyz - shape.centroid
    u, v = rel @ strike_vector(dd), -(rel @ dip_vector(dd, dip))
    _grade_scatter(ax_long, u, v, g, hg, norm)
    au, av = a @ strike_vector(dd), -(a @ dip_vector(dd, dip))
    ax_long.plot([-au, au], [-av, av], color="k", lw=2, zorder=3, label=f"shoot axis, pitch {shape.pitch:.0f}")
    ax_long.set_aspect("equal")
    ax_long.set_xlabel(f"along strike {(dd - 90) % 360:03.0f} (m from centroid)")
    ax_long.set_ylabel("up-dip (m from centroid)")
    ax_long.set_title(f"Face-on long section (view onto grade plane {dip:.0f} -> {dd:03.0f})")
    ax_long.legend(loc="upper left", fontsize=8)
    fig.colorbar(sc, ax=[ax_plan, ax_long], shrink=0.8, label=f"{label} >= {threshold:.3g}")
    return fig
