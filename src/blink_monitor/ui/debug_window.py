"""Optional live debug view: landmarks, apertures, closure fractions and classifier state.

Display only. Frames are never written to disk.
"""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..detection.types import BlinkEvent
from ..monitoring.controller import MonitorController
from ..monitoring.worker import FrameUpdate
from .icons import app_icon
from .widgets import SignalPlot, muted


class DebugWindow(QWidget):
    def __init__(self, controller: MonitorController):
        super().__init__()
        self.setWindowTitle("Blink Monitor — live debug view")
        self.setWindowIcon(app_icon())
        self.controller = controller
        self.resize(980, 620)
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.video = QLabel("Start monitoring to see the camera.")
        self.video.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video.setMinimumSize(480, 360)
        self.video.setStyleSheet("background: #0F172A; color: #CBD5E1; border-radius: 8px;")
        top.addWidget(self.video, 3)
        self.values = QLabel()
        mono = QFont("Consolas")
        mono.setPointSize(10)
        self.values.setFont(mono)
        self.values.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.values.setMinimumWidth(320)
        top.addWidget(self.values, 2)
        root.addLayout(top, 3)
        self.plot = SignalPlot()
        root.addWidget(self.plot, 2)
        self.events = QLabel()
        self.events.setFont(mono)
        root.addWidget(self.events)
        root.addWidget(muted("Preview is mirrored. Green lines are the three lid-gap pairs per eye. "
                             "Closure 0 = your open baseline, 1 = your calibrated complete closure."))
        self._recent: deque[str] = deque(maxlen=6)
        controller.frame_update.connect(self._on_frame)
        controller.preview.connect(self._on_preview)
        controller.blink_event.connect(self._on_event)

    def showEvent(self, e):
        super().showEvent(e)
        self.plot.complete_level = self.controller.detector_params().complete_fraction
        self.controller.request_preview("debug", True)

    def closeEvent(self, e):
        self.controller.request_preview("debug", False)
        super().closeEvent(e)

    def _on_preview(self, img: QImage) -> None:
        if self.isVisible():
            self.video.setPixmap(QPixmap.fromImage(img).scaled(
                self.video.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def _on_frame(self, u: FrameUpdate) -> None:
        if not self.isVisible():
            return
        s = u.sample

        def f(v, fmt="{:.3f}"):
            return "—" if v is None else fmt.format(v)

        self.values.setText(
            f"state            {u.state.value}\n"
            f"invalid reason   {u.invalid_reason.value if u.invalid_reason else '—'}\n"
            f"fps              {u.fps:.1f}\n"
            f"idle mode        {u.idle}\n\n"
            f"aperture  left   {f(s.ear_left)}\n"
            f"aperture  right  {f(s.ear_right)}\n"
            f"closure   left   {f(u.closure_left, '{:.2f}')}\n"
            f"closure   right  {f(u.closure_right, '{:.2f}')}\n\n"
            f"yaw / pitch      {f(s.yaw, '{:.1f}')} / {f(s.pitch, '{:.1f}')}\n"
            f"eye width px     {f(s.eye_width_px, '{:.1f}')}\n"
            f"interocular px   {f(s.interocular_px, '{:.1f}')}\n"
            f"baseline drift   {u.calibration_drift}"
        )
        self.plot.add(s.t, u.closure_left, u.closure_right)

    def _on_event(self, ev: BlinkEvent) -> None:
        reason = f" ({ev.reason.value})" if ev.reason else ""
        self._recent.appendleft(
            f"{ev.kind.value:10s}{reason:18s} peak L {ev.peak_left:.2f} R {ev.peak_right:.2f}  {ev.duration * 1000:.0f} ms"
        )
        self.events.setText("\n".join(self._recent))
