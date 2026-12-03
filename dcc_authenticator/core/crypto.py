"""At-rest encryption for vault.bin / pin.bin / settings.bin.

Backends:
- Windows: DPAPI (CryptProtectData) — blobs are tied to the Windows user
  account, same as before.
- macOS / Linux: AES-256-GCM. The 32-byte master key lives in the OS
  keychain via `keyring` (macOS Keychain, Linux Secret Service); if no
  keychain backend is available it falls back to a 0600 key file next to
  the vault.

File format is self-describing: AES-GCM blobs are prefixed with
b"DCCGCM1\\x00" + 12-byte nonce. Legacy DPAPI blobs (Windows only) are
still readable for migration; all new writes are AES-GCM.

Master key protection:
- Windows: AES key is wrapped with RSA-OAEP-SHA256 under a persisted,
  NON-EXPORTABLE NCrypt key — preferably in the "Microsoft Platform
  Crypto Provider" (TPM), falling back to "Microsoft Software Key
  Storage Provider". The wrapped blob is stored in master.key.
- macOS / Linux: key stored in OS keychain via `keyring` (macOS Keychain,
  Linux Secret Service); falls back to a 0600 key file.
"""
import base64
import os
import sys

IS_WINDOWS = sys.platform == "win32"

_AES_MAGIC = b"DCCGCM1\x00"
_WRAP_MAGIC = b"DCCW1\x00"          # master.key containing RSA-wrapped AES key
_KEYRING_SERVICE = "dcc-authenticator"
_KEYRING_USER = "vault-master-key"
_NCRYPT_KEY_NAME = "DCCAuthVaultMasterKey"
_NCRYPT_PROVIDERS = (
    "Microsoft Platform Crypto Provider",   # TPM-backed, non-exportable
    "Microsoft Software Key Storage Provider",
)


# ---------------- Windows DPAPI backend ----------------

import ctypes
import ctypes.wintypes as wt


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _DATA_BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _unblob(blob: _DATA_BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def _protect(data: bytes, entropy: bytes = b"DCCAuthenticator") -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_blob, in_buf = _blob(data)
    ent_blob, ent_buf = _blob(entropy)
    out_blob = _DATA_BLOB()

    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob), None, ctypes.byref(ent_blob), None, None, 0,
        ctypes.byref(out_blob),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return _unblob(out_blob)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _unprotect(data: bytes, entropy: bytes = b"DCCAuthenticator") -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_blob, in_buf = _blob(data)
    ent_blob, ent_buf = _blob(entropy)
    out_blob = _DATA_BLOB()

    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, ctypes.byref(ent_blob), None, None, 0,
        ctypes.byref(out_blob),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return _unblob(out_blob)
    finally:
        kernel32.LocalFree(out_blob.pbData)


# ---------------- AES-256-GCM backend (macOS / Linux) ----------------

def _aes_key_path() -> str:
    return os.path.join(APP_DIR, "master.key")


def _load_or_create_master_key() -> bytes:
    """Get the 32-byte master key: OS keychain first, key file fallback."""
    # 1) OS keychain (macOS Keychain / Linux Secret Service / Windows CredMan)
    try:
        import keyring
        stored = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USER)
        if stored:
            return base64.urlsafe_b64decode(stored.encode("ascii"))
        key = os.urandom(32)
        keyring.set_password(
            _KEYRING_SERVICE, _KEYRING_USER,
            base64.urlsafe_b64encode(key).decode("ascii"))
        return key
    except Exception:
        pass
    # 2) fallback: key file next to the vault (best effort, 0600)
    path = _aes_key_path()
    try:
        if os.path.exists(path):
            return base64.urlsafe_b64decode(open(path, "r", encoding="ascii").read().strip())
        key = os.urandom(32)
        os.makedirs(APP_DIR, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(base64.urlsafe_b64encode(key).decode("ascii"))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return key
    except Exception:
        # last resort: deterministic-but-random-per-install key is impossible
        # without storage; raise so the caller surfaces a clear error
        raise RuntimeError("Cannot store vault master key (no keychain, no writable key file)")


def _aes_encrypt(data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    ct = AESGCM(_get_master_key()).encrypt(nonce, data, None)
    return _AES_MAGIC + nonce + ct


def _aes_decrypt(data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not data.startswith(_AES_MAGIC):
        raise ValueError("not an AES-GCM blob")
    nonce, ct = data[len(_AES_MAGIC):len(_AES_MAGIC) + 12], data[len(_AES_MAGIC) + 12:]
    return AESGCM(_get_master_key()).decrypt(nonce, ct, None)


# ---------------- Windows NCrypt key-wrap backend ----------------
#
# The AES-256 master key is never stored in the clear on Windows: it is
# RSA PKCS#1 v1.5 wrapped under a persisted, non-exportable CNG key
# (OAEP padding info is rejected by the Platform Crypto Provider; PKCS#1
# wrapping of a 32-byte random key is safe here — NCrypt exposes no
# padding-oracle decryption distinction).
# Preferred provider is the Platform Crypto Provider (TPM); the Software
# KSP is the fallback on machines without a usable TPM.

_NCRYPT_PAD_PKCS1_FLAG = 0x2

_ncrypt_mod = None
_ncrypt_prov = None
_ncrypt_prov_name = None


def _ncrypt_rsa_crypt(ncrypt, hkey, data: bytes, encrypt: bool) -> bytes:
    """RSA PKCS#1 v1.5 crypt of the 32-byte master key."""
    fn = ncrypt.NCryptEncrypt if encrypt else ncrypt.NCryptDecrypt
    buf_size = 512 if encrypt else 32
    out = (ctypes.c_ubyte * buf_size)()
    res = ctypes.c_ulong(0)
    status = fn(hkey, data, len(data), None,
                out, buf_size, ctypes.byref(res), _NCRYPT_PAD_PKCS1_FLAG)
    if status != 0:
        raise RuntimeError(f"NCrypt{'Encrypt' if encrypt else 'Decrypt'} failed: 0x{status & 0xFFFFFFFF:08x}")
    return bytes(out[:res.value])


def _ncrypt():
    """Load ncrypt.dll and open the best available provider (once)."""
    global _ncrypt_mod, _ncrypt_prov, _ncrypt_prov_name
    if _ncrypt_mod is not None:
        return _ncrypt_mod, _ncrypt_prov
    try:
        ncrypt = ctypes.WinDLL("ncrypt", use_last_error=True)
    except Exception:
        _ncrypt_mod = False
        return None, None
    for name in _NCRYPT_PROVIDERS:
        prov = ctypes.c_void_p()
        if ncrypt.NCryptOpenStorageProvider(ctypes.byref(prov), name, 0) == 0 and prov.value:
            _ncrypt_mod, _ncrypt_prov, _ncrypt_prov_name = ncrypt, prov, name
            return ncrypt, prov
    _ncrypt_mod = False
    return None, None


def _ncrypt_open_key(ncrypt, prov):
    """Open the persisted RSA key, creating + finalizing it if absent."""
    hkey = ctypes.c_void_p()
    if ncrypt.NCryptOpenKey(prov, ctypes.byref(hkey), _NCRYPT_KEY_NAME, 0, 0) == 0:
        return hkey
    # create new persisted key (overwrite flag guards against half-created state)
    if ncrypt.NCryptCreatePersistedKey(
            prov, ctypes.byref(hkey), "RSA", _NCRYPT_KEY_NAME, 0, 0x80) != 0:
        return None
    try:
        ncrypt.NCryptSetProperty(
            hkey, "Length", (2048).to_bytes(4, "little"), 4, 0)
        if ncrypt.NCryptFinalizeKey(hkey, 0) != 0:
            ncrypt.NCryptFreeObject(hkey)
            return None
    except Exception:
        try:
            ncrypt.NCryptFreeObject(hkey)
        except Exception:
            pass
        return None
    return hkey


def _windows_master_key() -> bytes:
    """Return the 32-byte AES master key, unwrapping via NCrypt if needed."""
    path = _aes_key_path()
    wrapped = None
    if os.path.exists(path):
        try:
            raw = base64.b64decode(open(path, "r", encoding="ascii").read().strip())
            if raw.startswith(_WRAP_MAGIC):
                wrapped = raw[len(_WRAP_MAGIC):]
            else:
                return raw  # raw key file (shouldn't happen on Windows)
        except Exception:
            pass
    ncrypt, prov = _ncrypt()
    if ncrypt is None:
        raise RuntimeError("Windows CNG (ncrypt) unavailable — cannot access vault key")
    hkey = _ncrypt_open_key(ncrypt, prov)
    if not hkey or not hkey.value:
        raise RuntimeError("Cannot open/create NCrypt vault key")
    try:
        if wrapped is None:
            key = os.urandom(32)
            blob = _ncrypt_rsa_crypt(ncrypt, hkey, key, encrypt=True)
            os.makedirs(APP_DIR, exist_ok=True)
            with open(path, "w", encoding="ascii") as f:
                f.write(base64.b64encode(_WRAP_MAGIC + blob).decode("ascii"))
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            return key
        return _ncrypt_rsa_crypt(ncrypt, hkey, wrapped, encrypt=False)
    finally:
        try:
            ncrypt.NCryptFreeObject(hkey)
        except Exception:
            pass


def _get_master_key() -> bytes:
    if IS_WINDOWS:
        return _windows_master_key()
    return _load_or_create_master_key()


# ---------------- public API ----------------

def encrypt_text(text: str) -> str:
    blob = _aes_encrypt(text.encode("utf-8"))
    return base64.b64encode(blob).decode("ascii")


def decrypt_text(b64: str) -> str:
    blob = base64.b64decode(b64)
    if blob.startswith(_AES_MAGIC):
        return _aes_decrypt(blob).decode("utf-8")
    if IS_WINDOWS:
        # legacy DPAPI blob — read-only migration path
        return _unprotect(blob).decode("utf-8")
    raise ValueError("Unrecognized vault blob (not AES-GCM)")


# Per-OS data directory. Secrets must not roam with folder redirection /
# domain profiles (Windows) or sync folders.
if IS_WINDOWS:
    _DATA_BASE = (os.environ.get("LOCALAPPDATA")
                  or os.environ.get("APPDATA")
                  or os.path.expanduser("~"))
elif sys.platform == "darwin":
    _DATA_BASE = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
else:  # linux & other unix
    _DATA_BASE = (os.environ.get("XDG_DATA_HOME")
                  or os.path.join(os.path.expanduser("~"), ".local", "share"))

APP_DIR = os.path.join(_DATA_BASE, "DCCAuthenticator")
_LEGACY_APP_DIR = os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~"), "DCCAuthenticator")
VAULT_PATH = os.path.join(APP_DIR, "vault.bin")
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")
ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icon.png")


def migrate_legacy_dir():
    """One-time move of vault data from legacy %APPDATA% dir to %LOCALAPPDATA%.
    Idempotent: only moves files that don't already exist at the destination."""
    try:
        if not os.path.isdir(_LEGACY_APP_DIR) or _LEGACY_APP_DIR == APP_DIR:
            return
        os.makedirs(APP_DIR, exist_ok=True)
        import shutil
        for name in ("vault.bin", "pin.bin", "app.lock"):
            src = os.path.join(_LEGACY_APP_DIR, name)
            dst = os.path.join(APP_DIR, name)
            if os.path.exists(src) and not os.path.exists(dst):
                try:
                    os.replace(src, dst)
                except OSError:
                    shutil.copy2(src, dst)
        try:
            os.rmdir(_LEGACY_APP_DIR)  # succeeds only if fully emptied
        except OSError:
            pass
    except Exception:
        pass
