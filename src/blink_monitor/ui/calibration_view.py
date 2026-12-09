"""Guided calibration screen."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..calibration.calibrator import CalibrationResult, Phase
from ..monitoring.controller import INVALID_TEXT, MonitorController
from ..monitoring.worker import FrameUpdate
from . import theme
from .widgets import card, muted

POSITION_STABLE_S = 2.0
BLINK_CUE_INTERVAL_MS = 2200

STEPS = [
    ("Position", "Sit as you normally do when working, face the screen, and make sure your face is evenly lit."),
    ("Open eyes", "Keep your eyes open naturally and look at the screen for 5 seconds. Blink only if you need to."),
    ("Gentle blinks", "Blink gently and completely, with both eyes, each time the dot lights up — about 10 times. "
                      "Close your eyes comfortably; do not squeeze."),
]


class CalibrationPage(QWidget):
    def __init__(self, controller: MonitorController, request_consent):
        super().__init__()
        self.setObjectName("Page")
        self.controller = controller
        self.request_consent = request_consent
        self._mode = "idle"  # idle | positioning | running | done
        self._stable_since: Optional[float] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        title = QLabel("Calibration")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        root.addWidget(muted(
            "Calibration measures your own open-eye level and your own complete-closure level for each eye, "
            "so the app does not rely on a one-size-fits-all threshold. Recalibrate if you change seat position, "
            "glasses, camera or lighting."
        ))

        body = QHBoxLayout()
        body.setSpacing(16)
        # preview
        pv = card()
        pvl = QVBoxLayout(pv)
        pvl.setContentsMargins(12, 12, 12, 12)
        self.preview = QLabel("Camera preview appears here during calibration.\nNothing is recorded or saved.")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(400, 300)
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.preview.setStyleSheet("background: #0F172A; color: #CBD5E1; border-radius: 8px;")
        pvl.addWidget(self.preview, 1)
        self.tracking = muted("")
        pvl.addWidget(self.tracking)
        body.addWidget(pv, 3)

        # steps panel
        panel = card()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(10)
        self.step_labels = []
        for i, (name, _) in enumerate(STEPS):
            lbl = QLabel(f"{i + 1}. {name}")
            self.step_labels.append(lbl)
            pl.addWidget(lbl)
        self.instruction = QLabel("Press “Start calibration” when you are ready.")
        self.instruction.setWordWrap(True)
        self.instruction.setStyleSheet("font-size: 11pt; margin-top: 8px;")
        pl.addWidget(self.instruction)
        cue_row = QHBoxLayout()
        self.cue = QLabel()
        self.cue.setFixedSize(28, 28)
        self.cue_text = muted("")
        cue_row.addWidget(self.cue)
        cue_row.addWidget(self.cue_text, 1)
        pl.addLayout(cue_row)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        pl.addWidget(self.progress)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.RichText)
        pl.addWidget(self.result)
        pl.addStretch(1)
        btns = QHBoxLayout()
        self.btn_start = QPushButton("Start calibration")
        self.btn_start.setObjectName("Primary")
        self.btn_cancel = QPushButton("Cancel")
        btns.addWidget(self.btn_start)
        btns.addWidget(self.btn_cancel)
        btns.addStretch(1)
        pl.addLayout(btns)
        self.current = muted("")
        pl.addWidget(self.current)
        body.addWidget(panel, 2)
        root.addLayout(body, 1)

        self.btn_start.clicked.connect(self.start)
        self.btn_cancel.clicked.connect(self.cancel)
        controller.frame_update.connect(self._on_frame)
        controller.preview.connect(self._on_preview)
        controller.calibration_finished.connect(self._on_finished)
        controller.calibration_changed.connect(self._show_current)

        self._cue_timer = QTimer(self)
        self._cue_timer.setInterval(BLINK_CUE_INTERVAL_MS)
        self._cue_timer.timeout.connect(self._pulse_cue)
        self._cue_off = QTimer(self)
        self._cue_off.setSingleShot(True)
        self._cue_off.timeout.connect(lambda: self._set_cue(False))
        self._set_cue(False)
        self._set_step(-1)
        self._show_current()
        self._update_buttons()

    # ------------------------------------------------------------------ visibility
    def showEvent(self, e):
        super().showEvent(e)
        self.controller.request_preview("calibration", True)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.controller.request_preview("calibration", False)
        if self._mode in ("positioning", "running"):
            self.cancel()

    # ------------------------------------------------------------------ flow
    def start(self) -> None:
        if not self.controller.settings.camera_consent and not self.request_consent():
            return
        if not self.controller.start_monitoring():
            return
        self.controller.request_preview("calibration", True)
        self._mode = "positioning"
        self._stable_since = None
        self.result.setText("")
        self.progress.setValue(0)
        self._set_step(0)
        self.instruction.setText(STEPS[0][1])
        self._update_buttons()

    def cancel(self) -> None:
        self.controller.cancel_calibration()
        self._mode = "idle"
        self._cue_timer.stop()
        self._set_cue(False)
        self._set_step(-1)
        self.instruction.setText("Calibration cancelled.")
        self.progress.setValue(0)
        self._update_buttons()

    def _on_frame(self, upd: FrameUpdate) -> None:
        s = upd.sample
        reason = s.invalid_reason
        self.tracking.setText(
            "Both eyes tracked" if s.valid else INVALID_TEXT.get(reason, "Not tracking") if reason else "Not tracking"
        )
        if self._mode == "positioning":
            if s.valid:
                if self._stable_since is None:
                    self._stable_since = s.t
                held = s.t - self._stable_since
                self.progress.setValue(int(min(1.0, held / POSITION_STABLE_S) * 100))
                if held >= POSITION_STABLE_S and self.controller.begin_calibration():
                    self._mode = "running"
                    self._set_step(1)
                    self.instruction.setText(STEPS[1][1])
            else:
                self._stable_since = None
                self.progress.setValue(0)
        elif self._mode == "running":
            cal = self.controller.calibrator
            if cal is None:
                return
            if cal.phase == Phase.BLINKS and not self._cue_timer.isActive():
                self._set_step(2)
                self.instruction.setText(STEPS[2][1])
                self._cue_timer.start()
                self._pulse_cue()
            self.progress.setValue(int(cal.progress(s.t) * 100))
            if cal.phase == Phase.BLINKS:
                self.cue_text.setText(f"{cal.blinks_detected} of {cal.params.target_blinks} blinks detected")

    def _on_finished(self, result: Optional[CalibrationResult]) -> None:
        self._cue_timer.stop()
        self._set_cue(False)
        self._mode = "done"
        self._set_step(-1)
        if result is not None and result.ok:
            self.progress.setValue(100)
            self.instruction.setText("Calibration complete. Monitoring will now use your personal thresholds.")
            warn = "".join(f"<br>⚠ {w}" for w in result.warnings)
            self.result.setText(f"<span style='color:{theme.OK}'>✔ Calibration saved.</span>{warn}")
        else:
            errs = "".join(f"<li>{e}</li>" for e in (result.errors if result else ["Calibration stopped."]))
            self.instruction.setText("Calibration was not accurate enough. Please try again.")
            self.result.setText(f"<span style='color:{theme.DANGER}'>Calibration failed:</span><ul>{errs}</ul>")
        self._update_buttons()

    def _on_preview(self, img: QImage) -> None:
        if not self.isVisible():
            return
        pm = QPixmap.fromImage(img).scaled(
            self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.preview.setPixmap(pm)

    # ------------------------------------------------------------------ helpers
    def _pulse_cue(self) -> None:
        self._set_cue(True)
        self._cue_off.start(500)

    def _set_cue(self, on: bool) -> None:
        color = theme.ACCENT if on else theme.BORDER
        self.cue.setStyleSheet(f"background: {color}; border-radius: 14px;")
        if not on and self._mode != "running":
            self.cue_text.setText("")

    def _set_step(self, idx: int) -> None:
        for i, lbl in enumerate(self.step_labels):
            if i == idx:
                lbl.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 600;")
            elif idx > i:
                lbl.setStyleSheet(f"color: {theme.OK};")
            else:
                lbl.setStyleSheet(f"color: {theme.MUTED};")

    def _update_buttons(self) -> None:
        busy = self._mode in ("positioning", "running")
        self.btn_start.setEnabled(not busy)
        self.btn_start.setText("Recalibrate" if self.controller.calibrated and not busy else "Start calibration")
        self.btn_cancel.setVisible(busy)

    def _show_current(self) -> None:
        p = self.controller.profile
        if p is None:
            self.current.setText("No calibration saved yet.")
        else:
            self.current.setText(
                f"Current calibration: {p.created_at.replace('T', ' ')} · {p.blink_count} reference blinks · "
                f"open/closed aperture L {p.left.open_baseline:.3f}/{p.left.closed_reference:.3f}, "
                f"R {p.right.open_baseline:.3f}/{p.right.closed_reference:.3f}"
            )
        self._update_buttons()
