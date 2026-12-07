"""Top-cut (grade capping) analysis.

A few extreme grades can dominate an estimate. The usual evidence for choosing a cap is read together:
the log-probability plot (breaks in the upper tail), the coefficient of variation before and after capping,
and the share of metal the cap removes. This module computes those numbers; the choice of cap remains a
geological judgement.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd
from scipy import stats


def _clean(values: Iterable[float], weights: Iterable[float] | None) -> tuple[np.ndarray, np.ndarray]:
    v = np.asarray(list(values), dtype=float)
    w = np.ones_like(v) if weights is None else np.asarray(list(weights), dtype=float)
    ok = ~np.isnan(v) & ~np.isnan(w) & (w > 0)
    return v[ok], w[ok]


def weighted_stats(values: Iterable[float], weights: Iterable[float] | None = None) -> dict[str, float]:
    """Weighted count, mean, standard deviation and coefficient of variation."""
    v, w = _clean(values, weights)
    mean = float(np.average(v, weights=w)) if len(v) else float("nan")
    sd = float(np.sqrt(np.average((v - mean) ** 2, weights=w))) if len(v) else float("nan")
    return {"n": int(len(v)), "mean": mean, "sd": sd, "cv": sd / mean if mean else float("nan")}


def apply_topcut(values: pd.Series | np.ndarray, cap: float) -> pd.Series | np.ndarray:
    """Return values capped at ``cap`` (NaN stays NaN)."""
    if isinstance(values, pd.Series):
        return values.clip(upper=cap)
    return np.minimum(np.asarray(values, dtype=float), cap)


def metal_removed_pct(values: Iterable[float], cap: float, weights: Iterable[float] | None = None) -> float:
    """Percentage of weighted metal (sum of weight x grade) removed by capping at ``cap``."""
    v, w = _clean(values, weights)
    total = float(np.sum(w * v))
    return 100.0 * float(np.sum(w * (v - np.minimum(v, cap)))) / total if total > 0 else 0.0


def log_probability_data(values: Iterable[float], weights: Iterable[float] | None = None) -> pd.DataFrame:
    """Sorted positive values with cumulative probability and the matching standard-normal quantile.

    Plot ``value`` (log axis) against ``z`` for a log-probability plot.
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
    """Weighted percentile (0-100) by linear interpolation of the mid-point cumulative distribution."""
    v, w = _clean(values, weights)
    order = np.argsort(v)
    v, w = v[order], w[order]
    cum = (np.cumsum(w) - w / 2.0) / w.sum() * 100.0
    return float(np.interp(pct, cum, v))


def choose_cap(values: Iterable[float], weights: Iterable[float] | None = None, *,
               percentile: float | None = None, max_metal_loss_pct: float | None = None) -> float:
    """Choose a cap either at a (weighted) percentile or as the lowest cap removing at most the metal limit.

    Exactly one of ``percentile`` and ``max_metal_loss_pct`` must be given. For the metal-loss rule the candidate
    caps are the data values themselves, so the cap is always an observed grade.
    """
    if (percentile is None) == (max_metal_loss_pct is None):
        raise ValueError("give exactly one of percentile or max_metal_loss_pct")
    v, w = _clean(values, weights)
    if percentile is not None:
        return weighted_percentile(v, w, percentile)
    order = np.argsort(v)[::-1]
    vs, ws = v[order], w[order]
    total = float(np.sum(ws * vs))
    # metal removed when capping at vs[k]: sum over the k larger values of w*(v - vs[k])
    cum_w, cum_wv = np.cumsum(ws), np.cumsum(ws * vs)
    removed = (cum_wv - ws * vs) - (cum_w - ws) * vs          # values strictly ahead in the sorted order
    ok = 100.0 * removed / total <= max_metal_loss_pct + 1e-12
    return float(vs[np.nonzero(ok)[0].max()])
