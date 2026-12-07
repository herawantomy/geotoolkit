# `geotoolkit.viewer3d`

One configuration-driven 3D viewer written to a standalone HTML file. Needs the `viewer` extra (plotly).

Usage, configuration and limits are described in the [viewer3d guide](../viewer3d.md). The functions and classes
below are the public API: the names in `geotoolkit.viewer3d.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
import pandas as pd
from geotoolkit.datasets import make_dataset
from geotoolkit.viewer3d import build_viewer, default_color_range, write_html

default_color_range(pd.Series(list(range(100)) + [1000]))
# (2.0, 98.0)                                  P2-P98, so one outlier does not wash out the scale

ds = make_dataset()
fig = build_viewer(ds.collar, ds.survey, ds.assay, "Au", title="Synthetic")
write_html(fig, "viewer.html")                 # -> viewer.html, opens in any browser
```

## Reference

::: geotoolkit.viewer3d
