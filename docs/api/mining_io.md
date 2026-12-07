# `geotoolkit.mining_io`

Mining-software interchange through open text formats: ESRI ASCII grids, XYZ, ASCII DXF, GOCAD TSurf and OBJ, with format detection and QC.

Usage, configuration and limits are described in the [mining_io guide](../mining_io.md). The functions and classes
below are the public API: the names in `geotoolkit.mining_io.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
import numpy as np
from geotoolkit.mining_io import Grid, check_grid, detect_format, write_ascii_grid

grid = Grid(values=np.array([[1.0, 2.0], [np.nan, 4.0]]), xll=1000.0, yll=2000.0, cellsize=10.0)
path = write_ascii_grid(grid, "tiny.asc")
# tiny.asc:
#   ncols 2 / nrows 2 / xllcorner 1000 / yllcorner 2000 / cellsize 10 / NODATA_value -9999
#   1 2
#   -9999 4
detect_format(path)
# FormatInfo(path=..., format='esri_ascii_grid', status='supported', reason='ESRI ASCII grid header (ncols ...)')
[(i.check, i.severity, i.message) for i in check_grid(grid)]
# [('grid_nulls', 'warning', '1 null cells (25.0%)'), ('grid_extent', 'info', '2 x 2 cells of 10')]
```

## Reference

::: geotoolkit.mining_io
