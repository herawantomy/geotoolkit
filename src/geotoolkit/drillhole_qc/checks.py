"""Drillhole database validation checks.

Every function takes plain DataFrames with standard column names (``hole_id``, ``x``, ``y``, ``z``,
``max_depth``, ``depth``, ``azimuth``, ``dip``, ``from``, ``to``) and returns a list of
:class:`~geotoolkit.common.Issue`. Map your own column names to these with
:func:`geotoolkit.drillhole_qc.io.rename_columns` before calling the checks.

The checks follow the order a database geologist works in: collars first (identity and location), then
downhole surveys, then interval tables (assay, lithology, alteration ...), then grade values.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from geotoolkit.common import Issue

# ----------------------------------------------------------------------------------------------- collars


def check_collar_duplicates(collar: pd.DataFrame) -> list[Issue]:
    """Flag hole IDs that appear more than once in the collar table."""
    dup = collar.loc[collar.hole_id.duplicated(keep=False), "hole_id"]
    return [Issue("collar_duplicate", "error", "collar", f"hole_id appears {n} times in the collar table", h,
                  {"count": int(n)})
            for h, n in dup.value_counts().sort_index().items()]


def check_collar_missing_coordinates(collar: pd.DataFrame) -> list[Issue]:
    """Flag collars with a missing x, y, z or max_depth."""
    out = []
    for col in ("x", "y", "z", "max_depth"):
        for h in collar.loc[collar[col].isna(), "hole_id"]:
            out.append(Issue("collar_missing_value", "error", "collar", f"collar has no {col}", h, {"column": col}))
    return out


def check_collar_bounds(collar: pd.DataFrame, bounds: dict[str, float]) -> list[Issue]:
    """Flag collars outside the project bounding box ``{xmin, xmax, ymin, ymax}``."""
    bad = collar[(collar.x < bounds["xmin"]) | (collar.x > bounds["xmax"])
                 | (collar.y < bounds["ymin"]) | (collar.y > bounds["ymax"])]
    return [Issue("collar_outside_bounds", "error", "collar", "collar lies outside the project bounds", r.hole_id,
                  {"x": r.x, "y": r.y}) for r in bad.itertuples()]


def check_collar_vs_topography(collar: pd.DataFrame, topo_z: pd.Series, tolerance: float = 5.0) -> list[Issue]:
    """Compare collar elevations with a topography value per hole (e.g. sampled from a DTM).

    ``topo_z`` is indexed by hole_id. Differences larger than ``tolerance`` metres are flagged.
    """
    merged = collar.set_index("hole_id")["z"].to_frame().join(topo_z.rename("topo_z"), how="inner")
    merged["diff"] = merged.z - merged.topo_z
    bad = merged[merged["diff"].abs() > tolerance]
    return [Issue("collar_topography_mismatch", "warning", "collar",
                  f"collar z differs from topography by {d:+.1f} m", h, {"z": r.z, "topo_z": r.topo_z})
            for h, r, d in zip(bad.index, bad.itertuples(), bad["diff"], strict=True)]


# ----------------------------------------------------------------------------------------------- surveys


def check_survey_ranges(survey: pd.DataFrame) -> list[Issue]:
    """Flag azimuths outside 0..360 and dips outside -90..90."""
    out = []
    for r in survey[(survey.azimuth < 0) | (survey.azimuth > 360)].itertuples():
        out.append(Issue("survey_azimuth_range", "error", "survey", f"azimuth {r.azimuth} outside 0-360", r.hole_id,
                         {"depth": r.depth}))
    for r in survey[(survey.dip < -90) | (survey.dip > 90)].itertuples():
        out.append(Issue("survey_dip_range", "error", "survey", f"dip {r.dip} outside -90..90", r.hole_id,
                         {"depth": r.depth}))
    return out


def check_survey_depth(survey: pd.DataFrame, collar: pd.DataFrame) -> list[Issue]:
    """Flag survey stations deeper than the hole's maximum depth."""
    m = survey.merge(collar[["hole_id", "max_depth"]].drop_duplicates("hole_id"), on="hole_id", how="inner")
    bad = m[m.depth > m.max_depth + 1e-6]
    return [Issue("survey_beyond_max_depth", "error", "survey",
                  f"survey at {r.depth} m is deeper than max depth {r.max_depth} m", r.hole_id,
                  {"depth": r.depth, "max_depth": r.max_depth}) for r in bad.itertuples()]


def dogleg_severity(survey: pd.DataFrame) -> pd.DataFrame:
    """Return dogleg severity (degrees per 30 m) between consecutive survey stations."""
    s = survey.sort_values(["hole_id", "depth"]).copy()
    inc = np.radians(90.0 + s.dip.to_numpy())          # dip -90 (down) -> inclination 0
    az = np.radians(s.azimuth.to_numpy())
    s["inc"], s["az"] = inc, az
    prev = s.groupby("hole_id")[["depth", "inc", "az"]].shift()
    cos_dl = (np.cos(s.inc - prev.inc) - np.sin(s.inc) * np.sin(prev.inc) * (1 - np.cos(s.az - prev.az)))
    dl = np.degrees(np.arccos(np.clip(cos_dl, -1, 1)))
    s["interval"] = s.depth - prev.depth
    s["dls_per_30m"] = dl / s["interval"] * 30.0
    return s.dropna(subset=["dls_per_30m"])[["hole_id", "depth", "interval", "dls_per_30m"]]


def check_survey_dogleg(survey: pd.DataFrame, max_dls_per_30m: float = 3.0) -> list[Issue]:
    """Flag abrupt changes in hole direction (dogleg severity above the limit)."""
    dls = dogleg_severity(survey)
    bad = dls[dls.dls_per_30m > max_dls_per_30m]
    return [Issue("survey_dogleg", "warning", "survey",
                  f"dogleg {r.dls_per_30m:.1f} deg/30 m above {max_dls_per_30m}", r.hole_id, {"depth": r.depth})
            for r in bad.itertuples()]


# ----------------------------------------------------------------------------------------------- intervals


def check_interval_geometry(intervals: pd.DataFrame, table: str) -> list[Issue]:
    """Flag intervals with from >= to, overlapping intervals and gaps within a hole."""
    out = []
    # "from" is a Python keyword, so rows are read with iterrows() instead of itertuples()
    for _, r in intervals[intervals["from"] >= intervals["to"]].iterrows():
        out.append(Issue("interval_from_ge_to", "error", table, f"interval {r['from']}-{r['to']} has from >= to",
                         r.hole_id, {"from": r["from"], "to": r["to"]}))
    s = intervals[intervals["from"] < intervals["to"]].sort_values(["hole_id", "from", "to"])
    prev_to = s.groupby("hole_id")["to"].shift()
    overlap = s[s["from"] < prev_to - 1e-6]
    for (_, r), p in zip(overlap.iterrows(), prev_to[overlap.index], strict=True):
        out.append(Issue("interval_overlap", "error", table,
                         f"interval starting at {r['from']} m overlaps the previous interval ending at {p} m",
                         r.hole_id, {"from": r["from"], "previous_to": p}))
    gap = s[s["from"] > prev_to + 1e-6]
    for (_, r), p in zip(gap.iterrows(), prev_to[gap.index], strict=True):
        out.append(Issue("interval_gap", "info", table, f"gap from {p} to {r['from']} m", r.hole_id,
                         {"gap_from": p, "gap_to": r["from"]}))
    return out


def check_interval_depth(intervals: pd.DataFrame, collar: pd.DataFrame, table: str) -> list[Issue]:
    """Flag intervals that end deeper than the hole's maximum depth."""
    m = intervals.merge(collar[["hole_id", "max_depth"]].drop_duplicates("hole_id"), on="hole_id", how="inner")
    bad = m[m["to"] > m.max_depth + 1e-6]
    return [Issue("interval_beyond_max_depth", "error", table,
                  f"interval ends at {r.to} m, deeper than max depth {r.max_depth} m", r.hole_id,
                  {"to": r.to, "max_depth": r.max_depth}) for r in bad.itertuples()]


def check_orphans(child: pd.DataFrame, collar: pd.DataFrame, table: str) -> list[Issue]:
    """Flag hole IDs in a child table that have no collar."""
    orphans = sorted(set(child.hole_id) - set(collar.hole_id))
    return [Issue("orphan_hole", "error", table, "hole has rows in this table but no collar", h) for h in orphans]


# ----------------------------------------------------------------------------------------------- grades


def check_grade_values(assay: pd.DataFrame, elements: Iterable[str],
                       upper_limits: dict[str, float] | None = None) -> list[Issue]:
    """Flag negative grades and grades above a plausible upper limit per element.

    Negative values are often below-detection codes (e.g. ``-0.01``) loaded as numbers; they must be converted
    to a documented replacement value before statistics.
    """
    upper_limits = upper_limits or {}
    out = []
    for el in elements:
        if el not in assay.columns:
            out.append(Issue("grade_column_missing", "error", "assay", f"element column {el!r} not found"))
            continue
        for r in assay[assay[el] < 0].itertuples():
            out.append(Issue("grade_negative", "error", "assay", f"{el} = {getattr(r, el)} is negative",
                             r.hole_id, {"element": el, "sample_id": getattr(r, "sample_id", None)}))
        lim = upper_limits.get(el)
        if lim is not None:
            for r in assay[assay[el] > lim].itertuples():
                out.append(Issue("grade_above_limit", "warning", "assay",
                                 f"{el} = {getattr(r, el)} above plausible limit {lim}", r.hole_id,
                                 {"element": el, "sample_id": getattr(r, "sample_id", None)}))
    return out
