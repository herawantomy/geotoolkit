# `geotoolkit.estimation`

Estimation support and validation: desurvey, compositing, top-cut, variography, an IDW baseline and block-model checks.

Usage, configuration and limits are described in the [estimation guide](../estimation.md). The functions and classes
below are the public API: the names in `geotoolkit.estimation.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
import numpy as np
import pandas as pd
from geotoolkit.estimation import composite, spherical, weighted_stats

intervals = pd.DataFrame({"hole_id": ["H1"] * 4, "from": [0, 2, 4, 6], "to": [2, 4, 6, 10],
                          "Au": [1.0, 3.0, 0.5, 0.2]})
composite(intervals, ["Au"], length=5.0)
# hole_id  from    to  length  sampled_length    Au  Au_length
#      H1   0.0   5.0     5.0             5.0  1.70        5.0
#      H1   5.0  10.0     5.0             5.0  0.26        5.0
spherical(np.array([0.0, 50.0, 100.0, 200.0]), nugget=0.1, psill=0.9, range_=100.0)
# array([0.     , 0.71875, 1.     , 1.     ])
weighted_stats([1.0, 2.0, 3.0], [1, 1, 2])
# {'n': 3, 'mean': 2.25, 'sd': 0.829, 'cv': 0.369}
```

## Reference

::: geotoolkit.estimation
