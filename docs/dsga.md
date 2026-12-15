# dsga - deposit-scale structural-grade analysis

Reads the structural control of a deposit from the 3D pattern of its drill grade: the orientation of the ore
shoots (trend / plunge), the plane they lie in (dip direction / dip), their shape (rod or sheet) and how these
compare with measured structures. Status: **beta**. This is the author's own workflow.

## Why

Ore shoots are almost never random within a mineralised structure. They follow a fold hinge, the intersection
of two planes, a dilational bend, a favourable bed or a stretching direction. Field and core measurements show
the structures; the drill grade shows which of them carried the metal. DSGA measures the geometry of high grade
objectively, puts it on the same stereonet as the structural data and answers: *which structure is the ore
parallel to?* The answer is a plunge to drill along, a direction to extend the resource, and a test of the
structural model.

## Method

| Step | Function | What it does |
|---|---|---|
| 1. high grade | `select_high_grade` | composites at or above a grade percentile (default P90) form a 3D point cloud |
| 2. declustering | `decluster_weights` | 3D cell declustering: each occupied cell carries the same total weight, averaged over several shifted grid origins, so infill drilling does not dominate the shape |
| 3. principal axes | `weighted_pca` | eigen-decomposition of the weighted 3x3 covariance matrix of the coordinates: eigenvectors `a >= b >= c` |
| 4. orientation | `ShapeResult` | `a` = shoot axis (trend / plunge); `c` = pole of the best-fit grade plane (dip direction / dip); pitch of `a` in that plane |
| 5. shape | `flinn_k`, `shape_class` | axis lengths ~ sqrt(eigenvalue); Flinn `k = (a/b - 1) / (b/c - 1)`: `k > 1` prolate (rod, pipe, shoot), `k < 1` oblate (lens, sheet) |
| 6. uncertainty | `bootstrap_orientation` | resamples the high-grade points: 95 % confidence cones of the shoot axis and the pole, and a k-value interval |
| 7. structure test | `compare_with_structures` | angles between the grade plane / shoot axis and each measured plane or line, plus the shoot pitch in each plane |
| 8. figures | `plot_stereonet`, `plot_projections` | equal-area lower-hemisphere stereonet; plan view and a face-on long section projected onto the grade plane |

Reading the result:

* **Grade plane parallel to a structure** (angle near 0) and `k < 1`: a mineralised sheet in that structure
  (vein, shear, favourable bed).
* **Shoot axis parallel to a line** (fold axis, intersection lineation, stretching lineation) and `k > 1`: the
  shoot is controlled by that line - drill down this plunge.
* **Shoot axis in a plane but not parallel to its dip or strike**: read the pitch; compare it with the
  intersection of that plane with a second structure.
* A wide bootstrap cone means the drilling does not constrain that axis; collect more data before using it.
* Run `weighted_pca` on **all** composites too (and compare `raw` with `declustered` in `summary.csv`): if all samples
  give the same axes as high grade, the shape may be the drill pattern, not the ore.

Conventions: coordinates are `(east, north, up)`; lines are `(trend, plunge)`, planes `(dip_direction, dip)`,
written in tables as `plunge -> trend` and `dip -> dip direction`.

## Quick start

```bash
pip install -e .
geotoolkit dsga examples/dsga/config.yaml --out dsga_report
```

The example (`geotoolkit dsga-example` writes it again) is a synthetic tabular ore shoot on a local grid: an
ellipsoid with semi-axes 200 x 50 x 20 m in a host plane dipping **60 towards 135**, with its long axis
plunging **30** in that plane (trend 064.5, between strike and dip direction). Straight holes dipping 60 towards
315 on a 25 m collar pattern are sampled as 2 m composites; infill holes at 12.5 m over the up-plunge third
cluster the data, and 0.5 % of the background composites carry isolated high grades.

Expected output:

```text
shoot axis     30.5 -> 065.3
grade plane    60.4 -> 135.7   pitch 36
Flinn k       2.06 (prolate)
```

The structure comparison then shows the shoot lying in the bedding (0.7 degrees) and parallel to the fold axis
(0.6 degrees), while the cleavage, the late fault and the stretching lineation do not fit. The tests check the
recovery within 3 degrees for this geometry, for an oblate lens and for a second orientation, and that
declustering reduces the centroid shift caused by the infill (by about 40 % here).

Files: `summary.csv` (declustered and raw rows: axes, plane, pitch, semi-axes, ratios, Flinn k, shape,
bootstrap cones), `structure_comparison.csv`, `high_grade_points.csv` (with weights), `stereonet.png`,
`projections.png`.

## Use it on your own data

Desurvey and composite the drillholes first (equal-length composites inside the mineralised domain), then
export one row per composite with its mid-point coordinates and grade:

```yaml
composites: my_composites.csv
columns: {x: MID_X, y: MID_Y, z: MID_Z}
grade_column: AU_GPT
grade_unit: g/t
high_grade_percentile: 90
decluster_cell: [25, 25, 10]      # about the drill spacing; anisotropic cells are allowed
structures:
  planes: {S0: [135, 60], S1: [160, 80]}     # [dip_direction, dip]
  lines: {F1: [65, 30], L1: [150, 55]}       # [trend, plunge]
```

From Python:

```python
from geotoolkit.dsga import DSGASettings, run_dsga

res = run_dsga(composites, DSGASettings(percentile=90, decluster_cell=25, planes={"S0": (135, 60)}))
res.shape.long_axis, res.shape.plane, res.shape.flinn_k, res.shape.shape
res.comparison
res.write("dsga_report")
```

### Mapped faults from satellite interpretation

[GeoSensing](https://github.com/herawantomy/geosensing) (structural interpretation of satellite imagery) writes
the mapped fault sets of an area as planes in this format (`05_synthesis/dsga_structures.yaml`). Name that file
in the config and its planes are added to your own measurements; a name you also give under `structures` keeps
your value:

```yaml
structures_file: ../geosensing/output/05_synthesis/dsga_structures.yaml
structures:
  planes: {S0: [135, 60]}
```

DSGA then tells you which mapped fault set, if any, the ore shoots follow - a direct test of a remote-sensing
structural model against the drilling. A map trace gives the strike only: set the fault dips in GeoSensing
(`settings: synthesis: fault_dips`) before reading the plane angles; the shoot-axis angle to a vertical set is
still meaningful.

Run one domain (one lode or one deposit) at a time; mixing shoots of different orientation gives an average
that fits none of them.

## Errors

DSGA raises `geotoolkit.common.DataError` (a `ValueError` subclass) when the shape cannot be measured:

| Bad input | Result |
|---|---|
| missing `x`, `y`, `z` or grade column; empty table | `DataError` naming the columns |
| grade or coordinates stored as text (`"<0.01"`) | `DataError` naming the column and example values |
| no row with all of `x`, `y`, `z` and a grade | `DataError` |
| fewer than 4 composites at or above the grade percentile | `DataError` suggesting a lower `high_grade_percentile` |
| all high-grade points at one position, or all on one line | `DataError`: the covariance is singular and the plane has no orientation |
| NaN / infinite coordinates or weights | `DataError` |
| all points in one plane (rank-2 covariance) | valid: a perfect sheet, Flinn k = 0 (`oblate`) |
| a bootstrap resample that happens to be degenerate | skipped; the cones use the remaining resamples |

## Limits

* One ellipsoid per run: a deposit with several shoots needs to be split (by domain, or by clustering the
  high-grade points) before the analysis.
* The result is only as good as the drilling. Holes drilled parallel to the ore, a pattern elongated in one
  direction, or too few intersections can imprint the drill geometry on the axes; compare with the `raw` row,
  the bootstrap cones and the all-composite PCA.
* Cell declustering upweights isolated points (including isolated high-grade samples); use a cell close to the
  nominal drill spacing and check how much the result changes with the cell size.
* The percentile is a choice. Repeat at two or three thresholds: a stable axis is a real control.
* Composites must be desurveyed points; the module does not desurvey holes.

References: Flinn (1962) *On folding during three-dimensional progressive deformation*, Q. J. Geol. Soc. 118;
Deutsch and Journel (1998) *GSLIB* (cell declustering); Cowan (2014) on reading plunge from grade data in
three-dimensional projections.
