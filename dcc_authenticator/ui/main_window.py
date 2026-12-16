"""Main window: lock screen + searchable entries dashboard + settings."""
import os
import sys
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QMessageBox, QInputDialog, QDialog,
    QSpinBox, QLineEdit, QTextEdit, QFileDialog, QApplication,
    QSizePolicy, QMenu, QToolButton, QTabWidget, QGraphicsDropShadowEffect,
)
from PySide6.QtCore import (
    Qt, Signal, QTimer, QPoint, QSize, QRectF, QEvent,
    QPropertyAnimation, QEasingCurve,
)
from PySide6.QtGui import (
    QFont, QCursor, QShortcut, QKeySequence, QPainter, QColor,
    QAction, QIcon,
)

from ..core.vault import Vault
from ..core import totp, hello
from ..core.log import log, log_exc
from ..core.meta import APP_NAME, APP_VERSION, AUTHOR
from ..core.system import (
    is_autostart_enabled, set_autostart, HOTKEY_PRESETS, hotkeys_supported,
)
from .add_dialog import AddEntryDialog, EntryEditDialog
from .pin_dialog import PinDialog, format_code
from .ring import RingWidget
from . import theme
from .theme import tokens, current_mode, apply_window_theme
from .icons import (
    dcc_mark_pixmap, issuer_badge_pixmap, icon_search, icon_settings,
    icon_info, icon_lock, icon_copy, icon_check, icon_pin, icon_more,
)

ROW_H = {"comfortable": 68, "compact": 56}


class SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("hint")
        self.setStyleSheet(
            f"color:{tokens()['text_secondary']}; font-size:11px;"
            " font-weight:600; letter-spacing:1px; padding:6px 4px 2px;")


class ToggleSwitch(QWidget):
    """Animated-style pill toggle switch matching mockups/ui_settings.png."""
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = bool(checked)
        self.setFixedSize(44, 24)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool):
        val = bool(val)
        if self._checked != val:
            self._checked = val
            self.update()
            self.toggled.emit(self._checked)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.setChecked(not self._checked)
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        t = tokens()
        track_col = QColor(t["accent"]) if self._checked else QColor(t["border"])
        thumb_col = QColor("#FFFFFF") if self._checked else QColor(t["text_secondary"])
        p.setPen(Qt.NoPen)
        p.setBrush(track_col)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 12.0, 12.0)
        d = 18.0
        y = (self.height() - d) / 2.0
        x = (self.width() - d - 3.0) if self._checked else 3.0
        p.setBrush(thumb_col)
        p.drawEllipse(QRectF(x, y, d, d))
        p.end()


class ChipGroup(QWidget):
    """Horizontal pill-chip selector for presets, themes, and density."""
    changed = Signal(int)

    def __init__(self, labels: list[str], current: int = 0, parent=None):
        super().__init__(parent)
        self._buttons: list[QPushButton] = []
        self._current = current
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for idx, text in enumerate(labels):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setFixedHeight(28)
            b.clicked.connect(lambda _=False, i=idx: self.setCurrentIndex(i))
            self._buttons.append(b)
            lay.addWidget(b)
        self.setFixedHeight(28)
        self._sync_styles()

    def currentIndex(self) -> int:
        return self._current

    def setCurrentIndex(self, idx: int, emit: bool = True):
        if idx < -1 or idx >= len(self._buttons):
            return
        changed = self._current != idx
        self._current = idx
        self._sync_styles()
        if emit and changed and idx >= 0:
            self.changed.emit(idx)

    def _sync_styles(self):
        t = tokens()
        for i, b in enumerate(self._buttons):
            active = i == self._current
            b.setChecked(active)
            if active:
                b.setStyleSheet(
                    f"QPushButton {{ background:{t['accent']}; color:{t['accent_fg']};"
                    f" border:1px solid {t['accent']}; border-radius:14px;"
                    f" padding:0px 12px; min-height:26px; max-height:26px;"
                    f" font-size:12px; font-weight:600; }}")
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background:{t['bg_window']}; color:{t['text_secondary']};"
                    f" border:1px solid {t['border']}; border-radius:14px;"
                    f" padding:0px 12px; min-height:26px; max-height:26px;"
                    f" font-size:12px; font-weight:500; }}"
                    f"QPushButton:hover {{ color:{t['text_primary']};"
                    f" border-color:{t['text_secondary']}; }}")


class SettingCard(QFrame):
    """Bordered surface card used inside Settings tabs."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("setting_card")
        t = tokens()
        self.setStyleSheet(
            f"QFrame#setting_card {{ background:{t['bg_surface']};"
            f" border:1px solid {t['border']}; border-radius:8px; }}")


class EntryRow(QFrame):
    """Single-line TOTP entry card: badge + identity | OTP + ring + actions."""
    copy_requested = Signal(str)
    pin_requested = Signal(str)
    edit_requested = Signal(str)
    toggle_pin_requested = Signal(str)
    move_requested = Signal(str, int)   # entry id, delta -1/+1
    delete_requested = Signal(str)
    selected = Signal(str)

    def __init__(self, entry: dict, parent=None):
        super().__init__(parent)
        self.entry = entry
        self._selected = False
        self._drag_start: QPoint | None = None
        self._dragging = False
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_btn)

        self.setFrameShape(QFrame.StyledPanel)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self._apply_style()
        self.setFixedHeight(ROW_H["comfortable"])

        t = tokens()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 10, 8)
        lay.setSpacing(12)

        # ---- 36x36 issuer badge ----
        issuer = (entry.get("issuer") or "").strip()
        label = (entry.get("label") or "Account").strip()
        note = (entry.get("note") or "").strip()

        self.badge = QLabel()
        self.badge.setFixedSize(36, 36)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setPixmap(issuer_badge_pixmap(issuer, label, 36))
        lay.addWidget(self.badge)

        # ---- left zone: identity (min-width: 0, elided) ----
        col = QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 0, 0, 0)

        if note:
            self._primary_text = f"{issuer} · {label}" if issuer else label
            self._secondary_text = note
            sec_color = t["text_note"]
            sec_size = 11.5
        elif issuer:
            self._primary_text = issuer
            self._secondary_text = label
            sec_color = t["text_secondary"]
            sec_size = 12.0
        else:
            self._primary_text = label
            self._secondary_text = ""
            sec_color = t["text_secondary"]
            sec_size = 12.0

        self.lbl_primary = QLabel(self._primary_text)
        self.lbl_primary.setStyleSheet(
            f"color:{t['text_primary']}; font-weight:600; font-size:14px;")
        self.lbl_primary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(self.lbl_primary)

        self.lbl_secondary = None
        if self._secondary_text:
            self.lbl_secondary = QLabel(self._secondary_text)
            self.lbl_secondary.setStyleSheet(
                f"color:{sec_color}; font-size:{sec_size}px;")
            self.lbl_secondary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            col.addWidget(self.lbl_secondary)

        lay.addLayout(col, 1)

        # ---- right zone: OTP + ring + actions on one horizontal line ----
        right = QHBoxLayout()
        right.setSpacing(6)
        right.setContentsMargins(0, 0, 0, 0)

        digits = int(entry.get("digits", 6))
        sample = "9" * digits
        grouped = (f"{sample[:3]} {sample[3:]}" if digits == 6
                   else f"{sample[:4]} {sample[4:]}")
        self.lbl_code = QLabel("------")
        f = QFont("Cascadia Mono")
        if not f.exactMatch():
            f = QFont("Consolas")
        f.setPixelSize(21)
        f.setBold(True)
        f.setFixedPitch(True)
        self.lbl_code.setFont(f)
        self.lbl_code.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_code.setFixedWidth(
            self.lbl_code.fontMetrics().horizontalAdvance(grouped) + 12)
        right.addWidget(self.lbl_code)
        right.addSpacing(6)

        self.ring = RingWidget(13)   # 32x32 arc
        right.addWidget(self.ring)
        right.addSpacing(6)

        eid = self.entry["id"]
        self.btn_copy = QToolButton(self)
        self.btn_copy.setObjectName("row_action")
        self.btn_copy.setIcon(icon_copy(t["text_secondary"], 17))
        self.btn_copy.setIconSize(QSize(17, 17))
        self.btn_copy.setFixedSize(28, 28)
        self.btn_copy.setToolTip("Copy OTP (Ctrl+C)")
        self.btn_copy.clicked.connect(lambda: self.copy_requested.emit(eid))
        right.addWidget(self.btn_copy)

        self.btn_pin = QToolButton(self)
        self.btn_pin.setObjectName("row_action")
        self.btn_pin.setIcon(icon_pin(t["text_secondary"], 17))
        self.btn_pin.setIconSize(QSize(17, 17))
        self.btn_pin.setFixedSize(28, 28)
        self.btn_pin.setToolTip("PIN account always on top (Enter)")
        self.btn_pin.clicked.connect(lambda: self.pin_requested.emit(eid))
        right.addWidget(self.btn_pin)

        self.btn_more = QToolButton(self)
        self.btn_more.setObjectName("row_action")
        self.btn_more.setIcon(icon_more(t["text_secondary"], 16))
        self.btn_more.setIconSize(QSize(16, 16))
        self.btn_more.setFixedSize(24, 28)
        self.btn_more.setToolTip("More actions")
        self.btn_more.setPopupMode(QToolButton.InstantPopup)

        self._menu = QMenu(self)
        self._menu.addAction("Edit…", lambda: self.edit_requested.emit(eid))
        self._menu.addAction(
            "Pin to top" if not entry.get("pinned") else "Unpin from top",
            lambda: self.toggle_pin_requested.emit(eid))
        self._menu.addAction("Move up (Alt+↑)", lambda: self.move_requested.emit(eid, -1))
        self._menu.addAction("Move down (Alt+↓)", lambda: self.move_requested.emit(eid, 1))
        self._menu.addSeparator()
        self._menu.addAction("Delete", lambda: self.delete_requested.emit(eid))
        self.btn_more.setMenu(self._menu)
        self.customContextMenuRequested.connect(
            lambda pos: self._menu.exec(self.mapToGlobal(pos)))
        right.addWidget(self.btn_more)

        lay.addLayout(right)

        self._last_code = None
        self.shortcut_badge = QLabel(self)
        self.shortcut_badge.setObjectName("shortcut_badge")
        self.shortcut_badge.setFixedSize(20, 20)
        self.shortcut_badge.setAlignment(Qt.AlignCenter)
        self.shortcut_badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.shortcut_badge.setStyleSheet(
            f"background:{t['accent']}; color:{t['accent_fg']};"
            f" border:1.5px solid {t['bg_surface']}; border-radius:10px;"
            " font-size:11px; font-weight:700;")
        self.shortcut_badge.hide()
        self._position_shortcut_badge()
        self.refresh()
        QTimer.singleShot(0, self._elide_labels)

    def _apply_style(self):
        t = tokens()
        if self._selected:
            self.setStyleSheet(
                f"EntryRow {{ background:{t['bg_surface_hover']};"
                f" border:1px solid {t['accent']}; border-radius:8px; }}")
        else:
            self.setStyleSheet(
                f"EntryRow {{ background:{t['bg_surface']};"
                f" border:1px solid {t['border']}; border-radius:8px; }}"
                f"EntryRow:hover {{ border-color:{t['text_secondary']};"
                f" background:{t['bg_surface_hover']}; }}")

    def set_selected(self, sel: bool):
        self._selected = sel
        self._apply_style()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide_labels()
        self._position_shortcut_badge()

    def _position_shortcut_badge(self):
        self.shortcut_badge.move(6, max(4, (self.height() - 36) // 2 - 6))

    def set_shortcut_index(self, num: int | None):
        if num is not None and 1 <= num <= 9:
            self.shortcut_badge.setText(str(num))
            self.shortcut_badge.show()
            self.shortcut_badge.raise_()
        else:
            self.shortcut_badge.hide()

    def _elide_labels(self):
        for lbl, text in (
            (self.lbl_primary, self._primary_text),
            (self.lbl_secondary, self._secondary_text),
        ):
            if lbl is None:
                continue
            w = lbl.width()
            if w <= 0:
                continue
            lbl.setText(lbl.fontMetrics().elidedText(text, Qt.ElideRight, w))

    def refresh(self):
        try:
            code = totp.current_code(self.entry)
            rem = totp.seconds_remaining(self.entry)
            period = int(self.entry.get("period", 30))
        except Exception:
            code, rem, period = "ERROR", 0, 30
        digits = int(self.entry.get("digits", 6))
        self.lbl_code.setText(
            format_code(code) if code != "ERROR" and len(code) == digits else code)
        frac = rem / period if period else 0.0
        t = tokens()
        if rem > 10:
            code_col = t["text_primary"]
        elif rem >= 5:
            code_col = t["timer_warn"]
        else:
            code_col = t["timer_urgent"]
        self.lbl_code.setStyleSheet(f"color:{code_col};")
        self._last_code = code
        self.ring.set_fraction(frac)
        self.ring.set_remaining(rem)

    def flash_copied(self):
        t = tokens()
        self.btn_copy.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_copy.setIcon(icon_check(t["timer_safe"], 14))
        self.btn_copy.setText("Copied")
        self.btn_copy.setFixedSize(76, 28)
        self.btn_copy.setStyleSheet(
            f"QToolButton#row_action {{ color:{t['timer_safe']}; font-weight:600;"
            f" font-size:12px; background:{t['bg_window']};"
            f" border:1px solid {t['timer_safe']}; border-radius:6px; padding:2px 6px; }}")
        self._copy_reset_timer.start(1500)

    def _reset_copy_btn(self):
        t = tokens()
        self.btn_copy.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.btn_copy.setText("")
        self.btn_copy.setIcon(icon_copy(t["text_secondary"], 17))
        self.btn_copy.setFixedSize(28, 28)
        self.btn_copy.setStyleSheet("")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.selected.emit(self.entry["id"])
            self._dragging = False
            w = self.childAt(e.position().toPoint())
            if w is None or isinstance(w, (QLabel, QFrame)):
                self._drag_start = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._dragging:
            host = self.parentWidget()
            if isinstance(host, _ReorderableListHost):
                host.update_drag(e.globalPosition().toPoint())
            e.accept()
            return
        if (self._drag_start is not None and (e.buttons() & Qt.LeftButton)
                and (e.position().toPoint() - self._drag_start).manhattanLength() >= 6):
            grab_offset = self._drag_start
            self._drag_start = None
            host = self.parentWidget()
            if isinstance(host, _ReorderableListHost) and host.begin_drag(
                self, e.globalPosition().toPoint(), grab_offset
            ):
                self._dragging = True
                e.accept()
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self._dragging = False
            self._drag_start = None
            host = self.parentWidget()
            if isinstance(host, _ReorderableListHost):
                host.end_drag()
            e.accept()
            return
        if e.button() == Qt.LeftButton and self._drag_start is not None:
            self._drag_start = None
            if self.rect().contains(e.position().toPoint()):
                w = self.childAt(e.position().toPoint())
                if w is None or isinstance(w, (QLabel, QFrame)):
                    self.pin_requested.emit(self.entry["id"])
        else:
            self._drag_start = None
        super().mouseReleaseEvent(e)


class _ReorderableListHost(QWidget):
    """Scroll container supporting live animated drag-and-drop reordering of EntryRows."""
    reordered = Signal(str, bool, list)  # src_id, group_pinned, new_visible_group_ids

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scroll_area: QScrollArea | None = None
        self._drag_row: EntryRow | None = None
        self._drag_ghost: QLabel | None = None
        self._placeholder: QFrame | None = None
        self._drag_offset_y = 0
        self._orig_layout_idx = -1
        self._group_start = -1
        self._group_end = -1
        self._group_pinned = False
        self._slot_tops: list[int] = []
        self._slot_x = 0
        self._slot_h = 0
        self._last_global_pos: QPoint | None = None
        self._row_anims: dict[QWidget, QPropertyAnimation] = {}
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(16)
        self._scroll_timer.timeout.connect(self._auto_scroll_tick)

    def set_scroll_area(self, scroll: QScrollArea):
        self._scroll_area = scroll

    def is_dragging(self) -> bool:
        return self._drag_row is not None

    def begin_drag(self, row: EntryRow, global_pos: QPoint, grab_offset: QPoint) -> bool:
        lay = self.layout()
        if lay is None or self._drag_row is not None:
            return False

        pinned = bool(row.entry.get("pinned"))
        group_indices = []
        orig_idx = -1
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if isinstance(w, EntryRow) and bool(w.entry.get("pinned")) == pinned:
                group_indices.append(i)
                if w is row:
                    orig_idx = i

        if orig_idx < 0 or len(group_indices) < 2:
            return False

        lay.activate()
        self._group_start = group_indices[0]
        self._group_end = group_indices[-1]
        self._group_pinned = pinned
        self._orig_layout_idx = orig_idx
        self._drag_row = row
        self._drag_offset_y = grab_offset.y()
        self._last_global_pos = global_pos
        self._slot_tops = [
            lay.itemAt(i).geometry().top()
            for i in range(self._group_start, self._group_end + 1)
        ]
        self._slot_x = row.x()
        self._slot_h = row.height()

        pm = row.grab()
        row_rect = row.geometry()

        t = tokens()
        accent_col = QColor(t["accent"])
        placeholder_bg = (
            f"rgba({accent_col.red()},{accent_col.green()},{accent_col.blue()},26)"
        )
        self._placeholder = QFrame(self)
        self._placeholder.setFixedHeight(row.height())
        self._placeholder.setStyleSheet(
            f"QFrame {{ background:{placeholder_bg}; border:1.5px dashed {t['accent']};"
            f" border-radius:8px; }}"
        )

        # Keep row visible to preserve Qt's implicit mouse grab, parked offscreen
        lay.removeWidget(row)
        row.move(-10000, -10000)
        lay.insertWidget(orig_idx, self._placeholder)
        lay.invalidate()
        lay.activate()

        self._drag_ghost = QLabel(self)
        self._drag_ghost.setPixmap(pm)
        self._drag_ghost.setFixedSize(row_rect.size())
        self._drag_ghost.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._drag_ghost.setStyleSheet(
            f"QLabel {{ border:1.5px solid {t['accent']}; border-radius:8px; }}"
        )
        shadow = QGraphicsDropShadowEffect(self._drag_ghost)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 110))
        self._drag_ghost.setGraphicsEffect(shadow)
        self._drag_ghost.move(row_rect.x(), row_rect.y())
        self._drag_ghost.show()
        self._drag_ghost.raise_()

        self._scroll_timer.start()
        self.update_drag(global_pos)
        return True

    def update_drag(self, global_pos: QPoint):
        if self._drag_row is None or self._drag_ghost is None or self._placeholder is None:
            return
        lay = self.layout()
        if lay is None or not self._slot_tops:
            return

        self._last_global_pos = global_pos
        local_pos = self.mapFromGlobal(global_pos)

        min_y = self._slot_tops[0]
        max_y = self._slot_tops[-1]
        ghost_y = max(min_y, min(max_y, int(local_pos.y() - self._drag_offset_y)))

        self._drag_ghost.move(self._slot_x, ghost_y)
        self._drag_ghost.raise_()

        cur_idx = lay.indexOf(self._placeholder)
        if cur_idx < 0:
            return

        ghost_center_y = ghost_y + self._slot_h / 2.0
        best_k = min(
            range(len(self._slot_tops)),
            key=lambda k: abs(ghost_center_y - (self._slot_tops[k] + self._slot_h / 2.0)),
        )
        target_idx = self._group_start + best_k

        if target_idx == cur_idx:
            return

        # Snapshot current visual positions before relayout
        old_positions: dict[QWidget, QPoint] = {}
        for i in range(self._group_start, self._group_end + 1):
            w = lay.itemAt(i).widget()
            if isinstance(w, EntryRow):
                old_positions[w] = w.pos()

        lay.removeWidget(self._placeholder)
        lay.insertWidget(target_idx, self._placeholder)
        lay.invalidate()
        lay.activate()

        for i in range(self._group_start, self._group_end + 1):
            w = lay.itemAt(i).widget()
            if not isinstance(w, EntryRow):
                continue
            prev = self._row_anims.pop(w, None)
            if prev is not None:
                prev.stop()
            old_pos = old_positions.get(w, w.pos())
            new_pos = QPoint(self._slot_x, self._slot_tops[i - self._group_start])
            if new_pos != old_pos:
                w.move(old_pos)
                anim = QPropertyAnimation(w, b"pos", self)
                anim.setDuration(150)
                anim.setEasingCurve(QEasingCurve.OutCubic)
                anim.setStartValue(old_pos)
                anim.setEndValue(new_pos)
                anim.finished.connect(
                    lambda w=w, a=anim: self._row_anims.pop(w, None)
                    if self._row_anims.get(w) is a else None
                )
                self._row_anims[w] = anim
                anim.start(QPropertyAnimation.DeleteWhenStopped)

        self._drag_ghost.raise_()

    def _auto_scroll_tick(self):
        if (
            self._drag_row is None
            or self._scroll_area is None
            or self._last_global_pos is None
        ):
            return
        vp = self._scroll_area.viewport()
        sb = self._scroll_area.verticalScrollBar()
        if vp is None or sb is None:
            return
        y = vp.mapFromGlobal(self._last_global_pos).y()
        h = vp.height()
        margin = 36
        delta = 0
        if y < margin and sb.value() > sb.minimum():
            delta = -max(2, int((margin - max(0, y)) / margin * 12))
        elif y > h - margin and sb.value() < sb.maximum():
            delta = max(2, int((min(h, y) - (h - margin)) / margin * 12))
        if delta:
            old_val = sb.value()
            sb.setValue(old_val + delta)
            if sb.value() != old_val:
                self.update_drag(self._last_global_pos)

    def _finish_drag(self, commit: bool):
        self._scroll_timer.stop()
        if self._drag_row is None:
            return

        lay = self.layout()
        row = self._drag_row
        orig_idx = self._orig_layout_idx
        group_start = self._group_start
        group_end = self._group_end
        group_pinned = self._group_pinned

        for w, anim in list(self._row_anims.items()):
            anim.stop()
        self._row_anims.clear()

        final_idx = orig_idx
        if lay is not None and self._placeholder is not None:
            ph_idx = lay.indexOf(self._placeholder)
            if commit and ph_idx >= 0:
                final_idx = ph_idx
            lay.removeWidget(self._placeholder)
        if self._placeholder is not None:
            self._placeholder.hide()
            self._placeholder.deleteLater()
            self._placeholder = None

        if self._drag_ghost is not None:
            self._drag_ghost.hide()
            self._drag_ghost.deleteLater()
            self._drag_ghost = None

        if lay is not None:
            lay.insertWidget(final_idx, row)
            lay.invalidate()
            lay.activate()
        row.show()

        self._drag_row = None
        row._dragging = False
        row._drag_start = None
        self._orig_layout_idx = -1
        self._group_start = -1
        self._group_end = -1
        self._slot_tops = []
        self._last_global_pos = None

        if commit and final_idx != orig_idx and lay is not None:
            new_group_ids = []
            for i in range(group_start, group_end + 1):
                w = lay.itemAt(i).widget()
                if isinstance(w, EntryRow):
                    new_group_ids.append(w.entry["id"])
            self.reordered.emit(row.entry["id"], group_pinned, new_group_ids)

    def end_drag(self):
        self._finish_drag(commit=True)

    def cancel_drag(self):
        self._finish_drag(commit=False)


class SearchLineEdit(QLineEdit):
    """Search box supporting Up/Down arrow navigation into account list,
    Enter to PIN the selected account, and Ctrl+C to copy OTP."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._main_window = None

    def set_main_window(self, win):
        self._main_window = win

    def keyPressEvent(self, event):
        win = self._main_window
        key = event.key()
        mod = event.modifiers()

        if win is not None and not win.is_locked():
            if key in (Qt.Key_Up, Qt.Key_Down):
                delta = -1 if key == Qt.Key_Up else 1
                win._move_sel(delta)
                event.accept()
                return

            if key in (Qt.Key_Return, Qt.Key_Enter):
                win._pin_selected()
                event.accept()
                return

            if key == Qt.Key_C and (mod & Qt.ControlModifier):
                if not self.hasSelectedText():
                    win._copy_selected()
                    event.accept()
                    return

            if key == Qt.Key_Escape:
                self.clear()
                self.clearFocus()
                event.accept()
                return

        super().keyPressEvent(event)


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About")
        self.setFixedSize(440, 340)
        apply_window_theme(self)

        t = tokens()
        dark = current_mode() == "dark"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 24)
        lay.setSpacing(10)
        lay.addStretch(1)

        lbl_mark = QLabel()
        lbl_mark.setAlignment(Qt.AlignCenter)
        lbl_mark.setPixmap(dcc_mark_pixmap(88, with_wordmark=True, dark_mode=dark))
        lay.addWidget(lbl_mark)

        title = QLabel("dcc Authenticator")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(
            f"font-size:22px; font-weight:700; color:{t['text_primary']};")
        lay.addWidget(title)

        ver_row = QHBoxLayout()
        ver_row.setSpacing(8)
        ver_row.addStretch()
        badge = QLabel(f"v{APP_VERSION}")
        badge.setStyleSheet(
            f"background:{t['bg_surface_hover']}; color:{t['text_secondary']};"
            f" border:1px solid {t['border']}; border-radius:5px;"
            " padding:2px 8px; font-size:12px; font-weight:600;")
        ver_row.addWidget(badge)
        by_lbl = QLabel(f"by {AUTHOR}")
        by_lbl.setStyleSheet(f"color:{t['text_secondary']}; font-size:14px;")
        ver_row.addWidget(by_lbl)
        ver_row.addStretch()
        lay.addLayout(ver_row)

        lay.addSpacing(4)
        summ = QLabel(
            "Offline-first Windows 11 TOTP authenticator\n"
            "with Windows Hello and screen-capture protection.")
        summ.setWordWrap(True)
        summ.setAlignment(Qt.AlignCenter)
        summ.setStyleSheet(
            f"color:{t['text_secondary']}; font-size:13px; line-height:1.4;")
        lay.addWidget(summ)

        lay.addSpacing(10)
        btn = QPushButton("Close")
        btn.setObjectName("primary")
        btn.setFixedSize(120, 36)
        btn.setDefault(True)
        btn.clicked.connect(self.accept)
        lay.addWidget(btn, alignment=Qt.AlignCenter)
        lay.addStretch(1)


class SettingsDialog(QDialog):
    """Tabbed settings: Security / Backup / Appearance."""

    _LOCK_PRESETS = [30, 60, 300, 900, 0]
    _LOCK_LABELS = ["30s", "1m", "5m", "15m", "Never"]

    def __init__(self, vault: Vault, parent=None, verify=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(540, 400)
        apply_window_theme(self)
        self.vault = vault
        self._verify = verify
        self._busy = False
        self._initial_auth = (
            vault.settings.get("preferred_unlock", "hello")
            if sys.platform == "win32" else "pin"
        )

        t = tokens()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 10, 20, 18)
        lay.setSpacing(14)

        self.tabs = QTabWidget()
        self.tabs.tabBar().setExpanding(True)
        self.tabs.tabBar().setDocumentMode(True)
        lay.addWidget(self.tabs, 1)

        # ---------- General ----------
        gen_w = QWidget()
        gv = QVBoxLayout(gen_w)
        gv.setContentsMargins(0, 16, 0, 4)
        gv.setSpacing(10)

        # Card G1: Launch at login
        c_auto = SettingCard()
        ca_lay = QHBoxLayout(c_auto)
        ca_lay.setContentsMargins(16, 14, 16, 14)
        ca_lay.setSpacing(14)
        ca_txt = QVBoxLayout()
        ca_txt.setSpacing(3)
        lbl_a1 = QLabel("Launch at login")
        lbl_a1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        lbl_a2 = QLabel("Automatically launch DCC Authenticator in background when the system boots.")
        lbl_a2.setWordWrap(True)
        lbl_a2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        ca_txt.addWidget(lbl_a1)
        ca_txt.addWidget(lbl_a2)
        ca_lay.addLayout(ca_txt, 1)

        auto_on = bool(vault.settings.get("start_with_windows", False)) or is_autostart_enabled()
        self.lbl_auto_state = QLabel("ON" if auto_on else "OFF")
        self.lbl_auto_state.setFixedWidth(28)
        self.lbl_auto_state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.sw_autostart = ToggleSwitch(auto_on)
        self.sw_autostart.toggled.connect(self._on_auto_toggled)
        self._on_auto_toggled(auto_on)
        ca_lay.addWidget(self.lbl_auto_state)
        ca_lay.addWidget(self.sw_autostart)
        gv.addWidget(c_auto)

        # Card G2: Quick open hotkey (Windows-only for now)
        if hotkeys_supported():
            c_hk = SettingCard()
            chk_lay = QHBoxLayout(c_hk)
            chk_lay.setContentsMargins(16, 14, 16, 14)
            chk_lay.setSpacing(14)
            chk_txt = QVBoxLayout()
            chk_txt.setSpacing(3)
            lbl_k1 = QLabel("Quick open hotkey")
            lbl_k1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
            lbl_k2 = QLabel("Global shortcut to bring DCC Authenticator to front from anywhere.")
            lbl_k2.setWordWrap(True)
            lbl_k2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
            chk_txt.addWidget(lbl_k1)
            chk_txt.addWidget(lbl_k2)
            chk_lay.addLayout(chk_txt, 1)

            cur_hk = vault.settings.get("global_hotkey", "Ctrl+Alt+A")
            hk_idx = HOTKEY_PRESETS.index(cur_hk) if cur_hk in HOTKEY_PRESETS else 0
            self.chips_hotkey = ChipGroup(HOTKEY_PRESETS, current=hk_idx)
            chk_lay.addWidget(self.chips_hotkey)
            gv.addWidget(c_hk)

        # Card G3: Offline Air-gap status
        c_off = SettingCard()
        coff_lay = QHBoxLayout(c_off)
        coff_lay.setContentsMargins(16, 14, 16, 14)
        coff_lay.setSpacing(14)
        coff_txt = QVBoxLayout()
        coff_txt.setSpacing(3)
        lbl_o1 = QLabel("Offline isolation")
        lbl_o1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        lbl_o2 = QLabel("Strict air-gap network guard active. Zero internet access, zero listening ports.")
        lbl_o2.setWordWrap(True)
        lbl_o2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        coff_txt.addWidget(lbl_o1)
        coff_txt.addWidget(lbl_o2)
        coff_lay.addLayout(coff_txt, 1)
        badge_off = QLabel("● 100% Offline (Air-gapped)")
        badge_off.setStyleSheet(
            f"color:{t['timer_safe']}; font-size:11.5px; font-weight:600; "
            f"padding:4px 8px; border:1px solid {t['timer_safe']}; border-radius:12px;")
        coff_lay.addWidget(badge_off)
        gv.addWidget(c_off)

        gv.addStretch()
        self.tabs.addTab(gen_w, "General")

        # ---------- Security ----------
        sec = QWidget()
        sv = QVBoxLayout(sec)
        sv.setContentsMargins(0, 16, 0, 4)
        sv.setSpacing(10)

        # ---- Windows Hello cards only exist on Windows ----
        if sys.platform == "win32":
            # Card S0: Primary unlock method
            c_pauth = SettingCard()
            cpau_lay = QHBoxLayout(c_pauth)
            cpau_lay.setContentsMargins(16, 14, 16, 14)
            cpau_lay.setSpacing(14)
            cpau_txt = QVBoxLayout()
            cpau_txt.setSpacing(3)
            lbl_pa1 = QLabel("Primary unlock method")
            lbl_pa1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
            lbl_pa2 = QLabel("Choose default authentication (Windows Hello Face/Fingerprint or App PIN).")
            lbl_pa2.setWordWrap(True)
            lbl_pa2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
            cpau_txt.addWidget(lbl_pa1)
            cpau_txt.addWidget(lbl_pa2)
            cpau_lay.addLayout(cpau_txt, 1)

            pref_auth = vault.settings.get("preferred_unlock", "hello")
            self.chips_auth = ChipGroup(["Windows Hello (Face / Biometric)", "App PIN"],
                                        current=0 if pref_auth == "hello" else 1)
            cpau_lay.addWidget(self.chips_auth)
            sv.addWidget(c_pauth)

            # Card: Windows Hello default prompt (Face or Windows PIN)
            from ..core import system
            c_hello_pref = SettingCard()
            chp_lay = QHBoxLayout(c_hello_pref)
            chp_lay.setContentsMargins(16, 14, 16, 14)
            chp_lay.setSpacing(14)
            chp_txt = QVBoxLayout()
            chp_txt.setSpacing(3)
            lbl_hp1 = QLabel("Windows Hello default prompt")
            lbl_hp1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
            lbl_hp2 = QLabel("Choose whether Windows Hello starts with Facial Recognition or Windows PIN.")
            lbl_hp2.setWordWrap(True)
            lbl_hp2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
            chp_txt.addWidget(lbl_hp1)
            chp_txt.addWidget(lbl_hp2)
            chp_lay.addLayout(chp_txt, 1)

            cur_os_hello = system.get_windows_hello_default_provider()
            cur_idx = 0 if cur_os_hello == "face" else 1
            self.chips_hello_mode = ChipGroup(["Face", "Windows PIN"], current=cur_idx)
            self.chips_hello_mode.changed.connect(self._on_hello_mode_changed)
            chp_lay.addWidget(self.chips_hello_mode)
            sv.addWidget(c_hello_pref)

            # Card 1: Windows Hello on copy
            c_hello = SettingCard()
            ch_lay = QHBoxLayout(c_hello)
            ch_lay.setContentsMargins(16, 14, 16, 14)
            ch_lay.setSpacing(14)
            ch_txt = QVBoxLayout()
            ch_txt.setSpacing(3)
            lbl_h1 = QLabel("Require Windows Hello on every copy")
            lbl_h1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
            lbl_h2 = QLabel("Prompt for biometric or PIN verification before copying any code.")
            lbl_h2.setWordWrap(True)
            lbl_h2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
            ch_txt.addWidget(lbl_h1)
            ch_txt.addWidget(lbl_h2)
            ch_lay.addLayout(ch_txt, 1)

            hello_on = bool(vault.settings.get("require_hello_on_copy"))
            self.lbl_hello_state = QLabel("ON" if hello_on else "OFF")
            self.lbl_hello_state.setFixedWidth(28)
            self.lbl_hello_state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.sw_hello = ToggleSwitch(hello_on)
            self.sw_hello.toggled.connect(self._on_hello_toggled)
            self._on_hello_toggled(hello_on)
            ch_lay.addWidget(self.lbl_hello_state)
            ch_lay.addWidget(self.sw_hello)
            sv.addWidget(c_hello)

        # Card 2: Auto-lock after
        c_lock = SettingCard()
        cl_outer = QVBoxLayout(c_lock)
        cl_outer.setContentsMargins(16, 14, 16, 14)
        cl_outer.setSpacing(8)
        cl_lay = QHBoxLayout()
        cl_lay.setSpacing(12)
        lbl_l1 = QLabel("Auto-lock after")
        lbl_l1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        cl_lay.addWidget(lbl_l1, 1)

        cur = int(vault.settings.get("auto_lock_seconds", 300))
        idx = self._LOCK_PRESETS.index(cur) if cur in self._LOCK_PRESETS else -1
        self.chips_lock = ChipGroup(self._LOCK_LABELS, current=idx)
        self.chips_lock.changed.connect(self._on_lock_chip)
        cl_lay.addWidget(self.chips_lock)
        cl_outer.addLayout(cl_lay)

        self.custom_lock_row = QWidget()
        clr = QHBoxLayout(self.custom_lock_row)
        clr.setContentsMargins(0, 2, 0, 0)
        clr.setSpacing(8)
        clr.addStretch()
        lbl_csec = QLabel("Custom timeout (seconds, 0 = never):")
        lbl_csec.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        clr.addWidget(lbl_csec)
        self.sp_lock = QSpinBox()
        self.sp_lock.setRange(0, 86400)
        self.sp_lock.setSuffix(" s")
        self.sp_lock.setFixedWidth(100)
        self.sp_lock.setValue(cur)
        self.sp_lock.valueChanged.connect(self._sync_lock_chips)
        clr.addWidget(self.sp_lock)
        self.custom_lock_row.setVisible(idx == -1)
        cl_outer.addWidget(self.custom_lock_row)
        sv.addWidget(c_lock)

        # Card 3: App PIN
        c_pin = SettingCard()
        cp_lay = QHBoxLayout(c_pin)
        cp_lay.setContentsMargins(16, 14, 16, 14)
        cp_lay.setSpacing(12)
        lbl_p1 = QLabel("App PIN")
        lbl_p1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        cp_lay.addWidget(lbl_p1, 1)
        self.btn_pin = QPushButton(
            "Change PIN" if vault.has_pin() else "Set PIN")
        self.btn_pin.setFixedHeight(32)
        self.btn_pin.clicked.connect(self._change_pin)
        cp_lay.addWidget(self.btn_pin)
        sv.addWidget(c_pin)

        if not vault.has_pin() and hello.hello_availability() != "available":
            hint = QLabel("⚠ Biometric sign-in is not available on this machine — "
                          "set an app PIN to protect your vault.")
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color:{t['timer_warn']}; font-size:12px; padding:2px 4px;")
            sv.addWidget(hint)

        sv.addStretch()
        self.tabs.addTab(sec, "Security")

        # ---------- Backup ----------
        bak = QWidget()
        bv = QVBoxLayout(bak)
        bv.setContentsMargins(0, 16, 0, 4)
        bv.setSpacing(10)

        c_exp = SettingCard()
        ce_lay = QHBoxLayout(c_exp)
        ce_lay.setContentsMargins(16, 14, 16, 14)
        ce_lay.setSpacing(14)
        ce_txt = QVBoxLayout()
        ce_txt.setSpacing(3)
        lbl_e1 = QLabel("Export encrypted backup")
        lbl_e1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        lbl_e2 = QLabel(
            "Save keys to a password-encrypted .dccbak file for cross-machine portability.")
        lbl_e2.setWordWrap(True)
        lbl_e2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        ce_txt.addWidget(lbl_e1)
        ce_txt.addWidget(lbl_e2)
        ce_lay.addLayout(ce_txt, 1)
        b_exp = QPushButton("Export backup…")
        b_exp.setFixedHeight(34)
        b_exp.clicked.connect(self._export_backup)
        ce_lay.addWidget(b_exp)
        bv.addWidget(c_exp)

        c_imp = SettingCard()
        ci_lay = QHBoxLayout(c_imp)
        ci_lay.setContentsMargins(16, 14, 16, 14)
        ci_lay.setSpacing(14)
        ci_txt = QVBoxLayout()
        ci_txt.setSpacing(3)
        lbl_i1 = QLabel("Import backup")
        lbl_i1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        lbl_i2 = QLabel("Restore keys from a .dccbak file (duplicate accounts are skipped).")
        lbl_i2.setWordWrap(True)
        lbl_i2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        ci_txt.addWidget(lbl_i1)
        ci_txt.addWidget(lbl_i2)
        ci_lay.addLayout(ci_txt, 1)
        b_imp = QPushButton("Import backup…")
        b_imp.setFixedHeight(34)
        b_imp.clicked.connect(self._import_backup)
        ci_lay.addWidget(b_imp)
        bv.addWidget(c_imp)

        bv.addStretch()
        self.tabs.addTab(bak, "Backup")

        # ---------- Appearance ----------
        app_w = QWidget()
        av = QVBoxLayout(app_w)
        av.setContentsMargins(0, 16, 0, 4)
        av.setSpacing(10)

        c_thm = SettingCard()
        ct_lay = QHBoxLayout(c_thm)
        ct_lay.setContentsMargins(16, 14, 16, 14)
        ct_lay.setSpacing(14)
        ct_txt = QVBoxLayout()
        ct_txt.setSpacing(3)
        lbl_t1 = QLabel("Theme")
        lbl_t1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        lbl_t2 = QLabel("Choose application color scheme.")
        lbl_t2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        ct_txt.addWidget(lbl_t1)
        ct_txt.addWidget(lbl_t2)
        ct_lay.addLayout(ct_txt, 1)
        cur_theme = vault.settings.get("theme", "dark")
        self.chips_theme = ChipGroup(
            ["Dark", "Light", "Follow Windows"],
            current={"dark": 0, "light": 1, "system": 2}.get(cur_theme, 0))
        ct_lay.addWidget(self.chips_theme)
        av.addWidget(c_thm)

        c_den = SettingCard()
        cd_lay = QHBoxLayout(c_den)
        cd_lay.setContentsMargins(16, 14, 16, 14)
        cd_lay.setSpacing(14)
        cd_txt = QVBoxLayout()
        cd_txt.setSpacing(3)
        lbl_d1 = QLabel("Row density")
        lbl_d1.setStyleSheet(f"font-size:13.5px; font-weight:600; color:{t['text_primary']};")
        lbl_d2 = QLabel("Adjust account row height on the dashboard.")
        lbl_d2.setStyleSheet(f"font-size:12px; color:{t['text_secondary']};")
        cd_txt.addWidget(lbl_d1)
        cd_txt.addWidget(lbl_d2)
        cd_lay.addLayout(cd_txt, 1)
        cur_den = 1 if vault.settings.get("density") == "compact" else 0
        self.chips_density = ChipGroup(["Comfortable", "Compact"], current=cur_den)
        cd_lay.addWidget(self.chips_density)
        av.addWidget(c_den)

        av.addStretch()
        self.tabs.addTab(app_w, "Appearance")

        # ---- footer separator + Done ----
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setFixedHeight(1)
        div.setStyleSheet(f"background:{t['border']}; border:none;")
        lay.addWidget(div)

        row = QHBoxLayout()
        row.addStretch()
        btn_done = QPushButton("Done")
        btn_done.setObjectName("primary")
        btn_done.setFixedSize(110, 36)
        btn_done.setDefault(True)
        btn_done.clicked.connect(self._save)
        row.addWidget(btn_done)
        lay.addLayout(row)

    def _on_hello_mode_changed(self, idx: int):
        from ..core import system
        mode = "face" if idx == 0 else "pin"
        hwnd = int(self.winId())
        ok = system.set_windows_hello_default_provider(mode, hwnd=hwnd)
        if ok:
            name = "Facial Recognition" if mode == "face" else "Windows PIN"
            QMessageBox.information(
                self,
                "Windows Hello Updated",
                f"Administrator permission requested via Windows UAC.\n\n"
                f"Once confirmed, Windows Hello will default to {name}."
            )
        else:
            cur = system.get_windows_hello_default_provider()
            self.chips_hello_mode.setCurrentIndex(0 if cur == "face" else 1, emit=False)

    def _on_auto_toggled(self, on: bool):
        t = tokens()
        self.lbl_auto_state.setText("ON" if on else "OFF")
        col = t["text_primary"] if on else t["text_secondary"]
        self.lbl_auto_state.setStyleSheet(
            f"font-size:12.5px; font-weight:600; color:{col};")

    def _on_hello_toggled(self, on: bool):
        t = tokens()
        self.lbl_hello_state.setText("ON" if on else "OFF")
        col = t["text_primary"] if on else t["text_secondary"]
        self.lbl_hello_state.setStyleSheet(
            f"font-size:12.5px; font-weight:600; color:{col};")

    def _on_lock_chip(self, idx: int):
        val = self._LOCK_PRESETS[idx]
        self.sp_lock.blockSignals(True)
        self.sp_lock.setValue(val)
        self.sp_lock.blockSignals(False)
        self.custom_lock_row.setVisible(False)

    def _sync_lock_chips(self, v: int):
        idx = self._LOCK_PRESETS.index(v) if v in self._LOCK_PRESETS else -1
        self.chips_lock.setCurrentIndex(idx, emit=False)

    # ---------- backup ----------
    def _ask_password(self, title: str, hint: str) -> str | None:
        pw, ok = QInputDialog.getText(self, title, hint, QLineEdit.Password)
        if not ok or not pw:
            return None
        return pw

    def _export_backup(self):
        from ..core import backup
        import datetime
        default = os.path.join(
            os.path.expanduser("~"),
            "Desktop",
            f"dccauth-backup-{datetime.date.today():%Y%m%d}.dccbak")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export backup", default, "DCC Backup (*.dccbak)")
        if not path:
            return
        pw = self._ask_password("Backup password",
                                "Set a password to encrypt the backup file "
                                "(needed to decrypt on import):")
        if pw is None:
            return
        pw2 = self._ask_password("Confirm password", "Re-enter the backup password:")
        if pw2 != pw:
            QMessageBox.warning(self, "Backup", "Passwords do not match.")
            return
        try:
            backup.export_backup(self.vault, path, pw)
        except Exception as ex:
            QMessageBox.critical(self, "Backup", f"Export failed: {ex}")
            return
        QMessageBox.information(self, "Backup", f"Backup exported to:\n{path}")

    def _import_backup(self):
        from ..core import backup
        path, _ = QFileDialog.getOpenFileName(
            self, "Import backup", "", "DCC Backup (*.dccbak)")
        if not path:
            return
        pw = self._ask_password("Backup password", "Enter the backup file password:")
        if pw is None:
            return
        try:
            data = backup.import_backup(path, pw)
        except ValueError as ex:
            QMessageBox.warning(self, "Backup", str(ex))
            return
        except Exception as ex:
            QMessageBox.critical(self, "Backup", f"Import failed: {ex}")
            return

        existing = {(e.get("issuer", ""), e.get("label", ""), e.get("secret", ""))
                    for e in self.vault.entries}
        added = 0
        for e in data.get("entries", []):
            key = (e.get("issuer", ""), e.get("label", ""), e.get("secret", ""))
            if key in existing:
                continue
            existing.add(key)
            self.vault.add_entry(
                label=e.get("label", "Account"),
                secret_b32=e.get("secret", ""),
                issuer=e.get("issuer", ""),
                digits=e.get("digits", 6),
                period=e.get("period", 30),
                algo=e.get("algo", "SHA1"),
                note=e.get("note", ""),
            )
            added += 1
        if data.get("pin_hash") and not self.vault.has_pin():
            self.vault.restore_pin(data.get("pin_salt"), data.get("pin_hash"))
        win = self.parent()
        if hasattr(win, "rebuild_list"):
            win.rebuild_list()
        QMessageBox.information(
            self, "Backup", f"Imported {added} new key(s) (duplicates skipped).")

    # ---------- PIN ----------
    def _change_pin(self):
        pin, ok = QInputDialog.getText(self, "App PIN", "New PIN (leave empty to disable PIN):",
                                       QLineEdit.Password)
        if not ok:
            return
        pin = pin.strip()
        if not pin:
            self.vault.clear_pin()
            self.btn_pin.setText("Set PIN")
            return
        if len(pin) < 4:
            QMessageBox.warning(self, "PIN", "PIN must be at least 4 characters.")
            return
        self.vault.set_pin(pin)
        self.btn_pin.setText("Change PIN")
        QMessageBox.information(self, "PIN", "PIN saved.")

    def _save(self):
        if self._verify:
            if self._busy:
                return
            self._busy = True
            self.setEnabled(False)

            def _reenable():
                self._busy = False
                self.setEnabled(True)

            def _done():
                _reenable()
                self._do_save()

            def _fail():
                _reenable()

            self._verify(self._initial_auth, "Save settings", _done, _fail, self)
            return
        self._do_save()

    def _do_save(self):
        self.vault.settings["start_with_windows"] = self.sw_autostart.isChecked()
        if hasattr(self, "chips_hotkey"):
            self.vault.settings["global_hotkey"] = HOTKEY_PRESETS[self.chips_hotkey.currentIndex()]
        if hasattr(self, "chips_auth"):
            self.vault.settings["preferred_unlock"] = (
                "hello" if self.chips_auth.currentIndex() == 0 else "pin")
        elif sys.platform != "win32":
            self.vault.settings["preferred_unlock"] = "pin"
        if hasattr(self, "sw_hello"):
            self.vault.settings["require_hello_on_copy"] = self.sw_hello.isChecked()
        self.vault.settings["auto_lock_seconds"] = self.sp_lock.value()
        self.vault.settings["theme"] = ["dark", "light", "system"][self.chips_theme.currentIndex()]
        self.vault.settings["density"] = (
            "compact" if self.chips_density.currentIndex() == 1 else "comfortable")

        # apply autostart setting for the current OS
        set_autostart(self.vault.settings["start_with_windows"])

        # notify parent MainWindow to update hotkey
        win = self.parent()
        if hasattr(win, "hotkey_mgr") and win.hotkey_mgr:
            win.hotkey_mgr.register(self.vault.settings["global_hotkey"])

        self.vault.save()
        self.vault.save_settings()
        self.accept()


class MainWindow(QMainWindow):
    quit_requested = Signal()

    def __init__(self, vault: Vault, hotkey_mgr=None):
        super().__init__()
        self.vault = vault
        self.hotkey_mgr = hotkey_mgr
        self._hello_cb = None
        self._hello_fail_cb = None
        self._hello_op = None
        self._hello_timer = None
        self._unlock_trigger_timer = None
        self._locked = True
        self._allow_focus_unlock = True
        self._rows = {}
        self._row_list = []          # visible EntryRow order
        self._sel_idx = -1
        self._kb_nav = False
        self._pin_dialogs = []
        self._filter = ""
        self._ctrl_badges_visible = False
        self._search_action: QAction | None = None
        self.setWindowTitle(APP_NAME)
        self.resize(560, 640)
        self.setMinimumWidth(480)

        # theme (applied before building UI so tokens are correct)
        app = QApplication.instance()
        theme.apply_theme(app, vault.settings.get("theme", "dark"))
        apply_window_theme(self)

        self._build_ui()
        self._build_shortcuts()
        if self.hotkey_mgr:
            self.hotkey_mgr.triggered.connect(self.toggle_or_foreground)

        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._refresh_codes)
        self._tick.start()

        # auto-lock timer
        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._auto_lock)
        self._reset_idle()

        # auto-trigger unlock if preferred
        self._schedule_auto_trigger_unlock()

        # Global event filter for Type to Search on dashboard
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            if hasattr(self, "list_host") and self.list_host.is_dragging():
                self.list_host.cancel_drag()
                return True
        if event.type() == QEvent.KeyPress and not self._locked and self.isVisible() and self.isActiveWindow():
            if QApplication.activeModalWidget() is None and QApplication.activeWindow() is self:
                if event.key() == Qt.Key_Control:
                    self._set_ctrl_badges_visible(True)
                mod = event.modifiers()
                if (mod & Qt.ControlModifier) and not (mod & (Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier)):
                    if Qt.Key_1 <= event.key() <= Qt.Key_9:
                        if not event.isAutoRepeat():
                            self._pin_by_index(event.key() - Qt.Key_1)
                        return True
                fw = QApplication.focusWidget()
                if fw is not self.search_edit and not isinstance(fw, (QLineEdit, QTextEdit)):
                    text = event.text()
                    has_mod = bool(mod & (Qt.ControlModifier | Qt.AltModifier))
                    if not has_mod and text and text.isprintable():
                        if isinstance(fw, QPushButton) and event.key() == Qt.Key_Space:
                            return super().eventFilter(watched, event)
                        self.search_edit.setFocus()
                        self.search_edit.setCursorPosition(len(self.search_edit.text()))
                        self.search_edit.insert(text)
                        return True
                    if not has_mod and event.key() == Qt.Key_Backspace:
                        self.search_edit.setFocus()
                        cur = self.search_edit.text()
                        if cur:
                            self.search_edit.setText(cur[:-1])
                        return True
        elif event.type() == QEvent.KeyRelease:
            if self._ctrl_badges_visible and (
                event.key() == Qt.Key_Control
                or not (QApplication.keyboardModifiers() & Qt.ControlModifier)
            ):
                self._set_ctrl_badges_visible(False)
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if self._locked:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._unlock_pin()
                event.accept()
                return
            super().keyPressEvent(event)
            return

        fw = QApplication.focusWidget()
        if fw is not self.search_edit and not isinstance(fw, (QLineEdit, QTextEdit)):
            text = event.text()
            mod = event.modifiers()
            has_mod = bool(mod & (Qt.ControlModifier | Qt.AltModifier))
            if not has_mod and text and text.isprintable():
                self.search_edit.setFocus()
                self.search_edit.setCursorPosition(len(self.search_edit.text()))
                self.search_edit.insert(text)
                event.accept()
                return
            if not has_mod and event.key() == Qt.Key_Backspace:
                self.search_edit.setFocus()
                cur = self.search_edit.text()
                if cur:
                    self.search_edit.setText(cur[:-1])
                event.accept()
                return
        super().keyPressEvent(event)

    # ---------------- UI ----------------
    def _build_ui(self):
        t = tokens()
        dark = current_mode() == "dark"

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 16)
        root.setSpacing(10)

        # ---- lock screen ----
        self.lock_widget = QWidget()
        lock_outer = QHBoxLayout(self.lock_widget)
        lock_outer.setContentsMargins(0, 0, 0, 0)
        lock_outer.addStretch(1)

        lock_box = QWidget()
        lock_box.setMaximumWidth(360)
        lock_box.setMinimumWidth(300)
        lock_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        ll = QVBoxLayout(lock_box)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        ll.addStretch(2)

        self.lbl_lock_mark = QLabel()
        self.lbl_lock_mark.setAlignment(Qt.AlignCenter)
        self.lbl_lock_mark.setPixmap(
            dcc_mark_pixmap(76, with_wordmark=False, dark_mode=dark))
        ll.addWidget(self.lbl_lock_mark)

        title = QLabel("dcc Authenticator")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size:22px; font-weight:700;")
        ll.addWidget(title)

        lbl2 = QLabel("Authenticate to view your codes.")
        lbl2.setAlignment(Qt.AlignCenter)
        lbl2.setObjectName("hint")
        ll.addWidget(lbl2)
        ll.addSpacing(8)

        self.btn_hello = QPushButton(" Unlock with Windows Hello (Face / Fingerprint)")
        self.btn_hello.setObjectName("primary")
        self.btn_hello.setFixedHeight(44)
        self.btn_hello.setIcon(icon_lock("#FFFFFF", 18))
        self.btn_hello.setIconSize(QSize(18, 18))
        self.btn_hello.setStyleSheet("font-size:14.5px; font-weight:600;")
        self.btn_hello.clicked.connect(self._unlock_hello)
        ll.addWidget(self.btn_hello)

        self.lbl_lock_div = QLabel("— or enter app PIN —")
        self.lbl_lock_div.setAlignment(Qt.AlignCenter)
        self.lbl_lock_div.setObjectName("hint")
        self.lbl_lock_div.setStyleSheet(
            f"color:{t['text_secondary']}; font-size:11.5px; padding:4px 0px;")
        ll.addWidget(self.lbl_lock_div)

        prow = QHBoxLayout()
        prow.setSpacing(8)
        self.pin_edit = QLineEdit()
        self.pin_edit.setEchoMode(QLineEdit.Password)
        self.pin_edit.setFixedHeight(38)
        self.pin_edit.setPlaceholderText("PIN" if self.vault.has_pin() else "No PIN set")
        self.pin_edit.returnPressed.connect(self._unlock_pin)
        prow.addWidget(self.pin_edit, 1)
        b_unlock = QPushButton("→")
        b_unlock.setFixedSize(38, 38)
        b_unlock.setDefault(True)
        b_unlock.setToolTip("Unlock")
        b_unlock.clicked.connect(self._unlock_pin)
        prow.addWidget(b_unlock)
        ll.addLayout(prow)

        # reserved 20px message slot — errors don't shift layout
        self.pin_err = QLabel("")
        self.pin_err.setAlignment(Qt.AlignCenter)
        self.pin_err.setFixedHeight(20)
        self.pin_err.setObjectName("error")
        ll.addWidget(self.pin_err)

        self.lbl_no_pin_hint = None
        if not self.vault.has_pin():
            hint = QLabel("No PIN set — open Settings to set one and secure your vault.")
            hint.setAlignment(Qt.AlignCenter)
            hint.setWordWrap(True)
            hint.setObjectName("hint")
            hint.setStyleSheet(f"color:{t['timer_warn']}; font-size:12px;")
            self.lbl_no_pin_hint = hint
            ll.addWidget(hint)

        ll.addStretch(3)
        lock_outer.addWidget(lock_box)
        lock_outer.addStretch(1)
        root.addWidget(self.lock_widget)

        # ---- unlocked screen ----
        self.main_widget = QWidget()
        ml = QVBoxLayout(self.main_widget)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(10)

        # toolbar row: search + Add key + 3 bordered 36x36 icon buttons
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search_edit = SearchLineEdit()
        self.search_edit.set_main_window(self)
        self.search_edit.setPlaceholderText("Search accounts...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedHeight(36)
        self._search_action = QAction(icon_search(t["text_secondary"], 16), "", self.search_edit)
        self.search_edit.addAction(self._search_action, QLineEdit.TrailingPosition)
        self.search_edit.textChanged.connect(self._on_search)
        bar.addWidget(self.search_edit, 1)

        self.btn_add = QPushButton("+ Add key")
        self.btn_add.setObjectName("primary")
        self.btn_add.setFixedHeight(36)
        self.btn_add.clicked.connect(self.add_entry)
        bar.addWidget(self.btn_add)

        self.btn_settings = QPushButton()
        self.btn_about = QPushButton()
        self.btn_lock = QPushButton()
        for btn, ico, tip, slot in (
            (self.btn_settings, icon_settings(t["text_secondary"], 18),
             "Settings (Ctrl+,)", self.open_settings),
            (self.btn_about, icon_info(t["text_secondary"], 18),
             "About", self.show_about),
            (self.btn_lock, icon_lock(t["text_secondary"], 18),
             "Lock (Ctrl+L)", self.lock),
        ):
            btn.setObjectName("icon_btn")
            btn.setIcon(ico)
            btn.setIconSize(QSize(18, 18))
            btn.setFixedSize(36, 36)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        ml.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().setAutoFillBackground(False)
        self.list_host = _ReorderableListHost()
        self.list_host.setAutoFillBackground(False)
        self.list_host.set_scroll_area(self.scroll)
        self.list_host.reordered.connect(self._on_list_reordered)
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setAlignment(Qt.AlignTop)
        self.list_lay.setSpacing(8)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.scroll.setWidget(self.list_host)
        ml.addWidget(self.scroll, 1)

        self.empty_lbl = QLabel("No keys yet.\nClick '+ Add key' to add one "
                                "(paste key, QR image, screenshot, or camera).")
        self.empty_lbl.setAlignment(Qt.AlignCenter)
        self.empty_lbl.setObjectName("hint")
        self.empty_lbl.setStyleSheet("padding:40px;")
        ml.addWidget(self.empty_lbl)

        root.addWidget(self.main_widget)
        self.main_widget.hide()
        self._sync_lock_state()

    def _refresh_theme_icons(self):
        t = tokens()
        dark = current_mode() == "dark"
        self.lbl_lock_mark.setPixmap(
            dcc_mark_pixmap(76, with_wordmark=False, dark_mode=dark))
        self.lbl_lock_div.setStyleSheet(
            f"color:{t['text_secondary']}; font-size:11.5px; padding:4px 0px;")
        if self.lbl_no_pin_hint is not None:
            self.lbl_no_pin_hint.setStyleSheet(f"color:{t['timer_warn']}; font-size:12px;")
        if self._search_action is not None:
            self._search_action.setIcon(icon_search(t["text_secondary"], 16))
        self.btn_settings.setIcon(icon_settings(t["text_secondary"], 18))
        self.btn_about.setIcon(icon_info(t["text_secondary"], 18))
        self.btn_lock.setIcon(icon_lock(t["text_secondary"], 18))

    def _build_shortcuts(self):
        sc = lambda keys, fn: QShortcut(QKeySequence(keys), self, activated=fn)
        sc("Ctrl+F", lambda: (self.search_edit.setFocus(),
                              self.search_edit.selectAll()))
        sc("Ctrl+,", self.open_settings)
        sc("Ctrl+L", self.lock)
        sc("Ctrl+P", self._pin_selected)
        sc("Up", lambda: self._move_sel(-1))
        sc("Down", lambda: self._move_sel(1))
        sc("Alt+Up", lambda: self._move_selected_entry(-1))
        sc("Alt+Down", lambda: self._move_selected_entry(1))
        sc("Return", self._activate_selected)
        sc("Enter", self._activate_selected)
        sc("Ctrl+C", self._copy_selected)
        sc("Esc", lambda: (self.search_edit.clear(),
                           self.search_edit.clearFocus())
            if self.search_edit.hasFocus() else None)

    # ---------------- lock / unlock ----------------
    def is_locked(self):
        return self._locked

    def focus_unlock_input(self):
        "set input focus on the PIN field so the user can type immediately"
        if self._locked:
            self.pin_edit.setEnabled(True)
            self.pin_edit.setFocus()
            self.pin_edit.selectAll()

    def changeEvent(self, event):
        if event.type() == QEvent.ActivationChange:
            if self.isActiveWindow():
                # Window just gained active focus from another application
                if (
                    self._locked
                    and getattr(self, "_allow_focus_unlock", False)
                    and self._hello_op is None
                    and self.isVisible()
                    and not self.isMinimized()
                ):
                    self._allow_focus_unlock = False
                    self._schedule_auto_trigger_unlock()
            else:
                self._set_ctrl_badges_visible(False)
                # Window lost focus to an external window
                if self._locked and self._hello_op is None:
                    self._allow_focus_unlock = True
        super().changeEvent(event)

    def _schedule_auto_trigger_unlock(self):
        self._cancel_auto_trigger_unlock()
        self._unlock_trigger_timer = QTimer(self)
        self._unlock_trigger_timer.setSingleShot(True)
        self._unlock_trigger_timer.timeout.connect(self._auto_trigger_unlock)
        self._unlock_trigger_timer.start(150)

    def _cancel_auto_trigger_unlock(self):
        if getattr(self, "_unlock_trigger_timer", None) is not None:
            self._unlock_trigger_timer.stop()
            self._unlock_trigger_timer = None

    def hideEvent(self, event):
        if hasattr(self, "list_host"):
            self.list_host.cancel_drag()
        self._set_ctrl_badges_visible(False)
        self._cancel_auto_trigger_unlock()
        self._cancel_hello()
        if self._locked:
            self._allow_focus_unlock = True
        super().hideEvent(event)

    def closeEvent(self, event):
        # Auto-lock vault on close for security, hide to system tray
        self._cancel_auto_trigger_unlock()
        self._cancel_hello()
        self.lock(trigger_unlock=False)
        event.ignore()
        self.hide()

    def lock(self, trigger_unlock: bool = False):
        if hasattr(self, "list_host"):
            self.list_host.cancel_drag()
        self._set_ctrl_badges_visible(False)
        self._cancel_auto_trigger_unlock()
        self._cancel_hello()
        self._locked = True
        self._kb_nav = False
        self._allow_focus_unlock = False  # Strictly do not auto-trigger Hello upon locking
        self._close_pin_dialogs()
        self._clear_secrets_from_ui()
        self.vault.lock_vault()   # drop all secrets from RAM
        self._sync_lock_state()
        self.focus_unlock_input()
        if trigger_unlock and self.isVisible() and not self.isMinimized():
            self._schedule_auto_trigger_unlock()

    def _auto_trigger_unlock(self):
        self._cancel_auto_trigger_unlock()
        # Strictly only trigger unlock if window is visible on screen
        if not self._locked or not self.isVisible() or self.isMinimized():
            return
        pref = self.vault.settings.get("preferred_unlock", "hello")
        if pref == "hello" and hello.hello_availability() == "available":
            self._unlock_hello()
        else:
            self.focus_unlock_input()

    def toggle_or_foreground(self):
        if sys.platform != "win32":
            # no Win32 foreground checks — just toggle visibility
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self._cancel_auto_trigger_unlock()
                self._cancel_hello()
                self.hide()
                return
            self.showNormal()
            self.show()
            self.raise_()
            self.activateWindow()
            if self._locked:
                self._allow_focus_unlock = False
                self._schedule_auto_trigger_unlock()
            else:
                self.search_edit.setFocus()
                self.search_edit.selectAll()
            return
        import ctypes
        hwnd = int(self.winId())
        user32 = ctypes.windll.user32
        fg_hwnd = user32.GetForegroundWindow()

        is_fg = (fg_hwnd == hwnd) or self.isActiveWindow()
        if not is_fg:
            if fg_hwnd and user32.GetWindow(fg_hwnd, 4) == hwnd:
                is_fg = True
            elif self._hello_op is not None and self.isVisible() and not self.isMinimized():
                is_fg = True

        if self.isVisible() and not self.isMinimized() and is_fg:
            self._cancel_auto_trigger_unlock()
            self._cancel_hello()
            self.hide()
            return

        self._cancel_auto_trigger_unlock()
        self._cancel_hello()
        self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        try:
            user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        except Exception:
            pass

        if self._locked:
            self._allow_focus_unlock = False
            self._schedule_auto_trigger_unlock()
        else:
            self.search_edit.setFocus()
            self.search_edit.selectAll()

    def unlock(self):
        self.vault.unlock_vault()  # decrypt secrets into memory
        self._locked = False
        self._kb_nav = False
        self._sync_lock_state()
        self._reset_idle()
        QTimer.singleShot(0, lambda: (self.search_edit.setFocus(), self.search_edit.selectAll()))

    def _unlock_hello(self):
        self._allow_focus_unlock = False
        self._request_hello("Verify your Face, Fingerprint, or PIN to unlock DCC Authenticator", self.unlock)

    def _cancel_hello(self):
        if self._hello_timer is not None:
            self._hello_timer.stop()
            self._hello_timer = None
        if self._hello_op is not None and hasattr(self._hello_op, "cancel"):
            try:
                self._hello_op.cancel()
            except Exception:
                pass
        self._hello_op = None
        self._hello_cb = None
        self._hello_fail_cb = None
        QApplication.restoreOverrideCursor()
        central = self.centralWidget()
        if central is not None:
            central.setEnabled(True)

    def _unlock_pin(self):
        pin = self.pin_edit.text()
        if self.vault.verify_pin(pin):
            self.pin_err.setText("")
            self._cancel_hello()
            self.unlock()
        else:
            self.pin_err.setText("Wrong PIN")
            self.pin_edit.clear()
            self.focus_unlock_input()

    def _toast(self, msg):
        self.setWindowTitle(f"{APP_NAME} — {msg}")
        QTimer.singleShot(2000, lambda: self.setWindowTitle(APP_NAME))

    def _clear_secrets_from_ui(self):
        for row in self._rows.values():
            row.lbl_code.setText("••••••")
            row.refresh = lambda: None  # disable updates while locked

    def _sync_lock_state(self):
        self.lock_widget.setVisible(self._locked)
        self.main_widget.setVisible(not self._locked)
        if self._locked:
            self.pin_edit.clear()
            self.pin_err.setText("")
            if hello.hello_availability() == "available":
                self.btn_hello.setEnabled(True)
                self.btn_hello.setIcon(icon_lock("#FFFFFF", 18))
                self.btn_hello.setText(" Unlock with Windows Hello (Face / Fingerprint)")
            else:
                self.btn_hello.setEnabled(False)
                self.btn_hello.setIcon(QIcon())
                self.btn_hello.setText(" Biometric unlock unavailable — use PIN")
                if self.vault.has_pin():
                    self.pin_edit.setPlaceholderText("Enter PIN")
        else:
            self.rebuild_list()
            self.search_edit.setFocus()
            self.search_edit.selectAll()

    # ---------------- Hello (async via IAsyncOperation + QTimer poll) ----------------
    def _request_hello(self, message: str, on_success, on_failure=None, hwnd: int | None = None):
        if self._hello_cb is not None:
            return  # a verification is already pending — ignore duplicate requests
        self._hello_cb = on_success
        self._hello_fail_cb = on_failure

        # Grant unconditional foreground permission to the upcoming Windows Security / Hello dialog
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(ctypes.c_uint32(0xFFFFFFFF))
        except Exception:
            pass

        if not self._locked:
            central = self.centralWidget()
            if central is not None:
                central.setEnabled(False)   # lock UI input while waiting for Hello
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            # drop topmost on pin popups so the OS consent dialog can appear above
            for d in list(self._pin_dialogs):
                d.clear_topmost()
            log(f"hello: request_verification '{message}'")
            if hwnd is None:
                hwnd = int(self.winId()) if (self.isVisible() and not self.isMinimized()) else 0
            # Pass HWND to link dialog as modal child of MainWindow with automatic foreground focus
            self._hello_op = hello.request_verification(message, hwnd=hwnd)
        except Exception:
            log_exc("hello: request_verification raised: ")
            self._on_hello_done(False)
            return
        self._hello_timer = QTimer(self)
        self._hello_timer.setInterval(100)
        self._hello_timer.timeout.connect(self._poll_hello)
        self._hello_timer.start()

    def _poll_hello(self):
        result = hello.poll_verification(self._hello_op)
        if result is None:
            return
        self._hello_timer.stop()
        self._hello_op = None
        self._on_hello_done(result)

    def _on_hello_done(self, ok: bool):
        log(f"hello: done ok={ok} pin_dialogs={len(self._pin_dialogs)}")
        if self._hello_timer is not None:
            self._hello_timer.stop()
            self._hello_timer = None
        self._hello_op = None
        QApplication.restoreOverrideCursor()
        central = self.centralWidget()
        if central is not None:
            central.setEnabled(True)
        if ok:
            cb = self._hello_cb
            self._hello_cb = None
            self._hello_fail_cb = None
            if cb:
                cb()
        else:
            self._allow_focus_unlock = False
            cb = self._hello_fail_cb
            self._hello_cb = None
            self._hello_fail_cb = None
            if cb:
                cb()
            else:
                self._toast("Windows Hello failed or was cancelled.")
            if self._locked:
                self.focus_unlock_input()
        # re-pin pin popups AFTER any follow-up UI (e.g. PIN prompt) is done,
        # otherwise the topmost popup would cover the PIN dialog
        for d in list(self._pin_dialogs):
            d._assert_topmost()

    # ---------------- entries ----------------
    def _display_entries(self):
        """Vault order -> display order: pinned first, then the rest."""
        pinned = [e for e in self.vault.entries if e.get("pinned")]
        rest = [e for e in self.vault.entries if not e.get("pinned")]
        return pinned + rest

    def _on_search(self, text):
        self._filter = text.strip().lower()
        self.rebuild_list()
        if self._filter and self._row_list:
            self._kb_nav = True
            self._select_row(0, highlight=True)

    def rebuild_list(self, select_id: str | None = None):
        self.list_host.cancel_drag()
        while self.list_lay.count():
            w = self.list_lay.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._rows = {}
        self._row_list = []
        entries = self.vault.entries
        self.empty_lbl.setVisible(not entries)

        disp = self._display_entries()
        if self._filter:
            disp = [e for e in disp
                    if self._filter in (e.get("label", "") + " "
                                        + e.get("issuer", "") + " "
                                        + e.get("note", "")).lower()]

        density_h = ROW_H.get(self.vault.settings.get("density", "comfortable"), 68)
        show_headers = (not self._filter
                        and any(e.get("pinned") for e in entries)
                        and any(not e.get("pinned") for e in entries))
        if show_headers:
            self._rebuild_with_headers(disp, density_h)
        else:
            for e in disp:
                row = self._make_row(e, density_h)
                self.list_lay.addWidget(row)
                self._rows[e["id"]] = row
                self._row_list.append(row)

        self._sel_idx = -1
        if select_id and select_id in self._rows:
            self._select_row(
                self._row_list.index(self._rows[select_id]),
                highlight=self._kb_nav)
        elif self._row_list:
            self._sel_idx = 0
            if self._kb_nav:
                self._select_row(0, highlight=True)
        self._apply_ctrl_badges()

    def _set_ctrl_badges_visible(self, visible: bool):
        if self._ctrl_badges_visible == visible:
            return
        self._ctrl_badges_visible = visible
        self._apply_ctrl_badges()

    def _apply_ctrl_badges(self):
        for i, row in enumerate(self._row_list, start=1):
            row.set_shortcut_index(i if (self._ctrl_badges_visible and i <= 9) else None)

    def _pin_by_index(self, idx: int):
        if self._locked or not (0 <= idx < len(self._row_list)):
            return
        self._set_ctrl_badges_visible(False)
        eid = self._row_list[idx].entry["id"]
        self._pin_entry(eid)

    def _rebuild_with_headers(self, disp, density_h):
        """Insert section headers for PINNED and ALL ACCOUNTS."""
        inserted = False
        for e in disp:
            if e.get("pinned"):
                if not inserted and self.list_lay.count() == 0:
                    self.list_lay.addWidget(SectionLabel("PINNED"))
                row = self._make_row(e, density_h)
            else:
                if not inserted:
                    self.list_lay.addWidget(SectionLabel("ALL ACCOUNTS"))
                    inserted = True
                row = self._make_row(e, density_h)
            self.list_lay.addWidget(row)
            self._rows[e["id"]] = row
            self._row_list.append(row)

    def _make_row(self, e, density_h):
        row = EntryRow(e)
        row.setFixedHeight(density_h)
        row.selected.connect(self._on_row_clicked)
        row.copy_requested.connect(self._copy_entry)
        row.pin_requested.connect(self._pin_entry)
        row.edit_requested.connect(self._edit_entry)
        row.toggle_pin_requested.connect(self._toggle_pin)
        row.move_requested.connect(self._move_entry)
        row.delete_requested.connect(self._delete_entry)
        return row

    def _on_row_clicked(self, eid: str):
        if eid in self._rows:
            self._kb_nav = True
            self._select_row(self._row_list.index(self._rows[eid]), highlight=True)

    def _refresh_codes(self):
        if self._locked:
            return
        for row in self._rows.values():
            row.refresh()

    def _find_entry(self, eid):
        return self.vault.get_entry(eid)

    # ---------------- selection / keyboard ----------------
    def _select_row(self, idx, highlight: bool = True):
        n = len(self._row_list)
        if not n:
            return
        idx = max(0, min(n - 1, idx))
        if 0 <= self._sel_idx < len(self._row_list):
            self._row_list[self._sel_idx].set_selected(False)
        self._sel_idx = idx
        row = self._row_list[idx]
        row.set_selected(highlight)
        self.scroll.ensureWidgetVisible(row)

    def _typing_in_field(self, allow_search: bool = False) -> bool:
        fw = QApplication.focusWidget()
        if allow_search and fw is self.search_edit:
            return False
        return isinstance(fw, QLineEdit)

    def _move_sel(self, delta):
        if self._locked or not self._row_list:
            return
        if self._typing_in_field(allow_search=True):
            return
        if not self._kb_nav or not (0 <= self._sel_idx < len(self._row_list)):
            self._kb_nav = True
            idx = 0 if delta >= 0 else len(self._row_list) - 1
            self._select_row(idx, highlight=True)
            return
        new_idx = max(0, min(len(self._row_list) - 1, self._sel_idx + delta))
        self._select_row(new_idx, highlight=True)

    def _move_selected_entry(self, delta):
        if self._locked or self._typing_in_field(allow_search=True) or \
                not (0 <= self._sel_idx < len(self._row_list)):
            return
        self._kb_nav = True
        eid = self._row_list[self._sel_idx].entry["id"]
        self._move_entry(eid, delta)

    def _pin_selected(self):
        if self._locked or not (0 <= self._sel_idx < len(self._row_list)):
            return
        if self._typing_in_field(allow_search=True):
            return
        eid = self._row_list[self._sel_idx].entry["id"]
        self._pin_entry(eid)

    def _copy_selected(self):
        if self._locked or not (0 <= self._sel_idx < len(self._row_list)):
            return
        if self._typing_in_field(allow_search=True):
            return
        eid = self._row_list[self._sel_idx].entry["id"]
        self._copy_entry(eid, force_hello=True)

    def _activate_selected(self):
        if self._locked:
            self._unlock_pin()
            return
        self._pin_selected()

    def _toggle_pin(self, eid):
        e = self._find_entry(eid)
        if e:
            self.vault.update_entry(eid, pinned=not e.get("pinned"))
            self.rebuild_list(select_id=eid)

    def _move_entry(self, eid, delta):
        """Move within its pinned/normal group, preserving display order."""
        e = self._find_entry(eid)
        if not e:
            return
        group = [x for x in self.vault.entries
                 if bool(x.get("pinned")) == bool(e.get("pinned"))]
        ids = [x["id"] for x in group]
        try:
            i = ids.index(eid)
        except ValueError:
            return
        j = i + delta
        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]
            if e.get("pinned"):
                ordered = ids + [x["id"] for x in self.vault.entries
                                 if not x.get("pinned")]
            else:
                ordered = [x["id"] for x in self.vault.entries
                           if x.get("pinned")] + ids
            by_id = {x["id"]: x for x in self.vault.entries}
            self.vault.entries = [by_id[k] for k in ordered]
            self.vault.save()
            self.rebuild_list(select_id=eid)

    def _on_list_reordered(self, src_id: str, group_pinned: bool, new_visible_group_ids: list):
        """Apply drag-and-drop reorder in-place and defer disk encryption/write."""
        if not new_visible_group_ids:
            return
        group_indices = [
            i for i, e in enumerate(self.vault.entries)
            if bool(e.get("pinned")) == group_pinned
        ]
        visible_set = set(new_visible_group_ids)
        target_slots = [i for i in group_indices if self.vault.entries[i]["id"] in visible_set]
        if len(target_slots) != len(new_visible_group_ids):
            return
        by_id = {self.vault.entries[i]["id"]: self.vault.entries[i] for i in target_slots}
        for slot, eid in zip(target_slots, new_visible_group_ids):
            self.vault.entries[slot] = by_id[eid]

        # Sync _row_list in-place from layout without recreating row widgets
        self._row_list = [
            self.list_lay.itemAt(i).widget()
            for i in range(self.list_lay.count())
            if isinstance(self.list_lay.itemAt(i).widget(), EntryRow)
        ]
        if src_id in self._rows and self._rows[src_id] in self._row_list:
            self._sel_idx = self._row_list.index(self._rows[src_id])
        self._apply_ctrl_badges()
        self.vault.save_entries_async()

    def _pin_entry(self, eid):
        entry = self._find_entry(eid)
        if not entry:
            return
        self._set_ctrl_badges_visible(False)
        for d in self._pin_dialogs:
            if d.entry.get("id") == eid:
                d.show()
                self.hide()
                d.raise_()
                d.activateWindow()
                d._assert_topmost()
                return
        log(f"pin: open dialog for {entry.get('label')}")
        dlg = PinDialog(entry, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        # cascade offset so multiple popups never stack invisibly
        n = len(self._pin_dialogs)
        off = 40 + 24 * (n % 8)
        geo = self.geometry()
        dlg.move(geo.x() + off, geo.y() + off)
        self._pin_dialogs.append(dlg)
        dlg.finished.connect(lambda *_: self._pin_dialogs.remove(dlg)
                             if dlg in self._pin_dialogs else None)
        dlg.show()
        self.hide()
        dlg.raise_()
        dlg.activateWindow()
        dlg._assert_topmost()

    def _close_pin_dialogs(self):
        for d in list(self._pin_dialogs):
            d.close()
        self._pin_dialogs.clear()

    def _copy_entry(self, eid, force_hello: bool = False):
        entry = self._find_entry(eid)
        if entry:
            row = self._rows.get(eid)
            self.request_copy(entry,
                              on_done=lambda ok: row and ok and row.flash_copied(),
                              force_hello=force_hello)

    def request_copy(self, entry: dict, on_done=None, force_hello: bool = False):
        """Auth-gated copy to clipboard. Used by rows, shortcuts, and the PIN dialog."""
        needs_hello = force_hello or bool(self.vault.settings.get("require_hello_on_copy"))
        log(f"copy: request for {entry.get('label')} needs_hello={needs_hello}")
        if not needs_hello:
            if self._copy_code(entry) and on_done:
                on_done(True)
            return
        def _granted():
            ok = self._copy_code(entry)
            if on_done:
                on_done(ok)
        self._request_hello(
            "Verify your Face, Fingerprint, or PIN to copy TOTP code", _granted,
            lambda: self._pin_fallback_copy_entry(entry, on_done))

    def _copy_code(self, entry: dict) -> bool:
        try:
            code = totp.current_code(entry)
        except Exception:
            QMessageBox.warning(self, "Error", "Failed to generate TOTP code (invalid key).")
            return False
        QApplication.clipboard().setText(code)
        # auto-clear clipboard after 30s so the OTP doesn't linger
        QTimer.singleShot(30_000, lambda: self._clear_clipboard_if(code))
        self._reset_idle()
        return True

    def _clear_clipboard_if(self, code: str):
        cb = QApplication.clipboard()
        if cb.text() == code:
            cb.clear()

    def _verify_with_auth_mode(self, auth_mode: str, message: str, on_success, on_failure=None, parent_widget=None):
        host = parent_widget or self

        def _prompt_pin():
            if not self.vault.has_pin():
                on_success()
                return
            pin, ok = QInputDialog.getText(
                host, "Authenticate", f"{message} — enter PIN:",
                QLineEdit.Password)
            if ok and self.vault.verify_pin(pin):
                on_success()
                return
            if ok:
                QMessageBox.warning(host, "Authenticate", "Wrong PIN.")
            self._toast("Authentication failed or cancelled.")
            if on_failure:
                on_failure()

        if auth_mode == "pin" or sys.platform != "win32" or hello.hello_availability() != "available":
            _prompt_pin()
            return

        hwnd = int(parent_widget.winId()) if (parent_widget is not None and parent_widget.isVisible()) else None
        self._request_hello(message, on_success, _prompt_pin, hwnd=hwnd)

    def _verify_sensitive(self, message: str, on_success, on_failure=None):
        """Hello-gated sensitive action (edit save/delete) with PIN fallback."""
        if hello.hello_availability() != "available":
            self._verify_pin_fallback(message, on_success, on_failure)
            return
        def _granted():
            on_success()
        def _fallback():
            self._verify_pin_fallback(message, on_success, on_failure)
        self._request_hello(message, _granted, _fallback)

    def _verify_pin_fallback(self, message: str, on_success, on_failure=None):
        if self.vault.has_pin():
            pin, ok = QInputDialog.getText(
                self, "Authenticate", f"{message} — enter PIN:",
                QLineEdit.Password)
            if ok and self.vault.verify_pin(pin):
                on_success()
                return
        self._toast("Authentication failed or cancelled.")
        if on_failure:
            on_failure()

    def _pin_fallback_copy_entry(self, entry: dict, on_done=None):
        if self.vault.has_pin():
            pin, ok = QInputDialog.getText(self, "Authenticate", "Enter PIN to copy:",
                                           QLineEdit.Password)
            if ok and self.vault.verify_pin(pin):
                if self._copy_code(entry) and on_done:
                    on_done(True)
                return
        self._toast("Authentication failed — code not copied.")
        if on_done:
            on_done(False)

    def add_entry(self):
        log("add_entry: opening dialog")
        try:
            dlg = AddEntryDialog(self)
        except Exception:
            log_exc("add_entry: dialog ctor failed: ")
            self._toast("Failed to open Add key dialog — see app.log")
            return
        res = dlg.exec()
        data = dlg.result_data
        log(f"add_entry: dialog closed res={res} data={type(data).__name__}")
        if res != QDialog.Accepted or not data:
            return
        if isinstance(data, list):
            # Google Authenticator migration import — add selected accounts
            for d in data:
                self.vault.add_entry(
                    label=d.get("label", "Account"),
                    secret_b32=d.get("secret", ""),
                    issuer=d.get("issuer", ""),
                    digits=d.get("digits", 6),
                    period=d.get("period", 30),
                    algo=d.get("algo", "SHA1"),
                    note=d.get("note", ""),
                )
        else:
            # single key scanned — review/edit in the dedicated popup
            ed = EntryEditDialog(self, data=data)
            if ed.exec() != QDialog.Accepted or not ed.result_data:
                return
            d = ed.result_data
            self.vault.add_entry(
                label=d.get("label", "Account"),
                secret_b32=d.get("secret", ""),
                issuer=d.get("issuer", ""),
                digits=d.get("digits", 6),
                period=d.get("period", 30),
                algo=d.get("algo", "SHA1"),
                note=d.get("note", ""),
            )
        self.rebuild_list()

    def _edit_entry(self, eid):
        e = self._find_entry(eid)
        if not e:
            return
        dlg = EntryEditDialog(
            self, entry=e,
            on_delete=lambda: self._remove_entry(eid),
            verify=self._verify_sensitive)
        if dlg.exec() == QDialog.Accepted and dlg.result_data:
            d = dlg.result_data
            self.vault.update_entry(eid, **{k: d[k] for k in
                ("label", "issuer", "secret", "digits", "period", "algo", "note") if k in d})
            self.rebuild_list(select_id=eid)

    def _delete_entry(self, eid):
        e = self._find_entry(eid)
        if not e:
            return
        r = QMessageBox.question(self, "Delete key",
                                 f"Delete '{e.get('label')}'? This cannot be undone.",
                                 QMessageBox.Yes | QMessageBox.No)
        if r == QMessageBox.Yes:
            self._remove_entry(eid)

    def _remove_entry(self, eid):
        self.vault.remove_entry(eid)
        self.rebuild_list()

    def apply_appearance(self):
        """Re-apply theme + density after settings change."""
        app = QApplication.instance()
        theme.apply_theme(app, self.vault.settings.get("theme", "dark"))
        apply_window_theme(self)
        self._refresh_theme_icons()
        if not self._locked:
            self.rebuild_list()

    def open_settings(self):
        dlg = SettingsDialog(self.vault, self, verify=self._verify_with_auth_mode)
        if dlg.exec() == QDialog.Accepted:
            self.apply_appearance()
            self._reset_idle()

    def show_about(self):
        AboutDialog(self).exec()

    # ---------------- idle / activity ----------------
    def _reset_idle(self):
        sec = int(self.vault.settings.get("auto_lock_seconds", 300))
        if sec > 0 and not self._locked:
            self._idle_timer.start(sec * 1000)
        else:
            self._idle_timer.stop()

    def _auto_lock(self):
        if not self._locked:
            self.lock()

    def notify_activity(self):
        self._reset_idle()
