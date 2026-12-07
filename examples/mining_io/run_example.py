"""Write the synthetic sample files, detect their formats, QC them and convert the surfaces to OBJ.

    python examples/mining_io/run_example.py [output_folder]      # default: ./mining_io_example

Everything is synthetic (see ``geotoolkit/mining_io/synthetic.py`` for the planted defects).
"""

from __future__ import annotations

import sys
from pathlib import Path

from geotoolkit.common import issues_to_frame
from geotoolkit.mining_io import DxfContent, check_file, detect_format, read_any, write_obj
from geotoolkit.mining_io.synthetic import write_samples


def main(out: Path) -> None:
    paths = write_samples(out / "samples")

    print("Format detection")
    for path in paths.values():
        info = detect_format(path)
        print(f"  {path.name:<20} {info.status:<20} {info.format}")

    issues = [i for path in paths.values() for i in check_file(path)]
    table = issues_to_frame(issues)
    table.to_csv(out / "qc_issues.csv", index=False)
    print(f"\nQC: {len(table)} findings, {int((table.severity == 'error').sum())} errors -> {out / 'qc_issues.csv'}")
    print(table.loc[table.severity != "info", ["severity", "check", "message"]].to_string(index=False))

    for key in ("tsurf", "dxf"):
        obj = read_any(paths[key])
        target = out / f"{paths[key].stem}_{key}.obj"
        if isinstance(obj, DxfContent):
            write_obj(target, [obj.surface], obj.polylines)
        else:
            write_obj(target, obj)
        print(f"converted {paths[key].name} -> {target.name}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("mining_io_example"))
