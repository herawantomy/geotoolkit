# `geotoolkit.figure_style`

One consistent figure style for charts and maps: matplotlib style, axis labels with units, map furniture and saving.

Usage, configuration and limits are described in the [figure_style guide](../figure_style.md). The functions and classes
below are the public API: the names in `geotoolkit.figure_style.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
from geotoolkit.figure_style import axis_label, nice_scale_length

axis_label("Au")                               # 'Au (g/t)'      unit from UNITS
axis_label("Depth", "m")                       # 'Depth (m)'
nice_scale_length(2350.0)                      # 200.0          round scale-bar length for a 2 350 m map
```

## Reference

::: geotoolkit.figure_style
