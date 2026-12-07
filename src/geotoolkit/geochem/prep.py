"""Data preparation for geochemical analysis: value audit, below-detection replacement, log and clr transforms.

Geochemical concentrations are positive, strongly skewed and compositional (parts of a whole). The usual
preparation is therefore:

1. replace below-detection codes (negative values, ``-DL``) with a positive substitute, by default half the
   detection limit;
2. work on log values for thresholds and maps (concentrations are close to log-normal);
3. use the centred log-ratio (clr) for multivariate statistics, which removes the closure effect.

Errors: :func:`audit_values` reports problems as issues (``element_column_missing``, ``element_non_numeric``,
``element_all_missing`` are errors). The transforms raise :class:`~geotoolkit.common.DataError` for missing
element columns and for text values such as ``"<0.01"`` (convert them to ``-0.01`` first), and
:class:`ValueError` for zero or negative values in a log or clr transform.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from geotoolkit.common import Issue, non_numeric_examples, require_columns, require_numeric


def _check_columns(df: pd.DataFrame, elements: Sequence[str], numeric: bool = True) -> None:
    """Raise DataError for missing element columns or (with ``numeric``) text values in them."""
    require_columns(df, elements, "samples")
    if numeric:
        require_numeric(df, elements, "samples")


def audit_values(df: pd.DataFrame, elements: Sequence[str], detection_limits: Mapping[str, float] | None = None,
                 max_bdl_fraction: float = 0.5) -> list[Issue]:
    """Report missing columns, missing values and the share of below-detection results per element.

    Below-detection results are negative values (``-DL`` coding), zeros, or values below the detection limit
    when ``detection_limits`` is given. An element with more than ``max_bdl_fraction`` below detection is a
    warning: its thresholds and multivariate scores are dominated by substituted values. A column holding text
    (``"<0.01"``) or no value at all is an error.

    Args:
        df: sample table.
        elements: element columns to audit.
        detection_limits: detection limit per element, in the units of the data.
        max_bdl_fraction: largest acceptable share (0-1) of below-detection results.

    Returns:
        The issues found, one ``element_below_detection`` issue (info or warning) per numeric element.
    """
    issues: list[Issue] = []
    for el in elements:
        if el not in df.columns:
            issues.append(Issue("element_column_missing", "error", "samples", f"no column {el!r}",
                                details={"element": el}))
            continue
        examples = [] if pd.api.types.is_numeric_dtype(df[el]) else non_numeric_examples(df[el])
        if examples:
            issues.append(Issue("element_non_numeric", "error", "samples",
                                f"{el}: non-numeric values (e.g. {', '.join(map(repr, examples))}); convert text "
                                "codes such as '<0.01' to numbers (-0.01) before loading",
                                details={"element": el, "examples": examples}))
            continue
        values = pd.to_numeric(df[el], errors="coerce")
        if len(values) and values.isna().all():
            issues.append(Issue("element_all_missing", "error", "samples", f"{el}: every value is empty",
                                details={"element": el}))
            continue
        n_missing = int(values.isna().sum())
        if n_missing:
            issues.append(Issue("element_missing_values", "warning", "samples",
                                f"{el}: {n_missing} empty or non-numeric values", details={"element": el,
                                                                                          "count": n_missing}))
        bdl = float(below_detection_mask(df, [el], detection_limits)[el].mean()) if len(df) else 0.0
        severity = "warning" if bdl > max_bdl_fraction else "info"
        issues.append(Issue("element_below_detection", severity, "samples",
                            f"{el}: {bdl:.0%} of results below detection", details={"element": el,
                                                                                   "fraction": round(bdl, 3)}))
    return issues


def below_detection_mask(df: pd.DataFrame, elements: Sequence[str],
                         detection_limits: Mapping[str, float] | None = None) -> pd.DataFrame:
    """Boolean frame: True where a result is below detection (negative, zero or below the given limit).

    Args:
        df: sample table.
        elements: element columns to test.
        detection_limits: detection limit per element, in the units of the data.

    Returns:
        One boolean column per element, indexed like ``df``.

    Raises:
        DataError: an element column is missing or holds text values.
    """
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

    Args:
        df: sample table.
        elements: element columns to treat.
        factor: substitute as a fraction of the detection limit, e.g. 0.5.
        detection_limits: detection limit per element, in the units of the data.

    Returns:
        A copy of ``df`` with the element columns replaced (as floats).

    Raises:
        ValueError: ``factor`` is not positive.
        DataError: an element column is missing or holds text values.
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
    """Logarithm of the element columns. Raises if any value is zero or negative (replace those first).

    Args:
        df: sample table.
        elements: element columns to transform.
        base: logarithm base.

    Returns:
        The log values of the element columns.

    Raises:
        ValueError: a value is zero or negative.
        DataError: an element column is missing or holds text values.
    """
    _check_columns(df, elements)
    data = df[list(elements)].astype(float)
    if (data <= 0).any().any():
        raise ValueError("log transform needs positive values; run replace_below_detection first")
    return np.log(data) / np.log(base)


def clr(df: pd.DataFrame, elements: Sequence[str]) -> pd.DataFrame:
    """Centred log-ratio: ``ln(x_i) - mean_j ln(x_j)`` per sample. Each row sums to zero.

    Rows with a missing value are returned as NaN. Mixed units (ppb and ppm) shift a clr column by a constant
    only, which column centring in PCA removes, so they need not be converted first.

    Args:
        df: sample table with positive element values.
        elements: element columns of the composition.

    Returns:
        clr values, one column per element.

    Raises:
        ValueError: a value is zero or negative.
        DataError: an element column is missing or holds text values.
    """
    logs = log_transform(df, elements, base=np.e)
    return logs.sub(logs.mean(axis=1, skipna=False), axis=0)
