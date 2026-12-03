"""Design tokens + app-wide stylesheet (dark default, light, follow-system)."""
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QStyleHints
from PySide6.QtWidgets import QApplication

# design tokens from dcc_authenticator_ui_ux_redesign.md §3.1
PALETTES = {
    "dark": {
        "bg_window": "#141619", "bg_surface": "#1C1F24",
        "bg_surface_hover": "#23272E", "bg_input": "#1C1F24",
        "border": "#2A2E35", "accent": "#2563EB", "accent_hover": "#1D4ED8",
        "accent_fg": "#FFFFFF", "text_primary": "#F3F4F6",
        "text_secondary": "#9CA3AF", "text_note": "#60A5FA",
        "timer_safe": "#10B981", "timer_warn": "#F59E0B",
        "timer_urgent": "#EF4444", "danger": "#EF4444",
        "scrollbar": "#2A2E35", "menu_bg": "#1C1F24",
        "disabled": "#525866",
    },
    "light": {
        "bg_window": "#F5F6F8", "bg_surface": "#FFFFFF",
        "bg_surface_hover": "#F0F2F5", "bg_input": "#FFFFFF",
        "border": "#E2E5EA", "accent": "#2563EB", "accent_hover": "#1D4ED8",
        "accent_fg": "#FFFFFF", "text_primary": "#141619",
        "text_secondary": "#525866", "text_note": "#2563EB",
        "timer_safe": "#059669", "timer_warn": "#D97706",
        "timer_urgent": "#DC2626", "danger": "#DC2626",
        "scrollbar": "#D0D4DA", "menu_bg": "#FFFFFF",
        "disabled": "#9CA3AF",
    },
}

_current = "dark"


def asset_path(name: str) -> str:
    """Path to a bundled asset (works frozen via _MEIPASS and in dev)."""
    import os
    base = getattr(sys, "_MEIPASS", None)
    roots = [os.path.join(base, "dcc_authenticator", "assets")] if base else []
    roots.append(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets"))
    for r in roots:
        p = os.path.join(r, name)
        if os.path.exists(p):
            return p
    return ""


def system_prefers_dark() -> bool:
    try:
        hints = QApplication.styleHints()
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return True


def resolve_mode(setting: str) -> str:
    """'dark' | 'light' | 'system' -> concrete 'dark' | 'light'."""
    if setting == "light":
        return "light"
    if setting == "system":
        return "dark" if system_prefers_dark() else "light"
    return "dark"


def tokens(mode: str = None) -> dict:
    return PALETTES[mode or _current]


def current_mode() -> str:
    return _current


def set_mode(mode: str):
    global _current
    _current = mode if mode in PALETTES else "dark"


def apply_window_theme(widget):
    """Apply Windows 11 immersive dark/light title bar to a top-level window."""
    if sys.platform != "win32" or widget is None:
        return
    try:
        import ctypes
        from ctypes import byref, c_int
        hwnd = int(widget.winId())
        is_dark = 1 if _current == "dark" else 0
        dwm = ctypes.windll.dwmapi
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Win11 / Win10 20H1+), fallback 19
        res = dwm.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 20, byref(c_int(is_dark)), 4)
        if res != 0:
            dwm.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), 19, byref(c_int(is_dark)), 4)
    except Exception:
        pass


def build_stylesheet(t: dict) -> str:
    return f"""
    QMainWindow, QDialog {{ background:{t['bg_window']}; color:{t['text_primary']}; }}
    QWidget {{ color:{t['text_primary']}; font-family:'Segoe UI Variable', 'Segoe UI'; }}
    QLabel {{ background:transparent; }}
    QLabel#title {{ font-size:18px; font-weight:700; }}
    QLabel#hint {{ color:{t['text_secondary']}; }}
    QLabel#error {{ color:{t['danger']}; }}
    QLabel#ok {{ color:{t['timer_safe']}; }}

    QPushButton {{
        background:{t['bg_surface']}; color:{t['text_primary']};
        border:1px solid {t['border']}; border-radius:7px;
        padding:6px 14px; min-height:20px; font-size:13px;
    }}
    QPushButton:hover {{ background:{t['bg_surface_hover']}; border-color:{t['text_secondary']}; }}
    QPushButton:disabled {{ color:{t['disabled']}; border-color:{t['border']}; }}
    QPushButton#primary {{
        background:{t['accent']}; color:{t['accent_fg']}; border:none;
        border-radius:7px; font-weight:600; padding:6px 16px;
    }}
    QPushButton#primary:hover {{ background:{t['accent_hover']}; }}
    QPushButton#primary:disabled {{ background:{t['disabled']}; }}
    QPushButton#danger {{ color:{t['danger']}; }}
    QPushButton#danger:hover {{ border-color:{t['danger']}; }}
    QPushButton#icon_btn {{
        background:{t['bg_surface']}; border:1px solid {t['border']};
        border-radius:7px; padding:0px; min-height:0px;
    }}
    QPushButton#icon_btn:hover {{
        background:{t['bg_surface_hover']}; border-color:{t['text_secondary']};
    }}

    QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {{
        background:{t['bg_input']}; color:{t['text_primary']};
        border:1px solid {t['border']}; border-radius:7px; padding:6px 10px;
        selection-background-color:{t['accent']};
    }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color:{t['accent']}; }}

    QToolButton {{
        background:transparent; border:none; border-radius:6px;
        color:{t['text_secondary']}; padding:4px;
    }}
    QToolButton:hover {{ background:{t['bg_surface_hover']}; color:{t['text_primary']}; }}
    QToolButton:checked {{ color:{t['accent']}; }}
    QToolButton#row_action {{
        background:transparent; border:none; border-radius:6px; padding:4px;
    }}
    QToolButton#row_action:hover {{ background:{t['bg_surface_hover']}; }}
    QToolButton#row_action::menu-indicator {{ image:none; width:0px; }}

    QMenu {{
        background:{t['menu_bg']}; color:{t['text_primary']};
        border:1px solid {t['border']}; border-radius:8px; padding:4px;
    }}
    QMenu::item {{ padding:7px 24px 7px 12px; border-radius:4px; }}
    QMenu::item:selected {{ background:{t['accent']}; color:{t['accent_fg']}; }}
    QMenu::separator {{ height:1px; background:{t['border']}; margin:4px 8px; }}

    QTabWidget::pane {{ border:none; border-top:1px solid {t['border']}; top:-1px; }}
    QTabBar::tab {{
        background:transparent; color:{t['text_secondary']};
        padding:10px 28px; border:none;
        border-bottom:2px solid transparent;
        font-size:13px; font-weight:500;
    }}
    QTabBar::tab:hover:!selected {{ color:{t['text_primary']}; }}
    QTabBar::tab:selected {{
        color:{t['text_primary']}; font-weight:600;
        border-bottom:2px solid {t['accent']};
    }}

    QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{
        border:none; background:transparent;
    }}
    QScrollBar:vertical {{
        background:transparent; width:8px; margin:0;
    }}
    QScrollBar::handle:vertical {{
        background:{t['scrollbar']}; border-radius:4px; min-height:30px;
    }}
    QScrollBar::handle:vertical:hover {{ background:{t['text_secondary']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QScrollBar:horizontal {{ height:8px; background:transparent; }}
    QScrollBar::handle:horizontal {{
        background:{t['scrollbar']}; border-radius:4px; min-width:30px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}

    QCheckBox {{ spacing:6px; }}
    QCheckBox::indicator {{
        width:15px; height:15px; border:1px solid {t['border']};
        border-radius:4px; background:{t['bg_input']};
    }}
    QCheckBox::indicator:checked {{
        background:{t['accent']}; border-color:{t['accent']};
    }}

    QProgressBar {{
        background:{t['border']}; border:none; border-radius:2px;
        text-align:center; max-height:4px;
    }}
    QProgressBar::chunk {{ background:{t['accent']}; border-radius:2px; }}

    QToolTip {{
        background:{t['menu_bg']}; color:{t['text_primary']};
        border:1px solid {t['border']}; border-radius:4px; padding:4px 8px;
    }}
    """


def apply_theme(app: QApplication, setting: str) -> str:
    """Resolve setting -> concrete mode, apply stylesheet, return mode."""
    mode = resolve_mode(setting)
    set_mode(mode)
    app.setStyleSheet(build_stylesheet(PALETTES[mode]))
    return mode
