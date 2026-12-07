"""The figure style applies, the helpers return the expected artists and figures are saved."""

import struct

import matplotlib
import pytest
from matplotlib.figure import Figure
from matplotlib.text import Annotation, Text
from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar

from geotoolkit.figure_style import (
    PALETTE,
    PUBLICATION_DPI,
    add_north_arrow,
    add_scale_bar,
    apply_style,
    axis_label,
    label_map_axes,
    nice_scale_length,
    save_figure,
    set_axis_labels,
    style_context,
    style_params,
)

matplotlib.use("Agg")


@pytest.fixture
def ax():
    fig = Figure()
    axes = fig.add_subplot()
    axes.set_xlim(1000, 3000)
    axes.set_ylim(5000, 7000)
    return axes


def test_style_params_contexts():
    paper, slides = style_params("paper"), style_params("presentation")
    assert slides["font.size"] > paper["font.size"]
    assert paper["axes.grid"] is True
    with pytest.raises(ValueError):
        style_params("poster")


def test_apply_style_sets_rcparams():
    with matplotlib.rc_context():
        apply_style("presentation")
        assert matplotlib.rcParams["font.size"] == style_params("presentation")["font.size"]
        assert matplotlib.rcParams["axes.prop_cycle"].by_key()["color"][0] == PALETTE["blue"]
        assert matplotlib.rcParams["axes.spines.top"] is False


def test_style_context_is_temporary():
    before = matplotlib.rcParams["font.size"]
    with style_context("presentation"):
        assert matplotlib.rcParams["font.size"] == style_params("presentation")["font.size"]
    assert matplotlib.rcParams["font.size"] == before


def test_axis_label_units():
    assert axis_label("Au") == "Au (g/t)"
    assert axis_label("Cu", "ppm") == "Cu (ppm)"
    assert axis_label("Ratio", "") == "Ratio"
    assert axis_label("Sample") == "Sample"


def test_set_axis_labels_returns_text(ax):
    xl, yl = set_axis_labels(ax, ("Depth", "m"), "Au")
    assert isinstance(xl, Text) and isinstance(yl, Text)
    assert ax.get_xlabel() == "Depth (m)" and ax.get_ylabel() == "Au (g/t)"
    assert set_axis_labels(ax, None, None) == (None, None)


def test_label_map_axes(ax):
    label_map_axes(ax)
    assert ax.get_xlabel() == "Easting (m)" and ax.get_ylabel() == "Northing (m)"
    assert ax.get_aspect() == 1.0


def test_north_arrow_is_annotation(ax):
    arrow, label = add_north_arrow(ax)
    assert isinstance(arrow, Annotation) and isinstance(label, Text)
    assert label.get_text() == "N"
    assert arrow in ax.texts and label in ax.texts
    assert label.get_position()[1] > arrow.xy[1]          # label sits above the arrow tip


def test_scale_bar_auto_length(ax):
    bar = add_scale_bar(ax)                              # x span 2000 m -> 200 m bar (round, <= 1/5)
    assert isinstance(bar, AnchoredSizeBar)
    assert bar in ax.artists
    assert bar.txt_label.get_text() == "200 m"


def test_scale_bar_km_label_and_bad_location(ax):
    assert add_scale_bar(ax, length=1000).txt_label.get_text() == "1 km"
    with pytest.raises(ValueError):
        add_scale_bar(ax, loc="centre")


@pytest.mark.parametrize(("span", "expected"), [(2000, 200), (7300, 1000), (450, 50), (12, 2)])
def test_nice_scale_length(span, expected):
    assert nice_scale_length(span) == expected


def test_save_figure_writes_files(ax, tmp_path):
    fig = ax.figure
    ax.plot([1000, 3000], [5000, 7000])
    paths = save_figure(fig, tmp_path / "sub" / "map.png")
    assert paths == [tmp_path / "sub" / "map.png"]
    assert paths[0].stat().st_size > 0
    both = save_figure(fig, tmp_path / "map", formats=("png", "pdf"))
    assert [p.suffix for p in both] == [".png", ".pdf"] and all(p.exists() for p in both)


def test_save_figure_uses_publication_dpi(tmp_path):
    fig = Figure(figsize=(2, 1))
    fig.add_subplot().plot([0, 1])
    path = save_figure(fig, tmp_path / "dpi.png")[0]
    with path.open("rb") as fh:
        header = fh.read(24)
    width = struct.unpack(">I", header[16:20])[0]
    assert PUBLICATION_DPI == 300
    assert width > 2 * 200                                # tight bbox, but clearly above screen resolution
