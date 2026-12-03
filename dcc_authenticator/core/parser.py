"""Parse otpauth:// URIs and raw base32 keys; decode QR images and screenshots."""
import re
import base64
import urllib.parse


def parse_otpauth(uri: str) -> dict | None:
    uri = uri.strip()
    if not uri.lower().startswith("otpauth://"):
        return None
    try:
        p = urllib.parse.urlparse(uri)
        parts = [seg for seg in p.path.split("/") if seg]
        label = urllib.parse.unquote(parts[0]) if parts else ""
        if ":" in label:
            issuer, account = label.split(":", 1)
        else:
            issuer, account = "", label
        q = urllib.parse.parse_qs(p.query)
        secret = q.get("secret", [""])[0]
        digits = int(q.get("digits", ["6"])[0])
        period = int(q.get("period", ["30"])[0])
        algo = q.get("algorithm", ["SHA1"])[0].upper()
        return {
            "issuer": issuer,
            "label": account or label or "Account",
            "secret": normalize_secret(secret),
            "digits": digits,
            "period": period,
            "algo": algo if algo in ("SHA1", "SHA256", "SHA512") else "SHA1",
        }
    except Exception:
        return None


def normalize_secret(secret: str) -> str:
    s = re.sub(r"[^A-Za-z2-7]", "", secret.upper())
    # add padding
    pad = (-len(s)) % 8
    s += "=" * pad
    # validate
    base64.b32decode(s, casefold=False)
    return s.rstrip("=")


def parse_any(text: str) -> dict | None:
    """Try otpauth URI then raw base32 secret."""
    text = text.strip()
    r = parse_otpauth(text)
    if r:
        return r
    # raw secret possibly embedded in text
    m = re.search(r"\b([A-Z2-7]{16,})={0,6}\b", text.upper().replace(" ", ""))
    if m:
        try:
            sec = normalize_secret(m.group(1))
            return {"issuer": "", "label": "Account", "secret": sec,
                    "digits": 6, "period": 30, "algo": "SHA1"}
        except Exception:
            return None
    return None


# ---------------- otpauth-migration (Google Authenticator export) ----------------

def _read_varint(buf: bytes, i: int):
    shift = 0
    result = 0
    while True:
        b = buf[i]; i += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, i
        shift += 7


def _pb_fields(buf: bytes):
    """Yield (field_number, wire_type, value) for a protobuf message."""
    i = 0
    n = len(buf)
    while i < n:
        try:
            tag, i = _read_varint(buf, i)
        except IndexError:
            break
        fn, wt = tag >> 3, tag & 7
        try:
            if wt == 0:
                val, i = _read_varint(buf, i)
            elif wt == 2:
                ln, i = _read_varint(buf, i)
                val = buf[i:i + ln]; i += ln
            elif wt == 5:
                val = buf[i:i + 4]; i += 4
            elif wt == 1:
                val = buf[i:i + 8]; i += 8
            else:
                break
        except IndexError:
            break
        yield fn, wt, val


_ALGO_MAP = {1: "SHA1", 2: "SHA256", 3: "SHA512"}
_DIGITS_MAP = {1: 6, 2: 8}


def _migration_secret(raw: bytes) -> str:
    """Secret field is ALWAYS raw key bytes per the migration spec — even if
    those bytes happen to be ASCII that looks like base32 text (some sites use
    ASCII keys). Treating them as base32 text corrupts the key."""
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def parse_migration(text: str) -> list[dict]:
    """Decode otpauth-migration://offline?data=... -> list of entry dicts."""
    text = text.strip()
    if not text.lower().startswith("otpauth-migration://"):
        return []
    try:
        p = urllib.parse.urlparse(text)
        q = urllib.parse.parse_qs(p.query)
        data_b64 = q.get("data", [""])[0]
        blob = base64.urlsafe_b64decode(data_b64 + "=" * (-len(data_b64) % 4))
    except Exception:
        return []

    out = []
    for fn, wt, val in _pb_fields(blob):
        if fn != 1 or wt != 2:
            continue  # only field 1 = repeated OtpParameters
        params = {}
        for f2, w2, v2 in _pb_fields(val):
            params[f2] = v2
        secret_raw = params.get(1)
        if not secret_raw or not isinstance(secret_raw, (bytes, bytearray)):
            continue
        name = params.get(2, b"").decode("utf-8", "replace") if isinstance(params.get(2), (bytes, bytearray)) else ""
        issuer = params.get(3, b"").decode("utf-8", "replace") if isinstance(params.get(3), (bytes, bytearray)) else ""
        # skip HOTP (type=1) — needs counter, unsupported
        otype = params.get(6, 2)
        if isinstance(otype, int) and otype == 1:
            continue
        # name often contains "issuer:account"
        account = name
        if ":" in name:
            pre, account = name.split(":", 1)
            if not issuer:
                issuer = pre
        algo = _ALGO_MAP.get(params.get(4), "SHA1")
        digits = _DIGITS_MAP.get(params.get(5), 6)
        try:
            secret = _migration_secret(bytes(secret_raw))
        except Exception:
            continue
        out.append({
            "issuer": issuer,
            "label": account or name or issuer or "Account",
            "secret": secret,
            "digits": digits,
            "period": 30,
            "algo": algo,
        })
    return out


def decode_qr_from_image(image_path: str) -> str | None:
    """Decode first QR code found in image file. Returns raw text."""
    import cv2
    img = cv2.imread(image_path)
    if img is None:
        return None
    return _decode_img(img)


def _decode_img(img) -> str | None:
    import cv2
    detector = cv2.QRCodeDetector()
    data, _, _ = detector.detectAndDecode(img)
    if data:
        return data
    # try multi-QR
    try:
        ok, decoded, _, _ = detector.detectAndDecodeMulti(img)
        if ok:
            for d in decoded:
                if d:
                    return d
    except Exception:
        pass
    return None


def decode_qr_from_bytes(data: bytes) -> str | None:
    """Decode first QR code from raw image bytes (PNG/JPEG)."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    return _decode_img(img)


def decode_qr_from_pil(pil_img) -> str | None:
    import cv2
    import numpy as np
    arr = cv2.cvtColor(np.array(pil_img.convert("RGB")), cv2.COLOR_RGB2BGR)
    return _decode_img(arr)
