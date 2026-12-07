# `geotoolkit.geochem`

Surface geochemistry: below-detection handling, log-ratio transforms, anomaly thresholds and maps, PCA and clustering.

Usage, configuration and limits are described in the [geochem guide](../geochem.md). The functions and classes
below are the public API: the names in `geotoolkit.geochem.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
import pandas as pd
from geotoolkit.geochem import clr, percentile_thresholds, replace_below_detection

df = pd.DataFrame({"Au": [-5.0, 12.0, 40.0], "As": [3.0, 8.0, 25.0], "Cu": [20.0, 35.0, 18.0]})
df = replace_below_detection(df, ["Au"])       # -5 is read as "< 5" and becomes 0.5 x 5
df.Au.tolist()                                 # [2.5, 12.0, 40.0]
clr(df, ["Au", "As", "Cu"]).round(3)           # each row sums to zero
#       Au     As     Cu
# 0 -0.754 -0.572  1.326
# 1 -0.222 -0.627  0.849
# 2  0.423 -0.047 -0.376
percentile_thresholds(range(1, 11), element="Au", unit="ppb").values
# (7.75, 9.1, 9.55, 9.82)                      P75, P90, P95, P98
```

## Reference

::: geotoolkit.geochem
