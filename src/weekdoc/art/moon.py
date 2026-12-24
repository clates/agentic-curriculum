"""The Moon's phases as geometry: the one place that knows which side is dark.

Phases are numbered 0 to 7 from new Moon, an eighth of the cycle apart. ``shadow_path`` is the
dark part as someone in the Northern Hemisphere sees it: the light grows from the right until the
full Moon, then shrinks towards the left.
"""

from __future__ import annotations

import math

PHASES = (
    "new moon",
    "waxing crescent",
    "first quarter",
    "waxing gibbous",
    "full moon",
    "waning gibbous",
    "third quarter",
    "waning crescent",
)


def _n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def shadow_path(cx: float, cy: float, r: float, phase: int) -> str:
    """SVG path of the dark part of the Moon's face at ``phase`` (empty at full Moon)."""
    top, bottom = f"{_n(cx)} {_n(cy - r)}", f"{_n(cx)} {_n(cy + r)}"
    R = _n(r)
    if phase % 8 == 0:
        return f"M{top}A{R} {R} 0 1 1 {bottom}A{R} {R} 0 1 1 {top}Z"
    if phase % 8 == 4:
        return ""
    waxing = phase % 8 < 4
    limb = 0 if waxing else 1  # the dark edge: left while the light grows, right after
    # How far the edge of the light sits from the middle; a crescent's dark part passes it.
    lean = math.cos(math.radians(45 * (phase % 8)))
    rx = _n(abs(lean) * r)
    bulge = (limb if lean > 0 else 1 - limb) if abs(lean) > 1e-6 else 0
    if rx == "0":
        return f"M{top}A{R} {R} 0 0 {limb} {bottom}Z"
    return f"M{top}A{R} {R} 0 0 {limb} {bottom}A{rx} {R} 0 0 {bulge} {top}Z"
