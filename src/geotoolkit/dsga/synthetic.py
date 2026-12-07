"""Deterministic synthetic drilling of a plunging tabular ore shoot with a known orientation.

The ore body is an ellipsoid on a local grid (no real location). Its three semi-axes are aligned with:

* ``a`` (long axis) - a line in the host plane with the requested plunge (the shoot axis);
* ``b`` (intermediate axis) - in the host plane, perpendicular to ``a``;
* ``c`` (short axis) - the pole of the host plane (the thickness).

Straight drill holes on a regular collar grid, inclined to cut the host plane at a high angle, are sampled
as 2 m composites. Grade rises from a log-normal background to a maximum at the shoot centre, with
multiplicative noise and a small share of isolated high-grade "nugget" composites outside the shoot. An infill
pattern drilled at half spacing over the up-plunge end of the shoot clusters the data, which is what the cell
declustering in :mod:`geotoolkit.dsga.analysis` corrects.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .orientation import Line, line_in_plane, line_to_vector, plane_normal, vector_to_line

SEED = 2032


@dataclass(frozen=True)
class ShootGeometry:
    """Known geometry of the synthetic ore shoot.

    Attributes:
        dip_direction: dip direction of the host plane (degrees).
        dip: dip of the host plane (degrees).
        plunge: plunge of the shoot axis within the host plane (degrees, at most ``dip``).
        side: which of the two lines in the plane with that plunge (see :func:`line_in_plane`).
        semi_axes: ``(a, b, c)`` semi-axis lengths in metres, ``a >= b >= c``.
        centre: ``(east, north, elevation)`` of the shoot centre on the local grid.
    """

    dip_direction: float = 135.0
    dip: float = 60.0
    plunge: float = 30.0
    side: str = "strike"
    semi_axes: tuple[float, float, float] = (200.0, 50.0, 20.0)
    centre: tuple[float, float, float] = (5000.0, 2000.0, -250.0)

    @property
    def plane(self) -> tuple[float, float]:
        """Host plane ``(dip_direction, dip)`` in degrees."""
        return self.dip_direction, self.dip

    @property
    def long_axis(self) -> Line:
        """``(trend, plunge)`` of the shoot axis (``a``)."""
        return line_in_plane(self.dip_direction, self.dip, self.plunge, self.side)

    @property
    def axes(self) -> np.ndarray:
        """3x3 matrix whose columns are the unit ``a``, ``b`` and ``c`` axes."""
        a = line_to_vector(*self.long_axis)
        c = plane_normal(self.dip_direction, self.dip)
        b = np.cross(c, a)
        return np.column_stack([a, b / np.linalg.norm(b), c])

    @property
    def intermediate_axis(self) -> Line:
        """``(trend, plunge)`` of the intermediate axis (``b``)."""
        return vector_to_line(self.axes[:, 1])

    def radius(self, xyz: np.ndarray) -> np.ndarray:
        """Ellipsoidal radius: 1 on the shoot surface, 0 at its centre.

        Args:
            xyz: ``(n, 3)`` array of coordinates (m).

        Returns:
            Array of ``n`` dimensionless radii.
        """
        local = (np.asarray(xyz, float) - np.asarray(self.centre)) @ self.axes
        return np.sqrt(((local / np.asarray(self.semi_axes)) ** 2).sum(axis=1))


@dataclass
class ShootDataset:
    """Composited drill samples of the synthetic shoot and the geometry used to make them."""

    composites: pd.DataFrame
    geometry: ShootGeometry = field(default_factory=ShootGeometry)

    def write(self, folder: str | Path, name: str = "composites.csv") -> Path:
        """Write the composites as CSV into ``folder`` and return its path.

        Args:
            folder: output folder; created if missing.
            name: file name of the CSV.

        Returns:
            Path of the written CSV.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        self.composites.to_csv(path, index=False)
        return path


def _collar_grid(geom: ShootGeometry, hole: np.ndarray, spacing: float, reach: float,
                 infill: bool = False) -> np.ndarray:
    """Collars at elevation 0 whose holes pass through the shoot centre region.

    With ``infill=True`` the grid has half the spacing and leaves out the nodes of the regular grid.
    """
    cx, cy, cz = geom.centre
    t0 = cz / hole[2]                                  # distance along the hole from surface to centre depth
    x0, y0 = cx - t0 * hole[0], cy - t0 * hole[1]
    step = spacing / 2.0 if infill else spacing
    n = int(round(reach / step))
    gi, gj = np.meshgrid(np.arange(-n, n + 1), np.arange(-n, n + 1))
    i, j = gi.ravel(), gj.ravel()
    if infill:
        odd = (i % 2 != 0) | (j % 2 != 0)
        i, j = i[odd], j[odd]
    return np.column_stack([x0 + i * step, y0 + j * step])


def _sample_holes(collars: np.ndarray, hole: np.ndarray, length: float, comp: float) -> tuple[np.ndarray, ...]:
    """Composite mid-points along straight holes: returns hole index, from, to and xyz."""
    depths = np.arange(0.0, length, comp)
    idx = np.repeat(np.arange(len(collars)), len(depths))
    frm = np.tile(depths, len(collars))
    mid = frm + comp / 2.0
    xyz = np.column_stack([collars[idx, 0], collars[idx, 1], np.zeros(idx.size)]) + mid[:, None] * hole
    return idx, frm, frm + comp, xyz


def make_ore_shoot(geometry: ShootGeometry | None = None, spacing: float = 25.0, composite: float = 2.0,
                   hole_trend: float | None = None, hole_plunge: float = 60.0, infill: bool = True,
                   window: float = 1.5, nugget_fraction: float = 0.005, seed: int = SEED) -> ShootDataset:
    """Drill the synthetic shoot and return composites (identical for the same arguments).

    Args:
        geometry: shoot geometry; the default is a host plane 60 -> 135 with a shoot plunging 30 within it.
        spacing: collar spacing of the regular pattern (m); infill holes are drilled at half this spacing.
        composite: composite length (m).
        hole_trend: drilling azimuth (degrees); default is opposite to the dip direction (holes cut the plane
            steeply).
        hole_plunge: hole inclination below horizontal (degrees).
        infill: add half-spacing infill over the up-plunge third of the shoot (creates clustering).
        window: keep composites within this ellipsoidal radius of the shoot (the "drilled block").
        nugget_fraction: share of background composites given an isolated high grade.
        seed: random seed.

    Returns:
        The composites (``hole_id, from, to, x, y, z, grade``; grade in g/t) and the geometry used.
    """
    geom = geometry or ShootGeometry()
    rng = np.random.default_rng(seed)
    hole = line_to_vector((geom.dip_direction + 180.0) if hole_trend is None else hole_trend, hole_plunge)
    reach = window * geom.semi_axes[0]
    collars = _collar_grid(geom, hole, spacing, reach)
    n_regular = len(collars)
    if infill:
        collars = np.vstack([collars, _collar_grid(geom, hole, spacing, reach, infill=True)])
    length = 2.0 * abs(geom.centre[2] / hole[2])
    idx, frm, to, xyz = _sample_holes(collars, hole, length, composite)
    r = geom.radius(xyz)
    keep = r <= window
    kind = np.where(idx < n_regular, "R", "I")          # regular pattern / infill
    if infill:
        a_coord = (xyz - np.asarray(geom.centre)) @ geom.axes[:, 0]
        keep &= (kind == "R") | (a_coord < -geom.semi_axes[0] / 3.0)
    idx, frm, to, xyz, r, kind = idx[keep], frm[keep], to[keep], xyz[keep], r[keep], kind[keep]

    grade = rng.lognormal(np.log(0.05), 0.7, r.size)
    core = r < 1.0
    grade[core] += 4.0 * (1.0 - r[core] ** 2) * rng.lognormal(0.0, 0.35, int(core.sum()))
    nugget = (~core) & (rng.random(r.size) < nugget_fraction)
    grade[nugget] = rng.lognormal(np.log(3.0), 0.4, int(nugget.sum()))

    names = np.array([f"{k}{i:04d}" for k, i in zip(kind, idx, strict=True)])
    composites = pd.DataFrame({"hole_id": names, "from": frm, "to": to, "x": xyz[:, 0].round(2),
                               "y": xyz[:, 1].round(2), "z": xyz[:, 2].round(2), "grade": grade.round(3)})
    return ShootDataset(composites.reset_index(drop=True), geom)
