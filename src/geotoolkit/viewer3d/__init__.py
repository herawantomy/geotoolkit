"""One generic, configuration-driven 3D viewer: drillhole traces coloured by grade, labelled collars,
block-model points or cubes above a cut-off and a surface, written to a single standalone HTML file.

Needs the optional ``viewer`` extra (plotly): ``pip install 'geotoolkit[viewer]'``. Plotly is imported only
when a scene is built, so importing this package never fails.
"""

from .scene import (
    block_cubes,
    block_points,
    build_figure,
    collar_markers,
    default_color_range,
    hole_paths,
    interval_lines,
    require_plotly,
    surface_grid,
    trace_lines,
    write_html,
)
from .viewer import build_viewer, build_viewer_from_config

__all__ = [
    "block_cubes", "block_points", "build_figure", "build_viewer", "build_viewer_from_config", "collar_markers",
    "default_color_range", "hole_paths", "interval_lines", "require_plotly", "surface_grid", "trace_lines",
    "write_html",
]
