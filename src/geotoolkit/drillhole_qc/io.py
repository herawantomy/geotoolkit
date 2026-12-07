"""Load drillhole tables from CSV using a column mapping from the configuration."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from geotoolkit.common import DataError

STANDARD = {
    "collar": ["hole_id", "x", "y", "z", "max_depth"],
    "survey": ["hole_id", "depth", "azimuth", "dip"],
    "assay": ["hole_id", "from", "to"],
    "lithology": ["hole_id", "from", "to"],
}


def rename_columns(df: pd.DataFrame, mapping: dict[str, str] | None) -> pd.DataFrame:
    """Rename source columns to the standard names. ``mapping`` is ``{standard_name: source_name}``.

    Args:
        df: source table.
        mapping: ``{standard_name: source_name}``; source names not in ``df`` are ignored.

    Returns:
        The renamed table (``df`` itself when ``mapping`` is empty).
    """
    if not mapping:
        return df
    return df.rename(columns={src: std for std, src in mapping.items() if src in df.columns})


def load_table(path: str | Path, table: str, mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Read one CSV table, apply the column mapping and check the required standard columns exist.

    Args:
        path: CSV file.
        table: table type (``collar``, ``survey``, ``assay``, ``lithology`` or another interval table).
        mapping: optional ``{standard_name: source_name}`` column mapping.

    Returns:
        The table with standard column names and ``hole_id`` as stripped text.

    Raises:
        DataError: the file is empty, or a required standard column is missing after the mapping.
    """
    try:
        raw = pd.read_csv(path)
    except pd.errors.EmptyDataError as exc:
        raise DataError(f"{table} table {Path(path).name} is empty (no header row)") from exc
    df = rename_columns(raw, mapping)
    missing = [c for c in STANDARD.get(table, []) if c not in df.columns]
    if missing:
        raise DataError(f"{table} table {Path(path).name} is missing columns: {', '.join(missing)}")
    df["hole_id"] = df["hole_id"].astype(str).str.strip()
    return df
