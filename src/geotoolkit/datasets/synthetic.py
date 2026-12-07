"""Deterministic synthetic exploration dataset with known, planted errors.

The dataset imitates a small diamond-drilling programme on a local grid (no real location): collars, downhole
surveys, assay intervals, lithology logs and inserted QA/QC samples (certified reference materials, blanks and
field duplicates). A fixed seed makes every run identical, so tests can assert exact findings.

Planted errors (each is a test target for :mod:`geotoolkit.drillhole_qc` or :mod:`geotoolkit.qaqc`):

* ``DH0003`` duplicated in the collar table
* ``DH0005`` collar has no elevation
* ``DH0007`` collar far outside the project bounds
* ``DH0008`` survey with a dip outside -90..90
* ``DH0009`` survey station deeper than the hole's maximum depth
* ``DH0010`` assay intervals overlap (from 20 m)
* ``DH0011`` assay interval with ``from >= to``
* ``DH0012`` negative grade value
* ``DH0013`` assay interval deeper than max depth
* ``DH0099`` assay rows for a hole that has no collar (orphan)
* CRM ``STD-B`` fails in batch ``B003`` (value 4 SD high)
* blank ``BLK`` contaminated in batch ``B004``
* duplicate pair with 80 % relative difference in batch ``B002``
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2026
N_HOLES = 15
BOUNDS = {"xmin": 1000.0, "xmax": 3000.0, "ymin": 5000.0, "ymax": 7000.0}

# certified reference materials: element -> (certified mean, 1 standard deviation), Au in g/t, Cu in %
CRMS = {
    "STD-A": {"Au": (0.52, 0.02), "Cu": (0.31, 0.01)},
    "STD-B": {"Au": (2.10, 0.07), "Cu": (1.05, 0.03)},
}


@dataclass
class SyntheticDataset:
    """All tables of the synthetic programme."""

    collar: pd.DataFrame
    survey: pd.DataFrame
    assay: pd.DataFrame
    lithology: pd.DataFrame
    qaqc: pd.DataFrame
    crm: pd.DataFrame

    def write(self, folder: str | Path) -> dict[str, Path]:
        """Write every table as CSV into ``folder`` and return the paths.

        Args:
            folder: output folder; created if missing.

        Returns:
            Mapping of table name (``collar``, ``survey``, ``assay``, ``lithology``, ``qaqc``, ``crm``) to CSV path.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        paths = {}
        for name in ("collar", "survey", "assay", "lithology", "qaqc", "crm"):
            p = folder / f"{name}.csv"
            getattr(self, name).to_csv(p, index=False)
            paths[name] = p
        return paths


def _hole_ids(n: int) -> list[str]:
    return [f"DH{i:04d}" for i in range(1, n + 1)]


def make_dataset(seed: int = SEED) -> SyntheticDataset:
    """Build the synthetic dataset (identical for the same seed).

    Args:
        seed: random seed; the default reproduces the documented planted errors.

    Returns:
        The synthetic tables (local grid coordinates in m, depths in m, Au in g/t, Cu in %).
    """
    rng = np.random.default_rng(seed)
    holes = _hole_ids(N_HOLES)

    # --- collars on a rough 200 m grid with small jitter
    xs = 1200 + 200 * (np.arange(N_HOLES) % 5) + rng.normal(0, 10, N_HOLES)
    ys = 5400 + 250 * (np.arange(N_HOLES) // 5) + rng.normal(0, 10, N_HOLES)
    zs = 450 + 0.02 * (xs - 1000) - 0.01 * (ys - 5000) + rng.normal(0, 1.5, N_HOLES)
    depth = rng.choice([120.0, 150.0, 180.0, 200.0], N_HOLES)
    collar = pd.DataFrame({
        "hole_id": holes, "x": xs.round(2), "y": ys.round(2), "z": zs.round(2), "max_depth": depth,
        "azimuth": rng.choice([0.0, 90.0, 180.0, 270.0], N_HOLES), "dip": -60.0,
    })

    # --- surveys every 30 m with gentle deviation
    srows = []
    for h, d, az in zip(holes, collar.max_depth, collar.azimuth, strict=True):
        for k, depth_at in enumerate(np.arange(0, d + 1e-6, 30.0)):
            srows.append({"hole_id": h, "depth": float(depth_at), "azimuth": round(az + 0.4 * k, 2),
                          "dip": round(-60.0 + 0.3 * k, 2)})
    survey = pd.DataFrame(srows)

    # --- 1 m-scale assay intervals (2 m) with a mineralised zone around 60-80 m
    arows: list[dict[str, object]] = []
    lrows: list[dict[str, object]] = []
    for h, d in zip(holes, collar.max_depth, strict=True):
        for frm in np.arange(0, d, 2.0):
            to = min(frm + 2.0, d)
            zone = 60 <= frm < 80
            au = rng.lognormal(np.log(1.5 if zone else 0.03), 0.6)
            cu = rng.lognormal(np.log(0.8 if zone else 0.02), 0.5)
            arows.append({"hole_id": h, "from": float(frm), "to": float(to), "sample_id": f"S{len(arows)+1:06d}",
                          "Au": round(au, 3), "Cu": round(cu, 3), "batch": f"B{(len(arows) // 120) + 1:03d}"})
        for frm, to, lith in ((0, 12, "OX"), (12, 60, "AND"), (60, 80, "MSU"), (80, d, "AND")):
            lrows.append({"hole_id": h, "from": float(frm), "to": float(to), "lith": lith})
    assay = pd.DataFrame(arows)
    lithology = pd.DataFrame(lrows)

    # --- QA/QC insertions: each batch gets 1 CRM of each type, 1 blank and 1 field duplicate pair
    qrows = []
    for b in sorted(assay.batch.unique()):
        for crm, vals in CRMS.items():
            au_mean, au_sd = vals["Au"]
            cu_mean, cu_sd = vals["Cu"]
            qrows.append({"batch": b, "qc_type": "CRM", "qc_name": crm, "sample_id": f"{b}-{crm}",
                          "parent_id": None, "Au": round(rng.normal(au_mean, au_sd * 0.8), 3),
                          "Cu": round(rng.normal(cu_mean, cu_sd * 0.8), 3)})
        qrows.append({"batch": b, "qc_type": "BLANK", "qc_name": "BLK", "sample_id": f"{b}-BLK",
                      "parent_id": None, "Au": 0.003, "Cu": 0.002})
        in_batch = assay[assay.batch == b]
        parent = in_batch.iloc[len(in_batch) // 2]          # middle sample of the batch
        qrows.append({"batch": b, "qc_type": "FDUP", "qc_name": "FDUP", "sample_id": f"{b}-DUP",
                      "parent_id": parent.sample_id, "Au": round(parent.Au * rng.normal(1, 0.08), 3),
                      "Cu": round(parent.Cu * rng.normal(1, 0.06), 3)})
    qaqc = pd.DataFrame(qrows)

    crm = pd.DataFrame([{"qc_name": k, "element": e, "certified": m, "sd": s}
                        for k, v in CRMS.items() for e, (m, s) in v.items()])

    _plant_errors(collar, survey, assay, qaqc)
    collar = pd.concat([collar, collar[collar.hole_id == "DH0003"]], ignore_index=True)
    assay = pd.concat([assay, pd.DataFrame([{"hole_id": "DH0099", "from": 0.0, "to": 2.0, "sample_id": "S999999",
                                             "Au": 0.05, "Cu": 0.01, "batch": "B001"}])], ignore_index=True)
    return SyntheticDataset(collar, survey, assay, lithology, qaqc, crm)


def _plant_errors(collar: pd.DataFrame, survey: pd.DataFrame, assay: pd.DataFrame, qaqc: pd.DataFrame) -> None:
    """Insert the documented errors in place."""
    collar.loc[collar.hole_id == "DH0005", "z"] = np.nan
    collar.loc[collar.hole_id == "DH0007", ["x", "y"]] = [9500.0, 15500.0]
    survey.loc[(survey.hole_id == "DH0008") & (survey.depth == 30.0), "dip"] = -95.0
    md9 = float(collar.loc[collar.hole_id == "DH0009", "max_depth"].iloc[0])
    survey.loc[(survey.hole_id == "DH0009") & (survey.depth == 0.0), "depth"] = md9 + 25.0
    i10 = assay.index[(assay.hole_id == "DH0010") & (assay["from"] == 22.0)][0]
    assay.loc[i10, "from"] = 21.0
    i11 = assay.index[(assay.hole_id == "DH0011") & (assay["from"] == 40.0)][0]
    assay.loc[i11, "to"] = 40.0
    i12 = assay.index[(assay.hole_id == "DH0012") & (assay["from"] == 10.0)][0]
    assay.loc[i12, "Au"] = -0.5
    md13 = float(collar.loc[collar.hole_id == "DH0013", "max_depth"].iloc[0])
    last13 = assay.index[assay.hole_id == "DH0013"][-1]
    assay.loc[last13, "to"] = md13 + 6.0
    qaqc.loc[(qaqc.batch == "B003") & (qaqc.qc_name == "STD-B"), "Au"] = round(2.10 + 4 * 0.07, 3)
    qaqc.loc[(qaqc.batch == "B004") & (qaqc.qc_type == "BLANK"), "Au"] = 0.35
    dup = qaqc.index[(qaqc.batch == "B002") & (qaqc.qc_type == "FDUP")][0]
    parent = assay.loc[assay.sample_id == qaqc.loc[dup, "parent_id"], "Au"].iloc[0]
    qaqc.loc[dup, "Au"] = round(parent * 2.33, 3)   # 80 % relative difference to the parent
