"""Tiny file logger for debugging the windowed exe (no console output)."""
import os
import time
import traceback

from .crypto import APP_DIR

LOG_PATH = os.path.join(APP_DIR, "app.log")
_MAX_BYTES = 512 * 1024


def log(msg: str):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > _MAX_BYTES:
            os.replace(LOG_PATH, LOG_PATH + ".1")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def log_exc(prefix: str = ""):
    log(prefix + traceback.format_exc().replace("\n", " | "))
