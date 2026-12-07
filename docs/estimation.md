# estimation - estimation support and validation

Prepares drillhole data for a resource estimate and checks the result. It is **not** a full estimator: the
inverse-distance model is a transparent baseline for testing data, compositing and validation plots. Status:
**beta**.

> Outputs support, but do not replace, the judgement of a Competent Person (JORC) or Qualified Person
> (NI 43-101). Domain design, top-cut choice, variogram interpretation and classification remain
> geological decisions that the person signing the estimate must make and document.

## Steps

| Step | Function | What it does |
|---|---|---|
| prepare | `prepare_inputs` | drops duplicate/unlocated collars, bad survey stations, inverted and overlapping intervals; clips intervals to max depth; negative grades -> missing. Every decision is returned as an `Issue`. |
| domain | `assign_domain` | copies a lithology/domain code onto sample intervals by midpoint |
| composite | `composite` | length-weighted fixed-length composites; restart at every domain change; residual rule `merge` / `drop` / `keep` with a minimum length |
| desurvey | `desurvey_intervals`, `desurvey_depths` | minimum-curvature x, y, z of interval midpoints or any depth |
| top-cut | `topcut_table`, `choose_cap`, `log_probability_data` | CV and metal removed for candidate caps; cap at a percentile or at a metal-loss limit |
| variogram | `experimental_variogram`, `fit_spherical` | omnidirectional or directional (cone + bandwidth) semivariogram; weighted least-squares spherical fit |
| baseline model | `BlockGrid`, `idw_estimate` | regular block grid; IDW with an axis-aligned search ellipsoid |
| validation | `global_mean_comparison`, `swath_tables`, `grade_tonnage` | block mean vs naive and cell-declustered composite means; swaths by easting, northing, elevation; grade-tonnage table |

Figures (`geotoolkit.estimation.plots`): log-probability, variogram with model, swath plots, grade-tonnage.
They use `matplotlib.figure.Figure` directly, so no window is opened and any backend works.

## Quick start

```bash
pip install -e .
geotoolkit estimation examples/estimation/config.yaml --out estimation_report
```

On the synthetic dataset this keeps 13 of 15 holes (one collar without elevation and one outside the bounds
are excluded), makes 412 composites of 5 m, caps Au at the 99th percentile and estimates about 15 000 blocks.
`estimation_report/` holds `prepare_issues.csv`, `composites.csv`, `topcut.csv`, `variogram.csv`,
`blocks.csv`, `global_mean.csv`, `swaths.csv`, `grade_tonnage.csv`, four PNG figures and `summary.yaml`
(metal before and after compositing, cap, variogram model, global means).

From Python:

```python
from geotoolkit.datasets import BOUNDS, make_dataset
from geotoolkit.estimation import (BlockGrid, composite, desurvey_intervals, idw_estimate, prepare_inputs,
                                   swath_tables, topcut_table)

ds = make_dataset()
p = prepare_inputs(ds.collar, ds.survey, ds.assay, ["Au"], bounds=BOUNDS)   # bounds drop the far-off collar
comp = desurvey_intervals(composite(p.assay, ["Au"], length=5.0), p.collar, p.survey)
topcut_table(comp.Au, comp.length)
grid = BlockGrid.from_points(comp.x, comp.y, comp.z, (25, 25, 10), padding=25)
blocks = idw_estimate(comp, grid.centres(), "Au", search=(150, 150, 30))
swath_tables(comp, blocks, "Au", {"x": 200, "y": 250, "z": 20})
```

## Conventions

* Azimuth in degrees from grid north, dip negative downwards; x east, y north, z elevation.
* Without a survey station at the collar, the shallowest station's orientation is used from the collar down;
  below the deepest station the hole is extended straight. A hole with no survey uses the collar
  `azimuth`/`dip` columns, or is vertical.
* Composite grades are weighted by the length that carries a grade; `<grade>_length` holds that length, so
  `metal_content` is conserved exactly with the `merge` residual rule.
* The top-cut metal-loss rule picks the lowest observed grade whose cap removes no more than the limit.

## Tests that guard the maths

* straight vertical and inclined holes match trigonometry; a curved hole lies on the analytic circular arc;
* composites conserve metal and sampled length for several composite lengths and never cross a domain contact;
* top-cut metal removed matches hand calculation, weighted and unweighted;
* a spherical model fitted to a simulated Gaussian field recovers the planted range within 25 %;
* swath means of the IDW model correlate with composite means (r > 0.9 by elevation) and peak in the same slice.

## Errors

Cleaning decisions are issues (see `prepare_inputs`). Inputs that cannot be cleaned raise
`geotoolkit.common.DataError` (a `ValueError` subclass):

| Bad input | Result |
|---|---|
| missing column (collar `x, y, z`, survey `depth, azimuth, dip`, interval `from, to`, grade) | `DataError` naming the table and columns |
| grade, depth or coordinates stored as text (`"<0.01"`) | `DataError` naming the column and example values; convert to `-0.01` first |
| duplicate collar hole IDs | first row kept, issue `prepare_collar_duplicate_dropped` |
| zero-length interval (`from == to`) | dropped by `prepare_inputs` (issue `prepare_interval_dropped`); `composite` raises `DataError` |
| overlapping intervals passed straight to `composite` | `DataError` |
| empty interval table | `composite` returns an empty table |
| single hole or single interval | runs; the variogram model is `None` when it cannot be fitted |
| no composite with coordinates (assay hole IDs not in the collar) | `DataError` from `run_workflow` |
| constant grades (zero variance) | `fit_spherical` raises `DataError`; the workflow stores no model |
| no values for a top-cut percentile or cap | `DataError`; all-zero grades give a cap equal to the data |
| block size, search radius, cell size or swath width not positive | `DataError` |

## Limits

* IDW only, axis-aligned search, no domain boundaries on blocks (the example estimate is unconstrained) - use
  it as a baseline, not as a reportable estimate.
* Single-structure spherical model; no nested structures, no automatic direction search.
* Cell declustering with one cell size; test several sizes before relying on the declustered mean.
* Grade-tonnage curves from an IDW model are too smooth (no change-of-support correction).
