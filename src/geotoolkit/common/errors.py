"""Exceptions and input guards shared by every module.

Two exception types cover bad input; both are :class:`ValueError` subclasses, so ``except ValueError`` still
catches them:

* :class:`ConfigError` - a YAML configuration is missing, unreadable or lacks a required key.
* :class:`DataError` - an input table or array cannot be processed: required columns are missing, the table is
  empty, grades are stored as text (``"<0.01"``), identifiers repeat where they must be unique, or the data are
  degenerate (zero variance, too few points).

Validation modules (``drillhole_qc``, ``qaqc``, ``mining_io.check_*``) report problems in the *data values* as
:class:`~geotoolkit.common.Issue` records instead, and raise only when the table itself cannot be read.
The guards below give one consistent error message per problem across modules.
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd


class ConfigError(ValueError):
    """Raised when a configuration file is missing required keys or has invalid values."""


class DataError(ValueError):
    """Raised when an input table or array is unusable (missing columns, empty, text grades, degenerate)."""


def require_columns(df: pd.DataFrame, columns: Iterable[str], table: str = "table") -> None:
    """Raise :class:`DataError` naming every column of ``columns`` that ``df`` does not have.

    Args:
        df: table to check.
        columns: column names that must be present.
        table: table name used in the error message.

    Raises:
        DataError: ``df`` is not a DataFrame, or one or more columns are missing.
    """
    if not isinstance(df, pd.DataFrame):
        raise DataError(f"{table} must be a pandas DataFrame, got {type(df).__name__}")
    missing = [c for c in dict.fromkeys(columns) if c not in df.columns]
    if missing:
        raise DataError(f"{table} table is missing required columns: {', '.join(map(str, missing))}")


def require_rows(df: pd.DataFrame, table: str = "table", minimum: int = 1) -> None:
    """Raise :class:`DataError` if ``df`` has fewer than ``minimum`` rows.

    Args:
        df: table to check.
        table: table name used in the error message.
        minimum: smallest acceptable number of rows.

    Raises:
        DataError: ``df`` has fewer than ``minimum`` rows.
    """
    if len(df) < minimum:
        what = "is empty" if len(df) == 0 else f"has {len(df)} rows"
        raise DataError(f"{table} table {what}; at least {minimum} row(s) are needed")


def non_numeric_examples(series: pd.Series, limit: int = 3) -> list[str]:
    """Up to ``limit`` distinct non-empty values of ``series`` that do not convert to a number.

    Args:
        series: column to inspect.
        limit: maximum number of examples returned.

    Returns:
        The offending values as strings, in order of first appearance (empty if all values are numeric).
    """
    bad = series.notna() & pd.to_numeric(series, errors="coerce").isna()
    return [str(v) for v in pd.unique(series[bad])[:limit]]


def require_numeric(df: pd.DataFrame, columns: Iterable[str], table: str = "table") -> None:
    """Raise :class:`DataError` if a column holds text that is not a number (e.g. ``"<0.01"`` or ``"NS"``).

    Missing values (NaN / empty) are allowed. The message names the column and shows example values so the
    user can convert below-detection text codes (``"<0.01"`` -> ``-0.01``) before loading.

    Args:
        df: table to check.
        columns: columns that must be numeric; columns not in ``df`` are skipped.
        table: table name used in the error message.

    Raises:
        DataError: a column holds values that do not convert to a number.
    """
    for col in columns:
        if col not in df.columns or pd.api.types.is_numeric_dtype(df[col]):
            continue
        examples = non_numeric_examples(df[col])
        if examples:
            raise DataError(
                f"{table} column {col!r} holds non-numeric values (e.g. {', '.join(repr(e) for e in examples)}); "
                "convert text codes to numbers before loading - below-detection '<0.01' -> -0.01, "
                "and blank out codes such as 'NS' or 'IS'")


def duplicated_values(series: pd.Series) -> list:
    """Sorted distinct values that occur more than once in ``series`` (NaN ignored).

    Args:
        series: values to inspect, e.g. a ``hole_id`` or ``sample_id`` column.

    Returns:
        The repeated values, sorted by their text form.
    """
    s = series.dropna()
    return sorted(pd.unique(s[s.duplicated(keep=False)]), key=str)
