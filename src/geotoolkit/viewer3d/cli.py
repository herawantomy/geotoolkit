"""Command-line hook for the 3D viewer.

Register it in the main parser with ``register_cli(subparsers)``; it adds ``geotoolkit viewer3d CONFIG``.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def _cmd_viewer3d(args: argparse.Namespace) -> int:
    from . import build_viewer_from_config

    path = build_viewer_from_config(args.config, args.out)
    print(f"viewer written to {path}")
    return 0


def register_cli(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Add the ``viewer3d`` sub-command to an argparse sub-parser collection."""
    p = subparsers.add_parser("viewer3d", help="build a standalone 3D drillhole / block model viewer (HTML)")
    p.add_argument("config", type=Path, help="YAML configuration file")
    p.add_argument("--out", type=Path, default=None, help="output HTML (default: `output` in the config)")
    p.set_defaults(func=_cmd_viewer3d)
    return p
