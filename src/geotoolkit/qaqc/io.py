"""Load QA/QC tables from CSV and map source column names to the standard names.

Standard columns:

* ``qaqc`` (inserted control samples): ``batch``, ``qc_type``, ``qc_name``, ``sample_id``, ``parent_id``
  plus one column per element. ``parent_id`` is the original sample of a duplicate (empty otherwise). An
  optional ``order`` column (number or date) sets the analytical sequence; without it the file order is used.
* ``standards`` (certified values): ``qc_name``, ``element``, ``certified``, ``sd``.
* ``assay`` (routine samples, needed for duplicates): ``sample_id`` plus one column per element.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from geotoolkit.common import DataError

STANDARD = {
    "qaqc": ["batch", "qc_type", "qc_name", "sample_id"],
    "standards": ["qc_name", "element", "certified", "sd"],
    "assay": ["sample_id"],
}

_ID_COLUMNS = ("batch", "qc_type", "qc_name", "sample_id", "parent_id")


def rename_columns(df: pd.DataFrame, mapping: dict[str, str] | None) -> pd.DataFrame:
    """Rename source columns to the standard names. ``mapping`` is ``{standard_name: source_name}``.

    Args:
        df: source table.
        mapping: ``{standard_name: source_name}``; ``None`` or empty leaves ``df`` unchanged.

    Returns:
        The table with mapped columns renamed (source names not present are ignored).
    """
    if not mapping:
        return df
    return df.rename(columns={src: std for std, src in mapping.items() if src in df.columns})


def prepare_table(df: pd.DataFrame, table: str, mapping: dict[str, str] | None = None,
                  source: str = "table") -> pd.DataFrame:
    """Apply the column mapping, check required columns and clean ID columns (text, no padding).

    Args:
        df: source table.
        table: table kind, ``"qaqc"``, ``"standards"`` or ``"assay"``.
        mapping: ``{standard_name: source_name}`` column mapping.
        source: name of the table used in error messages.

    Returns:
        A copy with standard column names, stripped text IDs and (for ``"qaqc"``) a ``parent_id`` column.

    Raises:
        DataError: a required standard column is missing after the mapping.
    """
    df = rename_columns(df.copy(), mapping)
    missing = [c for c in STANDARD.get(table, []) if c not in df.columns]
    if missing:
        raise DataError(f"{table} table {source} is missing columns: {', '.join(missing)}")
    for col in _ID_COLUMNS:
        if col in df.columns:
            df[col] = df[col].where(df[col].isna(), df[col].astype(str).str.strip())
    if table == "qaqc" and "parent_id" not in df.columns:
        df["parent_id"] = pd.NA
    return df


def load_table(path: str | Path, table: str, mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Read one CSV table, apply the column mapping and check the required standard columns exist.

    Args:
        path: CSV file.
        table: table kind, ``"qaqc"``, ``"standards"`` or ``"assay"``.
        mapping: ``{standard_name: source_name}`` column mapping.

    Returns:
        The prepared table (see :func:`prepare_table`).

    Raises:
        DataError: the file is empty or a required column is missing.
    """
    try:
        raw = pd.read_csv(path)
    except pd.errors.EmptyDataError as exc:
        raise DataError(f"{table} table {Path(path).name} is empty (no header row)") from exc
    return prepare_table(raw, table, mapping, source=Path(path).name)
