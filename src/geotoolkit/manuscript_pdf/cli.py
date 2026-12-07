"""``geotoolkit manuscript-pdf ...`` command. Hook into the main parser with :func:`register_cli`."""

from __future__ import annotations

import argparse
from pathlib import Path


def _cmd_manuscript_pdf(args: argparse.Namespace) -> int:
    from .build import build_from_config, build_pdf

    if args.source.suffix.lower() in (".yaml", ".yml"):
        result = build_from_config(args.source)
    else:
        result = build_pdf(args.source, args.out, columns=args.columns, running_head=args.running_head)
    print(f"wrote {result.path} ({result.n_pages} pages, {len(result.figure_numbers)} figures, "
          f"{len(result.table_numbers)} tables)")
    for w in result.warnings:
        print("warning:", w)
    return 1 if (args.strict and result.warnings) else 0


def register_cli(subparsers: argparse._SubParsersAction) -> None:
    """Add the ``manuscript-pdf`` command to the main ``geotoolkit`` parser."""
    m = subparsers.add_parser("manuscript-pdf", help="build a PDF from a Markdown manuscript (matplotlib only)")
    m.add_argument("source", type=Path, help="Markdown manuscript, or a YAML config with a 'manuscript' key")
    m.add_argument("--out", type=Path, help="output PDF (default: manuscript name with .pdf)")
    m.add_argument("--columns", type=int, choices=(1, 2), default=2)
    m.add_argument("--running-head", help="text for the running head (default: shortened title)")
    m.add_argument("--strict", action="store_true", help="exit with code 1 if there are warnings")
    m.set_defaults(func=_cmd_manuscript_pdf)
