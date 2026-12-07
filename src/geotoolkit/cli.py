"""Command-line entry point: ``geotoolkit <command> ...``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _cmd_example_data(args: argparse.Namespace) -> int:
    from geotoolkit.datasets import make_dataset

    paths = make_dataset().write(args.out)
    print("wrote synthetic dataset:", ", ".join(str(p) for p in paths.values()))
    return 0


def _cmd_drillhole_qc(args: argparse.Namespace) -> int:
    from geotoolkit.drillhole_qc import validate_from_config

    result = validate_from_config(args.config)
    paths = result.write(args.out)
    print(result.summary.to_string(index=False))
    print(f"\n{result.count('error')} errors, {result.count('warning')} warnings -> {paths['issues']}")
    return 1 if (args.fail_on_error and result.count("error")) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="geotoolkit", description="Exploration and resource-geology workflows.")
    sub = p.add_subparsers(dest="command", required=True)

    e = sub.add_parser("example-data", help="write the synthetic example dataset as CSV")
    e.add_argument("--out", type=Path, default=Path("example_data"))
    e.set_defaults(func=_cmd_example_data)

    d = sub.add_parser("drillhole-qc", help="validate collar, survey and interval tables")
    d.add_argument("config", type=Path, help="YAML configuration file")
    d.add_argument("--out", type=Path, default=Path("drillhole_qc_report"))
    d.add_argument("--fail-on-error", action="store_true", help="exit with code 1 if any error is found")
    d.set_defaults(func=_cmd_drillhole_qc)

    # module subcommands (each module owns its own parser in <module>/cli.py)
    from geotoolkit.agents.cli import register_cli as register_agents
    from geotoolkit.dsga.cli import register_cli as register_dsga
    from geotoolkit.estimation.cli import register_cli as register_estimation
    from geotoolkit.geochem.cli import register_cli as register_geochem
    from geotoolkit.manuscript_pdf.cli import register_cli as register_manuscript_pdf
    from geotoolkit.mining_io.cli import register_cli as register_mining_io
    from geotoolkit.qaqc.cli import register_cli as register_qaqc
    from geotoolkit.viewer3d.cli import register_cli as register_viewer3d

    register_qaqc(sub)
    register_geochem(sub)
    register_dsga(sub)
    register_estimation(sub)
    register_viewer3d(sub)
    register_mining_io(sub)
    register_manuscript_pdf(sub)
    register_agents(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
