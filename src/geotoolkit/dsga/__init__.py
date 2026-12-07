"""Deposit-scale structural-grade analysis (DSGA): ore-shoot orientation and shape from drill grade."""

from .analysis import (
    ShapeResult,
    bootstrap_orientation,
    compare_with_structures,
    decluster_weights,
    flinn_k,
    select_high_grade,
    shape_class,
    weighted_pca,
)
from .orientation import (
    angle_between_lines,
    angle_between_planes,
    angle_line_to_plane,
    equal_area_xy,
    great_circle,
    line_in_plane,
    line_to_vector,
    pitch,
    plane_to_pole,
    pole_to_plane,
    vector_to_line,
)
from .plots import plot_projections, plot_stereonet
from .synthetic import ShootDataset, ShootGeometry, make_ore_shoot
from .workflow import DSGAResult, DSGASettings, load_composites, run_dsga, run_from_config

__all__ = [
    "DSGAResult", "DSGASettings", "ShapeResult", "ShootDataset", "ShootGeometry", "angle_between_lines",
    "angle_between_planes", "angle_line_to_plane", "bootstrap_orientation", "compare_with_structures",
    "decluster_weights", "equal_area_xy", "flinn_k", "great_circle", "line_in_plane", "line_to_vector",
    "load_composites", "make_ore_shoot", "pitch", "plane_to_pole", "plot_projections", "plot_stereonet",
    "pole_to_plane", "run_dsga", "run_from_config", "select_high_grade", "shape_class", "vector_to_line",
    "weighted_pca",
]
