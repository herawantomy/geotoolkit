# drillhole_qc - drillhole database validation

Checks a drillhole database before it is used for interpretation or estimation. Status: **stable**.

## What it checks

| Table | Check | Severity |
|---|---|---|
| collar | duplicate hole IDs | error |
| collar | missing x, y, z or max depth | error |
| collar | collar outside the project bounding box | error |
| collar | collar elevation vs topography (needs a DTM value per hole) | warning |
| survey | azimuth outside 0-360, dip outside -90..90 | error |
| survey | station deeper than the hole | error |
| survey | dogleg severity above a limit (deg / 30 m) | warning |
| intervals | `from >= to`, overlapping intervals | error |
| intervals | gaps between intervals | info |
| intervals | interval deeper than the hole | error |
| all child tables | hole IDs with no collar (orphans) | error |
| assay | negative grades (unconverted below-detection codes) | error |
| assay | grades above a plausible upper limit | warning |

## Quick start

```bash
pip install -e .
geotoolkit example-data --out examples/data          # synthetic programme with 10 planted errors
geotoolkit drillhole-qc examples/drillhole_qc/config.yaml --out qc_report
```

Expected output: 10 errors (one per planted error, see `geotoolkit/datasets/synthetic.py`), written to
`qc_report/issues.csv` and `qc_report/summary.csv`.

## Use it on your own data

Copy `examples/drillhole_qc/config.yaml`, point `tables` to your CSV exports and map your column names:

```yaml
columns:
  collar: {hole_id: HOLEID, x: EAST, y: NORTH, z: RL, max_depth: DEPTH}
  assay:  {hole_id: HOLEID, from: FROM_M, to: TO_M}
```

From Python:

```python
from geotoolkit.drillhole_qc import validate_tables
result = validate_tables(collar, survey, {"assay": assay}, bounds=..., elements=("Au", "Cu"))
result.summary
```

## Limits

* Checks are mechanical: a flagged value needs a geologist's review before it is changed in the database.
* Dogleg severity uses the minimum-curvature angle between consecutive stations; it does not desurvey holes.
