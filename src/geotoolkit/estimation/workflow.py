"""End-to-end estimation-support run from a YAML configuration.

prepare -> composite -> desurvey -> top-cut -> variogram -> IDW baseline -> validation, with every table and
figure written to one output folder. See ``examples/estimation/config.yaml`` for all settings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from geotoolkit.common import DataError, Issue, issues_to_frame, load_config, require_columns, resolve
from geotoolkit.drillhole_qc.io import load_table

from . import plots
from .compositing import composite, metal_content
from .desurvey import desurvey_intervals
from .idw import BlockGrid, idw_estimate
from .prepare import PreparedData, assign_domain, prepare_inputs
from .topcut import apply_topcut, choose_cap, log_probability_data, topcut_table
from .validation import global_mean_comparison, grade_tonnage, swath_tables
from .variogram import SphericalModel, experimental_variogram, fit_spherical

DEFAULTS: dict[str, Any] = {
    "composite": {"length": 2.0, "min_length": None, "residual": "merge"},
    "topcut": {"percentile": 99.0},
    "variogram": {"lag": 10.0, "n_lags": 12, "azimuth": None, "dip": 0.0, "tolerance": 22.5, "bandwidth": None},
    "block_model": {"block_size": [20.0, 20.0, 10.0], "padding": 20.0, "power": 2.0,
                    "search": [100.0, 100.0, 50.0], "max_samples": 16, "min_samples": 2},
    "validation": {"decluster_cell": 50.0, "swath_width": {"x": 50.0, "y": 50.0, "z": 20.0},
                   "density": 2.7, "cutoffs": [0.0, 0.1, 0.25, 0.5, 1.0, 1.5, 2.0]},
}


def _settings(cfg: dict[str, Any], key: str) -> dict[str, Any]:
    return {**DEFAULTS[key], **(cfg.get(key) or {})}


@dataclass
class EstimationResult:
    """Every intermediate product of the run."""

    grade: str
    issues: list[Issue]
    composites: pd.DataFrame
    topcut: pd.DataFrame
    cap: float
    variogram: pd.DataFrame
    model: SphericalModel | None
    grid: BlockGrid
    blocks: pd.DataFrame
    global_mean: pd.DataFrame
    swaths: pd.DataFrame
    grade_tonnage: pd.DataFrame
    summary: dict[str, Any] = field(default_factory=dict)

    def write(self, folder: str | Path) -> dict[str, Path]:
        """Write tables (CSV), figures (PNG) and ``summary.yaml`` into ``folder``.

        Args:
            folder: output folder; created if missing.

        Returns:
            Path of every file written, keyed by product name.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        tables = {"prepare_issues": issues_to_frame(self.issues), "composites": self.composites,
                  "topcut": self.topcut, "variogram": self.variogram, "blocks": self.blocks,
                  "global_mean": self.global_mean, "swaths": self.swaths, "grade_tonnage": self.grade_tonnage}
        paths = {}
        for name, df in tables.items():
            paths[name] = folder / f"{name}.csv"
            df.to_csv(paths[name], index=False)
        g = self.grade
        figures = {
            "log_probability": plots.plot_log_probability(log_probability_data(self.composites[f"{g}_uncut"]),
                                                          g, self.cap),
            "variogram_plot": plots.plot_variogram(self.variogram, self.model, f"{g} composites (capped)"),
            "swath_plot": plots.plot_swaths(self.swaths, g),
            "grade_tonnage_plot": plots.plot_grade_tonnage(self.grade_tonnage, g),
        }
        for name, fig in figures.items():
            paths[name] = folder / f"{name}.png"
            fig.savefig(paths[name], dpi=150)
        paths["summary"] = folder / "summary.yaml"
        with paths["summary"].open("w", encoding="utf-8") as fh:
            yaml.safe_dump(self.summary, fh, sort_keys=False, width=1000)
        return paths


def run_workflow(prepared: PreparedData, cfg: dict[str, Any]) -> EstimationResult:
    """Run every step on prepared tables with settings from a configuration mapping.

    A single hole or a handful of composites still runs: the variogram model is ``None`` when it cannot be
    fitted, and blocks with fewer than ``min_samples`` samples stay unestimated.

    Args:
        prepared: cleaned tables from :func:`prepare_inputs`.
        cfg: configuration mapping with ``grade`` and optional ``domain``, ``composite``, ``topcut``,
            ``variogram``, ``block_model`` and ``validation`` sections.

    Returns:
        Every intermediate product of the run.

    Raises:
        DataError: the grade column is missing, or no composite has coordinates (e.g. assay hole IDs do not
            match the collar table, or every interval was dropped in preparation).
    """
    grade = cfg["grade"]
    dom_col = (cfg.get("domain") or {}).get("column")
    assay = prepared.assay
    require_columns(assay, ("hole_id", "from", "to", grade), "assay")
    if dom_col and prepared.domains is not None:
        assay = assign_domain(assay, prepared.domains, dom_col, out_column=dom_col)
    cs = _settings(cfg, "composite")
    comps = composite(assay, [grade], cs["length"], cs["min_length"], dom_col if dom_col else None, cs["residual"])
    comps = desurvey_intervals(comps, prepared.collar, prepared.survey).dropna(subset=["x", "y", "z", grade])
    if comps.empty:
        raise DataError(f"no {grade} composites with coordinates; check that assay hole IDs match the collar "
                        "table and see the prepare issues for dropped rows")

    ts = _settings(cfg, "topcut")
    rule = {"max_metal_loss_pct": ts["max_metal_loss_pct"]} if ts.get("max_metal_loss_pct") is not None \
        else {"percentile": ts["percentile"]}
    cap = choose_cap(comps[grade], comps["length"], **rule)
    tc = topcut_table(comps[grade], comps["length"], candidates=ts.get("candidates"))
    comps[f"{grade}_uncut"] = comps[grade]
    comps[grade] = apply_topcut(comps[grade], cap)

    vs = _settings(cfg, "variogram")
    exp = experimental_variogram(comps[["x", "y", "z"]].to_numpy(), comps[grade].to_numpy(), vs["lag"],
                                 int(vs["n_lags"]), azimuth=vs["azimuth"], dip=vs["dip"],
                                 tolerance=vs["tolerance"], bandwidth=vs["bandwidth"])
    try:
        model = fit_spherical(exp)
    except (ValueError, RuntimeError):
        model = None

    bs = _settings(cfg, "block_model")
    grid = BlockGrid.from_points(comps.x, comps.y, comps.z, tuple(bs["block_size"]), bs["padding"])
    blocks = idw_estimate(comps, grid.centres(), grade, power=bs["power"], search=tuple(bs["search"]),
                          max_samples=int(bs["max_samples"]), min_samples=int(bs["min_samples"]))

    val = _settings(cfg, "validation")
    gm = global_mean_comparison(comps, blocks, grade, val["decluster_cell"])
    sw = swath_tables(comps, blocks, grade, val["swath_width"])
    gt = grade_tonnage(blocks, grade, grid.block_volume, val["density"], val["cutoffs"])

    summary = {
        "grade": grade, "holes_used": int(comps.hole_id.nunique()), "composites": len(comps),
        "composite_length": cs["length"], "metal_samples": round(metal_content(assay, grade), 3),
        "metal_composites": round(metal_content(comps.assign(**{grade: comps[f"{grade}_uncut"]}), grade), 3),
        "cap": round(cap, 4), "cap_rule": rule,
        "variogram_model": None if model is None else {k: round(v, 4) for k, v in model.to_dict().items()},
        "blocks_estimated": len(blocks), "blocks_in_grid": grid.n_blocks,
        "global_mean": gm.set_index("source")["mean"].round(4).to_dict(),
        "note": "Outputs support, but do not replace, the judgement of a Competent/Qualified Person.",
    }
    return EstimationResult(grade, prepared.issues, comps, tc, cap, exp, model, grid, blocks, gm, sw, gt, summary)


def run_from_config(config_path: str | Path) -> EstimationResult:
    """Load the tables named in a YAML config, prepare them and run the workflow.

    Args:
        config_path: path of the YAML configuration (``tables`` and ``grade`` required).

    Returns:
        Every intermediate product of the run.

    Raises:
        ConfigError: the configuration cannot be read or lacks a required key.
        DataError: a table is missing a required column, or no composite has coordinates.
    """
    cfg = load_config(config_path, required=("tables", "grade"))
    cols = cfg.get("columns", {}) or {}
    tables = cfg["tables"]
    collar = load_table(resolve(cfg, tables["collar"]), "collar", cols.get("collar"))
    survey = load_table(resolve(cfg, tables["survey"]), "survey", cols.get("survey")) if "survey" in tables else None
    assay = load_table(resolve(cfg, tables["assay"]), "assay", cols.get("assay"))
    dom = cfg.get("domain") or {}
    domains = None
    if dom.get("table"):
        domains = load_table(resolve(cfg, tables[dom["table"]]), dom["table"], cols.get(dom["table"]))
    prepared = prepare_inputs(collar, survey, assay, [cfg["grade"]], domains, cfg.get("bounds"))
    return run_workflow(prepared, cfg)
