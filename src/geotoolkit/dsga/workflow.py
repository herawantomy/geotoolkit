"""End-to-end DSGA run driven by a YAML configuration.

Steps: load composites -> select high grade -> decluster -> weighted PCA -> bootstrap cones -> compare with
structures. :meth:`DSGAResult.write` saves the summary, comparison and high-grade points (CSV) and the
stereonet and projection figures (PNG).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from geotoolkit.common import load_config, resolve

from . import analysis, plots
from .orientation import Line, Plane

REQUIRED = ("x", "y", "z")


@dataclass
class DSGASettings:
    """Options of a DSGA run (defaults suit drilling on a ~25 m pattern)."""

    grade: str = "grade"
    grade_unit: str = ""
    percentile: float = 90.0
    decluster_cell: float | tuple[float, float, float] | None = 25.0   # None = no declustering
    decluster_offsets: int = 4
    n_bootstrap: int = 200
    seed: int = 0
    planes: dict[str, Plane] = field(default_factory=dict)
    lines: dict[str, Line] = field(default_factory=dict)

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> DSGASettings:
        """Build settings from a loaded YAML mapping (see ``examples/dsga/config.yaml``)."""
        st = cfg.get("structures", {}) or {}
        cell = cfg.get("decluster_cell", 25.0)
        return cls(grade=cfg.get("grade_column", "grade"), grade_unit=cfg.get("grade_unit", ""),
                   percentile=float(cfg.get("high_grade_percentile", 90.0)),
                   decluster_cell=tuple(cell) if isinstance(cell, list) else cell,
                   decluster_offsets=int(cfg.get("decluster_offsets", 4)),
                   n_bootstrap=int(cfg.get("bootstrap", 200)), seed=int(cfg.get("seed", 0)),
                   planes={k: (float(v[0]), float(v[1])) for k, v in (st.get("planes", {}) or {}).items()},
                   lines={k: (float(v[0]), float(v[1])) for k, v in (st.get("lines", {}) or {}).items()})


@dataclass
class DSGAResult:
    """High-grade selection, weights, principal axes, bootstrap cones and structural comparison."""

    composites: pd.DataFrame
    high_grade: pd.DataFrame
    threshold: float
    shape: analysis.ShapeResult
    raw_shape: analysis.ShapeResult
    bootstrap: dict[str, float]
    comparison: pd.DataFrame
    settings: DSGASettings

    @property
    def summary(self) -> pd.DataFrame:
        """One row per result (declustered and raw) with axes, plane, Flinn k and shape class."""
        rows = []
        for label, shp in (("declustered", self.shape), ("raw", self.raw_shape)):
            rows.append({"weighting": label, "threshold": self.threshold, **shp.to_dict()})
        out = pd.DataFrame(rows)
        for k, v in self.bootstrap.items():
            out.loc[0, k] = v
        return out

    def figures(self) -> dict[str, Figure]:
        st = self.settings
        return {"stereonet": plots.plot_stereonet(self.shape, st.planes, st.lines),
                "projections": plots.plot_projections(self.composites, self.shape, self.threshold, st.grade,
                                                      st.grade_unit)}

    def write(self, folder: str | Path, figures: bool = True, dpi: int = 150) -> dict[str, Path]:
        """Write ``summary.csv``, ``structure_comparison.csv``, ``high_grade_points.csv`` and figures."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        paths = {"summary": folder / "summary.csv", "comparison": folder / "structure_comparison.csv",
                 "high_grade": folder / "high_grade_points.csv"}
        self.summary.to_csv(paths["summary"], index=False)
        self.comparison.to_csv(paths["comparison"], index=False)
        self.high_grade.to_csv(paths["high_grade"], index=False)
        if figures:
            for name, fig in self.figures().items():
                paths[name] = folder / f"{name}.png"
                fig.savefig(paths[name], dpi=dpi)
        return paths


def run_dsga(composites: pd.DataFrame, settings: DSGASettings | None = None) -> DSGAResult:
    """Run DSGA on composites with columns ``x``, ``y``, ``z`` and the grade column."""
    st = settings or DSGASettings()
    missing = [c for c in (*REQUIRED, st.grade) if c not in composites.columns]
    if missing:
        raise ValueError(f"composites are missing columns: {', '.join(missing)}")
    data = composites.dropna(subset=[*REQUIRED, st.grade])
    hg, threshold = analysis.select_high_grade(data, st.grade, st.percentile)
    xyz = hg[list(REQUIRED)].to_numpy(float)
    weights = (np.ones(len(xyz)) if st.decluster_cell is None
               else analysis.decluster_weights(xyz, st.decluster_cell, st.decluster_offsets))
    hg = hg.assign(weight=weights)
    shape = analysis.weighted_pca(xyz, weights)
    boot = (analysis.bootstrap_orientation(xyz, weights, st.n_bootstrap, st.seed) if st.n_bootstrap > 0
            else {})
    comparison = analysis.compare_with_structures(shape, st.planes, st.lines)
    return DSGAResult(data, hg, threshold, shape, analysis.weighted_pca(xyz), boot, comparison, st)


def load_composites(path: str | Path, mapping: Mapping[str, str] | None = None) -> pd.DataFrame:
    """Read composites from CSV and rename source columns to the standard names (``{standard: source}``)."""
    df = pd.read_csv(path)
    if mapping:
        df = df.rename(columns={src: std for std, src in mapping.items() if src in df.columns})
    return df


def run_from_config(config_path: str | Path) -> DSGAResult:
    """Load the composites named in a YAML config and run :func:`run_dsga`.

    Example config (see ``examples/dsga/config.yaml``)::

        composites: composites.csv
        columns: {x: EAST, y: NORTH, z: RL}       # optional {standard: yours}
        grade_column: grade
        grade_unit: g/t
        high_grade_percentile: 90
        decluster_cell: 25                        # m, or [dx, dy, dz]; null = no declustering
        decluster_offsets: 4
        bootstrap: 200
        seed: 7
        structures:
          planes: {bedding: [135, 60]}            # [dip_direction, dip]
          lines: {fold_axis: [65, 30]}            # [trend, plunge]
    """
    cfg = load_config(config_path, required=("composites",))
    composites = load_composites(resolve(cfg, cfg["composites"]), cfg.get("columns"))
    return run_dsga(composites, DSGASettings.from_config(cfg))
