"""Run the full assay QA/QC from tables or a YAML configuration and write tables and charts."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from geotoolkit.common import DataError, Issue, issues_to_frame, load_config, resolve, summarise
from geotoolkit.figure_style import save_figure

from . import blanks, crm, duplicates
from .batch import batch_status, qc_insertion_counts
from .io import load_table
from .plots import plot_blanks, plot_crm_control, plot_duplicates

DEFAULTS: dict[str, Any] = {
    "qc_types": {"crm": "CRM", "blank": "BLANK"},
    "crm": {"warning_sd": 2.0, "fail_sd": 3.0, "consecutive_warnings": 2, "bias_limit_pct": 5.0},
    "blanks": {"fail_multiple": 5.0, "warn_multiple": None},
    "duplicates": {"metric": "hard", "min_mean_dl_multiple": 10.0, "pair_severity": "error",
                   "types": {"FDUP": {"limit_pct": 20.0, "min_pass_rate": 90.0}}},
}


@dataclass
class QaqcResult:
    """Issues and result tables of one QA/QC run."""

    issues: list[Issue]
    crm: pd.DataFrame
    crm_bias: pd.DataFrame
    blanks: pd.DataFrame
    duplicates: pd.DataFrame
    precision: pd.DataFrame
    batches: pd.DataFrame
    settings: dict[str, Any] = field(default_factory=dict)

    @property
    def table(self) -> pd.DataFrame:
        """All issues as a DataFrame."""
        return issues_to_frame(self.issues)

    @property
    def summary(self) -> pd.DataFrame:
        """Issue counts per check and severity."""
        return summarise(self.issues)

    def count(self, severity: str | None = None) -> int:
        """Number of issues, optionally of one severity.

        Args:
            severity: ``"error"``, ``"warning"`` or ``"info"``; ``None`` counts all issues.

        Returns:
            The issue count.
        """
        return sum(1 for i in self.issues if severity is None or i.severity == severity)

    def failed_batches(self) -> list[str]:
        """Batches with status ``fail``.

        Returns:
            Batch names, in batch order.
        """
        return self.batches.loc[self.batches["status"] == "fail", "batch"].tolist()

    def write(self, folder: str | Path, charts: bool = False) -> dict[str, Path]:
        """Write issues, summary, batch status and result tables as CSV (and charts as PNG) into ``folder``.

        Args:
            folder: output folder, created if needed.
            charts: also write the QA/QC charts into ``folder/charts``.

        Returns:
            Written path per table name (charts as ``chart_00``, ``chart_01`` ...).
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        tables = {"issues": self.table, "summary": self.summary, "batch_status": self.batches,
                  "crm_results": self.crm, "crm_bias": self.crm_bias, "blank_results": self.blanks,
                  "duplicate_pairs": self.duplicates, "duplicate_precision": self.precision}
        paths = {}
        for name, frame in tables.items():
            paths[name] = folder / f"{name}.csv"
            frame.to_csv(paths[name], index=False)
        if charts:
            for i, p in enumerate(write_charts(self, folder / "charts")):
                paths[f"chart_{i:02d}"] = p
        return paths


def _merge(defaults: Mapping[str, Any], given: Mapping[str, Any] | None) -> dict[str, Any]:
    """Merge user settings over the defaults, one level deep."""
    out = {k: dict(v) if isinstance(v, dict) else v for k, v in defaults.items()}
    for k, v in (given or {}).items():
        out[k] = {**out[k], **v} if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def run_qaqc(qaqc: pd.DataFrame, standards: pd.DataFrame, assay: pd.DataFrame | None = None, *,
             elements: Iterable[str], detection_limits: Mapping[str, float],
             settings: Mapping[str, Any] | None = None) -> QaqcResult:
    """Run CRM, blank and duplicate checks on in-memory tables and build the batch status table.

    ``settings`` overrides :data:`DEFAULTS` (keys ``qc_types``, ``crm``, ``blanks``, ``duplicates``). Without an
    ``assay`` table duplicates cannot be paired with their originals and are skipped.

    Args:
        qaqc: inserted control samples (standard ``qaqc`` columns plus one column per element).
        standards: certified values per CRM and element.
        assay: routine samples, the originals of duplicates; optional.
        elements: element columns to check.
        detection_limits: detection limit per element, in the units of the data.
        settings: overrides of :data:`DEFAULTS`, merged one level deep.

    Returns:
        Issues and result tables of the run.

    Raises:
        DataError: no element is given, none of the elements is a column of ``qaqc``, a required column is
            missing, results are text, or the standards table is invalid (see :func:`crm_results`).
    """
    s = _merge(DEFAULTS, settings)
    elements = list(elements)
    if not elements:
        raise DataError("no elements given for the QA/QC")
    if not qaqc.empty and not any(e in qaqc.columns for e in elements):
        raise DataError(f"none of the elements {', '.join(elements)} is a column of the qaqc table")
    c, b, d = s["crm"], s["blanks"], s["duplicates"]
    issues: list[Issue] = []

    crm_res = crm.crm_results(qaqc, standards, elements, s["qc_types"]["crm"], c["warning_sd"], c["fail_sd"])
    bias = crm.crm_bias(crm_res)
    issues += crm.check_crm(crm_res, c["warning_sd"], c["consecutive_warnings"])
    issues += crm.check_crm_bias(bias, c["bias_limit_pct"])

    blank_res = blanks.blank_results(qaqc, elements, detection_limits, s["qc_types"]["blank"],
                                     b["fail_multiple"], b["warn_multiple"])
    issues += blanks.check_blanks(blank_res, b["fail_multiple"])

    types = d["types"] or {}
    pairs = duplicates.duplicate_pairs(qaqc, assay if assay is not None else pd.DataFrame(columns=["sample_id"]),
                                       elements, types)
    assessed = duplicates.assess_pairs(pairs, {k: v["limit_pct"] for k, v in types.items()}, detection_limits,
                                       d["metric"], d["min_mean_dl_multiple"])
    precision = duplicates.precision_summary(assessed, {k: v.get("min_pass_rate") for k, v in types.items()})
    if assay is not None:
        issues += duplicates.check_assay_sample_ids(assay)
        issues += duplicates.check_duplicates(assessed, precision, d["metric"], d["pair_severity"])

    all_batches = set(qaqc["batch"].dropna()) | (set(assay["batch"].dropna()) if assay is not None
                                                  and "batch" in assay else set())
    status = batch_status(issues, sorted(map(str, all_batches)), qc_insertion_counts(qaqc))
    return QaqcResult(issues, crm_res, bias, blank_res, assessed, precision, status, s)


def run_from_config(config_path: str | Path) -> QaqcResult:
    """Load the tables named in a YAML config and run the QA/QC.

    Example config (see ``examples/qaqc/config.yaml``)::

        tables:
          qaqc: ../data/qaqc.csv          # inserted CRMs, blanks and duplicates
          standards: ../data/crm.csv      # certified mean and SD per CRM and element
          assay: ../data/assay.csv        # routine samples (originals of duplicates)
        elements: [Au, Cu]
        detection_limits: {Au: 0.005, Cu: 0.001}
        crm: {warning_sd: 2, fail_sd: 3, consecutive_warnings: 2, bias_limit_pct: 5}
        blanks: {fail_multiple: 5, warn_multiple: 3}
        duplicates:
          metric: hard
          types: {FDUP: {limit_pct: 20, min_pass_rate: 90}}

    Args:
        config_path: YAML configuration file; table paths are relative to it.

    Returns:
        Issues and result tables of the run.

    Raises:
        ConfigError: the configuration file is missing, invalid or lacks a required key.
        DataError: a table is invalid (see :func:`run_qaqc`).
    """
    cfg = load_config(config_path, required=("tables", "elements", "detection_limits"))
    cols = cfg.get("columns", {}) or {}
    tables = cfg["tables"]
    qaqc = load_table(resolve(cfg, tables["qaqc"]), "qaqc", cols.get("qaqc"))
    standards = load_table(resolve(cfg, tables["standards"]), "standards", cols.get("standards"))
    assay = load_table(resolve(cfg, tables["assay"]), "assay", cols.get("assay")) if "assay" in tables else None
    settings: dict[str, Any] = {k: cfg[k] for k in ("qc_types", "crm", "blanks", "duplicates") if k in cfg}
    return run_qaqc(qaqc, standards, assay, elements=cfg["elements"], detection_limits=cfg["detection_limits"],
                    settings=settings)


def write_charts(result: QaqcResult, folder: str | Path, units: Mapping[str, str] | None = None,
                 dpi: int = 200) -> list[Path]:
    """Write a control chart per CRM and element, a blank chart per element and a duplicate scatter per
    duplicate type and element as PNG files. Returns the written paths.

    Args:
        result: QA/QC run result.
        folder: output folder, created if needed.
        units: unit per element for the axis labels, e.g. ``{"Au": "g/t"}``.
        dpi: resolution of the PNG files.

    Returns:
        The written paths.
    """
    folder = Path(folder)
    units = units or {}
    s = result.settings or _merge(DEFAULTS, None)
    written: list[Path] = []
    scored = result.crm[~result.crm["status"].isin(crm.UNSCORED)]
    for (name, el), _ in scored.groupby(["qc_name", "element"]):
        fig = plot_crm_control(result.crm, name, el, units.get(el))
        written += save_figure(fig, folder / f"crm_{_safe(name)}_{el}.png", dpi=dpi)
    for el in result.blanks["element"].unique():
        fig = plot_blanks(result.blanks, el, s["blanks"]["fail_multiple"], s["blanks"]["warn_multiple"], units.get(el))
        written += save_figure(fig, folder / f"blank_{el}.png", dpi=dpi)
    pairs = result.duplicates.dropna(subset=["original", "duplicate"])
    pairs = pairs[(pairs["original"] > 0) & (pairs["duplicate"] > 0)]
    for (qc_type, el), _ in pairs.groupby(["qc_type", "element"]):
        fig = plot_duplicates(result.duplicates, el, qc_type, s["duplicates"]["metric"], units.get(el))
        written += save_figure(fig, folder / f"duplicate_{_safe(qc_type)}_{el}.png", dpi=dpi)
    return written


def _safe(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(text))
