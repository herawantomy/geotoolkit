"""Certified reference material (CRM) checks: z-scores, control-chart rules and bias.

A CRM result is scored as ``z = (value - certified) / sd`` with the certified mean and one standard deviation
from the certificate. Default rules (all configurable):

* ``|z| > 2`` - warning
* ``|z| > 3`` - fail (the batch should be re-assayed for that element)
* two consecutive warnings of the same CRM and element on the same side of the mean - fail (a drift or bias
  that single results do not show)
* ``|bias| > 5 %`` of the certified value over all results of a CRM - warning for the laboratory
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from geotoolkit.common import Issue

TABLE = "qaqc"


def _sequence(qaqc: pd.DataFrame) -> pd.Series:
    """Analytical sequence number: from an ``order`` column if present, else the row order."""
    if "order" in qaqc.columns:
        return qaqc["order"].rank(method="first").astype(int) - 1
    return pd.Series(np.arange(len(qaqc)), index=qaqc.index)


def classify_z(z: pd.Series, warning_sd: float = 2.0, fail_sd: float = 3.0) -> pd.Series:
    """Return ``"pass"``, ``"warning"`` or ``"fail"`` for each z-score."""
    az = z.abs()
    status = np.select([az > fail_sd, az > warning_sd], ["fail", "warning"], default="pass")
    return pd.Series(status, index=z.index)


def crm_results(qaqc: pd.DataFrame, standards: pd.DataFrame, elements: Iterable[str], crm_type: str = "CRM",
                warning_sd: float = 2.0, fail_sd: float = 3.0) -> pd.DataFrame:
    """Return one row per CRM result and element with certified value, z-score and status.

    Rows whose CRM/element has no certified value get ``NaN`` z-scores and status ``"no_standard"``.
    """
    crm = qaqc[qaqc["qc_type"] == crm_type].copy()
    crm["seq"] = _sequence(qaqc).loc[crm.index]
    present = [e for e in elements if e in crm.columns]
    long = crm.melt(id_vars=["seq", "batch", "qc_name", "sample_id"], value_vars=present,
                    var_name="element", value_name="value").dropna(subset=["value"])
    out = long.merge(standards[["qc_name", "element", "certified", "sd"]], on=["qc_name", "element"], how="left")
    out["z"] = (out["value"] - out["certified"]) / out["sd"]
    out["status"] = classify_z(out["z"], warning_sd, fail_sd).where(out["certified"].notna(), "no_standard")
    return out.sort_values(["qc_name", "element", "seq"]).reset_index(drop=True)


def consecutive_warnings(results: pd.DataFrame, warning_sd: float = 2.0, run_length: int = 2) -> pd.Series:
    """Flag results that complete a run of ``run_length`` consecutive warnings on the same side of the mean.

    Runs are counted per CRM and element in analytical sequence; failures (``|z| > fail``) also count towards a
    run. Returns a boolean Series aligned with ``results`` (only warning rows can be flagged).
    """
    flags = pd.Series(False, index=results.index)
    if not run_length or run_length < 2:
        return flags
    for _, grp in results.sort_values("seq").groupby(["qc_name", "element"], sort=False):
        side = np.sign(grp["z"].fillna(0)) * (grp["z"].abs() > warning_sd)
        run, prev = 0, 0
        for idx, s in side.items():
            run = run + 1 if (s != 0 and s == prev) else int(s != 0)
            prev = s
            flags[idx] = run >= run_length and results.at[idx, "status"] == "warning"
    return flags


def crm_bias(results: pd.DataFrame) -> pd.DataFrame:
    """Summarise each CRM and element: count, observed mean and SD, bias % and warning / fail counts."""
    scored = results[results["status"] != "no_standard"]
    grp = scored.groupby(["qc_name", "element"])
    out = grp.agg(n=("value", "size"), certified=("certified", "first"), sd=("sd", "first"),
                  mean=("value", "mean"), observed_sd=("value", "std"),
                  n_warning=("status", lambda s: int((s == "warning").sum())),
                  n_fail=("status", lambda s: int((s == "fail").sum()))).reset_index()
    out["bias_pct"] = (out["mean"] - out["certified"]) / out["certified"] * 100.0
    return out


def _result_issue(check: str, severity: str, r: pd.Series, text: str) -> Issue:
    return Issue(check, severity, TABLE, f"{r.qc_name} {r.element} = {r.value:g} ({text}) in batch {r.batch}",
                 None, {"batch": r.batch, "sample_id": r.sample_id, "qc_name": r.qc_name, "element": r.element,
                        "value": r.value, "certified": r.certified, "z": round(float(r.z), 2)})


def check_crm(results: pd.DataFrame, warning_sd: float = 2.0, consecutive: int = 2) -> list[Issue]:
    """Return issues for failed CRMs (error), consecutive warnings (error), single warnings and CRMs or
    elements without a certified value (warning)."""
    out: list[Issue] = []
    run_flags = consecutive_warnings(results, warning_sd, consecutive)
    for idx, r in results.iterrows():
        if r.status == "fail":
            out.append(_result_issue("crm_fail", "error", r, f"z = {r.z:+.1f}"))
        elif r.status == "warning" and run_flags[idx]:
            out.append(_result_issue("crm_consecutive_warning", "error", r,
                                     f"z = {r.z:+.1f}, {consecutive} consecutive warnings"))
        elif r.status == "warning":
            out.append(_result_issue("crm_warning", "warning", r, f"z = {r.z:+.1f}"))
    missing = results[results["status"] == "no_standard"][["qc_name", "element"]].drop_duplicates()
    for r in missing.itertuples():
        out.append(Issue("crm_no_standard", "warning", TABLE,
                         f"no certified value for {r.qc_name} {r.element}; results not scored", None,
                         {"qc_name": r.qc_name, "element": r.element}))
    return out


def check_crm_bias(bias: pd.DataFrame, limit_pct: float = 5.0, min_results: int = 3) -> list[Issue]:
    """Flag CRMs whose mean departs from the certified value by more than ``limit_pct`` percent."""
    bad = bias[(bias["n"] >= min_results) & (bias["bias_pct"].abs() > limit_pct)]
    return [Issue("crm_bias", "warning", TABLE,
                  f"{r.qc_name} {r.element} mean bias {r.bias_pct:+.1f} % over {r.n} results (limit {limit_pct} %)",
                  None, {"qc_name": r.qc_name, "element": r.element, "bias_pct": round(float(r.bias_pct), 2)})
            for r in bad.itertuples()]
