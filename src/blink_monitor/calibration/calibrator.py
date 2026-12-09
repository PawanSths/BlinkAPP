"""Guided personal calibration.

Phase 1 (open eyes): estimate each eye's open aperture baseline, its noise, and the user's
reference head pose. Phase 2 (gentle complete blinks): detect bilateral dips and take the
**median** of their per-eye minimum apertures as the personal complete-closure reference —
the same structure Yin et al. (2022) use with their median complete-blink amplitude.

Quality checks reject calibrations that would make classification unreliable. The calibrator is
pure logic driven by :class:`FrameSample` timestamps, so it can be tested without a camera.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

from ..detection.types import CalibrationProfile, EyeCalibration, FrameSample


class Phase(str, Enum):
    IDLE = "idle"
    OPEN_BASELINE = "open_baseline"
    BLINKS = "blinks"
    DONE = "done"
    FAILED = "failed"


@dataclass
class CalibrationParams:
    open_duration_s: float = 5.0
    blink_max_duration_s: float = 30.0
    target_blinks: int = 10
    min_blinks: int = 6
    min_valid_fraction: float = 0.80
    min_fps: float = 12.0
    plausible_ear: tuple[float, float] = (0.10, 0.60)
    max_noise_ratio: float = 0.08  # robust noise / open baseline
    max_pose_std_deg: float = 6.0
    min_amplitude_ratio: float = 0.35  # (baseline - closed) / baseline
    max_minima_spread: float = 0.35  # IQR of dip minima / amplitude
    max_onset_fraction: float = 0.50  # 5*noise / amplitude must be below this
    max_dip_duration_s: float = 2.0
    min_complete_share: float = 0.50  # share of kept blinks reaching the complete threshold


@dataclass
class CalibrationResult:
    ok: bool
    profile: Optional[CalibrationProfile]
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Dip:
    t_start: float
    min_left: float
    min_right: float
    reached_left: bool = False
    reached_right: bool = False
    tainted: bool = False


def _robust_std(values: list[float]) -> float:
    med = statistics.median(values)
    mad = statistics.median(abs(v - med) for v in values)
    return 1.4826 * mad


def _iqr(values: list[float]) -> float:
    if len(values) < 4:
        return max(values) - min(values)
    q = statistics.quantiles(values, n=4)
    return q[2] - q[0]


class Calibrator:
    def __init__(self, params: Optional[CalibrationParams] = None, complete_fraction: float = 0.80):
        self.params = params or CalibrationParams()
        self.complete_fraction = complete_fraction
        self.phase = Phase.IDLE
        self.result: Optional[CalibrationResult] = None
        self._reset_buffers()

    def _reset_buffers(self) -> None:
        self._phase_start: Optional[float] = None
        self._open_total = 0
        self._open_valid: list[FrameSample] = []
        self._blink_total = 0
        self._blink_valid = 0
        self._dips: list[_Dip] = []
        self._dip: Optional[_Dip] = None
        self._baseline: Optional[tuple[float, float]] = None
        self._noise: Optional[tuple[float, float]] = None
        self._pose: tuple[Optional[float], Optional[float]] = (None, None)
        self._last_t: Optional[float] = None
        self._open_fps = 0.0

    # ------------------------------------------------------------------ public API
    def start(self) -> None:
        self._reset_buffers()
        self.result = None
        self.phase = Phase.OPEN_BASELINE

    def cancel(self) -> None:
        self.phase = Phase.IDLE
        self._reset_buffers()

    @property
    def blinks_detected(self) -> int:
        return len(self._dips)

    def progress(self, now: float) -> float:
        """0..1 progress of the current phase (for the UI)."""
        if self._phase_start is None:
            return 0.0
        if self.phase == Phase.OPEN_BASELINE:
            return min(1.0, (now - self._phase_start) / self.params.open_duration_s)
        if self.phase == Phase.BLINKS:
            return min(1.0, len(self._dips) / self.params.target_blinks)
        return 1.0 if self.phase == Phase.DONE else 0.0

    def add_sample(self, s: FrameSample) -> None:
        if self.phase not in (Phase.OPEN_BASELINE, Phase.BLINKS):
            return
        if self._phase_start is None:
            self._phase_start = s.t
        self._last_t = s.t
        if self.phase == Phase.OPEN_BASELINE:
            self._add_open(s)
        else:
            self._add_blink(s)

    # ------------------------------------------------------------------ phase 1
    def _add_open(self, s: FrameSample) -> None:
        self._open_total += 1
        if s.valid and s.ear_left is not None and s.ear_right is not None:
            self._open_valid.append(s)
        if s.t - self._phase_start >= self.params.open_duration_s:
            self._finish_open(s.t - self._phase_start)

    def _finish_open(self, elapsed: float) -> None:
        p = self.params
        errors: list[str] = []
        n_valid = len(self._open_valid)
        fps = self._open_total / elapsed if elapsed > 0 else 0.0
        if fps < p.min_fps:
            errors.append(
                f"The camera delivered only {fps:.0f} frames per second (at least {p.min_fps:.0f} "
                "needed). Close other camera apps or improve lighting and try again."
            )
        if self._open_total == 0 or n_valid / self._open_total < p.min_valid_fraction:
            errors.append(
                "Your eyes were not tracked reliably. Face the screen, make sure your face is evenly lit "
                "and fully visible, and keep your head still."
            )
        if n_valid < 10:
            self._fail(errors or ["Not enough measurements were collected."])
            return

        ears_l = [x.ear_left for x in self._open_valid]
        ears_r = [x.ear_right for x in self._open_valid]
        base = (statistics.median(ears_l), statistics.median(ears_r))
        noise = (_robust_std(ears_l), _robust_std(ears_r))
        lo, hi = p.plausible_ear
        for name, b, n in (("left", base[0], noise[0]), ("right", base[1], noise[1])):
            if not lo <= b <= hi:
                errors.append(
                    f"The {name} eye opening measurement ({b:.2f}) is outside the expected range. "
                    "Check that glasses glare or hair is not covering the eye."
                )
            elif n / b > p.max_noise_ratio:
                errors.append(
                    f"The {name} eye measurement is too unstable. Improve lighting, avoid backlight "
                    "and keep your head still."
                )
        yaws = [x.yaw for x in self._open_valid if x.yaw is not None]
        pitches = [x.pitch for x in self._open_valid if x.pitch is not None]
        if len(yaws) >= 10 and len(pitches) >= 10:
            if statistics.pstdev(yaws) > p.max_pose_std_deg or statistics.pstdev(pitches) > p.max_pose_std_deg:
                errors.append("Your head moved too much. Rest comfortably and look at the screen.")
            self._pose = (statistics.median(yaws), statistics.median(pitches))
        if errors:
            self._fail(errors)
            return
        self._baseline = base
        self._noise = noise
        self._open_fps = fps
        self.phase = Phase.BLINKS
        self._phase_start = None

    # ------------------------------------------------------------------ phase 2
    def _thresholds(self) -> tuple[tuple[float, float], tuple[float, float]]:
        assert self._baseline and self._noise
        on = tuple(max(0.20 * b, 6 * n) for b, n in zip(self._baseline, self._noise))
        off = tuple(max(0.10 * b, 3 * n) for b, n in zip(self._baseline, self._noise))
        return on, off  # type: ignore[return-value]

    def _add_blink(self, s: FrameSample) -> None:
        p = self.params
        self._blink_total += 1
        valid = s.valid and s.ear_left is not None and s.ear_right is not None
        if valid:
            self._blink_valid += 1
            (on_l, on_r), (off_l, off_r) = self._thresholds()
            d_l = self._baseline[0] - s.ear_left
            d_r = self._baseline[1] - s.ear_right
            if self._dip is None:
                if d_l >= on_l or d_r >= on_r:
                    self._dip = _Dip(s.t, s.ear_left, s.ear_right, d_l >= on_l, d_r >= on_r)
            else:
                dip = self._dip
                dip.min_left = min(dip.min_left, s.ear_left)
                dip.min_right = min(dip.min_right, s.ear_right)
                dip.reached_left |= d_l >= on_l
                dip.reached_right |= d_r >= on_r
                if d_l <= off_l and d_r <= off_r:
                    if (
                        not dip.tainted
                        and dip.reached_left
                        and dip.reached_right
                        and s.t - dip.t_start <= p.max_dip_duration_s
                    ):
                        self._dips.append(dip)
                    self._dip = None
        elif self._dip is not None:
            self._dip.tainted = True

        elapsed = s.t - self._phase_start
        if len(self._dips) >= p.target_blinks or elapsed >= p.blink_max_duration_s:
            self._finish_blinks()

    def _finish_blinks(self) -> None:
        p = self.params
        assert self._baseline and self._noise
        errors: list[str] = []
        warnings: list[str] = []
        dips = self._dips
        if len(dips) < p.min_blinks:
            self._fail([
                f"Only {len(dips)} clear blinks were detected (at least {p.min_blinks} needed). Blink gently "
                "but fully, about once every two seconds, with both eyes, while facing the screen."
            ])
            return

        def depth(d: _Dip) -> float:
            return ((self._baseline[0] - d.min_left) / self._baseline[0]
                    + (self._baseline[1] - d.min_right) / self._baseline[1]) / 2

        deepest = max(depth(d) for d in dips)
        kept = [d for d in dips if depth(d) >= 0.5 * deepest]
        if len(kept) < len(dips):
            warnings.append(
                f"{len(dips) - len(kept)} of {len(dips)} calibration blinks were much shallower than the "
                "others and were ignored."
            )
        if len(kept) < p.min_blinks:
            self._fail([
                "Your calibration blinks were inconsistent. Please repeat, closing your eyes gently but "
                "completely each time."
            ])
            return

        eyes: list[EyeCalibration] = []
        for idx, name in ((0, "left"), (1, "right")):
            minima = [d.min_left if idx == 0 else d.min_right for d in kept]
            closed = statistics.median(minima)
            base, noise = self._baseline[idx], self._noise[idx]
            amplitude = base - closed
            if amplitude / base < p.min_amplitude_ratio:
                errors.append(
                    f"The {name} eye did not show a clear difference between open and closed. Make sure "
                    "the eye is visible and not hidden by glare from glasses."
                )
                continue
            if _iqr(minima) / amplitude > p.max_minima_spread:
                errors.append(
                    f"The {name} eye's closed position varied too much between blinks. Repeat with "
                    "relaxed, complete blinks."
                )
            if 5 * noise / amplitude > p.max_onset_fraction:
                errors.append(f"The {name} eye measurement is too noisy relative to blink size.")
            eyes.append(EyeCalibration(open_baseline=base, closed_reference=closed, noise=noise))

        if errors:
            self._fail(errors)
            return

        left, right = eyes
        reaching = sum(
            1 for d in kept
            if (left.open_baseline - d.min_left) / left.amplitude >= self.complete_fraction
            and (right.open_baseline - d.min_right) / right.amplitude >= self.complete_fraction
        )
        share = reaching / len(kept)
        if share < p.min_complete_share:
            self._fail([
                f"Only {reaching} of {len(kept)} calibration blinks reached your own complete-closure level, "
                "so the reference is unreliable. Please repeat with steady, complete blinks."
            ])
            return
        if share < 0.8:
            warnings.append(
                f"{reaching} of {len(kept)} calibration blinks met the complete-blink threshold; results may "
                "under-count complete blinks."
            )

        profile = CalibrationProfile(
            left=left,
            right=right,
            created_at=datetime.now().isoformat(timespec="seconds"),
            blink_count=len(kept),
            mean_fps=round(self._open_fps, 1),
            warnings=warnings,
            ref_yaw=self._pose[0],
            ref_pitch=self._pose[1],
        )
        self.result = CalibrationResult(ok=True, profile=profile, warnings=warnings)
        self.phase = Phase.DONE

    def _fail(self, errors: list[str]) -> None:
        self.result = CalibrationResult(ok=False, profile=None, errors=errors)
        self.phase = Phase.FAILED
