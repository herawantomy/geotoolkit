"""Command-line subcommand ``geotoolkit qaqc CONFIG [--out DIR] [--charts] [--fail-on-error]``.

Wire it into the main parser with ``register_cli(subparsers)``.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def _cmd_qaqc(args: argparse.Namespace) -> int:
    from .report import run_from_config

    result = run_from_config(args.config)
    paths = result.write(args.out, charts=args.charts)
    print(result.batches[["batch", "status", "reasons"]].to_string(index=False))
    failed = result.failed_batches()
    print(f"\n{len(failed)} failed batches, {result.count('error')} errors, {result.count('warning')} warnings "
          f"-> {paths['batch_status']}")
    return 1 if (args.fail_on_error and failed) else 0


def register_cli(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Add the ``qaqc`` subcommand to a ``geotoolkit`` argument parser and return it."""
    q = subparsers.add_parser("qaqc", help="assay QA/QC: CRMs, blanks, duplicates and batch status")
    q.add_argument("config", type=Path, help="YAML configuration file")
    q.add_argument("--out", type=Path, default=Path("qaqc_report"))
    q.add_argument("--charts", action="store_true", help="also write control charts and scatter plots (PNG)")
    q.add_argument("--fail-on-error", action="store_true", help="exit with code 1 if any batch fails")
    q.set_defaults(func=_cmd_qaqc)
    return q
