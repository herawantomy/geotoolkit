"""DSGA must recover the planted ore-shoot orientation and shape, and its orientation maths must be exact."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest

from geotoolkit.dsga import (
    DSGASettings,
    ShootGeometry,
    angle_between_lines,
    angle_between_planes,
    angle_line_to_plane,
    bootstrap_orientation,
    compare_with_structures,
    decluster_weights,
    equal_area_xy,
    flinn_k,
    great_circle,
    line_in_plane,
    line_to_vector,
    make_ore_shoot,
    pitch,
    plane_to_pole,
    plot_projections,
    plot_stereonet,
    pole_to_plane,
    run_dsga,
    run_from_config,
    select_high_grade,
    shape_class,
    vector_to_line,
    weighted_pca,
)

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "dsga" / "config.yaml"
TOLERANCE = 3.0          # degrees


@pytest.fixture(scope="module")
def shoot():
    return make_ore_shoot()


@pytest.fixture(scope="module")
def result(shoot):
    return run_dsga(shoot.composites, DSGASettings(decluster_cell=25.0, n_bootstrap=100, seed=1))


# ------------------------------------------------------------------------------------------- orientation


def test_line_vector_round_trip():
    for trend, plunge in [(0, 0.5), (45, 30), (135, 60), (270, 89), (359, 10)]:
        t, p = vector_to_line(line_to_vector(trend, plunge))
        assert (t, p) == pytest.approx((trend, plunge), abs=1e-9)


def test_vector_folded_to_lower_hemisphere():
    assert vector_to_line(np.array([0.0, 1.0, 1.0])) == pytest.approx((180.0, 45.0))


def test_pole_plane_round_trip():
    assert plane_to_pole(135, 60) == (315, 30)
    assert pole_to_plane(315, 30) == (135, 60)


def test_angles():
    assert angle_between_lines((90, 0), (270, 0)) == pytest.approx(0.0, abs=1e-6)      # axial
    assert angle_between_lines((0, 0), (90, 0)) == pytest.approx(90.0)
    assert angle_between_planes((135, 60), (315, 30)) == pytest.approx(90.0)
    assert angle_line_to_plane((135, 60), (135, 60)) == pytest.approx(0.0, abs=1e-6)   # dip line in plane


def test_line_in_plane_lies_in_plane_with_requested_plunge():
    for side in ("strike", "antistrike"):
        trend, plunge = line_in_plane(135, 60, 30, side)
        assert plunge == 30
        assert angle_line_to_plane((trend, plunge), (135, 60)) == pytest.approx(0.0, abs=1e-6)
    assert line_in_plane(135, 60, 60) == pytest.approx((135.0, 60.0))                   # full dip = dip line
    with pytest.raises(ValueError):
        line_in_plane(135, 60, 70)


def test_pitch():
    assert pitch((45, 0), (135, 60)) == pytest.approx(0.0, abs=1e-6)         # strike line
    assert pitch((135, 60), (135, 60)) == pytest.approx(90.0)                 # dip line
    # the same strike line pointing the other way must not wrap to 180 (platform-dependent rounding)
    assert pitch((225, 0), (135, 60)) == pytest.approx(0.0, abs=1e-6)
    assert 0.0 <= pitch((45, 1e-12), (135, 60)) < 180.0


def test_equal_area_projection():
    assert np.allclose(equal_area_xy(0, 90), (0, 0))
    assert np.allclose(equal_area_xy(90, 0), (1, 0))
    x, y = great_circle(90, 90)                                               # vertical N-S plane
    assert np.allclose(x, 0, atol=1e-12) and np.allclose(np.abs(y[[0, -1]]), 1)


# --------------------------------------------------------------------------------------------- weights


def test_decluster_weights_regular_grid_are_equal():
    g = np.stack(np.meshgrid(np.arange(5.0), np.arange(5.0), np.arange(5.0)), -1).reshape(-1, 3) * 10 + 5
    assert np.allclose(decluster_weights(g, 10.0), 1.0)


def test_decluster_weights_downweight_clusters():
    pts = np.array([[0.5, 0.5, 0.5], [0.6, 0.5, 0.5], [0.7, 0.5, 0.5], [5.5, 5.5, 5.5]])
    w = decluster_weights(pts, 1.0)
    assert w[:3] == pytest.approx([2 / 3] * 3) and w[3] == pytest.approx(2.0)   # 1/3 and 1, scaled to mean 1
    assert w.mean() == pytest.approx(1.0)


def test_decluster_rejects_bad_cell():
    with pytest.raises(ValueError):
        decluster_weights(np.zeros((3, 3)), 0.0)


# ------------------------------------------------------------------------------------------ shape tools


def test_flinn_k_and_shape_class():
    assert flinn_k([16.0, 4.0, 2.25]) == pytest.approx((2 - 1) / (2 / 1.5 - 1))
    assert shape_class(flinn_k([100.0, 4.0, 1.0])) == "prolate"
    assert shape_class(flinn_k([100.0, 64.0, 1.0])) == "oblate"
    assert shape_class(1.0) == "triaxial"


def test_weighted_pca_on_known_ellipsoid():
    rng = np.random.default_rng(0)
    local = rng.normal(size=(5000, 3)) * [100.0, 30.0, 5.0]
    geom = ShootGeometry()
    xyz = local @ geom.axes.T
    res = weighted_pca(xyz)
    assert angle_between_lines(res.long_axis, geom.long_axis) < 1.0
    assert angle_between_planes(res.plane, geom.plane) < 1.0


def test_high_grade_selection(shoot):
    hg, threshold = select_high_grade(shoot.composites, percentile=90)
    assert (hg.grade >= threshold).all()
    assert len(hg) == pytest.approx(0.1 * len(shoot.composites), rel=0.05)
    inside = shoot.geometry.radius(hg[["x", "y", "z"]].to_numpy()) < 1.0
    assert inside.mean() > 0.9


# --------------------------------------------------------------------------------- recovery of the shoot


def test_synthetic_geometry_is_consistent():
    geom = ShootGeometry()
    assert geom.long_axis[1] == pytest.approx(30.0)
    assert angle_line_to_plane(geom.long_axis, geom.plane) == pytest.approx(0.0, abs=1e-6)
    assert np.allclose(geom.axes.T @ geom.axes, np.eye(3))


def test_synthetic_is_deterministic(shoot):
    pd.testing.assert_frame_equal(shoot.composites, make_ore_shoot().composites)


def test_recovers_shoot_axis(result, shoot):
    assert angle_between_lines(result.shape.long_axis, shoot.geometry.long_axis) < TOLERANCE
    assert result.shape.long_axis[1] == pytest.approx(30.0, abs=TOLERANCE)


def test_recovers_host_plane(result, shoot):
    assert angle_between_planes(result.shape.plane, shoot.geometry.plane) < TOLERANCE
    dd, dip = result.shape.plane
    assert dd == pytest.approx(135.0, abs=TOLERANCE) and dip == pytest.approx(60.0, abs=TOLERANCE)


def test_recovers_prolate_shape(result):
    assert result.shape.flinn_k > 1.25 and result.shape.shape == "prolate"


def test_recovers_oblate_lens():
    geom = ShootGeometry(semi_axes=(150.0, 120.0, 15.0))
    res = run_dsga(make_ore_shoot(geom).composites, DSGASettings(n_bootstrap=0))
    assert res.shape.shape == "oblate"
    assert angle_between_planes(res.shape.plane, geom.plane) < TOLERANCE


def test_recovers_other_orientation():
    geom = ShootGeometry(dip_direction=250.0, dip=45.0, plunge=20.0, side="antistrike")
    res = run_dsga(make_ore_shoot(geom).composites, DSGASettings(n_bootstrap=0))
    assert angle_between_lines(res.shape.long_axis, geom.long_axis) < TOLERANCE
    assert angle_between_planes(res.shape.plane, geom.plane) < TOLERANCE


def test_declustering_reduces_infill_bias(result, shoot):
    centre = np.asarray(shoot.geometry.centre)
    raw_error = np.linalg.norm(result.raw_shape.centroid - centre)
    declustered_error = np.linalg.norm(result.shape.centroid - centre)
    assert declustered_error < 0.75 * raw_error


def test_bootstrap_cones_are_small_and_reproducible(result):
    hg = result.high_grade
    xyz, w = hg[["x", "y", "z"]].to_numpy(), hg.weight.to_numpy()
    cones = bootstrap_orientation(xyz, w, n=50, seed=4)
    assert cones == bootstrap_orientation(xyz, w, n=50, seed=4)
    assert cones["long_axis_cone"] < 5 and cones["pole_cone"] < 8
    assert cones["flinn_k_low"] > 1.0                      # prolate at 95 % confidence


def test_compare_with_structures(result):
    table = compare_with_structures(result.shape, {"S0": (135, 60), "fault": (250, 70)}, {"F1": (64.5, 30)})
    s0 = table.set_index("structure").loc["S0"]
    assert s0.angle_to_grade_plane < TOLERANCE and s0.angle_to_shoot_axis < TOLERANCE
    assert table.set_index("structure").loc["F1"].angle_to_shoot_axis < TOLERANCE
    assert table.set_index("structure").loc["fault"].angle_to_grade_plane > 45


# ----------------------------------------------------------------------------------- figures / workflow


def test_plots_return_figures(result):
    st = plot_stereonet(result.shape, {"S0": (135, 60)}, {"F1": (65, 30)})
    pr = plot_projections(result.composites, result.shape, result.threshold, unit="g/t")
    assert len(st.axes) == 1 and len(pr.axes) >= 2


def test_run_from_example_config(tmp_path):
    res = run_from_config(EXAMPLE_CONFIG)
    paths = res.write(tmp_path)
    summary = pd.read_csv(paths["summary"])
    assert list(summary.weighting) == ["declustered", "raw"]
    assert summary["shape"].iloc[0] == "prolate"
    assert paths["stereonet"].exists() and paths["projections"].exists()
    assert len(pd.read_csv(paths["comparison"])) == 5


def test_missing_columns_raise():
    with pytest.raises(ValueError):
        run_dsga(pd.DataFrame({"x": [0.0], "y": [0.0]}))


def test_cli_registration(tmp_path):
    import argparse

    from geotoolkit.dsga.cli import register_cli

    parser = argparse.ArgumentParser()
    register_cli(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["dsga", str(EXAMPLE_CONFIG), "--out", str(tmp_path), "--no-figures"])
    assert args.func(args) == 0
    assert (tmp_path / "summary.csv").exists()


def test_structures_file_adds_mapped_fault_sets(tmp_path):
    import shutil

    import yaml

    from geotoolkit.common import ConfigError
    from geotoolkit.dsga.workflow import merge_structures

    cfg = yaml.safe_load(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    shutil.copy(EXAMPLE_CONFIG.parent / cfg["composites"], tmp_path / "composites.csv")
    (tmp_path / "faults.yaml").write_text(
        "structures:\n  planes:\n    major_transverse_045: [135, 90]\n    late_fault: [0, 10]\n", encoding="utf-8")
    cfg.update(composites="composites.csv", structures_file="faults.yaml", bootstrap=20)
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    res = run_from_config(tmp_path / "config.yaml")
    names = set(res.comparison["structure"]) if "structure" in res.comparison else set(res.comparison.iloc[:, 0])
    assert "major_transverse_045" in names
    merged = merge_structures({"planes": {"late_fault": [0, 10]}}, {"planes": {"late_fault": [250, 70]}})
    assert merged["planes"]["late_fault"] == [250, 70] and merged["lines"] == {}
    with pytest.raises(ConfigError):
        merge_structures({"structures": {}})
