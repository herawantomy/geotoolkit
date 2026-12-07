"""Round trips, parsers, format detection and QC of the mining interchange module, on synthetic files only."""

import argparse

import numpy as np
import pandas as pd
import pytest

from geotoolkit.mining_io import (
    DETECTED,
    SUPPORTED,
    UNKNOWN,
    Grid,
    Polyline,
    Surface,
    analyse_xyz_grid,
    check_file,
    check_grid,
    check_surface,
    check_xyz_grid,
    detect_format,
    read_ascii_grid,
    read_dxf,
    read_obj,
    read_tsurf,
    read_xyz,
    write_ascii_grid,
    write_dxf,
    write_obj,
    write_tsurf,
    write_xyz,
    xyz_to_grid,
)
from geotoolkit.mining_io import synthetic as syn
from geotoolkit.mining_io.cli import register_cli


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    return syn.write_samples(tmp_path_factory.mktemp("samples"))


def checks(issues, severity=None):
    return sorted(i.check for i in issues if severity is None or i.severity == severity)


# ------------------------------------------------------------------------------------------ grids


def test_ascii_grid_round_trip_is_identical(tmp_path):
    grid = syn.make_dem_grid()
    back = read_ascii_grid(write_ascii_grid(grid, tmp_path / "g.asc"))
    assert (back.nrows, back.ncols, back.xll, back.yll, back.cellsize) == (30, 40, 1000.0, 5000.0, 25.0)
    np.testing.assert_array_equal(back.values, grid.values)


def test_ascii_grid_centre_registration(tmp_path):
    p = tmp_path / "c.asc"
    p.write_text("ncols 2\nnrows 2\nxllcenter 5\nyllcenter 5\ncellsize 10\nnodata_value -1\n1 2\n-1 4\n")
    g = read_ascii_grid(p)
    assert (g.xll, g.yll) == (0.0, 0.0)
    assert np.isnan(g.values[1, 0]) and g.values[0, 1] == 2


def test_ascii_grid_wrong_value_count_raises(tmp_path):
    p = tmp_path / "bad.asc"
    p.write_text("ncols 3\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 1\n1 2 3\n4 5\n")
    with pytest.raises(ValueError, match="expected 6 values"):
        read_ascii_grid(p)


def test_xyz_round_trip_through_grid(tmp_path):
    grid = syn.make_dem_grid(with_nulls=False)
    pts = read_xyz(write_xyz(grid, tmp_path / "g.xyz"))
    info = analyse_xyz_grid(pts)
    assert info.is_regular and info.rotation_deg == 0 and (info.nx, info.ny) == (40, 30)
    assert info.dx == pytest.approx(25.0)
    back = xyz_to_grid(pts, info)
    assert back.xll == pytest.approx(grid.xll) and back.yll == pytest.approx(grid.yll)
    np.testing.assert_allclose(back.values, grid.values)


def test_rotated_xyz_grid_detected(samples):
    info = analyse_xyz_grid(read_xyz(samples["xyz"]))
    assert info.is_regular
    assert info.rotation_deg == pytest.approx(syn.XYZ_ROTATION_DEG, abs=1e-4)
    assert info.dx == pytest.approx(20.0, rel=1e-6)
    assert info.n_missing == syn.XYZ_MISSING_NODES
    with pytest.raises(ValueError, match="rotated"):
        xyz_to_grid(read_xyz(samples["xyz"]), info)


def test_irregular_points_are_not_a_grid():
    rng = np.random.default_rng(0)
    pts = pd.DataFrame({"x": rng.uniform(0, 100, 50), "y": rng.uniform(0, 100, 50), "z": 1.0})
    assert not analyse_xyz_grid(pts).is_regular
    assert "xyz_irregular" in checks(check_xyz_grid(pts))


def test_xyz_duplicates_and_null_z_flagged():
    pts = syn.make_xyz_points(rotation_deg=0, n_missing=0)
    pts = pd.concat([pts, pts.iloc[[3]]], ignore_index=True)
    pts.loc[5, "z"] = np.nan
    found = checks(check_xyz_grid(pts))
    assert "xyz_duplicate_xy" in found and "xyz_null_z" in found


# ------------------------------------------------------------------------------------------ surfaces


def test_obj_round_trip_counts(tmp_path):
    lens = syn.make_closed_surface()
    back = read_obj(write_obj(tmp_path / "s.obj", [lens, syn.make_terrain_surface(degenerate=False)]))
    assert [(s.name, s.n_vertices, s.n_triangles) for s in back] == [("lens", 74, 144), ("terrain", 35, 48)]
    np.testing.assert_allclose(back[0].vertices, lens.vertices)


def test_obj_quads_are_fan_triangulated(tmp_path):
    p = tmp_path / "q.obj"
    p.write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1/1 2/2 3/3 4/4\n")
    (s,) = read_obj(p)
    assert s.n_triangles == 2 and s.triangle_areas().sum() == pytest.approx(1.0)


def test_tsurf_parse_synthetic(samples):
    (lens,) = read_tsurf(samples["tsurf"])
    assert (lens.name, lens.n_vertices, lens.n_triangles) == ("lens", 74, 144)
    assert checks(check_surface(lens, expect_closed=True), "error") == []


def test_tsurf_atoms_depth_and_multiple_objects(tmp_path):
    p = tmp_path / "multi.ts"
    p.write_text("GOCAD TSurf 1\nHEADER {name:a}\nZPOSITIVE Depth\nTFACE\nVRTX 1 0 0 10\nVRTX 2 1 0 10\n"
                 "PVRTX 3 0 1 10 0.5\nTRGL 1 2 3\nTFACE\nATOM 4 2\nVRTX 5 1 1 12\nTRGL 4 5 3\nEND\n"
                 "GOCAD PLine 1\nHEADER {name:skip}\nVRTX 1 0 0 0\nEND\n"
                 "GOCAD TSurf 1\nHEADER {\nname:b\n}\nVRTX 1 0 0 0\nVRTX 2 1 0 0\nVRTX 3 0 1 0\nTRGL 1 2 9\nEND\n")
    a, b = read_tsurf(p)
    assert (a.name, a.n_vertices, a.n_triangles) == ("a", 4, 2)
    assert a.vertices[:, 2].max() == -10.0                  # depth-positive z flipped
    assert a.triangles[1].tolist() == [1, 3, 2]              # ATOM 4 -> vertex 2
    assert "surface_bad_index" in checks(check_surface(b), "error")


def test_tsurf_write_read_round_trip(tmp_path):
    s = syn.make_terrain_surface(degenerate=False)
    (back,) = read_tsurf(write_tsurf(tmp_path / "t.ts", s))
    np.testing.assert_allclose(back.vertices, s.vertices)
    np.testing.assert_array_equal(back.triangles, s.triangles)


def test_dxf_parse_synthetic(samples):
    content = read_dxf(samples["dxf"])
    layers = [p.layer for p in content.polylines]
    assert layers == ["CONTOUR"] * 3 + ["TRAVERSE"]
    assert all(p.closed for p in content.polylines[:3]) and not content.polylines[3].closed
    assert content.polylines[0].vertices[:, 2].tolist() == [420.0] * 24   # LWPOLYLINE elevation
    assert content.polylines[3].vertices[-1, 2] == pytest.approx(450.0)    # 3D POLYLINE z
    assert content.surface.n_triangles == 49 and content.skipped == {}


def test_dxf_line_polyface_and_skipped_entities(tmp_path):
    p = tmp_path / "pf.dxf"
    g = ["0", "SECTION", "2", "ENTITIES",
         "0", "LINE", "8", "L1", "10", "0", "20", "0", "30", "0", "11", "5", "21", "0", "31", "1",
         "0", "POLYLINE", "8", "PF", "66", "1", "70", "64"]
    for x, y in [(0, 0), (1, 0), (1, 1), (0, 1)]:
        g += ["0", "VERTEX", "10", str(x), "20", str(y), "30", "0", "70", "192"]
    g += ["0", "VERTEX", "10", "0", "20", "0", "30", "0", "70", "128", "71", "1", "72", "2", "73", "3", "74", "-4",
          "0", "SEQEND", "0", "TEXT", "8", "0", "1", "label", "0", "ENDSEC", "0", "EOF"]
    p.write_text("\n".join(g) + "\n")
    content = read_dxf(p)
    assert len(content.polylines) == 1 and content.polylines[0].layer == "L1"
    assert content.surface.n_triangles == 2 and content.surface.triangle_areas().sum() == pytest.approx(1.0)
    assert content.skipped == {"TEXT": 1}


def test_dxf_write_read_round_trip(tmp_path):
    lines = [Polyline([[0, 0, 5], [1, 0, 5], [1, 1, 5]], closed=True, layer="A"),
             Polyline([[0, 0, 0], [2, 2, 3]], layer="B")]
    surf = Surface([[0, 0, 0], [1, 0, 0], [0, 1, 1]], [[0, 1, 2]])
    back = read_dxf(write_dxf(tmp_path / "rt.dxf", lines, surf))
    assert [(p.layer, p.closed, len(p.vertices)) for p in back.polylines] == [("A", True, 3), ("B", False, 2)]
    np.testing.assert_allclose(back.polylines[1].vertices, lines[1].vertices)
    assert back.surface.n_triangles == 1


def test_binary_dxf_rejected(samples):
    with pytest.raises(ValueError, match="binary DXF"):
        read_dxf(samples["binary_dxf"])


# ------------------------------------------------------------------------------------------ detection


@pytest.mark.parametrize("key, fmt, status", [
    ("asc", "esri_ascii_grid", SUPPORTED), ("xyz", "xyz_points", SUPPORTED), ("tsurf", "gocad_tsurf", SUPPORTED),
    ("dxf", "ascii_dxf", SUPPORTED), ("obj", "wavefront_obj", SUPPORTED),
    ("binary_dxf", "binary_dxf", DETECTED), ("dwg", "dwg", DETECTED), ("unknown", "binary", UNKNOWN),
])
def test_detect_sample_formats(samples, key, fmt, status):
    info = detect_format(samples[key])
    assert (info.format, info.status) == (fmt, status)


@pytest.mark.parametrize("text, fmt, status", [
    ("GOCAD PLine 1\nHEADER {name:x}\n", "gocad_pline", DETECTED),
    ("DSAA\n10 10\n", "surfer_ascii_grid", DETECTED),
    ("solid s\nfacet normal 0 0 1\n", "ascii_stl", DETECTED),
    ("just some notes\nnot a grid\n", "text", UNKNOWN),
    ("", "empty", UNKNOWN),
])
def test_detect_text_signatures(tmp_path, text, fmt, status):
    p = tmp_path / "f.dat"
    p.write_text(text)
    assert (detect_format(p).format, detect_format(p).status) == (fmt, status)


# ------------------------------------------------------------------------------------------ QC


def test_qc_flags_planted_grid_nulls(samples):
    found = check_grid(read_ascii_grid(samples["asc"]), "dem")
    nulls = next(i for i in found if i.check == "grid_nulls")
    assert nulls.details["count"] == len(syn.DEM_NULL_CELLS)
    assert nulls.details["first_cells"] == list(syn.DEM_NULL_CELLS)
    assert nulls.severity == "info"
    assert check_grid(read_ascii_grid(samples["asc"]), max_null_fraction=0.001)[0].severity == "warning"


def test_qc_all_null_and_bad_cell_size():
    grid = Grid(np.full((2, 2), np.nan), 0, 0, 0)
    assert checks(check_grid(grid), "error") == ["grid_all_null", "grid_cell_size"]


def test_qc_flags_planted_degenerate_face(samples):
    found = check_file(samples["dxf"])
    degen = [i for i in found if i.check == "surface_degenerate_triangle"]
    assert len(degen) == 1 and degen[0].details["count"] == syn.DXF_DEGENERATE_FACES


def test_qc_zero_area_duplicate_and_open_surface():
    s = Surface([[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 1, 0], [1, 1, 1], [9, 9, 9]],
                [[0, 1, 2], [0, 1, 3], [1, 0, 3], [1, 3, 4]])
    found = check_surface(s, expect_closed=True)
    assert checks(found, "error") == ["surface_degenerate_triangle", "surface_not_closed"]
    assert {"surface_duplicate_triangle", "surface_unused_vertex", "surface_nonmanifold_edge"} <= set(checks(found))


def test_qc_closed_solid_is_clean():
    found = check_surface(syn.make_closed_surface(), expect_closed=True)
    closure = next(i for i in found if i.check == "surface_closure")
    assert closure.details["closed"] and checks(found, "error") == []


def test_qc_null_vertex():
    s = Surface([[0, 0, 0], [1, 0, np.nan], [0, 1, 0]], [[0, 1, 2]])
    assert "surface_null_vertex" in checks(check_surface(s), "error")


def test_check_file_on_unsupported_formats(samples):
    assert checks(check_file(samples["dwg"])) == ["format_detected_not_parsed"]
    assert checks(check_file(samples["unknown"]), "error") == ["format_unknown"]


# ------------------------------------------------------------------------------------------ CLI


def test_register_cli_runs_detect_and_qc(samples, tmp_path, capsys):
    parser = argparse.ArgumentParser()
    register_cli(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(["mining-io", "qc", str(samples["asc"]), str(samples["dxf"]), "--out",
                              str(tmp_path / "qc.csv"), "--fail-on-error"])
    assert args.func(args) == 1                              # the planted degenerate face is an error
    assert pd.read_csv(tmp_path / "qc.csv").shape[0] > 0
    args = parser.parse_args(["mining-io", "to-obj", str(samples["tsurf"]), str(tmp_path / "lens.obj")])
    assert args.func(args) == 0 and read_obj(tmp_path / "lens.obj")[0].n_triangles == 144
    args = parser.parse_args(["mining-io", "detect", str(samples["dwg"])])
    assert args.func(args) == 0 and "detected-not-parsed" in capsys.readouterr().out


def test_example_script_runs(tmp_path, capsys):
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "examples" / "mining_io" / "run_example.py"
    spec = importlib.util.spec_from_file_location("run_example", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main(tmp_path)
    assert (tmp_path / "qc_issues.csv").is_file() and (tmp_path / "lens_tsurf.obj").is_file()
    assert "detected-not-parsed" in capsys.readouterr().out
