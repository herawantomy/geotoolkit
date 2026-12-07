# `geotoolkit.dsga`

Deposit-scale structural-grade analysis: ore-shoot orientation and shape from drill grade, and orientation geometry helpers.

Usage, configuration and limits are described in the [dsga guide](../dsga.md). The functions and classes
below are the public API: the names in `geotoolkit.dsga.__all__` (see [Versioning and stability](../stability.md)).

## Example

```python
from geotoolkit.dsga import angle_between_planes, flinn_k, plane_to_pole

plane_to_pole(135, 60)                         # (315.0, 30.0)  pole of a plane dipping 60 towards 135
angle_between_planes((135, 60), (160, 80))     # 30.7  degrees
flinn_k([16.0, 4.0, 1.0])                      # 1.0   eigenvalues of the grade covariance
```

## Reference

::: geotoolkit.dsga
