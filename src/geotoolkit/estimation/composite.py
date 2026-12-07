"""Length-weighted downhole compositing to a fixed length.

Composites restart at every domain (or lithology) boundary, so grade is never smeared across a geological
contact. Within each domain run the composites start at the top of the run; the last composite of a run is
usually shorter than the target length and is handled by the residual rule:

* ``"merge"`` (default) - a residual shorter than ``min_length`` is merged into the previous composite of the
  same run (metal and length are conserved exactly);
* ``"drop"`` - a residual shorter than ``min_length`` is discarded;
* ``"keep"`` - every residual is kept as a short composite.

Grades are length-weighted over the *sampled* length only: unsampled gaps and missing grades lower the
``sampled_length`` column but do not dilute the grade.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

RESIDUAL_RULES = ("merge", "drop", "keep")


def _domain_runs(hole: pd.DataFrame, domain_col: str | None) -> list[pd.DataFrame]:
    """Split one hole's sorted intervals into runs of consecutive equal domain codes."""
    if domain_col is None:
        return [hole]
    codes = hole[domain_col].astype(object).where(hole[domain_col].notna(), "__none__")
    run_id = (codes != codes.shift()).cumsum()
    return [g for _, g in hole.groupby(run_id, sort=False)]


def composite_edges(start: float, end: float, length: float, min_length: float, residual: str) -> np.ndarray:
    """Composite boundaries from ``start`` to ``end`` applying the residual rule."""
    if residual not in RESIDUAL_RULES:
        raise ValueError(f"residual must be one of {RESIDUAL_RULES}, got {residual!r}")
    n_full = int(np.floor((end - start) / length + 1e-9))
    edges = start + length * np.arange(n_full + 1)
    rest = end - edges[-1]
    if rest > 1e-9:
        if rest >= min_length - 1e-9 or residual == "keep" or len(edges) == 1:
            edges = np.append(edges, end)
        elif residual == "merge":
            edges[-1] = end
    return edges


def _composite_run(run: pd.DataFrame, grade_cols: list[str], length: float, min_length: float,
                   residual: str) -> pd.DataFrame:
    """Composite one domain run; returns one row per composite."""
    a0, a1 = run["from"].to_numpy(float), run["to"].to_numpy(float)
    edges = composite_edges(a0.min(), a1.max(), length, min_length, residual)
    if residual == "drop" and len(edges) == 2 and edges[1] - edges[0] < min_length - 1e-9:
        return pd.DataFrame()
    c0, c1 = edges[:-1, None], edges[1:, None]
    overlap = np.clip(np.minimum(c1, a1) - np.maximum(c0, a0), 0.0, None)      # (n_comp, n_samples)
    out = pd.DataFrame({"from": edges[:-1], "to": edges[1:]})
    out["length"] = out["to"] - out["from"]
    out["sampled_length"] = overlap.sum(axis=1)
    for col in grade_cols:
        g = run[col].to_numpy(float)
        w = overlap * ~np.isnan(g)
        wsum = w.sum(axis=1)
        out[col] = np.where(wsum > 0, (w * np.nan_to_num(g)).sum(axis=1) / np.where(wsum > 0, wsum, 1.0), np.nan)
        out[f"{col}_length"] = wsum
    return out


def composite(intervals: pd.DataFrame, grade_cols: Iterable[str], length: float,
              min_length: float | None = None, domain_col: str | None = None,
              residual: str = "merge") -> pd.DataFrame:
    """Composite an interval table (``hole_id, from, to`` + grades) to ``length`` metres.

    Args:
        intervals: sample intervals; must not overlap within a hole (see :func:`prepare_inputs`).
        grade_cols: grade columns to composite.
        length: target composite length in metres.
        min_length: shortest residual kept as its own composite; default ``length / 2``.
        domain_col: optional column whose changes break the compositing (domain or lithology code).
        residual: ``"merge"``, ``"drop"`` or ``"keep"`` (see module docstring).

    Returns:
        Composites with ``hole_id, from, to, length, sampled_length``, the domain column if given, and for each
        grade the composite grade and ``<grade>_length`` (length carrying a grade value).
    """
    if length <= 0:
        raise ValueError("composite length must be positive")
    grade_cols = list(grade_cols)
    min_length = length / 2.0 if min_length is None else float(min_length)
    parts = []
    for hole, h in intervals.sort_values(["hole_id", "from"]).groupby("hole_id", sort=True):
        _check_no_overlap(h, hole)
        for run in _domain_runs(h, domain_col):
            comp = _composite_run(run, grade_cols, length, min_length, residual)
            if comp.empty:
                continue
            comp.insert(0, "hole_id", hole)
            if domain_col is not None:
                comp[domain_col] = run[domain_col].iloc[0]
            parts.append(comp)
    if not parts:
        return pd.DataFrame(columns=["hole_id", "from", "to", "length", "sampled_length", *grade_cols])
    return pd.concat(parts, ignore_index=True)


def _check_no_overlap(h: pd.DataFrame, hole: str) -> None:
    if (h["from"].to_numpy()[1:] < h["to"].to_numpy()[:-1] - 1e-6).any():
        raise ValueError(f"hole {hole}: overlapping intervals; clean them first (estimation.prepare_inputs)")
    if (h["from"] >= h["to"]).any():
        raise ValueError(f"hole {hole}: interval with from >= to; clean it first (estimation.prepare_inputs)")


def metal_content(intervals: pd.DataFrame, grade: str) -> float:
    """Sum of length x grade over intervals with a grade value (metal accumulation, e.g. g/t.m).

    For composites the graded length ``<grade>_length`` is used, so gaps inside a composite are not counted.
    """
    g = intervals[grade].to_numpy(float)
    if f"{grade}_length" in intervals.columns:
        length = intervals[f"{grade}_length"].to_numpy(float)
    else:
        length = (intervals["to"] - intervals["from"]).to_numpy(float)
    return float(np.nansum(length * g))
