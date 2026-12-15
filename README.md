# geotoolkit

[![CI](https://github.com/herawantomy/geotoolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/herawantomy/geotoolkit/actions/workflows/ci.yml)
[![Docs](https://github.com/herawantomy/geotoolkit/actions/workflows/docs.yml/badge.svg)](https://herawantomy.github.io/geotoolkit/)
[![Security](https://github.com/herawantomy/geotoolkit/actions/workflows/security.yml/badge.svg)](https://github.com/herawantomy/geotoolkit/actions/workflows/security.yml)
![Coverage](https://img.shields.io/badge/coverage-%E2%89%A590%25-brightgreen)
![Python](https://img.shields.io/badge/python-3.10%20%E2%80%93%203.13-blue)
![Types](https://img.shields.io/badge/types-mypy-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Documentation:** <https://herawantomy.github.io/geotoolkit/> · [Getting started](docs/getting-started.md) ·
[Conventions](docs/conventions.md) · [Stability policy](docs/stability.md)

**Open-source Python toolkit for drillhole database validation, assay QAQC (CRM, blank and duplicate checks with control charts), exploration geochemistry, structural geology, resource-estimation checks, mining-software file interchange and 3D drillhole visualisation.**

Reproducible Python workflows for **mineral exploration and resource geology**, from the drillhole database to
the 3D model and the written report. Every module runs on a built-in **synthetic dataset** with known,
deliberately planted problems, so you can see what each check finds before pointing it at your own data.

```
drillhole database ──► QAQC ──► geochemistry & structure ──► estimation checks ──► 3D view ──► report
   drillhole_qc        qaqc       geochem, dsga                estimation          viewer3d     manuscript_pdf
                                         mining_io (grids, surfaces, wireframes)      figure_style (all figures)
```

## Modules

| Module | What it does | Status |
|---|---|---|
| [`drillhole_qc`](docs/drillhole_qc.md) | Collar, survey, interval and grade validation with an issue report | stable |
| [`qaqc`](docs/qaqc.md) | CRM, blank and duplicate checks, batch pass/fail, control charts | stable |
| [`geochem`](docs/geochem.md) | Below-detection handling, clr, anomaly thresholds and maps, PCA, clustering | stable |
| [`dsga`](docs/dsga.md) | Deposit-scale structural-grade analysis: ore-shoot orientation and shape from drill grade | stable |
| [`estimation`](docs/estimation.md) | Desurvey, compositing, top-cut, variogram, IDW baseline, swath plots, grade-tonnage | stable |
| [`viewer3d`](docs/viewer3d.md) | One config-driven, standalone HTML 3D viewer for holes, grades and blocks | beta |
| [`mining_io`](docs/mining_io.md) | Open grid / surface / wireframe formats: read, write, detect, QC | beta |
| [`manuscript_pdf`](docs/manuscript_pdf.md) | Markdown manuscript to numbered, cross-referenced PDF | beta |
| [`figure_style`](docs/figure_style.md) | One consistent style for charts and maps | stable |
| [`agents`](docs/agents.md) | AI assistant skills for each workflow role, installed under names you choose | beta |

## Quick start

```bash
git clone https://github.com/herawantomy/geotoolkit.git
cd geotoolkit
python -m pip install -e ".[all,dev]"

geotoolkit example-data --out examples/data                       # synthetic drilling programme
geotoolkit drillhole-qc examples/drillhole_qc/config.yaml --out qc_report
pytest                                                             # full test suite
```

Each module's page in [`docs/`](docs) has its own quick start and explains how to use it on your own data:
every path, column name and threshold comes from a YAML file, nothing is hard-coded.

## Related packages

- [GeoSensing](https://github.com/herawantomy/geosensing) - structural and spectral interpretation of satellite
  imagery. Its mapped fault sets feed `dsga` directly (`structures_file:`), so the ore-shoot orientation from
  drilling can be tested against the remote-sensing structural model.
- [minegeo](https://github.com/herawantomy/minegeo) - mine geology and grade control.

## Design principles

* **Configuration, not code edits** - your column names and limits go in YAML.
* **Findings, not silent fixes** - checks report issues with a severity; a geologist decides what to change.
* **Tested against known answers** - the synthetic data has planted errors and the tests assert each is found.
* **Honest scope** - each module states its limits; nothing here replaces a Competent / Qualified Person.
* **Clear failures** - bad input raises `DataError` / `ConfigError` naming the table, column and example values.

## Quality gates

Every push runs: tests on Linux and Windows (Python 3.10-3.13) with a 90 % coverage floor, ruff, mypy, all
module quick starts, package build and metadata check, a strict documentation build, a full-history secret scan,
a dependency audit and a repository policy test (no local paths, e-mail addresses or real-looking coordinates).
Tagged versions are released automatically with SHA-256 checksums.

## Support

Questions and bug reports: [GitHub issues](https://github.com/herawantomy/geotoolkit/issues) (templates
provided; please use synthetic examples). Security reports: see [`SECURITY.md`](SECURITY.md).
Maintained by Tomy Herawan on a best-effort basis; see the [stability policy](docs/stability.md) for what is
stable and what may still change.

## Data

No real project data is included. All examples are generated by `geotoolkit.datasets` and the module
generators on a local grid with fixed random seeds.

## Citation and licence

MIT licensed. If you use this in published work, please cite it (see [`CITATION.cff`](CITATION.cff)).
Contributions are welcome: see [`CONTRIBUTING.md`](CONTRIBUTING.md).
