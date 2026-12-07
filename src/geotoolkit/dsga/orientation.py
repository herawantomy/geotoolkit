"""Orientation conventions and spherical geometry for structural analysis.

Conventions (used throughout :mod:`geotoolkit.dsga`):

* Coordinates are right-handed ``(east, north, up)``.
* A **line** is ``(trend, plunge)`` in degrees: trend clockwise from north 0-360, plunge downward 0-90.
  Lines are axial (a line and its opposite are the same), so vectors are folded to the lower hemisphere.
* A **plane** is ``(dip_direction, dip)`` in degrees. Its pole is the line ``(dip_direction + 180, 90 - dip)``.
* Stereonet plots use the equal-area (Schmidt) lower-hemisphere projection, primitive radius 1.
"""

from __future__ import annotations

import numpy as np

Line = tuple[float, float]
Plane = tuple[float, float]


def line_to_vector(trend: float, plunge: float) -> np.ndarray:
    """Unit vector ``(east, north, up)`` pointing down-plunge.

    Args:
        trend: trend of the line (degrees clockwise from north).
        plunge: plunge of the line (degrees, positive downwards).

    Returns:
        Unit vector ``(east, north, up)`` of shape ``(3,)``.
    """
    t, p = np.radians(trend), np.radians(plunge)
    return np.array([np.cos(p) * np.sin(t), np.cos(p) * np.cos(t), -np.sin(p)])


def vector_to_line(v: np.ndarray) -> Line:
    """``(trend, plunge)`` of a vector, folded to the lower hemisphere (plunge >= 0).

    Args:
        v: vector ``(east, north, up)``; need not be a unit vector.

    Returns:
        ``(trend, plunge)`` in degrees, trend 0-360, plunge 0-90.
    """
    v = np.asarray(v, dtype=float)
    v = v / np.linalg.norm(v)
    if v[2] > 0 or (v[2] == 0 and (v[0] < 0 or (v[0] == 0 and v[1] < 0))):
        v = -v
    trend = float(np.degrees(np.arctan2(v[0], v[1])) % 360.0)
    plunge = float(np.degrees(np.arcsin(np.clip(-v[2], -1.0, 1.0))))
    return trend, plunge


def plane_to_pole(dip_direction: float, dip: float) -> Line:
    """Pole (normal) of a plane as a lower-hemisphere line.

    Args:
        dip_direction: dip direction of the plane (degrees clockwise from north).
        dip: dip of the plane (degrees, 0-90).

    Returns:
        ``(trend, plunge)`` of the pole in degrees.
    """
    return (dip_direction + 180.0) % 360.0, 90.0 - dip


def pole_to_plane(trend: float, plunge: float) -> Plane:
    """Plane ``(dip_direction, dip)`` whose pole is the given line.

    Args:
        trend: trend of the pole (degrees).
        plunge: plunge of the pole (degrees, 0-90).

    Returns:
        ``(dip_direction, dip)`` of the plane in degrees.
    """
    return (trend + 180.0) % 360.0, 90.0 - plunge


def plane_normal(dip_direction: float, dip: float) -> np.ndarray:
    """Unit normal vector of a plane (its lower-hemisphere pole)."""
    return line_to_vector(*plane_to_pole(dip_direction, dip))


def strike_vector(dip_direction: float) -> np.ndarray:
    """Horizontal unit vector along strike (right-hand rule: strike = dip direction - 90)."""
    return line_to_vector(dip_direction - 90.0, 0.0)


def dip_vector(dip_direction: float, dip: float) -> np.ndarray:
    """Unit vector pointing down the dip of a plane."""
    return line_to_vector(dip_direction, dip)


def angle_between_lines(a: Line, b: Line) -> float:
    """Acute angle (0-90 degrees) between two axial lines.

    Args:
        a: first line ``(trend, plunge)`` in degrees.
        b: second line ``(trend, plunge)`` in degrees.

    Returns:
        Angle in degrees, 0-90.
    """
    c = abs(float(line_to_vector(*a) @ line_to_vector(*b)))
    return float(np.degrees(np.arccos(np.clip(c, 0.0, 1.0))))


def angle_between_planes(a: Plane, b: Plane) -> float:
    """Acute dihedral angle (0-90 degrees) between two planes (angle between their poles).

    Args:
        a: first plane ``(dip_direction, dip)`` in degrees.
        b: second plane ``(dip_direction, dip)`` in degrees.

    Returns:
        Angle in degrees, 0-90.
    """
    return angle_between_lines(plane_to_pole(*a), plane_to_pole(*b))


def angle_line_to_plane(line: Line, plane: Plane) -> float:
    """Angle (0-90 degrees) between a line and a plane; 0 means the line lies in the plane.

    Args:
        line: line ``(trend, plunge)`` in degrees.
        plane: plane ``(dip_direction, dip)`` in degrees.

    Returns:
        Angle in degrees, 0-90.
    """
    return 90.0 - angle_between_lines(line, plane_to_pole(*plane))


def pitch(line: Line, plane: Plane) -> float:
    """Pitch (rake) of a line in a plane, 0-180 degrees from the strike direction (right-hand rule).

    The line is first projected into the plane, so a line slightly off the plane still gets a pitch.

    Args:
        line: line ``(trend, plunge)`` in degrees.
        plane: plane ``(dip_direction, dip)`` in degrees.

    Returns:
        Pitch in degrees, 0-180, measured in the plane from the strike direction.
    """
    n = plane_normal(*plane)
    v = line_to_vector(*line)
    v = v - (v @ n) * n
    s, d = strike_vector(plane[0]), dip_vector(*plane)
    angle = float(np.degrees(np.arctan2(v @ d, v @ s))) % 180.0
    # a tiny negative angle (floating-point noise, platform dependent) wraps to ~180; 180 and 0 are the same line
    return 0.0 if angle > 180.0 - 1e-9 else angle


def line_in_plane(dip_direction: float, dip: float, plunge: float, side: str = "strike") -> Line:
    """Line with the given plunge lying in a plane.

    Two lines satisfy this; ``side="strike"`` returns the one between the strike direction (dip direction
    - 90) and the dip direction, ``side="antistrike"`` the one on the other side of the dip direction.

    Args:
        dip_direction: dip direction of the plane (degrees).
        dip: dip of the plane (degrees).
        plunge: plunge of the wanted line (degrees, 0 to ``dip``).
        side: ``"strike"`` or ``"antistrike"`` (see above).

    Returns:
        ``(trend, plunge)`` of the line in degrees.

    Raises:
        ValueError: ``plunge`` is outside 0 to ``dip``, or ``side`` is not ``"strike"`` or ``"antistrike"``.
    """
    if not 0 <= plunge <= dip:
        raise ValueError("plunge must be between 0 and the dip of the plane")
    if side not in ("strike", "antistrike"):
        raise ValueError("side must be 'strike' or 'antistrike'")
    if dip >= 90.0:
        offset = 0.0 if plunge >= 90.0 else 90.0
    else:
        offset = float(np.degrees(np.arccos(np.tan(np.radians(plunge)) / np.tan(np.radians(dip)))))
    trend = dip_direction - offset if side == "strike" else dip_direction + offset
    return trend % 360.0, float(plunge)


def equal_area_xy(trend: float | np.ndarray, plunge: float | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Equal-area lower-hemisphere projection of lines; horizontal lines plot on the unit circle.

    Args:
        trend: trend(s) of the lines (degrees).
        plunge: plunge(s) of the lines (degrees).

    Returns:
        ``(x, y)`` arrays of projected positions (primitive radius 1, north = +y).
    """
    t, p = np.radians(np.asarray(trend, float)), np.radians(np.asarray(plunge, float))
    r = np.sqrt(2.0) * np.sin((np.pi / 2 - p) / 2.0)
    return r * np.sin(t), r * np.cos(t)


def great_circle(dip_direction: float, dip: float, n: int = 181) -> tuple[np.ndarray, np.ndarray]:
    """Equal-area trace of a plane: the lines in the plane from one strike end to the other.

    Args:
        dip_direction: dip direction of the plane (degrees).
        dip: dip of the plane (degrees).
        n: number of points along the trace.

    Returns:
        ``(x, y)`` arrays of the projected trace, each of length ``n``.
    """
    s, d = strike_vector(dip_direction), dip_vector(dip_direction, dip)
    angles = np.linspace(0.0, np.pi, n)
    vecs = np.outer(np.cos(angles), s) + np.outer(np.sin(angles), d)   # all in the lower hemisphere
    trend = np.degrees(np.arctan2(vecs[:, 0], vecs[:, 1]))
    plunge = np.degrees(np.arcsin(np.clip(-vecs[:, 2], -1.0, 1.0)))
    return equal_area_xy(trend, plunge)
