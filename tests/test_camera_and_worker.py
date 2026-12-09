"""Camera failure handling (test 10) and worker behaviour with fake camera/landmarker."""

import threading

import numpy as np
import pytest

from blink_monitor.camera.capture import CameraDisconnected, CameraError, CameraSource
from blink_monitor.detection.classifier import DetectorParams
from blink_monitor.detection.landmarks import FaceResult, LandmarkerError
from blink_monitor.detection.types import EventKind
from synth import make_profile

FRAME = np.zeros((480, 640, 3), dtype=np.uint8)


class FakeCap:
    def __init__(self, frames):
        self.frames = list(frames)  # True = good frame, False = failure; exhausted => failure
        self.released = False

    def isOpened(self):
        return True

    def set(self, *_):
        return True

    def read(self):
        ok = self.frames.pop(0) if self.frames else False
        return (True, FRAME.copy()) if ok else (False, None)

    def release(self):
        self.released = True


class ClosedCap(FakeCap):
    def isOpened(self):
        return False


def test_camera_open_failure_raises_helpful_error():
    cam = CameraSource(0, factory=lambda i, b: ClosedCap([]), backends=[1, 2])
    with pytest.raises(CameraError) as exc:
        cam.open()
    assert "Privacy & security" in str(exc.value)
    assert not cam.is_open


def test_camera_disconnect_raises_and_releases():
    caps = []

    def factory(i, b):
        caps.append(FakeCap([True, True, True]))
        return caps[-1]

    cam = CameraSource(0, factory=factory, backends=[1], max_failures=3)
    cam.open()
    assert cam.read() is not None
    assert cam.read() is not None
    assert cam.read() is None  # transient failure
    assert cam.read() is None
    with pytest.raises(CameraDisconnected):
        cam.read()
    assert caps[0].released and not cam.is_open


def test_camera_exception_during_read_is_handled():
    class Boom(FakeCap):
        def read(self):
            if self.frames:
                return super().read()
            raise OSError("device removed")

    cam = CameraSource(0, factory=lambda i, b: Boom([True]), backends=[1], max_failures=2)
    cam.open()
    assert cam.read() is None
    with pytest.raises(CameraDisconnected):
        cam.read()


# ---------------------------------------------------------------- worker
@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.instance() or QCoreApplication([])


def _face_points(closure: float) -> np.ndarray:
    """Landmarks for a frontal face whose eyes are closed by ``closure`` (0..1 of calibrated range)."""
    from blink_monitor.detection.eye_metrics import LEFT_EYE, RIGHT_EYE

    pts = np.zeros((478, 2), dtype=np.float32) + 320
    ear = 0.30 - closure * 0.24
    for eye, cx in ((RIGHT_EYE, 260.0), (LEFT_EYE, 380.0)):
        a, b = (cx - 20, 240.0), (cx + 20, 240.0)
        pts[eye.corner_a], pts[eye.corner_b] = a, b
        for k, (u, lo) in enumerate(zip(eye.upper, eye.lower)):
            x = cx - 10 + 10 * k
            pts[u] = (x, 240 - ear * 20)
            pts[lo] = (x, 240 + ear * 20)
    return pts


class ScriptedLandmarker:
    """Returns closures from a script; stops the worker when exhausted."""

    def __init__(self, script, stop):
        self.script = list(script)
        self.stop = stop
        self.closed = False

    def detect(self, rgb, ts):
        if not self.script:
            self.stop()
            return None
        c = self.script.pop(0)
        return None if c is None else FaceResult(points=_face_points(c), pose=(0.0, 0.0, 0.0))

    def close(self):
        self.closed = True


def _run_worker(qapp, script, cam_frames, monkeypatch, opens_fail=0):
    from blink_monitor.monitoring import worker as wmod

    # Deterministic clock: one frame every 33 ms.
    clock = {"t": 100.0}

    def mono():
        clock["t"] += 1 / 30
        return clock["t"]

    monkeypatch.setattr(wmod.time, "monotonic", mono)
    attempts = {"n": 0}

    def cam_factory():
        attempts["n"] += 1
        if attempts["n"] <= opens_fail:
            return CameraSource(0, factory=lambda i, b: ClosedCap([]), backends=[1])
        return CameraSource(0, factory=lambda i, b: FakeCap(cam_frames), backends=[1])

    holder = {}
    w = wmod.MonitorWorker(
        model_path=None, camera_index=0, profile=make_profile(), params=DetectorParams(),
        camera_factory=cam_factory,
        landmarker_factory=lambda: holder.setdefault("lm", ScriptedLandmarker(script, lambda: w.request_stop())),
        max_retry_s=0.01,
    )
    w._stop.wait = lambda s: w._stop.is_set()  # don't actually sleep during retries
    events, statuses, updates = [], [], []
    w.blink_event.connect(events.append)
    w.status.connect(lambda c, m: statuses.append(c))
    w.frame_update.connect(updates.append)
    w.run()
    return events, statuses, updates, holder["lm"], attempts["n"]


def blink_script():
    return [0.0] * 30 + [0.3, 0.7, 1.0, 1.0, 0.6, 0.3, 0.1] + [0.0] * 20


def test_worker_counts_blink_end_to_end(qapp, monkeypatch):
    events, statuses, updates, lm, _ = _run_worker(qapp, blink_script(), [True] * 200, monkeypatch)
    assert [e.kind for e in events] == [EventKind.COMPLETE]
    assert statuses[0] == "starting" and "running" in statuses and statuses[-1] == "stopped"
    assert lm.closed
    assert updates[-1].fps > 0


def test_worker_survives_camera_disconnect_and_reconnects(qapp, monkeypatch):
    # The fake camera yields 25 good frames, then fails until it is reopened.
    events, statuses, _, _, attempts = _run_worker(qapp, blink_script() + blink_script(), [True] * 25, monkeypatch)
    assert "camera_error" in statuses
    assert attempts >= 2  # reopened after the disconnect
    assert statuses[-1] == "stopped"
    assert statuses.count("running") >= 2
    # The script contains two blinks; disconnections must never invent or duplicate one.
    assert sum(e.kind == EventKind.COMPLETE for e in events) <= 2


def test_worker_reports_camera_open_failure_and_retries(qapp, monkeypatch):
    events, statuses, _, _, attempts = _run_worker(qapp, blink_script(), [True] * 200, monkeypatch, opens_fail=2)
    assert statuses.count("camera_error") == 2
    assert attempts == 3
    assert [e.kind for e in events] == [EventKind.COMPLETE]


def test_worker_reports_model_failure(qapp):
    from blink_monitor.monitoring.worker import MonitorWorker

    def bad():
        raise LandmarkerError("Face model not found")

    w = MonitorWorker(None, 0, None, DetectorParams(), camera_factory=lambda: None, landmarker_factory=bad)
    statuses = []
    w.status.connect(lambda c, m: statuses.append((c, m)))
    w.run()
    assert statuses[1] == ("error", "Face model not found")
    assert statuses[-1][0] == "stopped"


def test_controller_stops_worker_thread_promptly(tmp_path, monkeypatch, qapp):
    """Regression: shutdown used to block for the full 5 s wait (queued quit() during wait())."""
    import time

    monkeypatch.setenv("BLINK_MONITOR_DATA_DIR", str(tmp_path))
    from blink_monitor.config import Settings
    from blink_monitor.monitoring import controller as cmod
    from blink_monitor.monitoring.worker import MonitorWorker
    from blink_monitor.stats.history import HistoryStore

    class EndlessCap(FakeCap):
        def read(self):
            time.sleep(0.01)
            return True, FRAME.copy()

    class StillFace:
        def detect(self, rgb, ts):
            return FaceResult(points=_face_points(0.0), pose=(0.0, 0.0, 0.0))

        def close(self):
            pass

    def make_worker(model_path, camera_index, profile, params, processing_fps=30):
        return MonitorWorker(model_path, camera_index, profile, params,
                             camera_factory=lambda: CameraSource(0, factory=lambda i, b: EndlessCap([]), backends=[1]),
                             landmarker_factory=StillFace)

    monkeypatch.setattr(cmod, "MonitorWorker", make_worker)
    c = cmod.MonitorController(Settings(camera_consent=True), HistoryStore(tmp_path / "h.db"))
    assert c.start_monitoring()
    t_end = time.monotonic() + 0.5
    while time.monotonic() < t_end:
        qapp.processEvents()
    assert c.state == cmod.MonitorState.RUNNING
    t0 = time.monotonic()
    c.stop_monitoring()
    assert time.monotonic() - t0 < 2.0
    assert not c.camera_active
    c.shutdown()
