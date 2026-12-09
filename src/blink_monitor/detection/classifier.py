"""Temporal blink state machine.

Consumes a stream of :class:`FrameSample` (one per processed frame, with monotonic timestamps)
and emits :class:`BlinkEvent` objects once each event has finished. Frames are never classified
in isolation: an event starts when either eye crosses the onset threshold, accumulates per-eye
peaks, timing and head-motion evidence, and is classified only after both eyes have re-opened.

The design is deliberately conservative — anything that cannot be confidently classified becomes
UNCERTAIN, and only COMPLETE events feed the headline blink rate. See RESEARCH.md §5 for the
basis of each parameter.
"""

from __future__ import annotations

import math
import statistics
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from .types import (
    BlinkEvent,
    InvalidReason,
    CalibrationProfile,
    DetectorState,
    EventKind,
    EyeCalibration,
    FrameSample,
    UncertainReason,
)

STRICTNESS_COMPLETE_FRACTION = {"standard": 0.80, "strict": 0.88}


@dataclass
class DetectorParams:
    onset_fraction: float = 0.30  # either eye crossing this starts an event
    release_fraction: float = 0.15  # both eyes below this ends an event (hysteresis)
    complete_fraction: float = 0.80  # each eye must reach this for a complete blink
    min_incomplete_fraction: float = 0.40  # both eyes must reach this for an incomplete blink
    noise_multiplier: float = 5.0  # onset is never closer to baseline than k * noise
    max_reach_sync_s: float = 0.12  # max difference between eyes reaching the complete level
    max_asymmetry: float = 0.50  # |peak_left - peak_right| above this => unilateral
    max_onset_to_complete_s: float = 0.25  # from onset level (0.30) to complete level (0.80)
    max_event_s: float = 1.0
    min_event_samples: int = 2
    max_frame_gap_s: float = 0.25
    settle_s: float = 0.30
    max_yaw_from_calibration: float = 25.0  # frames outside this are not measured
    max_pitch_from_calibration: float = 20.0
    max_pose_change_deg: float = 8.0  # yaw/pitch change from the pre-event frame
    max_interocular_change: float = 0.08
    baseline_window_s: float = 10.0
    baseline_min_samples: int = 15
    baseline_max_drift: float = 0.25

    @staticmethod
    def for_strictness(strictness: str) -> "DetectorParams":
        return DetectorParams(
            complete_fraction=STRICTNESS_COMPLETE_FRACTION.get(strictness, 0.80)
        )


@dataclass
class _EyeTrack:
    peak: float = -math.inf
    t_reach_complete: Optional[float] = None


@dataclass
class _Event:
    t_start: float
    left: _EyeTrack = field(default_factory=_EyeTrack)
    right: _EyeTrack = field(default_factory=_EyeTrack)
    n_active: int = 0  # samples where either eye was at/above onset
    pose_ref: Optional[tuple[float, float]] = None
    max_pose_change: float = 0.0
    io_min: float = math.inf
    io_max: float = 0.0


class _LiveBaseline:
    """Slowly re-estimates the open-eye aperture to follow posture and lighting drift."""

    def __init__(self, calib: EyeCalibration, params: DetectorParams):
        self.calib = calib
        self.params = params
        self.samples: deque[tuple[float, float]] = deque()
        self.value = calib.open_baseline
        self.drifted = False

    def add(self, t: float, ear: float) -> None:
        self.samples.append((t, ear))
        cutoff = t - self.params.baseline_window_s
        while self.samples and self.samples[0][0] < cutoff:
            self.samples.popleft()
        if len(self.samples) >= self.params.baseline_min_samples:
            raw = statistics.median(e for _, e in self.samples)
            lo = self.calib.open_baseline * (1 - self.params.baseline_max_drift)
            hi = self.calib.open_baseline * (1 + self.params.baseline_max_drift)
            self.drifted = not (lo <= raw <= hi)
            self.value = min(max(raw, lo), hi)

    @property
    def scale(self) -> float:
        return self.value / self.calib.open_baseline

    def closure(self, ear: float) -> float:
        amplitude = self.calib.amplitude * self.scale
        return (self.value - ear) / amplitude

    def onset(self) -> float:
        noise_frac = self.params.noise_multiplier * self.calib.noise / self.calib.amplitude
        return max(self.params.onset_fraction, noise_frac)


class BlinkClassifier:
    def __init__(self, profile: Optional[CalibrationProfile], params: Optional[DetectorParams] = None):
        self.params = params or DetectorParams()
        self.state = DetectorState.UNCALIBRATED
        self.closure_left: Optional[float] = None
        self.closure_right: Optional[float] = None
        self.last_invalid_reason: Optional[InvalidReason] = None
        self._event: Optional[_Event] = None
        self._last_valid: Optional[FrameSample] = None
        self._settle_since: Optional[float] = None
        self.set_profile(profile)

    # ------------------------------------------------------------------ configuration
    def set_profile(self, profile: Optional[CalibrationProfile]) -> None:
        self.profile = profile
        self._event = None
        self._last_valid = None
        self._settle_since = None
        if profile is None:
            self._base_l = self._base_r = None
            self.state = DetectorState.UNCALIBRATED
        else:
            self._base_l = _LiveBaseline(profile.left, self.params)
            self._base_r = _LiveBaseline(profile.right, self.params)
            self.state = DetectorState.SETTLING

    def reset(self) -> None:
        """Forget transient state (e.g. after the camera restarts)."""
        self.set_profile(self.profile)

    @property
    def calibration_drift(self) -> bool:
        return bool(self._base_l and (self._base_l.drifted or self._base_r.drifted))

    # ------------------------------------------------------------------ main entry point
    def process(self, s: FrameSample) -> list[BlinkEvent]:
        if self.profile is None:
            self.state = DetectorState.UNCALIBRATED
            return []

        events: list[BlinkEvent] = []

        reason = self._invalid_reason(s)
        self.last_invalid_reason = reason
        if reason is not None:
            if self._event is not None:
                events += self._abort(UncertainReason.TRACKING_LOST, s.t)
            self.state = DetectorState.TRACKING_LOST
            self.closure_left = self.closure_right = None
            self._last_valid = None
            self._settle_since = None
            return events

        if self.state == DetectorState.BLINK_COMPLETED:
            self.state = DetectorState.EYES_OPEN

        prev = self._last_valid
        if self.state == DetectorState.TRACKING_LOST or (
            prev is not None and s.t - prev.t > self.params.max_frame_gap_s
        ):
            if self._event is not None:
                events += self._abort(UncertainReason.FRAME_GAP, s.t)
            self.state = DetectorState.SETTLING
            self._settle_since = None
            prev = None

        fl = self._base_l.closure(s.ear_left)
        fr = self._base_r.closure(s.ear_right)
        self.closure_left, self.closure_right = fl, fr
        p = self.params

        if self.state == DetectorState.SETTLING:
            # Feed the baseline here too, so a posture change that shifts the open aperture
            # cannot leave the detector waiting forever. The median ignores brief closures.
            self._base_l.add(s.t, s.ear_left)
            self._base_r.add(s.t, s.ear_right)
            if fl <= p.release_fraction and fr <= p.release_fraction:
                if self._settle_since is None:
                    self._settle_since = s.t
                if s.t - self._settle_since >= p.settle_s:
                    self.state = DetectorState.EYES_OPEN
            else:
                self._settle_since = None
            self._last_valid = s
            return events

        if self._event is None:
            if fl >= self._base_l.onset() or fr >= self._base_r.onset():
                self._event = _Event(t_start=s.t)
                self._update_event(s, prev, fl, fr)
                self.state = DetectorState.CLOSING
            else:
                self._base_l.add(s.t, s.ear_left)
                self._base_r.add(s.t, s.ear_right)
                self.state = DetectorState.EYES_OPEN
        else:
            if fl <= p.release_fraction and fr <= p.release_fraction:
                ev = self._finalize(s.t)
                if ev is not None:
                    events.append(ev)
                self.state = DetectorState.BLINK_COMPLETED if ev else DetectorState.EYES_OPEN
            else:
                self._update_event(s, prev, fl, fr)
                ev_ = self._event
                if fl >= p.complete_fraction or fr >= p.complete_fraction:
                    self.state = DetectorState.NEAR_CLOSED
                elif max(fl, fr) < max(ev_.left.peak, ev_.right.peak) - 0.1:
                    self.state = DetectorState.REOPENING
                else:
                    self.state = DetectorState.CLOSING

        self._last_valid = s
        return events

    def _invalid_reason(self, s: FrameSample) -> Optional[InvalidReason]:
        if not s.valid or s.ear_left is None or s.ear_right is None:
            return s.invalid_reason or InvalidReason.BAD_MEASUREMENT
        prof, p = self.profile, self.params
        if prof.ref_yaw is not None and s.yaw is not None:
            if abs(s.yaw - prof.ref_yaw) > p.max_yaw_from_calibration:
                return InvalidReason.HEAD_POSE
        if prof.ref_pitch is not None and s.pitch is not None:
            if abs(s.pitch - prof.ref_pitch) > p.max_pitch_from_calibration:
                return InvalidReason.HEAD_POSE
        return None

    # ------------------------------------------------------------------ event bookkeeping
    def _update_event(self, s: FrameSample, prev: Optional[FrameSample], fl: float, fr: float) -> None:
        ev = self._event
        assert ev is not None
        p = self.params
        for track, f in ((ev.left, fl), (ev.right, fr)):
            if f > track.peak:
                track.peak = f
            if f >= p.complete_fraction and track.t_reach_complete is None:
                track.t_reach_complete = s.t
        if fl >= self._base_l.onset() or fr >= self._base_r.onset():
            ev.n_active += 1
        if ev.pose_ref is None:
            ref = prev if prev is not None else s
            if ref.yaw is not None and ref.pitch is not None:
                ev.pose_ref = (ref.yaw, ref.pitch)
            if prev is not None and prev.interocular_px:
                ev.io_min = min(ev.io_min, prev.interocular_px)
                ev.io_max = max(ev.io_max, prev.interocular_px)
        if ev.pose_ref is not None and s.yaw is not None and s.pitch is not None:
            change = max(abs(s.yaw - ev.pose_ref[0]), abs(s.pitch - ev.pose_ref[1]))
            ev.max_pose_change = max(ev.max_pose_change, change)
        if s.interocular_px:
            ev.io_min = min(ev.io_min, s.interocular_px)
            ev.io_max = max(ev.io_max, s.interocular_px)

    def _abort(self, reason: UncertainReason, t: float) -> list[BlinkEvent]:
        ev = self._event
        self._event = None
        if ev is None:
            return []
        return [
            BlinkEvent(
                kind=EventKind.UNCERTAIN,
                t_start=ev.t_start,
                t_end=t,
                peak_left=_finite(ev.left.peak),
                peak_right=_finite(ev.right.peak),
                reason=reason,
            )
        ]

    def _finalize(self, t_end: float) -> Optional[BlinkEvent]:
        ev = self._event
        self._event = None
        assert ev is not None
        p = self.params
        pl, pr = _finite(ev.left.peak), _finite(ev.right.peak)

        def make(kind: EventKind, reason: Optional[UncertainReason] = None) -> BlinkEvent:
            return BlinkEvent(kind, ev.t_start, t_end, pl, pr, reason)

        significant = max(pl, pr) >= 0.5

        if ev.max_pose_change > p.max_pose_change_deg:
            return make(EventKind.UNCERTAIN, UncertainReason.HEAD_MOVEMENT)
        if ev.io_max > 0 and (ev.io_max - ev.io_min) / ev.io_max > p.max_interocular_change:
            return make(EventKind.UNCERTAIN, UncertainReason.HEAD_MOVEMENT)
        if t_end - ev.t_start > p.max_event_s:
            return make(EventKind.UNCERTAIN, UncertainReason.LONG_CLOSURE)

        onset_l, onset_r = self._base_l.onset(), self._base_r.onset()
        if pl < onset_l or pr < onset_r or abs(pl - pr) > p.max_asymmetry:
            # One eye closed without the other: a wink or a one-sided artefact.
            return make(EventKind.UNCERTAIN, UncertainReason.UNILATERAL) if significant else None

        if ev.n_active < p.min_event_samples:
            return make(EventKind.UNCERTAIN, UncertainReason.TOO_BRIEF) if significant else None

        if pl >= p.complete_fraction and pr >= p.complete_fraction:
            tl, tr = ev.left.t_reach_complete, ev.right.t_reach_complete
            assert tl is not None and tr is not None
            if abs(tl - tr) > p.max_reach_sync_s:
                return make(EventKind.UNCERTAIN, UncertainReason.ASYNCHRONOUS)
            if max(tl, tr) - ev.t_start > p.max_onset_to_complete_s:
                return make(EventKind.UNCERTAIN, UncertainReason.SLOW_CLOSURE)
            return make(EventKind.COMPLETE)

        if pl >= p.min_incomplete_fraction and pr >= p.min_incomplete_fraction:
            return make(EventKind.INCOMPLETE)
        return None  # small bilateral lid movement — not a blink


def _finite(x: float) -> float:
    return x if math.isfinite(x) else 0.0
