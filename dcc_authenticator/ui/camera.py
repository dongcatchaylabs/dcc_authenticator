"""Live camera QR scanner widget (OpenCV + QTimer)."""
import cv2
import numpy as np
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QHBoxLayout
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap


class CameraScanner(QWidget):
    scanned = Signal(str)      # raw QR text
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cap = None
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._tick)
        self._detector = cv2.QRCodeDetector()
        self._running = False

        lay = QVBoxLayout(self)
        self.preview = QLabel("Camera is off")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(280)
        self.preview.setStyleSheet("background:#000; border:1px solid #444;")
        lay.addWidget(self.preview)

        row = QHBoxLayout()
        self.btn = QPushButton("▶ Start scanning")
        self.btn.clicked.connect(self.toggle)
        self.status = QLabel("")
        self.status.setStyleSheet("color:#9cdcfe;")
        row.addWidget(self.btn)
        row.addWidget(self.status, 1)
        lay.addLayout(row)

    # ---------- control ----------
    def toggle(self):
        if self._running:
            self.stop()
        else:
            self.start()

    def start(self):
        if self._running:
            return
        # CAP_DSHOW on Windows is more reliable for webcams
        self._cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self._cap.isOpened():
            self._cap = cv2.VideoCapture(0)
        if not self._cap.isOpened():
            self.error.emit("Cannot open camera — check your webcam or close other apps using it.")
            self._cap = None
            return
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self._running = True
        self.btn.setText("■ Stop")
        self.status.setText("Point the QR code at the camera…")
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self._running = False
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self.btn.setText("▶ Start scanning")
        self.preview.setText("Camera is off")
        self.status.setText("")

    def closeEvent(self, e):
        self.stop()
        super().closeEvent(e)

    # ---------- frame loop ----------
    def _tick(self):
        if self._cap is None:
            self.stop()
            return
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return
        frame = cv2.flip(frame, 1)  # mirror like a mirror

        # show preview (downscaled)
        h, w = frame.shape[:2]
        scale = min(1.0, 520 / w)
        disp = cv2.resize(frame, (int(w * scale), int(h * scale)))
        rgb = cv2.cvtColor(disp, cv2.COLOR_BGR2RGB)
        img = QImage(rgb.data, rgb.shape[1], rgb.shape[0],
                     rgb.strides[0], QImage.Format_RGB888)
        self.preview.setPixmap(QPixmap.fromImage(img))

        # detect QR — try full frame then multi
        data = self._detector.detectAndDecode(frame)[0]
        if not data:
            try:
                okm, decoded, _, _ = self._detector.detectAndDecodeMulti(frame)
                if okm:
                    data = next((d for d in decoded if d), "")
            except Exception:
                pass
        if data:
            self.status.setText("QR detected — processing…")
            self.scanned.emit(data)
            self.stop()
