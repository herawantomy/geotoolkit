"""Blank checks: contamination or carry-over measured as multiples of the detection limit.

A blank fails when its value is above ``fail_multiple`` x detection limit (default 5) and, optionally, gives a
warning above ``warn_multiple`` x detection limit.

Errors: a detection limit that is zero, negative or not a number, a missing column and blank results stored as
text (``"<0.01"``) raise :class:`~geotoolkit.common.DataError`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np
import pandas as pd

from geotoolkit.common import DataError, Issue, require_columns, require_numeric

TABLE = "qaqc"


def blank_results(qaqc: pd.DataFrame, elements: Iterable[str], detection_limits: Mapping[str, float],
                  blank_type: str = "BLANK", fail_multiple: float = 5.0,
                  warn_multiple: float | None = None) -> pd.DataFrame:
    """Return one row per blank and element with detection limit, value / DL multiple and status.

    Elements without a detection limit are skipped (a blank cannot be judged without one).

    Args:
        qaqc: inserted control samples (standard ``qaqc`` columns plus one column per element).
        elements: element columns to check.
        detection_limits: detection limit per element, in the units of the data.
        blank_type: ``qc_type`` value that marks a blank.
        fail_multiple: a blank fails above this multiple of the detection limit.
        warn_multiple: a blank gives a warning above this multiple of the detection limit; ``None`` = no
            warning band.

    Returns:
        Long table with ``seq``, ``batch``, ``qc_name``, ``sample_id``, ``element``, ``value``,
        ``detection_limit``, ``dl_multiple`` and ``status`` (``pass``/``warning``/``fail``).

    Raises:
        DataError: a required column is missing, a blank result is text, or a detection limit is not positive.
    """
    require_columns(qaqc, ("batch", "qc_type", "qc_name", "sample_id"), "qaqc")
    blanks = qaqc[qaqc["qc_type"] == blank_type].copy()
    blanks["seq"] = np.arange(len(blanks))
    present = [e for e in elements if e in blanks.columns and e in detection_limits]
    bad = {e: detection_limits[e] for e in present if not _positive_number(detection_limits[e])}
    if bad:
        raise DataError(f"detection limits must be positive numbers, got {bad}")
    require_numeric(blanks, present, "qaqc")
    long = blanks.melt(id_vars=["seq", "batch", "qc_name", "sample_id"], value_vars=present,
                       var_name="element", value_name="value").dropna(subset=["value"])
    long["value"] = long["value"].astype(float)
    long["detection_limit"] = long["element"].map(detection_limits).astype(float)
    long["dl_multiple"] = long["value"] / long["detection_limit"]
    warn = np.inf if warn_multiple is None else warn_multiple
    long["status"] = np.select([long["dl_multiple"] > fail_multiple, long["dl_multiple"] > warn],
                               ["fail", "warning"], default="pass")
    return long.sort_values(["element", "seq"]).reset_index(drop=True)


def _positive_number(value: Any) -> bool:
    try:
        return float(value) > 0          # NaN compares False
    except (TypeError, ValueError):
        return False


def check_blanks(results: pd.DataFrame, fail_multiple: float = 5.0) -> list[Issue]:
    """Return an error for each failed blank and a warning for each blank in the warning band.

    Args:
        results: output of :func:`blank_results`.
        fail_multiple: failure multiple of the detection limit, quoted in the issue message.

    Returns:
        One ``blank_fail`` (error) or ``blank_warning`` (warning) issue per blank result that did not pass.
    """
    out = []
    for r in results[results["status"] != "pass"].itertuples():
        fail = r.status == "fail"
        out.append(Issue("blank_fail" if fail else "blank_warning", "error" if fail else "warning", TABLE,
                         f"blank {r.sample_id} {r.element} = {r.value:g} is {r.dl_multiple:.0f} x detection limit"
                         f"{f' (fail above {fail_multiple:g} x)' if fail else ''} in batch {r.batch}",
                         None, {"batch": r.batch, "sample_id": r.sample_id, "element": r.element,
                                "value": r.value, "detection_limit": r.detection_limit}))
    return out
