"""3D viewer: the HTML is written, standalone, and holds the expected named layers."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("plotly")

from geotoolkit.datasets import BOUNDS  # noqa: E402
from geotoolkit.estimation import prepare_inputs  # noqa: E402
from geotoolkit.viewer3d import (  # noqa: E402
    block_cubes,
    build_viewer,
    build_viewer_from_config,
    default_color_range,
    hole_paths,
    write_html,
)
from geotoolkit.viewer3d.cli import register_cli  # noqa: E402

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "viewer3d" / "config.yaml"


@pytest.fixture(scope="module")
def tables(ds):
    p = prepare_inputs(ds.collar, ds.survey, ds.assay, ["Au"], bounds=BOUNDS)
    blocks = pd.DataFrame({"x": [1200.0, 1225.0, 1250.0], "y": [5400.0] * 3, "z": [400.0] * 3,
                           "Au": [0.2, 0.8, 1.5]})
    gx, gy = np.meshgrid([1100.0, 1500.0, 2100.0], [5300.0, 6000.0])
    surface = pd.DataFrame({"x": gx.ravel(), "y": gy.ravel(), "z": 460.0})
    return p, blocks, surface


def _names(fig):
    return [t.name for t in fig.data]


def test_figure_has_all_layers(tables):
    p, blocks, surface = tables
    fig = build_viewer(p.collar, p.survey, p.assay, "Au", blocks=blocks, cutoff=0.5, surface=surface, title="t")
    assert _names(fig) == ["Drillhole traces", "Intervals (Au)", "Collars", "Blocks (Au >= 0.5)", "Surface"]
    blk = fig.data[3]
    assert len(blk.x) == 2                                   # one block below cut-off hidden
    assert list(fig.data[2].text) == list(p.collar.hole_id)  # collar labels


def test_html_is_written_and_standalone(tables, tmp_path):
    p, blocks, surface = tables
    fig = build_viewer(p.collar, p.survey, p.assay, "Au", blocks=blocks, cutoff=0.5, surface=surface)
    path = write_html(fig, tmp_path / "sub" / "viewer.html")
    html = path.read_text(encoding="utf-8")
    for name in ("Drillhole traces", "Intervals (Au)", "Collars", "Blocks (Au \\u003e= 0.5)", "Surface"):
        assert name in html
    assert "<script src=\"http" not in html                 # plotly.js is embedded: opens offline


def test_block_cubes_mesh(tables):
    _, blocks, _ = tables
    mesh = block_cubes(blocks, "Au", (25.0, 25.0, 10.0), cutoff=0.5)
    assert len(mesh.x) == 2 * 8 and len(mesh.i) == 2 * 12
    assert np.ptp(np.asarray(mesh.x)) == pytest.approx(50.0)   # two adjacent 25 m blocks
    with pytest.raises(ValueError, match="max_blocks"):
        block_cubes(blocks, "Au", (25.0, 25.0, 10.0), max_blocks=1)


def test_hole_paths_reach_max_depth(tables):
    p, _, _ = tables
    paths = hole_paths(p.collar, p.survey)
    last = paths.groupby("hole_id").depth.max()
    np.testing.assert_allclose(last.sort_index(), p.collar.set_index("hole_id").max_depth.sort_index())


def test_color_range_is_robust():
    lo, hi = default_color_range(pd.Series([*np.linspace(0, 1, 98), 50.0, 100.0]))
    assert lo >= 0 and hi < 2


def test_build_from_example_config(tmp_path):
    path = build_viewer_from_config(EXAMPLE_CONFIG, tmp_path / "viewer.html")
    html = path.read_text(encoding="utf-8")
    assert path.stat().st_size > 1_000_000                   # plotly.js embedded
    for name in ("Drillhole traces", "Intervals (Au)", "Collars", "Surface", "DH0001"):
        assert name in html


def test_register_cli_adds_subcommand(tmp_path):
    import argparse

    parser = argparse.ArgumentParser()
    register_cli(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["viewer3d", str(EXAMPLE_CONFIG), "--out", str(tmp_path / "v.html")])
    assert args.func(args) == 0
    assert (tmp_path / "v.html").is_file()


def test_html_div_id_is_fixed(tables, tmp_path):
    p, _, _ = tables
    fig = build_viewer(p.collar, p.survey, p.assay, "Au")
    default = write_html(fig, tmp_path / "a.html").read_text(encoding="utf-8")
    custom = write_html(fig, tmp_path / "b.html", div_id="my-plot").read_text(encoding="utf-8")
    assert '<div id="geotoolkit-viewer"' in default and 'Plotly.newPlot(' in default
    assert '<div id="my-plot"' in custom and "geotoolkit-viewer" not in custom
