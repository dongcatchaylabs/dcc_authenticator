"""Circular countdown widget for TOTP period remaining."""
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QConicalGradient, QBrush

from .theme import tokens


def countdown_color(f: float, rem: int | None = None) -> QColor:
    """Return Spec §3.1 countdown token color for remaining time."""
    t = tokens()
    if rem is not None:
        if rem > 10:
            return QColor(t["timer_safe"])
        if rem >= 5:
            return QColor(t["timer_warn"])
        return QColor(t["timer_urgent"])
    f = max(0.0, min(1.0, f))
    if f > (1.0 / 3.0):
        return QColor(t["timer_safe"])
    if f >= (1.0 / 6.0):
        return QColor(t["timer_warn"])
    return QColor(t["timer_urgent"])


class RingWidget(QWidget):
    def __init__(self, radius: int = 13, parent=None):
        super().__init__(parent)
        self.radius = radius
        self._frac = 1.0
        self._rem = 30
        size = radius * 2 + 6
        self.setFixedSize(size, size)

    def set_fraction(self, f: float):
        self._frac = max(0.0, min(1.0, f))
        self.update()

    def set_remaining(self, rem: int):
        self._rem = int(rem)
        self.setToolTip(f"{self._rem}s remaining")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        t = tokens()
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = float(self.radius)
        rect = QRectF(cx - r, cy - r, r * 2.0, r * 2.0)

        pen_bg = QPen(QColor(t["border"]), 3.0, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen_bg)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect)

        if self._frac > 0.0:
            if self._rem > 10:
                grad = QConicalGradient(QPointF(cx, cy), 90.0)
                tail = max(0.02, 1.0 - self._frac)
                mid = min(0.98, tail + self._frac * 0.45)
                grad.setColorAt(0.0, QColor(t["timer_safe"]))
                grad.setColorAt(tail, QColor("#EAB308"))
                grad.setColorAt(mid, QColor("#84CC16"))
                grad.setColorAt(1.0, QColor(t["timer_safe"]))
                brush = QBrush(grad)
            elif self._rem >= 5:
                grad = QConicalGradient(QPointF(cx, cy), 90.0)
                tail = max(0.02, 1.0 - self._frac)
                grad.setColorAt(0.0, QColor(t["timer_warn"]))
                grad.setColorAt(tail, QColor(t["timer_urgent"]))
                grad.setColorAt(1.0, QColor(t["timer_warn"]))
                brush = QBrush(grad)
            else:
                brush = QBrush(QColor(t["timer_urgent"]))

            pen = QPen(brush, 3.0, Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            span = int(round(-self._frac * 360 * 16))
            p.drawArc(rect, 90 * 16, span)
        p.end()
