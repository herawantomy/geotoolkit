"""Blank checks: contamination or carry-over measured as multiples of the detection limit.

A blank fails when its value is above ``fail_multiple`` x detection limit (default 5) and, optionally, gives a
warning above ``warn_multiple`` x detection limit.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from geotoolkit.common import Issue

TABLE = "qaqc"


def blank_results(qaqc: pd.DataFrame, elements: Iterable[str], detection_limits: dict[str, float],
                  blank_type: str = "BLANK", fail_multiple: float = 5.0,
                  warn_multiple: float | None = None) -> pd.DataFrame:
    """Return one row per blank and element with detection limit, value / DL multiple and status.

    Elements without a detection limit are skipped (a blank cannot be judged without one).
    """
    blanks = qaqc[qaqc["qc_type"] == blank_type].copy()
    blanks["seq"] = np.arange(len(blanks))
    present = [e for e in elements if e in blanks.columns and e in detection_limits]
    long = blanks.melt(id_vars=["seq", "batch", "qc_name", "sample_id"], value_vars=present,
                       var_name="element", value_name="value").dropna(subset=["value"])
    long["detection_limit"] = long["element"].map(detection_limits).astype(float)
    long["dl_multiple"] = long["value"] / long["detection_limit"]
    warn = np.inf if warn_multiple is None else warn_multiple
    long["status"] = np.select([long["dl_multiple"] > fail_multiple, long["dl_multiple"] > warn],
                               ["fail", "warning"], default="pass")
    return long.sort_values(["element", "seq"]).reset_index(drop=True)


def check_blanks(results: pd.DataFrame, fail_multiple: float = 5.0) -> list[Issue]:
    """Return an error for each failed blank and a warning for each blank in the warning band."""
    out = []
    for r in results[results["status"] != "pass"].itertuples():
        fail = r.status == "fail"
        out.append(Issue("blank_fail" if fail else "blank_warning", "error" if fail else "warning", TABLE,
                         f"blank {r.sample_id} {r.element} = {r.value:g} is {r.dl_multiple:.0f} x detection limit"
                         f"{f' (fail above {fail_multiple:g} x)' if fail else ''} in batch {r.batch}",
                         None, {"batch": r.batch, "sample_id": r.sample_id, "element": r.element,
                                "value": r.value, "detection_limit": r.detection_limit}))
    return out
