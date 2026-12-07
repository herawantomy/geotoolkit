# mining_io - open interchange formats for mining software

Reads, writes, detects and quality-checks the plain-text formats that geology, GIS and mine-planning packages
exchange. Pure Python (numpy, pandas, scipy); no CAD or GIS library. Status: **beta**.

The scope is deliberately honest: only open, documented text formats are parsed. Proprietary binary formats
are recognised by their public signature where one exists and reported as `detected-not-parsed`; they are
never guessed at.

## Support matrix

| Format | Typical extension | Read | Write | Tested | Notes |
|---|---|---|---|---|---|
| ESRI ASCII grid | `.asc` | yes | yes | round trip identical; centre registration; bad value count | square cells only (`cellsize`, or equal `dx`/`dy`) |
| XYZ point grid | `.xyz`, `.csv`, `.txt` | yes | yes (from a grid) | regular / rotated / irregular detection, gridding round trip | space, tab, comma or semicolon; one header line allowed |
| ASCII DXF - `LINE`, `LWPOLYLINE`, `POLYLINE` (2D/3D) | `.dxf` | yes | yes | synthetic file, hand-written polyface file, write/read round trip | `ENTITIES` section only; other entities counted in `skipped` |
| ASCII DXF - `3DFACE`, polyface mesh | `.dxf` | yes | yes (`3DFACE`) | as above | faces merged into one surface with shared vertices |
| GOCAD TSurf | `.ts` | yes | yes | synthetic solid, `ATOM`, `PVRTX`, `ZPOSITIVE Depth`, multiple objects | other GOCAD objects in the file are skipped |
| Wavefront OBJ | `.obj` | yes (triangles) | yes (faces + polylines) | vertex / face counts round trip, quad fan triangulation | materials, normals and texture coordinates ignored |
| Binary DXF | `.dxf` | detected only | no | signature stub | |
| DWG | `.dwg` | detected only | no | signature stub | closed format |
| Other GOCAD objects (PLine, VSet ...) | `.pl`, `.vs` | detected only | no | yes | |
| Surfer ASCII / binary grid, ASCII STL, shapefile, TIFF, PDF, ZIP, SQLite, HDF5 | various | detected only | no | Surfer ASCII and STL tested | use a dedicated library |
| anything else | | `unknown` | no | random bytes, plain text, empty file | |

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

## Limits

* No coordinate reference systems: coordinates are read and written as numbers.
* DXF: ASCII only; blocks, inserts, splines, arcs, text and extrusion directions are not interpreted; 2D
  `LWPOLYLINE` and `POLYLINE` take their elevation from the entity header.
* TSurf: properties (`PVRTX` values, `PROPERTIES`) and borders/bstones are not kept.
* XYZ rotation is reported modulo 90 degrees, and gridding is only done for unrotated grids.
* Format detection reads the first 8 kB; a text file of three numeric columns is classed as XYZ.
