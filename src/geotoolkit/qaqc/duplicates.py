"""Duplicate checks: precision of field, coarse-reject and pulp duplicates.

Each duplicate is paired with its original sample (``parent_id`` -> assay ``sample_id``) and scored with

* relative difference ``RD = |a - b| / mean(a, b) x 100``
* half absolute relative difference ``HARD = |a - b| / (a + b) x 100`` (= RD / 2)

A pair fails when its metric exceeds the limit of its duplicate type. Pairs whose mean is below
``min_mean_dl_multiple`` x detection limit are not assessed, because precision near the detection limit is
dominated by analytical rounding. The pass rate of each duplicate type is compared with a minimum
(e.g. 90 % of field duplicates within 20 % HARD).

Errors: missing columns and results stored as text (``"<0.01"``) raise :class:`~geotoolkit.common.DataError`;
an unknown metric raises :class:`ValueError`. A sample ID that appears more than once in the assay table makes
the original of a duplicate ambiguous: :func:`check_assay_sample_ids` reports it as an ``error`` issue
``assay_duplicate_sample_id`` (the first row is used for pairing).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np
import pandas as pd

from geotoolkit.common import Issue, duplicated_values, require_columns, require_numeric

TABLE = "qaqc"
METRICS = ("hard", "rd")


def relative_difference(a: pd.Series | np.ndarray, b: pd.Series | np.ndarray) -> np.ndarray:
    """Relative difference in percent of the pair mean (``NaN`` when both values are zero).

    Args:
        a: original values.
        b: duplicate values, same length as ``a``.

    Returns:
        ``|a - b| / mean(a, b) x 100`` per pair, in %.
    """
    a, b = np.asarray(a, float), np.asarray(b, float)
    mean = (a + b) / 2.0
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(mean > 0, np.abs(a - b) / mean * 100.0, np.nan)


def hard(a: pd.Series | np.ndarray, b: pd.Series | np.ndarray) -> np.ndarray:
    """Half absolute relative difference in percent.

    Args:
        a: original values.
        b: duplicate values, same length as ``a``.

    Returns:
        ``|a - b| / (a + b) x 100`` per pair, in % (NaN when both values are zero).
    """
    return relative_difference(a, b) / 2.0


def duplicate_pairs(qaqc: pd.DataFrame, assay: pd.DataFrame, elements: Iterable[str],
                    dup_types: Iterable[str]) -> pd.DataFrame:
    """Pair each duplicate with its original and return one row per pair and element.

    Columns: ``batch, qc_type, sample_id, parent_id, element, original, duplicate, mean, rd_pct, hard_pct``.
    Duplicates whose parent is not found have ``NaN`` originals. If a sample ID repeats in ``assay`` the first
    row is used (see :func:`check_assay_sample_ids`).

    Args:
        qaqc: inserted control samples with ``parent_id`` set for duplicates.
        assay: routine samples (the originals) with ``sample_id`` and element columns.
        elements: element columns to compare (only those present in both tables are used).
        dup_types: ``qc_type`` values that mark duplicates, e.g. ``["FDUP", "CDUP", "PDUP"]``.

    Returns:
        The pair table described above.

    Raises:
        DataError: a required column is missing or a result is stored as text.
    """
    require_columns(qaqc, ("batch", "qc_type", "sample_id", "parent_id"), "qaqc")
    require_columns(assay, ("sample_id",), "assay")
    dups = qaqc[qaqc["qc_type"].isin(list(dup_types))]
    present = [e for e in elements if e in dups.columns and e in assay.columns]
    require_numeric(dups, present, "qaqc")
    require_numeric(assay, present, "assay")
    d = dups.melt(id_vars=["batch", "qc_type", "sample_id", "parent_id"], value_vars=present,
                  var_name="element", value_name="duplicate")
    o = assay.drop_duplicates("sample_id").melt(id_vars=["sample_id"], value_vars=present, var_name="element",
                                                value_name="original")
    pairs = d.merge(o.rename(columns={"sample_id": "parent_id"}), on=["parent_id", "element"], how="left")
    pairs[["original", "duplicate"]] = pairs[["original", "duplicate"]].astype(float)
    pairs["mean"] = (pairs["original"] + pairs["duplicate"]) / 2.0
    pairs["rd_pct"] = relative_difference(pairs["original"], pairs["duplicate"])
    pairs["hard_pct"] = pairs["rd_pct"] / 2.0
    cols = ["batch", "qc_type", "sample_id", "parent_id", "element", "original", "duplicate", "mean", "rd_pct",
            "hard_pct"]
    return pairs[cols].reset_index(drop=True)


def assess_pairs(pairs: pd.DataFrame, limits: Mapping[str, float], detection_limits: Mapping[str, float],
                 metric: str = "hard", min_mean_dl_multiple: float = 10.0) -> pd.DataFrame:
    """Add ``limit_pct``, ``assessed`` and ``status`` (``pass``/``fail``/``not_assessed``) to duplicate pairs.

    ``limits`` maps a duplicate type to its precision limit in percent of ``metric`` (``"hard"`` or ``"rd"``).

    Args:
        pairs: output of :func:`duplicate_pairs`.
        limits: precision limit in % per duplicate type.
        detection_limits: detection limit per element, in the units of the data.
        metric: ``"hard"`` or ``"rd"``.
        min_mean_dl_multiple: pairs whose mean is below this multiple of the detection limit are not assessed.

    Returns:
        A copy of ``pairs`` with the three added columns.

    Raises:
        ValueError: ``metric`` is not ``"hard"`` or ``"rd"``.
    """
    if metric not in METRICS:
        raise ValueError(f"metric must be one of {METRICS}, got {metric!r}")
    out = pairs.copy()
    out["limit_pct"] = out["qc_type"].map(limits).astype(float)
    floor = out["element"].map(detection_limits).astype(float).fillna(0.0) * min_mean_dl_multiple
    out["assessed"] = out["original"].notna() & out["duplicate"].notna() & (out["mean"] >= floor)
    value = out[f"{metric}_pct"]
    out["status"] = np.where(~out["assessed"], "not_assessed", np.where(value > out["limit_pct"], "fail", "pass"))
    return out


def precision_summary(assessed: pd.DataFrame, min_pass_rates: Mapping[str, float]) -> pd.DataFrame:
    """Pass rate per duplicate type and element, compared with the minimum pass rate (percent).

    Args:
        assessed: output of :func:`assess_pairs`.
        min_pass_rates: minimum pass rate in % per duplicate type.

    Returns:
        One row per duplicate type and element with ``n_pairs``, ``n_assessed``, ``n_pass``, ``limit_pct``,
        ``pass_rate_pct``, ``min_pass_rate_pct`` and ``meets_target``.
    """
    grp = assessed.groupby(["qc_type", "element"])
    out = grp.agg(n_pairs=("status", "size"), n_assessed=("assessed", "sum"),
                  n_pass=("status", lambda s: int((s == "pass").sum())),
                  limit_pct=("limit_pct", "first")).reset_index()
    # explicit dtypes: with no pairs pandas 3 gives the lambda column the str dtype of "status"
    out = out.astype({"n_pairs": int, "n_assessed": int, "n_pass": int, "limit_pct": float})
    out["pass_rate_pct"] = np.where(out["n_assessed"] > 0, out["n_pass"] / out["n_assessed"].clip(lower=1) * 100,
                                    np.nan)
    out["min_pass_rate_pct"] = out["qc_type"].map(min_pass_rates).astype(float)
    out["meets_target"] = out["pass_rate_pct"] >= out["min_pass_rate_pct"]
    return out


def check_assay_sample_ids(assay: pd.DataFrame) -> list[Issue]:
    """One ``error`` issue per sample ID that appears more than once in the routine assay table.

    Args:
        assay: routine samples with a ``sample_id`` column.

    Returns:
        One ``assay_duplicate_sample_id`` issue per repeated sample ID.

    Raises:
        DataError: the ``sample_id`` column is missing.
    """
    require_columns(assay, ("sample_id",), "assay")
    out = []
    for sid in duplicated_values(assay["sample_id"]):
        n = int((assay["sample_id"] == sid).sum())
        out.append(Issue("assay_duplicate_sample_id", "error", "assay",
                         f"sample {sid} appears {n} times in the assay table; duplicate pairing uses the first row",
                         None, {"sample_id": sid, "count": n}))
    return out


def check_duplicates(assessed: pd.DataFrame, summary: pd.DataFrame, metric: str = "hard",
                     pair_severity: str = "error") -> list[Issue]:
    """Issues for failed pairs (``pair_severity``, default error), missing parents and low pass rates.

    Args:
        assessed: output of :func:`assess_pairs`.
        summary: output of :func:`precision_summary`.
        metric: ``"hard"`` or ``"rd"``, as used in :func:`assess_pairs`.
        pair_severity: severity of a failed pair, ``"error"`` or ``"warning"``.

    Returns:
        ``duplicate_precision``, ``duplicate_missing_parent`` (warning) and ``duplicate_pass_rate`` (warning)
        issues.
    """
    out: list[Issue] = []
    for r in assessed[assessed["status"] == "fail"].itertuples():
        val = getattr(r, f"{metric}_pct")
        out.append(Issue("duplicate_precision", pair_severity, TABLE,
                         f"{r.qc_type} {r.sample_id} {r.element}: {r.original:g} vs {r.duplicate:g}, "
                         f"{metric.upper()} {val:.0f} % above {r.limit_pct:g} % in batch {r.batch}",
                         None, {"batch": r.batch, "sample_id": r.sample_id, "parent_id": r.parent_id,
                                "element": r.element, f"{metric}_pct": round(float(val), 1)}))
    orphan = assessed[assessed["original"].isna()][["batch", "sample_id", "parent_id"]].drop_duplicates()
    for r in orphan.itertuples():
        out.append(Issue("duplicate_missing_parent", "warning", TABLE,
                         f"duplicate {r.sample_id}: original sample {r.parent_id} not found in assay table",
                         None, {"batch": r.batch, "sample_id": r.sample_id, "parent_id": r.parent_id}))
    low = ~summary["meets_target"] & summary["n_assessed"].gt(0) & summary["min_pass_rate_pct"].notna()
    for r in summary[low].itertuples():
        out.append(Issue("duplicate_pass_rate", "warning", TABLE,
                         f"{r.qc_type} {r.element}: {r.pass_rate_pct:.0f} % of {r.n_assessed} pairs within "
                         f"{r.limit_pct:g} % {metric.upper()}, target {r.min_pass_rate_pct:g} %",
                         None, {"qc_type": r.qc_type, "element": r.element,
                                "pass_rate_pct": round(float(r.pass_rate_pct), 1)}))
    return out
