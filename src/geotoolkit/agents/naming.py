"""Install the agent skill templates under names chosen by the user.

The package ships role-based skill templates (no personal names). Each template contains placeholders:

* ``{{AGENT_NAME}}`` - the name of the agent the skill defines;
* ``{{ESTIMATION_AGENT}}``, ``{{GIS_AGENT}}``, ``{{REVIEW_AGENT}}``, ``{{REPORTING_AGENT}}`` - the names of the
  other agents, so cross-references read naturally ("route spatial checks to <your GIS agent's name>").

:func:`install_agents` replaces the placeholders and writes ready-to-use ``SKILL.md`` files, one folder per agent,
into a target folder such as ``.claude/skills``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path


@dataclass(frozen=True)
class Role:
    key: str            # short key used on the command line, e.g. "estimation"
    template: str       # template folder name
    placeholder: str    # placeholder other skills use to refer to this agent
    default_name: str
    question: str


ROLES: tuple[Role, ...] = (
    Role("estimation", "resource-estimation-assistant", "ESTIMATION_AGENT", "Resource Assistant",
         "Name for the geology and resource-estimation assistant"),
    Role("gis", "gis-spatial-assurance", "GIS_AGENT", "GIS Assistant",
         "Name for the GIS and spatial-assurance assistant"),
    Role("review", "independent-reviewer", "REVIEW_AGENT", "Reviewer",
         "Name for the independent reviewer"),
    Role("reporting", "reporting-assurance", "REPORTING_AGENT", "Reporting Assistant",
         "Name for the reporting and assurance lead"),
)
_NAME_OK = re.compile(r"^[A-Za-z][A-Za-z0-9 ._-]{0,39}$")


def role_keys() -> list[str]:
    return [r.key for r in ROLES]


def validate_name(name: str) -> str:
    """Return the cleaned name or raise ``ValueError`` (letters first, max 40 safe characters)."""
    name = name.strip()
    if not _NAME_OK.match(name):
        raise ValueError(f"invalid agent name {name!r}: start with a letter; use letters, digits, space . _ -")
    return name


def resolve_names(given: dict[str, str] | None = None) -> dict[str, str]:
    """Complete a ``{role_key: name}`` mapping with defaults and validate every name."""
    given = given or {}
    unknown = set(given) - set(role_keys())
    if unknown:
        raise ValueError(f"unknown role(s): {', '.join(sorted(unknown))}; choose from {', '.join(role_keys())}")
    names = {r.key: validate_name(given.get(r.key, r.default_name)) for r in ROLES}
    if len({n.lower() for n in names.values()}) < len(names):
        raise ValueError("each agent needs a different name")
    return names


def ask_names(ask: Callable[[str], str] = input) -> dict[str, str]:
    """Ask for each agent name interactively; an empty answer keeps the default."""
    given = {}
    for r in ROLES:
        answer = ask(f"{r.question} [{r.default_name}]: ").strip()
        if answer:
            given[r.key] = answer
    return resolve_names(given)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def render(template_text: str, role: Role, names: dict[str, str]) -> str:
    """Fill the placeholders of one template."""
    text = template_text.replace("{{AGENT_NAME}}", names[role.key])
    for r in ROLES:
        text = text.replace("{{" + r.placeholder + "}}", names[r.key])
    # skill id in the front matter becomes '<name>-<role>' so several installs can coexist
    text = re.sub(r"^name: .*$", f"name: {_slug(names[role.key])}-{role.template}", text, count=1, flags=re.M)
    leftover = re.findall(r"\{\{[A-Z_]+\}\}", text)
    if leftover:
        raise ValueError(f"unfilled placeholders in {role.template}: {sorted(set(leftover))}")
    return text


def install_agents(target: str | Path, names: dict[str, str] | None = None, overwrite: bool = False) -> list[Path]:
    """Write one ``<name>-<role>/SKILL.md`` per agent into ``target`` and return the written paths."""
    names = resolve_names(names)
    target = Path(target)
    written = []
    root = resources.files("geotoolkit.agents") / "templates"
    for r in ROLES:
        text = render((root / r.template / "SKILL.md").read_text(encoding="utf-8"), r, names)
        out = target / f"{_slug(names[r.key])}-{r.template}" / "SKILL.md"
        if out.exists() and not overwrite:
            raise FileExistsError(f"{out} exists; use overwrite=True (--force) to replace it")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        written.append(out)
    return written
