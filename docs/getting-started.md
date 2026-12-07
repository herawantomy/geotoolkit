# Getting started

## Install

geotoolkit needs Python 3.10 or later. Install it from a clone of the repository:

```bash
git clone https://github.com/herawantomy/geotoolkit.git
cd geotoolkit
python -m pip install -e .              # core: numpy, pandas, scipy, matplotlib, pyyaml
python -m pip install -e ".[viewer]"    # + plotly, for viewer3d
python -m pip install -e ".[all,dev]"   # everything, plus the test and lint tools
```

Check the install:

```bash
geotoolkit --help
python -c "import geotoolkit; print(geotoolkit.__version__)"
```

## Example data

All examples run on a deterministic synthetic drilling programme on a local grid (fixed random seeds, no real
project data). It contains deliberately planted problems so each check has a known answer.

```bash
geotoolkit example-data --out examples/data
```

```text
wrote synthetic dataset: examples/data/collar.csv, examples/data/survey.csv, examples/data/assay.csv, examples/data/lithology.csv, examples/data/qaqc.csv, examples/data/crm.csv
```

From Python the same tables are available in memory:

```python
from geotoolkit.datasets import make_dataset

ds = make_dataset()
ds.collar.columns.tolist()   # ['hole_id', 'x', 'y', 'z', 'max_depth', 'azimuth', 'dip']
```

## Quick starts

Run these from the repository root after `geotoolkit example-data --out examples/data`. Each writes a report
folder; all of them are listed in `.gitignore`. The outputs below were produced with version 1.0.0 (paths are
shown with `/`; Windows prints `\`).

### 1. Example data

```bash
geotoolkit example-data --out examples/data
```

Writes six CSV tables (see above). Guide: [Conventions](conventions.md).

### 2. drillhole_qc - drillhole database validation

```bash
geotoolkit drillhole-qc examples/drillhole_qc/config.yaml --out qc_report
```

```text
severity                     check  count
   error          collar_duplicate      1
   error      collar_missing_value      1
   error     collar_outside_bounds      1
   error            grade_negative      1
   error interval_beyond_max_depth      1
   error       interval_from_ge_to      1
   error          interval_overlap      1
   error               orphan_hole      1
   error   survey_beyond_max_depth      1
   error          survey_dip_range      1
 warning             survey_dogleg      2
    info              interval_gap      1

10 errors, 2 warnings -> qc_report/issues.csv
```

One error per planted problem. Add `--fail-on-error` to exit with code 1 when errors are found (for CI).
Guide: [drillhole_qc](drillhole_qc.md) · API: [geotoolkit.drillhole_qc](api/drillhole_qc.md).

### 3. qaqc - CRM, blank and duplicate checks

```bash
geotoolkit qaqc examples/qaqc/config.yaml --out qaqc_report --charts
```

```text
batch status                         reasons
 B001   pass
 B002   fail duplicate_precision B002-DUP Au
 B003   fail               crm_fail STD-B Au
 B004   fail          blank_fail B004-BLK Au
 B005   pass
 ...
 B011   pass

3 failed batches, 3 errors, 1 warnings -> qaqc_report/batch_status.csv
```

Guide: [qaqc](qaqc.md) · API: [geotoolkit.qaqc](api/qaqc.md).

### 4. geochem - surface geochemistry

```bash
geotoolkit geochem examples/geochem/config.yaml --out geochem_report
```

```text
element unit     method threshold    value
     Au  ppb percentile       P75  3.90000
     Au  ppb percentile       P90  6.60000
     Au  ppb percentile       P95 14.30500
     Au  ppb percentile       P98 38.73600
     As  ppm percentile       P75  5.70000
     ...
     Ag  ppm percentile       P98  0.33268

1280 samples, 0 errors -> geochem_report (12 files)
```

Guide: [geochem](geochem.md) · API: [geotoolkit.geochem](api/geochem.md).

### 5. dsga - structural-grade analysis

```bash
geotoolkit dsga examples/dsga/config.yaml --out dsga_report
```

```text
high grade: 528 composites >= 1.79
shoot axis     30.5 -> 065.3
grade plane    60.4 -> 135.7   pitch 36
Flinn k       2.06 (prolate)

           structure  type orientation  angle_to_grade_plane  angle_to_shoot_axis  shoot_pitch_in_plane
          bedding_S0 plane   60 -> 135                   0.7                  0.2                  36.1
         cleavage_S1 plane   80 -> 160                  30.0                  9.1                  29.6
          late_fault plane   70 -> 250                  80.4                 78.6                 111.1
        F1_fold_axis  line   30 -> 065                   0.1                  0.6                   NaN
stretching_lineation  line   55 -> 150                   4.5                 62.5                   NaN

-> dsga_report (5 files)
```

The planted shoot plunges 30 towards 064.5 in a plane dipping 60 towards 135. Guide: [dsga](dsga.md) · API:
[geotoolkit.dsga](api/dsga.md).

### 6. estimation - estimation support and validation

```bash
geotoolkit estimation examples/estimation/config.yaml --out estimation_report
```

```text
412 composites from 13 holes; cap 3.1825 Au; 15279 blocks estimated
                  source     n     mean  diff_vs_declustered_pct
      composites (naive)   412 0.251163                34.575342
composites (declustered)   412 0.186634                 0.000000
                  blocks 15279 0.210973                13.041277

outputs written to estimation_report
```

Guide: [estimation](estimation.md) · API: [geotoolkit.estimation](api/estimation.md).

### 7. viewer3d - standalone HTML 3D viewer

Needs the `viewer` extra (`pip install -e ".[viewer]"`).

```bash
geotoolkit viewer3d examples/viewer3d/config.yaml
```

```text
viewer written to .../examples/viewer3d/output/synthetic_viewer.html
```

Open the HTML file in any browser; it needs no server. Guide: [viewer3d](viewer3d.md) · API:
[geotoolkit.viewer3d](api/viewer3d.md).

### 8. mining_io - open grid, surface and wireframe formats

```bash
geotoolkit mining-io samples --out samples
geotoolkit mining-io detect samples/*
geotoolkit mining-io qc samples/dem.asc --out qc.csv
```

```text
wrote synthetic samples: dem.asc, lens.ts, terrain.dxf, lens.obj, dem_rotated.xyz, binary_stub.dxf, drawing_stub.dwg, random.bin
detected-not-parsed  binary_dxf           binary_stub.dxf  (binary DXF sentinel; only ASCII DXF is parsed)
supported            esri_ascii_grid      dem.asc  (ESRI ASCII grid header (ncols ...))
supported            xyz_points           dem_rotated.xyz  (rows of three or more numbers)
detected-not-parsed  dwg                  drawing_stub.dwg  (DWG drawing signature; DWG is a closed binary format)
supported            wavefront_obj        lens.obj  (Wavefront OBJ records (v / f))
supported            gocad_tsurf          lens.ts  (GOCAD TSurf header)
unknown              binary               random.bin  (binary content with no recognised signature)
supported            ascii_dxf            terrain.dxf  (ASCII DXF group codes (0 / SECTION))
severity       check  count
    info grid_extent      1
    info  grid_nulls      1

0 errors in 1 file(s) -> qc.csv
```

`python examples/mining_io/run_example.py out/mining_io` runs the same steps plus OBJ conversion from Python.
Guide: [mining_io](mining_io.md) · API: [geotoolkit.mining_io](api/mining_io.md).

### 9. manuscript_pdf - Markdown manuscript to PDF

```bash
python examples/manuscript_pdf/make_figures.py
geotoolkit manuscript-pdf examples/manuscript_pdf/config.yaml
```

```text
wrote .../examples/manuscript_pdf/figures/synthetic_grade_map.png
wrote .../examples/manuscript_pdf/figures/synthetic_variograms.png
wrote .../examples/manuscript_pdf/build/manuscript.pdf (2 pages, 2 figures, 2 tables)
```

Guide: [manuscript_pdf](manuscript_pdf.md) · API: [geotoolkit.manuscript_pdf](api/manuscript_pdf.md).

### 10. agents - name and install the assistant skills

```bash
geotoolkit agents init --name estimation=Ada --name gis=Mira --yes --target skills_out
```

```text
wrote skills_out/ada-resource-estimation-assistant/SKILL.md
wrote skills_out/mira-gis-spatial-assurance/SKILL.md
wrote skills_out/reviewer-independent-reviewer/SKILL.md
wrote skills_out/reporting-assistant-reporting-assurance/SKILL.md
```

Without `--yes` the command asks one name per role. Guide: [agents](agents.md) · API:
[geotoolkit.agents](api/agents.md).

`figure_style` has no command of its own; it is used by the other modules and from Python. Guide:
[figure_style](figure_style.md) · API: [geotoolkit.figure_style](api/figure_style.md).

## Next steps

* Read [Conventions](conventions.md) for units, coordinates, orientation and severity rules.
* Point a module at your own data by copying its `examples/<module>/config.yaml` and editing the paths,
  column names and limits.
* Run the tests: `python -m pip install -e ".[dev]"` then `pytest`.
