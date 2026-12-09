"""Settings screen: start-up, monitoring, reminders, detection strictness, privacy & data."""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import data_dir
from ..monitoring.controller import MonitorController
from ..system import startup
from .widgets import card, muted

log = logging.getLogger(__name__)


class SettingsPage(QWidget):
    open_debug = Signal()

    def __init__(self, controller: MonitorController):
        super().__init__()
        self.setObjectName("Page")
        self.controller = controller
        s = controller.settings

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("ScrollBody")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        root = QVBoxLayout(body)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        # start-up ---------------------------------------------------------------
        c1, l1 = self._section(root, "Start-up & background")
        self.cb_startup = QCheckBox("Start Blink Monitor when I sign in to Windows")
        self.cb_minimized = QCheckBox("Start minimised in the system tray")
        self.cb_auto = QCheckBox("Start webcam monitoring automatically (at start-up and after unlocking)")
        self.cb_tray = QCheckBox("Closing the window keeps Blink Monitor running in the tray")
        for cb in (self.cb_startup, self.cb_minimized, self.cb_auto, self.cb_tray):
            l1.addWidget(cb)
        l1.addWidget(muted(
            "Monitoring always pauses and releases the camera when you lock the computer or it goes to sleep. "
            "After you unlock, it resumes if it was running before or if automatic monitoring is on."
        ))

        # reminders ---------------------------------------------------------------
        c2, l2 = self._section(root, "Eye-break reminders")
        self.cb_reminders = QCheckBox("Remind me to do gentle, complete blinks")
        l2.addWidget(self.cb_reminders)
        form = QFormLayout()
        self.sp_minutes = QSpinBox()
        self.sp_minutes.setRange(1, 240)
        self.sp_minutes.setSuffix(" min of active monitoring")
        self.sp_minutes.setMaximumWidth(260)
        form.addRow("Interval", self.sp_minutes)
        l2.addLayout(form)
        l2.addWidget(muted("The timer only runs while monitoring is active and you are at the screen."))

        # detection ---------------------------------------------------------------
        c3, l3 = self._section(root, "Detection")
        form3 = QFormLayout()
        self.cmb_strict = QComboBox()
        self.cmb_strict.addItem("Standard — closure ≥ 80 % of your calibrated complete blink", "standard")
        self.cmb_strict.addItem("Strict — closure ≥ 88 % (fewer false complete blinks, more misses)", "strict")
        self.cmb_strict.setMaximumWidth(520)
        form3.addRow("Complete-blink threshold", self.cmb_strict)
        self.cmb_fps = QComboBox()
        self.cmb_fps.addItem("30 fps — most accurate (recommended)", 30)
        self.cmb_fps.addItem("20 fps — lower CPU use", 20)
        self.cmb_fps.addItem("15 fps — battery saver (some fast complete blinks will count as incomplete)", 15)
        self.cmb_fps.setMaximumWidth(520)
        form3.addRow("Processing rate", self.cmb_fps)
        self.sp_camera = QSpinBox()
        self.sp_camera.setRange(0, 9)
        self.sp_camera.setMaximumWidth(80)
        form3.addRow("Camera number", self.sp_camera)
        l3.addLayout(form3)
        dbg = QPushButton("Open live debug view…")
        dbg.clicked.connect(self.open_debug)
        row = QHBoxLayout()
        row.addWidget(dbg)
        row.addStretch(1)
        l3.addLayout(row)
        l3.addWidget(muted("The debug view shows landmarks, eye-aperture values and the classifier state. "
                           "It is displayed live only and never recorded."))

        # privacy -----------------------------------------------------------------
        c4, l4 = self._section(root, "Privacy & data")
        l4.addWidget(muted(
            "All processing happens on this computer. No video or photos are recorded or uploaded and the "
            "microphone is never used. Only blink counts, timings and calibration numbers are stored in "
            f"{data_dir()}."
        ))
        self.consent_label = muted("")
        l4.addWidget(self.consent_label)
        row4 = QHBoxLayout()
        self.btn_revoke = QPushButton("Revoke camera permission")
        self.btn_del_hist = QPushButton("Delete history…")
        self.btn_del_cal = QPushButton("Delete calibration…")
        self.btn_folder = QPushButton("Open data folder")
        for b in (self.btn_revoke, self.btn_del_hist, self.btn_del_cal):
            b.setObjectName("Danger")
        for b in (self.btn_revoke, self.btn_del_hist, self.btn_del_cal, self.btn_folder):
            row4.addWidget(b)
        row4.addStretch(1)
        l4.addLayout(row4)
        root.addStretch(1)

        self.load()
        for cb in (self.cb_startup, self.cb_minimized, self.cb_auto, self.cb_tray, self.cb_reminders):
            cb.toggled.connect(self.save)
        self.sp_minutes.valueChanged.connect(self.save)
        self.sp_camera.valueChanged.connect(self.save)
        self.cmb_strict.currentIndexChanged.connect(self.save)
        self.cmb_fps.currentIndexChanged.connect(self.save)
        self.btn_revoke.clicked.connect(self._revoke)
        self.btn_del_hist.clicked.connect(self._delete_history)
        self.btn_del_cal.clicked.connect(self._delete_calibration)
        self.btn_folder.clicked.connect(lambda: os.startfile(str(data_dir())))

    def _section(self, root, title: str):
        c = card()
        lay = QVBoxLayout(c)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        lay.addWidget(t)
        root.addWidget(c)
        return c, lay

    def load(self) -> None:
        s = self.controller.settings
        widgets = (self.cb_startup, self.cb_minimized, self.cb_auto, self.cb_tray, self.cb_reminders,
                   self.sp_minutes, self.sp_camera, self.cmb_strict, self.cmb_fps)
        for w in widgets:
            w.blockSignals(True)
        try:
            self.cb_startup.setChecked(startup.is_enabled())
        except Exception:
            self.cb_startup.setChecked(s.start_with_windows)
        self.cb_minimized.setChecked(s.start_minimized)
        self.cb_auto.setChecked(s.auto_monitor)
        self.cb_tray.setChecked(s.close_to_tray)
        self.cb_reminders.setChecked(s.reminders_enabled)
        self.sp_minutes.setValue(s.reminder_minutes)
        self.sp_camera.setValue(s.camera_index)
        self.cmb_strict.setCurrentIndex(0 if s.strictness == "standard" else 1)
        self.cmb_fps.setCurrentIndex(max(0, self.cmb_fps.findData(s.processing_fps)))
        for w in widgets:
            w.blockSignals(False)
        self.sp_minutes.setEnabled(s.reminders_enabled)
        self.consent_label.setText(
            "Camera permission: granted." if s.camera_consent else "Camera permission: not granted yet."
        )
        self.btn_revoke.setEnabled(s.camera_consent)

    def save(self) -> None:
        s = self.controller.settings
        if self.cb_startup.isChecked() != s.start_with_windows or self.cb_startup.isChecked() != startup.is_enabled():
            try:
                startup.set_enabled(self.cb_startup.isChecked())
            except OSError as exc:
                QMessageBox.warning(self, "Start-up", f"Could not change the start-up setting: {exc}")
        s.start_with_windows = self.cb_startup.isChecked()
        s.start_minimized = self.cb_minimized.isChecked()
        s.auto_monitor = self.cb_auto.isChecked()
        s.close_to_tray = self.cb_tray.isChecked()
        s.reminders_enabled = self.cb_reminders.isChecked()
        s.reminder_minutes = self.sp_minutes.value()
        camera_changed = s.camera_index != self.sp_camera.value() or s.processing_fps != self.cmb_fps.currentData()
        s.processing_fps = self.cmb_fps.currentData()
        s.camera_index = self.sp_camera.value()
        s.strictness = self.cmb_strict.currentData()
        s.save()
        self.sp_minutes.setEnabled(s.reminders_enabled)
        self.controller.apply_settings()
        if camera_changed and self.controller.camera_active:
            self.controller.pause_monitoring()
            self.controller.start_monitoring()

    def _revoke(self) -> None:
        self.controller.stop_monitoring()
        self.controller.settings.camera_consent = False
        self.controller.settings.auto_monitor = False
        self.controller.settings.save()
        self.load()

    def _delete_history(self) -> None:
        if QMessageBox.question(self, "Delete history",
                                "Permanently delete all recorded blink statistics?") == QMessageBox.StandardButton.Yes:
            self.controller.delete_history()
            QMessageBox.information(self, "Delete history", "History deleted.")

    def _delete_calibration(self) -> None:
        if QMessageBox.question(self, "Delete calibration",
                                "Delete your calibration? Blink classification stops until you calibrate again."
                                ) == QMessageBox.StandardButton.Yes:
            self.controller.delete_calibration()
