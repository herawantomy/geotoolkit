"""Generate the synthetic figures used by the example manuscript.

    python examples/manuscript_pdf/make_figures.py          # writes examples/manuscript_pdf/figures/*.png

Everything is simulated: a smooth log-normal "grade" field on an arbitrary local grid, sampled on a jittered
drill pattern. No real data, coordinates or places.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LogNorm  # noqa: E402
from scipy.ndimage import gaussian_filter  # noqa: E402

HERE = Path(__file__).resolve().parent


def synthetic_field(seed: int = 11, n: int = 120, cell: float = 10.0) -> tuple[np.ndarray, float]:
    """A smooth, anisotropic log-normal grade field (g/t) on an ``n`` x ``n`` grid."""
    rng = np.random.default_rng(seed)
    z = gaussian_filter(rng.normal(size=(n, n)), sigma=(4, 10))
    z = (z - z.mean()) / z.std()
    return np.exp(-0.5 + 0.9 * z), cell


def sample(field: np.ndarray, cell: float, spacing: float = 60.0, seed: int = 3) -> np.ndarray:
    """Sample the field on a jittered square pattern; returns rows of x, y, grade."""
    rng = np.random.default_rng(seed)
    extent = field.shape[0] * cell
    xs = np.arange(spacing / 2, extent, spacing)
    xx, yy = (a.ravel() + rng.uniform(-8, 8, a.size) for a in np.meshgrid(xs, xs))
    i = np.clip((yy / cell).astype(int), 0, field.shape[0] - 1)
    j = np.clip((xx / cell).astype(int), 0, field.shape[1] - 1)
    return np.column_stack([xx, yy, field[i, j]])


def variogram(pts: np.ndarray, lags: np.ndarray, axis: int) -> np.ndarray:
    """Experimental semivariogram of log grade along one axis (angular tolerance 22.5 deg)."""
    d = pts[None, :, :2] - pts[:, None, :2]
    dist = np.hypot(d[..., 0], d[..., 1])
    along = np.abs(d[..., axis]) >= np.cos(np.radians(22.5)) * dist
    g = np.log(pts[:, 2])
    sq = 0.5 * (g[None, :] - g[:, None]) ** 2
    half = (lags[1] - lags[0]) / 2
    return np.array([sq[along & (np.abs(dist - h) <= half)].mean() for h in lags])


def make_figures(out_dir: str | Path = HERE / "figures") -> list[Path]:
    """Write the two example figures and return their paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    field, cell = synthetic_field()
    pts = sample(field, cell)
    extent = field.shape[0] * cell

    fig, ax = plt.subplots(figsize=(5.0, 4.2), dpi=200)
    im = ax.imshow(field, origin="lower", extent=(0, extent, 0, extent), cmap="viridis",
                   norm=LogNorm(vmin=0.1, vmax=10))
    ax.scatter(pts[:, 0], pts[:, 1], s=6, c="white", edgecolors="black", linewidths=0.3, label="drill hole")
    ax.set(xlabel="Local east (m)", ylabel="Local north (m)")
    ax.legend(loc="upper right", fontsize=7, framealpha=0.9)
    fig.colorbar(im, ax=ax, shrink=0.85, label="Grade (g/t, log scale)")
    paths = [out_dir / "synthetic_grade_map.png"]
    fig.tight_layout()
    fig.savefig(paths[0])
    plt.close(fig)

    lags = np.arange(60.0, 600.0, 60.0)
    fig, ax = plt.subplots(figsize=(5.0, 3.2), dpi=200)
    for axis, name, marker in ((0, "east-west", "o"), (1, "north-south", "s")):
        ax.plot(lags, variogram(pts, lags, axis), marker=marker, ms=4, lw=1, label=name)
    ax.axhline(np.var(np.log(pts[:, 2])), color="grey", lw=0.8, ls="--", label="sample variance")
    ax.set(xlabel="Lag distance (m)", ylabel="Semivariance of ln(grade)", ylim=(0, None))
    ax.legend(fontsize=7)
    paths.append(out_dir / "synthetic_variograms.png")
    fig.tight_layout()
    fig.savefig(paths[1])
    plt.close(fig)
    return paths


if __name__ == "__main__":
    for p in make_figures(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "figures"):
        print("wrote", p)
