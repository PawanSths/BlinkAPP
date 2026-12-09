"""Main window with sidebar navigation."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..monitoring.controller import MonitorController, MonitorState, Snapshot
from . import theme
from .calibration_view import CalibrationPage
from .dashboard import DashboardPage
from .history_view import HistoryPage
from .icons import app_icon, eye_pixmap
from .settings_view import SettingsPage
from .widgets import muted


class MainWindow(QMainWindow):
    close_requested = Signal()

    def __init__(self, controller: MonitorController, request_consent):
        super().__init__()
        self.controller = controller
        self.request_consent = request_consent
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1180, 780)
        self.setMinimumSize(980, 680)

        central = QWidget()
        self.setCentralWidget(central)
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # sidebar ---------------------------------------------------------------
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 18, 14, 16)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(eye_pixmap(30))
        brand.addWidget(logo)
        name = QLabel(APP_NAME)
        name.setObjectName("AppTitle")
        brand.addWidget(name)
        brand.addStretch(1)
        sl.addLayout(brand)
        sl.addSpacing(18)

        self.stack = QStackedWidget()
        self.dashboard = DashboardPage()
        self.calibration = CalibrationPage(controller, request_consent)
        self.history = HistoryPage(controller.history)
        self.settings_page = SettingsPage(controller)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for idx, (label, page) in enumerate([("Dashboard", self.dashboard), ("Calibration", self.calibration),
                                             ("History", self.history), ("Settings", self.settings_page)]):
            self.stack.addWidget(page)
            b = QPushButton(label)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(b, idx)
            sl.addWidget(b)
        self.nav_group.idClicked.connect(self.stack.setCurrentIndex)
        self.nav_group.button(0).setChecked(True)
        sl.addStretch(1)

        # camera indicator + quick pause
        self.cam_indicator = QLabel()
        self.cam_indicator.setWordWrap(True)
        sl.addWidget(self.cam_indicator)
        self.quick_btn = QPushButton()
        self.quick_btn.clicked.connect(self._quick_toggle)
        sl.addWidget(self.quick_btn)
        ver = muted(f"v{__version__} · offline")
        ver.setStyleSheet("font-size: 8pt;")
        sl.addSpacing(6)
        sl.addWidget(ver)

        lay.addWidget(side)
        lay.addWidget(self.stack, 1)

        self.dashboard.start_clicked.connect(self.start_monitoring)
        self.dashboard.pause_clicked.connect(controller.pause_monitoring)
        self.dashboard.stop_clicked.connect(controller.stop_monitoring)
        self.dashboard.calibrate_clicked.connect(self.show_calibration)
        controller.snapshot_changed.connect(self._on_snapshot)
        controller.reminder_due.connect(self.dashboard.show_reminder)

    # ------------------------------------------------------------------ actions
    def start_monitoring(self) -> None:
        if not self.controller.settings.camera_consent and not self.request_consent():
            return
        self.controller.start_monitoring()

    def show_calibration(self) -> None:
        self.nav_group.button(1).setChecked(True)
        self.stack.setCurrentIndex(1)

    def show_page(self, idx: int) -> None:
        self.nav_group.button(idx).setChecked(True)
        self.stack.setCurrentIndex(idx)

    def _quick_toggle(self) -> None:
        if self.controller.camera_active:
            self.controller.pause_monitoring()
        else:
            self.start_monitoring()

    def _on_snapshot(self, s: Snapshot) -> None:
        if self.isVisible() and self.stack.currentWidget() is self.dashboard:
            self.dashboard.update_snapshot(s)
        on = s.state in (MonitorState.RUNNING, MonitorState.STARTING)
        color = theme.CAMERA_ON if on else theme.MUTED
        text = "Camera ON" if on else "Camera off"
        self.cam_indicator.setText(f"<span style='color:{color}; font-size:14pt'>●</span> "
                                   f"<span style='color:{color}; font-weight:600'>{text}</span>")
        self.quick_btn.setText("Pause monitoring" if self.controller.camera_active else "Start monitoring")

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if self.controller.settings.close_to_tray:
            e.ignore()
            self.hide()
            self.close_requested.emit()
        else:
            e.accept()
            self.close_requested.emit()
