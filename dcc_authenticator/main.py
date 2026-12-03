"""DCC Authenticator — entry point. Runs Qt UI + system tray icon."""
import sys
import os
import threading
import traceback

from dcc_authenticator.core.log import log, log_exc

# log uncaught exceptions — the windowed exe has no console to show them
sys.excepthook = lambda t, v, tb: (
    log(f"FATAL {t.__name__}: {v}"), traceback.print_exception(t, v, tb))
threading.excepthook = lambda a: log(
    f"THREAD-EXC {a.exc_type.__name__}: {a.exc_value}")

# Ensure project root is importable so `dcc_authenticator` package resolves
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QObject, QEvent, Qt, QTimer, QLockFile
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPolygon
from PySide6.QtCore import QPoint

from dcc_authenticator.core.vault import Vault, APP_DIR
from dcc_authenticator.core.crypto import ICON_PATH
from dcc_authenticator.core import hello
from dcc_authenticator.ui.main_window import MainWindow
from dcc_authenticator.ui.theme import asset_path


def make_icon() -> QIcon:
    """Window title bar & app icon from bundled brand assets, with drawn fallback."""
    for name in ("tray_icon_dcc.ico", "app_icon_dcc_mark_only.png", "app_icon_dcc.ico", "app_icon_dcc.png", "icon.ico"):
        p = asset_path(name)
        if p:
            ic = QIcon(p)
            if not ic.isNull():
                return ic
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#2b579a"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 12, 12)
    p.setBrush(QColor("#ffffff"))
    # keyhole
    p.drawEllipse(24, 16, 16, 16)
    p.drawPolygon(QPolygon([
        QPoint(28, 30), QPoint(36, 30), QPoint(32, 50),
    ]))
    p.end()
    return QIcon(pm)


class ActivityFilter(QObject):
    def __init__(self, window):
        super().__init__()
        self.window = window

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.MouseButtonPress, QEvent.KeyPress,
                            QEvent.Wheel):
            self.window.notify_activity()
        return False


def main():
    log("=== app start ===")

    # Air-gap / Strict Offline Enforcement
    # DCC Authenticator operates entirely locally. Network access is permanently disabled.
    try:
        import socket
        def _offline_block(*args, **kwargs):
            raise PermissionError("DCC Authenticator is strictly offline. Network access is permanently disabled.")
        socket.socket = _offline_block
        socket.create_connection = _offline_block
        socket.getaddrinfo = _offline_block
    except Exception as ex:
        log(f"offline guard error: {ex}")

    app = QApplication(sys.argv)
    # capture Qt warnings/fatals (invisible in windowed exe)
    try:
        from PySide6.QtCore import qInstallMessageHandler, QtMsgType
        def _qt_msg(mode, ctx, msg):
            if mode != QtMsgType.QtDebugMsg:
                log(f"QT[{int(mode)}] {msg}")
        qInstallMessageHandler(_qt_msg)
    except Exception:
        pass
    app.setQuitOnLastWindowClosed(False)  # keep running in tray
    app.setApplicationName("DCC Authenticator")
    app_icon = make_icon()
    app.setWindowIcon(app_icon)

    vault = Vault()

    # single instance — prevent two vaults racing on vault.bin
    lockfile = QLockFile(os.path.join(APP_DIR, "app.lock"))
    if not lockfile.tryLock(100):
        QMessageBox.warning(None, "DCC Authenticator",
                            "The app is already running in another window.")
        return

    # system integrations: autostart & global hotkey
    from dcc_authenticator.core.system import HotKeyManager, is_autostart_enabled, set_autostart
    hotkey_mgr = HotKeyManager()
    hotkey_mgr.initialize(app)

    if vault.settings.get("start_with_windows"):
        if not is_autostart_enabled():
            set_autostart(True)
    elif is_autostart_enabled():
        set_autostart(False)

    win = MainWindow(vault, hotkey_mgr=hotkey_mgr)
    win.setWindowIcon(app_icon)

    cur_hk = vault.settings.get("global_hotkey", "Ctrl+Alt+A")
    hotkey_mgr.register(cur_hk)
    app.aboutToQuit.connect(hotkey_mgr.unregister)

    filt = ActivityFilter(win)
    app.installEventFilter(filt)

    # ---------- tray (best effort — app still runs if no tray backend) ----------
    try:
        import pystray
        from PIL import Image
    except Exception as ex:
        log(f"tray unavailable: {ex}")
        pystray = None

    if pystray is not None:
        def pil_icon():
            p = asset_path("tray_icon_dcc.ico") or asset_path("app_icon_dcc.ico")
            if p:
                try:
                    return Image.open(p).convert("RGBA").resize((64, 64))
                except Exception:
                    pass
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            from PIL import ImageDraw
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([4, 4, 60, 60], radius=14, fill=(43, 87, 154, 255))
            d.ellipse([24, 16, 40, 32], fill=(255, 255, 255, 255))
            d.polygon([(28, 30), (36, 30), (32, 50)], fill=(255, 255, 255, 255))
            return img

        # pystray menu callbacks run on the pystray thread — marshal everything
        # onto the Qt GUI thread via QTimer.singleShot(context=win/app)
        def _tray_open():
            win.show(); win.raise_(); win.activateWindow()
            QTimer.singleShot(100, win.focus_unlock_input)

        def _tray_lock():
            if not win.is_locked():
                win.lock()

        def _tray_add():
            win.show(); win.raise_(); win.activateWindow()
            if not win.is_locked():
                win.add_entry()

        def tray_open(icon, item):
            log("tray: Open")
            QTimer.singleShot(0, win, _tray_open)

        def tray_lock(icon, item):
            log("tray: Lock")
            QTimer.singleShot(0, win, _tray_lock)

        def tray_add(icon, item):
            log("tray: Add key")
            QTimer.singleShot(0, win, _tray_add)

        def tray_quit(icon, item):
            log("tray: Quit clicked")
            # context=app -> quit runs on the GUI thread. Do NOT call icon.stop()
            # here (this callback is on the pystray thread — stop() deadlocks on
            # itself). The tray thread is a daemon, so it dies with the process.
            QTimer.singleShot(0, app, app.quit)
            # hard-exit fallback in case the Qt loop is stuck (e.g. hidden modal)
            def _hard_exit():
                log("hard-exit fallback fired")
                os._exit(0)
            threading.Timer(1.0, _hard_exit).start()

        menu = pystray.Menu(
            pystray.MenuItem("Open / Show", tray_open, default=True),
            pystray.MenuItem("Lock now", tray_lock),
            pystray.MenuItem("Add key", tray_add),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", tray_quit),
        )
        tray = pystray.Icon("dcc_auth", pil_icon(), "DCC Authenticator", menu)

        # run pystray in its own thread (may fail on headless Linux — non-fatal)
        try:
            threading.Thread(target=tray.run, daemon=True).start()
        except Exception as ex:
            log(f"tray run failed: {ex}")

    # show window on start (unlocked state depends on lock)
    win.show()

    # exclude window from screenshots/screen capture (Win10 2004+)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.SetWindowDisplayAffinity(int(win.winId()), 0x11)
        except Exception:
            pass

    # status hint
    avail = hello.hello_availability()
    if avail == "available":
        win._toast("Biometric sign-in is ready")
    elif not vault.has_pin():
        win._toast("No PIN set — open Settings to secure your vault")

    rc = app.exec()
    log("=== app exec returned ===")
    sys.exit(rc)


if __name__ == "__main__":
    main()
