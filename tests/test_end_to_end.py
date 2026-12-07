"""User-facing end-to-end tests: run the real ``geotoolkit`` CLI on the shipped examples, then read the outputs
back as a user (or a browser / PDF reader) would and check what is in them.

* viewer3d: parse the plotly figure JSON embedded in the HTML and check layers, hole traces, colour axis,
  block count after cut-off, that the file is standalone, and that two builds are identical.
* manuscript_pdf: read the PDF back with a minimal parser (no extra dependency) and check page count, title,
  running head, figure captions, resolved cross-references and byte-identical rebuilds.

Golden-output checks compare SHA-256 digests of two builds in the same run. Digests are not hard-coded: they
depend on the installed matplotlib / plotly versions, so outputs are reproducible for a given environment.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from geotoolkit.cli import main  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VIEWER_CONFIG = ROOT / "examples" / "viewer3d" / "config.yaml"
MANUSCRIPT_EXAMPLE = ROOT / "examples" / "manuscript_pdf"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ============================================================================================== viewer3d

_DTYPES = {"f8": "<f8", "f4": "<f4", "i1": "<i1", "u1": "<u1", "i2": "<i2", "u2": "<u2", "i4": "<i4",
           "u4": "<u4", "i8": "<i8", "u8": "<u8"}


def _array(value) -> np.ndarray:
    """A plotly array from figure JSON: a plain list or a base64 typed array ``{dtype, bdata[, shape]}``."""
    if isinstance(value, dict) and "bdata" in value:
        a = np.frombuffer(base64.b64decode(value["bdata"]), dtype=_DTYPES[value["dtype"]])
        if "shape" in value:
            shape = value["shape"]
            a = a.reshape([int(s) for s in str(shape).split(",")] if not isinstance(shape, list) else shape)
        return a
    return np.asarray(value, dtype=object if value and isinstance(value[0], str) else float)


def extract_figure(html: str, div_id: str = "geotoolkit-viewer") -> dict:
    """Decode the ``Plotly.newPlot(div_id, data, layout, config)`` arguments embedded in the HTML."""
    m = re.search(r"Plotly\.newPlot\(\s*\"([^\"]+)\",\s*", html)
    assert m, "no Plotly.newPlot call in the HTML"
    assert m.group(1) == div_id
    dec = json.JSONDecoder()
    pos = m.end()
    data, pos = dec.raw_decode(html, pos)
    pos = re.compile(r",\s*").match(html, pos).end()
    layout, _ = dec.raw_decode(html, pos)
    return {"data": data, "layout": layout}


def _segments(x: np.ndarray) -> int:
    """Number of NaN-separated line pieces (one per hole in the trace layer)."""
    ok = ~np.isnan(np.asarray(x, dtype=float))
    return int(np.sum(ok & ~np.r_[False, ok[:-1]]))


@pytest.fixture(scope="module")
def viewer_builds(tmp_path_factory):
    pytest.importorskip("plotly")
    out = tmp_path_factory.mktemp("viewer")
    paths = []
    for name in ("a.html", "b.html"):
        assert main(["viewer3d", str(VIEWER_CONFIG), "--out", str(out / name)]) == 0
        paths.append(out / name)
    return paths


@pytest.fixture(scope="module")
def viewer_figure(viewer_builds):
    return extract_figure(viewer_builds[0].read_text(encoding="utf-8"))


def _valid_holes() -> pd.DataFrame:
    """Holes the viewer should draw: the example collar after the same cleaning the config asks for."""
    import yaml

    from geotoolkit.drillhole_qc.io import load_table
    from geotoolkit.estimation.prepare import clean_collar

    cfg = yaml.safe_load(VIEWER_CONFIG.read_text(encoding="utf-8"))
    raw = load_table(VIEWER_CONFIG.parent / cfg["tables"]["collar"], "collar")
    clean, _ = clean_collar(raw, cfg["bounds"])
    return raw, clean


def test_viewer_cli_layers(viewer_figure):
    names = [t["name"] for t in viewer_figure["data"]]
    assert names == ["Drillhole traces", "Intervals (Au)", "Collars", "Blocks (Au >= 0.5)", "Surface"]
    assert viewer_figure["layout"]["title"]["text"] == "Synthetic drilling programme - Au"


def test_viewer_cli_one_trace_per_valid_hole(viewer_figure):
    raw, clean = _valid_holes()
    traces, _, collars = viewer_figure["data"][:3]
    n_valid = clean["hole_id"].nunique()
    assert 0 < n_valid < raw["hole_id"].nunique()          # the example plants invalid collars; they are dropped
    assert _segments(_array(traces["x"])) == n_valid
    assert sorted(_array(collars["text"]).tolist()) == sorted(clean["hole_id"].tolist())


def test_viewer_cli_colour_axis(viewer_figure):
    axis = viewer_figure["layout"]["coloraxis"]
    assert axis["colorbar"]["title"]["text"] == "Au"
    assert (axis["cmin"], axis["cmax"]) == (0.0, 2.0)       # color_range in the example config
    assert axis["colorscale"][0][0] == 0 and axis["colorscale"][-1][0] == 1
    intervals, blocks = viewer_figure["data"][1], viewer_figure["data"][3]
    assert intervals["line"]["coloraxis"] == "coloraxis" and blocks["marker"]["coloraxis"] == "coloraxis"


def test_viewer_cli_block_count_after_cutoff(viewer_figure):
    blocks = pd.read_csv(VIEWER_CONFIG.parent / "data" / "blocks.csv")
    expected = int((blocks["Au"].dropna() >= 0.5).sum())
    layer = viewer_figure["data"][3]
    assert 0 < expected < len(blocks)
    assert len(_array(layer["x"])) == expected
    assert float(_array(layer["marker"]["color"]).min()) >= 0.5


def test_viewer_html_is_standalone(viewer_builds):
    html = viewer_builds[0].read_text(encoding="utf-8")
    assert not re.search(r"<script[^>]*\bsrc\s*=\s*[\"']?https?:", html, re.I)   # no CDN script
    assert '<div id="geotoolkit-viewer"' in html
    assert re.search(r"plotly\.js v\d+\.\d+", html)                              # library inlined
    assert viewer_builds[0].stat().st_size > 1_000_000


def test_viewer_build_is_deterministic(viewer_builds):
    a, b = (p.read_text(encoding="utf-8") for p in viewer_builds)
    fa, fb = extract_figure(a), extract_figure(b)
    golden = [sha256(json.dumps(f, sort_keys=True).encode()) for f in (fa, fb)]
    assert golden[0] == golden[1]                           # figure JSON golden digest
    assert sha256(a.encode()) == sha256(b.encode())         # and the whole HTML file


# ============================================================================================== manuscript_pdf

_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}


def _literal_strings(seg: bytes) -> str:
    """Join the PDF literal strings ``(...)`` of one text object (handles nesting and escapes)."""
    out, i, n = [], 0, len(seg)
    while i < n:
        if seg[i:i + 1] != b"(":
            i += 1
            continue
        depth, i, buf = 1, i + 1, bytearray()
        while i < n:
            c = seg[i:i + 1]
            if c == b"\\":
                octal = re.match(rb"[0-7]{1,3}", seg[i + 1:i + 4])
                if octal:
                    buf.append(int(octal.group(), 8))
                    i += 1 + len(octal.group())
                else:
                    buf += _ESCAPES.get(seg[i + 1:i + 2], seg[i + 1:i + 2])
                    i += 2
                continue
            if c == b"(":
                depth += 1
            elif c == b")":
                depth -= 1
                if depth == 0:
                    i += 1
                    break
            buf += c
            i += 1
        out.append(buf.decode("latin-1"))
    return "".join(out)


def pdf_page_texts(pdf: bytes) -> list[list[str]]:
    """Text objects (``BT ... ET``) of every page content stream, in page order.

    Works on uncompressed PDFs written by matplotlib (``pdf.compression = 0``); ligature glyphs such as "fi"
    live in a separate font, so they are not recovered - test strings avoid them.
    """
    # Read only the content stream each /Type /Page object points to. Embedded vector figures (form XObjects)
    # also contain BT ... ET text, and older matplotlib versions emit them, so "every stream with text" would
    # over-count pages.
    objects = {int(m.group(1)): m.group(2)
               for m in re.finditer(rb"(\d+) 0 obj(.*?)endobj", pdf, re.S)}
    pages = []
    for body in objects.values():
        if not re.search(rb"/Type\s*/Page(?![a-zA-Z])", body):
            continue
        ref = re.search(rb"/Contents\s+(\d+) 0 R", body)
        content = objects.get(int(ref.group(1)), b"") if ref else b""
        stream = re.search(rb"stream\r?\n(.*?)endstream", content, re.S)
        data = stream.group(1) if stream else b""
        pages.append([_literal_strings(t) for t in re.findall(rb"\bBT\b(.*?)\bET\b", data, re.S)])
    return pages


def pdf_page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf))


def _example_folder(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(MANUSCRIPT_EXAMPLE / "manuscript.md", folder / "manuscript.md")
    shutil.copy(MANUSCRIPT_EXAMPLE / "config.yaml", folder / "config.yaml")
    spec = importlib.util.spec_from_file_location("make_figures", MANUSCRIPT_EXAMPLE / "make_figures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.make_figures(folder / "figures")
    return folder


@pytest.fixture(scope="module")
def pdf_builds(tmp_path_factory):
    """Two default (compressed) CLI builds and one uncompressed build that can be read back as text."""
    folder = _example_folder(tmp_path_factory.mktemp("manuscript"))
    out = {}
    for name in ("a", "b"):
        assert main(["manuscript-pdf", str(folder / "manuscript.md"), "--out", str(folder / f"{name}.pdf"),
                     "--strict"]) == 0
        out[name] = (folder / f"{name}.pdf").read_bytes()
    with matplotlib.rc_context({"pdf.compression": 0}):
        assert main(["manuscript-pdf", str(folder / "config.yaml"), "--strict"]) == 0
    out["plain"] = (folder / "build" / "manuscript.pdf").read_bytes()
    return out


@pytest.fixture(scope="module")
def pdf_text(pdf_builds):
    return pdf_page_texts(pdf_builds["plain"])


def test_pdf_page_count(pdf_builds, pdf_text):
    n = pdf_page_count(pdf_builds["plain"])
    assert n >= 2
    assert len(pdf_text) == n
    assert pdf_page_count(pdf_builds["a"]) == n
    for k, page in enumerate(pdf_text, start=1):
        assert str(k) in page                                       # page number at the foot


def test_pdf_title_and_running_head(pdf_text):
    assert "Reproducible anisotropy analysis of a synthetic grade" in pdf_text[0]
    assert "A. Author, B. Author" in pdf_text[0]
    head = "Anisotropy of a synthetic grade"                       # running head from config.yaml
    n = len(pdf_text)
    assert not any(head in t for t in pdf_text[0])
    for k, page in enumerate(pdf_text[1:], start=2):
        assert any(t.startswith(head) for t in page), f"no running head on page {k}"
        assert f"{k} / {n}" in page


def test_pdf_figure_captions_numbered(pdf_text):
    lines = [t for page in pdf_text for t in page]
    assert lines.count("Fig. 1") == 1 and lines.count("Fig. 2") == 1     # bold caption prefixes
    assert lines.count("Table 1") == 1 and lines.count("Table 2") == 1
    assert "Fig. 3" not in " ".join(lines)


def test_pdf_cross_references_resolved(pdf_text):
    text = " ".join(t for page in pdf_text for t in page)
    assert "??" not in text
    assert "@fig:" not in text and "@tbl:" not in text
    assert "(Fig. 2)" in text and "Fig. 1 and Table 1" in text


def test_pdf_build_is_byte_identical(pdf_builds):
    a, b = pdf_builds["a"], pdf_builds["b"]
    assert a.startswith(b"%PDF") and b"/CreationDate" not in a
    assert sha256(a) == sha256(b)                                   # golden digest of the PDF bytes


# ============================================================================================== mining_io scope

# one stub per signature listed as "detected only" / "not supported" in docs/mining_io.md
_DETECT_STUBS = {
    "binary.dxf": (b"AutoCAD Binary DXF\r\n\x1a\x00", "detected-not-parsed", "binary_dxf"),
    "drawing.dwg": (b"AC1032\x00\x00\x00", "detected-not-parsed", "dwg"),
    "layer.shp": (b"\x00\x00\x27\x0a" + b"\x00" * 96, "detected-not-parsed", "esri_shapefile"),
    "dem_le.tif": (b"II*\x00\x08\x00\x00\x00", "detected-not-parsed", "tiff"),
    "dem_be.tif": (b"MM\x00*\x00\x00\x00\x08", "detected-not-parsed", "tiff"),
    "surfer6.grd": (b"DSBB\x0a\x00\x0a\x00", "detected-not-parsed", "surfer_binary_grid"),
    "surfer7.grd": (b"DSRB\x04\x00\x00\x00", "detected-not-parsed", "surfer_binary_grid"),
    "surfer_ascii.grd": (b"DSAA\n10 10\n", "detected-not-parsed", "surfer_ascii_grid"),
    "mesh.stl": (b"solid s\nfacet normal 0 0 1\n", "detected-not-parsed", "ascii_stl"),
    "line.pl": (b"GOCAD PLine 1\nHEADER {name:x}\n", "detected-not-parsed", "gocad_pline"),
    "report.pdf": (b"%PDF-1.4\n", "detected-not-parsed", "pdf"),
    "bundle.zip": (b"PK\x03\x04\x14\x00", "detected-not-parsed", "zip_container"),
    "store.sqlite": (b"SQLite format 3\x00", "detected-not-parsed", "sqlite"),
    "cube.h5": (b"\x89HDF\r\n\x1a\n", "detected-not-parsed", "hdf5"),
    "vendor_model.bin": (b"\x13\x37\x00\x01proprietary", "unknown", "binary"),
    "notes.txt": (b"just some notes\nnot a grid\n", "unknown", "text"),
}


def test_mining_io_cli_detects_unsupported_formats(tmp_path, capsys):
    files = []
    for name, (data, _, _) in _DETECT_STUBS.items():
        (tmp_path / name).write_bytes(data)
        files.append(str(tmp_path / name))
    assert main(["mining-io", "detect", *files]) == 0
    rows = {line.split()[2]: line.split()[:2] for line in capsys.readouterr().out.splitlines() if line.strip()}
    for name, (_, status, fmt) in _DETECT_STUBS.items():
        assert rows[name] == [status, fmt], name
