"""ESRI ASCII grids and XYZ point grids.

* :class:`Grid` holds a north-up raster: ``values[0]`` is the northern row, null cells are ``NaN``.
* :func:`read_ascii_grid` / :func:`write_ascii_grid` handle the ESRI ASCII grid (``.asc``) text format.
* :func:`read_xyz` reads x, y, z point files; :func:`analyse_xyz_grid` decides whether the points form a
  regular grid and returns its cell size and rotation; :func:`xyz_to_grid` turns an unrotated one into a
  :class:`Grid`.

Errors: a malformed ASCII grid header or body (missing ``ncols``/``nrows``, a non-numeric value, the wrong number
of values, a cell size that is not positive) raises :class:`~geotoolkit.common.DataError` naming the file.
:func:`analyse_xyz_grid` raises :class:`~geotoolkit.common.DataError` for missing ``x``/``y`` columns or fewer
than four distinct points.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from geotoolkit.common import DataError, require_columns

_HEADER_KEYS = ("ncols", "nrows", "xllcorner", "yllcorner", "xllcenter", "yllcenter", "cellsize",
                "nodata_value", "dx", "dy")


@dataclass
class Grid:
    """A regular, north-up raster grid.

    Attributes:
        values: ``(nrows, ncols)`` float array, row 0 = north; null cells are ``NaN``.
        xll: x (easting) of the lower-left corner of the lower-left cell, in metres.
        yll: y (northing) of the lower-left corner of the lower-left cell, in metres.
        cellsize: square cell size in metres.
        nodata: value written for null cells.
    """

    values: np.ndarray
    xll: float
    yll: float
    cellsize: float
    nodata: float = -9999.0

    def __post_init__(self) -> None:
        self.values = np.asarray(self.values, dtype=float)
        if self.values.ndim != 2:
            raise ValueError("grid values must be a 2D array")

    @property
    def nrows(self) -> int:
        """Number of rows."""
        return int(self.values.shape[0])

    @property
    def ncols(self) -> int:
        """Number of columns."""
        return int(self.values.shape[1])

    def extent(self) -> dict[str, float]:
        """Outer edges ``{xmin, xmax, ymin, ymax}`` of the grid.

        Returns:
            Mapping of the four outer edges in grid units (m).
        """
        return {"xmin": self.xll, "xmax": self.xll + self.ncols * self.cellsize,
                "ymin": self.yll, "ymax": self.yll + self.nrows * self.cellsize}

    def x_centres(self) -> np.ndarray:
        """Cell-centre x per column, west to east.

        Returns:
            ``(ncols,)`` array of x in grid units (m).
        """
        return self.xll + (np.arange(self.ncols) + 0.5) * self.cellsize

    def y_centres(self) -> np.ndarray:
        """Cell-centre y per row, north to south (matching ``values`` rows).

        Returns:
            ``(nrows,)`` array of y in grid units (m).
        """
        return self.yll + (self.nrows - np.arange(self.nrows) - 0.5) * self.cellsize

    def to_xyz(self, drop_null: bool = True) -> pd.DataFrame:
        """Cell centres as an ``x, y, z`` DataFrame (south-west first, x fastest).

        Args:
            drop_null: leave out cells whose value is ``NaN``.

        Returns:
            DataFrame with ``x, y, z``, one row per cell.
        """
        xx, yy = np.meshgrid(self.x_centres(), self.y_centres())
        df = pd.DataFrame({"x": xx[::-1].ravel(), "y": yy[::-1].ravel(), "z": self.values[::-1].ravel()})
        return df.dropna(subset=["z"]).reset_index(drop=True) if drop_null else df


# ------------------------------------------------------------------------------------------ ESRI ASCII


def _split_header(text: str) -> tuple[dict[str, float], list[str]]:
    header: dict[str, float] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        parts = lines[i].split()
        if not parts:
            i += 1
            continue
        key = parts[0].lower()
        if key not in _HEADER_KEYS:
            break
        try:
            header[key] = float(parts[1])
        except (IndexError, ValueError) as exc:
            raise DataError(f"ASCII grid header line {i + 1} {lines[i].strip()!r} has no numeric value") from exc
        i += 1
    return header, lines[i:]


def read_ascii_grid(path: str | Path) -> Grid:
    """Read an ESRI ASCII grid. Accepts corner or centre registration and the ``dx``/``dy`` variant if square.

    Args:
        path: ``.asc`` file to read.

    Returns:
        The grid; ``nodata`` cells are ``NaN``.

    Raises:
        DataError: the header lacks ``ncols``, ``nrows``, a lower-left corner/centre or a square positive cell
            size, or the body holds a non-numeric value or the wrong number of values.
    """
    name = Path(path).name
    try:
        header, body = _split_header(Path(path).read_text(encoding="utf-8", errors="replace"))
    except DataError as exc:
        raise DataError(f"{name}: {exc}") from exc
    for key in ("ncols", "nrows"):
        if key not in header:
            raise DataError(f"{name}: ASCII grid header has no {key}")
    cell = header.get("cellsize")
    if cell is None:
        if "dx" not in header or not np.isclose(header["dx"], header.get("dy", np.nan)):
            raise DataError(f"{name}: non-square or missing cell size is not supported")
        cell = header["dx"]
    if not cell > 0:
        raise DataError(f"{name}: cell size must be positive, got {cell:g}")
    for keys in (("xllcorner", "xllcenter"), ("yllcorner", "yllcenter")):
        if not any(k in header for k in keys):
            raise DataError(f"{name}: ASCII grid header has no {keys[0]} or {keys[1]}")
    ncols, nrows = int(header["ncols"]), int(header["nrows"])
    xll = header["xllcorner"] if "xllcorner" in header else header["xllcenter"] - cell / 2
    yll = header["yllcorner"] if "yllcorner" in header else header["yllcenter"] - cell / 2
    try:
        data = np.array(" ".join(body).split(), dtype=float)
    except ValueError as exc:
        raise DataError(f"{name}: grid body holds a value that is not a number ({exc})") from exc
    if data.size != ncols * nrows:
        raise DataError(f"{Path(path).name}: expected {ncols * nrows} values, found {data.size}")
    nodata = header.get("nodata_value", -9999.0)
    values = data.reshape(nrows, ncols)
    values[np.isclose(values, nodata)] = np.nan
    return Grid(values, xll, yll, cell, nodata)


def write_ascii_grid(grid: Grid, path: str | Path, fmt: str = "%.10g") -> Path:
    """Write a :class:`Grid` as an ESRI ASCII grid (corner registration). ``NaN`` is written as ``nodata``.

    Args:
        grid: grid to write.
        path: output ``.asc`` file.
        fmt: printf-style format of each cell value.

    Returns:
        The path written.
    """
    path = Path(path)
    head = [f"ncols {grid.ncols}", f"nrows {grid.nrows}", f"xllcorner {grid.xll:.10g}",
            f"yllcorner {grid.yll:.10g}", f"cellsize {grid.cellsize:.10g}", f"NODATA_value {grid.nodata:.10g}"]
    vals = np.where(np.isnan(grid.values), grid.nodata, grid.values)
    rows = [" ".join(fmt % v for v in row) for row in vals]
    path.write_text("\n".join(head + rows) + "\n", encoding="utf-8")
    return path


# ------------------------------------------------------------------------------------------ XYZ


_SPLIT = re.compile(r"[,\s;]+")


def _floats(line: str) -> list[float] | None:
    parts = [p for p in _SPLIT.split(line.strip()) if p]
    if len(parts) < 3:
        return None
    try:
        return [float(p) for p in parts[:3]]
    except ValueError:
        return None


def read_xyz(path: str | Path, nodata: float | None = None) -> pd.DataFrame:
    """Read an x, y, z point file (space, tab, comma or semicolon separated).

    Lines that do not start with three numbers (headers, ``#`` comments) are skipped. Values equal to
    ``nodata`` become ``NaN``.

    Args:
        path: point file to read.
        nodata: z value to treat as missing, or ``None``.

    Returns:
        DataFrame with float columns ``x, y, z``.
    """
    rows = [r for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
            if not line.lstrip().startswith("#") and (r := _floats(line)) is not None]
    df = pd.DataFrame(rows, columns=["x", "y", "z"], dtype=float)
    if nodata is not None:
        df.loc[np.isclose(df.z, nodata), "z"] = np.nan
    return df


def write_xyz(grid: Grid, path: str | Path, include_null: bool = False, delimiter: str = ",") -> Path:
    """Write grid cell centres as an x, y, z text file with a header line.

    Args:
        grid: grid to write.
        path: output file.
        include_null: also write null cells (with the grid's ``nodata`` value).
        delimiter: column separator.

    Returns:
        The path written.
    """
    path = Path(path)
    df = grid.to_xyz(drop_null=not include_null)
    df.to_csv(path, sep=delimiter, index=False, float_format="%.10g", na_rep=f"{grid.nodata:.10g}")
    return path


@dataclass(frozen=True)
class XYZGridInfo:
    """Geometry of a set of points tested as a regular grid.

    ``rotation_deg`` is the counter-clockwise angle of the grid rows from east, folded into (-45, 45].
    ``origin`` is the world position of the grid node with the smallest row and column index.
    ``max_offset`` is the largest distance of a point from its grid node, as a fraction of the cell size.
    """

    n_points: int
    n_duplicates: int
    is_regular: bool
    dx: float
    dy: float
    rotation_deg: float
    nx: int
    ny: int
    origin_x: float
    origin_y: float
    n_missing: int
    max_offset: float


def _rotation(vectors: np.ndarray) -> float:
    """Dominant grid direction (radians, in (-pi/4, pi/4]) from neighbour vectors, 4-fold symmetric mean."""
    theta = np.arctan2(vectors[:, 1], vectors[:, 0])
    angle = float(np.angle(np.exp(4j * theta).mean()) / 4.0)
    return 0.0 if abs(angle) < 1e-9 else angle


def _spacing(component: np.ndarray, other: np.ndarray) -> float:
    """Typical step along one axis from neighbour vectors aligned with that axis."""
    c, o = np.abs(component), np.abs(other)
    aligned = c[(c > 0) & (o < 0.1 * c)]
    if aligned.size == 0:
        return float("nan")
    return float(np.median(aligned[aligned < 1.5 * aligned.min()]))


def _rotate(xy: np.ndarray, angle: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    return xy @ np.array([[c, -s], [s, c]]).T


def analyse_xyz_grid(points: pd.DataFrame, tolerance: float = 0.01) -> XYZGridInfo:
    """Test whether x, y points lie on a regular (possibly rotated) grid.

    Args:
        points: DataFrame with ``x`` and ``y`` columns.
        tolerance: largest allowed offset of a point from its grid node, as a fraction of the cell size.

    Returns:
        Grid geometry: spacing, rotation (degrees), node counts, origin and the largest offset.

    Raises:
        DataError: ``x`` or ``y`` is missing, or fewer than four distinct points have finite coordinates.
    """
    require_columns(points, ("x", "y"), "xyz points")
    xy_all = points[["x", "y"]].to_numpy(dtype=float)
    xy_all = xy_all[np.isfinite(xy_all).all(axis=1)]
    xy = np.unique(xy_all, axis=0)
    if len(xy) < 4:
        raise DataError(f"at least four distinct points are needed to analyse a grid, got {len(xy)}")
    p0 = xy[0]
    k = min(9, len(xy))
    _, idx = cKDTree(xy).query(xy, k=k)
    vectors = (xy[idx[:, 1:]] - xy[:, None, :]).reshape(-1, 2)
    angle = _rotation(xy[idx[:, 1]] - xy)
    local_vec = _rotate(vectors, -angle)
    dx, dy = _spacing(local_vec[:, 0], local_vec[:, 1]), _spacing(local_vec[:, 1], local_vec[:, 0])
    uv = _rotate(xy - p0, -angle)
    umin, vmin = uv.min(axis=0)
    i, j = (uv[:, 0] - umin) / dx, (uv[:, 1] - vmin) / dy
    offset = float(np.max(np.hypot(i - np.round(i), j - np.round(j)))) if np.isfinite(dx * dy) else float("inf")
    regular = offset <= tolerance
    nx = int(np.round(i).max()) + 1 if regular else 0
    ny = int(np.round(j).max()) + 1 if regular else 0
    origin = p0 + _rotate(np.array([[umin, vmin]]), angle)[0]
    return XYZGridInfo(
        n_points=len(xy_all), n_duplicates=len(xy_all) - len(xy), is_regular=bool(regular), dx=dx, dy=dy,
        rotation_deg=float(np.degrees(angle)), nx=nx, ny=ny, origin_x=float(origin[0]),
        origin_y=float(origin[1]), n_missing=max(nx * ny - len(xy), 0) if regular else 0, max_offset=offset)


def xyz_to_grid(points: pd.DataFrame, info: XYZGridInfo | None = None, nodata: float = -9999.0) -> Grid:
    """Convert unrotated, square-celled x, y, z grid points to a :class:`Grid` (missing nodes become ``NaN``).

    Args:
        points: DataFrame with ``x, y, z``.
        info: result of :func:`analyse_xyz_grid`; computed when ``None``.
        nodata: value stored as the grid's ``nodata``.

    Returns:
        The grid, with cell size equal to the point spacing.

    Raises:
        ValueError: the points are not a regular grid, the grid is rotated, or the cells are not square.
        DataError: ``info`` is not given and the points cannot be analysed (see :func:`analyse_xyz_grid`).
    """
    info = info or analyse_xyz_grid(points)
    if not info.is_regular:
        raise ValueError("points do not form a regular grid")
    if abs(info.rotation_deg) > 1e-6:
        raise ValueError(f"grid is rotated by {info.rotation_deg:.3f} deg; rotate it before gridding")
    if not np.isclose(info.dx, info.dy, rtol=1e-6):
        raise ValueError(f"cells are not square (dx={info.dx}, dy={info.dy})")
    values = np.full((info.ny, info.nx), np.nan)
    col = np.round((points.x.to_numpy() - info.origin_x) / info.dx).astype(int)
    row = info.ny - 1 - np.round((points.y.to_numpy() - info.origin_y) / info.dy).astype(int)
    values[row, col] = points.z.to_numpy(dtype=float)
    return Grid(values, info.origin_x - info.dx / 2, info.origin_y - info.dy / 2, info.dx, nodata)
