"""Minimum-curvature desurvey: positions along a drillhole from its collar and downhole surveys.

Conventions (same as :mod:`geotoolkit.drillhole_qc`): ``azimuth`` in degrees clockwise from grid north,
``dip`` in degrees, negative downwards (``-90`` = vertical down). Coordinates are ``x`` (east), ``y`` (north)
and ``z`` (elevation, up).

Between two survey stations the hole is a circular arc (minimum curvature). Points between stations are placed
exactly on that arc by spherical interpolation of the direction vector; below the deepest station the hole
continues straight. If a hole has no station at the collar, the shallowest station's orientation is used from
the collar down; a hole with no survey at all uses the collar ``azimuth``/``dip`` columns when present, or is
treated as vertical.

Errors: :class:`~geotoolkit.common.DataError` for missing collar / survey columns or text in their numeric
columns. Holes without a collar get NaN coordinates (not an error).
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from geotoolkit.common import require_columns, require_numeric

_EPS = 1e-9


def direction_vectors(azimuth: np.ndarray, dip: np.ndarray) -> np.ndarray:
    """Unit direction vectors ``(east, north, up)`` for arrays of azimuth and dip in degrees.

    Args:
        azimuth: azimuths in degrees clockwise from grid north.
        dip: dips in degrees, negative downwards.

    Returns:
        ``(n, 3)`` array of unit vectors (east, north, up).
    """
    az = np.radians(np.asarray(azimuth, dtype=float))
    dp = np.radians(np.asarray(dip, dtype=float))
    return np.column_stack([np.cos(dp) * np.sin(az), np.cos(dp) * np.cos(az), np.sin(dp)])


def _slerp(v1: np.ndarray, v2: np.ndarray, t: np.ndarray, angle: np.ndarray) -> np.ndarray:
    """Spherical interpolation between unit vectors (row-wise), linear when the angle is ~0."""
    t = t[:, None]
    angle = angle[:, None]
    small = np.abs(angle) < 1e-7
    s = np.where(small, 1.0, np.sin(angle))
    a = np.where(small, 1.0 - t, np.sin((1.0 - t) * angle) / s)
    b = np.where(small, t, np.sin(t * angle) / s)
    out = a * v1 + b * v2
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def _arc_displacement(v1: np.ndarray, v2: np.ndarray, length: np.ndarray) -> np.ndarray:
    """Minimum-curvature displacement along arcs of given length between direction vectors."""
    cos_dl = np.clip(np.einsum("ij,ij->i", v1, v2), -1.0, 1.0)
    dl = np.arccos(cos_dl)
    rf = np.where(dl < 1e-7, 1.0, 2.0 / np.where(dl < 1e-7, 1.0, dl) * np.tan(dl / 2.0))
    return (length * rf / 2.0)[:, None] * (v1 + v2)


def _hole_stations(hole_survey: pd.DataFrame, default_azimuth: float, default_dip: float) -> pd.DataFrame:
    """Sorted, de-duplicated stations of one hole with a station at depth 0."""
    s = hole_survey[["depth", "azimuth", "dip"]].dropna().sort_values("depth").drop_duplicates("depth")
    if s.empty:
        s = pd.DataFrame({"depth": [0.0], "azimuth": [default_azimuth], "dip": [default_dip]})
    if s["depth"].iloc[0] > _EPS:
        first = s.iloc[[0]].copy()
        first["depth"] = 0.0
        s = pd.concat([first, s], ignore_index=True)
    return s.reset_index(drop=True)


def hole_positions(collar_xyz: tuple[float, float, float], stations: pd.DataFrame,
                   depths: Iterable[float]) -> np.ndarray:
    """Return an ``(n, 3)`` array of x, y, z at downhole ``depths`` for one hole.

    ``stations`` needs ``depth``, ``azimuth`` and ``dip`` columns, sorted by depth, starting at depth 0.

    Args:
        collar_xyz: collar coordinates ``(x, y, z)`` in metres.
        stations: survey stations with ``depth`` (m), ``azimuth`` and ``dip`` (degrees).
        depths: downhole depths in metres at which to compute positions.

    Returns:
        ``(n, 3)`` array of x, y, z in metres, one row per depth.
    """
    depths = np.asarray(list(depths), dtype=float)
    md = stations["depth"].to_numpy(float)
    vec = direction_vectors(stations["azimuth"].to_numpy(), stations["dip"].to_numpy())
    seg_len = np.diff(md)
    seg_disp = _arc_displacement(vec[:-1], vec[1:], seg_len) if len(md) > 1 else np.zeros((0, 3))
    station_xyz = np.vstack([np.zeros(3), np.cumsum(seg_disp, axis=0)]) + np.asarray(collar_xyz, float)

    idx = np.clip(np.searchsorted(md, depths, side="right") - 1, 0, len(md) - 1)
    out = np.empty((len(depths), 3))
    below = idx == len(md) - 1                      # at or below the last station: straight extension
    out[below] = station_xyz[-1] + (depths[below] - md[-1])[:, None] * vec[-1]
    inside = ~below
    if inside.any():
        i = idx[inside]
        v1, v2 = vec[i], vec[i + 1]
        angle = np.arccos(np.clip(np.einsum("ij,ij->i", v1, v2), -1.0, 1.0))
        part = depths[inside] - md[i]
        t = part / np.where(seg_len[i] > _EPS, seg_len[i], 1.0)
        v_at = _slerp(v1, v2, t, angle)
        out[inside] = station_xyz[i] + _arc_displacement(v1, v_at, part)
    return out


def desurvey_depths(collar: pd.DataFrame, survey: pd.DataFrame | None, holes: Iterable[str],
                    depths: Iterable[float]) -> pd.DataFrame:
    """Desurvey arbitrary ``(hole_id, depth)`` pairs. Returns columns ``hole_id, depth, x, y, z``.

    Holes without a collar row get NaN coordinates.

    Args:
        collar: collar table with ``hole_id, x, y, z`` and optional ``azimuth``, ``dip`` (degrees).
        survey: survey table with ``hole_id, depth, azimuth, dip``, or ``None`` (holes use the collar
            orientation or are vertical).
        holes: hole ID of each query point.
        depths: downhole depth of each query point in metres.

    Returns:
        DataFrame with ``hole_id, depth, x, y, z`` (m), one row per query point.

    Raises:
        DataError: the collar lacks ``hole_id, x, y, z``, the survey lacks ``hole_id, depth, azimuth, dip``, or
            one of their numeric columns holds text.
    """
    require_columns(collar, ("hole_id", "x", "y", "z"), "collar")
    require_numeric(collar, ("x", "y", "z", "azimuth", "dip"), "collar")
    if survey is not None:
        require_columns(survey, ("hole_id", "depth", "azimuth", "dip"), "survey")
        require_numeric(survey, ("depth", "azimuth", "dip"), "survey")
    query = pd.DataFrame({"hole_id": list(holes), "depth": np.asarray(list(depths), dtype=float)})
    query[["x", "y", "z"]] = np.nan
    c = collar.drop_duplicates("hole_id").set_index("hole_id")
    groups = dict(tuple(survey.groupby("hole_id"))) if survey is not None and not survey.empty else {}
    empty = pd.DataFrame(columns=["depth", "azimuth", "dip"])
    for hole, rows in query.groupby("hole_id").groups.items():
        if hole not in c.index or c.loc[hole, ["x", "y", "z"]].isna().any():
            continue
        r = c.loc[hole]
        default_az = float(r["azimuth"]) if "azimuth" in c.columns and pd.notna(r.get("azimuth")) else 0.0
        default_dip = float(r["dip"]) if "dip" in c.columns and pd.notna(r.get("dip")) else -90.0
        stations = _hole_stations(groups.get(hole, empty), default_az, default_dip)
        xyz = hole_positions((r["x"], r["y"], r["z"]), stations, query.loc[rows, "depth"])
        query.loc[rows, ["x", "y", "z"]] = xyz
    return query


def desurvey_intervals(intervals: pd.DataFrame, collar: pd.DataFrame,
                       survey: pd.DataFrame | None) -> pd.DataFrame:
    """Return a copy of an interval table with ``x, y, z`` of each interval midpoint added.

    Args:
        intervals: interval table with ``hole_id, from, to`` (m).
        collar: collar table with ``hole_id, x, y, z``.
        survey: survey table with ``hole_id, depth, azimuth, dip``, or ``None``.

    Returns:
        Copy of ``intervals`` with midpoint coordinates ``x, y, z`` (m); NaN for holes without a collar.

    Raises:
        DataError: a required column is missing or one of the numeric columns holds text.
    """
    require_columns(intervals, ("hole_id", "from", "to"), "interval")
    require_numeric(intervals, ("from", "to"), "interval")
    out = intervals.copy()
    mid = (out["from"].to_numpy(float) + out["to"].to_numpy(float)) / 2.0
    pos = desurvey_depths(collar, survey, out["hole_id"], mid)
    out["x"], out["y"], out["z"] = pos["x"].to_numpy(), pos["y"].to_numpy(), pos["z"].to_numpy()
    return out
