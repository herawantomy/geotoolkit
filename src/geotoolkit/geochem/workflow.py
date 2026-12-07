"""End-to-end surface geochemistry workflow driven by a YAML configuration.

Steps: audit values -> replace below-detection results -> anomaly thresholds and classes per element ->
ratio and RGB maps -> clr -> PCA -> k-means. :meth:`GeochemResult.write` saves tables (CSV) and figures (PNG).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from matplotlib.figure import Figure

from geotoolkit.common import DataError, Issue, issues_to_frame, load_config, require_rows, resolve

from . import anomaly, maps, multivariate, prep


@dataclass
class GeochemSettings:
    """Workflow options (all have defaults that suit the synthetic example)."""

    elements: tuple[str, ...]
    units: dict[str, str] = field(default_factory=dict)
    detection_limits: dict[str, float] = field(default_factory=dict)
    below_detection_factor: float = 0.5
    anomaly_elements: tuple[str, ...] | None = None      # None = all elements
    threshold_method: str = "percentile"          # "percentile" or "mean_sd"
    percentiles: tuple[float, ...] = (75, 90, 95, 98)
    k_sd: tuple[float, ...] = (1, 2, 3)
    ratios: tuple[tuple[str, str], ...] = ()
    rgb: tuple[str, ...] = ()
    multivariate_elements: tuple[str, ...] | None = None  # None = all elements; () = skip PCA/k-means
    n_clusters: int = 4
    seed: int = 0

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> GeochemSettings:
        """Build settings from a loaded YAML mapping (see ``examples/geochem/config.yaml``).

        Args:
            cfg: loaded configuration with at least ``elements``.

        Returns:
            The workflow settings.

        Raises:
            ValueError: ``anomaly.method`` is not ``"percentile"`` or ``"mean_sd"``.
        """
        an = cfg.get("anomaly", {}) or {}
        mv = cfg.get("multivariate", {}) or {}
        elements = tuple(cfg["elements"])
        method = an.get("method", "percentile")
        if method not in ("percentile", "mean_sd"):
            raise ValueError(f"anomaly.method must be 'percentile' or 'mean_sd', got {method!r}")
        return cls(
            elements=elements, units=dict(cfg.get("units", {}) or {}),
            detection_limits={k: float(v) for k, v in (cfg.get("detection_limits", {}) or {}).items()},
            below_detection_factor=float(cfg.get("below_detection_factor", 0.5)),
            anomaly_elements=tuple(an.get("elements", elements)), threshold_method=method,
            percentiles=tuple(an.get("percentiles", (75, 90, 95, 98))), k_sd=tuple(an.get("k", (1, 2, 3))),
            ratios=tuple(tuple(r) for r in cfg.get("ratios", ()) or ()), rgb=tuple(cfg.get("rgb", ()) or ()),
            multivariate_elements=tuple(mv.get("elements", elements)), n_clusters=int(mv.get("n_clusters", 4)),
            seed=int(mv.get("seed", 0)),
        )


@dataclass
class GeochemResult:
    """Prepared samples (with classes, clr, PC scores and clusters), thresholds, PCA, clustering and issues."""

    samples: pd.DataFrame
    settings: GeochemSettings
    thresholds: dict[str, anomaly.Thresholds]
    pca: multivariate.PCAResult | None
    clusters: multivariate.KMeansResult | None
    issues: list[Issue]

    @property
    def threshold_table(self) -> pd.DataFrame:
        """Thresholds of every element in one table (see :meth:`Thresholds.to_frame`)."""
        frames = [t.to_frame() for t in self.thresholds.values()]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def figures(self) -> dict[str, Figure]:
        """Build every figure of the run (anomaly maps, ratio maps, RGB map and key, biplot).

        Returns:
            Figure per name, e.g. ``anomaly_Au``, ``ratio_As_Cu``, ``pca_biplot``.
        """
        s, cfg = self.samples, self.settings
        figs: dict[str, Figure] = {}
        for el, th in self.thresholds.items():
            figs[f"anomaly_{el}"] = anomaly.plot_anomaly_map(s.x, s.y, s[el], th)
        for num, den in cfg.ratios:
            figs[f"ratio_{num}_{den}"] = maps.plot_ratio_map(s.x, s.y, maps.element_ratio(s, num, den),
                                                             f"{num}/{den}")
        if len(cfg.rgb) == 3:
            rgb = maps.rgb_composite(s, cfg.rgb)
            figs["rgb_" + "_".join(cfg.rgb)] = maps.plot_rgb_map(s.x, s.y, rgb, cfg.rgb)
            figs["ternary_" + "_".join(cfg.rgb)] = maps.plot_ternary(rgb, cfg.rgb)
        if self.pca is not None:
            groups = None if self.clusters is None else [f"cluster {c}" for c in self.clusters.labels]
            figs["pca_biplot"] = multivariate.plot_biplot(self.pca, groups=groups)
        return figs

    def write(self, folder: str | Path, figures: bool = True, dpi: int = 150) -> dict[str, Path]:
        """Write tables (CSV) and, optionally, figures (PNG) into ``folder``; return the paths.

        Args:
            folder: output folder, created if needed.
            figures: also write the figures.
            dpi: resolution of the PNG files.

        Returns:
            Written path per table or figure name.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        tables = {"samples_prepared": self.samples, "thresholds": self.threshold_table,
                  "issues": issues_to_frame(self.issues)}
        if self.pca is not None:
            tables["pca_loadings"] = self.pca.loadings.rename_axis("element").reset_index()
            tables["pca_variance"] = self.pca.summary().rename_axis("component").reset_index()
        paths: dict[str, Path] = {}
        for name, frame in tables.items():
            paths[name] = folder / f"{name}.csv"
            frame.to_csv(paths[name], index=False)
        if figures:
            for name, fig in self.figures().items():
                paths[name] = folder / f"{name}.png"
                fig.savefig(paths[name], dpi=dpi)
        return paths


def _thresholds(values: pd.Series, el: str, cfg: GeochemSettings) -> anomaly.Thresholds:
    unit = cfg.units.get(el, "")
    if cfg.threshold_method == "mean_sd":
        return anomaly.mean_sd_thresholds(values, cfg.k_sd, el, unit)
    return anomaly.percentile_thresholds(values, cfg.percentiles, el, unit)


def run_geochem(samples: pd.DataFrame, settings: GeochemSettings) -> GeochemResult:
    """Run the full workflow on an in-memory sample table with columns ``x``, ``y`` and the elements.

    Problems in the element values (missing column, text such as ``"<0.01"``, a column with no values) are
    returned as error issues and stop the run before thresholds. An empty sample table raises
    :class:`~geotoolkit.common.DataError`.

    Args:
        samples: sample table with ``x``, ``y`` (m) and one column per element.
        settings: workflow options.

    Returns:
        Prepared samples, thresholds, PCA, clustering and issues.

    Raises:
        DataError: the sample table is empty, or a threshold cannot be set.
    """
    cfg = settings
    require_rows(samples, "sample")
    issues = prep.audit_values(samples, cfg.elements, cfg.detection_limits)
    if any(i.severity == "error" for i in issues):
        return GeochemResult(samples.copy(), cfg, {}, None, None, issues)
    out = prep.replace_below_detection(samples, cfg.elements, cfg.below_detection_factor, cfg.detection_limits)

    thresholds = {}
    for el in cfg.elements if cfg.anomaly_elements is None else cfg.anomaly_elements:
        thresholds[el] = _thresholds(out[el], el, cfg)
        out[f"{el}_class"] = anomaly.classify(out[el], thresholds[el])

    result_pca, clusters = None, None
    mv = list(cfg.elements if cfg.multivariate_elements is None else cfg.multivariate_elements)
    if len(mv) >= 2:
        clr = prep.clr(out, mv).dropna()
        out = out.join(clr.add_prefix("clr_"))
        result_pca = multivariate.pca(clr)
        out = out.join(result_pca.scores)
        if cfg.n_clusters > 1:
            clusters = multivariate.kmeans(clr, cfg.n_clusters, seed=cfg.seed)
            out.loc[clr.index, "cluster"] = clusters.labels
            out["cluster"] = out["cluster"].astype("Int64")
    return GeochemResult(out, cfg, thresholds, result_pca, clusters, issues)


def load_samples(path: str | Path, mapping: Mapping[str, str] | None = None) -> pd.DataFrame:
    """Read a sample CSV and rename source columns to ``sample_id``/``x``/``y`` (``{standard: source}``).

    Args:
        path: CSV file.
        mapping: ``{standard_name: source_name}`` column mapping.

    Returns:
        The sample table with standard column names.

    Raises:
        DataError: the ``x`` or ``y`` column is missing after the mapping.
    """
    df = pd.read_csv(path)
    if mapping:
        df = df.rename(columns={src: std for std, src in mapping.items() if src in df.columns})
    missing = [c for c in ("x", "y") if c not in df.columns]
    if missing:
        raise DataError(f"sample table {Path(path).name} is missing columns: {', '.join(missing)}")
    return df


def run_from_config(config_path: str | Path) -> GeochemResult:
    """Load the sample table named in a YAML config and run :func:`run_geochem`.

    Example config (see ``examples/geochem/config.yaml``)::

        samples: samples.csv
        columns: {sample_id: SAMPLE, x: EAST, y: NORTH}     # optional {standard: yours}
        elements: [Au, Ag, As, Cu, Pb, Zn]
        units: {Au: ppb, Ag: ppm}
        detection_limits: {Au: 2, Ag: 0.05}
        below_detection_factor: 0.5
        anomaly: {elements: [Au, As], method: percentile, percentiles: [75, 90, 95, 98]}
        ratios: [[As, Cu]]
        rgb: [Au, As, Zn]
        multivariate: {elements: [Au, Ag, As, Cu, Pb, Zn], n_clusters: 4, seed: 7}

    Args:
        config_path: YAML configuration file; the sample path is relative to it.

    Returns:
        Result of :func:`run_geochem`.

    Raises:
        ConfigError: the configuration file is missing, invalid or lacks a required key.
        DataError: the sample table is invalid (see :func:`load_samples` and :func:`run_geochem`).
    """
    cfg = load_config(config_path, required=("samples", "elements"))
    samples = load_samples(resolve(cfg, cfg["samples"]), cfg.get("columns"))
    return run_geochem(samples, GeochemSettings.from_config(cfg))
