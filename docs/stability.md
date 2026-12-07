# Versioning and stability

## Semantic versioning

geotoolkit follows [Semantic Versioning](https://semver.org): versions are `MAJOR.MINOR.PATCH`. The first public
release is **1.0.0**.

* **PATCH** (1.0.0 -> 1.0.1): bug fixes and documentation only; no change to the public API.
* **MINOR** (1.0.x -> 1.1.0): new functions, options or modules; existing public names of stable modules keep
  working.
* **MAJOR** (1.x -> 2.0): may remove or change public names of stable modules, only after the deprecation
  process below.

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

## What "stable" guarantees (1.x)

* **The public API is the names exported in each module's `__all__`.** These are the names documented in the
  API reference. Anything else - names starting with `_`, submodules imported directly
  (`geotoolkit.<module>.<file>`), the exact wording of messages and the layout of printed tables - is internal
  and may change in any release.
* For a public name, a stable module keeps throughout 1.x: the name, the required arguments and their order,
  the meaning of existing keyword arguments and their defaults, the returned type and its documented columns /
  attributes, and the YAML configuration keys and command-line options of its CLI.
* **No breaking change in 1.x.** Breaking changes wait for 2.0 and are announced first with a deprecation
  warning. Adding new optional arguments, new columns in a returned table, new checks or new public names is
  not a breaking change.
* Numerical results may change in a minor release only to fix a bug; the CHANGELOG says what changed and why.

## What "beta" means (1.x)

A **beta** module is tested and documented, but its API may still change in a **minor** release, without a
deprecation period. Every such change is listed in the CHANGELOG under **Changed (beta)**. A beta module is
promoted to stable in a minor release once its API has not changed for one minor release and it has users'
feedback; the promotion is noted in the CHANGELOG.

## Deprecation process

1. The old name, argument or behaviour keeps working and emits a `DeprecationWarning` that names the
   replacement and the version in which it will be removed.
2. The [CHANGELOG](https://github.com/herawantomy/geotoolkit/blob/main/CHANGELOG.md) gets an entry under
   **Deprecated** in the release that adds the warning.
3. For a stable module the old form is removed no earlier than the next **major** release, with an entry under
   **Removed**.

To see deprecations in your own code, run your tests with `python -W error::DeprecationWarning -m pytest`.

## Supported versions

The latest minor release of the current major version receives bug and security fixes. Python versions follow
CI: 3.10 - 3.13 for 1.x.

## 1.1.0 plan

### Promotions from beta to stable

*To be decided after user feedback on `viewer3d`, `mining_io`, `manuscript_pdf` and `agents`.*

### New features

*To be decided.*

### Deprecations

*None planned.*
