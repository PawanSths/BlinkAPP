"""Synthetic eye-aperture time series for exercising the detector without a camera."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from blink_monitor.detection.types import (
    CalibrationProfile,
    EyeCalibration,
    FrameSample,
    InvalidReason,
)

BASE = 0.30
CLOSED = 0.06
NOISE = 0.004
AMPLITUDE = BASE - CLOSED


def make_profile(**kw) -> CalibrationProfile:
    eye = EyeCalibration(open_baseline=BASE, closed_reference=CLOSED, noise=NOISE)
    return CalibrationProfile(left=eye, right=EyeCalibration(**vars(eye)), ref_yaw=0.0, ref_pitch=0.0, **kw)


@dataclass
class Blink:
    """A closure-fraction trajectory: ramp to ``depth`` and back. Times in seconds."""

    start: float
    depth_left: float = 1.0
    depth_right: float = 1.0
    close_s: float = 0.08
    hold_s: float = 0.05
    open_s: float = 0.16
    right_delay_s: float = 0.0

    def _frac(self, t: float, depth: float, delay: float) -> float:
        x = t - self.start - delay
        if x < 0:
            return 0.0
        if x < self.close_s:
            return depth * x / self.close_s
        x -= self.close_s
        if x < self.hold_s:
            return depth
        x -= self.hold_s
        if x < self.open_s:
            return depth * (1 - x / self.open_s)
        return 0.0

    def fractions(self, t: float) -> tuple[float, float]:
        return self._frac(t, self.depth_left, 0.0), self._frac(t, self.depth_right, self.right_delay_s)


@dataclass
class Scenario:
    duration: float = 5.0
    fps: float = 30.0
    blinks: tuple[Blink, ...] = ()
    noise: float = 0.002
    jitter_s: float = 0.0  # random timestamp jitter per frame
    seed: int = 1
    t0: float = 1000.0
    # hooks: return None to keep the frame, or a replacement sample / "drop"
    invalid_between: tuple[tuple[float, float], ...] = ()
    drop_between: tuple[tuple[float, float], ...] = ()
    pose: Optional[Callable[[float], tuple[float, float]]] = None
    interocular: Optional[Callable[[float], float]] = None
    extra_closure: Optional[Callable[[float], tuple[float, float]]] = None
    baseline_scale: Optional[Callable[[float], float]] = None

    def samples(self) -> Iterable[FrameSample]:
        rng = random.Random(self.seed)
        n = int(self.duration * self.fps)
        for i in range(n):
            rel = i / self.fps + (rng.uniform(-self.jitter_s, self.jitter_s) if i else 0.0)
            t = self.t0 + rel
            if any(a <= rel < b for a, b in self.drop_between):
                continue
            if any(a <= rel < b for a, b in self.invalid_between):
                yield FrameSample.invalid(t, InvalidReason.NO_FACE)
                continue
            fl = fr = 0.0
            for b in self.blinks:
                bl, br = b.fractions(rel)
                fl, fr = max(fl, bl), max(fr, br)
            if self.extra_closure:
                el, er = self.extra_closure(rel)
                fl, fr = max(fl, el), max(fr, er)
            scale = self.baseline_scale(rel) if self.baseline_scale else 1.0
            ear_l = scale * (BASE - fl * AMPLITUDE) + rng.gauss(0, self.noise)
            ear_r = scale * (BASE - fr * AMPLITUDE) + rng.gauss(0, self.noise)
            yaw, pitch = self.pose(rel) if self.pose else (0.0, 0.0)
            io = self.interocular(rel) if self.interocular else 120.0
            yield FrameSample(
                t=t, valid=True, ear_left=ear_l, ear_right=ear_r, yaw=yaw, pitch=pitch, roll=0.0,
                interocular_px=io, eye_width_px=30.0, face_detected=True,
            )


def run(classifier, scenario: Scenario):
    events = []
    for s in scenario.samples():
        events.extend(classifier.process(s))
    return events
