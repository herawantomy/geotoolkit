"""Batch status table: one row per laboratory batch with pass / warning / fail and the reasons."""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from geotoolkit.common import Issue


def _reason(issue: Issue) -> str:
    """Short reason text, e.g. ``crm_fail STD-B Au``."""
    d = issue.details
    parts = [issue.check, d.get("qc_name") or d.get("sample_id"), d.get("element")]
    return " ".join(str(p) for p in parts if p)


def batch_status(issues: Iterable[Issue], batches: Iterable[str],
                 qc_counts: pd.DataFrame | None = None) -> pd.DataFrame:
    """Summarise issues per batch.

    A batch **fails** if it has any error (failed CRM, consecutive CRM warnings, failed blank, failed
    duplicate), shows a **warning** if it has warnings only, and **passes** otherwise. Issues without a batch
    (e.g. CRM bias over the whole programme) are not counted here. ``qc_counts`` (optional) is a table indexed
    by batch with the number of each QC type inserted, joined to the output. ``reasons`` lists the errors of a
    failed batch, or the warnings of a batch with warnings only.

    Args:
        issues: issues of all QA/QC checks (their ``details["batch"]`` assigns them to a batch).
        batches: every batch to report, including batches without issues.
        qc_counts: optional QC insertion counts per batch (see :func:`qc_insertion_counts`).

    Returns:
        One row per batch with ``batch``, ``status``, ``n_errors``, ``n_warnings``, ``reasons`` and any
        ``n_<qc_type>`` count columns, sorted by batch.
    """
    found: dict[str, dict[str, list[str]]] = {str(b): {"error": [], "warning": []} for b in batches}
    for issue in issues:
        b = issue.details.get("batch")
        if b is None or issue.severity == "info":
            continue
        found.setdefault(str(b), {"error": [], "warning": []})[issue.severity].append(_reason(issue))
    frame = pd.DataFrame([{"batch": b, "n_errors": len(r["error"]), "n_warnings": len(r["warning"]),
                           "reasons": "; ".join(r["error"] or r["warning"])} for b, r in found.items()],
                         columns=["batch", "n_errors", "n_warnings", "reasons"])
    frame["status"] = "pass"
    frame.loc[frame["n_warnings"] > 0, "status"] = "warning"
    frame.loc[frame["n_errors"] > 0, "status"] = "fail"
    frame = frame.sort_values("batch").reset_index(drop=True)
    if qc_counts is not None:
        frame = frame.merge(qc_counts, left_on="batch", right_index=True, how="left")
    return frame[["batch", "status", "n_errors", "n_warnings", "reasons"]
                 + [c for c in frame.columns if c.startswith("n_") and c not in ("n_errors", "n_warnings")]]


def qc_insertion_counts(qaqc: pd.DataFrame) -> pd.DataFrame:
    """Number of inserted QC samples of each type per batch (columns ``n_<qc_type>``).

    Args:
        qaqc: inserted control samples with ``batch`` and ``qc_type`` columns.

    Returns:
        Counts indexed by batch, one ``n_<qc_type>`` column per QC type (empty for an empty table).
    """
    if qaqc.empty:
        return pd.DataFrame(index=pd.Index([], name="batch"))
    counts = qaqc.groupby(["batch", "qc_type"]).size().unstack(fill_value=0)
    counts.columns = [f"n_{str(c).lower()}" for c in counts.columns]
    return counts
