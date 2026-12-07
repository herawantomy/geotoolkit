# Conventions used across geotoolkit

All modules share these conventions. Where a module differs, its own page says so.

## Coordinates and CRS

* Coordinates are **projected, metric and right-handed**: `x` = easting, `y` = northing, `z` = elevation (up is
  positive). Geographic latitude/longitude is not supported; reproject first.
* geotoolkit **does not read, assign or transform a CRS**. Every table you combine must already share one CRS
  and one vertical datum; record that CRS in your configuration notes.
* Example data use a local grid (x 1 000-3 000 m, y 5 000-7 000 m) that does not correspond to a real place.

## Drillhole orientation

* **Azimuth**: degrees clockwise from grid north, 0-360.
* **Dip**: degrees from horizontal, **negative downwards** (-90 = vertical down). Inclination = 90 + dip.
* **Depth / from / to**: metres along the hole from the collar, increasing downhole.
* Desurvey uses the **minimum-curvature** method.

## Structural orientation (dsga)

* Planes: **dip direction / dip** (right-hand-rule strike = dip direction - 90).
* Lines: **trend / plunge**, plunge positive downwards.
* Pitch (rake): 0-180° measured in the plane from the strike direction.
* Stereonets: equal-area, lower hemisphere.

## Units

| Quantity | Default unit |
|---|---|
| Au, Ag | g/t (ppm) |
| Cu, Zn, Pb | % |
| Trace elements | ppm |
| Length, depth | m |
| Density | t/m³ |

Units are not converted automatically: thresholds, certified values and detection limits in a configuration
must be in the same units as the data.

## Below-detection values

Below-detection results are often stored as negative numbers (e.g. `-0.01` = "< 0.01"). `drillhole_qc` flags
them; `geochem` replaces them by a configurable fraction of the detection limit (default 0.5). Convert text codes
such as `"<0.01"` before loading.

## Severity of findings

`error` = the data is wrong and must be fixed before use; `warning` = needs a geologist's review;
`info` = noted, no action required. No check changes data silently.

## Scope

Outputs support, and never replace, the judgement of a Competent / Qualified Person under the reporting code
that applies (JORC, NI 43-101, SAMREC, PERC, S-K 1300 or equivalent).
