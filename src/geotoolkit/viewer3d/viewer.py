"""Build a standalone 3D viewer HTML from tables in memory or from a YAML configuration.

One generic viewer replaces per-project viewers: everything project-specific (tables, colour field, cut-off,
layers, output path) lives in the configuration. The result is a single HTML file - no server, no database,
no network access needed to open it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from geotoolkit.common import load_config, resolve
from geotoolkit.drillhole_qc.io import load_table
from geotoolkit.estimation.prepare import clean_collar, clean_intervals, clean_survey

from . import scene


def build_viewer(collar: pd.DataFrame, survey: pd.DataFrame | None, intervals: pd.DataFrame | None,
                 color_field: str, *, blocks: pd.DataFrame | None = None, cutoff: float | None = None,
                 block_style: str = "points", block_size: tuple[float, float, float] | None = None,
                 surface: pd.DataFrame | None = None, surface_opacity: float = 0.5, title: str = "",
                 colorscale: str = "Viridis", color_range: tuple[float, float] | None = None,
                 collar_labels: bool = True, vertical_exaggeration: float = 1.0) -> Any:
    """Return a plotly Figure with hole traces, coloured intervals, collars and optional blocks and surface.

    Layer (legend) names: ``Drillhole traces``, ``Intervals (<field>)``, ``Collars``,
    ``Blocks (<field> >= <cut-off>)`` and ``Surface``.

    Args:
        collar: collar table with ``hole_id``, ``x``, ``y``, ``z`` (m) and ``max_depth`` (m).
        survey: downhole survey table (depth in m, azimuth and dip in degrees), or ``None``.
        intervals: interval table with ``hole_id``, ``from``, ``to`` (m) and ``color_field``, or ``None``.
        color_field: column that colours intervals and blocks (e.g. Au in g/t).
        blocks: block table with ``x``, ``y``, ``z`` (m, block centres) and ``color_field``, or ``None``.
        cutoff: draw only blocks with ``color_field`` at or above this value.
        block_style: ``"points"`` or ``"cubes"``.
        block_size: block dimensions ``(dx, dy, dz)`` in metres; needed for cubes.
        surface: grid points ``x``, ``y``, ``z`` (m) of a surface, or ``None``.
        surface_opacity: surface opacity, 0-1.
        title: figure title.
        colorscale: plotly colour scale name.
        color_range: ``(min, max)`` of the colour axis; default from the 2nd-98th percentiles of the data.
        collar_labels: label collars with the hole ID.
        vertical_exaggeration: factor applied to the vertical axis (1 = true scale).

    Returns:
        A plotly ``Figure``.

    Raises:
        ValueError: ``block_style`` is ``"cubes"`` without ``block_size``, or is not ``"points"`` or ``"cubes"``.
    """
    traces = [scene.trace_lines(collar, survey)]
    if intervals is not None:
        traces.append(scene.interval_lines(intervals, collar, survey, color_field))
    traces.append(scene.collar_markers(collar, collar_labels))
    if blocks is not None:
        if block_style == "cubes":
            if block_size is None:
                raise ValueError("block_size is needed to draw blocks as cubes")
            traces.append(scene.block_cubes(blocks, color_field, block_size, cutoff))
        elif block_style == "points":
            traces.append(scene.block_points(blocks, color_field, cutoff))
        else:
            raise ValueError("block_style must be 'points' or 'cubes'")
    if surface is not None:
        traces.append(scene.surface_grid(surface, opacity=surface_opacity))
    if color_range is None:
        values = [] if intervals is None else [intervals[color_field]]
        values += [] if blocks is None else [blocks[color_field]]
        color_range = scene.default_color_range(pd.concat(values)) if values else None
    return scene.build_figure(traces, color_field, title=title, colorscale=colorscale, color_range=color_range,
                              vertical_exaggeration=vertical_exaggeration)


def _clean(collar: pd.DataFrame, survey: pd.DataFrame | None, intervals: pd.DataFrame | None, field: str,
           bounds: dict[str, float] | None) -> tuple[pd.DataFrame, pd.DataFrame | None, pd.DataFrame | None]:
    """Drop rows that cannot be drawn (same rules as :func:`geotoolkit.estimation.prepare_inputs`)."""
    collar, _ = clean_collar(collar, bounds)
    if survey is not None:
        survey, _ = clean_survey(survey[survey.hole_id.isin(collar.hole_id)], collar)
    if intervals is not None:
        intervals, _ = clean_intervals(intervals, collar, "intervals", [field])
    return collar, survey, intervals


def build_viewer_from_config(config_path: str | Path, output: str | Path | None = None,
                             div_id: str = scene.DEFAULT_DIV_ID) -> Path:
    """Build the viewer described by a YAML config and write it; returns the HTML path.

    ``div_id`` (default ``geotoolkit-viewer``) is the fixed id of the plot element, so rebuilds are identical.

    Example (see ``examples/viewer3d/config.yaml``)::

        title: Synthetic drilling programme
        tables: {collar: ../data/collar.csv, survey: ../data/survey.csv, intervals: ../data/assay.csv}
        color_field: Au
        cutoff: 0.5
        blocks: {path: data/blocks.csv, style: points}
        surface: {path: data/topography.csv, opacity: 0.4}
        output: output/viewer.html

    Args:
        config_path: path of the YAML configuration.
        output: output HTML path; default the ``output`` key of the config (or ``viewer.html``).
        div_id: id of the plot ``<div>``.

    Returns:
        Path of the written HTML file.
    """
    cfg = load_config(config_path, required=("tables", "color_field"))
    cols = cfg.get("columns", {}) or {}
    tables = cfg["tables"]
    field = cfg["color_field"]
    collar = load_table(resolve(cfg, tables["collar"]), "collar", cols.get("collar"))
    survey = load_table(resolve(cfg, tables["survey"]), "survey", cols.get("survey")) if "survey" in tables else None
    intervals = None
    if "intervals" in tables:
        intervals = load_table(resolve(cfg, tables["intervals"]), "assay", cols.get("intervals"))
    if cfg.get("clean", True):
        collar, survey, intervals = _clean(collar, survey, intervals, field, cfg.get("bounds"))
    blk = cfg.get("blocks") or {}
    blocks = pd.read_csv(resolve(cfg, blk["path"])) if blk.get("path") else None
    srf = cfg.get("surface") or {}
    surface = pd.read_csv(resolve(cfg, srf["path"])) if srf.get("path") else None
    fig = build_viewer(collar, survey, intervals, field, blocks=blocks, cutoff=cfg.get("cutoff"),
                       block_style=blk.get("style", "points"),
                       block_size=tuple(blk["block_size"]) if blk.get("block_size") else None,
                       surface=surface, surface_opacity=float(srf.get("opacity", 0.5)), title=cfg.get("title", ""),
                       colorscale=cfg.get("colorscale", "Viridis"),
                       color_range=tuple(cfg["color_range"]) if cfg.get("color_range") else None,
                       collar_labels=bool(cfg.get("collar_labels", True)),
                       vertical_exaggeration=float(cfg.get("vertical_exaggeration", 1.0)))
    out = Path(output) if output is not None else resolve(cfg, cfg.get("output", "viewer.html"))
    return scene.write_html(fig, out, div_id=div_id)
