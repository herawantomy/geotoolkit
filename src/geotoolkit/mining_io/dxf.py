"""Minimal ASCII DXF reader and writer for polylines and triangulated faces (no external library).

ASCII DXF is a list of *group code* / *value* line pairs. Only the ``ENTITIES`` section is read and only the
geometry that mining and GIS packages commonly exchange is turned into objects:

========================  ==============================================================
Entity                    Result
========================  ==============================================================
``LINE``                  two-vertex :class:`Polyline`
``LWPOLYLINE``            :class:`Polyline` (elevation from group 38)
``POLYLINE`` + ``VERTEX`` :class:`Polyline` (2D/3D), or triangles if it is a polyface mesh
``3DFACE``                one triangle, or two if the fourth corner differs from the third
========================  ==============================================================

Every other entity type is counted in :attr:`DxfContent.skipped`. Binary DXF is rejected.

Errors: binary DXF, lines that are not group-code pairs, non-numeric coordinates and polyface faces that point to
missing vertices raise :class:`~geotoolkit.common.DataError` naming the file.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from geotoolkit.common import DataError

from .mesh import Polyline, Surface, merge_triangle_soup

BINARY_SENTINEL = b"AutoCAD Binary DXF"

Entity = tuple[str, list[tuple[int, str]]]


@dataclass
class DxfContent:
    """Geometry read from an ASCII DXF file."""

    polylines: list[Polyline]
    surface: Surface
    skipped: dict[str, int] = field(default_factory=dict)


def _pairs(text: str) -> list[tuple[int, str]]:
    lines = text.splitlines()
    if len(lines) % 2:
        lines = lines[:-1]
    out = []
    for code, value in zip(lines[0::2], lines[1::2], strict=True):
        try:
            out.append((int(code.strip()), value.strip()))
        except ValueError as exc:
            raise DataError(f"not an ASCII DXF group code: {code.strip()!r}") from exc
    return out


def _entities_section(pairs: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Pairs inside ``SECTION / ENTITIES ... ENDSEC``; the whole file if there are no sections."""
    for k in range(len(pairs) - 1):
        if pairs[k] == (0, "SECTION") and pairs[k + 1] == (2, "ENTITIES"):
            end = next((m for m in range(k + 2, len(pairs)) if pairs[m] == (0, "ENDSEC")), len(pairs))
            return pairs[k + 2:end]
    return [p for p in pairs if p != (0, "EOF")]


def _split_entities(pairs: list[tuple[int, str]]) -> Iterator[Entity]:
    current: Entity | None = None
    for code, value in pairs:
        if code == 0:
            if current is not None:
                yield current
            current = (value.upper(), [])
        elif current is not None:
            current[1].append((code, value))
    if current is not None:
        yield current


def _get(groups: list[tuple[int, str]], code: int, default: float = 0.0) -> float:
    return next((float(v) for c, v in groups if c == code), default)


def _layer(groups: list[tuple[int, str]]) -> str:
    return next((v for c, v in groups if c == 8), "0")


def _point(groups: list[tuple[int, str]], base: int = 10) -> list[float]:
    return [_get(groups, base), _get(groups, base + 10), _get(groups, base + 20)]


def _lwpolyline(groups: list[tuple[int, str]]) -> Polyline:
    elevation = _get(groups, 38)
    xs = [float(v) for c, v in groups if c == 10]
    ys = [float(v) for c, v in groups if c == 20]
    verts = [[x, y, elevation] for x, y in zip(xs, ys, strict=False)]
    closed = bool(int(_get(groups, 70)) & 1)
    return Polyline(np.asarray(verts).reshape(-1, 3), closed, _layer(groups))


def _face_corners(groups: list[tuple[int, str]]) -> list[np.ndarray]:
    c = [np.array(_point(groups, 10 + k)) for k in range(4)]
    tris = [np.stack([c[0], c[1], c[2]])]
    if not np.allclose(c[3], c[2]):
        tris.append(np.stack([c[0], c[2], c[3]]))
    return tris


def _polyface(vertices: list[tuple[int, list[tuple[int, str]]]]) -> list[np.ndarray]:
    """Triangles of a polyface mesh: VERTEX flag 192 = position, flag 128 = face record (groups 71-74)."""
    positions = [np.array(_point(g)) for flag, g in vertices if flag & 64]
    tris = []
    for flag, g in vertices:
        if flag & 128 and not flag & 64:
            idx = [abs(int(_get(g, code))) - 1 for code in (71, 72, 73, 74)]
            idx = [i for i in idx if i >= 0]
            tris += [np.stack([positions[idx[0]], positions[idx[k]], positions[idx[k + 1]]])
                     for k in range(1, len(idx) - 1)]
    return tris


def _collect(entities: Iterable[Entity]) -> tuple[list[Polyline], list[np.ndarray], Counter]:
    polylines: list[Polyline] = []
    triangles: list[np.ndarray] = []
    skipped: Counter = Counter()
    open_poly: tuple[list[tuple[int, str]], list[tuple[int, list[tuple[int, str]]]]] | None = None
    for kind, groups in entities:
        if open_poly is not None and kind == "VERTEX":
            open_poly[1].append((int(_get(groups, 70)), groups))
            continue
        if open_poly is not None:              # SEQEND (or a malformed file) closes the POLYLINE
            head, verts = open_poly
            flag = int(_get(head, 70))
            if flag & 64:
                triangles += _polyface(verts)
            else:
                pts = np.array([_point(g) for _, g in verts]).reshape(-1, 3)
                if not flag & 8 and any(c == 30 for c, _ in head):   # 2D polyline: elevation on the header
                    pts[:, 2] = _get(head, 30)
                polylines.append(Polyline(pts, bool(flag & 1), _layer(head)))
            open_poly = None
            if kind == "SEQEND":
                continue
        if kind == "POLYLINE":
            open_poly = (groups, [])
        elif kind == "LWPOLYLINE":
            polylines.append(_lwpolyline(groups))
        elif kind == "LINE":
            polylines.append(Polyline(np.array([_point(groups, 10), _point(groups, 11)]), False, _layer(groups)))
        elif kind == "3DFACE":
            triangles += _face_corners(groups)
        else:
            skipped[kind] += 1
    return polylines, triangles, skipped


def read_dxf(path: str | Path, name: str | None = None) -> DxfContent:
    """Read polylines and faces from an ASCII DXF file.

    Faces from all ``3DFACE`` entities and polyface meshes are merged into one :class:`Surface` with shared
    vertices.

    Args:
        path: ASCII ``.dxf`` file to read.
        name: name of the merged surface; default the file stem.

    Returns:
        Polylines, the merged surface and counts of skipped entity types.

    Raises:
        DataError: binary DXF, text that is not group-code pairs, a non-numeric coordinate or a polyface face
            that references a missing vertex.
    """
    path = Path(path)
    with path.open("rb") as fh:
        if fh.read(len(BINARY_SENTINEL)) == BINARY_SENTINEL:
            raise DataError(f"{path.name} is a binary DXF; only ASCII DXF is supported")
    try:
        pairs = _entities_section(_pairs(path.read_text(encoding="utf-8", errors="replace")))
        polylines, triangles, skipped = _collect(_split_entities(pairs))
    except DataError as exc:
        raise DataError(f"{path.name}: {exc}") from exc
    except (ValueError, IndexError) as exc:
        raise DataError(f"{path.name}: malformed DXF entity data ({exc})") from exc
    corners = np.stack(triangles) if triangles else np.empty((0, 3, 3))
    return DxfContent(polylines, merge_triangle_soup(corners, name or path.stem), dict(skipped))


# ------------------------------------------------------------------------------------------ writer


def _num(v: float) -> str:
    return format(float(v), ".10g")


def _xyz_groups(p: np.ndarray, base: int = 10) -> list[str]:
    return [str(base), _num(p[0]), str(base + 10), _num(p[1]), str(base + 20), _num(p[2])]


def _polyline_groups(pl: Polyline, planar_as_lwpolyline: bool) -> list[str]:
    z = pl.vertices[:, 2]
    if planar_as_lwpolyline and np.allclose(z, z[0]):
        out = ["0", "LWPOLYLINE", "8", pl.layer, "90", str(len(pl.vertices)), "70", str(int(pl.closed)),
               "38", _num(z[0])]
        for x, y, _ in pl.vertices:
            out += ["10", _num(x), "20", _num(y)]
        return out
    out = ["0", "POLYLINE", "8", pl.layer, "66", "1", "70", str(8 + int(pl.closed))]
    for p in pl.vertices:
        out += ["0", "VERTEX", "8", pl.layer, *_xyz_groups(p), "70", "32"]
    return out + ["0", "SEQEND"]


def _face_groups(corners: np.ndarray, layer: str) -> list[str]:
    out = ["0", "3DFACE", "8", layer]
    for k, p in enumerate([corners[0], corners[1], corners[2], corners[2]]):
        out += _xyz_groups(p, 10 + k)
    return out


def write_dxf(path: str | Path, polylines: Iterable[Polyline] = (), surface: Surface | None = None,
              face_layer: str = "SURFACE", planar_as_lwpolyline: bool = True) -> Path:
    """Write polylines and surface triangles to a minimal ASCII DXF (``ENTITIES`` section only).

    Polylines at a single elevation are written as ``LWPOLYLINE`` (if ``planar_as_lwpolyline``), others as
    3D ``POLYLINE``; triangles as ``3DFACE``.

    Args:
        path: output ``.dxf`` file.
        polylines: polylines to write.
        surface: optional surface whose triangles are written.
        face_layer: layer of the ``3DFACE`` entities.
        planar_as_lwpolyline: write single-elevation polylines as ``LWPOLYLINE``.

    Returns:
        The path written.
    """
    path = Path(path)
    out = ["0", "SECTION", "2", "ENTITIES"]
    for pl in polylines:
        out += _polyline_groups(pl, planar_as_lwpolyline)
    if surface is not None:
        for tri in surface.triangles:
            out += _face_groups(surface.vertices[tri], face_layer)
    out += ["0", "ENDSEC", "0", "EOF"]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path
