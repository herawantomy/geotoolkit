"""Deterministic synthetic surface geochemistry with a planted NE-trending anomaly.

The survey imitates a soil / rock-chip programme on a local grid (no real location): samples on a jittered
50 m grid over a 2000 m x 1600 m area, two mapped background units with different base-metal levels, and a
gold-arsenic-silver anomaly along a NE-trending (045) structure through the centre of the area. Values below
the detection limit are coded as the negative detection limit (``-DL``), the usual laboratory convention.

The planted zone is known exactly (:func:`planted_zone`), so tests can check that anomaly thresholds, maps and
multivariate methods recover it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2031
ELEMENTS: tuple[str, ...] = ("Au", "Ag", "As", "Cu", "Pb", "Zn")
UNITS: dict[str, str] = {"Au": "ppb", "Ag": "ppm", "As": "ppm", "Cu": "ppm", "Pb": "ppm", "Zn": "ppm"}
DETECTION_LIMITS: dict[str, float] = {"Au": 2.0, "Ag": 0.05, "As": 2.0, "Cu": 1.0, "Pb": 2.0, "Zn": 2.0}
EXTENT: dict[str, float] = {"xmin": 0.0, "xmax": 2000.0, "ymin": 0.0, "ymax": 1600.0}

# planted anomaly: centre, strike azimuth (degrees from north), half length and half width (m)
ZONE: dict[str, float] = {"cx": 1000.0, "cy": 800.0, "azimuth": 45.0, "half_length": 600.0, "half_width": 100.0}

# background medians per mapped unit (same units as UNITS)
_BACKGROUND = {
    "felsic": {"Au": 2.0, "Ag": 0.06, "As": 4.0, "Cu": 15.0, "Pb": 18.0, "Zn": 40.0},
    "mafic": {"Au": 3.0, "Ag": 0.05, "As": 3.0, "Cu": 70.0, "Pb": 8.0, "Zn": 110.0},
}
# natural-log enrichment at the centre line of the planted zone
_ENRICHMENT = {"Au": 3.0, "Ag": 2.0, "As": 2.0, "Cu": 0.3, "Pb": 0.8, "Zn": 0.0}


@dataclass
class GeochemDataset:
    """Synthetic surface samples plus their reporting units and detection limits."""

    samples: pd.DataFrame
    units: dict[str, str] = field(default_factory=lambda: dict(UNITS))
    detection_limits: dict[str, float] = field(default_factory=lambda: dict(DETECTION_LIMITS))

    @property
    def elements(self) -> tuple[str, ...]:
        """Element names, in the order of :attr:`units`."""
        return tuple(self.units)

    def write(self, folder: str | Path, name: str = "samples.csv") -> Path:
        """Write the sample table as CSV into ``folder`` and return its path.

        Args:
            folder: output folder, created if needed.
            name: CSV file name.

        Returns:
            Path of the written CSV.
        """
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        self.samples.to_csv(path, index=False)
        return path


def zone_coordinates(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (along-strike, across-strike) distances in metres from the planted zone's centre line."""
    az = np.radians(ZONE["azimuth"])
    dx, dy = np.asarray(x, float) - ZONE["cx"], np.asarray(y, float) - ZONE["cy"]
    along = dx * np.sin(az) + dy * np.cos(az)
    across = dx * np.cos(az) - dy * np.sin(az)
    return along, across


def planted_zone(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Boolean mask: True where a sample lies inside the planted anomalous corridor.

    Args:
        x: sample eastings (m).
        y: sample northings (m).

    Returns:
        Boolean array, one value per sample.
    """
    along, across = zone_coordinates(x, y)
    return (np.abs(along) <= ZONE["half_length"]) & (np.abs(across) <= ZONE["half_width"])


def _mapped_unit(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Two background units separated by a sinuous E-W contact."""
    contact = 650.0 + 150.0 * np.sin(x / 400.0)
    return np.where(y < contact, "mafic", "felsic")


def _anomaly_weight(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """0..1 intensity of the planted anomaly: Gaussian across strike, tapered beyond the zone ends."""
    along, across = zone_coordinates(x, y)
    beyond = np.maximum(np.abs(along) - ZONE["half_length"], 0.0)
    return np.exp(-0.5 * (across / 60.0) ** 2) * np.exp(-((beyond / 80.0) ** 2))


def _code_below_detection(values: np.ndarray, dl: float) -> np.ndarray:
    """Replace values below the detection limit with ``-dl`` (laboratory convention)."""
    return np.where(values < dl, -dl, values)


def make_geochem_samples(spacing: float = 50.0, seed: int = SEED) -> GeochemDataset:
    """Build the synthetic survey (identical for the same ``spacing`` and ``seed``).

    Args:
        spacing: sample grid spacing in m.
        seed: random seed.

    Returns:
        Samples with ``sample_id``, ``x``, ``y`` (m), ``geology`` and one column per element (Au in ppb, others
        in ppm; below detection coded ``-DL``), with units and detection limits.
    """
    rng = np.random.default_rng(seed)
    gx = np.arange(EXTENT["xmin"] + spacing / 2, EXTENT["xmax"], spacing)
    gy = np.arange(EXTENT["ymin"] + spacing / 2, EXTENT["ymax"], spacing)
    xx, yy = np.meshgrid(gx, gy)
    x = xx.ravel() + rng.uniform(-5, 5, xx.size)
    y = yy.ravel() + rng.uniform(-5, 5, yy.size)
    n = x.size
    unit = _mapped_unit(x, y)
    weight = _anomaly_weight(x, y)
    regolith = rng.normal(0.0, 0.25, n)          # shared factor (e.g. clay / Fe-oxide content) for base metals

    data: dict[str, np.ndarray] = {}
    for el in ELEMENTS:
        median = np.where(unit == "mafic", _BACKGROUND["mafic"][el], _BACKGROUND["felsic"][el])
        shared = regolith if el in ("Cu", "Pb", "Zn") else 0.0
        log_v = np.log(median) + rng.normal(0.0, 0.5, n) + shared + _ENRICHMENT[el] * weight
        decimals = 3 if el == "Ag" else 1
        data[el] = _code_below_detection(np.round(np.exp(log_v), decimals), DETECTION_LIMITS[el])

    samples = pd.DataFrame({"sample_id": [f"SS{i:05d}" for i in range(1, n + 1)],
                            "x": x.round(1), "y": y.round(1), "geology": unit, **data})
    return GeochemDataset(samples)
