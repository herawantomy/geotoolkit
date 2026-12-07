"""Edge cases and bad input: every module must fail clearly (DataError / ConfigError / an Issue), not obscurely.

All data are small synthetic tables built in the tests.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from geotoolkit.common import (
    ConfigError,
    DataError,
    duplicated_values,
    load_config,
    require_columns,
    require_numeric,
    require_rows,
    resolve,
)
from geotoolkit.drillhole_qc import (
    check_collar_bounds,
    check_collar_duplicates,
    check_grade_values,
    check_interval_geometry,
    check_survey_ranges,
    load_table,
    validate_tables,
)
from geotoolkit.dsga import (
    DSGASettings,
    bootstrap_orientation,
    flinn_k,
    run_dsga,
    select_high_grade,
    weighted_pca,
)
from geotoolkit.estimation import (
    BlockGrid,
    choose_cap,
    composite,
    desurvey_intervals,
    experimental_variogram,
    fit_spherical,
    global_mean_comparison,
    idw_estimate,
    prepare_inputs,
    run_workflow,
    swath_table,
    weighted_percentile,
)
from geotoolkit.geochem import (
    GeochemSettings,
    audit_values,
    clr,
    element_ratio,
    log_transform,
    mean_sd_thresholds,
    pca,
    percentile_thresholds,
    replace_below_detection,
    run_geochem,
)
from geotoolkit.mining_io import (
    Grid,
    analyse_xyz_grid,
    check_file,
    check_grid,
    check_xyz_grid,
    read_ascii_grid,
    read_dxf,
    read_obj,
    read_tsurf,
)
from geotoolkit.qaqc import (
    blank_results,
    check_assay_sample_ids,
    check_crm,
    crm_bias,
    crm_results,
    duplicate_pairs,
    prepare_table,
    run_qaqc,
)

# ------------------------------------------------------------------------------------------------ helpers


def _collar(holes=("DH1",), z=500.0):
    return pd.DataFrame({"hole_id": list(holes), "x": [2000.0 + 10 * i for i in range(len(holes))],
                         "y": [6000.0] * len(holes), "z": [z] * len(holes), "max_depth": [50.0] * len(holes)})


def _assay(hole="DH1", n=10, grade=None):
    frm = np.arange(n, dtype=float) * 2.0
    return pd.DataFrame({"hole_id": hole, "from": frm, "to": frm + 2.0,
                         "Au": grade if grade is not None else np.linspace(0.1, 2.0, n)})


def _qaqc(**extra):
    base = {"batch": ["B1", "B1"], "qc_type": ["CRM", "CRM"], "qc_name": ["STD-A", "STD-A"],
            "sample_id": ["Q1", "Q2"], "parent_id": [None, None], "Au": [1.0, 1.05]}
    base.update(extra)
    return pd.DataFrame(base)


def _standards(sd=0.05, certified=1.0, name="STD-A"):
    return pd.DataFrame({"qc_name": [name], "element": ["Au"], "certified": [certified], "sd": [sd]})


# ================================================================================================ common


def test_data_error_and_config_error_are_value_errors():
    assert issubclass(DataError, ValueError) and issubclass(ConfigError, ValueError)


def test_require_columns_names_every_missing_column():
    with pytest.raises(DataError, match="missing required columns: y, z"):
        require_columns(pd.DataFrame({"x": [1]}), ["x", "y", "z"], "collar")


def test_require_columns_rejects_non_frame():
    with pytest.raises(DataError, match="must be a pandas DataFrame"):
        require_columns([1, 2], ["x"], "collar")


def test_require_rows_on_empty_frame():
    with pytest.raises(DataError, match="is empty"):
        require_rows(pd.DataFrame(), "assay")


def test_require_numeric_explains_below_detection_text():
    df = pd.DataFrame({"Au": ["0.5", "<0.01", None]})
    with pytest.raises(DataError, match=r"'<0.01'.*-0\.01"):
        require_numeric(df, ["Au"], "assay")
    require_numeric(pd.DataFrame({"Au": ["0.5", None]}), ["Au"])          # numbers stored as text are fine


def test_duplicated_values_ignores_nan():
    assert duplicated_values(pd.Series(["A", "B", "A", None, None])) == ["A"]


@pytest.mark.parametrize("text, match", [
    ("a: [1, 2\n", "not valid YAML"),
    ("- just\n- a list\n", "must be a mapping"),
    ("tables:\n", "no value for required keys: tables"),
    ("other: 1\n", "missing required keys: tables"),
])
def test_load_config_bad_files(tmp_path, text, match):
    p = tmp_path / "cfg.yaml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        load_config(p, required=("tables",))


def test_load_config_missing_and_non_utf8(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")
    p = tmp_path / "latin.yaml"
    p.write_bytes(b"name: \xe9\xff\n")
    with pytest.raises(ConfigError, match="not UTF-8"):
        load_config(p)


def test_resolve_empty_value_and_config_without_base(tmp_path):
    with pytest.raises(ConfigError, match="no value"):
        resolve({"_base": tmp_path}, None)
    assert resolve({}, "a.csv").name == "a.csv"


# ================================================================================================ drillhole_qc


@pytest.mark.parametrize("func, args", [
    (check_collar_duplicates, (pd.DataFrame({"x": [1.0]}),)),
    (check_survey_ranges, (pd.DataFrame({"hole_id": ["A"], "depth": [0.0]}),)),
    (check_interval_geometry, (pd.DataFrame({"hole_id": ["A"], "from": [0.0]}), "assay")),
])
def test_drillhole_checks_missing_columns(func, args):
    with pytest.raises(DataError, match="missing required columns"):
        func(*args)


def test_drillhole_checks_on_empty_tables_return_no_issues():
    empty_collar = _collar(holes=())
    empty_survey = pd.DataFrame(columns=["hole_id", "depth", "azimuth", "dip"])
    empty_assay = pd.DataFrame(columns=["hole_id", "from", "to", "Au"])
    res = validate_tables(empty_collar, empty_survey, {"assay": empty_assay}, elements=("Au",))
    assert res.count() == 0


def test_duplicate_hole_ids_are_errors():
    found = check_collar_duplicates(_collar(holes=("DH1", "DH1", "DH2")))
    assert [(i.check, i.hole_id, i.severity) for i in found] == [("collar_duplicate", "DH1", "error")]


def test_zero_length_interval_is_flagged():
    df = pd.DataFrame({"hole_id": ["A", "A"], "from": [0.0, 2.0], "to": [2.0, 2.0]})
    assert [i.check for i in check_interval_geometry(df, "assay")] == ["interval_from_ge_to"]


def test_text_depths_raise():
    df = pd.DataFrame({"hole_id": ["A"], "from": ["0"], "to": ["two"]})
    with pytest.raises(DataError, match="'two'"):
        check_interval_geometry(df, "assay")


def test_text_grades_give_issue_not_crash():
    assay = pd.DataFrame({"hole_id": ["A", "A"], "Au": ["<0.01", "0.5"], "Cu": ["0.2", "-0.1"]})
    found = check_grade_values(assay, ["Au", "Cu"])
    assert [(i.check, i.severity) for i in found] == [("grade_non_numeric", "error"), ("grade_negative", "error")]
    assert "<0.01" in found[0].message


def test_nan_only_grade_column_gives_no_issue():
    assay = pd.DataFrame({"hole_id": ["A", "A"], "Au": [np.nan, np.nan]})
    assert check_grade_values(assay, ["Au"], {"Au": 100}) == []


def test_bounds_with_missing_keys():
    with pytest.raises(ConfigError, match="ymax"):
        check_collar_bounds(_collar(), {"xmin": 0, "xmax": 1, "ymin": 0})


def test_load_table_empty_file(tmp_path):
    p = tmp_path / "collar.csv"
    p.write_text("", encoding="utf-8")
    with pytest.raises(DataError, match="empty"):
        load_table(p, "collar")
    p.write_text("hole_id,x\nA,1\n", encoding="utf-8")
    with pytest.raises(DataError, match="missing columns: y, z, max_depth"):
        load_table(p, "collar")


# ================================================================================================ qaqc


def test_crm_without_certificate_is_error_issue():
    res = crm_results(_qaqc(), _standards(name="OTHER"), ["Au"])
    issues = check_crm(res)
    assert [(i.check, i.severity) for i in issues] == [("crm_no_standard", "error")]
    assert "missing standard certificate" in issues[0].message


def test_crm_with_empty_standards_table_is_error_issue():
    std = pd.DataFrame(columns=["qc_name", "element", "certified", "sd"])
    issues = check_crm(crm_results(_qaqc(), std, ["Au"]))
    assert {i.check for i in issues} == {"crm_no_standard"}


@pytest.mark.parametrize("sd", [0.0, -0.1, np.nan])
def test_crm_with_invalid_sd_is_error_not_infinite_z(sd):
    res = crm_results(_qaqc(), _standards(sd=sd), ["Au"])
    assert set(res.status) == {"invalid_sd"} and res.z.isna().all()
    issues = check_crm(res)
    assert [(i.check, i.severity) for i in issues] == [("crm_invalid_sd", "error")]
    assert crm_bias(res).empty


def test_crm_zero_certified_value_has_no_infinite_bias():
    res = crm_results(_qaqc(Au=[0.0, 0.01]), _standards(certified=0.0, sd=0.01), ["Au"])
    assert crm_bias(res)["bias_pct"].isna().all()


def test_standards_with_duplicate_certificates_raise():
    std = pd.concat([_standards(), _standards(sd=0.07)], ignore_index=True)
    with pytest.raises(DataError, match="STD-A Au"):
        crm_results(_qaqc(), std, ["Au"])


def test_qaqc_text_results_raise():
    with pytest.raises(DataError, match="'<0.01'"):
        crm_results(_qaqc(Au=["1.0", "<0.01"]), _standards(), ["Au"])


@pytest.mark.parametrize("dl", [0.0, -0.005, "abc"])
def test_blank_bad_detection_limit(dl):
    q = _qaqc(qc_type=["BLANK", "BLANK"], qc_name=["BLK", "BLK"])
    with pytest.raises(DataError, match="detection limits must be positive"):
        blank_results(q, ["Au"], {"Au": dl})


def test_qaqc_missing_columns():
    with pytest.raises(DataError, match="qc_type"):
        crm_results(pd.DataFrame({"batch": ["B1"]}), _standards(), ["Au"])
    with pytest.raises(DataError, match="missing columns: sd"):
        prepare_table(pd.DataFrame({"qc_name": ["A"], "element": ["Au"], "certified": [1.0]}), "standards")


def test_duplicate_assay_sample_ids_are_reported():
    assay = pd.DataFrame({"sample_id": ["S1", "S1", "S2"], "Au": [1.0, 2.0, 3.0]})
    issues = check_assay_sample_ids(assay)
    assert [(i.check, i.severity, i.details["sample_id"]) for i in issues] == [
        ("assay_duplicate_sample_id", "error", "S1")]
    q = _qaqc(qc_type=["FDUP", "FDUP"], parent_id=["S1", "S2"])
    pairs = duplicate_pairs(q, assay, ["Au"], ["FDUP"])
    assert pairs.original.tolist() == [1.0, 3.0]                                  # first row is used


def test_run_qaqc_empty_qaqc_table():
    q = pd.DataFrame(columns=["batch", "qc_type", "qc_name", "sample_id", "parent_id", "Au"])
    res = run_qaqc(q, _standards(), None, elements=["Au"], detection_limits={"Au": 0.005})
    assert res.count() == 0 and res.batches.empty


def test_run_qaqc_rejects_no_elements():
    with pytest.raises(DataError, match="no elements"):
        run_qaqc(_qaqc(), _standards(), None, elements=[], detection_limits={})
    with pytest.raises(DataError, match="none of the elements"):
        run_qaqc(_qaqc(), _standards(), None, elements=["Pt"], detection_limits={})


def test_run_qaqc_reports_duplicate_parent_ids():
    q = _qaqc(qc_type=["FDUP", "FDUP"], parent_id=["S1", "S1"])
    assay = pd.DataFrame({"sample_id": ["S1", "S1"], "Au": [1.0, 1.0]})
    res = run_qaqc(q, _standards(), assay, elements=["Au"], detection_limits={"Au": 0.005})
    assert "assay_duplicate_sample_id" in {i.check for i in res.issues}


# ================================================================================================ geochem


def _samples(n=30, seed=1):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"x": rng.uniform(0, 100, n), "y": rng.uniform(0, 100, n),
                         "Au": rng.lognormal(1, 1, n), "As": rng.lognormal(2, 1, n), "Cu": rng.lognormal(3, 1, n)})


@pytest.mark.parametrize("func", [log_transform, clr, lambda df, els: replace_below_detection(df, els)])
def test_geochem_transforms_missing_columns(func):
    with pytest.raises(DataError, match="missing required columns: Zn"):
        func(_samples(), ["Au", "Zn"])


@pytest.mark.parametrize("func", [log_transform, clr, lambda df, els: replace_below_detection(df, els)])
def test_geochem_transforms_text_values(func):
    df = _samples().astype({"Au": object})
    df.loc[0, "Au"] = "<0.01"
    with pytest.raises(DataError, match="convert text codes"):
        func(df, ["Au", "As"])


def test_audit_values_flags_text_and_all_missing():
    df = _samples().astype({"Au": object})
    df.loc[0, "Au"] = "<2"
    df["As"] = np.nan
    issues = {i.check: i.severity for i in audit_values(df, ["Au", "As", "Cu"])}
    assert issues["element_non_numeric"] == "error" and issues["element_all_missing"] == "error"
    result = run_geochem(df, GeochemSettings(elements=("Au", "As", "Cu")))
    assert result.pca is None and not result.thresholds                         # stopped before thresholds


def test_run_geochem_empty_table():
    with pytest.raises(DataError, match="empty"):
        run_geochem(_samples().iloc[:0], GeochemSettings(elements=("Au",)))


@pytest.mark.parametrize("values, match", [
    ([np.nan, np.nan], "no finite values"),
    ([1.0, 0.0, 2.0], "positive values"),
    (["a", "b"], "must be numbers"),
])
def test_thresholds_bad_values(values, match):
    with pytest.raises(DataError, match=match):
        percentile_thresholds(values)


def test_mean_sd_threshold_needs_two_values():
    with pytest.raises(DataError, match="at least two"):
        mean_sd_thresholds([5.0])


def test_pca_zero_variance_raises():
    with pytest.raises(DataError, match="zero total variance"):
        pca(pd.DataFrame({"a": [1.0, 1.0, 1.0], "b": [2.0, 2.0, 2.0]}))


def test_pca_too_few_rows_and_bad_components():
    with pytest.raises(DataError, match="at least two complete rows"):
        pca(pd.DataFrame({"a": [1.0, np.nan], "b": [1.0, 2.0]}))
    with pytest.raises(DataError, match="n_components"):
        pca(pd.DataFrame({"a": [1.0, 2.0, 4.0], "b": [3.0, 1.0, 2.0]}), n_components=5)


def test_pca_rank_deficient_is_graceful():
    # clr rows sum to zero and there are more elements than samples: rank is limited, PCA still works
    df = _samples(n=3)
    res = pca(clr(df, ["Au", "As", "Cu"]))
    assert res.eigenvalues.iloc[-1] == pytest.approx(0.0, abs=1e-12)
    assert res.explained_variance_ratio.sum() == pytest.approx(1.0)
    const = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "b": [5.0] * 4})          # constant column
    assert pca(const, standardise=True).explained_variance_ratio.iloc[0] == pytest.approx(1.0)


def test_element_ratio_text_and_missing():
    df = _samples().astype({"Cu": object})
    df.loc[1, "Cu"] = "n.a."
    with pytest.raises(DataError, match="'n.a.'"):
        element_ratio(df, "As", "Cu")
    with pytest.raises(DataError, match="Zn"):
        element_ratio(_samples(), "As", "Zn")


# ================================================================================================ dsga


def _cloud(n=60, seed=3):
    rng = np.random.default_rng(seed)
    return rng.normal(size=(n, 3)) * [30.0, 10.0, 3.0] + [2000.0, 6000.0, 300.0]


def _composites(n=200, seed=4):
    rng = np.random.default_rng(seed)
    xyz = _cloud(n, seed)
    return pd.DataFrame({"x": xyz[:, 0], "y": xyz[:, 1], "z": xyz[:, 2], "grade": rng.lognormal(0, 1, n)})


def test_weighted_pca_too_few_points():
    with pytest.raises(DataError, match="at least 4 points"):
        weighted_pca(_cloud()[:3])


@pytest.mark.parametrize("xyz, match", [
    (np.tile([1.0, 2.0, 3.0], (6, 1)), "same position"),
    (np.outer(np.arange(6.0), [1.0, 2.0, -1.0]), "one line"),
    (np.vstack([_cloud()[:5], [np.nan, 0, 0]]), "NaN"),
])
def test_weighted_pca_degenerate_clouds(xyz, match):
    with pytest.raises(DataError, match=match):
        weighted_pca(xyz)


def test_weighted_pca_nan_weights():
    w = np.ones(60)
    w[0] = np.nan
    with pytest.raises(DataError, match="weights"):
        weighted_pca(_cloud(), w)


def test_planar_cloud_is_a_perfect_sheet():
    rng = np.random.default_rng(0)
    pts = np.column_stack([rng.normal(0, 30, 50), rng.normal(0, 10, 50), np.zeros(50)])
    shape = weighted_pca(pts)
    assert shape.flinn_k == 0.0 and shape.shape == "oblate"
    assert shape.plane[1] == pytest.approx(0.0, abs=1e-6)                    # horizontal plane
    assert flinn_k([4.0, 0.0, 0.0]) == float("inf")                            # a rod


def test_bootstrap_with_degenerate_resamples_is_graceful():
    pts = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]], dtype=float)
    res = bootstrap_orientation(pts, n=30, seed=1)
    assert res["n_bootstrap"] == 30 and np.isfinite(res["long_axis_cone"])


def test_run_dsga_too_few_high_grade_points():
    comps = _composites(n=20)
    with pytest.raises(DataError, match="at least 4 - lower high_grade_percentile"):
        run_dsga(comps, DSGASettings(percentile=95, n_bootstrap=0))


@pytest.mark.parametrize("mutate, match", [
    (lambda d: d.iloc[:0], "empty"),
    (lambda d: d.assign(grade=np.nan), "no composite has all of"),
    (lambda d: d.assign(grade=["<0.01"] + [1.0] * (len(d) - 1)), "'<0.01'"),
    (lambda d: d.drop(columns=["z"]), "missing required columns: z"),
])
def test_run_dsga_bad_composites(mutate, match):
    with pytest.raises(DataError, match=match):
        run_dsga(mutate(_composites()), DSGASettings(n_bootstrap=0))


def test_select_high_grade_missing_column():
    with pytest.raises(DataError, match="Au"):
        select_high_grade(_composites(), "Au")


# ================================================================================================ estimation


def test_composite_single_interval():
    comps = composite(_assay(n=1), ["Au"], length=2.0)
    assert len(comps) == 1 and comps.Au.iloc[0] == pytest.approx(0.1)


def test_composite_empty_table_returns_empty():
    assert composite(_assay().iloc[:0], ["Au"], 2.0).empty


def test_composite_zero_length_interval_raises():
    a = _assay(n=3)
    a.loc[1, "to"] = a.loc[1, "from"]
    with pytest.raises(DataError, match="zero-length"):
        composite(a, ["Au"], 2.0)


def test_composite_text_grade_and_missing_column():
    a = _assay(n=3).astype({"Au": object})
    a.loc[0, "Au"] = "<0.01"
    with pytest.raises(DataError, match="convert text codes"):
        composite(a, ["Au"], 2.0)
    with pytest.raises(DataError, match="Cu"):
        composite(_assay(), ["Cu"], 2.0)


def test_prepare_inputs_duplicate_holes_and_text_grade():
    prep = prepare_inputs(_collar(holes=("DH1", "DH1")), None, _assay(), ["Au"])
    assert [i.check for i in prep.issues] == ["prepare_collar_duplicate_dropped"]
    bad = _assay().astype({"Au": object})
    bad.loc[0, "Au"] = "<0.01"
    with pytest.raises(DataError, match="'<0.01'"):
        prepare_inputs(_collar(), None, bad, ["Au"])


def test_prepare_inputs_drops_zero_length_interval():
    a = _assay(n=3)
    a.loc[2, "to"] = a.loc[2, "from"]
    prep = prepare_inputs(_collar(), None, a, ["Au"])
    assert len(prep.assay) == 2 and "prepare_interval_dropped" in {i.check for i in prep.issues}


def test_desurvey_missing_collar_columns():
    with pytest.raises(DataError, match="collar table is missing required columns: z"):
        desurvey_intervals(_assay(), _collar().drop(columns=["z"]), None)


def test_single_hole_workflow_runs():
    prep = prepare_inputs(_collar(), None, _assay(n=20), ["Au"])
    res = run_workflow(prep, {"grade": "Au", "block_model": {"min_samples": 1}})
    assert res.summary["holes_used"] == 1 and res.model is None                # too few pairs for a model
    assert len(res.blocks) > 0


def test_workflow_with_no_matching_collar():
    prep = prepare_inputs(_collar(holes=("DH9",)), None, _assay(), ["Au"])
    with pytest.raises(DataError, match="no Au composites with coordinates"):
        run_workflow(prep, {"grade": "Au"})


def test_idw_and_grid_bad_input():
    blocks = pd.DataFrame({"x": [0.0], "y": [0.0], "z": [0.0]})
    empty = pd.DataFrame({"x": [np.nan], "y": [0.0], "z": [0.0], "Au": [1.0]})
    with pytest.raises(DataError, match="no samples"):
        idw_estimate(empty, blocks, "Au")
    with pytest.raises(DataError, match="search radii"):
        idw_estimate(empty.fillna(0.0), blocks, "Au", search=(0.0, 1.0, 1.0))
    with pytest.raises(DataError, match="block size"):
        BlockGrid.from_points(np.array([0.0]), np.array([0.0]), np.array([0.0]), (0.0, 1.0, 1.0))
    with pytest.raises(DataError, match="no points"):
        BlockGrid.from_points(np.array([np.nan]), np.array([0.0]), np.array([0.0]), (1.0, 1.0, 1.0))


def test_idw_single_sample():
    s = pd.DataFrame({"x": [0.0], "y": [0.0], "z": [0.0], "Au": [2.0]})
    blocks = pd.DataFrame({"x": [1.0], "y": [0.0], "z": [0.0]})
    out = idw_estimate(s, blocks, "Au", min_samples=1)
    assert out.Au.tolist() == [2.0]


@pytest.mark.parametrize("values", [[], [np.nan, np.nan]])
def test_topcut_empty_input(values):
    with pytest.raises(DataError, match="no values"):
        weighted_percentile(values, None, 90)
    with pytest.raises(DataError, match="no values"):
        choose_cap(values, max_metal_loss_pct=5)


def test_choose_cap_all_zero_grades_and_text():
    assert choose_cap([0.0, 0.0, 0.0], max_metal_loss_pct=5) == 0.0
    with pytest.raises(DataError, match="must be numbers"):
        choose_cap(["<0.01", "1"], percentile=90)


def test_variogram_constant_grades_and_bad_lag():
    coords = np.column_stack([np.arange(100.0), np.zeros(100), np.zeros(100)])
    exp = experimental_variogram(coords, np.ones(100), lag=5, n_lags=5)
    with pytest.raises(DataError, match="constant grades"):
        fit_spherical(exp)
    with pytest.raises(ValueError, match="lag must be positive"):
        experimental_variogram(coords, np.ones(100), lag=0, n_lags=5)
    one = experimental_variogram(coords[:1], np.ones(1), lag=5, n_lags=3)        # one sample: no pairs
    assert (one.n_pairs == 0).all()


def test_validation_bad_input():
    comps = pd.DataFrame({"x": [np.nan], "y": [0.0], "z": [0.0], "Au": [1.0]})
    blocks = pd.DataFrame({"x": [0.0], "y": [0.0], "z": [0.0], "Au": [1.0]})
    with pytest.raises(DataError, match="no composites"):
        global_mean_comparison(comps, blocks, "Au")
    with pytest.raises(DataError, match="swath width"):
        swath_table(blocks, blocks, "Au", "x", 0.0)


# ================================================================================================ mining_io


@pytest.mark.parametrize("text, match", [
    ("nrows 2\nxllcorner 0\nyllcorner 0\ncellsize 1\n1 2\n3 4\n", "no ncols"),
    ("ncols 2\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 0\n1 2\n3 4\n", "cell size must be positive"),
    ("ncols 2\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 1\n1 x\n3 4\n", "not a number"),
    ("ncols two\n", "no numeric value"),
    ("ncols 2\nnrows 2\ncellsize 1\n1 2\n3 4\n", "no xllcorner or xllcenter"),
])
def test_read_ascii_grid_malformed(tmp_path, text, match):
    p = tmp_path / "bad.asc"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(DataError, match=match):
        read_ascii_grid(p)


@pytest.mark.parametrize("text, match", [
    ("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 5\n", "line 4: face refers to vertex 5"),
    ("v 0 0\n", "line 1: a vertex needs"),
    ("v 0 0 a\n", "line 1"),
    ("v 0 0 0\nv 1 0 0\nf 1 2\n", "at least three corners"),
])
def test_read_obj_malformed(tmp_path, text, match):
    p = tmp_path / "bad.obj"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(DataError, match=match):
        read_obj(p)


@pytest.mark.parametrize("body, match", [
    ("VRTX 1 0 0\n", "malformed VRTX"),
    ("VRTX 1 0 0 0\nATOM 2 9\n", "undefined vertex 9"),
])
def test_read_tsurf_malformed(tmp_path, body, match):
    p = tmp_path / "bad.ts"
    p.write_text("GOCAD TSurf 1\nHEADER {\nname:s\n}\nTFACE\n" + body + "END\n", encoding="utf-8")
    with pytest.raises(DataError, match=match):
        read_tsurf(p)


def test_read_dxf_malformed_number(tmp_path):
    p = tmp_path / "bad.dxf"
    p.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\nabc\n20\n0\n30\n0\n0\nENDSEC\n0\nEOF\n",
                 encoding="utf-8")
    with pytest.raises(DataError, match="bad.dxf: malformed DXF"):
        read_dxf(p)


def test_check_file_unreadable_obj_is_issue(tmp_path):
    p = tmp_path / "bad.obj"
    p.write_text("# OBJ\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 7\n", encoding="utf-8")
    issues = check_file(p)
    assert [(i.check, i.severity) for i in issues] == [("file_unreadable", "error")]


def test_check_grid_empty():
    issues = check_grid(Grid(np.empty((0, 0)), 0.0, 0.0, 1.0))
    assert [(i.check, i.severity) for i in issues] == [("grid_empty", "error")]


def test_check_xyz_grid_too_few_points_and_missing_columns():
    pts = pd.DataFrame({"x": [0.0, 1.0, 1.0], "y": [0.0, 0.0, 0.0], "z": [1.0, 2.0, 3.0]})
    assert [i.check for i in check_xyz_grid(pts)] == ["xyz_too_few_points"]
    assert [i.check for i in check_xyz_grid(pts.iloc[:0])] == ["xyz_too_few_points"]
    with pytest.raises(DataError, match="missing required columns: z"):
        check_xyz_grid(pts.drop(columns=["z"]))
    with pytest.raises(DataError, match="four distinct points"):
        analyse_xyz_grid(pts)
