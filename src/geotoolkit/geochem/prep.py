"""Data preparation for geochemical analysis: value audit, below-detection replacement, log and clr transforms.

Geochemical concentrations are positive, strongly skewed and compositional (parts of a whole). The usual
preparation is therefore:

1. replace below-detection codes (negative values, ``-DL``) with a positive substitute, by default half the
   detection limit;
2. work on log values for thresholds and maps (concentrations are close to log-normal);
3. use the centred log-ratio (clr) for multivariate statistics, which removes the closure effect.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from geotoolkit.common import Issue


def _check_columns(df: pd.DataFrame, elements: Sequence[str]) -> None:
    missing = [e for e in elements if e not in df.columns]
    if missing:
        raise KeyError(f"element columns not found: {', '.join(missing)}")


def audit_values(df: pd.DataFrame, elements: Sequence[str], detection_limits: Mapping[str, float] | None = None,
                 max_bdl_fraction: float = 0.5) -> list[Issue]:
    """Report missing columns, missing values and the share of below-detection results per element.

    Below-detection results are negative values (``-DL`` coding), zeros, or values below the detection limit
    when ``detection_limits`` is given. An element with more than ``max_bdl_fraction`` below detection is a
    warning: its thresholds and multivariate scores are dominated by substituted values.
    """
    issues: list[Issue] = []
    for el in elements:
        if el not in df.columns:
            issues.append(Issue("element_column_missing", "error", "samples", f"no column {el!r}",
                                details={"element": el}))
            continue
        values = pd.to_numeric(df[el], errors="coerce")
        n_missing = int(values.isna().sum())
        if n_missing:
            issues.append(Issue("element_missing_values", "warning", "samples",
                                f"{el}: {n_missing} empty or non-numeric values", details={"element": el,
                                                                                          "count": n_missing}))
        bdl = float(below_detection_mask(df, [el], detection_limits)[el].mean())
        severity = "warning" if bdl > max_bdl_fraction else "info"
        issues.append(Issue("element_below_detection", severity, "samples",
                            f"{el}: {bdl:.0%} of results below detection", details={"element": el,
                                                                                   "fraction": round(bdl, 3)}))
    return issues


def below_detection_mask(df: pd.DataFrame, elements: Sequence[str],
                         detection_limits: Mapping[str, float] | None = None) -> pd.DataFrame:
    """Boolean frame: True where a result is below detection (negative, zero or below the given limit)."""
    _check_columns(df, elements)
    out = {}
    for el in elements:
        v = pd.to_numeric(df[el], errors="coerce")
        mask = v <= 0
        if detection_limits and el in detection_limits:
            mask |= v < detection_limits[el]
        out[el] = mask.fillna(False).astype(bool)
    return pd.DataFrame(out, index=df.index)


def replace_below_detection(df: pd.DataFrame, elements: Sequence[str], factor: float = 0.5,
                            detection_limits: Mapping[str, float] | None = None) -> pd.DataFrame:
    """Return a copy with below-detection results replaced by ``factor`` x detection limit.

    * Negative values are read as ``-DL`` and become ``factor * |value|``.
    * Values between 0 and a known detection limit become ``factor * DL``.
    * Zeros become ``factor * DL`` when the limit is known, otherwise NaN (a zero carries no limit).
    """
    if factor <= 0:
        raise ValueError("factor must be positive")
    _check_columns(df, elements)
    out = df.copy()
    for el in elements:
        v = pd.to_numeric(out[el], errors="coerce").astype(float)
        dl = detection_limits.get(el) if detection_limits else None
        new = v.where(v > 0, v.abs() * factor)
        if dl is not None:
            new = new.where(~((v >= 0) & (v < dl)), dl * factor)
        else:
            new = new.where(v != 0, np.nan)
        out[el] = new
    return out


def log_transform(df: pd.DataFrame, elements: Sequence[str], base: float = 10.0) -> pd.DataFrame:
    """Logarithm of the element columns. Raises if any value is zero or negative (replace those first)."""
    _check_columns(df, elements)
    data = df[list(elements)].astype(float)
    if (data <= 0).any().any():
        raise ValueError("log transform needs positive values; run replace_below_detection first")
    return np.log(data) / np.log(base)


def clr(df: pd.DataFrame, elements: Sequence[str]) -> pd.DataFrame:
    """Centred log-ratio: ``ln(x_i) - mean_j ln(x_j)`` per sample. Each row sums to zero.

    Rows with a missing value are returned as NaN. Mixed units (ppb and ppm) shift a clr column by a constant
    only, which column centring in PCA removes, so they need not be converted first.
    """
    logs = log_transform(df, elements, base=np.e)
    return logs.sub(logs.mean(axis=1, skipna=False), axis=0)
