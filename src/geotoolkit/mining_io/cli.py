"""``geotoolkit mining-io ...`` sub-commands. Hook into the main parser with :func:`register_cli`."""

from __future__ import annotations

import argparse
from pathlib import Path

from geotoolkit.common import issues_to_frame, summarise


def _cmd_samples(args: argparse.Namespace) -> int:
    from .synthetic import write_samples

    paths = write_samples(args.out)
    print("wrote synthetic samples:", ", ".join(p.name for p in paths.values()))
    return 0


def _cmd_detect(args: argparse.Namespace) -> int:
    from .detect import detect_format

    for path in args.files:
        info = detect_format(path)
        print(f"{info.status:<20} {info.format:<20} {Path(path).name}  ({info.reason})")
    return 0


def _cmd_qc(args: argparse.Namespace) -> int:
    from .qc import check_file

    issues = [i for path in args.files for i in check_file(path, expect_closed=args.expect_closed or None)]
    frame = issues_to_frame(issues)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(args.out, index=False)
    print(summarise(issues).to_string(index=False))
    n_err = sum(1 for i in issues if i.severity == "error")
    print(f"\n{n_err} errors in {len(args.files)} file(s)" + (f" -> {args.out}" if args.out else ""))
    return 1 if (args.fail_on_error and n_err) else 0


def _cmd_to_obj(args: argparse.Namespace) -> int:
    from .dxf import DxfContent
    from .mesh import write_obj
    from .qc import read_any

    obj = read_any(args.source)
    if isinstance(obj, DxfContent):
        surfaces = [obj.surface] if obj.surface.n_triangles else []
        write_obj(args.out, surfaces, obj.polylines)
    elif isinstance(obj, list):
        write_obj(args.out, obj)
    else:
        print("only surface formats (TSurf, DXF, OBJ) can be converted to OBJ")
        return 2
    print(f"wrote {args.out}")
    return 0


def register_cli(subparsers: argparse._SubParsersAction) -> None:
    """Add the ``mining-io`` command (samples, detect, qc, to-obj) to the main ``geotoolkit`` parser."""
    m = subparsers.add_parser("mining-io", help="read, detect and QC open mining interchange formats")
    sub = m.add_subparsers(dest="mining_io_command", required=True)

    s = sub.add_parser("samples", help="write the synthetic sample files")
    s.add_argument("--out", type=Path, default=Path("mining_io_samples"))
    s.set_defaults(func=_cmd_samples)

    d = sub.add_parser("detect", help="classify files as supported / detected-not-parsed / unknown")
    d.add_argument("files", nargs="+", type=Path)
    d.set_defaults(func=_cmd_detect)

    q = sub.add_parser("qc", help="quality-check grids and surfaces")
    q.add_argument("files", nargs="+", type=Path)
    q.add_argument("--out", type=Path, help="write all issues to this CSV")
    q.add_argument("--expect-closed", action="store_true", help="treat open surfaces as errors (solids)")
    q.add_argument("--fail-on-error", action="store_true", help="exit with code 1 if any error is found")
    q.set_defaults(func=_cmd_qc)

    o = sub.add_parser("to-obj", help="convert a TSurf, DXF or OBJ file to Wavefront OBJ")
    o.add_argument("source", type=Path)
    o.add_argument("out", type=Path)
    o.set_defaults(func=_cmd_to_obj)
