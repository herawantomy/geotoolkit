# `geotoolkit.drillhole_qc`

Drillhole database validation: collar, survey, interval and grade checks that return findings with a severity.

Usage, configuration and limits are described in the [drillhole_qc guide](../drillhole_qc.md). The functions and classes
below are the public API: the names in `geotoolkit.drillhole_qc.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
from geotoolkit.datasets import BOUNDS, make_dataset
from geotoolkit.drillhole_qc import validate_tables

ds = make_dataset()
result = validate_tables(ds.collar, ds.survey, {"assay": ds.assay}, bounds=BOUNDS, elements=("Au",))
result.count("error"), result.count("warning")
# (10, 2)
result.summary.head(3)
#   severity                 check  count
#      error      collar_duplicate      1
#      error  collar_missing_value      1
#      error collar_outside_bounds      1
```

## Reference

::: geotoolkit.drillhole_qc
