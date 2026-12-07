"""Run the full drillhole validation from a YAML configuration and write a report."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from geotoolkit.common import Issue, issues_to_frame, load_config, resolve, summarise

from . import checks
from .io import load_table


@dataclass
class ValidationResult:
    """Issues found plus convenience views."""

    issues: list[Issue]

    @property
    def table(self) -> pd.DataFrame:
        """All issues as a DataFrame, one row per issue."""
        return issues_to_frame(self.issues)

    @property
    def summary(self) -> pd.DataFrame:
        """Issue counts per severity and check, most serious first."""
        return summarise(self.issues)

    def count(self, severity: str | None = None) -> int:
        """Count issues, optionally of one severity only.

        Args:
            severity: ``"error"``, ``"warning"`` or ``"info"``; ``None`` counts every issue.

        Returns:
            Number of matching issues.
        """
        return sum(1 for i in self.issues if severity is None or i.severity == severity)

    def write(self, folder: str | Path) -> dict[str, Path]:
        """Write ``issues.csv`` and ``summary.csv`` into ``folder``.

        Args:
            folder: output folder; created if missing.

        Returns:
            Mapping ``{"issues": path, "summary": path}``.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        paths = {"issues": folder / "issues.csv", "summary": folder / "summary.csv"}
        self.table.to_csv(paths["issues"], index=False)
        self.summary.to_csv(paths["summary"], index=False)
        return paths


def validate_tables(collar: pd.DataFrame, survey: pd.DataFrame | None = None,
                    intervals: dict[str, pd.DataFrame] | None = None, *, bounds: dict[str, float] | None = None,
                    elements: tuple[str, ...] = (), upper_limits: dict[str, float] | None = None,
                    max_dls_per_30m: float = 3.0) -> ValidationResult:
    """Run every check on in-memory tables. ``intervals`` maps a table name to its DataFrame.

    Args:
        collar: collar table with standard column names.
        survey: optional survey table.
        intervals: optional ``{table_name: DataFrame}`` of interval tables (assay, lithology ...).
        bounds: optional project extent ``{xmin, xmax, ymin, ymax}`` (m).
        elements: element columns of the ``assay`` table to check.
        upper_limits: optional plausible maximum per element, in the data units.
        max_dls_per_30m: dogleg severity limit (degrees per 30 m).

    Returns:
        All issues found.
    """
    issues: list[Issue] = []
    issues += checks.check_collar_duplicates(collar)
    issues += checks.check_collar_missing_coordinates(collar)
    if bounds:
        issues += checks.check_collar_bounds(collar, bounds)
    if survey is not None:
        issues += checks.check_orphans(survey, collar, "survey")
        issues += checks.check_survey_ranges(survey)
        issues += checks.check_survey_depth(survey, collar)
        issues += checks.check_survey_dogleg(survey, max_dls_per_30m)
    for name, df in (intervals or {}).items():
        issues += checks.check_orphans(df, collar, name)
        issues += checks.check_interval_geometry(df, name)
        issues += checks.check_interval_depth(df, collar, name)
        if name == "assay" and elements:
            issues += checks.check_grade_values(df, elements, upper_limits)
    return ValidationResult(issues)


def validate_from_config(config_path: str | Path) -> ValidationResult:
    """Load tables named in a YAML config and validate them.

    Example config (see ``examples/drillhole_qc/config.yaml``)::

        tables:
          collar: data/collar.csv
          survey: data/survey.csv
          assay: data/assay.csv
        columns:            # optional {standard_name: your_column}
          collar: {hole_id: HOLEID, x: EAST, y: NORTH, z: RL, max_depth: DEPTH}
        bounds: {xmin: 1000, xmax: 3000, ymin: 5000, ymax: 7000}
        elements: [Au, Cu]
        upper_limits: {Au: 100, Cu: 30}
        max_dogleg_per_30m: 3.0

    Args:
        config_path: YAML configuration file.

    Returns:
        All issues found.
    """
    cfg = load_config(config_path, required=("tables",))
    cols = cfg.get("columns", {}) or {}
    tables = cfg["tables"]
    collar = load_table(resolve(cfg, tables["collar"]), "collar", cols.get("collar"))
    survey = load_table(resolve(cfg, tables["survey"]), "survey", cols.get("survey")) if "survey" in tables else None
    intervals = {name: load_table(resolve(cfg, p), name, cols.get(name))
                 for name, p in tables.items() if name not in ("collar", "survey")}
    return validate_tables(collar, survey, intervals, bounds=cfg.get("bounds"),
                           elements=tuple(cfg.get("elements", ())), upper_limits=cfg.get("upper_limits"),
                           max_dls_per_30m=float(cfg.get("max_dogleg_per_30m", 3.0)))
