# `geotoolkit.qaqc`

Assay QA/QC: certified reference materials, blanks, field duplicates, batch pass/fail and control charts.

Usage, configuration and limits are described in the [qaqc guide](../qaqc.md). The functions and classes
below are the public API: the names in `geotoolkit.qaqc.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
import pandas as pd
from geotoolkit.qaqc import classify_z, hard, relative_difference

relative_difference([1.0, 2.0], [1.2, 1.0])   # array([18.18, 66.67])  percent of the pair mean
hard([1.0, 2.0], [1.2, 1.0])                  # array([ 9.09, 33.33])  half absolute relative difference
classify_z(pd.Series([0.5, -2.4, 3.6])).tolist()
# ['pass', 'warning', 'fail']                  defaults: warning at 2 SD, fail at 3 SD
```

## Reference

::: geotoolkit.qaqc
