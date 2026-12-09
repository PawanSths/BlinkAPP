"""Plain data types shared by the measurement, calibration and classification layers.

These carry numbers only — never images — so they are safe to log or store.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class InvalidReason(str, Enum):
    """Why a frame cannot be used for blink measurement."""

    NO_FACE = "no_face"
    HEAD_POSE = "head_pose"
    EYE_TOO_SMALL = "eye_too_small"
    EYE_OUT_OF_FRAME = "eye_out_of_frame"
    BAD_MEASUREMENT = "bad_measurement"


@dataclass(frozen=True)
class FrameSample:
    """Measurements for one processed camera frame.

    ``t`` is a monotonic timestamp in seconds. Left/right refer to the *subject's* eyes.
    ``ear_*`` are normalised eyelid apertures (3-pair eye aspect ratio).
    """

    t: float
    valid: bool
    ear_left: Optional[float] = None
    ear_right: Optional[float] = None
    yaw: Optional[float] = None
    pitch: Optional[float] = None
    roll: Optional[float] = None
    interocular_px: Optional[float] = None
    eye_width_px: Optional[float] = None
    invalid_reason: Optional[InvalidReason] = None
    face_detected: bool = False

    @staticmethod
    def invalid(t: float, reason: InvalidReason, face_detected: bool = False) -> "FrameSample":
        return FrameSample(t=t, valid=False, invalid_reason=reason, face_detected=face_detected)


class EventKind(str, Enum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    UNCERTAIN = "uncertain"


class UncertainReason(str, Enum):
    TRACKING_LOST = "tracking_lost"
    FRAME_GAP = "frame_gap"
    HEAD_MOVEMENT = "head_movement"
    UNILATERAL = "unilateral"  # wink or one-eye artefact
    ASYNCHRONOUS = "asynchronous"
    LONG_CLOSURE = "long_closure"
    TOO_BRIEF = "too_brief"
    SLOW_CLOSURE = "slow_closure"


@dataclass(frozen=True)
class BlinkEvent:
    kind: EventKind
    t_start: float
    t_end: float
    peak_left: float  # closure fraction, 0 = open, 1 = calibrated complete closure
    peak_right: float
    reason: Optional[UncertainReason] = None

    @property
    def duration(self) -> float:
        return self.t_end - self.t_start


class DetectorState(str, Enum):
    UNCALIBRATED = "uncalibrated"
    TRACKING_LOST = "tracking_lost"
    SETTLING = "settling"
    EYES_OPEN = "eyes_open"
    CLOSING = "closing"
    NEAR_CLOSED = "near_closed"
    REOPENING = "reopening"
    BLINK_COMPLETED = "blink_completed"


@dataclass
class EyeCalibration:
    """Per-eye calibration in aperture (EAR) units."""

    open_baseline: float
    closed_reference: float  # median minimum aperture of calibration blinks
    noise: float  # robust std-dev of the open aperture

    @property
    def amplitude(self) -> float:
        return self.open_baseline - self.closed_reference


@dataclass
class CalibrationProfile:
    left: EyeCalibration
    right: EyeCalibration
    created_at: str = ""  # ISO timestamp
    blink_count: int = 0
    mean_fps: float = 0.0
    warnings: list[str] = field(default_factory=list)
    ref_yaw: Optional[float] = None  # head pose during calibration (degrees)
    ref_pitch: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "left": vars(self.left),
            "right": vars(self.right),
            "created_at": self.created_at,
            "blink_count": self.blink_count,
            "mean_fps": self.mean_fps,
            "warnings": list(self.warnings),
            "ref_yaw": self.ref_yaw,
            "ref_pitch": self.ref_pitch,
        }

    @staticmethod
    def from_dict(d: dict) -> "CalibrationProfile":
        return CalibrationProfile(
            left=EyeCalibration(**d["left"]),
            right=EyeCalibration(**d["right"]),
            created_at=d.get("created_at", ""),
            blink_count=int(d.get("blink_count", 0)),
            mean_fps=float(d.get("mean_fps", 0.0)),
            warnings=list(d.get("warnings", [])),
            ref_yaw=d.get("ref_yaw"),
            ref_pitch=d.get("ref_pitch"),
        )
