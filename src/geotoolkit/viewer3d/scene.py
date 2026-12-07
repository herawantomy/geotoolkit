"""Plotly traces for a drillhole / block-model scene and the figure that holds them.

Each layer is one named trace, so the plotly legend switches layers on and off. All grade-coloured layers share
one colour axis (one colour bar, one scale). Plotly is an optional dependency, imported only when a scene is
built.
"""

from __future__ import annotations

from collections.abc import Sequence
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd

from geotoolkit.estimation.desurvey import desurvey_depths

COLORAXIS = "coloraxis"


def require_plotly() -> ModuleType:
    """Return ``plotly.graph_objects`` or raise a clear error telling how to install it.

    Returns:
        The ``plotly.graph_objects`` module.

    Raises:
        ImportError: plotly is not installed.
    """
    try:
        return import_module("plotly.graph_objects")
    except ImportError as exc:                     # pragma: no cover - depends on the environment
        raise ImportError("the 3D viewer needs plotly: pip install 'geotoolkit[viewer]'") from exc


def _with_gaps(blocks: Sequence[np.ndarray]) -> np.ndarray:
    """Concatenate 1-D arrays with a NaN after each, so plotly draws them as separate lines."""
    return np.concatenate([np.append(b, np.nan) for b in blocks]) if blocks else np.array([])


def hole_paths(collar: pd.DataFrame, survey: pd.DataFrame | None, step: float = 5.0) -> pd.DataFrame:
    """Desurveyed points every ``step`` metres down each hole (``hole_id, depth, x, y, z``).

    Args:
        collar: collar table with ``hole_id``, ``x``, ``y``, ``z`` (m) and ``max_depth`` (m).
        survey: downhole survey table (depth in m, azimuth and dip in degrees); ``None`` uses the collar
            orientation.
        step: spacing of the points along the hole (m).

    Returns:
        One row per point with ``hole_id``, ``depth`` (m) and ``x``, ``y``, ``z`` (m).
    """
    holes, depths = [], []
    for h, md in zip(collar["hole_id"], collar["max_depth"], strict=True):
        d = np.append(np.arange(0.0, float(md), step), float(md))
        holes += [h] * len(d)
        depths.append(d)
    return desurvey_depths(collar, survey, holes, np.concatenate(depths) if depths else [])


def trace_lines(collar: pd.DataFrame, survey: pd.DataFrame | None, name: str = "Drillhole traces") -> Any:
    """Grey hole paths from collar to end of hole.

    Args:
        collar: collar table (see :func:`hole_paths`).
        survey: downhole survey table, or ``None``.
        name: legend name of the layer.

    Returns:
        A plotly ``Scatter3d`` trace.
    """
    go = require_plotly()
    p = hole_paths(collar, survey)
    groups = [g for _, g in p.groupby("hole_id", sort=False)]
    return go.Scatter3d(x=_with_gaps([g.x.to_numpy() for g in groups]), y=_with_gaps([g.y.to_numpy() for g in groups]),
                        z=_with_gaps([g.z.to_numpy() for g in groups]), mode="lines", name=name,
                        line={"color": "#7f7f7f", "width": 2}, hoverinfo="skip")


def interval_lines(intervals: pd.DataFrame, collar: pd.DataFrame, survey: pd.DataFrame | None, field: str,
                   name: str | None = None) -> Any:
    """Intervals drawn as line segments coloured by ``field`` (one constant colour per interval).

    Args:
        intervals: interval table with ``hole_id``, ``from``, ``to`` (m) and ``field``.
        collar: collar table (see :func:`hole_paths`).
        survey: downhole survey table, or ``None``.
        field: column that colours the intervals (e.g. Au in g/t).
        name: legend name; default ``Intervals (<field>)``.

    Returns:
        A plotly ``Scatter3d`` trace on the shared colour axis.
    """
    go = require_plotly()
    iv = intervals.dropna(subset=[field]).reset_index(drop=True)
    top = desurvey_depths(collar, survey, iv["hole_id"], iv["from"])
    bot = desurvey_depths(collar, survey, iv["hole_id"], iv["to"])
    ok = top[["x", "y", "z"]].notna().all(axis=1).to_numpy()
    iv, top, bot = iv[ok], top[ok], bot[ok]
    n = len(iv)

    def triple(a: np.ndarray, b: np.ndarray) -> np.ndarray:        # from, to, gap for every interval
        return np.column_stack([a, b, np.full(n, np.nan)]).ravel()

    g = iv[field].to_numpy(float)
    text = [f"{h}<br>{f:g}-{t:g} m<br>{field} = {v:.3g}" for h, f, t, v in
            zip(iv["hole_id"], iv["from"], iv["to"], g, strict=True)]
    return go.Scatter3d(
        x=triple(top.x.to_numpy(), bot.x.to_numpy()), y=triple(top.y.to_numpy(), bot.y.to_numpy()),
        z=triple(top.z.to_numpy(), bot.z.to_numpy()), mode="lines", name=name or f"Intervals ({field})",
        line={"color": triple(g, g), "coloraxis": COLORAXIS, "width": 8},
        text=np.repeat(np.array(text, dtype=object), 3), hovertemplate="%{text}<extra></extra>")


def collar_markers(collar: pd.DataFrame, labels: bool = True, name: str = "Collars") -> Any:
    """Collar positions, optionally labelled with the hole ID.

    Args:
        collar: collar table with ``hole_id``, ``x``, ``y``, ``z`` (m).
        labels: show the hole ID next to each collar.
        name: legend name of the layer.

    Returns:
        A plotly ``Scatter3d`` trace.
    """
    go = require_plotly()
    return go.Scatter3d(x=collar.x, y=collar.y, z=collar.z, mode="markers+text" if labels else "markers",
                        text=collar.hole_id, textposition="top center", name=name,
                        marker={"size": 4, "color": "#000000", "symbol": "diamond"},
                        hovertemplate="%{text}<br>x=%{x:.1f}<br>y=%{y:.1f}<br>z=%{z:.1f}<extra></extra>")


def block_points(blocks: pd.DataFrame, field: str, cutoff: float | None = None, size: float = 3.0,
                 name: str | None = None) -> Any:
    """Block centres as markers coloured by ``field``, keeping blocks at or above ``cutoff``.

    Args:
        blocks: block table with ``x``, ``y``, ``z`` (m, block centres) and ``field``.
        field: column that colours the blocks.
        cutoff: keep blocks with ``field`` at or above this value; ``None`` keeps all.
        size: marker size (pixels).
        name: legend name; default ``Blocks (<field> >= <cut-off>)``.

    Returns:
        A plotly ``Scatter3d`` trace on the shared colour axis.
    """
    go = require_plotly()
    b = _above(blocks, field, cutoff)
    return go.Scatter3d(x=b.x, y=b.y, z=b.z, mode="markers", name=name or _block_name(field, cutoff),
                        marker={"size": size, "color": b[field], "coloraxis": COLORAXIS, "opacity": 0.8},
                        hovertemplate=f"{field} = %{{marker.color:.3g}}<br>x=%{{x:.0f}} y=%{{y:.0f}} "
                                      "z=%{z:.0f}<extra>block</extra>")


# corner offsets of a unit cube and its 12 triangles
_CORNERS = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]]) - 0.5
_TRIS = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
                  [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])


def block_cubes(blocks: pd.DataFrame, field: str, block_size: tuple[float, float, float],
                cutoff: float | None = None, max_blocks: int = 20000, opacity: float = 1.0,
                name: str | None = None) -> Any:
    """Blocks drawn as solid cubes (one Mesh3d) coloured by ``field``.

    Args:
        blocks: block table with ``x``, ``y``, ``z`` (m, block centres) and ``field``.
        field: column that colours the blocks.
        block_size: block dimensions ``(dx, dy, dz)`` in metres.
        cutoff: keep blocks with ``field`` at or above this value; ``None`` keeps all.
        max_blocks: largest number of blocks drawn.
        opacity: cube opacity, 0-1.
        name: legend name; default ``Blocks (<field> >= <cut-off>)``.

    Returns:
        A plotly ``Mesh3d`` trace on the shared colour axis.

    Raises:
        ValueError: more than ``max_blocks`` blocks are above the cut-off; raise the cut-off or use
            :func:`block_points`.
    """
    go = require_plotly()
    b = _above(blocks, field, cutoff)
    if len(b) > max_blocks:
        raise ValueError(f"{len(b)} blocks above cut-off exceed max_blocks={max_blocks}; "
                         "raise the cut-off or use block points")
    centres = b[["x", "y", "z"]].to_numpy(float)
    verts = (centres[:, None, :] + _CORNERS[None, :, :] * np.asarray(block_size, float)).reshape(-1, 3)
    tris = (_TRIS[None, :, :] + 8 * np.arange(len(b))[:, None, None]).reshape(-1, 3)
    return go.Mesh3d(x=verts[:, 0], y=verts[:, 1], z=verts[:, 2], i=tris[:, 0], j=tris[:, 1], k=tris[:, 2],
                     intensity=np.repeat(b[field].to_numpy(float), 8), coloraxis=COLORAXIS, opacity=opacity,
                     flatshading=True, name=name or _block_name(field, cutoff), showlegend=True,
                     hovertemplate=f"{field} = %{{intensity:.3g}}<extra>block</extra>")


def surface_grid(points: pd.DataFrame, name: str = "Surface", opacity: float = 0.5) -> Any:
    """Surface from a regular grid of ``x, y, z`` points (e.g. a DTM exported as XYZ).

    Args:
        points: grid points with ``x``, ``y``, ``z`` (m).
        name: legend name of the layer.
        opacity: surface opacity, 0-1.

    Returns:
        A plotly ``Surface`` trace.
    """
    go = require_plotly()
    grid = points.pivot_table(index="y", columns="x", values="z")
    return go.Surface(x=grid.columns.to_numpy(), y=grid.index.to_numpy(), z=grid.to_numpy(), name=name,
                      opacity=opacity, colorscale=[[0, "#c8b89a"], [1, "#8c7b5e"]], showscale=False,
                      showlegend=True, hovertemplate="z=%{z:.1f}<extra>" + name + "</extra>")


def _above(blocks: pd.DataFrame, field: str, cutoff: float | None) -> pd.DataFrame:
    b = blocks.dropna(subset=[field])
    return b if cutoff is None else b[b[field] >= cutoff]


def _block_name(field: str, cutoff: float | None) -> str:
    return f"Blocks ({field})" if cutoff is None else f"Blocks ({field} >= {cutoff:g})"


def build_figure(traces: Sequence[Any], field: str, *, title: str = "", colorscale: str = "Viridis",
                 color_range: tuple[float, float] | None = None, vertical_exaggeration: float = 1.0) -> Any:
    """Assemble traces into one figure with a shared colour axis and true-scale 3D axes.

    Args:
        traces: plotly traces (layers).
        field: name shown on the colour bar.
        title: figure title.
        colorscale: plotly colour scale name.
        color_range: ``(min, max)`` of the colour axis; ``None`` lets plotly choose.
        vertical_exaggeration: factor applied to the vertical axis (1 = true scale).

    Returns:
        A plotly ``Figure``.
    """
    go = require_plotly()
    fig = go.Figure(data=list(traces))
    # colour bar on the right, layer legend on the left, so they never overlap
    axis: dict[str, Any] = {"colorscale": colorscale,
                            "colorbar": {"title": {"text": field}, "x": 1.0, "xanchor": "left", "len": 0.75}}
    if color_range is not None:
        axis["cmin"], axis["cmax"] = color_range
    scene: dict[str, Any] = {"xaxis_title": "x (east)", "yaxis_title": "y (north)", "zaxis_title": "z (elevation)"}
    if vertical_exaggeration == 1.0:
        scene["aspectmode"] = "data"
    else:
        scene.update(aspectmode="manual", aspectratio=_aspect(fig, vertical_exaggeration))
    fig.update_layout(title={"text": title}, coloraxis=axis, scene=scene,
                      legend={"itemsizing": "constant", "x": 0.0, "xanchor": "left", "y": 0.98, "yanchor": "top",
                              "bgcolor": "rgba(255,255,255,0.75)", "title": {"text": "Layers (click to hide)"}},
                      margin={"l": 0, "r": 60, "t": 40, "b": 0})
    return fig


def _aspect(fig: Any, vex: float) -> dict[str, float]:
    """Aspect ratio for a manual scene with vertical exaggeration ``vex``."""
    xs: list[np.ndarray] = []
    ys: list[np.ndarray] = []
    zs: list[np.ndarray] = []
    for t in fig.data:
        for arr, key in ((xs, "x"), (ys, "y"), (zs, "z")):
            v = getattr(t, key, None)
            if v is not None:
                arr.append(np.asarray(v, dtype=float).ravel())
    span = [float(np.nanmax(np.concatenate(a)) - np.nanmin(np.concatenate(a))) or 1.0 for a in (xs, ys, zs)]
    m = max(span)
    return {"x": span[0] / m, "y": span[1] / m, "z": span[2] * vex / m}


DEFAULT_DIV_ID = "geotoolkit-viewer"


def write_html(fig: Any, path: str | Path, div_id: str = DEFAULT_DIV_ID) -> Path:
    """Write a standalone HTML file (plotly.js embedded, works offline).

    ``div_id`` is the id of the plot ``<div>``. It is fixed (plotly would otherwise use a random UUID), so the
    same inputs and environment give a byte-identical HTML file.

    Args:
        fig: plotly figure.
        path: output HTML file; parent folders are created.
        div_id: id of the plot ``<div>``.

    Returns:
        Path of the written HTML file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(path, include_plotlyjs=True, full_html=True, div_id=div_id)
    return path


def default_color_range(values: pd.Series, low: float = 2.0, high: float = 98.0) -> tuple[float, float]:
    """Robust colour range from percentiles, so a few extreme grades do not wash out the scale.

    Args:
        values: values to scale (text and NaN are ignored).
        low: lower percentile (%).
        high: upper percentile (%).

    Returns:
        ``(min, max)`` of the colour range; ``(0, 1)`` when there are no numeric values.
    """
    v = pd.to_numeric(values, errors="coerce").dropna().to_numpy()
    if len(v) == 0:
        return (0.0, 1.0)
    lo, hi = np.percentile(v, [low, high])
    return (float(lo), float(hi if hi > lo else lo + 1.0))
