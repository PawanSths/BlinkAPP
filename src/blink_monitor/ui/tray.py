"""System-tray icon, menu and notifications."""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import APP_NAME
from ..monitoring.controller import MonitorController, MonitorState, Snapshot
from ..notifications.reminder import REMINDER_TEXT, REMINDER_TITLE
from .icons import tray_icon
from .widgets import fmt_rate


class Tray(QSystemTrayIcon):
    def __init__(self, controller: MonitorController, window, start_monitoring, quit_app, open_debug):
        super().__init__(tray_icon("stopped"))
        self.controller = controller
        self.window = window
        self._state = None
        menu = QMenu()
        self.a_open = QAction("Open dashboard", menu)
        self.a_toggle = QAction("Start monitoring", menu)
        self.a_stop = QAction("Stop monitoring", menu)
        self.a_cal = QAction("Calibrate…", menu)
        self.a_debug = QAction("Live debug view", menu)
        self.a_quit = QAction("Quit Blink Monitor", menu)
        for a in (self.a_open, self.a_toggle, self.a_stop, self.a_cal):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self.a_debug)
        menu.addAction(self.a_quit)
        self.setContextMenu(menu)
        self._menu = menu

        self.a_open.triggered.connect(window.bring_to_front)
        self.a_toggle.triggered.connect(
            lambda: controller.pause_monitoring() if controller.camera_active else start_monitoring()
        )
        self.a_stop.triggered.connect(controller.stop_monitoring)
        self.a_cal.triggered.connect(lambda: (window.bring_to_front(), window.show_calibration()))
        self.a_debug.triggered.connect(open_debug)
        self.a_quit.triggered.connect(quit_app)
        self.activated.connect(self._on_activated)
        controller.snapshot_changed.connect(self._on_snapshot)
        controller.reminder_due.connect(self.show_reminder)
        controller.error.connect(lambda msg: self.notify("Blink Monitor", msg, QSystemTrayIcon.MessageIcon.Warning))

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.window.bring_to_front()

    def _on_snapshot(self, s: Snapshot) -> None:
        state = s.state.value
        if state != self._state:
            self._state = state
            icon_state = {"running": "running", "starting": "starting", "error": "error"}.get(state, "stopped")
            self.setIcon(tray_icon(icon_state))
        self.a_toggle.setText("Pause monitoring" if self.controller.camera_active else "Start monitoring")
        self.a_stop.setEnabled(s.state != MonitorState.STOPPED)
        if s.state == MonitorState.RUNNING:
            tip = f"{APP_NAME} — camera on\nComplete blinks/min: {fmt_rate(s.complete_per_min)}"
        else:
            tip = f"{APP_NAME} — {s.status_message}"
        self.setToolTip(tip[:127])

    def notify(self, title: str, text: str, icon=QSystemTrayIcon.MessageIcon.Information) -> None:
        if self.isVisible() and QSystemTrayIcon.supportsMessages():
            self.showMessage(title, text, icon, 15000)

    def show_reminder(self) -> None:
        self.notify(REMINDER_TITLE, REMINDER_TEXT)
