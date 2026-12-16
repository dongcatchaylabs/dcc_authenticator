"""Encrypted vault: stores TOTP entries. Whole file is AES-256-GCM;
the master key is wrapped by a non-exportable NCrypt (TPM) key on
Windows and stored in the OS keychain on macOS/Linux.

Security model:
- vault.bin (entries + settings) is DPAPI-encrypted and is only DECRYPTED
  into memory while the app is unlocked. On lock() all secrets are dropped
  from RAM — a memory dump of a locked app yields nothing.
- pin.bin holds only the PIN verifier (salt + PBKDF2 hash). It is needed
  while locked, so it lives in a separate small DPAPI blob.
"""
import json
import os
import hashlib
import secrets
import threading
import time

from .crypto import APP_DIR, VAULT_PATH, encrypt_text, decrypt_text, migrate_legacy_dir

PIN_PATH = os.path.join(APP_DIR, "pin.bin")
SETTINGS_PATH = os.path.join(APP_DIR, "settings.bin")


def ensure_dir():
    os.makedirs(APP_DIR, exist_ok=True)


def _hash_pin(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000).hex()


class Vault:
    def __init__(self):
        migrate_legacy_dir()   # move data from legacy %APPDATA% dir once
        # entries populated ONLY while unlocked — empty list when locked
        self.entries = []
        self.settings = {
            "preferred_unlock": "hello",     # hello (default) | pin
            "require_hello_on_copy": False,
            "auto_lock_seconds": 300,
            "theme": "dark",                 # dark | light | system
            "density": "comfortable",        # compact | comfortable
            "start_with_windows": False,     # autostart
            "global_hotkey": "Ctrl+Alt+A",   # quick open hotkey
        }
        self.pin_salt = None
        self.pin_hash = None
        self._unlocked = False
        self._seq_lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._save_seq = 0
        self._load_pin()
        self._load_settings()

    # ---------- Settings (available even while locked) ----------
    def _load_settings(self):
        ensure_dir()
        if not os.path.exists(SETTINGS_PATH):
            return
        try:
            raw = decrypt_text(open(SETTINGS_PATH, "r", encoding="ascii").read())
            d = json.loads(raw)
            if isinstance(d, dict):
                self.settings.update(d)
        except Exception:
            pass

    def save_settings(self):
        """Save non-secret user preferences to settings.bin (DPAPI encrypted)."""
        ensure_dir()
        try:
            with open(SETTINGS_PATH, "w", encoding="ascii") as f:
                f.write(encrypt_text(json.dumps(self.settings)))
        except Exception:
            pass

    # ---------- PIN (available even while locked) ----------
    def _load_pin(self):
        ensure_dir()
        if not os.path.exists(PIN_PATH):
            return
        try:
            raw = decrypt_text(open(PIN_PATH, "r", encoding="ascii").read())
            d = json.loads(raw)
            self.pin_salt = d.get("salt")
            self.pin_hash = d.get("hash")
        except Exception:
            pass

    def _save_pin(self):
        ensure_dir()
        with open(PIN_PATH, "w", encoding="ascii") as f:
            f.write(encrypt_text(json.dumps(
                {"salt": self.pin_salt, "hash": self.pin_hash})))

    # ---------- vault (secrets — unlocked only) ----------
    def unlock_vault(self):
        """Decrypt vault.bin into memory. Call after successful auth."""
        if self._unlocked:
            return
        ensure_dir()
        if os.path.exists(VAULT_PATH):
            try:
                raw = decrypt_text(open(VAULT_PATH, "r", encoding="ascii").read())
                data = json.loads(raw)
                self.entries = data.get("entries", [])
                if data.get("settings"):
                    self.settings.update(data.get("settings"))
                    self.save_settings()
                # one-time migration: old vaults embedded pin inside vault.bin
                if data.get("pin_hash") and not self.pin_hash:
                    self.pin_salt = data.get("pin_salt")
                    self.pin_hash = data.get("pin_hash")
                    self._save_pin()
            except Exception:
                self.entries = []
        self._unlocked = True

    def lock_vault(self):
        """Drop all secrets from memory."""
        self.entries = []
        self._unlocked = False

    @property
    def is_unlocked(self) -> bool:
        return self._unlocked

    def save(self):
        if not self._unlocked:
            return
        ensure_dir()
        with self._save_lock:
            with self._seq_lock:
                self._save_seq += 1
            payload = json.dumps({
                "entries": self.entries,
                "settings": self.settings,
            })
            with open(VAULT_PATH, "w", encoding="ascii") as f:
                f.write(encrypt_text(payload))
            self.save_settings()

    def save_entries_async(self):
        """Serialize current entries immediately and encrypt/write VAULT_PATH off the UI thread."""
        if not self._unlocked:
            return
        ensure_dir()
        with self._seq_lock:
            self._save_seq += 1
            seq = self._save_seq
            payload = json.dumps({
                "entries": list(self.entries),
                "settings": dict(self.settings),
            })

        def _worker():
            try:
                with self._save_lock:
                    with self._seq_lock:
                        if seq < self._save_seq or not self._unlocked:
                            return
                    blob = encrypt_text(payload)
                    with open(VAULT_PATH, "w", encoding="ascii") as f:
                        f.write(blob)
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    # ---------- PIN ----------
    def has_pin(self) -> bool:
        return bool(self.pin_hash)

    def set_pin(self, pin: str):
        salt = secrets.token_bytes(16)
        self.pin_salt = salt.hex()
        self.pin_hash = _hash_pin(pin, salt)
        self._save_pin()

    def clear_pin(self):
        self.pin_salt = None
        self.pin_hash = None
        try:
            os.remove(PIN_PATH)
        except OSError:
            pass

    def restore_pin(self, salt_hex: str, hash_hex: str):
        """Used by backup import."""
        self.pin_salt = salt_hex
        self.pin_hash = hash_hex
        self._save_pin()

    def verify_pin(self, pin: str) -> bool:
        if not self.pin_hash:
            return True
        try:
            salt = bytes.fromhex(self.pin_salt)
        except Exception:
            return False
        return secrets.compare_digest(_hash_pin(pin, salt), self.pin_hash)

    # ---------- entries ----------
    @staticmethod
    def _new_id():
        return secrets.token_hex(8)

    def add_entry(self, label: str, secret_b32: str, issuer: str = "",
                  digits: int = 6, period: int = 30, algo: str = "SHA1",
                  note: str = "", pinned: bool = False) -> dict:
        entry = {
            "id": self._new_id(),
            "label": label or "Account",
            "issuer": issuer,
            "note": note,
            "secret": secret_b32.upper().replace(" ", ""),
            "digits": digits,
            "period": period,
            "algo": algo,
            "note": note,
            "pinned": bool(pinned),
            "created": int(time.time()),
        }
        self.entries.append(entry)
        self.save()
        return entry

    def move_entry(self, entry_id: str, delta: int):
        """Swap an entry with its neighbor (delta=-1 up, +1 down)."""
        idx = next((i for i, e in enumerate(self.entries) if e["id"] == entry_id), -1)
        if idx < 0:
            return
        j = idx + delta
        if 0 <= j < len(self.entries):
            self.entries[idx], self.entries[j] = self.entries[j], self.entries[idx]
            self.save()

    def update_entry(self, entry_id: str, **fields):
        for e in self.entries:
            if e["id"] == entry_id:
                for k in ("label", "issuer", "secret", "digits", "period", "algo",
                          "note", "pinned"):
                    if k in fields:
                        e[k] = fields[k]
                self.save()
                return e
        return None

    def remove_entry(self, entry_id: str):
        self.entries = [e for e in self.entries if e["id"] != entry_id]
        self.save()

    def get_entry(self, entry_id: str):
        for e in self.entries:
            if e["id"] == entry_id:
                return e
        return None
