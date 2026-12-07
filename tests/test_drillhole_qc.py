"""Each planted error in the synthetic dataset must be found exactly where it was planted, and clean data
must produce no errors."""

from pathlib import Path

import pandas as pd
import pytest

from geotoolkit.common import Issue, issues_to_frame
from geotoolkit.datasets import BOUNDS
from geotoolkit.drillhole_qc import (
    check_collar_bounds,
    check_collar_duplicates,
    check_collar_missing_coordinates,
    check_collar_vs_topography,
    check_grade_values,
    check_interval_depth,
    check_interval_geometry,
    check_orphans,
    check_survey_depth,
    check_survey_dogleg,
    check_survey_ranges,
    dogleg_severity,
    validate_from_config,
    validate_tables,
)

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "drillhole_qc" / "config.yaml"


def holes(issues, check):
    return sorted({i.hole_id for i in issues if i.check == check})


def test_collar_duplicates(ds):
    assert holes(check_collar_duplicates(ds.collar), "collar_duplicate") == ["DH0003"]


def test_collar_missing_z(ds):
    found = check_collar_missing_coordinates(ds.collar)
    assert [(i.hole_id, i.details["column"]) for i in found] == [("DH0005", "z")]


def test_collar_bounds(ds):
    assert holes(check_collar_bounds(ds.collar, BOUNDS), "collar_outside_bounds") == ["DH0007"]


def test_collar_vs_topography_flags_only_large_differences():
    collar = pd.DataFrame({"hole_id": ["A", "B"], "z": [100.0, 100.0]})
    topo = pd.Series({"A": 101.0, "B": 112.0})
    found = check_collar_vs_topography(collar, topo, tolerance=5)
    assert holes(found, "collar_topography_mismatch") == ["B"]


def test_survey_dip_range(ds):
    found = check_survey_ranges(ds.survey)
    assert holes(found, "survey_dip_range") == ["DH0008"]
    assert holes(found, "survey_azimuth_range") == []


def test_survey_beyond_max_depth(ds):
    assert holes(check_survey_depth(ds.survey, ds.collar), "survey_beyond_max_depth") == ["DH0009"]


def test_dogleg_severity_straight_hole_is_zero():
    s = pd.DataFrame({"hole_id": ["A"] * 3, "depth": [0, 30, 60], "azimuth": [90.0] * 3, "dip": [-60.0] * 3})
    assert dogleg_severity(s).dls_per_30m.abs().max() == pytest.approx(0, abs=1e-9)


def test_dogleg_flags_sharp_bend():
    s = pd.DataFrame({"hole_id": ["A"] * 3, "depth": [0, 30, 60], "azimuth": [90.0, 90.0, 90.0],
                      "dip": [-60.0, -60.0, -45.0]})
    found = check_survey_dogleg(s, max_dls_per_30m=3)
    assert [i.details["depth"] for i in found] == [60]


def test_interval_overlap_and_from_ge_to(ds):
    found = check_interval_geometry(ds.assay, "assay")
    assert holes(found, "interval_overlap") == ["DH0010"]
    assert holes(found, "interval_from_ge_to") == ["DH0011"]


def test_interval_gap_detected():
    df = pd.DataFrame({"hole_id": ["A", "A"], "from": [0.0, 5.0], "to": [2.0, 7.0]})
    found = check_interval_geometry(df, "assay")
    assert [(i.check, i.details["gap_from"], i.details["gap_to"]) for i in found] == [("interval_gap", 2.0, 5.0)]


def test_interval_beyond_max_depth(ds):
    assert holes(check_interval_depth(ds.assay, ds.collar, "assay"), "interval_beyond_max_depth") == ["DH0013"]


def test_orphans(ds):
    assert holes(check_orphans(ds.assay, ds.collar, "assay"), "orphan_hole") == ["DH0099"]


def test_negative_grade(ds):
    found = check_grade_values(ds.assay, ["Au", "Cu"])
    assert holes(found, "grade_negative") == ["DH0012"]


def test_missing_element_column(ds):
    found = check_grade_values(ds.assay, ["Zn"])
    assert [i.check for i in found] == ["grade_column_missing"]


def test_clean_data_has_no_errors():
    collar = pd.DataFrame({"hole_id": ["A"], "x": [1500.0], "y": [5500.0], "z": [400.0], "max_depth": [10.0]})
    survey = pd.DataFrame({"hole_id": ["A", "A"], "depth": [0.0, 10.0], "azimuth": [0.0, 0.5], "dip": [-60, -60]})
    assay = pd.DataFrame({"hole_id": ["A"] * 5, "from": [0.0, 2, 4, 6, 8], "to": [2.0, 4, 6, 8, 10],
                          "Au": [0.1, 0.2, 0.3, 0.2, 0.1]})
    result = validate_tables(collar, survey, {"assay": assay}, bounds=BOUNDS, elements=("Au",))
    assert result.count("error") == 0


def test_full_validation_finds_every_planted_error(ds):
    result = validate_tables(ds.collar, ds.survey, {"assay": ds.assay, "lithology": ds.lithology},
                             bounds=BOUNDS, elements=("Au", "Cu"))
    found = {(i.check, i.hole_id) for i in result.issues if i.severity == "error"}
    expected = {("collar_duplicate", "DH0003"), ("collar_missing_value", "DH0005"),
                ("collar_outside_bounds", "DH0007"), ("survey_dip_range", "DH0008"),
                ("survey_beyond_max_depth", "DH0009"), ("interval_overlap", "DH0010"),
                ("interval_from_ge_to", "DH0011"), ("grade_negative", "DH0012"),
                ("interval_beyond_max_depth", "DH0013"), ("orphan_hole", "DH0099")}
    assert found == expected


def test_validate_from_example_config(tmp_path):
    result = validate_from_config(EXAMPLE_CONFIG)
    paths = result.write(tmp_path)
    assert result.count("error") == 10
    assert pd.read_csv(paths["issues"]).shape[0] == len(result.issues)


def test_issue_rejects_unknown_severity():
    with pytest.raises(ValueError):
        Issue("x", "fatal", "collar", "bad severity")


def test_issues_to_frame_columns():
    frame = issues_to_frame([Issue("c", "error", "collar", "m", "A", {"k": 1})])
    assert list(frame.columns) == ["severity", "check", "table", "hole_id", "message", "details"]
    assert frame.details.iloc[0] == "k=1"
