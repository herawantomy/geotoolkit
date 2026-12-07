"""Block model validation: global means, swath plots and grade-tonnage curves.

These are the standard visual and statistical checks that a block model honours its input data:

* **global mean** - the block mean should be close to the *declustered* composite mean (clustered drilling in
  high grade biases the naive mean);
* **swaths** - mean composite and block grades in slices along easting, northing and elevation should follow
  each other (the model is smoother, but trends must match);
* **grade-tonnage** - tonnes and grade above a range of cut-offs, for reporting and comparison between models.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd


def cell_declustering_weights(x: np.ndarray, y: np.ndarray, z: np.ndarray | None,
                              cell_size: float | tuple[float, float, float]) -> np.ndarray:
    """Cell-declustering weights: each occupied cell gets equal total weight; weights average to 1."""
    size = np.broadcast_to(np.asarray(cell_size, dtype=float), (3,))
    cols = [np.floor(np.asarray(x, float) / size[0]), np.floor(np.asarray(y, float) / size[1])]
    if z is not None:
        cols.append(np.floor(np.asarray(z, float) / size[2]))
    cells = pd.Series(list(zip(*cols, strict=True)))
    counts = cells.map(cells.value_counts()).to_numpy(float)
    w = 1.0 / counts
    return w * len(w) / w.sum()


def global_mean_comparison(composites: pd.DataFrame, blocks: pd.DataFrame, grade: str,
                           cell_size: float | tuple[float, float, float] = 50.0) -> pd.DataFrame:
    """Compare naive and declustered composite means with the block mean (relative difference in %)."""
    c = composites.dropna(subset=[grade, "x", "y", "z"])
    w = cell_declustering_weights(c.x, c.y, c.z, cell_size)
    if "length" in c.columns:
        w = w * c["length"].to_numpy(float)
    naive = float(c[grade].mean())
    declus = float(np.average(c[grade], weights=w))
    block = float(blocks[grade].mean())
    rows = [("composites (naive)", len(c), naive), ("composites (declustered)", len(c), declus),
            ("blocks", int(blocks[grade].notna().sum()), block)]
    out = pd.DataFrame(rows, columns=["source", "n", "mean"])
    out["diff_vs_declustered_pct"] = 100.0 * (out["mean"] - declus) / declus if declus else np.nan
    return out


def swath_table(composites: pd.DataFrame, blocks: pd.DataFrame, grade: str, axis: str,
                width: float) -> pd.DataFrame:
    """Mean composite and block grade in slices of ``width`` metres along ``axis`` (``"x"``, ``"y"``, ``"z"``)."""
    if axis not in ("x", "y", "z"):
        raise ValueError("axis must be 'x', 'y' or 'z'")
    c = composites.dropna(subset=[grade, axis])
    b = blocks.dropna(subset=[grade, axis])
    lo = np.floor(min(c[axis].min(), b[axis].min()) / width) * width
    hi = np.ceil(max(c[axis].max(), b[axis].max()) / width) * width + width
    edges = np.arange(lo, hi + 1e-9, width)
    cc = c.groupby(pd.cut(c[axis], edges), observed=False)[grade].agg(["mean", "count"])
    bb = b.groupby(pd.cut(b[axis], edges), observed=False)[grade].agg(["mean", "count"])
    out = pd.DataFrame({"axis": axis, "centre": (edges[:-1] + edges[1:]) / 2.0,
                        "composite_mean": cc["mean"].to_numpy(), "composite_n": cc["count"].to_numpy(),
                        "block_mean": bb["mean"].to_numpy(), "block_n": bb["count"].to_numpy()})
    return out[(out.composite_n > 0) | (out.block_n > 0)].reset_index(drop=True)


def swath_tables(composites: pd.DataFrame, blocks: pd.DataFrame, grade: str,
                 widths: dict[str, float]) -> pd.DataFrame:
    """Swath tables for several axes, e.g. ``widths={"x": 50, "y": 50, "z": 20}``, stacked."""
    return pd.concat([swath_table(composites, blocks, grade, a, w) for a, w in widths.items()], ignore_index=True)


def grade_tonnage(blocks: pd.DataFrame, grade: str, block_volume: float, density: float | str,
                  cutoffs: Iterable[float]) -> pd.DataFrame:
    """Tonnes, mean grade and metal above each cut-off.

    ``density`` is a constant (t/m3) or the name of a density column. Metal is ``tonnes x grade`` in the grade's
    unit times tonnes (e.g. g/t x t = grams; % x t / 100 = tonnes of metal).
    """
    g = blocks[grade].to_numpy(float)
    rho = blocks[density].to_numpy(float) if isinstance(density, str) else np.full(len(g), float(density))
    tonnes = block_volume * rho
    rows = []
    for cut in cutoffs:
        sel = ~np.isnan(g) & (g >= cut)
        t = float(tonnes[sel].sum())
        mean = float(np.average(g[sel], weights=tonnes[sel])) if t > 0 else np.nan
        rows.append({"cutoff": float(cut), "tonnes": t, "grade": mean, "metal": t * mean if t > 0 else 0.0,
                     "n_blocks": int(sel.sum())})
    return pd.DataFrame(rows)
