"""Element-ratio maps and three-element RGB / ternary composites.

An RGB composite assigns three elements to the red, green and blue channels after each is normalised to
0-1 between two percentiles (on log values by default). Where all three are high the symbol is white; where
one dominates its colour shows. The same normalised triplet, closed to proportions, places each sample in a
ternary diagram, which works as the colour key of the map.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.colors import LogNorm, Normalize
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from geotoolkit.common import require_columns, require_numeric

from ._plot import finish_map, new_axes


def element_ratio(df: pd.DataFrame, numerator: str, denominator: str) -> pd.Series:
    """Ratio of two element columns; NaN where the denominator is not positive.

    Args:
        df: sample table.
        numerator: element column of the numerator.
        denominator: element column of the denominator.

    Returns:
        The ratio, named ``"<numerator>/<denominator>"``.

    Raises:
        DataError: a column is missing or holds text values.
    """
    require_columns(df, (numerator, denominator), "samples")
    require_numeric(df, (numerator, denominator), "samples")
    den = df[denominator].astype(float)
    return (df[numerator].astype(float) / den.where(den > 0)).rename(f"{numerator}/{denominator}")


def normalise(values: Sequence[float] | np.ndarray | pd.Series, lower: float = 2.0, upper: float = 98.0,
              log: bool = True) -> np.ndarray:
    """Scale values to 0-1 between the ``lower`` and ``upper`` percentiles (clipped), optionally on log10.

    Args:
        values: concentrations.
        lower: lower percentile (0-100), mapped to 0.
        upper: upper percentile (0-100), mapped to 1.
        log: normalise log10 values (non-positive values become NaN).

    Returns:
        Normalised values in 0-1 (NaN where the input is missing or, with ``log``, not positive).
    """
    v = np.asarray(values, dtype=float)
    if log:
        v = np.log10(np.where(v > 0, v, np.nan))
    lo, hi = np.nanpercentile(v, [lower, upper])
    span = hi - lo if hi > lo else 1.0
    return np.clip((v - lo) / span, 0.0, 1.0)


def rgb_composite(df: pd.DataFrame, elements: Sequence[str], lower: float = 2.0, upper: float = 98.0,
                  log: bool = True) -> np.ndarray:
    """``(n, 3)`` array of RGB values in 0-1 from three normalised elements (red, green, blue order).

    Args:
        df: sample table.
        elements: three element columns for red, green and blue.
        lower: lower stretch percentile (0-100).
        upper: upper stretch percentile (0-100).
        log: stretch log10 values.

    Returns:
        RGB values in 0-1, missing values set to 0.

    Raises:
        ValueError: ``elements`` does not name exactly three columns.
        DataError: a column is missing or holds text values.
    """
    if len(elements) != 3:
        raise ValueError("rgb_composite needs exactly three elements")
    require_columns(df, elements, "samples")
    require_numeric(df, elements, "samples")
    rgb = np.column_stack([normalise(df[e], lower, upper, log) for e in elements])
    return np.nan_to_num(rgb, nan=0.0)


def ternary_proportions(rgb: np.ndarray) -> np.ndarray:
    """Close normalised triplets to proportions (rows sum to 1); all-zero rows become (1/3, 1/3, 1/3).

    Args:
        rgb: ``(n, 3)`` normalised values, e.g. from :func:`rgb_composite`.

    Returns:
        ``(n, 3)`` proportions.
    """
    rgb = np.asarray(rgb, dtype=float)
    total = rgb.sum(axis=1, keepdims=True)
    return np.where(total > 0, rgb / np.where(total > 0, total, 1.0), 1.0 / 3.0)


def ternary_xy(proportions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Cartesian position in an equilateral triangle with apices red (bottom left), green (top), blue (right)."""
    p = np.asarray(proportions, dtype=float)
    x = p[:, 1] * 0.5 + p[:, 2]
    y = p[:, 1] * np.sqrt(3) / 2
    return x, y


def plot_ratio_map(x: Sequence[float] | np.ndarray | pd.Series, y: Sequence[float] | np.ndarray | pd.Series,
                   ratio: Sequence[float] | np.ndarray | pd.Series, label: str, ax: Axes | None = None,
                   log: bool = True, cmap: str = "viridis") -> Figure:
    """Map of an element ratio coloured on a (log) scale clipped to the 2nd-98th percentiles.

    Args:
        x: sample eastings (m).
        y: sample northings (m).
        ratio: ratio per sample, e.g. from :func:`element_ratio`.
        label: ratio name for the colour bar and title, e.g. ``"As/Cu"``.
        ax: axes to draw on; a new figure is created when ``None``.
        log: logarithmic colour scale (non-positive ratios are not drawn).
        cmap: matplotlib colour map name.

    Returns:
        The figure holding the map.
    """
    fig, ax = new_axes(ax)
    r = np.asarray(ratio, dtype=float)
    ok = np.isfinite(r) & ((r > 0) if log else True)
    lo, hi = np.percentile(r[ok], [2, 98])
    norm = LogNorm(lo, hi) if log else Normalize(lo, hi)
    order = np.argsort(r[ok])                     # plot high values last so they stay visible
    sc = ax.scatter(np.asarray(x, float)[ok][order], np.asarray(y, float)[ok][order], c=r[ok][order], s=14,
                    cmap=cmap, norm=norm, edgecolors="none")
    fig.colorbar(sc, ax=ax, shrink=0.8, label=label)
    finish_map(ax, f"{label} ratio")
    return fig


def plot_rgb_map(x: Sequence[float] | np.ndarray | pd.Series, y: Sequence[float] | np.ndarray | pd.Series, rgb: np.ndarray,
                 elements: Sequence[str], ax: Axes | None = None) -> Figure:
    """Map with each sample coloured by its RGB composite; brightest samples drawn on top.

    Args:
        x: sample eastings (m).
        y: sample northings (m).
        rgb: ``(n, 3)`` RGB values in 0-1 from :func:`rgb_composite`.
        elements: the three element names for the legend (red, green, blue).
        ax: axes to draw on; a new figure is created when ``None``.

    Returns:
        The figure holding the map.
    """
    fig, ax = new_axes(ax)
    rgb = np.asarray(rgb, dtype=float)
    order = np.argsort(rgb.sum(axis=1))
    ax.set_facecolor("black")
    ax.scatter(np.asarray(x, float)[order], np.asarray(y, float)[order], c=rgb[order], s=16, edgecolors="none")
    handles = [Patch(color=c, label=f"{ch} = {el}") for c, ch, el in
               zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), ("R", "G", "B"), elements, strict=True)]
    ax.legend(handles=handles, loc="upper left", fontsize=8, framealpha=0.9)
    finish_map(ax, f"RGB composite {'-'.join(elements)} (log, P2-P98 stretch)")
    ax.grid(False)
    return fig


def plot_ternary(rgb: np.ndarray, elements: Sequence[str], ax: Axes | None = None) -> Figure:
    """Ternary diagram of normalised proportions, symbols in their RGB colour (colour key for the RGB map).

    Args:
        rgb: ``(n, 3)`` RGB values in 0-1 from :func:`rgb_composite`.
        elements: the three element names at the apices (red, green, blue).
        ax: axes to draw on; a new figure is created when ``None``.

    Returns:
        The figure holding the diagram.
    """
    fig, ax = new_axes(ax, figsize=(5.5, 5.0))
    rgb = np.asarray(rgb, dtype=float)
    tx, ty = ternary_xy(ternary_proportions(rgb))
    h = np.sqrt(3) / 2
    ax.plot([0, 1, 0.5, 0], [0, 0, h, 0], color="k", lw=1)
    ax.scatter(tx, ty, c=rgb, s=12, edgecolors="k", linewidths=0.15)
    for (px, py, ha, va), el in zip(((-0.03, -0.03, "right", "top"), (0.5, h + 0.03, "center", "bottom"),
                                     (1.03, -0.03, "left", "top")), elements, strict=True):
        ax.text(px, py, el, ha=ha, va=va, fontsize=11, fontweight="bold")
    ax.set_xlim(-0.12, 1.12)
    ax.set_ylim(-0.1, h + 0.12)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Normalised proportions (RGB key)")
    return fig
