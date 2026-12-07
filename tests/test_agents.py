import re
from importlib import resources

import pytest

from geotoolkit.agents import ROLES, ask_names, install_agents, render, resolve_names
from geotoolkit.cli import main


def test_defaults_are_complete_and_distinct():
    names = resolve_names()
    assert set(names) == {r.key for r in ROLES}
    assert len(set(names.values())) == len(ROLES)


def test_install_with_chosen_names(tmp_path):
    paths = install_agents(tmp_path, {"estimation": "Ada", "gis": "Mira", "review": "Rex", "reporting": "Noor"})
    assert len(paths) == 4
    est = (tmp_path / "ada-resource-estimation-assistant" / "SKILL.md").read_text(encoding="utf-8")
    assert "Act as Ada" in est and "Mira" in est and "Noor" in est and "Rex" in est
    assert re.search(r"^name: ada-resource-estimation-assistant$", est, re.M)
    for p in paths:
        assert "{{" not in p.read_text(encoding="utf-8")


def test_every_template_fills_all_placeholders():
    names = resolve_names()
    root = resources.files("geotoolkit.agents") / "templates"
    for r in ROLES:
        text = render((root / r.template / "SKILL.md").read_text(encoding="utf-8"), r, names)
        assert "{{" not in text and names[r.key] in text


def test_ask_names_uses_answers_and_defaults():
    answers = iter(["Ada", "", "Rex", ""])
    names = ask_names(lambda _q: next(answers))
    assert names["estimation"] == "Ada" and names["review"] == "Rex"
    assert names["gis"] == "GIS Assistant"


@pytest.mark.parametrize("bad", [{"estimation": "1bad"}, {"estimation": "a/b"}, {"unknown": "X"},
                                 {"estimation": "Same", "gis": "same"}])
def test_invalid_names_rejected(bad):
    with pytest.raises(ValueError):
        resolve_names(bad)


def test_existing_files_not_overwritten(tmp_path):
    install_agents(tmp_path)
    with pytest.raises(FileExistsError):
        install_agents(tmp_path)
    assert len(install_agents(tmp_path, overwrite=True)) == 4


def test_cli_init_non_interactive(tmp_path):
    rc = main(["agents", "init", "--target", str(tmp_path), "--name", "gis=Mira", "--yes"])
    assert rc == 0
    assert (tmp_path / "mira-gis-spatial-assurance" / "SKILL.md").exists()
