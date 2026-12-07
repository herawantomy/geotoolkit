"""Certified reference material (CRM) checks: z-scores, control-chart rules and bias.

A CRM result is scored as ``z = (value - certified) / sd`` with the certified mean and one standard deviation
from the certificate. Default rules (all configurable):

* ``|z| > 2`` - warning
* ``|z| > 3`` - fail (the batch should be re-assayed for that element)
* two consecutive warnings of the same CRM and element on the same side of the mean - fail (a drift or bias
  that single results do not show)
* ``|bias| > 5 %`` of the certified value over all results of a CRM - warning for the laboratory

Errors: a CRM result with no certified value is an ``error`` issue ``crm_no_standard`` ("missing standard
certificate"), and a certificate with an SD of zero, a negative SD or no SD is an ``error`` issue
``crm_invalid_sd``; neither is scored. Missing columns, results stored as text (``"<0.01"``) and a standards
table that lists the same CRM and element twice raise :class:`~geotoolkit.common.DataError`.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from geotoolkit.common import DataError, Issue, require_columns, require_numeric

TABLE = "qaqc"
UNSCORED = ("no_standard", "invalid_sd")


def _sequence(qaqc: pd.DataFrame) -> pd.Series:
    """Analytical sequence number: from an ``order`` column if present, else the row order."""
    if "order" in qaqc.columns:
        return qaqc["order"].rank(method="first").astype(int) - 1
    return pd.Series(np.arange(len(qaqc)), index=qaqc.index)


def classify_z(z: pd.Series, warning_sd: float = 2.0, fail_sd: float = 3.0) -> pd.Series:
    """Return ``"pass"``, ``"warning"`` or ``"fail"`` for each z-score.

    Args:
        z: z-scores ``(value - certified) / sd``.
        warning_sd: ``|z|`` above this is a warning.
        fail_sd: ``|z|`` above this is a fail.

    Returns:
        Status per z-score, aligned with ``z`` (NaN z-scores pass).
    """
    az = z.abs()
    status = np.select([az > fail_sd, az > warning_sd], ["fail", "warning"], default="pass")
    return pd.Series(status, index=z.index)


def crm_results(qaqc: pd.DataFrame, standards: pd.DataFrame, elements: Iterable[str], crm_type: str = "CRM",
                warning_sd: float = 2.0, fail_sd: float = 3.0) -> pd.DataFrame:
    """Return one row per CRM result and element with certified value, z-score and status.

    Rows whose CRM/element has no certified value get ``NaN`` z-scores and status ``"no_standard"``; rows whose
    certificate has an SD that is missing, zero or negative get status ``"invalid_sd"``.

    Args:
        qaqc: inserted control samples (standard ``qaqc`` columns plus one column per element).
        standards: certified values with ``qc_name``, ``element``, ``certified`` and ``sd``, in the units of the
            data.
        elements: element columns to score.
        crm_type: ``qc_type`` value that marks a CRM.
        warning_sd: ``|z|`` above this is a warning.
        fail_sd: ``|z|`` above this is a fail.

    Returns:
        Long table with ``seq``, ``batch``, ``qc_name``, ``sample_id``, ``element``, ``value``, ``certified``,
        ``sd``, ``z`` and ``status``, sorted by CRM, element and sequence.

    Raises:
        DataError: a required column is missing, a result or certified value is text, or the standards table
            lists a CRM and element more than once.
    """
    require_columns(qaqc, ("batch", "qc_type", "qc_name", "sample_id"), "qaqc")
    require_columns(standards, ("qc_name", "element", "certified", "sd"), "standards")
    require_numeric(standards, ("certified", "sd"), "standards")
    dup = standards[standards.duplicated(["qc_name", "element"], keep=False)][["qc_name", "element"]]
    if not dup.empty:
        pairs = sorted({f"{r.qc_name} {r.element}" for r in dup.itertuples()})
        raise DataError(f"standards table lists these CRM / element pairs more than once: {', '.join(pairs)}; "
                        "keep one certificate row per pair")
    crm = qaqc[qaqc["qc_type"] == crm_type].copy()
    crm["seq"] = _sequence(qaqc).loc[crm.index]
    present = [e for e in elements if e in crm.columns]
    require_numeric(crm, present, "qaqc")
    long = crm.melt(id_vars=["seq", "batch", "qc_name", "sample_id"], value_vars=present,
                    var_name="element", value_name="value").dropna(subset=["value"])
    out = long.merge(standards[["qc_name", "element", "certified", "sd"]], on=["qc_name", "element"], how="left")
    out["value"] = out["value"].astype(float)
    bad_sd = out["certified"].notna() & ~(out["sd"] > 0)
    out["z"] = ((out["value"] - out["certified"]) / out["sd"]).where(~bad_sd)
    status = classify_z(out["z"], warning_sd, fail_sd).where(~bad_sd, "invalid_sd")
    out["status"] = status.where(out["certified"].notna(), "no_standard")
    return out.sort_values(["qc_name", "element", "seq"]).reset_index(drop=True)


def consecutive_warnings(results: pd.DataFrame, warning_sd: float = 2.0, run_length: int = 2) -> pd.Series:
    """Flag results that complete a run of ``run_length`` consecutive warnings on the same side of the mean.

    Runs are counted per CRM and element in analytical sequence; failures (``|z| > fail``) also count towards a
    run. Returns a boolean Series aligned with ``results`` (only warning rows can be flagged).

    Args:
        results: output of :func:`crm_results`.
        warning_sd: ``|z|`` above this counts towards a run.
        run_length: number of consecutive results that make a run; below 2 nothing is flagged.

    Returns:
        Boolean Series aligned with ``results``.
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
    """Summarise each CRM and element: count, observed mean and SD, bias % and warning / fail counts.

    Args:
        results: output of :func:`crm_results` (unscored rows are left out).

    Returns:
        One row per CRM and element with ``n``, ``certified``, ``sd``, ``mean``, ``observed_sd``, ``n_warning``,
        ``n_fail`` and ``bias_pct`` (%; NaN for a certified value of zero).
    """
    scored = results[~results["status"].isin(UNSCORED)]
    grp = scored.groupby(["qc_name", "element"])
    out = grp.agg(n=("value", "size"), certified=("certified", "first"), sd=("sd", "first"),
                  mean=("value", "mean"), observed_sd=("value", "std"),
                  n_warning=("status", lambda s: int((s == "warning").sum())),
                  n_fail=("status", lambda s: int((s == "fail").sum()))).reset_index()
    cert = out["certified"].where(out["certified"] != 0)          # bias % is undefined for a zero certificate
    out["bias_pct"] = (out["mean"] - cert) / cert * 100.0
    return out


def _result_issue(check: str, severity: str, r: pd.Series, text: str) -> Issue:
    return Issue(check, severity, TABLE, f"{r.qc_name} {r.element} = {r.value:g} ({text}) in batch {r.batch}",
                 None, {"batch": r.batch, "sample_id": r.sample_id, "qc_name": r.qc_name, "element": r.element,
                        "value": r.value, "certified": r.certified, "z": round(float(r.z), 2)})


def check_crm(results: pd.DataFrame, warning_sd: float = 2.0, consecutive: int = 2) -> list[Issue]:
    """Return issues for failed CRMs (error), consecutive warnings (error), single warnings (warning), CRMs or
    elements without a certified value (error ``crm_no_standard``) and certificates with an invalid SD (error
    ``crm_invalid_sd``).

    Args:
        results: output of :func:`crm_results`.
        warning_sd: ``|z|`` above this is a warning.
        consecutive: run length of same-side warnings that counts as a fail (see :func:`consecutive_warnings`).

    Returns:
        The issues, in result order followed by certificate problems.
    """
    out: list[Issue] = []
    run_flags = consecutive_warnings(results, warning_sd, consecutive)
    for (_, r), run_flag in zip(results.iterrows(), run_flags.to_numpy(), strict=True):
        if r.status == "fail":
            out.append(_result_issue("crm_fail", "error", r, f"z = {r.z:+.1f}"))
        elif r.status == "warning" and run_flag:
            out.append(_result_issue("crm_consecutive_warning", "error", r,
                                     f"z = {r.z:+.1f}, {consecutive} consecutive warnings"))
        elif r.status == "warning":
            out.append(_result_issue("crm_warning", "warning", r, f"z = {r.z:+.1f}"))
    missing = results[results["status"] == "no_standard"][["qc_name", "element"]].drop_duplicates()
    for r in missing.itertuples():
        out.append(Issue("crm_no_standard", "error", TABLE,
                         f"missing standard certificate: no certified value for {r.qc_name} {r.element}; "
                         "results not scored", None, {"qc_name": r.qc_name, "element": r.element}))
    bad_sd = results[results["status"] == "invalid_sd"][["qc_name", "element", "sd"]].drop_duplicates(
        ["qc_name", "element"])
    for r in bad_sd.itertuples():
        out.append(Issue("crm_invalid_sd", "error", TABLE,
                         f"certificate SD of {r.qc_name} {r.element} is {r.sd} (must be positive); results not "
                         "scored", None, {"qc_name": r.qc_name, "element": r.element, "sd": r.sd}))
    return out


def check_crm_bias(bias: pd.DataFrame, limit_pct: float = 5.0, min_results: int = 3) -> list[Issue]:
    """Flag CRMs whose mean departs from the certified value by more than ``limit_pct`` percent.

    Args:
        bias: output of :func:`crm_bias`.
        limit_pct: largest acceptable absolute bias in %.
        min_results: CRMs with fewer results are not judged.

    Returns:
        One ``crm_bias`` warning per CRM and element outside the limit.
    """
    bad = bias[(bias["n"] >= min_results) & (bias["bias_pct"].abs() > limit_pct)]
    return [Issue("crm_bias", "warning", TABLE,
                  f"{r.qc_name} {r.element} mean bias {r.bias_pct:+.1f} % over {r.n} results (limit {limit_pct} %)",
                  None, {"qc_name": r.qc_name, "element": r.element, "bias_pct": round(float(r.bias_pct), 2)})
            for r in bad.itertuples()]
