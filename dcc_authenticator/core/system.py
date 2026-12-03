"""System integration: autostart (per-OS) and global hotkey (Windows-only for now)."""
import os
import sys
import ctypes
from ctypes import wintypes
from PySide6.QtCore import QObject, Signal, QAbstractNativeEventFilter

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

RUN_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "DCCAuthenticator"
APP_ID = "com.dongcatchay.dccauthenticator"

HOTKEY_PRESETS = [
    "Ctrl+Alt+A",
    "Ctrl+Shift+D",
    "Ctrl+Alt+D",
    "Win+Alt+A",
    "Disabled",
]

# Win32 Hotkey modifiers
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

# Virtual key code mapping
VK_MAP = {
    "A": 0x41, "B": 0x42, "C": 0x43, "D": 0x44, "E": 0x45, "F": 0x46,
    "G": 0x47, "H": 0x48, "I": 0x49, "J": 0x4A, "K": 0x4B, "L": 0x4C,
    "M": 0x4D, "N": 0x4E, "O": 0x4F, "P": 0x50, "Q": 0x51, "R": 0x52,
    "S": 0x53, "T": 0x54, "U": 0x55, "V": 0x56, "W": 0x57, "X": 0x58,
    "Y": 0x59, "Z": 0x5A,
    "0": 0x30, "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34,
    "5": 0x35, "6": 0x36, "7": 0x37, "8": 0x38, "9": 0x39,
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74,
    "F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79,
    "F11": 0x7A, "F12": 0x7B,
    "SPACE": 0x20,
}


def _app_argv() -> list:
    """Command line (argv list) that launches this app."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    # Running from python source — run as a module from the project root
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [sys.executable, "-m", "dcc_authenticator.main"]


def _get_app_launch_command() -> str:
    """Return the exact command line string to launch this app."""
    if IS_WINDOWS:
        argv = _app_argv()
        return " ".join(f'"{a}"' if " " in a else a for a in argv)
    return " ".join(_app_argv())


def _autostart_files() -> tuple:
    """(plist_or_desktop_path, is_plist) for the current OS."""
    home = os.path.expanduser("~")
    if IS_MACOS:
        return (os.path.join(home, "Library", "LaunchAgents",
                             f"{APP_ID}.plist"), True)
    # Linux & other freedesktop systems
    cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    return (os.path.join(cfg, "autostart", "dcc-authenticator.desktop"), False)


def is_autostart_enabled() -> bool:
    """Check whether the app launches at login."""
    if IS_WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_READ
            ) as key:
                val, _ = winreg.QueryValueEx(key, APP_REG_NAME)
                return bool(val)
        except Exception:
            return False
    path, _ = _autostart_files()
    return os.path.exists(path)


def set_autostart(enable: bool) -> bool:
    """Enable/disable launch-at-login for the current user."""
    if IS_WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enable:
                    cmd = _get_app_launch_command()
                    winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, APP_REG_NAME)
                    except FileNotFoundError:
                        pass
            return True
        except Exception as ex:
            from .log import log
            log(f"autostart error: {ex}")
            return False

    path, is_plist = _autostart_files()
    try:
        if enable:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            argv = _app_argv()
            if is_plist:
                args_xml = "".join(f"\t\t<string>{a}</string>\n" for a in argv)
                content = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0">\n<dict>\n'
                    f"\t<key>Label</key>\n\t<string>{APP_ID}</string>\n"
                    "\t<key>ProgramArguments</key>\n\t<array>\n"
                    f"{args_xml}\t</array>\n"
                    "\t<key>RunAtLoad</key>\n\t<true/>\n"
                    "</dict>\n</plist>\n")
            else:
                exec_line = " ".join(
                    f'"{a}"' if " " in a else a for a in argv)
                content = (
                    "[Desktop Entry]\n"
                    "Type=Application\n"
                    "Name=DCC Authenticator\n"
                    "Comment=TOTP authenticator\n"
                    f"Exec={exec_line}\n"
                    "Terminal=false\n"
                    "X-GNOME-Autostart-enabled=true\n")
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            try:
                os.chmod(path, 0o644)
            except OSError:
                pass
        else:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
        return True
    except Exception as ex:
        from .log import log
        log(f"autostart error: {ex}")
        return False


def hotkeys_supported() -> bool:
    """Global hotkey is currently implemented for Windows only."""
    return IS_WINDOWS


def parse_hotkey_string(combo: str):
    """
    Parse a combo string like 'Ctrl+Alt+A' into (modifiers, vk_code).
    Returns (None, None) if combo is invalid or 'Disabled'.
    """
    if not combo or combo.strip().lower() == "disabled":
        return None, None

    tokens = [t.strip().upper() for t in combo.split("+") if t.strip()]
    if not tokens:
        return None, None

    mods = MOD_NOREPEAT
    key = tokens[-1]
    mod_tokens = tokens[:-1]

    for m in mod_tokens:
        if m in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif m == "ALT":
            mods |= MOD_ALT
        elif m == "SHIFT":
            mods |= MOD_SHIFT
        elif m in ("WIN", "WINDOWS", "SUPER"):
            mods |= MOD_WIN
        else:
            return None, None

    vk = VK_MAP.get(key)
    if vk is None:
        return None, None

    return mods, vk


class _NativeHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, on_triggered):
        super().__init__()
        self.hotkey_id = hotkey_id
        self.on_triggered = on_triggered

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self.hotkey_id:
                    if self.on_triggered:
                        self.on_triggered()
                    return True, 0
            except Exception:
                pass
        return False, 0


class HotKeyManager(QObject):
    """Manages application-wide global hotkey via Win32 RegisterHotKey."""
    triggered = Signal()

    _HOTKEY_ID = 0xDCC1

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_combo = "Disabled"
        self._is_registered = False
        self._filter = None
        self._hwnd = None

    def initialize(self, qapp, hwnd=None):
        """Install native event filter on QApplication."""
        self._hwnd = hwnd
        self._filter = _NativeHotkeyFilter(self._HOTKEY_ID, self.triggered.emit)
        qapp.installNativeEventFilter(self._filter)

    def current_combo(self) -> str:
        return self._current_combo

    def register(self, combo: str) -> bool:
        """Register or switch to a new hotkey."""
        self.unregister()
        self._current_combo = combo

        if sys.platform != "win32":
            return False

        mods, vk = parse_hotkey_string(combo)
        if mods is None or vk is None:
            return True  # 'Disabled' is considered a success

        try:
            h_val = ctypes.c_void_p(self._hwnd) if self._hwnd else None
            res = ctypes.windll.user32.RegisterHotKey(h_val, self._HOTKEY_ID, mods, vk)
            self._is_registered = bool(res)
            return self._is_registered
        except Exception:
            self._is_registered = False
            return False

    def unregister(self):
        """Unregister the currently active hotkey."""
        if sys.platform == "win32" and self._is_registered:
            try:
                h_val = ctypes.c_void_p(self._hwnd) if self._hwnd else None
                ctypes.windll.user32.UnregisterHotKey(h_val, self._HOTKEY_ID)
            except Exception:
                pass
            self._is_registered = False


GUID_HELLO_FACE = "{8AF662BF-65A0-4D0A-A540-A338A999D36F}"
GUID_HELLO_FINGERPRINT = "{BEC09223-B018-416D-A0AC-523971B639F5}"
GUID_HELLO_PIN = "{D6886603-9D2F-4EB2-B667-1971041FA96B}"


def get_current_user_sid() -> str:
    """Detect current user's Windows Security Identifier (SID)."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI",
        ) as k:
            sid, _ = winreg.QueryValueEx(k, "LastLoggedOnUserSID")
            if sid:
                return str(sid).strip()
    except Exception:
        pass
    try:
        import subprocess
        out = subprocess.check_output("whoami /user", shell=True, text=True)
        for line in out.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[-1].startswith("S-1-5-"):
                return parts[-1]
    except Exception:
        pass
    return ""


def set_windows_hello_default_provider(provider: str = "face", hwnd: int = 0) -> bool:
    """Request UAC elevation to set Windows Hello default provider in HKLM LogonUI UserTile.
    provider can be 'face' or 'fingerprint' or 'pin'."""
    if sys.platform != "win32":
        return False
    guid_map = {
        "face": GUID_HELLO_FACE,
        "fingerprint": GUID_HELLO_FINGERPRINT,
        "pin": GUID_HELLO_PIN,
    }
    target_guid = guid_map.get(provider.lower(), GUID_HELLO_FACE)
    sid = get_current_user_sid()
    if not sid:
        return False

    cmd_args = (
        f'/c reg add "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Authentication\\LogonUI\\UserTile" '
        f'/v "{sid}" /t REG_SZ /d "{target_guid}" /f && '
        f'reg add "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Authentication\\LogonUI" '
        f'/v "LastLoggedOnProvider" /t REG_SZ /d "{target_guid}" /f'
    )

    try:
        parent_hwnd = ctypes.c_void_p(hwnd) if hwnd else None
        ret = ctypes.windll.shell32.ShellExecuteW(
            parent_hwnd, "runas", "cmd.exe", cmd_args, None, 0
        )
        return ret > 32
    except Exception:
        return False


def get_windows_hello_default_provider() -> str:
    """Returns 'face', 'fingerprint', or 'pin' based on current HKLM LogonUI UserTile."""
    if sys.platform != "win32":
        return "pin"
    sid = get_current_user_sid()
    if not sid:
        return "pin"
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI\UserTile",
        ) as k:
            val, _ = winreg.QueryValueEx(k, sid)
            val = str(val).strip().upper()
            if val == GUID_HELLO_FACE.upper():
                return "face"
            elif val == GUID_HELLO_FINGERPRINT.upper():
                return "fingerprint"
            elif val == GUID_HELLO_PIN.upper():
                return "pin"
    except Exception:
        pass
    return "pin"


