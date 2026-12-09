"""Reusable dashboard widgets."""

from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import theme


def card(parent: Optional[QWidget] = None) -> QFrame:
    f = QFrame(parent)
    f.setObjectName("Card")
    return f


def muted(text: str = "") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("Muted")
    lbl.setWordWrap(True)
    return lbl


def fmt_rate(v: Optional[float]) -> str:
    return "—" if v is None else f"{v:.1f}"


def fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"


class StatCard(QFrame):
    def __init__(self, title: str, accent: str = theme.TEXT, hint: str = ""):
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(0)
        self.title = muted(title)
        self.value = QLabel("—")
        # Font size via stylesheet: the global QWidget rule would override setFont().
        self.value.setStyleSheet(f"color: {accent}; font-size: 20pt; font-weight: 600;")
        self.value.setFixedHeight(40)
        self.title.setWordWrap(False)
        self.hint = muted(hint)
        self.hint.setWordWrap(False)
        self.hint.setStyleSheet("font-size: 8.5pt;")
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.hint)
        self.setFixedHeight(100)

    def set(self, value: str, hint: Optional[str] = None) -> None:
        self.value.setText(value)
        if hint is not None:
            self.hint.setText(hint)


class StatusItem(QWidget):
    """Small coloured dot + "caption value" used in the camera status strip."""

    def __init__(self, label: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        self.caption = label
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.dot)
        lay.addWidget(self.text)
        self.set("—", theme.UNCERTAIN)

    def set(self, text: str, color: str) -> None:
        self.text.setText(f"<span style='color:{theme.MUTED}'>{self.caption}</span>&nbsp; <b>{text}</b>")
        self.dot.setStyleSheet(f"background: {color}; border-radius: 4px;")


class Banner(QFrame):
    STYLES = {
        "info": (theme.ACCENT_SOFT, theme.ACCENT),
        "warn": ("#FEF3E2", theme.WARN),
        "error": ("#FDECEA", theme.DANGER),
    }

    def __init__(self):
        super().__init__()
        self.setObjectName("Banner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.label, 1)
        self.hide()

    def show_message(self, text: str, kind: str = "info") -> None:
        bg, fg = self.STYLES.get(kind, self.STYLES["info"])
        self.setStyleSheet(f"QFrame#Banner {{ background: {bg}; border: 1px solid {fg}33; }}")
        self.label.setStyleSheet(f"color: {fg};")
        self.label.setText(text)
        self.show()


class BarChart(QWidget):
    """Grouped bars of complete vs incomplete blinks per minute.

    ``None`` values mean "not enough tracked time" and are drawn as an empty slot with a small
    grey tick — missing data is never filled in.
    """

    def __init__(self, title: str = "", min_height: int = 200):
        super().__init__()
        self.title = title
        self.data: list[tuple[str, Optional[float], Optional[float]]] = []
        self.setMinimumHeight(min_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, data: Sequence[tuple[str, Optional[float], Optional[float]]]) -> None:
        self.data = list(data)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 36, 10, 30, 26
        plot = QRectF(left, top, max(10, w - left - right), max(10, h - top - bottom))

        # legend
        p.setFont(QFont(self.font().family(), 8))
        x = left
        for label, color in (("Complete / min", theme.ACCENT), ("Incomplete / min", theme.INCOMPLETE),
                             ("No reliable data", theme.BORDER)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(x, 9, 10, 10), 2, 2)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x + 14, 4, 140, 20), Qt.AlignmentFlag.AlignVCenter, label)
            x += 24 + p.fontMetrics().horizontalAdvance(label)

        values = [v for _, c, i in self.data for v in (c, i) if v is not None]
        vmax = max([10.0] + values)
        step = 5 if vmax <= 30 else 10
        vmax = (int(vmax / step) + 1) * step

        grid = QPen(QColor(theme.BORDER))
        grid.setWidthF(1)
        for v in range(0, int(vmax) + 1, step):
            y = plot.bottom() - v / vmax * plot.height()
            p.setPen(grid)
            p.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(v))

        n = len(self.data)
        if n == 0:
            p.setPen(QColor(theme.MUTED))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, "No data yet")
            return
        slot = plot.width() / n
        bw = max(1.0, min(14.0, slot * 0.36))
        label_every = max(1, int(60 / max(slot, 1)))
        for idx, (label, c, i) in enumerate(self.data):
            x0 = plot.left() + idx * slot + slot / 2
            if c is None and i is None:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(theme.BORDER)))
                p.drawRoundedRect(QRectF(x0 - bw, plot.bottom() - 3, bw * 2, 3), 1, 1)
            else:
                for off, val, color in ((-bw, c, theme.ACCENT), (0.0, i, theme.INCOMPLETE)):
                    if val is None:
                        continue
                    bh = val / vmax * plot.height()
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(color))
                    p.drawRoundedRect(QRectF(x0 + off, plot.bottom() - bh, bw, max(bh, 1)), 2, 2)
            if idx % label_every == 0:
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(x0 - 30, plot.bottom() + 4, 60, 18), Qt.AlignmentFlag.AlignHCenter, label)


class SignalPlot(QWidget):
    """Scrolling plot of per-eye closure fractions (debug view)."""

    def __init__(self, horizon_s: float = 6.0):
        super().__init__()
        self.horizon_s = horizon_s
        self.points: list[tuple[float, Optional[float], Optional[float]]] = []
        self.complete_level = 0.8
        self.onset_level = 0.3
        self.setMinimumHeight(160)

    def add(self, t: float, left: Optional[float], right: Optional[float]) -> None:
        self.points.append((t, left, right))
        cutoff = t - self.horizon_s
        while self.points and self.points[0][0] < cutoff:
            self.points.pop(0)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        if not self.points:
            return
        w, h = self.width(), self.height()
        t_end = self.points[-1][0]

        def y(f: float) -> float:
            f = max(-0.2, min(1.3, f))
            return h - 10 - (f + 0.2) / 1.5 * (h - 20)

        for level, color, name in ((self.complete_level, theme.ACCENT, "complete"),
                                   (self.onset_level, theme.UNCERTAIN, "onset"), (0.0, theme.BORDER, "open")):
            pen = QPen(QColor(color))
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(0, int(y(level)), w, int(y(level)))
            p.drawText(4, int(y(level)) - 3, name)
        for idx, color in ((1, "#7C3AED"), (2, "#059669")):
            pen = QPen(QColor(color))
            pen.setWidthF(1.8)
            p.setPen(pen)
            prev = None
            for t, *vals in self.points:
                v = vals[idx - 1]
                x = w - (t_end - t) / self.horizon_s * w
                if v is None:
                    prev = None
                    continue
                if prev is not None:
                    p.drawLine(int(prev[0]), int(prev[1]), int(x), int(y(v)))
                prev = (x, y(v))
        p.setPen(QColor("#7C3AED"))
        p.drawText(w - 150, 14, "left eye")
        p.setPen(QColor("#059669"))
        p.drawText(w - 80, 14, "right eye")
