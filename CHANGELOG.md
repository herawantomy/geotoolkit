# Changelog

All notable changes are listed here. The project follows [Semantic Versioning](https://semver.org); see
[docs/stability.md](docs/stability.md) for the stability and deprecation policy.

## [Unreleased]

Planned for 1.2.0 - see [docs/stability.md](docs/stability.md).

## [1.1.0] - 2026-12-28

### Added
- `common.conversions`: unit and element-to-compound factors, factor-table check.
- DSGA config key `structures_file`: adds the planes and lines of another YAML file (for example the mapped
  fault sets written by GeoSensing) to the structures compared with the ore-shoot geometry.

### Fixed
- pandas 3: `qaqc.duplicates.precision_summary` with no duplicate pairs and `estimation.prepare_inputs` when no
  interval matches a collar failed on string-typed empty columns; the columns are now cast to numbers.

## [1.0.0] - 2026-12-07

First public release.

### Added
- Modules: `drillhole_qc`, `qaqc`, `geochem`, `dsga`, `estimation`, `viewer3d`, `mining_io`, `manuscript_pdf`,
  `figure_style`, and `agents` (role-based AI assistant skills, named by the user with `geotoolkit agents init`).
- Deterministic synthetic dataset with planted errors (`geotoolkit.datasets`) and module generators.
- Shared exceptions `DataError` and `ConfigError` with input guards; clear messages for missing columns, text
  values, empty tables, missing CRM certificates, invalid SD, singular geometry and malformed files.
- 340+ tests including edge cases and end-to-end CLI tests that read back the generated HTML and PDF;
  reproducible (byte-identical) viewer and PDF output for a given environment.
- Documentation website (MkDocs) with API reference, getting-started guide, conventions and stability policy.
- CI on Linux and Windows, Python 3.10-3.13: ruff, mypy, pytest with a 90 % coverage floor, quick starts,
  package build and `twine check`; docs build; full-history secret scan and dependency audit; tag-driven
  release workflow with SHA-256 checksums.
- `SECURITY.md`, `CODE_OF_CONDUCT.md`, issue and pull-request templates, `CITATION.cff`.

### Fixed (before release)
- `dsga.pitch` could return 180 deg instead of 0 deg for a strike-parallel line on some platforms.
- `crm_no_standard` (CRM without a certificate) is an error, not a warning.
