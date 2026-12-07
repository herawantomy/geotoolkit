"""``geotoolkit agents init`` - name the agents and install their skill files."""

from __future__ import annotations

import argparse
from pathlib import Path

from .naming import ROLES, ask_names, install_agents, resolve_names


def _parse_pairs(pairs: list[str]) -> dict[str, str]:
    out = {}
    for p in pairs:
        if "=" not in p:
            raise SystemExit(f"--name expects role=Name, got {p!r}")
        k, v = p.split("=", 1)
        out[k.strip()] = v
    return out


def _cmd_init(args: argparse.Namespace) -> int:
    names = resolve_names(_parse_pairs(args.name)) if (args.name or args.yes) else ask_names()
    for path in install_agents(args.target, names, overwrite=args.force):
        print("wrote", path)
    return 0


def register_cli(subparsers: argparse._SubParsersAction) -> None:
    roles = ", ".join(f"{r.key} (default {r.default_name!r})" for r in ROLES)
    a = subparsers.add_parser("agents", help="install the AI agent skills under names you choose")
    asub = a.add_subparsers(dest="agents_command", required=True)
    i = asub.add_parser("init", help="ask for the agent names and write their SKILL.md files",
                        description=f"Roles: {roles}.")
    i.add_argument("--target", type=Path, default=Path(".claude/skills"), help="folder for the skills")
    i.add_argument("--name", action="append", default=[], metavar="ROLE=NAME",
                   help="set a name without asking, e.g. --name estimation=Ada (repeatable)")
    i.add_argument("--yes", action="store_true", help="do not ask; use defaults for unnamed roles")
    i.add_argument("--force", action="store_true", help="overwrite existing skill files")
    i.set_defaults(func=_cmd_init)
