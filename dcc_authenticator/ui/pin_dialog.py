"""Always-on-top PIN OTP popup: live code + progress bar for typing
credentials into another application."""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QHBoxLayout, QPushButton, QProgressBar,
    QToolButton, QFrame, QWidget, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, Signal, QPoint
from PySide6.QtGui import QFont, QCursor, QIcon

from ..core import totp
from .theme import tokens, current_mode
from .icons import dcc_mark_pixmap, icon_pin, icon_close


def format_code(code: str) -> str:
    """Group digits in threes: '582914' -> '582 914' (anti-jitter, tabular)."""
    return " ".join(code[i:i + 3] for i in range(0, len(code), 3))


class _ClickableCode(QLabel):
    clicked = Signal()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
            e.accept()
            return
        super().mousePressEvent(e)


class PinDialog(QDialog):
    def __init__(self, entry: dict, parent=None):
        super().__init__(None)
        self._owner = parent
        self.entry = entry
        self._drag_offset: QPoint | None = None
        self._code = ""
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_btn)

        self.setWindowTitle("PIN OTP")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(340, 210)

        t = tokens()
        dark = current_mode() == "dark"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.card = QFrame(self)
        self.card.setObjectName("pin_card")
        self.card.setStyleSheet(
            f"QFrame#pin_card {{ background:{t['bg_window']};"
            f" border:1px solid {t['border']}; border-radius:10px; }}")
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(0, 0, 0, 14)
        lay.setSpacing(0)

        # ---- header (36px height, 1px bottom border) ----
        hdr_w = QWidget(self.card)
        hdr_w.setFixedHeight(36)
        hdr_w.setStyleSheet(
            f"border-bottom:1px solid {t['border']}; background:transparent;")
        hdr = QHBoxLayout(hdr_w)
        hdr.setContentsMargins(12, 0, 8, 0)
        hdr.setSpacing(7)

        ico_lbl = QLabel()
        ico_lbl.setFixedSize(18, 18)
        ico_lbl.setStyleSheet("border:none;")
        ico_lbl.setPixmap(dcc_mark_pixmap(18, with_wordmark=False, dark_mode=dark))
        hdr.addWidget(ico_lbl)

        issuer = (entry.get("issuer") or "").strip()
        label = (entry.get("label") or "").strip()
        if issuer and label:
            head = f"{issuer} · {label}"
        elif label or issuer:
            head = label or issuer
        else:
            head = "dcc OTP"
        self._head_text = head
        self.lbl_title = QLabel(head)
        self.lbl_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_title.setStyleSheet(
            f"border:none; font-size:12.5px; font-weight:600; color:{t['text_primary']};")
        self.lbl_title.setToolTip(head)
        hdr.addWidget(self.lbl_title, 1)
        hdr.addSpacing(4)

        self.lbl_top = QLabel("Always-on-top")
        self.lbl_top.setStyleSheet(
            f"border:none; color:{t['text_secondary']}; font-size:11.5px;")
        hdr.addWidget(self.lbl_top)

        pin_ico = QLabel()
        pin_ico.setStyleSheet("border:none;")
        pin_ico.setPixmap(icon_pin(t["text_secondary"], 14).pixmap(14, 14))
        hdr.addWidget(pin_ico)

        btn_x = QToolButton(hdr_w)
        btn_x.setIcon(icon_close(t["text_secondary"], 14))
        btn_x.setFixedSize(24, 24)
        btn_x.setStyleSheet("border:none;")
        btn_x.setToolTip("Close (Esc)")
        btn_x.clicked.connect(self.accept)
        hdr.addWidget(btn_x)
        lay.addWidget(hdr_w)

        # ---- body ----
        body = QVBoxLayout()
        body.setContentsMargins(16, 10, 16, 0)
        body.setSpacing(10)

        note = (entry.get("note") or "").strip()
        if note:
            self.lbl_note = QLabel(note)
            self.lbl_note.setAlignment(Qt.AlignCenter)
            self.lbl_note.setStyleSheet(
                f"color:{t['text_note']}; font-size:11px;")
            body.addWidget(self.lbl_note)

        # ---- big code (click to copy) ----
        self.lbl_code = _ClickableCode("------")
        self.lbl_code.clicked.connect(self._copy)
        self.lbl_code.setAlignment(Qt.AlignCenter)
        f = QFont("Cascadia Mono")
        if not f.exactMatch():
            f = QFont("Consolas")
        f.setPixelSize(34)
        f.setBold(True)
        f.setFixedPitch(True)
        self.lbl_code.setFont(f)
        self.lbl_code.setToolTip("Click to copy")
        body.addWidget(self.lbl_code, 1)

        # ---- 3px full-width horizontal gradient progress bar ----
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(3)
        body.addWidget(self.bar)

        # ---- full-width symmetrical Copy button ----
        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setFixedHeight(36)
        self.btn_copy.clicked.connect(self._copy)
        body.addWidget(self.btn_copy)

        lay.addLayout(body, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._refresh)
        self.finished.connect(self._timer.stop)
        self._refresh()
        self._timer.start()
        QTimer.singleShot(0, self._elide_title)
        self._assert_topmost()

    def _elide_title(self):
        w = self.lbl_title.width()
        if w <= 0:
            w = 140
        self.lbl_title.setText(
            self.lbl_title.fontMetrics().elidedText(self._head_text, Qt.ElideRight, w))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._elide_title)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide_title()

    # ---------- frameless drag ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            w = self.childAt(e.position().toPoint())
            if not isinstance(w, (QPushButton, QToolButton, _ClickableCode)):
                self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and (e.buttons() & Qt.LeftButton):
            self.move(e.globalPosition().toPoint() - self._drag_offset)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag_offset = None
        super().mouseReleaseEvent(e)

    # ---------- win32 topmost ----------
    def _assert_topmost(self):
        try:
            import ctypes
            ctypes.windll.user32.SetWindowPos(
                ctypes.c_void_p(int(self.winId())),
                ctypes.c_void_p(0xFFFFFFFFFFFFFFFF),
                0, 0, 0, 0,
                0x0001 | 0x0002 | 0x0010)  # NOSIZE|NOMOVE|NOACTIVATE
        except Exception:
            pass

    def clear_topmost(self):
        """Drop always-on-top so the Windows Hello prompt can appear above."""
        try:
            import ctypes
            ctypes.windll.user32.SetWindowPos(
                ctypes.c_void_p(int(self.winId())),
                ctypes.c_void_p(0xFFFFFFFFFFFFFFFE),
                0, 0, 0, 0,
                0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass

    # ---------- refresh ----------
    def _refresh(self):
        try:
            code = totp.current_code(self.entry)
            rem = totp.seconds_remaining(self.entry)
            period = int(self.entry.get("period", 30))
        except Exception:
            code, rem, period = "ERROR", 0, 30
        self._code = code
        t = tokens()
        self.lbl_code.setText(format_code(code) if code != "ERROR" else code)
        self.lbl_code.setToolTip(f"Click to copy ({rem}s remaining)")
        self.lbl_top.setToolTip(f"Always-on-top · {rem}s remaining")
        self.bar.setToolTip(f"{rem}s remaining")
        self.btn_copy.setToolTip(f"Copy code ({rem}s remaining)")

        frac = rem / period if period else 0.0
        if rem > 10:
            code_col = t["text_primary"]
            chunk_css = (
                f"qlineargradient(x1:0, y1:0, x2:1, y2:0,"
                f" stop:0 {t['timer_safe']}, stop:0.65 #84CC16, stop:1 {t['timer_warn']})"
            )
        elif rem >= 5:
            code_col = t["timer_warn"]
            chunk_css = (
                f"qlineargradient(x1:0, y1:0, x2:1, y2:0,"
                f" stop:0 {t['timer_warn']}, stop:1 {t['timer_urgent']})"
            )
        else:
            code_col = t["timer_urgent"]
            chunk_css = t["timer_urgent"]
        self.lbl_code.setStyleSheet(f"color:{code_col}; letter-spacing:2px;")

        self.bar.setValue(int(frac * 1000))
        self.bar.setStyleSheet(
            f"QProgressBar {{ background:{t['border']}; border:none; border-radius:1.5px; max-height:3px; }}"
            f"QProgressBar::chunk {{ background:{chunk_css}; border-radius:1.5px; }}")

    def flash_copied(self):
        t = tokens()
        self.btn_copy.setText("Copied ✓")
        self.btn_copy.setStyleSheet(
            f"color:{t['timer_safe']}; font-weight:600; border-color:{t['timer_safe']};")
        self._copy_reset_timer.start(1500)

    def _reset_copy_btn(self):
        self.btn_copy.setIcon(QIcon())
        self.btn_copy.setText("Copy")
        self.btn_copy.setStyleSheet("")

    def _copy(self):
        # route through the main window so Hello/PIN auth is enforced
        win = self._owner
        if hasattr(win, "request_copy"):
            win.request_copy(
                self.entry, on_done=lambda ok: ok and self.flash_copied())
            return
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(getattr(self, "_code", ""))
            self.flash_copied()
        except Exception:
            pass

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
            self.accept()
        else:
            super().keyPressEvent(e)
