"""Repository policy: the public repository must not contain absolute local paths, e-mail addresses or
large embedded binaries. (Project-specific name checks run in the maintainer's pre-publication scan.)"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEXT = {".py", ".md", ".yaml", ".yml", ".toml", ".cff", ".txt", ".csv", ".json", ".html"}
SKIP = {".git", "build", "dist", "site", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv"}

PATTERNS = {
    "windows user path": re.compile(r"[A-Za-z]:[\\/]+Users[\\/]", re.I),
    "mapped drive path": re.compile(r"\b[D-Z]:\\\\?(?:Data|Work|Projects|MISC)\b", re.I),
    "e-mail address": re.compile(r"[\w.+-]+@(?!users\.noreply\.github\.com)[\w-]+\.[\w.]+"),
    "embedded image": re.compile(r"base64,[A-Za-z0-9+/=]{200,}"),
}
ALLOWED_EMAIL_FILES = {"test_repo_policy.py"}


def _files():
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix.lower() in TEXT and not (SKIP & set(p.relative_to(ROOT).parts)) \
                and not any(part.endswith(".egg-info") for part in p.parts):
            yield p


@pytest.mark.parametrize("name", sorted(PATTERNS))
def test_no_forbidden_pattern(name):
    pat, hits = PATTERNS[name], []
    for p in _files():
        if name == "e-mail address" and p.name in ALLOWED_EMAIL_FILES:
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if pat.search(line):
                hits.append(f"{p.relative_to(ROOT)}:{i}")
    assert not hits, f"{name} found in: {hits[:10]}"


UTM_LIKE = re.compile(r"(?<![\w.])\d{6,7}\.\d+(?![\w.])|(?<![\w.])\d{6,7}(?![\w.])")


def test_coordinates_are_synthetic():
    """Example data, configs, docs and tests use local grids (< 100 000 m). Six- or seven-digit numbers look
    like real projected coordinates (UTM eastings / northings) and must not appear."""
    hits = []
    for p in _files():
        rel = p.relative_to(ROOT)
        if rel.parts[0] not in ("examples", "docs", "tests") or p.name == "test_repo_policy.py":
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if UTM_LIKE.search(line):
                hits.append(f"{rel}:{i}")
    assert not hits, f"real-looking coordinates found in: {hits[:10]}"


def test_no_large_files():
    big = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
           if p.is_file() and not (SKIP & set(p.relative_to(ROOT).parts)) and p.stat().st_size > 1_000_000]
    assert not big, f"files over 1 MB: {big}"
