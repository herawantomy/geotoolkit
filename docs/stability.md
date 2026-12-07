# Versioning and stability

## Semantic versioning

geotoolkit follows [Semantic Versioning](https://semver.org): versions are `MAJOR.MINOR.PATCH`.

* **PATCH** (0.1.0 -> 0.1.1): bug fixes and documentation only; no change to the public API.
* **MINOR** (0.1.x -> 0.2.0): new functions, options or modules; existing public names keep working.
* **MAJOR** (0.x -> 1.0, 1.x -> 2.0): may remove or change public names, after the deprecation process below.

Before 1.0 the rules below already apply to modules marked **stable**; **beta** modules may still change in a
minor release, with a CHANGELOG entry.

## Module maturity

| Module | Maturity | Guide | API |
|---|---|---|---|
| `drillhole_qc` | stable | [guide](drillhole_qc.md) | [API](api/drillhole_qc.md) |
| `qaqc` | stable | [guide](qaqc.md) | [API](api/qaqc.md) |
| `geochem` | stable | [guide](geochem.md) | [API](api/geochem.md) |
| `dsga` | stable | [guide](dsga.md) | [API](api/dsga.md) |
| `estimation` | stable | [guide](estimation.md) | [API](api/estimation.md) |
| `figure_style` | stable | [guide](figure_style.md) | [API](api/figure_style.md) |
| `viewer3d` | beta | [guide](viewer3d.md) | [API](api/viewer3d.md) |
| `mining_io` | beta | [guide](mining_io.md) | [API](api/mining_io.md) |
| `manuscript_pdf` | beta | [guide](manuscript_pdf.md) | [API](api/manuscript_pdf.md) |
| `agents` | beta | [guide](agents.md) | [API](api/agents.md) |

## What "stable" guarantees

* **The public API is the names exported in each module's `__all__`.** These are the names documented in the
  API reference. Anything else - names starting with `_`, submodules imported directly
  (`geotoolkit.<module>.<file>`), the exact wording of messages and the layout of printed tables - is internal
  and may change in any release.
* For a public name, a stable module keeps: the name, the required arguments and their order, the meaning of
  existing keyword arguments and their defaults, the returned type and its documented columns / attributes, and
  the YAML configuration keys and command-line options of its CLI.
* **No breaking change without a deprecation warning for at least one minor release.** Adding new optional
  arguments, new columns in a returned table, new checks or new public names is not a breaking change.
* Numerical results may change in a minor release only to fix a bug; the CHANGELOG says what changed and why.

A **beta** module is tested and usable, but its API may still change in a minor release without a deprecation
period. Every such change is listed in the CHANGELOG.

## Deprecation process

1. The old name, argument or behaviour keeps working and emits a `DeprecationWarning` that names the
   replacement and the version in which it will be removed.
2. The [CHANGELOG](https://github.com/herawantomy/geotoolkit/blob/main/CHANGELOG.md) gets an entry under
   **Deprecated** in the release that adds the warning.
3. The old form is removed no earlier than the next minor release before 1.0, or the next major release after
   1.0, with an entry under **Removed**.

To see deprecations in your own code, run your tests with `python -W error::DeprecationWarning -m pytest`.

## What 1.0 means

Version 1.0 will be released when:

* every module is **stable** (no beta modules remain, or remaining beta modules are moved out of the package);
* the public API (`__all__` of every module) is frozen under the guarantees above;
* the documentation is complete: every public name has a docstring with arguments, return value and an example,
  and every module has a user guide with a quick start and its limits.

## 0.2.0 plan

### Promotions from beta to stable

*To be decided.*

### New features

*To be decided.*

### Deprecations

*None planned yet.*

### Documentation

*To be decided.*
