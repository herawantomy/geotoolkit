"""Block grid and an inverse-distance-weighted (IDW) estimator.

IDW is used here as a transparent *baseline*: it checks data, compositing and validation plots, and gives a
reference to compare a kriged model against. It is not a substitute for a properly designed estimate
(domain boundaries, kriging neighbourhood optimisation, change of support).

Errors: :class:`~geotoolkit.common.DataError` when there are no points / samples with coordinates and grade,
for missing columns or text grades, and for a block size or search radius that is not positive.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from geotoolkit.common import DataError, require_columns, require_numeric


@dataclass(frozen=True)
class BlockGrid:
    """Regular, axis-aligned block grid defined by the corner of its first block, block size and counts."""

    xmin: float
    ymin: float
    zmin: float
    dx: float
    dy: float
    dz: float
    nx: int
    ny: int
    nz: int

    @property
    def n_blocks(self) -> int:
        """Total number of blocks (``nx * ny * nz``)."""
        return self.nx * self.ny * self.nz

    @property
    def block_volume(self) -> float:
        """Volume of one block in cubic metres."""
        return self.dx * self.dy * self.dz

    @classmethod
    def from_points(cls, x: np.ndarray, y: np.ndarray, z: np.ndarray,
                    block_size: tuple[float, float, float], padding: float = 0.0) -> BlockGrid:
        """Smallest grid (aligned to whole multiples of the block size) covering the points plus ``padding``.

        Args:
            x: easting of the points in metres.
            y: northing of the points in metres.
            z: elevation of the points in metres.
            block_size: block size ``(dx, dy, dz)`` in metres.
            padding: margin in metres added around the points on every side.

        Returns:
            The covering block grid.

        Raises:
            DataError: a block size is not positive, or no point has finite x, y and z.
        """
        dx, dy, dz = block_size
        if min(dx, dy, dz) <= 0:
            raise DataError(f"block size must be positive, got {tuple(block_size)}")
        pts = [np.asarray(v, dtype=float) for v in (x, y, z)]
        if any(not np.isfinite(v).any() for v in pts):
            raise DataError("no points with finite x, y and z to build a block grid around")
        lo = [float(np.floor((np.nanmin(v) - padding) / d) * d) for v, d in ((x, dx), (y, dy), (z, dz))]
        hi = [float(np.ceil((np.nanmax(v) + padding) / d) * d) for v, d in ((x, dx), (y, dy), (z, dz))]
        n = [max(int(round((h - lw) / d)), 1) for lw, h, d in zip(lo, hi, block_size, strict=True)]
        return cls(lo[0], lo[1], lo[2], float(dx), float(dy), float(dz), n[0], n[1], n[2])

    def centres(self) -> pd.DataFrame:
        """Block centres as a DataFrame with ``i, j, k, x, y, z`` (x fastest).

        Returns:
            One row per block: integer indices ``i, j, k`` and centre coordinates ``x, y, z`` in metres.
        """
        gk, gj, gi = np.meshgrid(np.arange(self.nz), np.arange(self.ny), np.arange(self.nx), indexing="ij")
        i, j, k = gi.ravel(), gj.ravel(), gk.ravel()
        return pd.DataFrame({"i": i, "j": j, "k": k, "x": self.xmin + (i + 0.5) * self.dx,
                             "y": self.ymin + (j + 0.5) * self.dy, "z": self.zmin + (k + 0.5) * self.dz})


def idw_estimate(samples: pd.DataFrame, blocks: pd.DataFrame, grade: str, *, power: float = 2.0,
                 search: tuple[float, float, float] = (100.0, 100.0, 50.0), max_samples: int = 16,
                 min_samples: int = 2, drop_unestimated: bool = True) -> pd.DataFrame:
    """Estimate ``grade`` at block centres by inverse distance weighting.

    Args:
        samples: composites with ``x, y, z`` and the grade column.
        blocks: block centres with ``x, y, z`` (e.g. :meth:`BlockGrid.centres`).
        grade: grade column to estimate.
        power: inverse-distance power.
        search: search ellipsoid radii along x, y and z (axis-aligned). Distances are measured in the space
            scaled by these radii, so the ellipsoid also acts as a simple anisotropy.
        max_samples: maximum samples used per block.
        min_samples: blocks with fewer samples in the search are left unestimated.
        drop_unestimated: drop unestimated blocks instead of returning NaN.

    Returns:
        ``blocks`` with the estimated grade, ``n_samples`` and ``mean_distance`` (anisotropic, 0-1) added.

    Raises:
        DataError: a required column is missing or holds text, no sample has coordinates and grade, or the
            search radii are not three positive numbers.
        ValueError: ``max_samples`` is less than 1.
    """
    require_columns(samples, ("x", "y", "z", grade), "samples")
    require_numeric(samples, ("x", "y", "z", grade), "samples")
    require_columns(blocks, ("x", "y", "z"), "blocks")
    s = samples.dropna(subset=["x", "y", "z", grade])
    if s.empty:
        raise DataError(f"no samples with x, y, z and {grade!r} to estimate from")
    scale = np.asarray(search, dtype=float)
    if scale.shape != (3,) or (scale <= 0).any():
        raise DataError(f"search radii must be three positive numbers, got {tuple(search)}")
    if max_samples < 1:
        raise ValueError("max_samples must be at least 1")
    tree = cKDTree(s[["x", "y", "z"]].to_numpy(float) / scale)
    pts = blocks[["x", "y", "z"]].to_numpy(float) / scale
    k = min(max_samples, len(s))
    dist, idx = tree.query(pts, k=k, distance_upper_bound=1.0)
    dist, idx = dist.reshape(len(pts), k), idx.reshape(len(pts), k)
    found = np.isfinite(dist)
    vals = np.zeros_like(dist)
    vals[found] = s[grade].to_numpy(float)[idx[found]]
    w = np.where(found, 1.0 / np.maximum(dist, 1e-6) ** power, 0.0)
    n = found.sum(axis=1)
    wsum = w.sum(axis=1)
    est = np.where(n >= min_samples, (w * vals).sum(axis=1) / np.where(wsum > 0, wsum, 1.0), np.nan)
    out = blocks.copy()
    out[grade] = est
    out["n_samples"] = n
    out["mean_distance"] = np.where(n > 0, np.where(found, dist, 0.0).sum(axis=1) / np.maximum(n, 1), np.nan)
    return out.dropna(subset=[grade]).reset_index(drop=True) if drop_unestimated else out
