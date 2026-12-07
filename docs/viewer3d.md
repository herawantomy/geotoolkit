# viewer3d - one configuration-driven 3D viewer

Builds a single standalone HTML file showing drillholes, grades, collars, a block model and a surface.
One generic viewer driven by a YAML file replaces per-project viewer scripts. Status: **beta**.

* No server, no database, no network: plotly.js is embedded in the HTML, so the file opens offline and can be
  e-mailed or archived with a report.
* Layers are separate legend entries - click to hide or show, double-click to isolate.
* Hover shows hole ID, interval and grade, or the block grade.

Needs the optional extra: `pip install 'geotoolkit[viewer]'` (plotly). Plotly is imported only when a viewer
is built; without it a clear `ImportError` explains how to install it.

## Layers

| Legend name | Source | Notes |
|---|---|---|
| `Drillhole traces` | collar + survey | grey minimum-curvature path, collar to end of hole |
| `Intervals (<field>)` | any interval table | one colour per interval, shared colour scale |
| `Collars` | collar | markers with hole ID labels (`collar_labels: false` to hide) |
| `Blocks (<field> >= <cut-off>)` | block CSV (`x, y, z` centres + field) | `style: points` or `cubes` (cubes need `block_size`, max 20 000 blocks) |
| `Surface` | regular `x, y, z` grid CSV | e.g. topography or a modelled contact |

Intervals and blocks share one colour axis (`colorscale`, `color_range`); without `color_range` the 2nd-98th
percentile range is used so a few extreme grades do not wash out the scale.

## Quick start

```bash
pip install -e '.[viewer]'
geotoolkit viewer3d examples/viewer3d/config.yaml          # -> examples/viewer3d/output/synthetic_viewer.html
```

`examples/viewer3d/data/` holds the example block model (the IDW baseline of the estimation example, Au >=
0.1 g/t) and a topography grid; `python examples/viewer3d/make_inputs.py` regenerates them.

From Python:

```python
from geotoolkit.viewer3d import build_viewer, write_html
fig = build_viewer(collar, survey, assay, "Au", blocks=blocks, cutoff=0.5, surface=topo, title="My project")
write_html(fig, "viewer.html")
```

## Configuration

```yaml
title: Synthetic drilling programme - Au
tables: {collar: ../data/collar.csv, survey: ../data/survey.csv, intervals: ../data/assay.csv}
columns: {}                 # {standard_name: your_column} per table, as in drillhole_qc
clean: true                 # drop duplicates, overlaps, bad survey stations before drawing
bounds: {xmin: 1000, xmax: 3000, ymin: 5000, ymax: 7000}
color_field: Au
color_range: [0.0, 2.0]
cutoff: 0.5
blocks: {path: data/blocks.csv, style: points, block_size: [25, 25, 10]}
surface: {path: data/topography.csv, opacity: 0.4}
vertical_exaggeration: 1.0
output: output/synthetic_viewer.html
```

## Limits

* Each HTML embeds plotly.js (about 5 MB); very large block models should be filtered by cut-off or shown as
  points.
* Surfaces must be regular grids; triangulated wireframes (DXF/OBJ) are not read yet.
* The viewer displays data; it does not validate it - run `drillhole-qc` first. Visual outputs support, but do
  not replace, the judgement of a Competent/Qualified Person.
