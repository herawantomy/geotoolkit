"""Estimation support: desurvey geometry, compositing conservation, top-cut arithmetic, variogram fitting and
block-model validation, checked against analytic answers or planted structure."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest

from geotoolkit.datasets import BOUNDS
from geotoolkit.estimation import (
    BlockGrid,
    apply_topcut,
    assign_domain,
    choose_cap,
    composite,
    composite_edges,
    desurvey_depths,
    desurvey_intervals,
    experimental_variogram,
    fit_spherical,
    global_mean_comparison,
    grade_tonnage,
    idw_estimate,
    log_probability_data,
    metal_content,
    metal_removed_pct,
    prepare_inputs,
    run_from_config,
    spherical,
    swath_table,
    topcut_table,
)
from geotoolkit.estimation.cli import register_cli

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "estimation" / "config.yaml"


# ------------------------------------------------------------------------------------------------ desurvey

def _one_hole(azimuth, dip, depths=(0.0, 100.0)):
    collar = pd.DataFrame({"hole_id": ["A"], "x": [1000.0], "y": [2000.0], "z": [300.0], "max_depth": [100.0]})
    survey = pd.DataFrame({"hole_id": "A", "depth": list(depths), "azimuth": azimuth, "dip": dip})
    return collar, survey


def test_vertical_hole_positions():
    collar, survey = _one_hole(0.0, -90.0)
    p = desurvey_depths(collar, survey, ["A"] * 3, [0.0, 37.5, 100.0])
    np.testing.assert_allclose(p[["x", "y", "z"]].to_numpy(),
                               [[1000, 2000, 300], [1000, 2000, 262.5], [1000, 2000, 200]], atol=1e-9)


@pytest.mark.parametrize("azimuth", [0.0, 45.0, 135.0, 270.0])
def test_straight_inclined_hole_matches_trigonometry(azimuth):
    collar, survey = _one_hole(azimuth, -60.0)
    d = np.array([10.0, 55.0, 130.0])                      # last one is below the deepest station
    p = desurvey_depths(collar, survey, ["A"] * 3, d)
    horiz = d * np.cos(np.radians(60))
    expected = np.column_stack([1000 + horiz * np.sin(np.radians(azimuth)),
                                2000 + horiz * np.cos(np.radians(azimuth)),
                                300 - d * np.sin(np.radians(60))])
    np.testing.assert_allclose(p[["x", "y", "z"]].to_numpy(), expected, atol=1e-9)


def test_curved_hole_lies_on_the_circular_arc():
    # dip turns from -90 to 0 over 100 m in a vertical plane striking east: a quarter circle of radius 200/pi
    collar, survey = _one_hole(90.0, [-90.0, 0.0])
    r = 200.0 / np.pi
    d = np.array([25.0, 50.0, 100.0])
    p = desurvey_depths(collar, survey, ["A"] * 3, d)
    theta = d / r
    np.testing.assert_allclose(p.x - 1000, r * (1 - np.cos(theta)), atol=1e-9)
    np.testing.assert_allclose(300 - p.z, r * np.sin(theta), atol=1e-9)
    np.testing.assert_allclose(p.y, 2000, atol=1e-9)


def test_hole_without_survey_uses_collar_orientation():
    collar = pd.DataFrame({"hole_id": ["A"], "x": [0.0], "y": [0.0], "z": [0.0], "max_depth": [10.0],
                           "azimuth": [90.0], "dip": [0.0]})
    p = desurvey_depths(collar, None, ["A"], [10.0])
    np.testing.assert_allclose(p[["x", "y", "z"]].to_numpy(), [[10, 0, 0]], atol=1e-9)


def test_desurvey_intervals_uses_midpoints():
    collar, survey = _one_hole(0.0, -90.0)
    iv = pd.DataFrame({"hole_id": ["A"], "from": [10.0], "to": [20.0]})
    assert desurvey_intervals(iv, collar, survey).z.iloc[0] == pytest.approx(285.0)


# ------------------------------------------------------------------------------------------------ prepare

def test_prepare_fixes_every_planted_problem(ds):
    p = prepare_inputs(ds.collar, ds.survey, ds.assay, ["Au", "Cu"], ds.lithology, BOUNDS)
    assert not p.collar.hole_id.duplicated().any()
    assert {"DH0005", "DH0007"}.isdisjoint(p.collar.hole_id)
    assert "DH0099" not in set(p.assay.hole_id)
    assert (p.assay.Au.dropna() >= 0).all()
    assert (p.survey.dip >= -90).all()
    checks = {i.check for i in p.issues}
    assert {"prepare_collar_duplicate_dropped", "prepare_interval_dropped", "prepare_interval_clipped",
            "prepare_negative_grade_to_nan", "prepare_survey_station_dropped"} <= checks
    composite(p.assay, ["Au"], 4.0)                           # no overlap left: compositing must not raise


def test_composite_refuses_overlapping_intervals(ds):
    with pytest.raises(ValueError, match="overlapping"):
        composite(ds.assay[ds.assay.hole_id == "DH0010"], ["Au"], 4.0)


# ------------------------------------------------------------------------------------------------ composites

@pytest.fixture(scope="module")
def prepared(ds):
    p = prepare_inputs(ds.collar, ds.survey, ds.assay, ["Au", "Cu"], ds.lithology, BOUNDS)
    p.assay = assign_domain(p.assay, p.domains, "lith", out_column="lith")
    return p


@pytest.mark.parametrize("length", [2.0, 3.0, 5.0, 7.0])
def test_composites_conserve_metal_and_length(prepared, length):
    comp = composite(prepared.assay, ["Au", "Cu"], length, domain_col="lith")
    a = prepared.assay
    for g in ("Au", "Cu"):
        assert metal_content(comp, g) == pytest.approx(metal_content(a, g), rel=1e-9)
    assert comp.sampled_length.sum() == pytest.approx((a["to"] - a["from"]).sum(), rel=1e-12)


def test_composites_break_at_domain_boundaries(prepared):
    comp = composite(prepared.assay, ["Au"], 5.0, domain_col="lith")
    msu = comp[(comp.hole_id == "DH0001") & (comp.lith == "MSU")]
    assert msu["from"].min() == 60.0 and msu["to"].max() == 80.0
    # no composite straddles the 60 m and 80 m contacts
    assert not ((comp["from"] < 60) & (comp["to"] > 60)).any()
    assert not ((comp["from"] < 80) & (comp["to"] > 80)).any()


def test_residual_rules():
    np.testing.assert_allclose(composite_edges(0, 12, 5, 2.5, "merge"), [0, 5, 12])
    np.testing.assert_allclose(composite_edges(0, 12, 5, 2.5, "drop"), [0, 5, 10])
    np.testing.assert_allclose(composite_edges(0, 12, 5, 2.5, "keep"), [0, 5, 10, 12])
    np.testing.assert_allclose(composite_edges(0, 13, 5, 2.5, "drop"), [0, 5, 10, 13])


def test_composite_grade_is_length_weighted_and_ignores_missing():
    iv = pd.DataFrame({"hole_id": "A", "from": [0.0, 1.0, 3.0], "to": [1.0, 3.0, 4.0], "Au": [1.0, 4.0, np.nan]})
    c = composite(iv, ["Au"], 4.0)
    assert c.Au.iloc[0] == pytest.approx((1 * 1 + 2 * 4) / 3)
    assert c.Au_length.iloc[0] == pytest.approx(3.0)


# ------------------------------------------------------------------------------------------------ top-cut

def test_topcut_removes_expected_metal():
    v = np.array([1.0, 1.0, 1.0, 1.0, 10.0])
    assert metal_removed_pct(v, 5.0) == pytest.approx(100 * 5 / 14)
    w = np.array([1.0, 1.0, 1.0, 1.0, 2.0])                 # the high value has twice the length
    assert metal_removed_pct(v, 5.0, w) == pytest.approx(100 * 10 / 24)
    np.testing.assert_allclose(apply_topcut(v, 5.0), [1, 1, 1, 1, 5])


def test_choose_cap_by_metal_loss_limit():
    v = np.array([1.0, 2.0, 3.0, 4.0, 20.0])              # total metal 30
    # cap 20 removes 0 %, cap 4 removes 16/30 = 53 %, cap 3 removes 18/30 = 60 %
    assert choose_cap(v, max_metal_loss_pct=10) == 20.0
    assert choose_cap(v, max_metal_loss_pct=55) == 4.0
    assert choose_cap(v, max_metal_loss_pct=60) == 3.0
    assert choose_cap(v, max_metal_loss_pct=100) == 1.0
    with pytest.raises(ValueError):
        choose_cap(v)


def test_topcut_table_on_composites(prepared):
    comp = composite(prepared.assay, ["Au"], 5.0, domain_col="lith")
    t = topcut_table(comp.Au, comp.length)
    assert (np.diff(t.metal_removed_pct) <= 1e-12).all()   # higher percentile -> less metal removed
    assert (t.cv_cut <= t.cv_uncut + 1e-12).all()
    cap99 = choose_cap(comp.Au, comp.length, percentile=99)
    assert cap99 == pytest.approx(t.set_index("percentile").cap[99.0])
    lp = log_probability_data(comp.Au)
    assert lp.value.is_monotonic_increasing and lp.z.is_monotonic_increasing


# ------------------------------------------------------------------------------------------------ variogram

def _spherical_field(range_: float, n: int = 700, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    """Gaussian random field with a known spherical covariance (sill 1, no nugget) at random 2-D points."""
    rng = np.random.default_rng(seed)
    xy = rng.uniform(0, 400, size=(n, 2))
    coords = np.column_stack([xy, np.zeros(n)])
    d = np.linalg.norm(coords[:, None, :] - coords[None, :, :], axis=2)
    cov = 1.0 - spherical(d, 0.0, 1.0, range_)
    np.fill_diagonal(cov, 1.0)
    chol = np.linalg.cholesky(cov + 1e-8 * np.eye(n))
    return coords, chol @ rng.standard_normal(n)


def test_spherical_fit_recovers_planted_range():
    coords, z = _spherical_field(range_=80.0)
    exp = experimental_variogram(coords, z, lag=10.0, n_lags=14)
    model = fit_spherical(exp)
    assert model.range == pytest.approx(80.0, rel=0.25)
    assert model.nugget_ratio < 0.2


def test_directional_variogram_sees_anisotropy():
    coords, z = _spherical_field(range_=80.0)
    coords[:, 1] *= 0.5                                     # squeeze north: range halves along y
    ew = fit_spherical(experimental_variogram(coords, z, 10.0, 12, azimuth=90.0, tolerance=22.5))
    ns = fit_spherical(experimental_variogram(coords, z, 5.0, 12, azimuth=0.0, tolerance=22.5))
    assert ns.range < 0.75 * ew.range


def test_spherical_model_shape():
    h = np.array([0.0, 50.0, 100.0, 200.0])
    np.testing.assert_allclose(spherical(h, 0.1, 0.9, 100.0), [0.0, 0.1 + 0.9 * 0.6875, 1.0, 1.0])


# ------------------------------------------------------------------------------------------------ IDW + validation

@pytest.fixture(scope="module")
def model(prepared):
    comp = composite(prepared.assay, ["Au"], 5.0, domain_col="lith")
    comp = desurvey_intervals(comp, prepared.collar, prepared.survey).dropna(subset=["x", "y", "z", "Au"])
    grid = BlockGrid.from_points(comp.x, comp.y, comp.z, (25.0, 25.0, 10.0), padding=25.0)
    blocks = idw_estimate(comp, grid.centres(), "Au", search=(150.0, 150.0, 30.0), min_samples=3)
    return comp, grid, blocks


def test_block_grid_geometry():
    g = BlockGrid.from_points(np.array([3.0, 47.0]), np.array([0.0, 9.0]), np.array([1.0, 2.0]), (10, 10, 5))
    assert (g.xmin, g.nx, g.ny, g.nz) == (0.0, 5, 1, 1)
    c = g.centres()
    assert len(c) == g.n_blocks and c.x.iloc[0] == 5.0 and c.x.iloc[-1] == 45.0


def test_idw_reproduces_sample_at_its_location():
    s = pd.DataFrame({"x": [0.0, 10.0], "y": [0.0, 0.0], "z": [0.0, 0.0], "Au": [1.0, 3.0]})
    b = pd.DataFrame({"x": [0.0, 5.0], "y": [0.0, 0.0], "z": [0.0, 0.0]})
    out = idw_estimate(s, b, "Au", search=(50, 50, 50), min_samples=1)
    assert out.Au.iloc[0] == pytest.approx(1.0, abs=1e-6)
    assert out.Au.iloc[1] == pytest.approx(2.0)


def test_swath_means_of_idw_track_composites(model):
    comp, _, blocks = model
    s = swath_table(comp, blocks, "Au", "z", 20.0)
    both = s[(s.composite_n >= 5) & (s.block_n >= 5)]
    assert len(both) >= 6
    assert np.corrcoef(both.composite_mean, both.block_mean)[0, 1] > 0.9
    # the mineralised band is the highest-grade elevation slice in both the data and the model
    assert both.composite_mean.idxmax() == both.block_mean.idxmax()


def test_global_mean_close_to_declustered(model):
    comp, _, blocks = model
    gm = global_mean_comparison(comp, blocks, "Au", cell_size=100.0).set_index("source")
    assert abs(gm.loc["blocks", "diff_vs_declustered_pct"]) < 25


def test_declustering_downweights_clusters():
    from geotoolkit.estimation import cell_declustering_weights

    w = cell_declustering_weights(np.array([0.0, 1.0, 2.0, 50.0]), np.zeros(4), None, 10.0)
    np.testing.assert_allclose(w / w[0], [1, 1, 1, 3])


def test_grade_tonnage_arithmetic():
    b = pd.DataFrame({"Au": [0.2, 0.6, 1.2, np.nan]})
    gt = grade_tonnage(b, "Au", block_volume=1000.0, density=2.5, cutoffs=[0.0, 0.5, 1.0, 2.0]).set_index("cutoff")
    assert gt.loc[0.5, "tonnes"] == 5000.0 and gt.loc[0.5, "grade"] == pytest.approx(0.9)
    assert gt.loc[2.0, "tonnes"] == 0.0
    assert (np.diff(gt.tonnes) <= 0).all()


# ------------------------------------------------------------------------------------------------ workflow + CLI

def test_run_from_example_config(tmp_path):
    result = run_from_config(EXAMPLE_CONFIG)
    paths = result.write(tmp_path)
    s = result.summary
    assert s["metal_composites"] == pytest.approx(s["metal_samples"], rel=1e-6)
    assert result.model is not None and result.model.range > 0
    for name in ("composites", "blocks", "swaths", "grade_tonnage", "variogram_plot", "swath_plot", "summary"):
        assert paths[name].is_file()
    assert "Competent/Qualified Person" in paths["summary"].read_text(encoding="utf-8")


def test_register_cli_adds_subcommand(tmp_path):
    import argparse

    parser = argparse.ArgumentParser()
    register_cli(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["estimation", str(EXAMPLE_CONFIG), "--out", str(tmp_path)])
    assert args.func(args) == 0
    assert (tmp_path / "blocks.csv").is_file()
