"""Each planted QA/QC failure in the synthetic dataset must be found in exactly the batch where it was planted,
and every other batch must pass."""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import pytest

from geotoolkit.qaqc import (
    assess_pairs,
    batch_status,
    blank_results,
    check_blanks,
    check_crm,
    check_crm_bias,
    check_duplicates,
    classify_z,
    consecutive_warnings,
    crm_bias,
    crm_results,
    duplicate_pairs,
    hard,
    plot_blanks,
    plot_crm_control,
    plot_duplicates,
    precision_summary,
    prepare_table,
    relative_difference,
    run_from_config,
    run_qaqc,
)

matplotlib.use("Agg")

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "qaqc" / "config.yaml"
ELEMENTS = ("Au", "Cu")
DL = {"Au": 0.005, "Cu": 0.001}
LIMITS = {"FDUP": 20.0}
PLANTED = {"B002": "duplicate_precision", "B003": "crm_fail", "B004": "blank_fail"}


def batches_of(issues, check, severity="error"):
    return sorted({i.details["batch"] for i in issues if i.check == check and i.severity == severity})


@pytest.fixture(scope="module")
def result(ds):
    return run_qaqc(ds.qaqc, ds.crm, ds.assay, elements=ELEMENTS, detection_limits=DL)


# ----------------------------------------------------------------------------------------------- CRM


def test_classify_z_thresholds():
    z = pd.Series([0.0, 1.99, 2.01, -2.5, 3.01, -4.0])
    assert classify_z(z).tolist() == ["pass", "pass", "warning", "warning", "fail", "fail"]


def test_crm_fail_only_in_b003(ds):
    res = crm_results(ds.qaqc, ds.crm, ELEMENTS)
    found = check_crm(res)
    assert batches_of(found, "crm_fail") == ["B003"]
    fail = next(i for i in found if i.check == "crm_fail")
    assert (fail.details["qc_name"], fail.details["element"]) == ("STD-B", "Au")
    assert fail.details["z"] == pytest.approx(4.0, abs=0.01)
    assert [i for i in found if i.severity == "warning"] == []


def test_crm_results_columns_and_count(ds):
    res = crm_results(ds.qaqc, ds.crm, ELEMENTS)
    assert len(res) == 11 * 2 * 2                       # 11 batches x 2 CRMs x 2 elements
    assert {"z", "status", "certified", "sd", "seq"} <= set(res.columns)


def _crm_series(values, certified=1.0, sd=0.1):
    q = pd.DataFrame({"batch": [f"B{i}" for i in range(len(values))], "qc_type": "CRM", "qc_name": "X",
                      "sample_id": [f"X{i}" for i in range(len(values))], "Au": values})
    std = pd.DataFrame({"qc_name": ["X"], "element": ["Au"], "certified": [certified], "sd": [sd]})
    return crm_results(q, std, ["Au"])


def test_consecutive_warnings_same_side_fail():
    res = _crm_series([1.0, 1.25, 1.22, 1.0])          # z = 0, +2.5, +2.2, 0
    flags = consecutive_warnings(res, run_length=2)
    assert flags.tolist() == [False, False, True, False]
    found = check_crm(res, consecutive=2)
    assert sorted((i.check, i.severity, i.details["batch"]) for i in found) == [
        ("crm_consecutive_warning", "error", "B2"), ("crm_warning", "warning", "B1")]


def test_consecutive_warnings_opposite_sides_do_not_fail():
    res = _crm_series([1.25, 0.75])                     # z = +2.5 then -2.5
    assert not consecutive_warnings(res).any()
    assert {i.check for i in check_crm(res)} == {"crm_warning"}


def test_consecutive_rule_can_be_switched_off():
    res = _crm_series([1.25, 1.25, 1.25])
    assert not consecutive_warnings(res, run_length=0).any()


def test_crm_bias(ds):
    bias = crm_bias(crm_results(ds.qaqc, ds.crm, ELEMENTS))
    assert len(bias) == 4
    assert bias.bias_pct.abs().max() < 5
    assert check_crm_bias(bias, limit_pct=5) == []
    biased = _crm_series([1.1] * 5)                     # +10 % bias
    found = check_crm_bias(crm_bias(biased), limit_pct=5)
    assert [i.check for i in found] == ["crm_bias"]
    assert found[0].details["bias_pct"] == pytest.approx(10.0)


def test_crm_without_certified_value_is_reported():
    q = pd.DataFrame({"batch": ["B1"], "qc_type": ["CRM"], "qc_name": ["UNKNOWN"], "sample_id": ["U1"],
                      "Au": [1.0]})
    std = pd.DataFrame({"qc_name": ["X"], "element": ["Au"], "certified": [1.0], "sd": [0.1]})
    res = crm_results(q, std, ["Au"])
    assert res.status.tolist() == ["no_standard"]
    assert [i.check for i in check_crm(res)] == ["crm_no_standard"]


# ----------------------------------------------------------------------------------------------- blanks


def test_blank_fail_only_in_b004(ds):
    res = blank_results(ds.qaqc, ELEMENTS, DL, fail_multiple=5)
    found = check_blanks(res, 5)
    assert batches_of(found, "blank_fail") == ["B004"]
    assert [i.details["element"] for i in found] == ["Au"]


def test_blank_warning_band():
    q = pd.DataFrame({"batch": ["B1", "B2", "B3"], "qc_type": "BLANK", "qc_name": "BLK",
                      "sample_id": ["K1", "K2", "K3"], "Au": [0.004, 0.02, 0.04]})
    res = blank_results(q, ["Au"], {"Au": 0.005}, fail_multiple=5, warn_multiple=3)
    assert res.status.tolist() == ["pass", "warning", "fail"]


def test_blank_threshold_is_configurable(ds):
    res = blank_results(ds.qaqc, ELEMENTS, DL, fail_multiple=100)
    assert check_blanks(res, 100) == []


# ----------------------------------------------------------------------------------------------- duplicates


def test_relative_difference_and_hard():
    assert relative_difference([1.0], [3.0])[0] == pytest.approx(100.0)
    assert hard([1.0], [3.0])[0] == pytest.approx(50.0)
    assert np.isnan(relative_difference([0.0], [0.0])[0])


def test_duplicate_fail_only_in_b002(ds):
    pairs = duplicate_pairs(ds.qaqc, ds.assay, ELEMENTS, ["FDUP"])
    assessed = assess_pairs(pairs, LIMITS, DL)
    summary = precision_summary(assessed, {"FDUP": 90})
    found = check_duplicates(assessed, summary)
    assert batches_of(found, "duplicate_precision") == ["B002"]
    pair = next(i for i in found if i.check == "duplicate_precision")
    assert pair.details["element"] == "Au"
    assert pair.details["hard_pct"] == pytest.approx(40, abs=0.5)      # 80 % relative difference


def test_duplicates_near_detection_limit_are_not_assessed(ds):
    assessed = assess_pairs(duplicate_pairs(ds.qaqc, ds.assay, ["Au"], ["FDUP"]), LIMITS, DL,
                            min_mean_dl_multiple=10)
    low = assessed[assessed["mean"] < 10 * DL["Au"]]
    assert len(low) > 0 and (low.status == "not_assessed").all()


def test_duplicate_metric_rd_doubles_hard(ds):
    pairs = duplicate_pairs(ds.qaqc, ds.assay, ["Au"], ["FDUP"])
    np.testing.assert_allclose(pairs.rd_pct, 2 * pairs.hard_pct)
    with pytest.raises(ValueError):
        assess_pairs(pairs, LIMITS, DL, metric="cv")


def test_duplicate_pass_rate_against_target(ds):
    assessed = assess_pairs(duplicate_pairs(ds.qaqc, ds.assay, ELEMENTS, ["FDUP"]), LIMITS, DL)
    summary = precision_summary(assessed, {"FDUP": 90}).set_index("element")
    assert summary.loc["Cu", "meets_target"]
    assert not summary.loc["Au", "meets_target"]                       # one failed pair of six assessed
    assert summary.loc["Au", "pass_rate_pct"] == pytest.approx(100 * 5 / 6)


def test_duplicate_with_missing_parent_is_reported():
    q = pd.DataFrame({"batch": ["B1"], "qc_type": ["FDUP"], "qc_name": ["FDUP"], "sample_id": ["D1"],
                      "parent_id": ["NOPE"], "Au": [1.0]})
    assay = pd.DataFrame({"sample_id": ["S1"], "Au": [1.0]})
    assessed = assess_pairs(duplicate_pairs(q, assay, ["Au"], ["FDUP"]), LIMITS, DL)
    found = check_duplicates(assessed, precision_summary(assessed, {"FDUP": 90}))
    assert [i.check for i in found] == ["duplicate_missing_parent"]


# ----------------------------------------------------------------------------------------------- batches


def test_each_planted_failure_in_its_batch_and_clean_batches_pass(result):
    status = result.batches.set_index("batch")
    assert sorted(result.failed_batches()) == sorted(PLANTED)
    for batch, check in PLANTED.items():
        assert status.loc[batch, "n_errors"] == 1
        assert status.loc[batch, "reasons"].startswith(check)
    clean = status.drop(index=list(PLANTED))
    assert len(clean) == 8
    assert (clean.status == "pass").all()
    assert (clean.n_errors == 0).all() and (clean.n_warnings == 0).all()


def test_errors_are_exactly_the_planted_failures(result):
    errors = {(i.check, i.details["batch"]) for i in result.issues if i.severity == "error"}
    assert errors == {(c, b) for b, c in PLANTED.items()}


def test_batch_status_counts_inserted_qc(result):
    assert {"n_crm", "n_blank", "n_fdup"} <= set(result.batches.columns)
    assert (result.batches.n_crm == 2).all()


def test_batch_status_warning_only():
    from geotoolkit.common import Issue

    issues = [Issue("crm_warning", "warning", "qaqc", "m", None, {"batch": "B1", "qc_name": "X", "element": "Au"})]
    out = batch_status(issues, ["B1", "B2"]).set_index("batch")
    assert out.loc["B1", "status"] == "warning"
    assert out.loc["B1", "reasons"] == "crm_warning X Au"
    assert out.loc["B2", "status"] == "pass"


def test_clean_programme_passes(ds):
    qaqc = ds.qaqc.copy()
    qaqc.loc[(qaqc.batch == "B003") & (qaqc.qc_name == "STD-B"), "Au"] = 2.10
    qaqc.loc[(qaqc.batch == "B004") & (qaqc.qc_type == "BLANK"), "Au"] = 0.003
    dup = qaqc.index[(qaqc.batch == "B002") & (qaqc.qc_type == "FDUP")][0]
    qaqc.loc[dup, "Au"] = ds.assay.loc[ds.assay.sample_id == qaqc.loc[dup, "parent_id"], "Au"].iloc[0]
    res = run_qaqc(qaqc, ds.crm, ds.assay, elements=ELEMENTS, detection_limits=DL)
    assert res.count("error") == 0
    assert (res.batches.status == "pass").all()


def test_settings_override_defaults(ds):
    res = run_qaqc(ds.qaqc, ds.crm, ds.assay, elements=ELEMENTS, detection_limits=DL,
                   settings={"crm": {"fail_sd": 5}, "duplicates": {"pair_severity": "warning"}})
    assert sorted(res.failed_batches()) == ["B004"]
    assert res.batches.set_index("batch").loc["B003", "status"] == "warning"


def test_prepare_table_maps_columns():
    raw = pd.DataFrame({"JOB": ["B1"], "TYPE": ["CRM"], "NAME": ["X"], "SAMPLE": [" S1 "], "Au": [1.0]})
    out = prepare_table(raw, "qaqc", {"batch": "JOB", "qc_type": "TYPE", "qc_name": "NAME", "sample_id": "SAMPLE"})
    assert out.sample_id.iloc[0] == "S1" and "parent_id" in out.columns
    with pytest.raises(ValueError):
        prepare_table(raw, "qaqc")


# ----------------------------------------------------------------------------------------------- config, charts


def test_run_from_example_config(tmp_path):
    res = run_from_config(EXAMPLE_CONFIG)
    assert sorted(res.failed_batches()) == sorted(PLANTED)
    paths = res.write(tmp_path)
    assert pd.read_csv(paths["issues"]).shape[0] == len(res.issues)
    assert pd.read_csv(paths["batch_status"]).shape[0] == 11


def test_write_charts(result, tmp_path):
    paths = result.write(tmp_path, charts=True)
    charts = [p for k, p in paths.items() if k.startswith("chart_")]
    assert len(charts) == 4 + 2 + 2                     # 2 CRMs x 2 elements, 2 blank charts, 2 scatters
    assert all(p.suffix == ".png" and p.stat().st_size > 0 for p in charts)


def test_crm_control_chart_has_limit_lines_and_label(result):
    fig = plot_crm_control(result.crm, "STD-B", "Au")
    ax = fig.axes[0]
    levels = sorted(round(line.get_ydata()[0], 3) for line in ax.lines[1:])
    assert levels == [1.89, 1.96, 2.1, 2.24, 2.31]                      # -3, -2, certified, +2, +3 SD
    texts = [t.get_text() for t in ax.texts]
    assert "certified 2.1" in texts and "+3 SD" in texts and "-2 SD" in texts
    assert ax.get_ylabel() == "Au (g/t)"


def test_blank_and_duplicate_charts(result):
    fig = plot_blanks(result.blanks, "Au", fail_multiple=5)
    assert fig.axes[0].get_yscale() == "log"
    fig = plot_duplicates(result.duplicates, "Au", "FDUP")
    labels = [line.get_label() for line in fig.axes[0].lines]
    assert "1:1" in labels and "±20 % HARD" in labels
    with pytest.raises(ValueError):
        plot_crm_control(result.crm, "NOPE", "Au")
