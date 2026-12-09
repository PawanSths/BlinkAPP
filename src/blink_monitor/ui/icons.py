"""Programmatically drawn icons (no binary assets needed at runtime)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from . import theme


def eye_pixmap(size: int = 64, color: str = theme.ACCENT, dot: str | None = None, closed: bool = False) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size
    # rounded square background
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
    pen = QPen(QColor("white"), max(1.5, s * 0.07))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    left, right, cy = s * 0.18, s * 0.82, s * 0.5
    path = QPainterPath(QPointF(left, cy))
    if closed:
        path.quadTo(QPointF(s * 0.5, s * 0.72), QPointF(right, cy))
        p.drawPath(path)
    else:
        path.quadTo(QPointF(s * 0.5, s * 0.18), QPointF(right, cy))
        path.quadTo(QPointF(s * 0.5, s * 0.82), QPointF(left, cy))
        p.drawPath(path)
        p.setBrush(QColor("white"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(s * 0.5, cy), s * 0.11, s * 0.11)
    if dot:
        p.setPen(QPen(QColor("white"), max(1.0, s * 0.04)))
        p.setBrush(QColor(dot))
        r = s * 0.17
        p.drawEllipse(QPointF(s - r - 1, s - r - 1), r, r)
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(eye_pixmap(sz))
    return icon


def tray_icon(state: str) -> QIcon:
    """Tray icon reflecting monitoring state; a red dot means the camera is on."""
    icon = QIcon()
    for sz in (16, 20, 24, 32):
        if state == "running":
            pm = eye_pixmap(sz, theme.ACCENT, dot=theme.CAMERA_ON)
        elif state == "starting":
            pm = eye_pixmap(sz, theme.ACCENT, dot=theme.WARN)
        elif state == "error":
            pm = eye_pixmap(sz, "#6B7280", dot=theme.DANGER)
        else:
            pm = eye_pixmap(sz, "#8A94A6", closed=True)
        icon.addPixmap(pm)
    return icon


def write_check_image(path) -> str:
    """Render a white tick used by the checkbox stylesheet; returns the file path."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("white"), 4.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    path_ = QPainterPath(QPointF(7, 17))
    path_.lineTo(QPointF(13.5, 23))
    path_.lineTo(QPointF(25, 9.5))
    p.drawPath(path_)
    p.end()
    pm.save(str(path), "PNG")
    return str(path)
