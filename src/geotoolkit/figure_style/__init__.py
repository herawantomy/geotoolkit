"""One consistent figure style: matplotlib style, axis labels with units, map furniture and saving."""

from .labels import UNITS, axis_label, label_map_axes, set_axis_labels
from .map_elements import add_north_arrow, add_scale_bar, nice_scale_length
from .save import LINE_ART_DPI, PUBLICATION_DPI, save_figure
from .style import PALETTE, STATUS_COLOURS, WIDTHS, apply_style, style_context, style_params

__all__ = [
    "LINE_ART_DPI", "PALETTE", "PUBLICATION_DPI", "STATUS_COLOURS", "UNITS", "WIDTHS", "add_north_arrow",
    "add_scale_bar", "apply_style", "axis_label", "label_map_axes", "nice_scale_length", "save_figure",
    "set_axis_labels", "style_context", "style_params",
]
