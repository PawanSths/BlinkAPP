"""Eye-aperture measurements from MediaPipe face-mesh landmarks.

Indices refer to the canonical 478-point MediaPipe face mesh. "Left"/"right" are the subject's
own eyes (MediaPipe convention), so on an un-mirrored camera image the subject's right eye
appears on the left side of the picture.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from .types import FrameSample, InvalidReason


@dataclass(frozen=True)
class EyeIndices:
    corner_a: int
    corner_b: int
    upper: tuple[int, int, int]
    lower: tuple[int, int, int]  # paired element-wise with ``upper``


RIGHT_EYE = EyeIndices(corner_a=33, corner_b=133, upper=(160, 159, 158), lower=(144, 145, 153))
LEFT_EYE = EyeIndices(corner_a=362, corner_b=263, upper=(385, 386, 387), lower=(380, 374, 373))
# Outer eye corners; their distance is a scale reference that barely moves during a blink.
OUTER_CORNERS = (33, 263)

MIN_EYE_WIDTH_PX = 14.0
MAX_PLAUSIBLE_EAR = 1.0


def eye_aperture(points: np.ndarray, eye: EyeIndices) -> tuple[float, float]:
    """Return (aperture, eye width in px) — aperture is the mean lid gap divided by eye width."""
    width = float(np.linalg.norm(points[eye.corner_a] - points[eye.corner_b]))
    if width <= 1e-6:
        return math.nan, 0.0
    gaps = [float(np.linalg.norm(points[u] - points[l])) for u, l in zip(eye.upper, eye.lower)]
    return sum(gaps) / (len(gaps) * width), width


def euler_from_matrix(matrix: np.ndarray) -> tuple[float, float, float]:
    """(yaw, pitch, roll) in degrees from MediaPipe's 4x4 facial transformation matrix.

    Uses R = Rz(roll) · Ry(yaw) · Rx(pitch) with MediaPipe's canonical face axes
    (x right, y up, z toward the camera).
    """
    r = np.asarray(matrix, dtype=float)[:3, :3]
    # Remove any scale component before decomposing.
    scale = np.linalg.norm(r, axis=0)
    scale[scale == 0] = 1.0
    r = r / scale
    pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
    yaw = math.degrees(math.atan2(-r[2, 0], math.hypot(r[2, 1], r[2, 2])))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return yaw, pitch, roll


def measure(
    t: float,
    points: Optional[np.ndarray],
    image_size: tuple[int, int],
    pose: Optional[tuple[float, float, float]] = None,
) -> FrameSample:
    """Build a :class:`FrameSample` from pixel-space landmarks (N×2 array) or None (no face)."""
    if points is None or len(points) < 388:
        return FrameSample.invalid(t, InvalidReason.NO_FACE)

    w, h = image_size
    needed: Sequence[int] = (
        RIGHT_EYE.corner_a, RIGHT_EYE.corner_b, LEFT_EYE.corner_a, LEFT_EYE.corner_b,
        *RIGHT_EYE.upper, *RIGHT_EYE.lower, *LEFT_EYE.upper, *LEFT_EYE.lower,
    )
    eye_pts = points[list(needed)]
    if (eye_pts[:, 0] < 0).any() or (eye_pts[:, 1] < 0).any() or (eye_pts[:, 0] >= w).any() or (
        eye_pts[:, 1] >= h
    ).any():
        return FrameSample.invalid(t, InvalidReason.EYE_OUT_OF_FRAME, face_detected=True)

    ear_r, width_r = eye_aperture(points, RIGHT_EYE)
    ear_l, width_l = eye_aperture(points, LEFT_EYE)
    eye_width = min(width_l, width_r)
    if eye_width < MIN_EYE_WIDTH_PX:
        return FrameSample.invalid(t, InvalidReason.EYE_TOO_SMALL, face_detected=True)
    if not all(math.isfinite(e) and 0.0 <= e <= MAX_PLAUSIBLE_EAR for e in (ear_l, ear_r)):
        return FrameSample.invalid(t, InvalidReason.BAD_MEASUREMENT, face_detected=True)

    interocular = float(np.linalg.norm(points[OUTER_CORNERS[0]] - points[OUTER_CORNERS[1]]))
    yaw, pitch, roll = pose if pose is not None else (None, None, None)
    return FrameSample(
        t=t,
        valid=True,
        ear_left=ear_l,
        ear_right=ear_r,
        yaw=yaw,
        pitch=pitch,
        roll=roll,
        interocular_px=interocular,
        eye_width_px=eye_width,
        face_detected=True,
    )
