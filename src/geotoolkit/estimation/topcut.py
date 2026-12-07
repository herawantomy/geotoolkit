"""Top-cut (grade capping) analysis.

A few extreme grades can dominate an estimate. The usual evidence for choosing a cap is read together:
the log-probability plot (breaks in the upper tail), the coefficient of variation before and after capping,
and the share of metal the cap removes. This module computes those numbers; the choice of cap remains a
geological judgement.

Errors: :class:`~geotoolkit.common.DataError` when no value with a positive weight remains (empty input, all
NaN), and for text values that are not numbers.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd
from scipy import stats

from geotoolkit.common import DataError


def _clean(values: Iterable[float], weights: Iterable[float] | None) -> tuple[np.ndarray, np.ndarray]:
    try:
        v = np.asarray(list(values), dtype=float)
        w = np.ones_like(v) if weights is None else np.asarray(list(weights), dtype=float)
    except (TypeError, ValueError) as exc:
        raise DataError("grades and weights must be numbers; convert text codes such as '<0.01' first") from exc
    if w.shape != v.shape:
        raise DataError(f"got {len(v)} values but {len(w)} weights")
    ok = ~np.isnan(v) & ~np.isnan(w) & (w > 0)
    return v[ok], w[ok]


def weighted_stats(values: Iterable[float], weights: Iterable[float] | None = None) -> dict[str, float]:
    """Weighted count, mean, standard deviation and coefficient of variation.

    Args:
        values: grades; NaN values are ignored.
        weights: optional weights (e.g. composite length in m); values with weight <= 0 are ignored.

    Returns:
        Mapping with ``n``, ``mean``, ``sd`` and ``cv`` (NaN when no value remains).

    Raises:
        DataError: values or weights are not numbers, or their lengths differ.
    """
    v, w = _clean(values, weights)
    mean = float(np.average(v, weights=w)) if len(v) else float("nan")
    sd = float(np.sqrt(np.average((v - mean) ** 2, weights=w))) if len(v) else float("nan")
    return {"n": int(len(v)), "mean": mean, "sd": sd, "cv": sd / mean if mean else float("nan")}


def apply_topcut(values: pd.Series | np.ndarray, cap: float) -> pd.Series | np.ndarray:
    """Return values capped at ``cap`` (NaN stays NaN).

    Args:
        values: grades as a Series or array.
        cap: top-cut grade, in the units of the values.

    Returns:
        Capped values, of the same type as ``values``.
    """
    if isinstance(values, pd.Series):
        return values.clip(upper=cap)
    return np.minimum(np.asarray(values, dtype=float), cap)


def metal_removed_pct(values: Iterable[float], cap: float, weights: Iterable[float] | None = None) -> float:
    """Percentage of weighted metal (sum of weight x grade) removed by capping at ``cap``.

    Args:
        values: grades.
        cap: top-cut grade, in the units of the values.
        weights: optional weights (e.g. length in m).

    Returns:
        Metal removed in % (0 when the total metal is not positive).

    Raises:
        DataError: values or weights are not numbers, or their lengths differ.
    """
    v, w = _clean(values, weights)
    total = float(np.sum(w * v))
    return 100.0 * float(np.sum(w * (v - np.minimum(v, cap)))) / total if total > 0 else 0.0


def log_probability_data(values: Iterable[float], weights: Iterable[float] | None = None) -> pd.DataFrame:
    """Sorted positive values with cumulative probability and the matching standard-normal quantile.

    Plot ``value`` (log axis) against ``z`` for a log-probability plot.

    Args:
        values: grades; values <= 0 and NaN are left out.
        weights: optional weights (e.g. length in m).

    Returns:
        DataFrame with ``value``, ``cum_prob`` (0-1) and ``z``.

    Raises:
        DataError: values or weights are not numbers, or their lengths differ.
    """
    v, w = _clean(values, weights)
    keep = v > 0
    v, w = v[keep], w[keep]
    order = np.argsort(v)
    v, w = v[order], w[order]
    cum = (np.cumsum(w) - w / 2.0) / w.sum()            # mid-point plotting position
    return pd.DataFrame({"value": v, "cum_prob": cum, "z": stats.norm.ppf(cum)})


def topcut_table(values: Iterable[float], weights: Iterable[float] | None = None,
                 candidates: Iterable[float] | None = None,
                 percentiles: Iterable[float] = (90, 95, 97.5, 98, 99, 99.5, 99.9)) -> pd.DataFrame:
    """Statistics for candidate caps: values capped, mean and CV before/after, metal removed.

    Candidates are given directly or as (weighted) percentiles of the data.

    Args:
        values: grades.
        weights: optional weights (e.g. length in m).
        candidates: candidate caps in grade units; when ``None`` the caps are taken at ``percentiles``.
        percentiles: percentiles (0-100) used when no candidates are given.

    Returns:
        One row per cap with ``percentile, cap, n_capped, mean_uncut, mean_cut, cv_uncut, cv_cut,
        metal_removed_pct``.

    Raises:
        DataError: values or weights are not numbers, their lengths differ, or no value remains for a
            percentile.
    """
    v, w = _clean(values, weights)
    if candidates is None:
        caps = [(p, weighted_percentile(v, w, p)) for p in percentiles]
    else:
        caps = [(100.0 * float(np.sum(w[v <= c])) / float(w.sum()), float(c)) for c in candidates]
    base = weighted_stats(v, w)
    rows = []
    for pct, cap in caps:
        capped = np.minimum(v, cap)
        s = weighted_stats(capped, w)
        rows.append({"percentile": pct, "cap": cap, "n_capped": int(np.sum(v > cap)),
                     "mean_uncut": base["mean"], "mean_cut": s["mean"], "cv_uncut": base["cv"], "cv_cut": s["cv"],
                     "metal_removed_pct": metal_removed_pct(v, cap, w)})
    return pd.DataFrame(rows)


def weighted_percentile(values: Iterable[float], weights: Iterable[float] | None, pct: float) -> float:
    """Weighted percentile (0-100) by linear interpolation of the mid-point cumulative distribution.

    Args:
        values: grades.
        weights: weights, or ``None`` for equal weights.
        pct: percentile, 0-100.

    Returns:
        The percentile value in grade units.

    Raises:
        DataError: no value with a positive weight remains, or values/weights are not numbers.
    """
    v, w = _clean(values, weights)
    if len(v) == 0:
        raise DataError("no values with a positive weight to take a percentile of")
    order = np.argsort(v)
    v, w = v[order], w[order]
    cum = (np.cumsum(w) - w / 2.0) / w.sum() * 100.0
    return float(np.interp(pct, cum, v))


def choose_cap(values: Iterable[float], weights: Iterable[float] | None = None, *,
               percentile: float | None = None, max_metal_loss_pct: float | None = None) -> float:
    """Choose a cap either at a (weighted) percentile or as the lowest cap removing at most the metal limit.

    Exactly one of ``percentile`` and ``max_metal_loss_pct`` must be given. For the metal-loss rule the candidate
    caps are the data values themselves, so the cap is always an observed grade.

    Args:
        values: grades.
        weights: optional weights (e.g. length in m).
        percentile: percentile (0-100) to cap at.
        max_metal_loss_pct: largest share of metal in % the cap may remove.

    Returns:
        The cap in grade units.

    Raises:
        ValueError: both or neither of ``percentile`` and ``max_metal_loss_pct`` are given.
        DataError: no value with a positive weight remains, or values/weights are not numbers.
    """
    if (percentile is None) == (max_metal_loss_pct is None):
        raise ValueError("give exactly one of percentile or max_metal_loss_pct")
    v, w = _clean(values, weights)
    if percentile is not None:
        return weighted_percentile(v, w, percentile)
    if len(v) == 0:
        raise DataError("no values with a positive weight to choose a cap from")
    assert max_metal_loss_pct is not None     # exactly one of the two is given (checked above)
    order = np.argsort(v)[::-1]
    vs, ws = v[order], w[order]
    total = float(np.sum(ws * vs))
    if total <= 0:                          # no positive metal: no cap is needed
        return float(vs[0])
    # metal removed when capping at vs[k]: sum over the k larger values of w*(v - vs[k])
    cum_w, cum_wv = np.cumsum(ws), np.cumsum(ws * vs)
    removed = (cum_wv - ws * vs) - (cum_w - ws) * vs          # values strictly ahead in the sorted order
    ok = 100.0 * removed / total <= max_metal_loss_pct + 1e-12
    return float(vs[np.nonzero(ok)[0].max()])
