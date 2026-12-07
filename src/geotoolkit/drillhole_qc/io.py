"""Load drillhole tables from CSV using a column mapping from the configuration."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

STANDARD = {
    "collar": ["hole_id", "x", "y", "z", "max_depth"],
    "survey": ["hole_id", "depth", "azimuth", "dip"],
    "assay": ["hole_id", "from", "to"],
    "lithology": ["hole_id", "from", "to"],
}


def rename_columns(df: pd.DataFrame, mapping: dict[str, str] | None) -> pd.DataFrame:
    """Rename source columns to the standard names. ``mapping`` is ``{standard_name: source_name}``."""
    if not mapping:
        return df
    return df.rename(columns={src: std for std, src in mapping.items() if src in df.columns})


def load_table(path: str | Path, table: str, mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Read one CSV table, apply the column mapping and check the required standard columns exist."""
    df = rename_columns(pd.read_csv(path), mapping)
    missing = [c for c in STANDARD.get(table, []) if c not in df.columns]
    if missing:
        raise ValueError(f"{table} table {Path(path).name} is missing columns: {', '.join(missing)}")
    df["hole_id"] = df["hole_id"].astype(str).str.strip()
    return df
