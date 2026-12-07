"""The planted NE-trending anomaly must be recovered, transforms must behave as defined, and every
multivariate result must be reproducible."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest

from geotoolkit.geochem import (
    GeochemSettings,
    audit_values,
    below_detection_mask,
    class_labels,
    classify,
    clr,
    element_ratio,
    kmeans,
    log_transform,
    make_geochem_samples,
    mean_sd_thresholds,
    pca,
    percentile_thresholds,
    planted_zone,
    plot_anomaly_map,
    plot_biplot,
    plot_ratio_map,
    plot_rgb_map,
    plot_ternary,
    replace_below_detection,
    rgb_composite,
    run_from_config,
    run_geochem,
    ternary_proportions,
)
from geotoolkit.geochem.synthetic import DETECTION_LIMITS, ELEMENTS, UNITS

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "geochem" / "config.yaml"


@pytest.fixture(scope="module")
def survey():
    return make_geochem_samples()


@pytest.fixture(scope="module")
def prepared(survey):
    return replace_below_detection(survey.samples, ELEMENTS, 0.5, DETECTION_LIMITS)


@pytest.fixture(scope="module")
def zone(survey):
    return planted_zone(survey.samples.x, survey.samples.y)


# ------------------------------------------------------------------------------------------ synthetic data


def test_synthetic_is_deterministic(survey):
    pd.testing.assert_frame_equal(survey.samples, make_geochem_samples().samples)


def test_synthetic_codes_below_detection_as_negative_dl(survey):
    s = survey.samples
    for el in ELEMENTS:
        neg = s[el][s[el] < 0]
        assert (neg == -DETECTION_LIMITS[el]).all()
    assert (s.Au < 0).mean() > 0.1            # enough below-detection gold to exercise the replacement


def test_planted_zone_is_a_small_part_of_the_area(zone):
    assert 0.04 < zone.mean() < 0.12


# ------------------------------------------------------------------------------------------------- prep


def test_replace_below_detection_half_dl():
    df = pd.DataFrame({"Au": [-2.0, 0.0, 1.0, 5.0], "Cu": [-1.0, 3.0, 0.0, 10.0]})
    out = replace_below_detection(df, ["Au", "Cu"], factor=0.5, detection_limits={"Au": 2.0})
    assert out.Au.tolist() == [1.0, 1.0, 1.0, 5.0]           # -DL, zero and < DL all become DL/2
    assert out.Cu.iloc[:2].tolist() == [0.5, 3.0]
    assert np.isnan(out.Cu.iloc[2])                          # zero without a known limit cannot be replaced
    assert df.Au.iloc[0] == -2.0                             # input untouched


def test_replace_below_detection_factor_is_configurable():
    out = replace_below_detection(pd.DataFrame({"Au": [-4.0]}), ["Au"], factor=0.25)
    assert out.Au.iloc[0] == pytest.approx(1.0)


def test_prepared_values_are_positive(prepared):
    assert (prepared[list(ELEMENTS)] > 0).all().all()


def test_below_detection_mask(survey):
    mask = below_detection_mask(survey.samples, ["Au"], DETECTION_LIMITS)
    assert mask.Au.sum() == (survey.samples.Au < 0).sum()


def test_log_transform_rejects_non_positive():
    with pytest.raises(ValueError):
        log_transform(pd.DataFrame({"Au": [1.0, -1.0]}), ["Au"])
    assert log_transform(pd.DataFrame({"Au": [10.0, 100.0]}), ["Au"]).Au.tolist() == pytest.approx([1, 2])


def test_clr_rows_sum_to_zero(prepared):
    c = clr(prepared, ELEMENTS)
    assert np.abs(c.sum(axis=1)).max() < 1e-10


def test_clr_matches_definition():
    df = pd.DataFrame({"A": [1.0], "B": [10.0], "C": [100.0]})
    assert clr(df, ["A", "B", "C"]).iloc[0].tolist() == pytest.approx(np.log([0.1, 1.0, 10.0]))


def test_audit_reports_missing_column_and_bdl_share(survey):
    issues = audit_values(survey.samples, ["Au", "Mo"], DETECTION_LIMITS, max_bdl_fraction=0.2)
    checks = {(i.check, i.severity) for i in issues}
    assert ("element_column_missing", "error") in checks
    assert ("element_below_detection", "warning") in checks       # about a third of Au is below detection


# --------------------------------------------------------------------------------------------- anomalies


def test_percentile_thresholds_increase(prepared):
    th = percentile_thresholds(prepared.Au, (75, 90, 95, 98), "Au", "ppb")
    assert list(th.values) == sorted(th.values)
    assert th.names == ("P75", "P90", "P95", "P98")


@pytest.mark.parametrize("element", ["Au", "As", "Ag"])
def test_percentile_anomaly_recovers_planted_zone(prepared, zone, element):
    th = percentile_thresholds(prepared[element], (75, 90, 95, 98))
    anomalous = classify(prepared[element], th) >= 3            # at or above P95
    assert zone[anomalous].mean() > 0.75                         # anomalies sit in the planted zone ...
    assert anomalous[zone].mean() > 0.4                          # ... and outline a large part of it
    assert zone[anomalous].mean() > 5 * zone.mean()              # far above the zone's share of samples


def test_mean_sd_anomaly_recovers_planted_zone(prepared, zone):
    th = mean_sd_thresholds(prepared.Au, (1, 2, 3), "Au", "ppb")
    logs = np.log10(prepared.Au)
    assert th.values[1] == pytest.approx(10 ** (logs.mean() + 2 * logs.std(ddof=1)))
    anomalous = classify(prepared.Au, th) >= 2                   # above mean + 2 SD
    assert zone[anomalous].mean() > 0.85


def test_classify_and_labels():
    th = percentile_thresholds(np.arange(1, 101, dtype=float), (50, 90), "Cu", "ppm")
    assert classify([1.0, th.values[0], 95.0, np.nan], th).tolist() == [0, 1, 2, -1]
    labels = class_labels(th)
    assert len(labels) == 3 and all("ppm" in lab for lab in labels)


def test_thresholds_reject_unreplaced_codes():
    with pytest.raises(ValueError):
        percentile_thresholds([-2.0, 1.0, 3.0])


# ---------------------------------------------------------------------------------------- ratios and RGB


def test_ratio_and_rgb(prepared):
    r = element_ratio(prepared, "As", "Cu")
    assert r.name == "As/Cu" and (r > 0).all()
    rgb = rgb_composite(prepared, ["Au", "As", "Zn"])
    assert rgb.shape == (len(prepared), 3) and rgb.min() >= 0 and rgb.max() <= 1
    assert np.allclose(ternary_proportions(rgb).sum(axis=1), 1.0)


def test_rgb_red_channel_highest_in_zone(prepared, zone):
    rgb = rgb_composite(prepared, ["Au", "As", "Zn"])
    assert rgb[zone, 0].mean() > rgb[~zone, 0].mean() + 0.3


# ------------------------------------------------------------------------------------------ multivariate


def test_pca_explained_variance_sums_to_one(prepared):
    res = pca(clr(prepared, ELEMENTS))
    assert res.explained_variance_ratio.sum() == pytest.approx(1.0)
    assert res.explained_variance_ratio.iloc[-1] < 1e-10           # clr data have rank D - 1
    loadings = res.loadings.to_numpy()
    assert np.allclose(loadings.T @ loadings, np.eye(len(ELEMENTS)), atol=1e-10)


def test_pca_scores_reconstruct_data(prepared):
    data = clr(prepared, ELEMENTS)
    res = pca(data)
    back = res.scores.to_numpy() @ res.loadings.to_numpy().T + res.mean.to_numpy()
    assert np.allclose(back, data.to_numpy())


def test_pca_separates_base_metals_from_gold_pathfinders(prepared):
    load = pca(clr(prepared, ELEMENTS)).loadings
    pc1 = load.PC1
    assert np.sign(pc1.Cu) == np.sign(pc1.Zn) != np.sign(pc1.Pb)     # mapped units: Cu-Zn vs Pb


def test_kmeans_is_deterministic(prepared):
    data = clr(prepared, ELEMENTS)
    a, b = kmeans(data, 4, seed=3), kmeans(data, 4, seed=3)
    assert np.array_equal(a.labels, b.labels) and a.inertia == b.inertia
    assert list(a.sizes) == sorted(a.sizes, reverse=True)           # labels ordered by cluster size


def test_kmeans_recovers_mapped_units(survey, prepared):
    labels = kmeans(clr(prepared, ELEMENTS), 2, seed=1).labels
    agreement = pd.crosstab(labels, survey.samples.geology).max(axis=1).sum() / len(labels)
    assert agreement > 0.9


def test_kmeans_two_blobs():
    rng = np.random.default_rng(0)
    x = np.vstack([rng.normal(0, 0.1, (50, 2)), rng.normal(5, 0.1, (30, 2))])
    res = kmeans(x, 2, seed=0)
    assert sorted(res.sizes) == [30, 50] and res.labels[0] == 0


def test_kmeans_rejects_nan():
    with pytest.raises(ValueError):
        kmeans(np.array([[1.0, np.nan], [0.0, 1.0]]), 1)


# -------------------------------------------------------------------------------------- figures / workflow


def test_plots_return_figures(prepared):
    s = prepared
    th = percentile_thresholds(s.Au, element="Au", unit="ppb")
    rgb = rgb_composite(s, ["Au", "As", "Zn"])
    res = pca(clr(s, ELEMENTS))
    figs = [plot_anomaly_map(s.x, s.y, s.Au, th), plot_ratio_map(s.x, s.y, element_ratio(s, "As", "Cu"), "As/Cu"),
            plot_rgb_map(s.x, s.y, rgb, ["Au", "As", "Zn"]), plot_ternary(rgb, ["Au", "As", "Zn"]),
            plot_biplot(res)]
    assert all(len(f.axes) >= 1 for f in figs)
    legend = figs[0].axes[0].get_legend()
    assert "ppb" in legend.get_title().get_text()


def test_run_geochem_in_memory(survey, zone):
    settings = GeochemSettings(ELEMENTS, UNITS, DETECTION_LIMITS, anomaly_elements=("Au",), n_clusters=3, seed=2)
    result = run_geochem(survey.samples, settings)
    s = result.samples
    assert {"Au_class", "PC1", "cluster", "clr_Au"} <= set(s.columns)
    assert zone[s.Au_class.to_numpy() >= 3].mean() > 0.75


def test_run_from_example_config(tmp_path):
    result = run_from_config(EXAMPLE_CONFIG)
    paths = result.write(tmp_path)
    assert not [i for i in result.issues if i.severity == "error"]
    assert paths["anomaly_Au"].stat().st_size > 0 and paths["pca_biplot"].exists()
    assert pd.read_csv(paths["thresholds"]).shape[0] == 12               # 3 elements x 4 percentiles
    variance = pd.read_csv(paths["pca_variance"])
    assert variance.explained.sum() == pytest.approx(1.0)


def test_cli_registration(tmp_path):
    import argparse

    from geotoolkit.geochem.cli import register_cli

    parser = argparse.ArgumentParser()
    register_cli(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["geochem", str(EXAMPLE_CONFIG), "--out", str(tmp_path), "--no-figures"])
    assert args.func(args) == 0
    assert (tmp_path / "samples_prepared.csv").exists()
