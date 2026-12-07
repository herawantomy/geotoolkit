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

STANDARD = {
    "qaqc": ["batch", "qc_type", "qc_name", "sample_id"],
    "standards": ["qc_name", "element", "certified", "sd"],
    "assay": ["sample_id"],
}

_ID_COLUMNS = ("batch", "qc_type", "qc_name", "sample_id", "parent_id")


def rename_columns(df: pd.DataFrame, mapping: dict[str, str] | None) -> pd.DataFrame:
    """Rename source columns to the standard names. ``mapping`` is ``{standard_name: source_name}``."""
    if not mapping:
        return df
    return df.rename(columns={src: std for std, src in mapping.items() if src in df.columns})


def prepare_table(df: pd.DataFrame, table: str, mapping: dict[str, str] | None = None,
                  source: str = "table") -> pd.DataFrame:
    """Apply the column mapping, check required columns and clean ID columns (text, no padding)."""
    df = rename_columns(df.copy(), mapping)
    missing = [c for c in STANDARD.get(table, []) if c not in df.columns]
    if missing:
        raise ValueError(f"{table} table {source} is missing columns: {', '.join(missing)}")
    for col in _ID_COLUMNS:
        if col in df.columns:
            df[col] = df[col].where(df[col].isna(), df[col].astype(str).str.strip())
    if table == "qaqc" and "parent_id" not in df.columns:
        df["parent_id"] = pd.NA
    return df


def load_table(path: str | Path, table: str, mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Read one CSV table, apply the column mapping and check the required standard columns exist."""
    return prepare_table(pd.read_csv(path), table, mapping, source=Path(path).name)
