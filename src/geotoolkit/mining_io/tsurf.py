"""GOCAD TSurf (``.ts``) triangulated-surface reader and writer.

A TSurf file holds one or more ``GOCAD TSurf`` objects. Each has a ``HEADER { name: ... }`` block, vertices
(``VRTX``/``PVRTX id x y z [properties]``), shared vertices (``ATOM``/``PATOM id ref``) and triangles
(``TRGL a b c``) in one or more ``TFACE`` parts, closed by ``END``. ``ZPOSITIVE Depth`` flips z.
Other GOCAD object types (PLine, VSet, Voxet ...) in the same file are skipped.

Errors: a ``VRTX``/``ATOM``/``TRGL`` record with missing or non-numeric fields, or an ``ATOM`` that refers to an
undefined vertex, raises :class:`~geotoolkit.common.DataError` with the file name and line number. A triangle
that refers to an undefined vertex is kept with index ``-1`` for :func:`~geotoolkit.mining_io.check_surface`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from geotoolkit.common import DataError

from .mesh import Surface


@dataclass
class _TSurfBuilder:
    name: str = "surface"
    z_sign: float = 1.0
    ids: dict[int, int] = field(default_factory=dict)
    vertices: list[list[float]] = field(default_factory=list)
    triangles: list[list[int]] = field(default_factory=list)

    def vertex(self, parts: list[str]) -> None:
        self.ids[int(parts[1])] = len(self.vertices)
        self.vertices.append([float(parts[2]), float(parts[3]), float(parts[4])])

    def atom(self, parts: list[str]) -> None:
        ref = int(parts[2])
        if ref not in self.ids:
            raise ValueError(f"ATOM {parts[1]} refers to undefined vertex {ref}")
        self.ids[int(parts[1])] = self.ids[ref]

    def triangle(self, parts: list[str]) -> None:
        self.triangles.append([self.ids.get(int(p), -1) for p in parts[1:4]])

    def build(self) -> Surface:
        surf = Surface(np.asarray(self.vertices, dtype=float), np.asarray(self.triangles, dtype=np.int64), self.name)
        surf.vertices[:, 2] *= self.z_sign
        return surf


def _header_name(line: str) -> str | None:
    text = line.strip().strip("{}").strip()
    if text.lower().startswith("name:"):
        return text.split(":", 1)[1].strip() or None
    return None


def read_tsurf(path: str | Path) -> list[Surface]:
    """Read every ``GOCAD TSurf`` object in a file, one :class:`Surface` each.

    Triangles that reference an undefined vertex id get index ``-1`` so that
    :func:`geotoolkit.mining_io.check_surface` can report them.

    Args:
        path: ``.ts`` file to read.

    Returns:
        One surface per TSurf object.

    Raises:
        DataError: a malformed ``VRTX``, ``ATOM`` or ``TRGL`` record (file name and line number given).
    """
    surfaces: list[Surface] = []
    current: _TSurfBuilder | None = None
    in_header = False
    path = Path(path)
    for n, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        line = raw.strip()
        parts = line.split()
        if not parts:
            continue
        key = parts[0].upper()
        if key == "GOCAD":
            current = _TSurfBuilder() if len(parts) > 1 and parts[1].upper() == "TSURF" else None
            continue
        if current is None:
            continue
        if key.startswith("HEADER") or in_header:
            in_header = not line.endswith("}")
            for piece in line.replace("HEADER", "", 1).split(";"):
                current.name = _header_name(piece) or current.name
        elif key in ("VRTX", "PVRTX", "ATOM", "PATOM", "TRGL"):
            try:
                if key == "TRGL":
                    current.triangle(parts)
                elif key in ("ATOM", "PATOM"):
                    current.atom(parts)
                else:
                    current.vertex(parts)
            except (ValueError, IndexError) as exc:
                raise DataError(f"{path.name} line {n}: malformed {key} record {line!r} ({exc})") from exc
        elif key == "ZPOSITIVE":
            current.z_sign = -1.0 if parts[1].lower() == "depth" else 1.0
        elif key == "END":
            surfaces.append(current.build())
            current = None
    if current is not None:                 # tolerate a missing final END
        surfaces.append(current.build())
    return surfaces


def write_tsurf(path: str | Path, surfaces: Surface | Sequence[Surface]) -> Path:
    """Write one or more surfaces as GOCAD TSurf objects (1-based vertex ids, one TFACE per surface).

    Args:
        path: output ``.ts`` file.
        surfaces: one surface or a sequence of surfaces.

    Returns:
        The path written.
    """
    path = Path(path)
    if isinstance(surfaces, Surface):
        surfaces = [surfaces]
    lines: list[str] = []
    for surf in surfaces:
        lines += ["GOCAD TSurf 1", "HEADER {", f"name:{surf.name}", "}", "TFACE"]
        lines += [f"VRTX {i + 1} {x:.10g} {y:.10g} {z:.10g}" for i, (x, y, z) in enumerate(surf.vertices)]
        lines += [f"TRGL {a + 1} {b + 1} {c + 1}" for a, b, c in surf.triangles]
        lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
