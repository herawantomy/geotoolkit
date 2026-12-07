"""Estimation support and validation: desurvey, compositing, top-cut, variography, an IDW baseline and block
model validation.

This module prepares and checks the inputs and outputs of a resource estimate; it is not a full estimator.
Its outputs support, but do not replace, the judgement of a Competent/Qualified Person.
"""

from .compositing import composite, composite_edges, metal_content
from .desurvey import desurvey_depths, desurvey_intervals, direction_vectors, hole_positions
from .idw import BlockGrid, idw_estimate
from .prepare import PreparedData, assign_domain, clean_collar, clean_intervals, clean_survey, prepare_inputs
from .topcut import (
    apply_topcut,
    choose_cap,
    log_probability_data,
    metal_removed_pct,
    topcut_table,
    weighted_percentile,
    weighted_stats,
)
from .validation import (
    cell_declustering_weights,
    global_mean_comparison,
    grade_tonnage,
    swath_table,
    swath_tables,
)
from .variogram import SphericalModel, experimental_variogram, fit_spherical, spherical
from .workflow import EstimationResult, run_from_config, run_workflow

__all__ = [
    "BlockGrid", "EstimationResult", "PreparedData", "SphericalModel", "apply_topcut", "assign_domain",
    "cell_declustering_weights", "choose_cap", "clean_collar", "clean_intervals", "clean_survey", "composite",
    "composite_edges", "desurvey_depths", "desurvey_intervals", "direction_vectors", "experimental_variogram",
    "fit_spherical", "global_mean_comparison", "grade_tonnage", "hole_positions", "idw_estimate",
    "log_probability_data", "metal_content", "metal_removed_pct", "prepare_inputs", "run_from_config",
    "run_workflow", "spherical", "swath_table", "swath_tables", "topcut_table", "weighted_percentile",
    "weighted_stats",
]
