"""Background worker: camera → landmarks → measurements → classifier.

Runs in its own QThread so video processing never blocks the UI. Only numbers (and, when a
preview is explicitly requested, an in-memory image for display) leave this thread.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from ..camera.capture import CameraDisconnected, CameraError, CameraSource
from ..detection.classifier import BlinkClassifier, DetectorParams
from ..detection.eye_metrics import LEFT_EYE, RIGHT_EYE, measure
from ..detection.landmarks import FaceLandmarker, LandmarkerError
from ..detection.types import (
    BlinkEvent,
    CalibrationProfile,
    DetectorState,
    FrameSample,
    InvalidReason,
)

log = logging.getLogger(__name__)

PROCESS_WIDTH = 640  # larger frames are downscaled before inference
IDLE_AFTER_S = 3.0  # no face for this long -> reduced detection rate
IDLE_INTERVAL_S = 0.25
MAX_TRACKED_DT = 0.25


@dataclass
class FrameUpdate:
    sample: FrameSample
    state: DetectorState
    closure_left: Optional[float]
    closure_right: Optional[float]
    fps: float
    tracked_dt: float  # seconds of usable measurement this frame contributed
    invalid_reason: Optional[InvalidReason]
    calibration_drift: bool
    idle: bool


class MonitorWorker(QObject):
    frame_update = Signal(object)  # FrameUpdate
    blink_event = Signal(object)  # BlinkEvent
    status = Signal(str, str)  # code, human-readable message
    preview = Signal(QImage)
    finished = Signal()

    def __init__(
        self,
        model_path: Path,
        camera_index: int,
        profile: Optional[CalibrationProfile],
        params: DetectorParams,
        camera_factory: Optional[Callable[[], CameraSource]] = None,
        landmarker_factory: Optional[Callable[[], object]] = None,
        max_retry_s: float = 30.0,
        processing_fps: int = 30,
    ):
        super().__init__()
        self._model_path = model_path
        self._camera_factory = camera_factory or (lambda: CameraSource(camera_index))
        self._landmarker_factory = landmarker_factory or (lambda: FaceLandmarker(model_path))
        self._classifier = BlinkClassifier(profile, params)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._pending_profile: Optional[tuple[Optional[CalibrationProfile], DetectorParams]] = None
        self._preview_enabled = False
        self.max_retry_s = max_retry_s
        self._interval = 0.0 if processing_fps >= 30 else 1.0 / processing_fps

    # ------------------------------------------------------------------ thread-safe controls
    def request_stop(self) -> None:
        self._stop.set()

    def set_profile(self, profile: Optional[CalibrationProfile], params: DetectorParams) -> None:
        with self._lock:
            self._pending_profile = (profile, params)

    def set_preview_enabled(self, enabled: bool) -> None:
        self._preview_enabled = enabled

    # ------------------------------------------------------------------ main loop
    def run(self) -> None:
        camera: Optional[CameraSource] = None
        landmarker = None
        try:
            self.status.emit("starting", "Starting camera…")
            try:
                landmarker = self._landmarker_factory()
            except LandmarkerError as exc:
                self.status.emit("error", str(exc))
                return
            retry_s = 2.0
            fps = 0.0
            mean_dt = 0.0
            last_t: Optional[float] = None
            last_face_t = time.monotonic()
            last_inference = 0.0
            next_due = 0.0

            while not self._stop.is_set():
                self._apply_pending_profile()
                if camera is None or not camera.is_open:
                    camera = self._camera_factory()
                    try:
                        camera.open()
                        retry_s = 2.0
                        self._classifier.reset()
                        self.status.emit("running", "Camera active")
                    except CameraError as exc:
                        log.warning("camera open failed: %s", exc)
                        self.status.emit("camera_error", f"{exc} Retrying in {retry_s:.0f} s.")
                        camera = None
                        if self._stop.wait(retry_s):
                            break
                        retry_s = min(self.max_retry_s, retry_s * 2)
                        continue

                try:
                    frame = camera.read()
                except CameraDisconnected as exc:
                    log.warning("camera lost: %s", exc)
                    self.status.emit("camera_error", f"{exc} Reconnecting…")
                    camera = None
                    self._emit_lost(time.monotonic(), fps)
                    if self._stop.wait(retry_s):
                        break
                    continue
                if frame is None:
                    continue

                t = time.monotonic()
                idle = t - last_face_t > IDLE_AFTER_S
                if idle and t - last_inference < IDLE_INTERVAL_S:
                    continue  # no face recently: run the model only a few times per second
                if self._interval:
                    # Due-time schedule: averages the requested rate even when it doesn't divide
                    # the camera rate (e.g. 20 of 30 frames), without bursting after a stall.
                    if t < next_due:
                        continue
                    next_due = max(next_due + self._interval, t - self._interval)
                last_inference = t

                sample, points = self._measure(landmarker, frame, t)
                if sample.face_detected:
                    last_face_t = t
                events = self._classifier.process(sample)

                if last_t is not None and t > last_t:
                    dt = t - last_t
                    mean_dt = dt if mean_dt == 0 else 0.9 * mean_dt + 0.1 * dt
                    fps = 1.0 / mean_dt
                measuring = self._classifier.last_invalid_reason is None and self._classifier.profile is not None
                tracked_dt = min(t - last_t, MAX_TRACKED_DT) if (measuring and last_t is not None) else 0.0
                last_t = t

                self.frame_update.emit(
                    FrameUpdate(
                        sample=sample,
                        state=self._classifier.state,
                        closure_left=self._classifier.closure_left,
                        closure_right=self._classifier.closure_right,
                        fps=fps,
                        tracked_dt=tracked_dt,
                        invalid_reason=self._classifier.last_invalid_reason
                        if self._classifier.profile is not None else sample.invalid_reason,
                        calibration_drift=self._classifier.calibration_drift,
                        idle=idle,
                    )
                )
                for ev in events:
                    self.blink_event.emit(ev)
                if self._preview_enabled:
                    self.preview.emit(self._render_preview(frame, points))
        except Exception as exc:  # never let the thread die silently
            log.exception("monitor worker crashed")
            self.status.emit("error", f"Monitoring stopped because of an unexpected error: {exc}")
        finally:
            if camera is not None:
                camera.release()
            if landmarker is not None:
                try:
                    landmarker.close()
                except Exception:
                    pass
            self.status.emit("stopped", "Camera off")
            self.finished.emit()

    # ------------------------------------------------------------------ helpers
    def _apply_pending_profile(self) -> None:
        with self._lock:
            pending, self._pending_profile = self._pending_profile, None
        if pending is not None:
            profile, params = pending
            self._classifier = BlinkClassifier(profile, params)

    def _emit_lost(self, t: float, fps: float) -> None:
        sample = FrameSample.invalid(t, InvalidReason.NO_FACE)
        for ev in self._classifier.process(sample):
            self.blink_event.emit(ev)
        self.frame_update.emit(
            FrameUpdate(sample, self._classifier.state, None, None, 0.0, 0.0, InvalidReason.NO_FACE, False, False)
        )

    def _measure(self, landmarker, frame: np.ndarray, t: float) -> tuple[FrameSample, Optional[np.ndarray]]:
        import cv2

        h, w = frame.shape[:2]
        if w > PROCESS_WIDTH:
            scale = PROCESS_WIDTH / w
            frame = cv2.resize(frame, (PROCESS_WIDTH, int(h * scale)), interpolation=cv2.INTER_AREA)
            h, w = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        face = landmarker.detect(rgb, int(t * 1000))
        if face is None:
            return FrameSample.invalid(t, InvalidReason.NO_FACE), None
        return measure(t, face.points, (w, h), face.pose), face.points

    def _render_preview(self, frame: np.ndarray, points: Optional[np.ndarray]) -> QImage:
        """Mirror-image preview with eye landmarks drawn. Display only — never saved."""
        import cv2

        h, w = frame.shape[:2]
        if w > PROCESS_WIDTH:
            scale = PROCESS_WIDTH / w
            frame = cv2.resize(frame, (PROCESS_WIDTH, int(h * scale)), interpolation=cv2.INTER_AREA)
        img = frame.copy()
        if points is not None:
            for eye in (LEFT_EYE, RIGHT_EYE):
                for idx in (eye.corner_a, eye.corner_b):
                    cv2.circle(img, tuple(int(v) for v in points[idx]), 2, (255, 200, 0), -1)
                for u, lo in zip(eye.upper, eye.lower):
                    pu = tuple(int(v) for v in points[u])
                    pl = tuple(int(v) for v in points[lo])
                    cv2.line(img, pu, pl, (80, 220, 120), 1)
                    cv2.circle(img, pu, 2, (80, 220, 120), -1)
                    cv2.circle(img, pl, 2, (80, 220, 120), -1)
        img = cv2.flip(img, 1)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        hh, ww = rgb.shape[:2]
        return QImage(rgb.data, ww, hh, 3 * ww, QImage.Format.Format_RGB888).copy()
