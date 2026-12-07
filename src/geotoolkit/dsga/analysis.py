"""Deposit-scale structural-grade analysis (DSGA): the shape and orientation of high grade from drill data.

The idea: high-grade samples are not scattered at random; they outline the ore shoots, and ore shoots are
controlled by structure (a dilational fault bend, a fold hinge, a favourable bed, the intersection of two
planes). Treat the high-grade composites as a 3D point cloud, remove the drilling bias, and measure the shape
of the cloud with a principal component analysis:

1. :func:`select_high_grade` - composites at or above a grade percentile.
2. :func:`decluster_weights` - cell declustering: each occupied 3D cell carries the same total weight, so
   closely drilled ground does not dominate the shape. Averaging over shifted grid origins removes the
   dependence on where the grid starts.
3. :func:`weighted_pca` - eigen-decomposition of the weighted covariance matrix of the coordinates. The
   eigenvectors are the principal axes ``a >= b >= c``:

   * ``a`` (largest variance) is the **shoot axis** -> trend / plunge;
   * ``c`` (smallest variance) is the pole of the **best-fit plane** -> dip direction / dip;
   * the eigenvalues give the axis ratios and the **Flinn k-value**
     ``k = (a/b - 1) / (b/c - 1)``: ``k > 1`` prolate (rod / pipe-like shoot), ``k < 1`` oblate (lens / sheet).

4. :func:`bootstrap_orientation` - confidence cones of the axes by resampling the high-grade points.
5. :func:`compare_with_structures` - angles between the grade geometry and measured structures (bedding,
   foliation, faults, fold axes, lineations), which is what makes the result a structural interpretation.

Errors: :class:`~geotoolkit.common.DataError` is raised for a missing or text grade column, no finite grades,
fewer than four high-grade points, non-finite coordinates or weights, and point clouds whose shape is undefined
(all points at one position, or all on one line so the best-fit plane has no orientation). A planar cloud is
valid: it is a perfect sheet (Flinn k = 0).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from geotoolkit.common import DataError, require_columns, require_numeric

from .orientation import (
    Line,
    Plane,
    angle_between_lines,
    angle_between_planes,
    angle_line_to_plane,
    pitch,
    pole_to_plane,
    vector_to_line,
)

# ------------------------------------------------------------------------------------- selection / weights


def select_high_grade(df: pd.DataFrame, grade: str = "grade", percentile: float = 90.0
                      ) -> tuple[pd.DataFrame, float]:
    """Rows with ``grade`` at or above the given percentile of the finite grades; returns ``(rows, threshold)``.

    Args:
        df: composites table.
        grade: name of the grade column (e.g. g/t or %).
        percentile: grade percentile used as the threshold, in [0, 100).

    Returns:
        ``(rows, threshold)``: the high-grade rows and the threshold grade (units of the grade column).

    Raises:
        ValueError: ``percentile`` is outside [0, 100).
        DataError: the grade column is missing, holds text, or has no finite values.
    """
    if not 0 <= percentile < 100:
        raise ValueError("percentile must be in [0, 100)")
    require_columns(df, (grade,), "composites")
    require_numeric(df, (grade,), "composites")
    g = pd.to_numeric(df[grade], errors="coerce")
    if not np.isfinite(g).any():
        raise DataError(f"composites have no finite values in grade column {grade!r}")
    threshold = float(np.nanpercentile(g, percentile))
    return df[g >= threshold], threshold


def decluster_weights(xyz: np.ndarray, cell: float | Sequence[float], n_offsets: int = 1) -> np.ndarray:
    """Cell declustering weights (mean 1).

    Each point gets ``1 / (number of points in its cell)``; the result is averaged over ``n_offsets`` grid
    origins shifted along the cell diagonal by ``i / n_offsets`` of a cell, then scaled to mean 1.

    Args:
        xyz: ``(n, 3)`` array of coordinates (m).
        cell: cell size (m), one value or ``(dx, dy, dz)``.
        n_offsets: number of shifted grid origins to average over (at least 1).

    Returns:
        Array of ``n`` weights with mean 1.

    Raises:
        DataError: ``xyz`` is empty or not an ``(n, 3)`` array.
        ValueError: a cell size is not positive or ``n_offsets`` is below 1.
    """
    xyz = np.asarray(xyz, dtype=float)
    if xyz.ndim != 2 or xyz.shape[1] != 3 or len(xyz) == 0:
        raise DataError("decluster_weights needs a non-empty (n, 3) array of coordinates")
    size = np.broadcast_to(np.asarray(cell, dtype=float), (3,))
    if (size <= 0).any():
        raise ValueError("cell size must be positive")
    if n_offsets < 1:
        raise ValueError("n_offsets must be at least 1")
    origin = xyz.min(axis=0)
    w = np.zeros(len(xyz))
    for i in range(n_offsets):
        keys = np.floor((xyz - origin + size * i / n_offsets) / size).astype(np.int64)
        _, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
        w += 1.0 / counts[inverse.ravel()]
    return w / w.mean()


# --------------------------------------------------------------------------------------------- shape / PCA


def flinn_k(eigenvalues: Sequence[float] | np.ndarray) -> float:
    """Flinn k-value from covariance eigenvalues (axis lengths are proportional to their square roots).

    Args:
        eigenvalues: the three covariance eigenvalues (any order; m^2).

    Returns:
        Flinn k-value: ``inf`` for a rod, 0 for a perfect sheet.
    """
    a, b, c = np.sqrt(np.maximum(np.sort(np.asarray(eigenvalues, float))[::-1], 0.0))
    if b <= 0:                         # a rod: only one axis has length
        return float("inf")
    if c <= 0:                         # a perfect sheet: b / c is infinite, so k -> 0
        return 0.0
    if b / c - 1.0 <= 1e-12:
        return float("inf")
    return float((a / b - 1.0) / (b / c - 1.0))


def shape_class(k: float, tolerance: float = 0.25) -> str:
    """``"prolate"`` (k > 1 + tol), ``"oblate"`` (k < 1 - tol) or ``"triaxial"`` (k close to 1).

    Args:
        k: Flinn k-value.
        tolerance: half-width of the band around 1 that counts as triaxial.

    Returns:
        ``"prolate"``, ``"oblate"`` or ``"triaxial"``.
    """
    if k > 1.0 + tolerance:
        return "prolate"
    if k < 1.0 - tolerance:
        return "oblate"
    return "triaxial"


@dataclass(frozen=True)
class ShapeResult:
    """Principal axes of a (weighted) 3D point cloud.

    Attributes:
        centroid: weighted mean position ``(east, north, up)``.
        eigenvalues: variances along ``a``, ``b``, ``c`` (descending).
        axes: 3x3 matrix, columns are the unit vectors ``a``, ``b``, ``c``.
        n_points: number of points used.
    """

    centroid: np.ndarray
    eigenvalues: np.ndarray
    axes: np.ndarray
    n_points: int

    @property
    def long_axis(self) -> Line:
        """Trend / plunge of ``a`` (the shoot axis)."""
        return vector_to_line(self.axes[:, 0])

    @property
    def intermediate_axis(self) -> Line:
        """Trend / plunge of ``b`` (the intermediate axis, in the best-fit plane)."""
        return vector_to_line(self.axes[:, 1])

    @property
    def short_axis(self) -> Line:
        """Trend / plunge of ``c`` (the pole of the best-fit plane)."""
        return vector_to_line(self.axes[:, 2])

    @property
    def plane(self) -> Plane:
        """Dip direction / dip of the best-fit plane (contains ``a`` and ``b``)."""
        return pole_to_plane(*self.short_axis)

    @property
    def semi_axes(self) -> np.ndarray:
        """Semi-axes (m) of the uniform ellipsoid with the same covariance: ``sqrt(5 * eigenvalue)``."""
        return np.sqrt(5.0 * np.maximum(self.eigenvalues, 0.0))

    @property
    def flinn_k(self) -> float:
        """Flinn k-value of the cloud (> 1 prolate, < 1 oblate)."""
        return flinn_k(self.eigenvalues)

    @property
    def shape(self) -> str:
        """Shape class from the Flinn k-value: ``"prolate"``, ``"oblate"`` or ``"triaxial"``."""
        return shape_class(self.flinn_k)

    @property
    def pitch(self) -> float:
        """Pitch of the shoot axis in the best-fit plane (degrees from strike, right-hand rule)."""
        return pitch(self.long_axis, self.plane)

    def to_dict(self) -> dict[str, float | int | str]:
        """Flat summary for tables and reports.

        Returns:
            Mapping of axis trends / plunges and plane orientation (degrees), pitch (degrees), semi-axes (m), axis
            ratios, Flinn k, shape class and centroid coordinates (m).
        """
        (at, ap), (bt, bp), (ct, cp) = self.long_axis, self.intermediate_axis, self.short_axis
        dd, dip = self.plane
        a, b, c = self.semi_axes
        return {"n_points": self.n_points, "long_axis_trend": at, "long_axis_plunge": ap,
                "intermediate_axis_trend": bt, "intermediate_axis_plunge": bp, "pole_trend": ct,
                "pole_plunge": cp, "plane_dip_direction": dd, "plane_dip": dip, "pitch": self.pitch,
                "semi_axis_a_m": a, "semi_axis_b_m": b, "semi_axis_c_m": c, "a_b": a / b, "b_c": b / c,
                "flinn_k": self.flinn_k, "shape": self.shape, "centroid_x": float(self.centroid[0]),
                "centroid_y": float(self.centroid[1]), "centroid_z": float(self.centroid[2])}


def weighted_pca(xyz: np.ndarray, weights: np.ndarray | None = None) -> ShapeResult:
    """Principal axes of a 3D point cloud from the eigen-decomposition of its weighted covariance matrix.

    Args:
        xyz: ``(n, 3)`` array of coordinates (m), at least 4 points.
        weights: one non-negative weight per point; ``None`` gives equal weights.

    Returns:
        The principal axes, eigenvalues and centroid as a :class:`ShapeResult`.

    Raises:
        DataError: fewer than 4 points, non-finite coordinates or weights, negative weights, or a degenerate
            cloud (all points at one position, or collinear so that the best-fit plane is undefined).
    """
    xyz = np.asarray(xyz, dtype=float)
    if xyz.ndim != 2 or xyz.shape[1] != 3:
        raise DataError(f"need an (n, 3) array of coordinates, got shape {xyz.shape}")
    if len(xyz) < 4:
        raise DataError(f"need at least 4 points for a 3D shape, got {len(xyz)}; lower the high-grade "
                        "percentile or add data")
    if not np.isfinite(xyz).all():
        raise DataError("coordinates contain NaN or infinite values; drop those rows first")
    w = np.ones(len(xyz)) if weights is None else np.asarray(weights, dtype=float)
    if w.shape != (len(xyz),) or not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise DataError("weights must be finite and non-negative, one per point, with a positive sum")
    w = w / w.sum()
    centroid = w @ xyz
    d = xyz - centroid
    if np.abs(d).max() <= 1e-12 * max(1.0, float(np.abs(xyz).max())):
        raise DataError("all points are at the same position (zero variance); the shape is undefined")
    cov = (d * w[:, None]).T @ d
    vals, vecs = np.linalg.eigh(cov)
    order = np.argsort(vals)[::-1]
    vals, vecs = vals[order], vecs[:, order]
    if vals[1] <= 1e-12 * vals[0]:
        raise DataError("all points lie on one line (rank-1 covariance); the best-fit plane is undefined")
    return ShapeResult(centroid, vals, vecs, len(xyz))


# ------------------------------------------------------------------------------------------- uncertainty


def bootstrap_orientation(xyz: np.ndarray, weights: np.ndarray | None = None, n: int = 200, seed: int = 0,
                          confidence: float = 95.0) -> dict[str, float]:
    """Bootstrap confidence cones (degrees) for the shoot axis, the plane pole and the Flinn k-value.

    The points (with their weights) are resampled with replacement ``n`` times; each resample's axes are
    compared with the full-data axes. The cone is the ``confidence`` percentile of the angular deviation.
    Resamples whose shape is undefined (e.g. too few distinct points drawn) are skipped; if every resample is
    skipped the cones are NaN.

    Args:
        xyz: ``(n, 3)`` array of coordinates (m).
        weights: one weight per point; ``None`` gives equal weights.
        n: number of bootstrap resamples.
        seed: random seed.
        confidence: confidence level (%).

    Returns:
        Mapping with ``long_axis_cone`` and ``pole_cone`` (degrees), ``flinn_k_low``, ``flinn_k_high``,
        ``n_bootstrap`` and ``confidence``.

    Raises:
        DataError: the full point cloud has no defined shape (see :func:`weighted_pca`).
    """
    xyz = np.asarray(xyz, dtype=float)
    w = np.ones(len(xyz)) if weights is None else np.asarray(weights, dtype=float)
    ref = weighted_pca(xyz, w)
    rng = np.random.default_rng(seed)
    dev_a, dev_c, ks = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n):
        idx = rng.integers(0, len(xyz), len(xyz))
        try:
            res = weighted_pca(xyz[idx], w[idx])
        except DataError:
            continue
        dev_a[i] = angle_between_lines(res.long_axis, ref.long_axis)
        dev_c[i] = angle_between_lines(res.short_axis, ref.short_axis)
        ks[i] = res.flinn_k
    if np.isnan(dev_a).all():
        nan = float("nan")
        return {"long_axis_cone": nan, "pole_cone": nan, "flinn_k_low": nan, "flinn_k_high": nan,
                "n_bootstrap": n, "confidence": confidence}
    lo, hi = np.nanpercentile(ks, [(100 - confidence) / 2, 100 - (100 - confidence) / 2])
    return {"long_axis_cone": float(np.nanpercentile(dev_a, confidence)),
            "pole_cone": float(np.nanpercentile(dev_c, confidence)), "flinn_k_low": float(lo),
            "flinn_k_high": float(hi), "n_bootstrap": n, "confidence": confidence}


# ------------------------------------------------------------------------------------ structural comparison


def compare_with_structures(shape: ShapeResult, planes: Mapping[str, Plane] | None = None,
                            lines: Mapping[str, Line] | None = None) -> pd.DataFrame:
    """Angles between the grade geometry and measured structures.

    For a plane: angle to the best-fit grade plane, angle of the shoot axis to the plane (0 = shoot lies in it)
    and the shoot-axis pitch in that plane. For a line: angle to the shoot axis and angle to the grade plane.

    Args:
        shape: principal axes of the high-grade cloud.
        planes: named planes ``{name: (dip_direction, dip)}`` in degrees.
        lines: named lines ``{name: (trend, plunge)}`` in degrees.

    Returns:
        One row per structure with ``structure``, ``type``, ``orientation`` and the angles (degrees)
        ``angle_to_grade_plane``, ``angle_to_shoot_axis`` and ``shoot_pitch_in_plane``.
    """
    rows = []
    for name, p in (planes or {}).items():
        rows.append({"structure": name, "type": "plane", "orientation": f"{p[1]:.0f} -> {p[0]:03.0f}",
                     "angle_to_grade_plane": angle_between_planes(p, shape.plane),
                     "angle_to_shoot_axis": angle_line_to_plane(shape.long_axis, p),
                     "shoot_pitch_in_plane": pitch(shape.long_axis, p)})
    for name, ln in (lines or {}).items():
        rows.append({"structure": name, "type": "line", "orientation": f"{ln[1]:.0f} -> {ln[0]:03.0f}",
                     "angle_to_grade_plane": angle_line_to_plane(ln, shape.plane),
                     "angle_to_shoot_axis": angle_between_lines(ln, shape.long_axis),
                     "shoot_pitch_in_plane": np.nan})
    cols = ["structure", "type", "orientation", "angle_to_grade_plane", "angle_to_shoot_axis",
            "shoot_pitch_in_plane"]
    return pd.DataFrame(rows, columns=cols)
