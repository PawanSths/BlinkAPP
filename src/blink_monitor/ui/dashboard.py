"""Main dashboard: headline complete-blink rate, secondary stats, camera status and recent chart."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..monitoring.controller import MonitorState, Snapshot
from ..notifications.reminder import REMINDER_TEXT, REMINDER_TITLE
from . import theme
from .widgets import Banner, BarChart, StatCard, StatusItem, card, fmt_duration, fmt_rate, muted


class DashboardPage(QWidget):
    start_clicked = Signal()
    pause_clicked = Signal()
    stop_clicked = Signal()
    calibrate_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Page")
        self._reminder_until = 0.0
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        # header ---------------------------------------------------------------
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        self.subtitle = muted("Monitoring is off")
        self.subtitle.setWordWrap(False)
        title_box.addWidget(title)
        title_box.addWidget(self.subtitle)
        header.addLayout(title_box, 1)
        self.btn_start = QPushButton("Start monitoring")
        self.btn_start.setObjectName("Primary")
        self.btn_pause = QPushButton("Pause")
        self.btn_stop = QPushButton("Stop")
        for b in (self.btn_start, self.btn_pause, self.btn_stop):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            header.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        self.btn_start.clicked.connect(self.start_clicked)
        self.btn_pause.clicked.connect(self.pause_clicked)
        self.btn_stop.clicked.connect(self.stop_clicked)
        root.addLayout(header)

        self.banner = Banner()
        self.banner.label.linkActivated.connect(lambda _: self.calibrate_clicked.emit())
        root.addWidget(self.banner)

        # hero + secondary grid ---------------------------------------------------
        top = QHBoxLayout()
        top.setSpacing(16)
        hero = card()
        hero_l = QVBoxLayout(hero)
        hero_l.setContentsMargins(24, 20, 24, 20)
        hero_l.addWidget(muted("Estimated complete blinks per minute"))
        self.hero_value = QLabel("—")
        self.hero_value.setStyleSheet(f"color: {theme.ACCENT}; font-size: 54pt; font-weight: 600;")
        hero_l.addWidget(self.hero_value)
        self.hero_hint = muted("Rolling 60-second window, normalised to the time your eyes were tracked.")
        hero_l.addWidget(self.hero_hint)
        hero_l.addStretch(1)
        self.last_blink = muted("Last complete blink: —")
        hero_l.addWidget(self.last_blink)
        hero.setMinimumWidth(300)
        top.addWidget(hero, 5)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.c_incomplete_rate = StatCard("Incomplete blinks / min", theme.INCOMPLETE, "Rolling 60 s")
        self.c_avg5 = StatCard("5-minute average (complete)", theme.ACCENT, "Needs 2 min of tracking")
        self.c_session_complete = StatCard("Complete blinks this session", theme.ACCENT)
        self.c_session_incomplete = StatCard("Incomplete blinks this session", theme.INCOMPLETE)
        self.c_duration = StatCard("Monitoring time")
        self.c_uncertain = StatCard("Uncertain / not counted", theme.MUTED, "Winks, head movement, lost tracking")
        cards = [self.c_incomplete_rate, self.c_avg5, self.c_session_complete, self.c_session_incomplete,
                 self.c_duration, self.c_uncertain]
        for idx, c in enumerate(cards):
            grid.addWidget(c, idx // 2, idx % 2)
        top.addLayout(grid, 6)
        root.addLayout(top)

        # camera status strip ---------------------------------------------------
        status = card()
        sl = QHBoxLayout(status)
        sl.setContentsMargins(16, 10, 16, 10)
        sl.setSpacing(24)
        self.s_camera = StatusItem("Camera")
        self.s_face = StatusItem("Face")
        self.s_tracking = StatusItem("Eyes")
        self.s_quality = StatusItem("Quality")
        self.s_fps = StatusItem("FPS")
        for s in (self.s_camera, self.s_face, self.s_tracking, self.s_quality, self.s_fps):
            sl.addWidget(s)
        sl.addStretch(1)
        root.addWidget(status)

        # chart -----------------------------------------------------------------
        chart_card = card()
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(16, 12, 16, 12)
        head = QHBoxLayout()
        t = QLabel("Last 30 minutes")
        t.setObjectName("SectionTitle")
        head.addWidget(t)
        head.addStretch(1)
        self.reminder_label = muted("")
        self.reminder_label.setWordWrap(False)
        head.addWidget(self.reminder_label)
        cl.addLayout(head)
        self.chart = BarChart(min_height=150)
        cl.addWidget(self.chart, 1)
        root.addWidget(chart_card, 1)

        foot = muted(
            "Blink counts are estimates from an ordinary webcam, which cannot confirm that the eyelids touched. "
            "This app is not a medical device and does not replace an eye examination."
        )
        foot.setStyleSheet("font-size: 8.5pt;")
        root.addWidget(foot)

    def show_reminder(self) -> None:
        """In-app copy of the reminder (Windows may suppress notifications in Focus mode)."""
        self._reminder_until = time.monotonic() + 90

    def update_snapshot(self, s: Snapshot) -> None:
        running = s.state == MonitorState.RUNNING
        active = s.state in (MonitorState.RUNNING, MonitorState.STARTING, MonitorState.ERROR)
        self.subtitle.setText(s.status_message)
        self.btn_start.setVisible(not active)
        self.btn_start.setText("Resume monitoring" if s.state == MonitorState.PAUSED else "Start monitoring")
        self.btn_pause.setVisible(active)
        self.btn_stop.setVisible(s.state != MonitorState.STOPPED)

        self.hero_value.setText(fmt_rate(s.complete_per_min) if running else "—")
        if running and s.complete_per_min is None and s.calibrated:
            self.hero_hint.setText(f"Collecting data… {s.tracked_in_window_s:.0f} of 30 s tracked in the last minute.")
        else:
            self.hero_hint.setText("Rolling 60-second window, normalised to the time your eyes were tracked.")
        self.last_blink.setText(
            "Last complete blink: " + (s.last_complete.strftime("%H:%M:%S") if s.last_complete else "—")
        )
        self.c_incomplete_rate.set(fmt_rate(s.incomplete_per_min) if running else "—")
        self.c_avg5.set(fmt_rate(s.avg5_complete_per_min) if running else "—")
        self.c_session_complete.set(str(s.session_complete))
        self.c_session_incomplete.set(str(s.session_incomplete))
        self.c_duration.set(fmt_duration(s.monitoring_s))
        self.c_uncertain.set(str(s.session_uncertain))

        cam_text, cam_color = {
            MonitorState.RUNNING: ("Active", theme.CAMERA_ON),
            MonitorState.STARTING: ("Starting", theme.WARN),
            MonitorState.ERROR: ("Error", theme.DANGER),
            MonitorState.PAUSED: ("Paused", theme.UNCERTAIN),
            MonitorState.SUSPENDED: ("Paused (locked/asleep)", theme.UNCERTAIN),
        }.get(s.state, ("Off", theme.UNCERTAIN))
        self.s_camera.set(cam_text, cam_color)
        if running:
            self.s_face.set("Detected" if s.face_detected else "Not detected", theme.OK if s.face_detected else theme.WARN)
            ok = s.tracking_text == "Tracking both eyes"
            self.s_tracking.set(s.tracking_text, theme.OK if ok else theme.WARN)
            if s.tracking_quality is None:
                self.s_quality.set("—", theme.UNCERTAIN)
            else:
                q = s.tracking_quality
                self.s_quality.set(f"{q:.0%}", theme.OK if q >= 0.9 else theme.WARN if q >= 0.6 else theme.DANGER)
            self.s_fps.set(f"{s.fps:.0f}", theme.OK if s.fps >= 20 else theme.WARN)
        else:
            for item in (self.s_face, self.s_tracking, self.s_quality, self.s_fps):
                item.set("—", theme.UNCERTAIN)

        if s.reminder_remaining_s is not None and running:
            self.reminder_label.setText(f"Next eye-break reminder in {int(s.reminder_remaining_s // 60) + 1} min")
        else:
            self.reminder_label.setText("")
        self.chart.set_data(s.recent_minutes)

        if s.state == MonitorState.ERROR:
            self.banner.show_message(s.status_message, "error")
        elif not s.calibrated:
            self.banner.show_message(
                "Personal calibration is required before blinks can be classified. "
                "<a href='#'>Calibrate now</a> (takes about 40 seconds).", "warn")
        elif running and s.calibration_drift:
            self.banner.show_message(
                "Your eye measurements differ a lot from your calibration (new seat position, glasses or lighting?). "
                "Results may be unreliable until you <a href='#'>recalibrate</a>.", "warn")
        elif time.monotonic() < self._reminder_until:
            self.banner.show_message(f"<b>{REMINDER_TITLE}</b> {REMINDER_TEXT}", "info")
        else:
            self.banner.hide()
