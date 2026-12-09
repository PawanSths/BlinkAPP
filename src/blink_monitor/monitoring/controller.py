"""Application controller (main thread).

Owns the worker thread, live statistics, history persistence, calibration flow, reminders and
reactions to lock/sleep events. The UI only talks to this object.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage

from ..calibration.calibrator import Calibrator, Phase
from ..calibration.store import delete_profile, load_profile, save_profile
from ..config import Settings, history_db_path, model_path
from ..detection.classifier import STRICTNESS_COMPLETE_FRACTION, DetectorParams
from ..detection.types import BlinkEvent, DetectorState, EventKind, InvalidReason
from ..notifications.reminder import ReminderScheduler
from ..stats.history import HistoryStore
from ..stats.rate import RollingRates
from .worker import FrameUpdate, MonitorWorker

log = logging.getLogger(__name__)

RATE_WINDOW_S = 60.0
RATE_MIN_TRACKED_S = 30.0
AVG_WINDOW_S = 300.0
AVG_MIN_TRACKED_S = 120.0
PRESENCE_TIMEOUT_S = 120.0  # reminders only accrue while a face was seen this recently
RESUME_DELAY_MS = 3000
SLEEP_GAP_S = 20.0


class MonitorState(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    SUSPENDED = "suspended"  # locked / asleep
    ERROR = "error"


INVALID_TEXT = {
    InvalidReason.NO_FACE: "No face detected",
    InvalidReason.HEAD_POSE: "Head turned away",
    InvalidReason.EYE_TOO_SMALL: "Too far from camera",
    InvalidReason.EYE_OUT_OF_FRAME: "Eyes out of frame",
    InvalidReason.BAD_MEASUREMENT: "Unreliable measurement",
}


@dataclass
class Snapshot:
    state: MonitorState = MonitorState.STOPPED
    status_message: str = ""
    complete_per_min: Optional[float] = None
    incomplete_per_min: Optional[float] = None
    avg5_complete_per_min: Optional[float] = None
    tracked_in_window_s: float = 0.0
    session_complete: int = 0
    session_incomplete: int = 0
    session_uncertain: int = 0
    monitoring_s: float = 0.0
    last_complete: Optional[datetime] = None
    face_detected: bool = False
    tracking_text: str = "—"
    tracking_quality: Optional[float] = None  # share of usable frames over the last 5 s
    fps: float = 0.0
    detector_state: DetectorState = DetectorState.UNCALIBRATED
    calibrated: bool = False
    calibration_drift: bool = False
    reminder_remaining_s: Optional[float] = None
    recent_minutes: list = field(default_factory=list)  # [(label, complete/min|None, incomplete/min|None)]


class MonitorController(QObject):
    snapshot_changed = Signal(object)  # Snapshot
    frame_update = Signal(object)  # FrameUpdate (for calibration/debug views)
    preview = Signal(QImage)
    blink_event = Signal(object)
    reminder_due = Signal()
    calibration_changed = Signal()
    calibration_finished = Signal(object)  # CalibrationResult
    state_changed = Signal(str)
    error = Signal(str)

    def __init__(self, settings: Settings, history: Optional[HistoryStore] = None):
        super().__init__()
        self.settings = settings
        self.profile = load_profile()
        self.history = history or HistoryStore(history_db_path())
        self.rates = RollingRates(horizon_s=AVG_WINDOW_S)
        self.reminders = ReminderScheduler(settings.reminder_minutes * 60, settings.reminders_enabled)
        self.calibrator: Optional[Calibrator] = None

        self.state = MonitorState.STOPPED
        self.status_message = "Monitoring is off"
        self._thread: Optional[QThread] = None
        self._worker: Optional[MonitorWorker] = None
        self._session_id: Optional[int] = None
        self._session_counts = {EventKind.COMPLETE: 0, EventKind.INCOMPLETE: 0, EventKind.UNCERTAIN: 0}
        self._monitoring_s = 0.0
        self._last_complete: Optional[datetime] = None
        self._last_update: Optional[FrameUpdate] = None
        self._last_face_t: Optional[float] = None
        self._quality: deque[tuple[float, bool]] = deque()
        self._preview_requests: set[str] = set()
        self._resume_wanted = False
        self._locked = False
        self._last_wall = time.time()
        self._last_mono = time.monotonic()
        self._recent_cache: list = []
        self._recent_cache_t = 0.0

        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(250)
        self._ui_timer.timeout.connect(self._emit_snapshot)
        self._ui_timer.start()
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(30_000)
        self._flush_timer.timeout.connect(self._periodic)
        self._flush_timer.start()
        self._resume_timer = QTimer(self)
        self._resume_timer.setSingleShot(True)
        self._resume_timer.timeout.connect(self._resume_after_interruption)

    # ------------------------------------------------------------------ properties
    @property
    def calibrated(self) -> bool:
        return self.profile is not None

    @property
    def camera_active(self) -> bool:
        return self._thread is not None

    def detector_params(self) -> DetectorParams:
        return DetectorParams.for_strictness(self.settings.strictness)

    # ------------------------------------------------------------------ monitoring control
    def start_monitoring(self) -> bool:
        if not self.settings.camera_consent:
            self.error.emit("Camera access has not been authorised yet.")
            return False
        if self._thread is not None:
            return True
        if self._session_id is None:
            self._session_id = self.history.start_session(datetime.now())
            self._session_counts = {k: 0 for k in self._session_counts}
            self._monitoring_s = 0.0
        self._start_worker()
        return True

    def pause_monitoring(self) -> None:
        """Release the camera but keep the session open."""
        self._resume_wanted = False
        self._resume_timer.stop()
        self._stop_worker()
        if self._session_id is not None:
            self._set_state(MonitorState.PAUSED, "Monitoring paused — camera off")
        else:
            self._set_state(MonitorState.STOPPED, "Monitoring is off")

    def stop_monitoring(self) -> None:
        self._resume_wanted = False
        self._resume_timer.stop()
        self.cancel_calibration()
        self._stop_worker()
        self._end_session()
        self._set_state(MonitorState.STOPPED, "Monitoring is off")

    def _start_worker(self) -> None:
        worker = MonitorWorker(model_path(), self.settings.camera_index, self.profile, self.detector_params(),
                               processing_fps=self.settings.processing_fps)
        thread = QThread()
        thread.setObjectName("MonitorWorker")
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        # Direct: quit() is thread-safe, and a queued call would never run while the main thread
        # is blocked in thread.wait() during shutdown.
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.frame_update.connect(self._on_frame)
        worker.blink_event.connect(self._on_event)
        worker.status.connect(self._on_worker_status)
        worker.preview.connect(self.preview)
        worker.set_preview_enabled(bool(self._preview_requests))
        self._worker, self._thread = worker, thread
        self.rates.clear()
        self._quality.clear()
        self.reminders.pause()
        self._set_state(MonitorState.STARTING, "Starting camera…")
        thread.start()

    def _stop_worker(self) -> None:
        worker, thread = self._worker, self._thread
        self._worker = self._thread = None
        self.reminders.pause()
        self._last_update = None
        if worker is None or thread is None:
            return
        worker.request_stop()
        if not thread.wait(5000):
            log.error("Worker thread did not stop in time")
        # Signals already queued from the worker are dropped by the identity checks below.
        worker.deleteLater()
        thread.deleteLater()

    def _end_session(self) -> None:
        if self._session_id is not None:
            self.history.end_session(self._session_id, datetime.now())
            self._session_id = None

    def _set_state(self, state: MonitorState, message: str) -> None:
        self.state = state
        self.status_message = message
        self.state_changed.emit(state.value)
        self._emit_snapshot()

    # ------------------------------------------------------------------ worker signals
    def _on_worker_status(self, code: str, message: str) -> None:
        if self.sender() is not self._worker:
            return
        if code == "running":
            self._set_state(MonitorState.RUNNING, message)
        elif code == "camera_error":
            self._set_state(MonitorState.ERROR, message)
        elif code == "error":
            self._set_state(MonitorState.ERROR, message)
            self.error.emit(message)
            self._stop_worker()
        elif code == "starting":
            self._set_state(MonitorState.STARTING, message)

    def _on_frame(self, upd: FrameUpdate) -> None:
        if self.sender() is not self._worker:
            return
        now = upd.sample.t
        if self._last_update is not None and self.state == MonitorState.RUNNING:
            self._monitoring_s += max(0.0, min(now - self._last_update.sample.t, 1.0))
        self._last_update = upd
        if upd.sample.face_detected:
            self._last_face_t = now
        if upd.tracked_dt > 0:
            self.rates.add_tracked(now, upd.tracked_dt)
            if self._session_id is not None:
                self.history.add_tracked(self._session_id, datetime.now(), upd.tracked_dt)
        self._quality.append((now, upd.invalid_reason is None and upd.sample.valid))
        while self._quality and self._quality[0][0] < now - 5.0:
            self._quality.popleft()
        if self.calibrator is not None:
            self.calibrator.add_sample(upd.sample)
            if self.calibrator.phase in (Phase.DONE, Phase.FAILED):
                self._finish_calibration()
        self.frame_update.emit(upd)

    def _on_event(self, ev: BlinkEvent) -> None:
        if self.sender() is not self._worker or self.calibrator is not None:
            return  # deliberate calibration blinks are not counted as monitoring data
        wall = datetime.now()
        self.rates.add_event(ev.t_end, ev.kind)
        self._session_counts[ev.kind] += 1
        if ev.kind == EventKind.COMPLETE:
            self._last_complete = wall
        if self._session_id is not None:
            self.history.record_event(self._session_id, wall, ev)
        self.blink_event.emit(ev)

    # ------------------------------------------------------------------ preview
    def request_preview(self, key: str, enabled: bool) -> None:
        if enabled:
            self._preview_requests.add(key)
        else:
            self._preview_requests.discard(key)
        if self._worker is not None:
            self._worker.set_preview_enabled(bool(self._preview_requests))

    # ------------------------------------------------------------------ calibration
    def begin_calibration(self) -> bool:
        if not self.start_monitoring():
            return False
        self.calibrator = Calibrator(complete_fraction=STRICTNESS_COMPLETE_FRACTION[self.settings.strictness])
        self.calibrator.start()
        return True

    def cancel_calibration(self) -> None:
        self.calibrator = None

    def _finish_calibration(self) -> None:
        cal, self.calibrator = self.calibrator, None
        result = cal.result
        if result is not None and result.ok and result.profile is not None:
            self.profile = result.profile
            save_profile(result.profile)
            self.apply_detector_settings()
            self.calibration_changed.emit()
        self.calibration_finished.emit(result)

    def apply_detector_settings(self) -> None:
        if self._worker is not None:
            self._worker.set_profile(self.profile, self.detector_params())

    def delete_calibration(self) -> None:
        delete_profile()
        self.profile = None
        self.apply_detector_settings()
        self.calibration_changed.emit()

    def delete_history(self) -> None:
        session_was_open = self._session_id is not None
        self.history.delete_all()
        self._session_id = None
        if session_was_open and self._thread is not None:
            self._session_id = self.history.start_session(datetime.now())
        self._session_counts = {k: 0 for k in self._session_counts}
        self._last_complete = None
        self.rates.clear()

    def apply_settings(self) -> None:
        self.reminders.enabled = self.settings.reminders_enabled
        self.reminders.set_interval(self.settings.reminder_minutes * 60)
        self.apply_detector_settings()

    # ------------------------------------------------------------------ system events
    def on_system_suspend(self) -> None:
        log.info("System suspend")
        self._interrupt()

    def on_session_lock(self) -> None:
        log.info("Session locked")
        self._locked = True
        self._interrupt()

    def on_system_resume(self, user_present: bool) -> None:
        log.info("System resume (user_present=%s, locked=%s)", user_present, self._locked)
        # PBT_APMRESUMEAUTOMATIC alone doesn't mean anyone is there. Wait for unlock or user input.
        if user_present and not self._locked:
            self._schedule_resume()

    def on_session_unlock(self) -> None:
        log.info("Session unlocked")
        self._locked = False
        self._schedule_resume()

    def _interrupt(self) -> None:
        if self._thread is not None or self.state == MonitorState.SUSPENDED:
            self._resume_wanted = self._resume_wanted or self._thread is not None
        self._resume_timer.stop()
        self.cancel_calibration()
        if self._thread is not None:
            self._stop_worker()
            self._set_state(MonitorState.SUSPENDED, "Paused while the computer is locked or asleep")
        self.history.flush()

    def _schedule_resume(self) -> None:
        should = self._resume_wanted or (
            self.settings.auto_monitor and self.settings.camera_consent and self.state == MonitorState.SUSPENDED
        )
        if should and self._thread is None:
            self._resume_timer.start(RESUME_DELAY_MS)

    def _resume_after_interruption(self) -> None:
        if self._locked:
            return
        self._resume_wanted = False
        self.start_monitoring()

    # ------------------------------------------------------------------ periodic work
    def _on_tick(self) -> None:
        wall, mono = time.time(), time.monotonic()
        wall_gap = wall - self._last_wall
        self._last_wall, self._last_mono = wall, mono
        if wall_gap > SLEEP_GAP_S:
            # Missed timer ticks: the machine was asleep (Modern Standby may not broadcast events).
            log.info("Detected %.0f s gap in timer ticks; treating as sleep/resume", wall_gap)
            if self._thread is not None:
                self._interrupt()
            if not self._locked:
                self._schedule_resume()
        present = self._last_face_t is not None and mono - self._last_face_t < PRESENCE_TIMEOUT_S
        active = self.state == MonitorState.RUNNING and present and self.calibrator is None
        if self.reminders.tick(mono, active):
            self.reminder_due.emit()

    def _periodic(self) -> None:
        self.history.flush()
        upd = self._last_update
        if self.state == MonitorState.RUNNING and upd is not None:
            q = sum(ok for _, ok in self._quality) / len(self._quality) if self._quality else 0.0
            c = self._session_counts
            log.info(
                "status: fps=%.1f quality=%.0f%% detector=%s session complete=%d incomplete=%d uncertain=%d",
                upd.fps, q * 100, upd.state.value, c[EventKind.COMPLETE], c[EventKind.INCOMPLETE],
                c[EventKind.UNCERTAIN],
            )

    def _emit_snapshot(self) -> None:
        now = time.monotonic()
        upd = self._last_update
        snap = Snapshot(
            state=self.state,
            status_message=self.status_message,
            session_complete=self._session_counts[EventKind.COMPLETE],
            session_incomplete=self._session_counts[EventKind.INCOMPLETE],
            session_uncertain=self._session_counts[EventKind.UNCERTAIN],
            monitoring_s=self._monitoring_s,
            last_complete=self._last_complete,
            calibrated=self.calibrated,
            reminder_remaining_s=self.reminders.remaining_s() if self.reminders.enabled else None,
        )
        if self.state == MonitorState.RUNNING and upd is not None:
            t = upd.sample.t
            snap.complete_per_min = self.rates.per_minute(t, RATE_WINDOW_S, EventKind.COMPLETE, RATE_MIN_TRACKED_S)
            snap.incomplete_per_min = self.rates.per_minute(t, RATE_WINDOW_S, EventKind.INCOMPLETE, RATE_MIN_TRACKED_S)
            snap.avg5_complete_per_min = self.rates.per_minute(t, AVG_WINDOW_S, EventKind.COMPLETE, AVG_MIN_TRACKED_S)
            snap.tracked_in_window_s = self.rates.tracked_seconds(t, RATE_WINDOW_S)
            snap.face_detected = upd.sample.face_detected
            snap.fps = upd.fps
            snap.detector_state = upd.state
            snap.calibration_drift = upd.calibration_drift
            if self._quality:
                snap.tracking_quality = sum(ok for _, ok in self._quality) / len(self._quality)
            if upd.idle:
                snap.tracking_text = "Waiting for face (low-power mode)"
            elif not self.calibrated:
                snap.tracking_text = "Calibration required"
            elif upd.invalid_reason is not None:
                snap.tracking_text = INVALID_TEXT.get(upd.invalid_reason, "Not tracking")
            elif upd.state == DetectorState.SETTLING:
                snap.tracking_text = "Acquiring eyes…"
            else:
                snap.tracking_text = "Tracking both eyes"
        snap.recent_minutes = self._recent_minutes()
        self.snapshot_changed.emit(snap)

    def _recent_minutes(self, n: int = 30) -> list:
        """Per-minute rates for today's last ``n`` minutes from history (+ unflushed data)."""
        mono = time.monotonic()
        if self._recent_cache and mono - self._recent_cache_t < 5.0:
            return self._recent_cache
        self._recent_cache_t = mono
        self.history.flush()
        rows = {r.minute: r for r in self.history.minutes_for_day(datetime.now().date())}
        out = []
        now = datetime.now().replace(second=0, microsecond=0)
        for i in range(n - 1, -1, -1):
            m = now - timedelta(minutes=i)
            key = m.strftime("%Y-%m-%d %H:%M")
            r = rows.get(key)
            if r is None or r.tracked_s < 20:
                out.append((m.strftime("%H:%M"), None, None))
            else:
                out.append((m.strftime("%H:%M"), r.complete * 60 / r.tracked_s, r.incomplete * 60 / r.tracked_s))
        self._recent_cache = out
        return out

    # ------------------------------------------------------------------ shutdown
    def shutdown(self) -> None:
        self._tick.stop()
        self._ui_timer.stop()
        self._flush_timer.stop()
        self._resume_timer.stop()
        self._stop_worker()
        self._end_session()
        self.history.close()
