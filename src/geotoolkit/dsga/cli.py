"""Command-line subcommands for the dsga module (registered by :func:`register_cli`)."""

from __future__ import annotations

import argparse
from pathlib import Path


def _cmd_dsga(args: argparse.Namespace) -> int:
    from .workflow import run_from_config

    result = run_from_config(args.config)
    paths = result.write(args.out, figures=not args.no_figures)
    s = result.shape
    print(f"high grade: {len(result.high_grade)} composites >= {result.threshold:.3g}")
    print(f"shoot axis    {s.long_axis[1]:5.1f} -> {s.long_axis[0]:05.1f}")
    print(f"grade plane   {s.plane[1]:5.1f} -> {s.plane[0]:05.1f}   pitch {s.pitch:.0f}")
    print(f"Flinn k       {s.flinn_k:.2f} ({s.shape})")
    if not result.comparison.empty:
        print("\n" + result.comparison.round(1).to_string(index=False))
    print(f"\n-> {Path(args.out)} ({len(paths)} files)")
    return 0


def _cmd_dsga_example(args: argparse.Namespace) -> int:
    from .synthetic import make_ore_shoot

    path = make_ore_shoot().write(args.out)
    print("wrote synthetic ore-shoot composites:", path)
    return 0


def register_cli(subparsers: argparse._SubParsersAction) -> None:
    """Add ``dsga`` and ``dsga-example`` to the top-level ``geotoolkit`` parser."""
    d = subparsers.add_parser("dsga", help="structural-grade analysis: shoot axis, grade plane, Flinn k")
    d.add_argument("config", type=Path, help="YAML configuration file")
    d.add_argument("--out", type=Path, default=Path("dsga_report"))
    d.add_argument("--no-figures", action="store_true", help="write tables only")
    d.set_defaults(func=_cmd_dsga)

    e = subparsers.add_parser("dsga-example", help="write the synthetic ore-shoot composites as CSV")
    e.add_argument("--out", type=Path, default=Path("dsga_example"))
    e.set_defaults(func=_cmd_dsga_example)
