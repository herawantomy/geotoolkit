"""Command-line subcommands for the geochem module (registered by :func:`register_cli`)."""

from __future__ import annotations

import argparse
from pathlib import Path


def _cmd_geochem(args: argparse.Namespace) -> int:
    from .workflow import run_from_config

    result = run_from_config(args.config)
    paths = result.write(args.out, figures=not args.no_figures)
    print(result.threshold_table.to_string(index=False))
    errors = sum(1 for i in result.issues if i.severity == "error")
    print(f"\n{len(result.samples)} samples, {errors} errors -> {Path(args.out)} ({len(paths)} files)")
    return 1 if errors else 0


def _cmd_geochem_example(args: argparse.Namespace) -> int:
    from .synthetic import make_geochem_samples

    path = make_geochem_samples().write(args.out)
    print("wrote synthetic surface samples:", path)
    return 0


def register_cli(subparsers: argparse._SubParsersAction) -> None:
    """Add ``geochem`` and ``geochem-example`` to the top-level ``geotoolkit`` parser."""
    g = subparsers.add_parser("geochem", help="surface geochemistry: thresholds, maps, PCA and clustering")
    g.add_argument("config", type=Path, help="YAML configuration file")
    g.add_argument("--out", type=Path, default=Path("geochem_report"))
    g.add_argument("--no-figures", action="store_true", help="write tables only")
    g.set_defaults(func=_cmd_geochem)

    e = subparsers.add_parser("geochem-example", help="write the synthetic surface-sample dataset as CSV")
    e.add_argument("--out", type=Path, default=Path("geochem_example"))
    e.set_defaults(func=_cmd_geochem_example)
