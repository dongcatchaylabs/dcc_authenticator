"""TOTP generation via pyotp."""
import pyotp


def entry_to_totp(entry: dict) -> pyotp.TOTP:
    kwargs = {}
    if entry.get("digits"):
        kwargs["digits"] = entry["digits"]
    if entry.get("period"):
        kwargs["interval"] = entry["period"]
    algo = (entry.get("algo") or "SHA1").upper()
    if algo in ("SHA256", "SHA512"):
        kwargs["digest"] = getattr(__import__("hashlib"), algo)
    return pyotp.TOTP(entry["secret"], **kwargs)


def current_code(entry: dict) -> str:
    return entry_to_totp(entry).now()


def seconds_remaining(entry: dict) -> int:
    period = int(entry.get("period", 30))
    import time
    return period - int(time.time()) % period
