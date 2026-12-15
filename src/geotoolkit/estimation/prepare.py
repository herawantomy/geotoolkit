"""Prepare drillhole tables for estimation: remove or fix rows that would corrupt composites.

Validation (:mod:`geotoolkit.drillhole_qc`) reports problems; this step decides what the estimation run does
with them, and records every decision as an :class:`~geotoolkit.common.Issue` so the choice is auditable.
The rules are deliberately conservative - a row is dropped rather than guessed - and the database itself
must still be corrected at source.

Errors: every decision is an issue; only tables that cannot be cleaned at all raise
:class:`~geotoolkit.common.DataError` - a required column missing, or coordinates, depths, angles or grades
stored as text (e.g. ``"<0.01"``; convert to ``-0.01`` first). Duplicate collar hole IDs keep the first row and
are recorded as ``prepare_collar_duplicate_dropped``; zero-length intervals are dropped as ``from >= to``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from geotoolkit.common import Issue, require_columns, require_numeric


@dataclass
class PreparedData:
    """Tables ready for desurvey and compositing, plus the record of what was changed."""

    collar: pd.DataFrame
    survey: pd.DataFrame | None
    assay: pd.DataFrame
    domains: pd.DataFrame | None = None
    issues: list[Issue] = field(default_factory=list)


def _issue(check: str, table: str, message: str, hole: str | None, severity: str = "warning",
           **details: object) -> Issue:
    return Issue(f"prepare_{check}", severity, table, message, hole, dict(details))


def clean_collar(collar: pd.DataFrame, bounds: dict[str, float] | None = None) -> tuple[pd.DataFrame, list[Issue]]:
    """Keep the first row of duplicated holes; drop collars without coordinates or outside ``bounds``.

    Args:
        collar: collar table with ``hole_id, x, y, z`` (m).
        bounds: optional ``xmin, xmax, ymin, ymax`` (m); collars outside are dropped.

    Returns:
        The cleaned collar table and the list of decisions taken.

    Raises:
        DataError: a required column is missing or a coordinate column holds text.
    """
    require_columns(collar, ("hole_id", "x", "y", "z"), "collar")
    require_numeric(collar, ("x", "y", "z", "max_depth"), "collar")
    issues: list[Issue] = []
    dup = collar.hole_id.duplicated(keep="first")
    issues += [_issue("collar_duplicate_dropped", "collar", "duplicate collar row dropped (first kept)", h)
               for h in collar.loc[dup, "hole_id"]]
    c = collar.loc[~dup]
    bad = c[["x", "y", "z"]].isna().any(axis=1)
    issues += [_issue("collar_no_coordinates", "collar", "hole excluded: collar has no x, y or z", h, "error")
               for h in c.loc[bad, "hole_id"]]
    c = c.loc[~bad]
    if bounds:
        out = ((c.x < bounds["xmin"]) | (c.x > bounds["xmax"]) | (c.y < bounds["ymin"]) | (c.y > bounds["ymax"]))
        issues += [_issue("collar_outside_bounds", "collar", "hole excluded: collar outside bounds", h, "error")
                   for h in c.loc[out, "hole_id"]]
        c = c.loc[~out]
    return c.reset_index(drop=True), issues


def clean_survey(survey: pd.DataFrame, collar: pd.DataFrame) -> tuple[pd.DataFrame, list[Issue]]:
    """Drop survey stations with invalid angles or deeper than the hole.

    Args:
        survey: survey table with ``hole_id, depth`` (m), ``azimuth, dip`` (degrees).
        collar: collar table with ``hole_id, max_depth`` (m).

    Returns:
        The cleaned survey table and the list of decisions taken.

    Raises:
        DataError: a required column is missing or a numeric column holds text.
    """
    require_columns(survey, ("hole_id", "depth", "azimuth", "dip"), "survey")
    require_numeric(survey, ("depth", "azimuth", "dip"), "survey")
    require_columns(collar, ("hole_id", "max_depth"), "collar")
    m = survey.merge(collar[["hole_id", "max_depth"]], on="hole_id", how="left")
    bad_angle = (m.azimuth < 0) | (m.azimuth > 360) | (m.dip < -90) | (m.dip > 90)
    too_deep = m.depth > m.max_depth + 1e-6
    issues = [_issue("survey_station_dropped", "survey", "station dropped: azimuth or dip out of range",
                     r.hole_id, depth=r.depth) for r in m[bad_angle].itertuples()]
    issues += [_issue("survey_station_dropped", "survey", "station dropped: deeper than max depth",
                      r.hole_id, depth=r.depth) for r in m[too_deep & ~bad_angle].itertuples()]
    keep = ~(bad_angle | too_deep)
    return survey.loc[keep.to_numpy()].reset_index(drop=True), issues


def clean_intervals(intervals: pd.DataFrame, collar: pd.DataFrame, table: str,
                    grade_cols: Iterable[str] = ()) -> tuple[pd.DataFrame, list[Issue]]:
    """Drop orphan, inverted and overlapping intervals; clip to max depth; set negative grades to NaN.

    Args:
        intervals: interval table with ``hole_id, from, to`` (m) and the grade columns.
        collar: cleaned collar table with ``hole_id, max_depth`` (m).
        table: table name used in the issues (e.g. ``"assay"``).
        grade_cols: grade columns whose negative values (below-detection codes) become NaN.

    Returns:
        The cleaned interval table and the list of decisions taken.

    Raises:
        DataError: a required column is missing or a numeric column holds text.
    """
    grade_cols = list(grade_cols)
    require_columns(intervals, ("hole_id", "from", "to", *grade_cols), table)
    require_numeric(intervals, ("from", "to", *grade_cols), table)
    require_columns(collar, ("hole_id", "max_depth"), "collar")
    issues: list[Issue] = []
    df = intervals.copy()
    orphan = ~df.hole_id.isin(collar.hole_id)
    issues += [_issue("orphan_dropped", table, "rows dropped: hole has no usable collar", h)
               for h in sorted(df.loc[orphan, "hole_id"].unique())]
    df = df.loc[~orphan]
    inverted = df["from"] >= df["to"]
    issues += [_issue("interval_dropped", table, "interval dropped: from >= to", r["hole_id"], **{"from": r["from"]})
               for _, r in df[inverted].iterrows()]
    df = df.loc[~inverted].sort_values(["hole_id", "from", "to"])
    df, more = _drop_overlaps(df, table)
    issues += more
    df, more = _clip_to_max_depth(df, collar, table)
    issues += more
    for col in grade_cols:
        neg = df[col] < 0
        issues += [_issue("negative_grade_to_nan", table, f"negative {col} set to missing", r["hole_id"],
                          "info", **{"from": r["from"], "value": r[col]}) for _, r in df[neg].iterrows()]
        df.loc[neg, col] = np.nan
    return df.reset_index(drop=True), issues


def _drop_overlaps(df: pd.DataFrame, table: str) -> tuple[pd.DataFrame, list[Issue]]:
    """Drop every interval that starts before the end of the previous kept interval of the same hole."""
    keep = np.ones(len(df), dtype=bool)
    issues = []
    prev_hole, prev_to = None, -np.inf
    for k, (hole, frm, to) in enumerate(zip(df["hole_id"], df["from"], df["to"], strict=True)):
        if hole != prev_hole:
            prev_hole, prev_to = hole, -np.inf
        if frm < prev_to - 1e-6:
            keep[k] = False
            issues.append(_issue("interval_dropped", table, "interval dropped: overlaps previous interval", hole,
                                 **{"from": frm, "previous_to": prev_to}))
            continue
        prev_to = to
    return df.loc[keep], issues


def _clip_to_max_depth(df: pd.DataFrame, collar: pd.DataFrame, table: str) -> tuple[pd.DataFrame, list[Issue]]:
    """Clip intervals that run past the hole's max depth; drop those that start below it."""
    # astype(float): on an empty frame pandas 3 keeps the str dtype of hole_id
    md = df.hole_id.map(collar.set_index("hole_id")["max_depth"]).astype(float)
    below = df["from"] >= md - 1e-6
    over = (df["to"] > md + 1e-6) & ~below
    issues = [_issue("interval_dropped", table, "interval dropped: starts below max depth", r["hole_id"],
                     **{"from": r["from"]}) for _, r in df[below].iterrows()]
    issues += [_issue("interval_clipped", table, "interval clipped to max depth", r["hole_id"], "info",
                      **{"to": r["to"], "max_depth": m}) for (_, r), m in zip(df[over].iterrows(), md[over],
                                                                                strict=True)]
    df = df.loc[~below].copy()
    over, md = over.loc[df.index], md.loc[df.index]
    df.loc[over, "to"] = md[over]
    return df, issues


def assign_domain(intervals: pd.DataFrame, domains: pd.DataFrame, column: str,
                  out_column: str = "domain") -> pd.DataFrame:
    """Copy a domain/lithology code onto intervals from a second interval table, by interval midpoint.

    Intervals whose midpoint falls in no domain interval get ``NaN``.

    Args:
        intervals: interval table with ``hole_id, from, to`` (m).
        domains: domain interval table with ``hole_id, from, to`` and the code column.
        column: code column in ``domains``.
        out_column: name of the column added to the intervals.

    Returns:
        Copy of ``intervals`` with the domain code in ``out_column``.
    """
    out = intervals.copy()
    out[out_column] = pd.Series([None] * len(out), index=out.index, dtype=object)
    mid = (out["from"] + out["to"]) / 2.0
    for hole, d in domains.sort_values(["hole_id", "from"]).groupby("hole_id"):
        rows = out.index[out.hole_id == hole]
        if rows.empty:
            continue
        m = mid.loc[rows].to_numpy()
        i = np.searchsorted(d["from"].to_numpy(), m, side="right") - 1
        valid = (i >= 0) & (m < d["to"].to_numpy()[np.clip(i, 0, None)])
        codes = d[column].to_numpy(object)[np.clip(i, 0, None)]
        out.loc[rows, out_column] = np.where(valid, codes, None)
    return out


def prepare_inputs(collar: pd.DataFrame, survey: pd.DataFrame | None, assay: pd.DataFrame,
                   grade_cols: Iterable[str], domains: pd.DataFrame | None = None,
                   bounds: dict[str, float] | None = None) -> PreparedData:
    """Apply all cleaning rules and return the tables with the list of decisions taken.

    Args:
        collar: collar table with ``hole_id, x, y, z, max_depth``.
        survey: survey table, or ``None``.
        assay: assay interval table with ``hole_id, from, to`` and the grade columns.
        grade_cols: grade columns to clean.
        domains: optional domain interval table.
        bounds: optional ``xmin, xmax, ymin, ymax`` (m) for collars.

    Returns:
        The cleaned tables and every decision as an issue.

    Raises:
        DataError: a required column is missing or a numeric column holds text.
    """
    grade_cols = list(grade_cols)
    c, issues = clean_collar(collar, bounds)
    s = None
    if survey is not None:
        s, more = clean_survey(survey[survey.hole_id.isin(c.hole_id)], c)
        issues += more
    a, more = clean_intervals(assay, c, "assay", grade_cols)
    issues += more
    d = None
    if domains is not None:
        d, more = clean_intervals(domains, c, "domains")
        issues += more
    return PreparedData(c, s, a, d, issues)
