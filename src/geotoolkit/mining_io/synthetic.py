"""Tiny synthetic sample files for every format, with planted defects for the QC checks.

Nothing here comes from a real project: coordinates are on an arbitrary local grid and every surface is a
mathematical shape. :func:`write_samples` writes the whole set; the ``make_*`` functions return in-memory
objects for tests.

Planted defects:

* ``dem.asc`` - the cells in :data:`DEM_NULL_CELLS` are null;
* ``dem_rotated.xyz`` - grid rotated :data:`XYZ_ROTATION_DEG` degrees with :data:`XYZ_MISSING_NODES` nodes removed;
* ``terrain.dxf`` - one degenerate ``3DFACE`` (two equal corners) among the terrain triangles;
* ``binary_stub.dxf`` / ``drawing_stub.dwg`` - signature-only stubs (``detected-not-parsed``);
* ``random.bin`` - random bytes (``unknown``).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .dxf import BINARY_SENTINEL, write_dxf
from .grids import Grid, write_ascii_grid
from .mesh import Polyline, Surface, write_obj
from .tsurf import write_tsurf

ORIGIN = (1000.0, 5000.0)                       # arbitrary local grid, same frame as geotoolkit.datasets
DEM_SHAPE = (30, 40)                            # rows, columns
DEM_CELL = 25.0
DEM_NULL_CELLS = ((0, 0), (5, 7), (5, 8), (12, 20), (29, 39))
XYZ_ROTATION_DEG = 30.0
XYZ_MISSING_NODES = 2
DXF_DEGENERATE_FACES = 1


def _terrain(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Smooth synthetic terrain: a ridge, a hill and a gentle regional slope."""
    u, v = (x - ORIGIN[0]) / 1000.0, (y - ORIGIN[1]) / 1000.0
    return 400 + 30 * u + 60 * np.exp(-((u - 0.6) ** 2 + (v - 0.4) ** 2) / 0.05) + 15 * np.sin(3 * v)


def make_dem_grid(with_nulls: bool = True) -> Grid:
    """A 40 x 30 terrain grid (25 m cells) with optional planted null cells."""
    nrows, ncols = DEM_SHAPE
    grid = Grid(np.zeros(DEM_SHAPE), ORIGIN[0], ORIGIN[1], DEM_CELL)
    xx, yy = np.meshgrid(grid.x_centres(), grid.y_centres())
    grid.values = np.round(_terrain(xx, yy), 3)
    if with_nulls:
        for r, c in DEM_NULL_CELLS:
            grid.values[r, c] = np.nan
    return grid


def make_xyz_points(rotation_deg: float = XYZ_ROTATION_DEG, n_missing: int = XYZ_MISSING_NODES,
                    nx: int = 12, ny: int = 9, cell: float = 20.0) -> pd.DataFrame:
    """Points on a rotated regular grid with ``n_missing`` nodes removed."""
    i, j = np.meshgrid(np.arange(nx), np.arange(ny))
    a = np.radians(rotation_deg)
    u, v = i.ravel() * cell, j.ravel() * cell
    x = ORIGIN[0] + 200 + u * np.cos(a) - v * np.sin(a)
    y = ORIGIN[1] + 200 + u * np.sin(a) + v * np.cos(a)
    df = pd.DataFrame({"x": np.round(x, 6), "y": np.round(y, 6), "z": np.round(_terrain(x, y), 3)})
    drop: np.ndarray | list[int] = np.linspace(1, len(df) - 2, n_missing).astype(int) if n_missing else []
    return df.drop(index=drop).reset_index(drop=True)


def make_closed_surface(n_lat: int = 6, n_lon: int = 12, name: str = "lens") -> Surface:
    """A closed ellipsoidal solid (watertight UV ellipsoid with pole vertices)."""
    centre = np.array([ORIGIN[0] + 500, ORIGIN[1] + 400, 250.0])
    radii = np.array([150.0, 60.0, 40.0])
    verts = [centre + radii * [0, 0, 1]]
    for k in range(1, n_lat + 1):
        phi = np.pi * k / (n_lat + 1)
        for m in range(n_lon):
            th = 2 * np.pi * m / n_lon
            verts.append(centre + radii * [np.sin(phi) * np.cos(th), np.sin(phi) * np.sin(th), np.cos(phi)])
    verts.append(centre - radii * [0, 0, 1])

    def ring(k: int, m: int) -> int:
        """Vertex index of latitude ring ``k`` (1-based) and meridian ``m``."""
        return 1 + (k - 1) * n_lon + (m % n_lon)

    tris = [[0, ring(1, m), ring(1, m + 1)] for m in range(n_lon)]
    for k in range(1, n_lat):
        for m in range(n_lon):
            a, b, c, d = ring(k, m), ring(k, m + 1), ring(k + 1, m), ring(k + 1, m + 1)
            tris += [[a, c, b], [b, c, d]]
    bottom = len(verts) - 1
    tris += [[bottom, ring(n_lat, m + 1), ring(n_lat, m)] for m in range(n_lon)]
    return Surface(np.array(verts), np.array(tris), name)


def make_terrain_surface(step: int = 6, degenerate: bool = True) -> Surface:
    """An open triangulated terrain from the DEM (every ``step``-th node), optionally with one degenerate face."""
    grid = make_dem_grid(with_nulls=False)
    xs, ys = grid.x_centres()[::step], grid.y_centres()[::step]
    xx, yy = np.meshgrid(xs, ys)
    verts = np.column_stack([xx.ravel(), yy.ravel(), grid.values[::step, ::step].ravel()])
    nx = len(xs)
    tris = []
    for r in range(len(ys) - 1):
        for c in range(nx - 1):
            a, b, d, e = r * nx + c, r * nx + c + 1, (r + 1) * nx + c, (r + 1) * nx + c + 1
            tris += [[a, d, b], [b, d, e]]
    if degenerate:
        tris.append([0, 0, 1])
    return Surface(verts, np.array(tris), "terrain")


def make_contours(levels: tuple[float, ...] = (420.0, 440.0, 460.0)) -> list[Polyline]:
    """Closed elliptical 'contours' around the synthetic hill plus one open 3D traverse line."""
    cx, cy = ORIGIN[0] + 600, ORIGIN[1] + 400
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    out = [Polyline(np.column_stack([cx + (180 - 2 * (z - 420)) * np.cos(t),
                                     cy + (120 - 1.5 * (z - 420)) * np.sin(t), np.full_like(t, z)]),
                    closed=True, layer="CONTOUR") for z in levels]
    s = np.linspace(0, 1, 8)
    out.append(Polyline(np.column_stack([ORIGIN[0] + 100 + 800 * s, ORIGIN[1] + 150 + 500 * s, 410 + 40 * s]),
                        closed=False, layer="TRAVERSE"))
    return out


def write_samples(folder: str | Path) -> dict[str, Path]:
    """Write every synthetic sample file into ``folder`` and return ``{key: path}``."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {
        "asc": write_ascii_grid(make_dem_grid(), folder / "dem.asc"),
        "tsurf": write_tsurf(folder / "lens.ts", make_closed_surface()),
        "dxf": write_dxf(folder / "terrain.dxf", make_contours(), make_terrain_surface()),
        "obj": write_obj(folder / "lens.obj", make_closed_surface()),
    }
    xyz = folder / "dem_rotated.xyz"
    make_xyz_points().to_csv(xyz, index=False, float_format="%.10g")
    paths["xyz"] = xyz
    stubs = {"binary_dxf": ("binary_stub.dxf", BINARY_SENTINEL + b"\r\n\x1a\x00" + bytes(32)),
             "dwg": ("drawing_stub.dwg", b"AC1032" + bytes(64)),
             "unknown": ("random.bin", np.random.default_rng(7).integers(0, 256, 256, dtype=np.uint8).tobytes())}
    for key, (fname, data) in stubs.items():
        (folder / fname).write_bytes(data)
        paths[key] = folder / fname
    return paths
