"""Principal component analysis and k-means clustering of (clr-transformed) geochemical data.

Both are implemented with numpy only, so no machine-learning library is needed:

* :func:`pca` - singular value decomposition of the column-centred data matrix. For clr data the last
  component carries (numerically) zero variance because clr rows sum to zero.
* :func:`kmeans` - Lloyd's algorithm with k-means++ seeding, several restarts and a fixed seed. Cluster labels
  are renumbered by decreasing size, so results are reproducible and comparable between runs.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from ._plot import new_axes

# ------------------------------------------------------------------------------------------------------ PCA


@dataclass(frozen=True)
class PCAResult:
    """Output of :func:`pca`.

    Attributes:
        scores: sample scores, one column per component (``PC1``, ``PC2`` ...), indexed like the input rows used.
        loadings: element loadings (unit eigenvectors), rows = elements, columns = components.
        explained_variance_ratio: share of total variance per component (sums to 1).
        eigenvalues: variance per component.
        mean: column means removed before the decomposition.
    """

    scores: pd.DataFrame
    loadings: pd.DataFrame
    explained_variance_ratio: pd.Series
    eigenvalues: pd.Series
    mean: pd.Series

    def summary(self) -> pd.DataFrame:
        """Variance table: eigenvalue, explained and cumulative share per component."""
        return pd.DataFrame({"eigenvalue": self.eigenvalues, "explained": self.explained_variance_ratio,
                             "cumulative": self.explained_variance_ratio.cumsum()})


def pca(data: pd.DataFrame, n_components: int | None = None, standardise: bool = False) -> PCAResult:
    """PCA by SVD of the column-centred data (rows with NaN are dropped).

    Signs are fixed so that the largest absolute loading of each component is positive, which makes the
    result deterministic. Set ``standardise=True`` to work on the correlation instead of the covariance matrix
    (not usually needed for clr data, whose columns share one log-ratio scale).
    """
    clean = data.dropna()
    if len(clean) < 2:
        raise ValueError("PCA needs at least two complete rows")
    x = clean.to_numpy(float)
    mean = x.mean(axis=0)
    xc = x - mean
    if standardise:
        sd = xc.std(axis=0, ddof=1)
        xc = xc / np.where(sd > 0, sd, 1.0)
    u, s, vt = np.linalg.svd(xc, full_matrices=False)
    signs = np.sign(vt[np.arange(vt.shape[0]), np.abs(vt).argmax(axis=1)])
    signs[signs == 0] = 1.0
    u, vt = u * signs, vt * signs[:, None]
    eig = s**2 / (len(x) - 1)
    k = n_components or len(s)
    names = [f"PC{i + 1}" for i in range(k)]
    return PCAResult(
        scores=pd.DataFrame(u[:, :k] * s[:k], index=clean.index, columns=names),
        loadings=pd.DataFrame(vt[:k].T, index=clean.columns, columns=names),
        explained_variance_ratio=pd.Series(eig[:k] / eig.sum(), index=names, name="explained"),
        eigenvalues=pd.Series(eig[:k], index=names, name="eigenvalue"),
        mean=pd.Series(mean, index=clean.columns, name="mean"),
    )


def plot_biplot(result: PCAResult, components: tuple[int, int] = (1, 2), groups: Sequence | None = None,
                ax: Axes | None = None) -> Figure:
    """Biplot: sample scores as points (optionally coloured by group) and element loadings as arrows."""
    fig, ax = new_axes(ax, figsize=(6.5, 6.0))
    a, b = (f"PC{c}" for c in components)
    sx, sy = result.scores[a].to_numpy(), result.scores[b].to_numpy()
    if groups is None:
        ax.scatter(sx, sy, s=8, c="0.6", edgecolors="none")
    else:
        g = np.asarray(groups)
        for lab in sorted(pd.unique(g), key=str):
            sel = g == lab
            ax.scatter(sx[sel], sy[sel], s=8, edgecolors="none", label=f"{lab} (n={int(sel.sum())})")
        ax.legend(fontsize=7.5, markerscale=2, loc="best")
    scale = 0.9 * min(np.abs(sx).max(), np.abs(sy).max())
    for el, (la, lb) in result.loadings[[a, b]].iterrows():
        ax.annotate("", xy=(la * scale, lb * scale), xytext=(0, 0),
                    arrowprops={"arrowstyle": "->", "color": "k", "lw": 1.2})
        ax.text(la * scale * 1.08, lb * scale * 1.08, str(el), fontsize=9, fontweight="bold", ha="center",
                va="center")
    ev = result.explained_variance_ratio
    ax.set_xlabel(f"{a} ({ev[a]:.0%} of variance)")
    ax.set_ylabel(f"{b} ({ev[b]:.0%} of variance)")
    ax.axhline(0, color="0.7", lw=0.6)
    ax.axvline(0, color="0.7", lw=0.6)
    ax.set_title("PCA biplot (clr data)")
    return fig


# --------------------------------------------------------------------------------------------------- k-means


@dataclass(frozen=True)
class KMeansResult:
    """Output of :func:`kmeans`: labels (0 = largest cluster), centres, within-cluster sum of squares."""

    labels: np.ndarray
    centres: np.ndarray
    inertia: float
    n_iter: int

    @property
    def sizes(self) -> np.ndarray:
        return np.bincount(self.labels, minlength=len(self.centres))


def _sq_dist(x: np.ndarray, centres: np.ndarray) -> np.ndarray:
    return ((x[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)


def _kmeans_pp(x: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """k-means++ seeding: each new centre is drawn with probability proportional to squared distance."""
    centres = [x[rng.integers(len(x))]]
    for _ in range(1, k):
        d2 = _sq_dist(x, np.asarray(centres)).min(axis=1)
        total = d2.sum()
        idx = rng.integers(len(x)) if total == 0 else rng.choice(len(x), p=d2 / total)
        centres.append(x[idx])
    return np.asarray(centres, dtype=float)


def _lloyd(x: np.ndarray, centres: np.ndarray, max_iter: int, tol: float) -> tuple[np.ndarray, np.ndarray, int]:
    """Lloyd iterations from the given centres until the centres stop moving; returns labels, centres, n_iter."""
    n_iter = 0
    while n_iter < max_iter:
        n_iter += 1
        d2 = _sq_dist(x, centres)
        labels = d2.argmin(axis=1)
        new = centres.copy()
        for j in range(len(centres)):
            members = x[labels == j]
            # an empty cluster takes the point farthest from its current centre
            new[j] = members.mean(axis=0) if len(members) else x[d2.min(axis=1).argmax()]
        shift = float(((new - centres) ** 2).sum())
        centres = new
        if shift <= tol:
            break
    return _sq_dist(x, centres).argmin(axis=1), centres, n_iter


def _relabel_by_size(labels: np.ndarray, centres: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    sizes = np.bincount(labels, minlength=len(centres))
    order = np.lexsort((centres[:, 0], -sizes))   # largest first, ties by first coordinate
    remap = np.empty_like(order)
    remap[order] = np.arange(len(order))
    return remap[labels], centres[order]


def kmeans(data: np.ndarray | pd.DataFrame, k: int, seed: int = 0, n_init: int = 10, max_iter: int = 300,
           tol: float = 1e-10) -> KMeansResult:
    """k-means clustering with k-means++ seeding; the best of ``n_init`` restarts (lowest inertia) is kept.

    The same ``seed`` always gives the same labels. Rows with NaN are not allowed (drop them first).
    """
    x = np.asarray(data, dtype=float)
    if np.isnan(x).any():
        raise ValueError("kmeans input contains NaN")
    if not 1 <= k <= len(x):
        raise ValueError("k must be between 1 and the number of samples")
    if n_init < 1:
        raise ValueError("n_init must be at least 1")
    rng = np.random.default_rng(seed)
    runs = []
    for _ in range(n_init):
        labels, centres, n_iter = _lloyd(x, _kmeans_pp(x, k, rng), max_iter, tol)
        runs.append((float(((x - centres[labels]) ** 2).sum()), labels, centres, n_iter))
    inertia, labels, centres, n_iter = min(runs, key=lambda r: r[0])   # first run wins ties
    labels, centres = _relabel_by_size(labels, centres)
    return KMeansResult(labels, centres, inertia, n_iter)
