"""Shared issue record used by every validation module.

Each check returns a list of :class:`Issue`. Collecting them in one structure keeps reports consistent across
modules (drillhole validation, QA/QC, estimation checks) and makes them easy to filter, count and export.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field

import pandas as pd

SEVERITIES = ("error", "warning", "info")


@dataclass(frozen=True)
class Issue:
    """One finding from a check.

    Attributes:
        check: short machine-readable check name, e.g. ``"interval_overlap"``.
        severity: ``"error"`` (data is wrong), ``"warning"`` (needs review) or ``"info"``.
        table: table the finding belongs to (``"collar"``, ``"survey"``, ``"assay"`` ...).
        hole_id: drillhole the finding refers to, if any.
        message: human-readable explanation.
        details: optional extra values (depths, measured values, limits).
    """

    check: str
    severity: str
    table: str
    message: str
    hole_id: str | None = None
    details: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"severity must be one of {SEVERITIES}, got {self.severity!r}")


def issues_to_frame(issues: Iterable[Issue]) -> pd.DataFrame:
    """Return issues as a tidy DataFrame (one row per issue, details flattened to text).

    Args:
        issues: issue records from one or more checks.

    Returns:
        DataFrame with columns ``severity``, ``check``, ``table``, ``hole_id``, ``message`` and ``details``.
    """
    rows = []
    for issue in issues:
        row = asdict(issue)
        row["details"] = "; ".join(f"{k}={v}" for k, v in issue.details.items())
        rows.append(row)
    columns = ["severity", "check", "table", "hole_id", "message", "details"]
    return pd.DataFrame(rows, columns=columns)


def summarise(issues: Iterable[Issue]) -> pd.DataFrame:
    """Count issues per check and severity, most serious first.

    Args:
        issues: issue records from one or more checks.

    Returns:
        DataFrame with columns ``severity``, ``check`` and ``count``, sorted errors first, then by count.
    """
    frame = issues_to_frame(issues)
    if frame.empty:
        return pd.DataFrame(columns=["severity", "check", "count"])
    order = {s: i for i, s in enumerate(SEVERITIES)}
    out = frame.groupby(["severity", "check"]).size().reset_index(name="count")
    return out.sort_values(["severity", "count"], key=lambda s: s.map(order) if s.name == "severity" else -s)
