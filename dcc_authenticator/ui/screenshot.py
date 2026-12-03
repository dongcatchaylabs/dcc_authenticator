"""Fullscreen overlay to select a screen region and capture it."""
from PySide6.QtWidgets import QWidget, QRubberBand, QApplication
from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QScreen


class RegionSelector(QWidget):
    captured = Signal(object)   # emits PIL.Image
    cancelled = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.CrossCursor)
        screen = QApplication.primaryScreen().geometry()
        self.setGeometry(screen)
        self._band = QRubberBand(QRubberBand.Rectangle, self)
        self._origin = None
        self._shot = None

    def grab_all(self):
        from PIL import ImageGrab
        self._shot = ImageGrab.grab(all_screens=True)
        self.show()
        self.activateWindow()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._origin = e.position().toPoint()
            self._band.setGeometry(QRect(self._origin, self._origin))
            self._band.show()

    def mouseMoveEvent(self, e):
        if self._origin is not None:
            self._band.setGeometry(QRect(self._origin, e.position().toPoint()).normalized())

    def mouseReleaseEvent(self, e):
        if self._origin is None:
            return
        rect = self._band.geometry().normalized()
        self._band.hide()
        self._origin = None
        self.hide()
        if rect.width() > 10 and rect.height() > 10:
            from PIL import ImageGrab
            shot = ImageGrab.grab(all_screens=True)
            # map widget coords to screenshot pixels (devicePixelRatio)
            dpr = self.devicePixelRatioF()
            box = (int(rect.x() * dpr), int(rect.y() * dpr),
                   int((rect.x() + rect.width()) * dpr),
                   int((rect.y() + rect.height()) * dpr))
            self.captured.emit(shot.crop(box))
        else:
            self.cancelled.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
            self.cancelled.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))
