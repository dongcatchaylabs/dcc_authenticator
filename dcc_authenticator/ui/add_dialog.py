"""Add-key dialog: unified Smart Import surface.

Single surface with: auto-parsing masked input (otpauth URI / migration /
Base32), key-file import, drag-and-drop QR images, Ctrl+V screenshot paste,
and quick actions for screen capture / file browse / camera.

Once a single key is read, the dialog accepts immediately and the caller
opens EntryEditDialog for review. Migration (Google export) shows a
checkbox list for selective bulk import."""
import re
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QWidget, QLabel, QLineEdit,
    QPushButton, QFileDialog, QMessageBox, QListWidget, QListWidgetItem,
    QStackedWidget, QApplication, QFrame, QFormLayout, QSpinBox, QComboBox,
    QToolButton,
)
from PySide6.QtCore import Qt, QTimer, Signal, QEvent, QSize
from PySide6.QtGui import QImage, QDragEnterEvent, QDropEvent, QDragLeaveEvent, QCursor, QAction

from ..core import parser
from ..core.log import log
from .theme import tokens, apply_window_theme
from .icons import (
    icon_close, icon_eye_off, icon_qr, icon_lock,
)


class _DropZone(QFrame):
    file_dropped = Signal(str)
    image_dropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropzone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(145)
        self._set_drag_active(False)

    def _set_drag_active(self, active: bool):
        t = tokens()
        border_col = t["accent"] if active else t["border"]
        bg = t["bg_surface_hover"] if active else t["bg_surface"]
        self.setStyleSheet(
            f"QFrame#dropzone {{ border:1.5px dashed {border_col};"
            f" border-radius:10px; background:{bg}; }}")

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            self._set_drag_active(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e: QDragLeaveEvent):
        self._set_drag_active(False)
        super().dragLeaveEvent(e)

    def dropEvent(self, e: QDropEvent):
        self._set_drag_active(False)
        md = e.mimeData()
        for url in md.urls():
            path = url.toLocalFile()
            if not path:
                continue
            if path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp")):
                self.image_dropped.emit(path)
                return
            self.file_dropped.emit(path)
            return


class AddEntryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add new key")
        self.setMinimumWidth(520)
        self.resize(520, 360)
        self.setAcceptDrops(True)
        apply_window_theme(self)

        self.result_data = None   # dict for single entry, list[dict] for migration
        self._migration = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(400)
        self._debounce.timeout.connect(self._auto_parse)

        t = tokens()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        # ---- header row ----
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 2)
        lbl_hdr = QLabel("Add new key")
        lbl_hdr.setStyleSheet(
            f"font-size:18px; font-weight:700; color:{t['text_primary']};")
        hdr.addWidget(lbl_hdr)
        hdr.addStretch()
        btn_close = QToolButton(self)
        btn_close.setIcon(icon_close(t["text_secondary"], 16))
        btn_close.setFixedSize(28, 28)
        btn_close.setToolTip("Close (Esc)")
        btn_close.clicked.connect(self.reject)
        hdr.addWidget(btn_close)
        root.addLayout(hdr)

        # ---- input label row ----
        lbl_row = QHBoxLayout()
        lbl_row.setContentsMargins(0, 0, 0, 0)
        lbl_inp = QLabel("Paste otpauth:// URI or Base32 key")
        lbl_inp.setStyleSheet(f"font-size:13px; color:{t['text_primary']};")
        lbl_row.addWidget(lbl_inp)
        lbl_row.addStretch()
        lbl_fmt = QPushButton("Import .txt / .uri / .key")
        lbl_fmt.setFlat(True)
        lbl_fmt.setStyleSheet(
            f"border:none; background:transparent; padding:0px; min-height:0px;"
            f" color:{t['text_note']}; font-size:12px;")
        lbl_fmt.clicked.connect(self._pick_key_file)
        lbl_row.addWidget(lbl_fmt)
        root.addLayout(lbl_row)

        # ---- primary input row ----
        row = QHBoxLayout()
        row.setSpacing(8)
        self.paste_edit = QLineEdit()
        self.paste_edit.setEchoMode(QLineEdit.Password)  # never display secrets
        self.paste_edit.setFixedHeight(38)
        self.paste_edit.setPlaceholderText("••••••••••••••••")
        eye_act = QAction(icon_eye_off(t["text_secondary"], 18), "", self.paste_edit)
        eye_act.setToolTip("Secret input is always masked")
        self.paste_edit.addAction(eye_act, QLineEdit.TrailingPosition)
        self.paste_edit.installEventFilter(self)
        self.paste_edit.textChanged.connect(lambda *_: self._debounce.start())
        self.paste_edit.returnPressed.connect(lambda: self._auto_parse_now(explicit=True))
        row.addWidget(self.paste_edit, 1)

        b_file = QPushButton("Import key file...")
        b_file.setFixedHeight(38)
        b_file.setToolTip("Load a .txt/.uri/.key file containing a key")
        b_file.clicked.connect(self._pick_key_file)
        row.addWidget(b_file)
        root.addLayout(row)

        # ---- stacked: import surface / camera ----
        self.stack = QStackedWidget()

        # page 0: drop zone + quick actions
        page0 = QWidget()
        p0 = QVBoxLayout(page0)
        p0.setContentsMargins(0, 2, 0, 2)
        self.dropzone = _DropZone()
        dz = QVBoxLayout(self.dropzone)
        dz.setContentsMargins(16, 18, 16, 18)
        dz.setSpacing(12)
        dz.addStretch(1)

        lbl_qr = QLabel()
        lbl_qr.setAlignment(Qt.AlignCenter)
        lbl_qr.setPixmap(icon_qr(t["text_secondary"], 44))
        dz.addWidget(lbl_qr)

        lbl_dz = QLabel("Drop QR image or press Ctrl+V to paste")
        lbl_dz.setAlignment(Qt.AlignCenter)
        lbl_dz.setStyleSheet(f"color:{t['text_primary']}; font-size:13.5px;")
        dz.addWidget(lbl_dz)

        acts = QHBoxLayout()
        acts.setSpacing(10)
        acts.addStretch()
        for text, tip, slot in (
            ("Capture Screen", "Select a screen region containing the QR", self._capture_screen),
            ("Browse File", "Choose a QR image file", self._browse_image),
            ("Use Camera", "Scan with the webcam", lambda: self.stack.setCurrentIndex(1)),
        ):
            b = QPushButton(text)
            b.setFixedHeight(34)
            b.setStyleSheet(
                f"QPushButton {{ background:{t['bg_window']}; border:1px solid {t['border']};"
                f" border-radius:7px; padding:0px 14px; font-size:12.5px; }}"
                f"QPushButton:hover {{ background:{t['bg_surface_hover']};"
                f" border-color:{t['text_secondary']}; }}")
            b.setToolTip(tip)
            b.clicked.connect(slot)
            acts.addWidget(b)
        acts.addStretch()
        dz.addLayout(acts)
        dz.addStretch(1)

        self.dropzone.file_dropped.connect(self._on_file_dropped)
        self.dropzone.image_dropped.connect(self._on_image_file)
        p0.addWidget(self.dropzone)
        self.stack.addWidget(page0)

        # page 1: camera
        page1 = QWidget()
        p1 = QVBoxLayout(page1)
        p1.setContentsMargins(0, 0, 0, 0)
        p1.setSpacing(8)
        row_cam = QHBoxLayout()
        b_back = QPushButton("← Back")
        b_back.clicked.connect(self._exit_camera)
        row_cam.addWidget(b_back)
        row_cam.addStretch()
        p1.addLayout(row_cam)
        from .camera import CameraScanner
        self.scanner = CameraScanner()
        self.scanner.scanned.connect(self._on_camera_scan)
        self.scanner.error.connect(lambda m: self._err(m))
        p1.addWidget(self.scanner)
        self.stack.addWidget(page1)
        self.finished.connect(lambda *_: self.scanner.stop())

        root.addWidget(self.stack, 1)

        # ---- migration checklist (hidden until needed) ----
        self.mig_box = QWidget()
        mb = QVBoxLayout(self.mig_box)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(6)
        mb.addWidget(QLabel("Accounts found — uncheck any you don't want:"))
        self.mig_list = QListWidget()
        self.mig_list.setMaximumHeight(160)
        self.mig_list.setStyleSheet(
            f"QListWidget {{ background:{t['bg_surface']}; border:1px solid {t['border']};"
            f" border-radius:8px; padding:4px; }}")
        mb.addWidget(self.mig_list)
        self.mig_box.hide()
        root.addWidget(self.mig_box)

        # ---- footer status + actions ----
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("error")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.hide()
        root.addWidget(self.lbl_status)

        row2 = QHBoxLayout()
        row2.setSpacing(12)
        row2.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.setFixedHeight(38)
        btn_cancel.setMinimumWidth(110)
        btn_cancel.setStyleSheet(
            f"QPushButton {{ background:transparent; border:none; color:{t['text_primary']};"
            f" border-radius:7px; padding:0px 16px; }}"
            f"QPushButton:hover {{ background:{t['bg_surface_hover']}; }}")
        btn_cancel.clicked.connect(self.reject)
        row2.addWidget(btn_cancel)

        self.btn_continue = QPushButton("Continue")
        self.btn_continue.setObjectName("primary")
        self.btn_continue.setFixedHeight(38)
        self.btn_continue.setMinimumWidth(190)
        self.btn_continue.clicked.connect(self._on_continue)
        row2.addWidget(self.btn_continue)
        root.addLayout(row2)

    def _exit_camera(self):
        self.scanner.stop()
        self.stack.setCurrentIndex(0)

    # ---------- event filter for Ctrl+V image paste inside paste_edit ----------
    def eventFilter(self, obj, event):
        if obj is self.paste_edit and event.type() == QEvent.KeyPress:
            if (event.modifiers() & Qt.ControlModifier) and event.key() == Qt.Key_V:
                cb = QApplication.clipboard()
                if not cb.image().isNull():
                    if self._try_clipboard_image():
                        return True
        return super().eventFilter(obj, event)

    # ---------- helpers ----------
    @staticmethod
    def _detect(text: str):
        """Return (kind, payload): ('migration', list) | ('single', dict) | (None, None)."""
        mig = parser.parse_migration(text)
        if mig:
            return "migration", mig
        d = parser.parse_any(text)
        if d:
            return "single", d
        return None, None

    # ---------- text auto-parse ----------
    _B32_RE = re.compile(r"^[A-Z2-7]+=*$", re.IGNORECASE)

    def _looks_like_key(self, text: str) -> bool:
        if not text:
            return False
        if "otpauth" in text.lower():
            return True
        compact = re.sub(r"[\s-]", "", text)
        return len(compact) >= 16 and bool(self._B32_RE.match(compact))

    def _auto_parse_now(self, explicit: bool = False):
        self._debounce.stop()
        self._auto_parse(explicit=explicit)

    def _auto_parse(self, explicit: bool = False):
        text = self.paste_edit.text().strip()
        if not text:
            if explicit:
                self._err("Paste a valid otpauth:// URI, Base32 secret, or drop a QR image.")
            return
        if not explicit and not self._looks_like_key(text):
            return
        kind, payload = self._detect(text)
        if kind == "migration":
            self._set_migration(payload)
        elif kind == "single":
            self._set_data(payload)
        elif explicit:
            self._err("Paste a valid otpauth:// URI, Base32 secret, or drop a QR image.")

    def _on_continue(self):
        if self._migration:
            self._save()
            return
        if self.stack.currentIndex() == 1 and not self.paste_edit.text().strip():
            self._err("Scan a QR code with the camera or go back to paste a key.")
            return
        self._auto_parse_now(explicit=True)

    # ---------- QR image handling ----------
    def _on_file_dropped(self, path: str):
        if path.lower().endswith((".txt", ".uri", ".key")):
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    self.paste_edit.setText(f.read().strip())
                self._auto_parse_now(explicit=True)
            except Exception as ex:
                self._err(f"Cannot read file: {ex}")
        else:
            self._on_image_file(path)

    def _on_image_file(self, path: str):
        try:
            text = parser.decode_qr_from_image(path)
        except Exception as ex:
            self._err(f"Image read error: {ex}")
            return
        self._handle_qr_text(text)

    def _handle_qr_text(self, text):
        if not text:
            self._err("No QR code found")
            return
        kind, payload = self._detect(text)
        if kind == "migration":
            self._set_migration(payload)
        elif kind == "single":
            self._set_data(payload)
        else:
            self._err(f"Not a TOTP code: {text[:80]}")

    def _pick_key_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import key file", "",
            "Key files (*.txt *.uri *.key);;All files (*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read().strip()
        except Exception as ex:
            self._err(f"Cannot read file: {ex}")
            return
        if not text:
            self._err("File is empty")
            return
        self.paste_edit.setText(text)
        self._auto_parse_now(explicit=True)

    def _browse_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select QR image", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self._on_image_file(path)

    def _capture_screen(self):
        from .screenshot import RegionSelector
        log("capture: opening region selector, hiding dialog")
        self._selector = RegionSelector()
        self._selector.captured.connect(self._on_capture)
        self._selector.cancelled.connect(self._on_capture_cancelled)
        self.hide()
        self._selector.grab_all()

    def _on_capture_cancelled(self):
        log("capture: cancelled -> reshown dialog")
        self.show()
        self.activateWindow()
        self._err("Capture cancelled.")

    def _on_capture(self, pil_img):
        self.show()
        self.activateWindow()
        try:
            text = parser.decode_qr_from_pil(pil_img)
        except Exception as ex:
            self._err(f"Image processing error: {ex}")
            return
        self._handle_qr_text(text)

    def _on_camera_scan(self, text: str):
        kind, payload = self._detect(text)
        if kind == "migration":
            self._set_migration(payload)
            return
        if kind != "single":
            self._err(f"Not a TOTP code: {text[:80]}")
            return
        self._set_data(payload)

    # ---------- clipboard image paste (Ctrl+V) ----------
    def _try_clipboard_image(self) -> bool:
        img = QApplication.clipboard().image()
        if img.isNull():
            return False
        from io import BytesIO
        buf = BytesIO()
        img.save(buf, "PNG")
        try:
            text = parser.decode_qr_from_bytes(buf.getvalue())
        except Exception:
            text = None
        if text:
            self._handle_qr_text(text)
            return True
        if not QApplication.clipboard().text().strip():
            self._err("No QR code found in clipboard image")
            return True
        return False

    def keyPressEvent(self, e):
        if e.modifiers() == Qt.ControlModifier and e.key() == Qt.Key_V:
            if self._try_clipboard_image():
                return
        super().keyPressEvent(e)

    # ---------- dialog-level drag & drop (files anywhere) ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        if md.hasImage():
            img = md.imageData()
            if isinstance(img, QImage) and not img.isNull():
                from io import BytesIO
                buf = BytesIO()
                img.save(buf, "PNG")
                try:
                    text = parser.decode_qr_from_bytes(buf.getvalue())
                    self._handle_qr_text(text)
                    return
                except Exception:
                    pass
        for url in md.urls():
            path = url.toLocalFile()
            if path:
                self._on_file_dropped(path)
                return

    # ---------- results ----------
    def _set_migration(self, items: list):
        self._migration = items
        self.mig_list.clear()
        for it in items:
            name = it.get("issuer") or it.get("label") or "?"
            li = QListWidgetItem(f"{name}  ({it.get('label','')})")
            li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
            li.setCheckState(Qt.Checked)
            li.setData(Qt.UserRole, it)
            self.mig_list.addItem(li)
        self.mig_box.show()
        n = self.mig_list.count()
        self.lbl_status.setText(f"Read {n} account(s) from Google export — "
                                "uncheck any you don't want, then Import.")
        self.lbl_status.setObjectName("ok")
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)
        self.lbl_status.show()
        self.btn_continue.setText(f"Import {n} Keys")
        self.adjustSize()

    def _set_data(self, d: dict):
        # hand off to the edit popup immediately
        self.result_data = d
        self.accept()

    def _err(self, msg: str):
        self.lbl_status.setText(msg)
        self.lbl_status.setObjectName("error")
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)
        self.lbl_status.show()

    def _save(self):
        if self._migration:
            selected = []
            for i in range(self.mig_list.count()):
                li = self.mig_list.item(i)
                if li.checkState() == Qt.Checked:
                    selected.append(li.data(Qt.UserRole))
            if not selected:
                self._err("Select at least one account to import.")
                return
            self.result_data = selected
            self.accept()


class EntryEditDialog(QDialog):
    """Review/edit dialog for one TOTP entry — opened after a key is scanned
    (data=parsed dict) or when editing an existing entry (entry=vault dict)."""

    def __init__(self, parent=None, data: dict | None = None, entry: dict | None = None,
                 on_delete=None, verify=None):
        super().__init__(parent)
        src = entry or data or {}
        self._on_delete = on_delete
        self._verify = verify          # callable(message, on_success, on_failure)
        self._busy = False
        self.setWindowTitle("Edit key" if entry else "Review key")
        self.setMinimumWidth(440)
        apply_window_theme(self)
        self.result_data = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)
        t = tokens()

        # secret — never displayed, not even to the owner
        self._secret = src.get("secret", "")
        sec_card = QFrame()
        sec_card.setStyleSheet(
            f"QFrame {{ background:{t['bg_surface']}; border:1px solid {t['border']};"
            f" border-radius:8px; }}")
        row_sec = QHBoxLayout(sec_card)
        row_sec.setContentsMargins(12, 8, 12, 8)
        row_sec.setSpacing(8)
        ico_lock = QLabel()
        ico_lock.setStyleSheet("border:none;")
        ico_lock.setPixmap(icon_lock(t["text_secondary"], 15).pixmap(15, 15))
        row_sec.addWidget(ico_lock)
        lbl_sec = QLabel("Secret:")
        lbl_sec.setStyleSheet("border:none; font-weight:600;")
        row_sec.addWidget(lbl_sec)
        masked = QLabel("••••••••")
        masked.setStyleSheet(
            f"border:none; color:{t['text_secondary']}; letter-spacing:3px;")
        masked.setToolTip("Secrets cannot be viewed after import")
        row_sec.addWidget(masked)
        row_sec.addStretch()
        sec_card.setToolTip("Secrets cannot be viewed after import")
        lay.addWidget(sec_card)

        self.f_label = QLineEdit(src.get("label", ""))
        self.f_issuer = QLineEdit(src.get("issuer", ""))
        self.f_note = QLineEdit(src.get("note", ""))

        for caption, widget, ph in (
            ("Account Name", self.f_label, "e.g. name@example.com"),
            ("Issuer", self.f_issuer, "e.g. Google, GitHub"),
            ("Note (optional)", self.f_note, "Optional label or environment note"),
        ):
            grp = QVBoxLayout()
            grp.setSpacing(4)
            lbl = QLabel(caption)
            lbl.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
            widget.setPlaceholderText(ph)
            widget.setFixedHeight(36)
            grp.addWidget(lbl)
            grp.addWidget(widget)
            lay.addLayout(grp)

        # collapsible advanced TOTP settings
        self.adv_btn = QPushButton("Advanced TOTP settings ▸")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setStyleSheet(
            f"text-align:left; border:none; background:transparent;"
            f" padding:4px 0px; color:{t['text_secondary']}; font-size:12.5px;")
        self.adv_btn.toggled.connect(self._toggle_adv)
        lay.addWidget(self.adv_btn)

        self.adv_box = QWidget()
        af = QFormLayout(self.adv_box)
        af.setContentsMargins(0, 4, 0, 0)
        af.setSpacing(8)
        self.f_digits = self._spin(6, 6, 8)
        self.f_digits.setValue(int(src.get("digits", 6)))
        self.f_period = self._spin(30, 10, 120)
        self.f_period.setValue(int(src.get("period", 30)))
        self.f_algo = QComboBox()
        self.f_algo.addItems(["SHA1", "SHA256", "SHA512"])
        self.f_algo.setCurrentText(src.get("algo", "SHA1"))
        af.addRow("Digits:", self.f_digits)
        af.addRow("Period (sec):", self.f_period)
        af.addRow("Algorithm:", self.f_algo)
        self.adv_box.hide()
        lay.addWidget(self.adv_box)

        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("error")
        self.lbl_status.hide()
        lay.addWidget(self.lbl_status)

        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setFixedHeight(1)
        div.setStyleSheet(f"background:{t['border']}; border:none;")
        lay.addWidget(div)

        row = QHBoxLayout()
        row.setSpacing(10)
        if entry and on_delete:
            b_del = QPushButton("Delete")
            b_del.setObjectName("danger")
            b_del.setFixedHeight(36)
            b_del.clicked.connect(self._on_delete_clicked)
            row.addWidget(b_del)
        row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.setFixedHeight(36)
        btn_cancel.clicked.connect(self.reject)
        row.addWidget(btn_cancel)
        btn_ok = QPushButton("Save")
        btn_ok.setObjectName("primary")
        btn_ok.setFixedHeight(36)
        btn_ok.setMinimumWidth(96)
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self._save)
        row.addWidget(btn_ok)
        lay.addLayout(row)

    @staticmethod
    def _spin(default, lo, hi):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(default)
        return s

    def _toggle_adv(self, on):
        self.adv_box.setVisible(on)
        self.adv_btn.setText("Advanced TOTP settings ▾" if on
                             else "Advanced TOTP settings ▸")
        self.adjustSize()

    def _on_delete_clicked(self):
        r = QMessageBox.question(
            self, "Delete key",
            "Delete this key? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        if self._verify:
            self._guarded("Delete this key", self._do_delete)
        else:
            self._do_delete()

    def _do_delete(self):
        if self._on_delete:
            self._on_delete()
        self.reject()

    def _guarded(self, message: str, action):
        """Run action only after Hello/PIN verification succeeds."""
        if self._busy:
            return
        self._busy = True
        self.setEnabled(False)
        def _reenable():
            self._busy = False
            self.setEnabled(True)
        def _done():
            _reenable()
            action()
        def _fail():
            _reenable()
        self._verify(message, _done, _fail)

    def _save(self):
        if self._verify:
            self._guarded("Save changes to key", self._do_save)
            return
        self._do_save()

    def _do_save(self):
        if not self._secret:
            self.lbl_status.setText("Missing secret — cancel and scan again.")
            self.lbl_status.show()
            return
        self.result_data = {
            "secret": self._secret,
            "label": self.f_label.text().strip() or "Account",
            "issuer": self.f_issuer.text().strip(),
            "note": self.f_note.text().strip(),
            "digits": self.f_digits.value(),
            "period": self.f_period.value(),
            "algo": self.f_algo.currentText(),
        }
        self.accept()
