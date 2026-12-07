"""Command-line hook for the estimation workflow.

Register it in the main parser with ``register_cli(subparsers)``; it adds ``geotoolkit estimation CONFIG``.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def _cmd_estimation(args: argparse.Namespace) -> int:
    from . import run_from_config

    result = run_from_config(args.config)
    paths = result.write(args.out)
    s = result.summary
    print(f"{s['composites']} composites from {s['holes_used']} holes; cap {s['cap']} {s['grade']}; "
          f"{s['blocks_estimated']} blocks estimated")
    print(result.global_mean.to_string(index=False))
    print(f"\noutputs written to {paths['summary'].parent}")
    return 0


def register_cli(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Add the ``estimation`` sub-command to an argparse sub-parser collection."""
    p = subparsers.add_parser("estimation", help="composite, top-cut, variogram, IDW baseline and validation")
    p.add_argument("config", type=Path, help="YAML configuration file")
    p.add_argument("--out", type=Path, default=Path("estimation_report"))
    p.set_defaults(func=_cmd_estimation)
    return p
