"""Experimental variograms from composites and fitting of a spherical model.

The semivariogram ``gamma(h) = 1/(2 N(h)) * sum (z(x) - z(x+h))^2`` is computed over all pairs of samples whose
separation falls in each lag class. A direction (azimuth, dip) with an angular tolerance and an optional
bandwidth restricts the pairs to one direction; without a direction the variogram is omnidirectional.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit

from .desurvey import direction_vectors


def _pairs(coords: np.ndarray, values: np.ndarray, max_dist: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Separation vectors, distances and half squared differences of all pairs closer than ``max_dist``."""
    from scipy.spatial import cKDTree

    pairs = cKDTree(coords).query_pairs(max_dist, output_type="ndarray")
    if len(pairs) == 0:
        return np.zeros((0, 3)), np.zeros(0), np.zeros(0)
    i, j = pairs[:, 0], pairs[:, 1]
    vec = coords[j] - coords[i]
    return vec, np.linalg.norm(vec, axis=1), 0.5 * (values[j] - values[i]) ** 2


def experimental_variogram(coords: np.ndarray, values: np.ndarray, lag: float, n_lags: int, *,
                           azimuth: float | None = None, dip: float = 0.0, tolerance: float = 22.5,
                           bandwidth: float | None = None, lag_tolerance: float | None = None) -> pd.DataFrame:
    """Experimental semivariogram.

    Args:
        coords: ``(n, 3)`` sample coordinates (x, y, z).
        values: ``(n,)`` grades; NaN samples are ignored.
        lag: lag spacing in metres; lag class ``k`` is centred on ``k * lag`` (k = 1..n_lags).
        n_lags: number of lag classes.
        azimuth, dip: direction of a directional variogram (degrees, dip negative down); ``None`` for
            omnidirectional.
        tolerance: half-angle of the direction cone in degrees.
        bandwidth: optional maximum distance of a pair vector from the direction axis.
        lag_tolerance: half-width of each lag class; default ``lag / 2``.

    Returns:
        DataFrame with ``lag`` (class centre), ``distance`` (mean pair distance), ``gamma`` and ``n_pairs``.
    """
    coords = np.asarray(coords, dtype=float)
    values = np.asarray(values, dtype=float)
    ok = ~np.isnan(values) & ~np.isnan(coords).any(axis=1)
    coords, values = coords[ok], values[ok]
    lag_tol = lag / 2.0 if lag_tolerance is None else lag_tolerance
    vec, dist, sq = _pairs(coords, values, n_lags * lag + lag_tol)
    keep = dist > 1e-9
    if azimuth is not None:
        axis = direction_vectors(np.array([azimuth]), np.array([dip]))[0]
        along = np.abs(vec @ axis)                     # pairs are unordered: the cone is two-sided
        keep &= along >= dist * np.cos(np.radians(tolerance)) - 1e-9
        if bandwidth is not None:
            keep &= np.sqrt(np.clip(dist**2 - along**2, 0, None)) <= bandwidth
    dist, sq = dist[keep], sq[keep]
    rows = []
    for k in range(1, n_lags + 1):
        sel = np.abs(dist - k * lag) <= lag_tol
        n = int(sel.sum())
        rows.append({"lag": k * lag, "distance": float(dist[sel].mean()) if n else np.nan,
                     "gamma": float(sq[sel].mean()) if n else np.nan, "n_pairs": n})
    return pd.DataFrame(rows)


def spherical(h: np.ndarray, nugget: float, psill: float, range_: float) -> np.ndarray:
    """Spherical variogram model: ``nugget + psill * (1.5 h/a - 0.5 (h/a)^3)`` for ``h < a``, else the sill."""
    h = np.asarray(h, dtype=float)
    r = np.clip(h / range_, 0.0, 1.0)
    g = nugget + psill * (1.5 * r - 0.5 * r**3)
    return np.where(h > 0, g, 0.0)


@dataclass(frozen=True)
class SphericalModel:
    """A fitted single-structure spherical model."""

    nugget: float
    psill: float
    range: float

    @property
    def sill(self) -> float:
        """Total sill (nugget + partial sill)."""
        return self.nugget + self.psill

    @property
    def nugget_ratio(self) -> float:
        """Nugget as a fraction of the total sill."""
        return self.nugget / self.sill if self.sill > 0 else float("nan")

    def __call__(self, h: np.ndarray) -> np.ndarray:
        return spherical(h, self.nugget, self.psill, self.range)

    def to_dict(self) -> dict[str, float]:
        return {**asdict(self), "sill": self.sill}


def fit_spherical(experimental: pd.DataFrame, *, nugget: float | None = None,
                  min_pairs: int = 30) -> SphericalModel:
    """Fit a spherical model to an experimental variogram by pair-weighted least squares.

    Lags with fewer than ``min_pairs`` pairs are ignored. Give ``nugget`` to hold it fixed (e.g. from a downhole
    variogram); otherwise it is fitted between 0 and the sill.
    """
    e = experimental.dropna(subset=["gamma", "distance"])
    e = e[e.n_pairs >= min_pairs]
    if len(e) < 3:
        raise ValueError("need at least 3 lags with enough pairs to fit a model")
    h, g = e["distance"].to_numpy(float), e["gamma"].to_numpy(float)
    sigma = 1.0 / np.sqrt(e["n_pairs"].to_numpy(float))
    gmax, hmax = float(g.max()), float(h.max())
    if nugget is None:
        p0 = [0.1 * gmax, 0.9 * gmax, hmax / 2]
        bounds = ([0.0, 1e-12, 1e-6], [gmax * 2, gmax * 3, hmax * 3])
        (n, s, a), _ = curve_fit(spherical, h, g, p0=p0, bounds=bounds, sigma=sigma, maxfev=20000)
    else:
        def fixed(hh: np.ndarray, s: float, a: float) -> np.ndarray:
            return spherical(hh, nugget, s, a)

        (s, a), _ = curve_fit(fixed, h, g, p0=[max(gmax - nugget, 1e-6), hmax / 2],
                              bounds=([1e-12, 1e-6], [gmax * 3, hmax * 3]), sigma=sigma, maxfev=20000)
        n = nugget
    return SphericalModel(float(n), float(s), float(a))
