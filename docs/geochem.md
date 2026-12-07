# geochem - surface geochemistry

Turns a soil, stream or rock-chip assay table into anomaly thresholds, classed anomaly maps, ratio and RGB maps,
and a multivariate view (PCA and clustering on centred log-ratios). Status: **beta**.

## What it does

| Step | Function | Method |
|---|---|---|
| value audit | `audit_values` | missing columns (error), empty values (warning), share below detection per element (warning above 50 %) |
| below detection | `replace_below_detection` | negative codes (`-DL`), zeros and values under a known DL become `factor x DL` (default 0.5) |
| transforms | `log_transform`, `clr` | log10 / natural log; centred log-ratio `ln(x_i) - mean_j ln(x_j)` (rows sum to 0) |
| thresholds | `percentile_thresholds` | percentiles of the data, e.g. P75, P90, P95, P98 |
| thresholds | `mean_sd_thresholds` | `10 ** (mean + k SD)` of log10 values, e.g. k = 1, 2, 3 (log-normal background) |
| classes and map | `classify`, `plot_anomaly_map` | class 0 = background, class i = at or above threshold i; legend shows limits, units and counts |
| ratio map | `element_ratio`, `plot_ratio_map` | ratio of two elements on a log colour scale (P2-P98) |
| RGB / ternary | `rgb_composite`, `plot_rgb_map`, `plot_ternary` | three elements, each log-scaled and stretched to 0-1 between P2 and P98, as red, green and blue; the ternary diagram is the colour key |
| PCA | `pca`, `plot_biplot` | SVD of the column-centred clr matrix: scores, loadings, explained variance (sums to 1), biplot |
| clustering | `kmeans` | Lloyd's k-means with k-means++ seeding, 10 restarts, fixed seed; labels ordered by cluster size |
| workflow | `run_geochem`, `run_from_config` | all of the above from one YAML file; tables (CSV) and figures (PNG) |

Everything is numpy / pandas / matplotlib; no machine-learning library is needed.

## Quick start

```bash
pip install -e .
geotoolkit geochem examples/geochem/config.yaml --out geochem_report
```

The example is a synthetic soil survey (`geotoolkit geochem-example` writes it again): 1 280 samples on a
jittered 50 m grid of a local coordinate system, Au / Ag / As / Cu / Pb / Zn, two mapped background units with
different base-metal levels, and a gold-arsenic-silver anomaly planted along a NE-trending (045) corridor
1.2 km long. About a third of the Au and Ag results are below detection and coded `-DL`.

Expected result: the Au, As and Ag samples at or above P95 fall almost entirely inside the planted corridor
(the tests require more than 75 %, while the corridor holds about 7 % of the samples); PC1 separates the Cu-Zn
background unit from the Pb-As unit and PC2 is the gold axis. The report folder holds
`samples_prepared.csv` (replaced values, anomaly classes, clr, PC scores, cluster), `thresholds.csv`,
`pca_loadings.csv`, `pca_variance.csv`, `issues.csv` and one PNG per map.

## Use it on your own data

Copy `examples/geochem/config.yaml`, point `samples` to your CSV and map your column names:

```yaml
samples: my_soils.csv
columns: {sample_id: SAMPLE, x: EAST, y: NORTH}
elements: [Au_ppb, Cu_ppm, As_ppm]
units: {Au_ppb: ppb, Cu_ppm: ppm, As_ppm: ppm}
detection_limits: {Au_ppb: 1, Cu_ppm: 0.5, As_ppm: 1}
anomaly: {method: mean_sd, k: [1, 2, 3]}
```

From Python:

```python
from geotoolkit.geochem import (replace_below_detection, percentile_thresholds, classify,
                                plot_anomaly_map, clr, pca, kmeans)

df = replace_below_detection(raw, ["Au", "As", "Cu"], factor=0.5, detection_limits={"Au": 1})
th = percentile_thresholds(df.Au, (75, 90, 95, 98), element="Au", unit="ppb")
df["Au_class"] = classify(df.Au, th)
plot_anomaly_map(df.x, df.y, df.Au, th).savefig("au_classes.png", dpi=200)

z = clr(df, ["Au", "As", "Cu"])
res = pca(z)                    # res.scores, res.loadings, res.explained_variance_ratio
labels = kmeans(z, 4, seed=7).labels
```

Plot functions return a matplotlib `Figure` and accept `ax=` to draw into your own layout.

## Limits

* Half-DL substitution is simple and transparent but biases variance for elements with many results below
  detection; `audit_values` warns above 50 %. Consider dropping such elements from PCA.
* Thresholds are statistical, not geological: different sample media, size fractions, labs or background
  units should be levelled (or thresholded separately) before results are combined.
* Mixed units (ppb and ppm) are fine for clr + PCA (a unit change only shifts a clr column, which centring
  removes) but percentiles and ratios are in the units you supply.
* k-means assumes compact, similar-sized clusters in clr space; the number of clusters is your choice.
* Maps are symbol maps on the sample locations; gridding / interpolation is not included.

References: Aitchison (1986) *The Statistical Analysis of Compositional Data*; Reimann, Filzmoser and Garrett
(2005) *Background and threshold: critical comparison of methods of determination*, Sci. Total Environ. 346.
