"""Password-encrypted backup export/import.

Format: base64( salt(16) + Fernet token ).
Key = PBKDF2-HMAC-SHA256(password, salt, 200k iters) -> Fernet (AES-128-CBC + HMAC).
Independent of Windows DPAPI so backups work across machines/users.
"""
import json
import base64
import secrets

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

MAGIC = b"DCCAUTH1"
_ITERATIONS = 200_000


def _derive_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                     salt=salt, iterations=_ITERATIONS)
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def export_backup(vault, path: str, password: str):
    payload = json.dumps({
        "version": 1,
        "entries": vault.entries,
        "pin_salt": vault.pin_salt,
        "pin_hash": vault.pin_hash,
        "settings": vault.settings,
    }).encode("utf-8")
    salt = secrets.token_bytes(16)
    token = Fernet(_derive_key(password, salt)).encrypt(payload)
    blob = MAGIC + salt + token
    with open(path, "wb") as f:
        f.write(base64.b64encode(blob))


def import_backup(path: str, password: str) -> dict:
    """Returns dict with entries/pin/settings. Raises ValueError on bad file/password."""
    try:
        blob = base64.b64decode(open(path, "rb").read())
    except Exception:
        raise ValueError("Invalid backup file")
    if not blob.startswith(MAGIC):
        raise ValueError("Not a DCC Authenticator backup file")
    salt, token = blob[len(MAGIC):len(MAGIC) + 16], blob[len(MAGIC) + 16:]
    try:
        data = Fernet(_derive_key(password, salt)).decrypt(token)
    except InvalidToken:
        raise ValueError("Wrong password or corrupted file")
    obj = json.loads(data)
    if obj.get("version") != 1:
        raise ValueError("Unsupported backup version")
    return obj
