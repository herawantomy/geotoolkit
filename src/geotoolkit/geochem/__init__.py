"""Surface geochemistry: data preparation, anomaly thresholds and maps, ratio / RGB maps, PCA and clustering."""

from .anomaly import (
    Thresholds,
    class_labels,
    classify,
    mean_sd_thresholds,
    percentile_thresholds,
    plot_anomaly_map,
)
from .maps import (
    element_ratio,
    normalise,
    plot_ratio_map,
    plot_rgb_map,
    plot_ternary,
    rgb_composite,
    ternary_proportions,
)
from .multivariate import KMeansResult, PCAResult, kmeans, pca, plot_biplot
from .prep import audit_values, below_detection_mask, clr, log_transform, replace_below_detection
from .synthetic import GeochemDataset, make_geochem_samples, planted_zone
from .workflow import GeochemResult, GeochemSettings, load_samples, run_from_config, run_geochem

__all__ = [
    "GeochemDataset", "GeochemResult", "GeochemSettings", "KMeansResult", "PCAResult", "Thresholds",
    "audit_values", "below_detection_mask", "class_labels", "classify", "clr", "element_ratio", "kmeans",
    "load_samples", "log_transform", "make_geochem_samples", "mean_sd_thresholds", "normalise",
    "percentile_thresholds", "pca", "planted_zone", "plot_anomaly_map", "plot_biplot", "plot_ratio_map",
    "plot_rgb_map", "plot_ternary", "replace_below_detection", "rgb_composite", "run_from_config", "run_geochem",
    "ternary_proportions",
]
