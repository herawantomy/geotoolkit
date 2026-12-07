"""Classify a file by its content signature, never by its extension alone.

Every file gets one of three statuses:

* ``supported`` - an open text format this package reads;
* ``detected-not-parsed`` - the signature is recognised (e.g. binary DXF, DWG, shapefile, TIFF, other GOCAD
  objects) but this package does not parse it and does not pretend to;
* ``unknown`` - nothing recognised. Proprietary binary formats end up here unless they carry a public
  signature.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SUPPORTED = "supported"
DETECTED = "detected-not-parsed"
UNKNOWN = "unknown"

# (signature at offset 0, format name, reason)
_BINARY_SIGNATURES: tuple[tuple[bytes, str, str], ...] = (
    (b"AutoCAD Binary DXF", "binary_dxf", "binary DXF sentinel; only ASCII DXF is parsed"),
    (b"AC10", "dwg", "DWG drawing signature; DWG is a closed binary format"),
    (b"\x00\x00\x27\x0a", "esri_shapefile", "shapefile magic number 9994; use a GIS library"),
    (b"II*\x00", "tiff", "little-endian TIFF/GeoTIFF; use a raster library"),
    (b"MM\x00*", "tiff", "big-endian TIFF/GeoTIFF; use a raster library"),
    (b"DSBB", "surfer_binary_grid", "Surfer 6 binary grid signature"),
    (b"DSRB", "surfer_binary_grid", "Surfer 7 binary grid signature"),
    (b"%PDF", "pdf", "PDF document"),
    (b"PK\x03\x04", "zip_container", "ZIP container (may hold any data)"),
    (b"SQLite format 3\x00", "sqlite", "SQLite database"),
    (b"\x89HDF\r\n\x1a\n", "hdf5", "HDF5 container"),
)


@dataclass(frozen=True)
class FormatInfo:
    """Result of :func:`detect_format`."""

    path: Path
    format: str
    status: str
    reason: str


def _non_empty_lines(text: str, limit: int = 40) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()][:limit]


def _is_number_row(line: str) -> bool:
    parts = line.replace(",", " ").replace(";", " ").split()
    if len(parts) < 3:
        return False
    try:
        [float(p) for p in parts[:3]]
    except ValueError:
        return False
    return True


def _looks_like_dxf(lines: list[str]) -> bool:
    k = 0
    while k + 1 < len(lines) and lines[k] == "999":      # DXF comment pairs
        k += 2
    return k + 1 < len(lines) and lines[k] == "0" and lines[k + 1].upper() == "SECTION"


def _looks_like_obj(lines: list[str]) -> bool:
    keys = [ln.split()[0] for ln in lines if not ln.startswith("#")]
    allowed = {"v", "vt", "vn", "f", "l", "o", "g", "s", "usemtl", "mtllib", "p"}
    return bool(keys) and "v" in keys and set(keys) <= allowed


def _looks_like_xyz(lines: list[str]) -> bool:
    data = [ln for ln in lines if not ln.startswith("#")]
    if data and not _is_number_row(data[0]):
        data = data[1:]                                  # allow one header line
    return len(data) >= 3 and all(_is_number_row(ln) for ln in data[:20])


def _classify_text(lines: list[str]) -> tuple[str, str, str]:
    first = lines[0] if lines else ""
    if first.lower().startswith("ncols"):
        return "esri_ascii_grid", SUPPORTED, "ESRI ASCII grid header (ncols ...)"
    if first.upper().startswith("GOCAD TSURF"):
        return "gocad_tsurf", SUPPORTED, "GOCAD TSurf header"
    if first.upper().startswith("GOCAD "):
        kind = first.split()[1] if len(first.split()) > 1 else "object"
        return f"gocad_{kind.lower()}", DETECTED, f"GOCAD {kind} object; only TSurf is parsed"
    if _looks_like_dxf(lines):
        return "ascii_dxf", SUPPORTED, "ASCII DXF group codes (0 / SECTION)"
    if first.startswith("DSAA"):
        return "surfer_ascii_grid", DETECTED, "Surfer ASCII grid (DSAA); not parsed"
    if first.lower().startswith("solid") and any("facet" in ln for ln in lines):
        return "ascii_stl", DETECTED, "ASCII STL; not parsed"
    if _looks_like_obj(lines):
        return "wavefront_obj", SUPPORTED, "Wavefront OBJ records (v / f)"
    if _looks_like_xyz(lines):
        return "xyz_points", SUPPORTED, "rows of three or more numbers"
    return "text", UNKNOWN, "text content not recognised"


def detect_format(path: str | Path, sample_bytes: int = 8192) -> FormatInfo:
    """Classify ``path`` as ``supported``, ``detected-not-parsed`` or ``unknown`` from its first bytes.

    Args:
        path: file to classify.
        sample_bytes: number of leading bytes read.

    Returns:
        Format name, status and the reason for the decision.
    """
    path = Path(path)
    with path.open("rb") as fh:
        head = fh.read(sample_bytes)
    for signature, fmt, reason in _BINARY_SIGNATURES:
        if head.startswith(signature):
            return FormatInfo(path, fmt, DETECTED, reason)
    if not head:
        return FormatInfo(path, "empty", UNKNOWN, "file is empty")
    if b"\x00" in head:
        return FormatInfo(path, "binary", UNKNOWN, "binary content with no recognised signature")
    fmt, status, reason = _classify_text(_non_empty_lines(head.decode("latin-1")))
    return FormatInfo(path, fmt, status, reason)
