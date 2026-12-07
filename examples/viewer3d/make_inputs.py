"""Regenerate the viewer example inputs (block model and topography) from the synthetic dataset.

Run from the repository root:  python examples/viewer3d/make_inputs.py

* ``data/blocks.csv``     - IDW baseline blocks of the estimation example with Au >= 0.1 g/t
* ``data/topography.csv`` - 25 m grid of a plane fitted to the collar elevations
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from geotoolkit.estimation import run_from_config

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def make_blocks(out: Path) -> pd.DataFrame:
    result = run_from_config(ROOT / "examples" / "estimation" / "config.yaml")
    blocks = result.blocks.loc[result.blocks.Au >= 0.1, ["x", "y", "z", "Au"]].round(3)
    blocks.to_csv(out, index=False)
    return blocks


def make_topography(out: Path, spacing: float = 25.0) -> pd.DataFrame:
    collar = pd.read_csv(ROOT / "examples" / "data" / "collar.csv").dropna(subset=["z"])
    collar = collar[(collar.x < 3000) & (collar.y < 7000)]
    a = np.column_stack([np.ones(len(collar)), collar.x, collar.y])
    coef, *_ = np.linalg.lstsq(a, collar.z, rcond=None)
    xs = np.arange(1050.0, 2150.0 + 1, spacing)
    ys = np.arange(5250.0, 6050.0 + 1, spacing)
    gx, gy = np.meshgrid(xs, ys)
    topo = pd.DataFrame({"x": gx.ravel(), "y": gy.ravel()})
    topo["z"] = (coef[0] + coef[1] * topo.x + coef[2] * topo.y).round(2)
    topo.to_csv(out, index=False)
    return topo


if __name__ == "__main__":
    (HERE / "data").mkdir(exist_ok=True)
    make_blocks(HERE / "data" / "blocks.csv")
    make_topography(HERE / "data" / "topography.csv")
