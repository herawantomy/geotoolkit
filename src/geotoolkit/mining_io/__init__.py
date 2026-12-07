"""Mining-software interchange through open text formats.

Readers and writers for the plain-text formats that geology and mine-planning packages exchange: ESRI ASCII
grids, XYZ point grids, ASCII DXF (polylines, 3DFACE, polyface meshes), GOCAD TSurf and Wavefront OBJ, plus
signature-based format detection and QC of grids and surfaces. Proprietary binary formats are detected where
they carry a public signature and reported as ``detected-not-parsed``; they are never guessed at.
"""

from .detect import DETECTED, SUPPORTED, UNKNOWN, FormatInfo, detect_format
from .dxf import DxfContent, read_dxf, write_dxf
from .grids import (
    Grid,
    XYZGridInfo,
    analyse_xyz_grid,
    read_ascii_grid,
    read_xyz,
    write_ascii_grid,
    write_xyz,
    xyz_to_grid,
)
from .mesh import Polyline, Surface, merge_triangle_soup, read_obj, write_obj
from .qc import check_file, check_grid, check_surface, check_xyz_grid, read_any
from .tsurf import read_tsurf, write_tsurf

__all__ = [
    "DETECTED", "SUPPORTED", "UNKNOWN", "DxfContent", "FormatInfo", "Grid", "Polyline", "Surface", "XYZGridInfo",
    "analyse_xyz_grid", "check_file", "check_grid", "check_surface", "check_xyz_grid", "detect_format",
    "merge_triangle_soup", "read_any", "read_ascii_grid", "read_dxf", "read_obj", "read_tsurf", "read_xyz",
    "write_ascii_grid", "write_dxf", "write_obj", "write_tsurf", "write_xyz", "xyz_to_grid",
]
