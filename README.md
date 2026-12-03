# DCC Authenticator

A Windows desktop authenticator app inspired by Google Authenticator.

## Run

```
run.bat
```

or

```
cd dcc_authenticator
pip install -r requirements.txt
python -m dcc_authenticator.main   (from the project root)
```

## Features

- System tray icon; click to open/lock the app.
- TOTP codes with 6/7/8 digits, configurable period, SHA1/SHA256/SHA512.
- Countdown ring showing time left for each code.
- Add keys 4 ways: paste `otpauth://` URI / Base32 secret, QR image file,
  screenshot region capture, or **live webcam scanning** (auto-detect).
- Supports **Google Authenticator export QR** (`otpauth-migration://`) —
  imports all accounts at once.
- Free-form note per key.
- Click a code to copy (auto-clears clipboard after 30s).
- **PIN OTP popup**: show a single code in an always-on-top window to type
  into another app.
- **Backup/Restore**: export all keys to a `.dccbak` file encrypted with its
  own password (PBKDF2 + AES) — portable across machines, independent of
  the Windows account.

## Security

- The whole vault is encrypted with **Windows DPAPI** (tied to your Windows
  account) — the vault file cannot be read if copied to another machine/user.
- Secrets are only decrypted into memory **while the app is unlocked**;
  locking drops them from RAM.
- Unlock with **Windows Hello** (fingerprint/Hello PIN) or a self-set **app PIN**.
- Optional: require Hello/PIN **on every code copy**.
- Auto-lock after N seconds of inactivity (Settings).
- Window is excluded from screenshots/screen capture (Win10 2004+).
- Single-instance lock prevents vault write races.

## Build .exe

Run `build_exe.cmd` — it installs PyInstaller if missing and produces
`dist\DCCAuthenticator.exe` (single file ~110MB, no Python needed,
no console window).
