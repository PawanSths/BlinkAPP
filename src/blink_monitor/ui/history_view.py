"""Statistics & history: daily summary, per-minute chart for a chosen day, and session list."""

from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..stats.history import HistoryStore
from .widgets import BarChart, card, fmt_duration, fmt_rate, muted

REASON_TEXT = {
    "tracking_lost": "tracking lost",
    "frame_gap": "dropped frames",
    "head_movement": "head movement",
    "unilateral": "one eye only (e.g. wink)",
    "asynchronous": "eyes not in sync",
    "long_closure": "eyes closed > 1 s",
    "too_brief": "too brief to measure",
    "slow_closure": "slow lid lowering",
}


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    t.setShowGrid(False)
    t.setAlternatingRowColors(False)
    return t


def _item(text: str) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return it


class HistoryPage(QWidget):
    def __init__(self, history: HistoryStore):
        super().__init__()
        self.setObjectName("Page")
        self.history = history
        self._day = date.today()

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        head = QHBoxLayout()
        title = QLabel("Statistics & history")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        head.addStretch(1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        head.addWidget(refresh)
        root.addLayout(head)
        root.addWidget(muted(
            "Rates are per minute of time your eyes were actually tracked. Minutes with less than 20 s of "
            "tracking are shown as “no reliable data”. Uncertain events are never counted as blinks."
        ))

        chart_card = card()
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(16, 12, 16, 12)
        self.chart_title = QLabel()
        self.chart_title.setObjectName("SectionTitle")
        cl.addWidget(self.chart_title)
        self.chart = BarChart(min_height=180)
        cl.addWidget(self.chart, 1)
        self.reasons = muted("")
        cl.addWidget(self.reasons)
        root.addWidget(chart_card, 3)

        tables = QHBoxLayout()
        tables.setSpacing(14)
        dcard = card()
        dl = QVBoxLayout(dcard)
        dl.setContentsMargins(12, 12, 12, 12)
        t1 = QLabel("Daily summary")
        t1.setObjectName("SectionTitle")
        dl.addWidget(t1)
        dl.addWidget(muted("Select a day to show its timeline above."))
        self.days = _table(["Day", "Tracked", "Complete", "Incom-\nplete", "Complete\n/ min", "Incompl.\n/ min"])
        self.days.itemSelectionChanged.connect(self._day_selected)
        dl.addWidget(self.days)
        tables.addWidget(dcard, 1)
        scard = card()
        sl = QVBoxLayout(scard)
        sl.setContentsMargins(12, 12, 12, 12)
        t2 = QLabel("Sessions")
        t2.setObjectName("SectionTitle")
        sl.addWidget(t2)
        self.sessions = _table(["Started", "Tracked", "Complete", "Incom-\nplete", "Uncer-\ntain", "Complete\n/ min"])
        sl.addWidget(self.sessions)
        tables.addWidget(scard, 1)
        root.addLayout(tables, 3)

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def refresh(self) -> None:
        self.history.flush()
        days = self.history.daily(60)
        self.days.blockSignals(True)
        self.days.setRowCount(len(days))
        for r, d in enumerate(days):
            label = date.fromisoformat(d.day).strftime("%a %d %b")
            for c, text in enumerate([label, fmt_duration(d.tracked_s), str(d.complete), str(d.incomplete),
                                      fmt_rate(d.complete_per_min), fmt_rate(d.incomplete_per_min)]):
                it = _item(text)
                it.setData(Qt.ItemDataRole.UserRole, d.day)
                self.days.setItem(r, c, it)
        self.days.blockSignals(False)
        sessions = self.history.sessions(200)
        self.sessions.setRowCount(len(sessions))
        for r, s in enumerate(sessions):
            started = datetime.fromisoformat(s.started_at).strftime("%a %d %b %H:%M")
            for c, text in enumerate([started, fmt_duration(s.tracked_s), str(s.complete), str(s.incomplete),
                                      str(s.uncertain), fmt_rate(s.complete_per_min)]):
                self.sessions.setItem(r, c, _item(text))
        self._show_day(self._day)

    def _day_selected(self) -> None:
        rows = self.days.selectionModel().selectedRows()
        if rows:
            self._show_day(date.fromisoformat(self.days.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)))

    def _show_day(self, day: date) -> None:
        self._day = day
        minutes = self.history.minutes_for_day(day)
        self.chart_title.setText(f"Per-minute blink rates — {day.strftime('%A %d %B %Y')}")
        # Drop leading/trailing empty time; keep gaps inside as "no data".
        data = []
        for m in minutes:
            label = m.minute[11:]
            if m.tracked_s < 20:
                data.append((label, None, None))
            else:
                data.append((label, m.complete * 60 / m.tracked_s, m.incomplete * 60 / m.tracked_s))
        self.chart.set_data(data)
        reasons = self.history.uncertain_reasons(day)
        if reasons:
            parts = ", ".join(f"{REASON_TEXT.get(k, k)}: {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]))
            self.reasons.setText(f"Uncertain events not counted ({sum(reasons.values())}): {parts}")
        else:
            self.reasons.setText("No uncertain events recorded for this day.")
