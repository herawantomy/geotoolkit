# mining_io - open interchange formats for mining software

Reads, writes, detects and quality-checks the plain-text formats that geology, GIS and mine-planning packages
exchange. Pure Python (numpy, pandas, scipy); no CAD or GIS library. Status: **beta**.

The scope is deliberately honest: only open, documented text formats are parsed. Proprietary binary formats
are recognised by their public signature where one exists and reported as `detected-not-parsed`; they are
never guessed at.

## Support matrix

This table is the definitive scope of the module; anything not listed as read or write is not supported.
Status words are those returned by `detect_format` (`supported`, `detected-not-parsed`, `unknown`). Every row
is covered by a test in `tests/test_mining_io.py` or `tests/test_end_to_end.py` (CLI `mining-io detect`).

| Format | Typical extension | Read | Write | Round-trip tested | Detected only | Notes |
|---|---|---|---|---|---|---|
| ESRI ASCII grid | `.asc` | yes | yes | yes - write then read gives identical values and header | no | corner or centre registration; square cells only (`cellsize`, or equal `dx`/`dy`); `NODATA_value` -> NaN |
| XYZ points / grid | `.xyz`, `.csv`, `.txt` | yes | yes (cell centres of a grid) | yes - grid -> XYZ -> grid | no | space, tab, comma or semicolon; `#` comments and one header line skipped; first three numbers per row used; regular / rotated / irregular analysis, gridding of unrotated square grids only |
| ASCII DXF `LINE` | `.dxf` | yes (two-vertex polyline) | no | no (read tested on a hand-written file) | no | |
| ASCII DXF `LWPOLYLINE` | `.dxf` | yes | yes (planar polylines) | yes | no | elevation from group 38; closed flag kept |
| ASCII DXF `POLYLINE` (2D / 3D) | `.dxf` | yes | yes (3D polylines, flag 8) | yes | no | 2D polylines take z from the entity header (group 30) |
| ASCII DXF `POLYLINE` polyface mesh (flag 64) | `.dxf` | yes (triangles) | no | no (read tested on a hand-written file) | no | faces with 3 or 4 vertex indices; quads split into two triangles |
| ASCII DXF `3DFACE` | `.dxf` | yes | yes (one face per triangle) | yes | no | a fourth corner different from the third gives a second triangle; all faces merged into one surface with shared vertices |
| ASCII DXF, any other entity | `.dxf` | skipped, counted in `DxfContent.skipped` | no | - | no | `ARC`, `CIRCLE`, `SPLINE`, `TEXT`, `INSERT`/blocks, `HATCH`, `MESH`, `3DSOLID` ... are not interpreted; only the `ENTITIES` section is read |
| GOCAD TSurf | `.ts` | yes | yes | yes | no | `VRTX`/`PVRTX`, `ATOM`/`PATOM`, `TRGL`, `ZPOSITIVE Depth`, several objects per file; property values, `BSTONE`/`BORDER` and coordinate-system blocks not kept |
| Wavefront OBJ | `.obj` | yes (faces as triangles) | yes (faces + `l` polylines) | yes - vertex / triangle counts | no | polygons fan-triangulated; negative indices accepted; `l` records written but not read back; materials, normals and texture coordinates ignored |
| Binary DXF | `.dxf` | **Not supported** (`read_dxf` raises `ValueError`) | no | - | yes (`AutoCAD Binary DXF` sentinel) | export as ASCII DXF |
| DWG | `.dwg` | **Not supported** | no | - | yes (`AC10..` signature) | closed binary format; export as ASCII DXF |
| ESRI shapefile | `.shp` | **Not supported** | no | - | yes (magic number 9994) | use a GIS library |
| TIFF / GeoTIFF | `.tif`, `.tiff` | **Not supported** | no | - | yes (classic TIFF byte-order header) | use a raster library; BigTIFF is reported as `unknown` |
| Surfer grid (ASCII DSAA, binary DSBB / DSRB) | `.grd` | **Not supported** | no | - | yes | convert to ESRI ASCII grid |
| ASCII STL | `.stl` | **Not supported** | no | - | yes (`solid` ... `facet`) | binary STL has no signature and is normally reported as `unknown`; convert to OBJ |
| Other GOCAD objects (PLine, VSet, Voxet, SGrid ...) | `.pl`, `.vs`, `.vo`, `.sg` | **Not supported** | no | - | yes (`GOCAD <type>` header) | skipped when mixed with TSurf objects in one file |
| PDF, ZIP, SQLite, HDF5 containers | various | **Not supported** | no | - | yes | reported so they are not mistaken for data |
| Proprietary binary block-model / grid / project formats of mining software packages | various | **Not supported** | no | - | no - reported as `unknown` (binary) | no public specification; export to an open format (CSV block model, ASCII grid, DXF, OBJ) first |
| Anything else | | **Not supported** | no | - | no - `unknown` | random bytes, unrecognised text, empty files |

Round-trip tests check geometry and counts within the package (write with geotoolkit, read with geotoolkit);
compatibility with third-party readers is not tested in CI. Text files are written as UTF-8 with the
platform's line endings (CRLF on Windows, LF elsewhere); all readers accept both.

## Quick start

```bash
pip install -e .
python examples/mining_io/run_example.py out/mining_io      # samples, detection, QC, OBJ conversion
```

From Python:

```python
from geotoolkit.mining_io import detect_format, read_ascii_grid, read_tsurf, check_grid, check_surface

detect_format("terrain.dxf")          # FormatInfo(format='ascii_dxf', status='supported', ...)
grid = read_ascii_grid("dem.asc")      # Grid: values (row 0 = north, NaN = null), xll, yll, cellsize
check_grid(grid)                       # [Issue('grid_nulls', ...), Issue('grid_extent', ...)]
(lens,) = read_tsurf("lens.ts")
check_surface(lens, expect_closed=True)
```

XYZ grids:

```python
from geotoolkit.mining_io import read_xyz, analyse_xyz_grid, xyz_to_grid
pts = read_xyz("dem_rotated.xyz")
info = analyse_xyz_grid(pts)           # is_regular, dx, dy, rotation_deg, nx, ny, n_missing, max_offset
grid = xyz_to_grid(pts)                # only for unrotated, square-celled grids
```

## Quality checks

All checks return `geotoolkit.common.Issue` records (`table` = `grid`, `xyz`, `surface` or `file`; the object
name is in `details["object"]`).

| Object | Check | Severity |
|---|---|---|
| grid | cell size not positive | error |
| grid | every cell null | error |
| grid | null cells: count, fraction, first positions | info, warning above `max_null_fraction` |
| grid | extent and z range | info |
| xyz | duplicate x, y positions | error |
| xyz | null z | warning |
| xyz | points not on a regular grid (offset above tolerance) | warning |
| xyz | non-square cells, rotation, missing nodes | info / warning |
| surface | non-finite vertices, indices out of range | error |
| surface | degenerate triangles (repeated vertex or zero area) | error |
| surface | duplicate triangles, non-manifold edges | warning |
| surface | unused vertices | info |
| surface | open or closed (boundary edge count); open with `expect_closed=True` | info / error |
| file | format `detected-not-parsed` / `unknown` | warning / error |

## Synthetic samples

`geotoolkit.mining_io.synthetic.write_samples(folder)` writes a tiny set of files with planted defects: an ASCII
grid with 5 null cells, a 30-degree rotated XYZ grid with 2 missing nodes, a closed TSurf solid, a DXF with
contours, a 3D polyline and a terrain triangulation containing one degenerate face, an OBJ, and three
signature stubs (binary DXF, DWG, random bytes). No real data is shipped.

## Command line

`mining_io/cli.py` provides `register_cli(subparsers)`; once registered in `geotoolkit.cli`:

```bash
geotoolkit mining-io samples --out samples
geotoolkit mining-io detect samples/*
geotoolkit mining-io qc samples/dem.asc samples/terrain.dxf --out qc.csv --fail-on-error
geotoolkit mining-io to-obj samples/lens.ts lens.obj
```

## Errors

Readers raise `geotoolkit.common.DataError` (a `ValueError` subclass) with the file name and, where it applies,
the line number; quality checks return issues.

| Bad input | Result |
|---|---|
| ASCII grid without `ncols`/`nrows`/corner, a non-numeric value, cell size <= 0, wrong value count | `DataError` |
| OBJ vertex without three numbers, face with < 3 corners or an index to a missing vertex | `DataError` with the line number |
| TSurf `VRTX`/`ATOM`/`TRGL` with missing or non-numeric fields, `ATOM` to an undefined vertex | `DataError` with the line number |
| DXF binary, non-integer group code, non-numeric coordinate | `DataError` |
| `check_file` on a supported file that cannot be parsed | issue `file_unreadable`, severity error |
| grid with no cells | issue `grid_empty`, severity error |
| fewer than 4 distinct XYZ points | issue `xyz_too_few_points` (`analyse_xyz_grid` raises `DataError`) |
| XYZ table without `x`, `y`, `z` columns | `DataError` |

## Limits

* No coordinate reference systems: coordinates are read and written as numbers.
* DXF: ASCII only; blocks, inserts, splines, arcs, text and extrusion directions are not interpreted; 2D
  `LWPOLYLINE` and `POLYLINE` take their elevation from the entity header.
* TSurf: properties (`PVRTX` values, `PROPERTIES`) and borders/bstones are not kept.
* XYZ rotation is reported modulo 90 degrees, and gridding is only done for unrotated grids.
* Format detection reads the first 8 kB; a text file of three numeric columns is classed as XYZ.
