"""Quality checks for grids, XYZ point grids and triangulated surfaces.

Every check returns a list of :class:`~geotoolkit.common.Issue` with ``table`` set to ``"grid"``, ``"xyz"`` or
``"surface"`` and the object name in ``details["object"]`` (``hole_id`` is not used). :func:`check_file`
detects the format of a file, reads it if it is supported and runs the matching checks.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from geotoolkit.common import Issue

from .detect import SUPPORTED, detect_format
from .dxf import DxfContent, read_dxf
from .grids import Grid, analyse_xyz_grid, read_ascii_grid, read_xyz
from .mesh import Surface, read_obj
from .tsurf import read_tsurf

# ------------------------------------------------------------------------------------------ grids


def check_grid(grid: Grid, name: str = "grid", max_null_fraction: float = 0.05) -> list[Issue]:
    """Check a raster grid: cell size, null cells (count, fraction, first positions) and extent."""
    out: list[Issue] = []
    if not np.isfinite(grid.cellsize) or grid.cellsize <= 0:
        out.append(Issue("grid_cell_size", "error", "grid", f"cell size {grid.cellsize} is not positive",
                         details={"object": name}))
    null = np.isnan(grid.values)
    n_null, frac = int(null.sum()), float(null.mean())
    if n_null == null.size:
        out.append(Issue("grid_all_null", "error", "grid", "every cell is null", details={"object": name}))
    elif n_null:
        rows, cols = np.nonzero(null)
        sev = "warning" if frac > max_null_fraction else "info"
        out.append(Issue("grid_nulls", sev, "grid", f"{n_null} null cells ({frac:.1%})",
                         details={"object": name, "count": n_null, "fraction": round(frac, 6),
                                  "first_cells": list(zip(rows[:10].tolist(), cols[:10].tolist(), strict=True))}))
    ext = grid.extent()
    z = grid.values[~null]
    out.append(Issue("grid_extent", "info", "grid",
                     f"{grid.ncols} x {grid.nrows} cells of {grid.cellsize:g}",
                     details={"object": name, **ext, "zmin": float(z.min()) if z.size else None,
                              "zmax": float(z.max()) if z.size else None}))
    return out


def check_xyz_grid(points: pd.DataFrame, name: str = "xyz", tolerance: float = 0.01) -> list[Issue]:
    """Check x, y, z points meant to form a grid: null z, duplicates, regularity, cell size, rotation, gaps."""
    out: list[Issue] = []
    n_null = int(points.z.isna().sum())
    if n_null:
        out.append(Issue("xyz_null_z", "warning", "xyz", f"{n_null} points have no z", details={"object": name,
                                                                                           "count": n_null}))
    info = analyse_xyz_grid(points, tolerance)
    if info.n_duplicates:
        out.append(Issue("xyz_duplicate_xy", "error", "xyz", f"{info.n_duplicates} duplicate x, y positions",
                         details={"object": name, "count": info.n_duplicates}))
    if not info.is_regular:
        out.append(Issue("xyz_irregular", "warning", "xyz",
                         f"points are not on a regular grid (max offset {info.max_offset:.3f} cells)",
                         details={"object": name, "dx": info.dx, "dy": info.dy}))
        return out
    if not np.isclose(info.dx, info.dy, rtol=1e-6):
        out.append(Issue("xyz_cell_size_mismatch", "info", "xyz",
                         f"cells are not square (dx={info.dx:g}, dy={info.dy:g})",
                         details={"object": name, "dx": info.dx, "dy": info.dy}))
    if abs(info.rotation_deg) > 1e-6:
        out.append(Issue("xyz_rotated", "info", "xyz", f"grid is rotated {info.rotation_deg:.3f} deg",
                         details={"object": name, "rotation_deg": round(info.rotation_deg, 6)}))
    if info.n_missing:
        out.append(Issue("xyz_missing_nodes", "warning", "xyz", f"{info.n_missing} grid nodes have no point",
                         details={"object": name, "count": info.n_missing}))
    out.append(Issue("xyz_grid", "info", "xyz", f"{info.nx} x {info.ny} nodes, dx={info.dx:g}, dy={info.dy:g}",
                     details={"object": name, "nx": info.nx, "ny": info.ny, "dx": info.dx, "dy": info.dy}))
    return out


# ------------------------------------------------------------------------------------------ surfaces


def _edge_counts(triangles: np.ndarray) -> Counter:
    edges = np.sort(np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]), axis=1)
    return Counter(map(tuple, edges.tolist()))


def _degenerate(surface: Surface, rel_tol: float) -> np.ndarray:
    t = surface.triangles
    repeated = (t[:, 0] == t[:, 1]) | (t[:, 1] == t[:, 2]) | (t[:, 0] == t[:, 2])
    b = surface.bounds()
    diag2 = (b["xmax"] - b["xmin"]) ** 2 + (b["ymax"] - b["ymin"]) ** 2 + (b["zmax"] - b["zmin"]) ** 2
    return repeated | (surface.triangle_areas() <= rel_tol * max(diag2, 1e-300))


def _surface_issue(check: str, severity: str, message: str, name: str, **details: object) -> Issue:
    return Issue(check, severity, "surface", message, details={"object": name, **details})


def check_surface(surface: Surface, expect_closed: bool | None = None, area_tol: float = 1e-12) -> list[Issue]:
    """Check a triangulated surface.

    Flags non-finite vertices, out-of-range indices, degenerate triangles (repeated index or zero area relative
    to the bounding box), duplicate triangles, unused vertices, non-manifold edges and reports whether the
    surface is closed. ``expect_closed=True`` turns an open surface into an error (e.g. for solids).
    """
    name = surface.name
    out: list[Issue] = []
    bad_v = ~np.isfinite(surface.vertices).all(axis=1)
    if bad_v.any():
        out.append(_surface_issue("surface_null_vertex", "error", f"{int(bad_v.sum())} vertices are not finite",
                                  name, count=int(bad_v.sum()), first=np.flatnonzero(bad_v)[:10].tolist()))
    t = surface.triangles
    bad_t = ((t < 0) | (t >= surface.n_vertices)).any(axis=1)
    if bad_t.any():
        out.append(_surface_issue("surface_bad_index", "error",
                                  f"{int(bad_t.sum())} triangles reference missing vertices", name,
                                  count=int(bad_t.sum()), first=np.flatnonzero(bad_t)[:10].tolist()))
    valid = Surface(surface.vertices, t[~bad_t], name)
    if valid.n_triangles == 0:
        out.append(_surface_issue("surface_empty", "error", "surface has no valid triangles", name))
        return out
    degenerate = _degenerate(valid, area_tol)
    if degenerate.any():
        idx = np.flatnonzero(~bad_t)[degenerate]
        out.append(_surface_issue("surface_degenerate_triangle", "error",
                                  f"{int(degenerate.sum())} degenerate triangles (zero area or repeated vertex)",
                                  name, count=int(degenerate.sum()), first=idx[:20].tolist()))
    keys = np.sort(valid.triangles, axis=1)
    n_dup = len(keys) - len(np.unique(keys, axis=0))
    if n_dup:
        out.append(_surface_issue("surface_duplicate_triangle", "warning", f"{n_dup} duplicate triangles", name,
                                  count=n_dup))
    unused = surface.n_vertices - len(np.unique(valid.triangles))
    if unused:
        out.append(_surface_issue("surface_unused_vertex", "info", f"{unused} vertices are not used", name,
                                  count=unused))
    counts = _edge_counts(valid.triangles[~degenerate])
    boundary = sum(1 for c in counts.values() if c == 1)
    nonmanifold = sum(1 for c in counts.values() if c > 2)
    if nonmanifold:
        out.append(_surface_issue("surface_nonmanifold_edge", "warning",
                                  f"{nonmanifold} edges are shared by more than two triangles", name,
                                  count=nonmanifold))
    closed = boundary == 0
    if expect_closed and not closed:
        out.append(_surface_issue("surface_not_closed", "error", f"surface is open: {boundary} boundary edges",
                                  name, boundary_edges=boundary))
    else:
        out.append(_surface_issue("surface_closure", "info",
                                  "surface is closed" if closed else f"surface is open: {boundary} boundary edges",
                                  name, closed=closed, boundary_edges=boundary))
    out.append(_surface_issue("surface_extent", "info",
                              f"{surface.n_vertices} vertices, {surface.n_triangles} triangles", name,
                              **surface.bounds()))
    return out


# ------------------------------------------------------------------------------------------ files


def read_any(path: str | Path) -> Grid | pd.DataFrame | list[Surface] | DxfContent:
    """Read a supported file into its natural object: Grid, XYZ DataFrame, list of Surface or DxfContent."""
    info = detect_format(path)
    if info.status != SUPPORTED:
        raise ValueError(f"{Path(path).name}: {info.format} is {info.status} ({info.reason})")
    readers = {"esri_ascii_grid": read_ascii_grid, "xyz_points": read_xyz, "gocad_tsurf": read_tsurf,
               "wavefront_obj": read_obj, "ascii_dxf": read_dxf}
    return readers[info.format](path)


def check_file(path: str | Path, expect_closed: bool | None = None) -> list[Issue]:
    """Detect, read and quality-check one file. Unsupported formats return a single ``format_*`` issue."""
    path = Path(path)
    info = detect_format(path)
    if info.status != SUPPORTED:
        sev = "warning" if info.status == "detected-not-parsed" else "error"
        return [Issue(f"format_{info.status.replace('-', '_')}", sev, "file", f"{info.format}: {info.reason}",
                      details={"object": path.name})]
    obj = read_any(path)
    if isinstance(obj, Grid):
        return check_grid(obj, path.stem)
    if isinstance(obj, pd.DataFrame):
        return check_xyz_grid(obj, path.stem)
    out: list[Issue] = []
    if isinstance(obj, DxfContent):
        out.append(Issue("dxf_content", "info", "file",
                         f"{len(obj.polylines)} polylines, {obj.surface.n_triangles} triangles",
                         details={"object": path.name, "polylines": len(obj.polylines),
                                  "triangles": obj.surface.n_triangles, "skipped": obj.skipped}))
    surfaces = obj if isinstance(obj, list) else [obj.surface]
    for s in surfaces:
        if s.n_triangles:
            out += check_surface(s, expect_closed)
    return out
