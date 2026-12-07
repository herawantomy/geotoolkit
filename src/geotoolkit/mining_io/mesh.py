"""Triangulated surfaces and polylines, plus the Wavefront OBJ reader/writer.

:class:`Surface` is the in-memory form every surface reader returns (GOCAD TSurf, ASCII DXF 3DFACE / polyface
meshes, OBJ): an ``(n, 3)`` float array of vertices and an ``(m, 3)`` integer array of 0-based triangle indices.

Errors: :func:`read_obj` raises :class:`~geotoolkit.common.DataError` with the file name and line number for a
vertex without three numeric coordinates, a face with fewer than three corners, a non-integer index or an index
that points to a vertex that does not exist.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from geotoolkit.common import DataError


@dataclass
class Surface:
    """A triangulated surface (wireframe, DTM triangulation, solid).

    Attributes:
        vertices: ``(n, 3)`` array of x, y, z.
        triangles: ``(m, 3)`` array of 0-based vertex indices.
        name: object name carried through readers and writers.
    """

    vertices: np.ndarray
    triangles: np.ndarray
    name: str = "surface"

    def __post_init__(self) -> None:
        self.vertices = np.asarray(self.vertices, dtype=float).reshape(-1, 3)
        self.triangles = np.asarray(self.triangles, dtype=np.int64).reshape(-1, 3)

    @property
    def n_vertices(self) -> int:
        """Number of vertices."""
        return int(self.vertices.shape[0])

    @property
    def n_triangles(self) -> int:
        """Number of triangles."""
        return int(self.triangles.shape[0])

    def bounds(self) -> dict[str, float]:
        """Return ``{xmin, xmax, ymin, ymax, zmin, zmax}`` of the finite vertices.

        Returns:
            Mapping of the six bounds (NaN when no vertex is finite).
        """
        v = self.vertices[np.isfinite(self.vertices).all(axis=1)]
        if v.size == 0:
            return {k: float("nan") for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}
        lo, hi = v.min(axis=0), v.max(axis=0)
        return {"xmin": lo[0], "xmax": hi[0], "ymin": lo[1], "ymax": hi[1], "zmin": lo[2], "zmax": hi[2]}

    def triangle_areas(self) -> np.ndarray:
        """Area of every triangle (requires valid indices).

        Returns:
            ``(m,)`` array of areas in square grid units (m2).
        """
        a, b, c = (self.vertices[self.triangles[:, k]] for k in range(3))
        return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


@dataclass
class Polyline:
    """An open or closed 3D polyline (contour, string, outline)."""

    vertices: np.ndarray
    closed: bool = False
    layer: str = "0"
    attributes: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.vertices = np.asarray(self.vertices, dtype=float).reshape(-1, 3)


def merge_triangle_soup(corners: np.ndarray, name: str = "surface", decimals: int = 9) -> Surface:
    """Build a :class:`Surface` from an ``(m, 3, 3)`` array of triangle corners, merging shared vertices.

    Args:
        corners: triangle corners, ``(m, 3, 3)`` (triangle, corner, x/y/z).
        name: name of the surface.
        decimals: corners equal after rounding to this many decimals are merged.

    Returns:
        The surface with shared vertices.
    """
    corners = np.asarray(corners, dtype=float).reshape(-1, 3, 3)
    if corners.size == 0:
        return Surface(np.empty((0, 3)), np.empty((0, 3), dtype=np.int64), name)
    flat = corners.reshape(-1, 3)
    unique, inverse = np.unique(np.round(flat, decimals), axis=0, return_inverse=True)
    return Surface(unique, inverse.reshape(-1, 3), name)


def _fmt(value: float) -> str:
    return format(float(value), ".10g")


def write_obj(path: str | Path, surfaces: Surface | Sequence[Surface] = (),
              polylines: Iterable[Polyline] = ()) -> Path:
    """Write surfaces (``f`` records) and polylines (``l`` records) to a Wavefront OBJ file.

    Each surface becomes an ``o`` object. Indices are 1-based and global, as the OBJ format requires.

    Args:
        path: output ``.obj`` file.
        surfaces: one surface or a sequence of surfaces.
        polylines: polylines written as ``l`` records.

    Returns:
        The path written.
    """
    path = Path(path)
    if isinstance(surfaces, Surface):
        surfaces = [surfaces]
    lines = ["# Wavefront OBJ written by geotoolkit.mining_io"]
    offset = 0
    for surf in surfaces:
        lines.append(f"o {surf.name}")
        lines += [f"v {_fmt(x)} {_fmt(y)} {_fmt(z)}" for x, y, z in surf.vertices]
        lines += [f"f {a + offset + 1} {b + offset + 1} {c + offset + 1}" for a, b, c in surf.triangles]
        offset += surf.n_vertices
    for i, pl in enumerate(polylines):
        lines.append(f"o {pl.layer}_polyline_{i + 1}")
        lines += [f"v {_fmt(x)} {_fmt(y)} {_fmt(z)}" for x, y, z in pl.vertices]
        idx = list(range(offset + 1, offset + len(pl.vertices) + 1))
        if pl.closed and idx:
            idx.append(idx[0])
        if len(idx) >= 2:
            lines.append("l " + " ".join(map(str, idx)))
        offset += len(pl.vertices)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _obj_index(token: str, n_vertices: int) -> int:
    """Convert one OBJ face token (``7``, ``7/1/3``, ``-1``) to a 0-based index."""
    i = int(token.split("/")[0])
    return n_vertices + i if i < 0 else i - 1


def read_obj(path: str | Path) -> list[Surface]:
    """Read the triangles of a Wavefront OBJ file, one :class:`Surface` per ``o``/``g`` object.

    Polygons with more than three corners are fan-triangulated. Texture, normal and line records are ignored.
    Indices in the returned surfaces are local to each object.

    Args:
        path: ``.obj`` file to read.

    Returns:
        One surface per object that has faces.

    Raises:
        DataError: a vertex without three numeric coordinates, a face with fewer than three corners, a
            non-integer index or an index to a vertex that does not exist (file name and line number given).
    """
    path = Path(path)
    vertices: list[list[float]] = []
    objects: list[tuple[str, list[list[int]]]] = [("surface", [])]
    for n, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        parts = raw.split()
        if not parts:
            continue
        key = parts[0]
        try:
            if key == "v":
                if len(parts) < 4:
                    raise ValueError("a vertex needs x, y and z")
                vertices.append([float(t) for t in parts[1:4]])
            elif key in ("o", "g"):
                objects.append((" ".join(parts[1:]) or "surface", []))
            elif key == "f":
                if len(parts) < 4:
                    raise ValueError("a face needs at least three corners")
                idx = [_obj_index(t, len(vertices)) for t in parts[1:]]
                bad = [i for i in idx if not 0 <= i < len(vertices)]
                if bad:
                    raise ValueError(f"face refers to vertex {bad[0] + 1} but only {len(vertices)} are defined")
                objects[-1][1].extend([idx[0], idx[k], idx[k + 1]] for k in range(1, len(idx) - 1))
        except ValueError as exc:
            raise DataError(f"{path.name} line {n}: {exc}") from exc
    all_v = np.asarray(vertices, dtype=float).reshape(-1, 3)
    out = []
    for name, tris in objects:
        if not tris:
            continue
        t = np.asarray(tris, dtype=np.int64)
        used, local = np.unique(t, return_inverse=True)
        out.append(Surface(all_v[used], local.reshape(-1, 3), name))
    return out
