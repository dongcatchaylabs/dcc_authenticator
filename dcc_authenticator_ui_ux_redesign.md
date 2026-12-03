# DCC Authenticator (`dongcatchay`) — UI/UX Redesign Specification

**Target Platform:** Windows 11 Desktop (Python + PySide6, single-file `DCCAuthenticator.exe`)

**Brand Identity:** `dongcatchay` / `dcc` (Matte Ink Charcoal, Cobalt Blue, Swiss/Fluent Minimalism)

**Baseline Reference:** `UI_UX.md`

## 1. Redesign Goals & Solved Pain Points

This redesign directly addresses the baseline pain points while preserving every security invariant:

| Baseline Pain Point (`UI_UX.md` §6) | Redesigned Solution | 
| ----- | ----- | 
| Density vs. readability trade-off; hover-dependent icon actions | Structured 68px rows with fixed-width grouped OTP (`582 914`), explicit inline `"Copied ✓"` feedback, and clear Copy / Pin / More (`⋮`) affordances | 
| 4 separate tabs in "Add new key" | Single unified **Smart Import** surface (auto-detects pasted `otpauth://` or Base32, `Import key file…` for `.txt/.uri/.key`, drag-and-drop QR image, `Ctrl+V` clipboard image, plus 1-click Screenshot & Camera) | 
| No search, grouping, or reordering | Instant `Ctrl+F` search bar, **Pinned** section at top, and drag-to-reorder (`Alt+↑/↓` keyboard support) | 
| Utilitarian multi-popup positioning | Smart cascade offset for multiple `PIN OTP` popups, linear + ring timer, and optional compact horizontal bar | 
| Mixed Settings dialog (security + backup together) | Clean 3-tab Settings modal: **Security**, **Backup**, and **Appearance**, plus a dedicated **About** modal via `ⓘ` | 

## 2. Hard Constraints Preserved

1. **Zero Secret Exposure:** No UI control ever displays, copies, or allows editing a raw TOTP secret.

2. **Screen-Capture Protection:** Main window retains `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`.

3. **Z-Order Choreography:** `PIN OTP` popups assert `HWND_TOPMOST`, drop to `HWND_NOTOPMOST` during Windows Hello prompts, and re-assert `HWND_TOPMOST` afterward without altering main window z-order.

4. **Thread-Safe Tray Lifecycle:** System tray callbacks remain marshalled to the Qt GUI thread.

5. **DPI & Width Resilience:** Tested at 100%, 125%, 150%, and 200% Windows scaling; layout remains functional down to **480px** width with zero horizontal overflow or 1-second timer jitter.

## 3. Visual Design System (`dongcatchay` / `dcc`)

### 3.1 Color Tokens (Dark Default + Light Mode Option)

| Token | Dark Mode (Default) | Light Mode | Usage | 
| ----- | ----- | ----- | ----- | 
| `--bg-window` | `#141619` | `#F5F6F8` | Main window & dialog canvas | 
| `--bg-surface` | `#1C1F24` | `#FFFFFF` | Account row cards, inputs | 
| `--bg-surface-hover` | `#23272E` | `#F0F2F5` | Row hover state | 
| `--border-subtle` | `#2A2E35` | `#E2E5EA` | 1px card & divider borders | 
| `--accent-primary` | `#2563EB` | `#2563EB` | Primary CTA (`+ Add key`, `Unlock`), focus ring | 
| `--accent-hover` | `#1D4ED8` | `#1D4ED8` | Button hover state | 
| `--text-primary` | `#F3F4F6` | `#141619` | Account title, OTP digits | 
| `--text-secondary` | `#9CA3AF` | `#525866` | Issuer, email, hints | 
| `--text-note` | `#60A5FA` | `#2563EB` | Inline optional user note | 
| `--timer-safe` | `#10B981` | `#059669` | Countdown > 10s | 
| `--timer-warn` | `#F59E0B` | `#D97706` | Countdown 5s–10s | 
| `--timer-urgent` | `#EF4444` | `#DC2626` | Countdown < 5s | 

### 3.2 Typography & Anti-Jitter Rules

* **UI Font:** `Segoe UI Variable` / `Segoe UI` (system default, scales cleanly with Windows DPI).

* **OTP Digits:** `Cascadia Mono` or `Consolas` Bold, **20px** (Dashboard) / **34px** (`PIN OTP`), formatted as `XXX XXX` (3-digit grouping with a thin space) and `font-variant-numeric: tabular-nums` inside a **fixed-width container** so the 1-second tick never causes horizontal jitter.

* **Spacing Scale:** `16px` window margins, `8px` vertical gap between cards, `12px 16px` card internal padding, `8px` card border-radius.

## 4. Screen-by-Screen Redesign

### 4.1 Lock Screen (`560×640`)

**UX Improvements:**

* Cleaner vertical hierarchy centered around the `dcc` mark (`brand/app_icon_dcc_mark_only.png`).

* **Windows Hello** is the unmistakable primary action (`44px` height, `#2563EB`).

* **App PIN** sits below a subtle `"or enter app PIN"` divider with a single-line masked input + inline unlock arrow (`→`), auto-focused on show.

* Error feedback (wrong PIN, lockout cooldown) appears inline below the input without shifting layout height (reserved `20px` message slot).

### 4.2 Dashboard (`560×640`, min width `480px`)

**Header & Utility Bar:**

1. **Top Title Row:** `dcc` icon + `"dcc Authenticator"` in the Windows title bar.

2. **Toolbar & Search Row (`40px`):**

   * Left (flex): Search input (`Ctrl+F` shortcut, placeholder `"Search accounts..."`, `Esc` clears).

   * Right (fixed cluster): Primary button **`[+ Add key]`** (`#2563EB`), followed by three `34×34px` icon buttons with tooltips: **`[⚙ Settings]`** (`Ctrl+,`), **`[ⓘ About]`**, and **`[🔒 Lock]`** (`Ctrl+L`).

**Account Row Anatomy (68px height):**

* **Left Zone (flex, `min-width: 0`):**

  * Subtle issuer monogram badge (`32×32` rounded-square with 1–2 letter fallback or matched brand color).

  * Line 1: **Issuer** (bold `#F3F4F6`) · **Account Label** (`#9CA3AF`), both elided gracefully.

  * Line 2 (only if note exists): Subtle note tag (`#60A5FA`), elided.

* **Right Zone (fixed width, never pushed off-screen):**

  * **Grouped OTP Code:** `582 914` (`20px` Bold Mono, tabular, colored by timer state).

  * **Countdown Ring:** `24×24` SVG/QPainter arc (`2.5px` stroke, smooth 1s tick).

  * **Action Cluster:**

    * `[Copy ⧉]` — Copies code (with step-up Hello if enabled) and briefly morphs to `"Copied ✓"` badge for 1.5s.

    * `[Pin 📌]` — Opens/focuses the `PIN OTP` always-on-top companion window.

    * `[More ⋮]` — Opens context menu (`Edit…`, `Pin to top`, `Move up/down`, `Delete`).

**UX Interactions:**

* **Pinned Section:** Users can star/pin frequently used accounts to stay at the top above a `"Pinned"` / `"All accounts"` subtle label.

* **Keyboard Navigation:** `↑/↓` selects rows, `Enter` copies OTP, `Ctrl+P` opens `PIN OTP`, `Ctrl+F` focuses search, `Ctrl+,` opens Settings, `Ctrl+L` locks immediately.

### 4.3 `PIN OTP` Always-on-Top Companion (`340×210`)

**UX Improvements:**

* **Header (`32px`):** `dcc` mini icon + `Issuer · Label` (elided) on left; `Always-on-top` indicator + `Close (×)` on right.

* **Center Stage:** Large `843 901` (`34px` Bold Mono) with click-to-copy directly on the number.

* **Footer:** Smooth full-width `3px` horizontal progress bar (replacing tiny ring + text clutter) + `"27s"` mono counter on left, and a crisp `[Copy]` button on right.

* **Multi-Popup Cascade:** Each newly opened `PIN OTP` window offsets by `(+24px, +24px)` from the previous popup so multiple open codes never stack invisibly on top of each other.

### 4.4 Unified "Add New Key" Dialog (`min-width: 520px`)

Replaces the 4 separate tabs with a **single Smart Import surface**:

1. **Primary Input Row (Top):**

   * Masked single-line text field accepting `otpauth://` URIs, `otpauth-migration://` URIs, or raw Base32 secrets (auto-parses on paste without needing a separate "Parse" button).

   * Inline secondary button **`[Import key file…]`** right beside the input box to load `.txt`, `.uri`, or `.key` files directly (also supports dragging a key file onto the dialog).

2. **Drag-and-Drop QR Zone (Center):**

   * Drop any `.png/.jpg` QR image or press `Ctrl+V` to paste a screenshot directly from clipboard.

   * Inline quick-action buttons inside the dropzone: `[📷 Capture Screen]` (triggers fullscreen region snip), `[📁 Browse File]`, and `[🎥 Use Camera]`.

3. **Instant Transition:**

   * Single key detected → closes dialog and opens **Review Key** modal.

   * Migration batch detected → lists `N` discovered accounts with checkboxes to select/deselect before clicking `[Import N Keys]`.

### 4.5 Edit / Review-Key Dialog

* Retains non-editable masked `Secret: ••••••••` indicator with a lock tooltip (`"Secrets cannot be viewed after import"`).

* Groups **Name / Issuer / Note** at the top, and puts **Digits (6–8) / Period (30s) / Algorithm (SHA1)** inside a collapsible `"Advanced TOTP settings ▸"` row so 95% of users see a clean 3-field form.

* Bottom bar: `Delete` (left, destructive red, Edit mode only) · `Cancel` + `Save` (right).

### 4.6 Tabbed Settings Dialog

Opened via `[⚙]` on the Dashboard toolbar or `Ctrl+,`. Splits the overloaded single modal into 3 focused tabs:

1. **Security:** Windows Hello toggle (`Require Hello on every copy`), Auto-lock timeout (`30s / 1m / 5m / 15m / Never` quick chips + custom spinbox), Change/Disable App PIN.

2. **Backup:** Export encrypted `.dccbak` and Import `.dccbak` with clear explanation of cross-machine portability and dedupe behavior.

3. **Appearance:** Theme selector (`Dark` / `Light` / `Follow Windows`) and Row density (`Compact` / `Comfortable`).

### 4.7 About Modal (`420px`)

Opened via `[ⓘ]` on the Dashboard toolbar. Displays `brand/app_icon_dcc.png`, `"dcc Authenticator"`, version badge (`v1.0.0`), `"by dongcatchay"`, a concise security summary, and a `[Close]` button.

## 5. Implementation Notes for PySide6

* Use `QStyledItemDelegate` or lightweight `QFrame` cards with `WA_Hover` for the account list to keep 60fps scrolling even with 50+ keys.

* Use `QFontDatabase.addApplicationFont` (or fallback chain `Cascadia Mono, Consolas, monospace`) with `QFont.setFixedPitch(True)` for zero-jitter OTP rendering.

* Keep `QGraphicsDropShadowEffect` off inner cards (use `1px solid #2A2E35` borders instead) to preserve crisp rendering at 125%–200% Windows DPI scaling.

## 6. Packaged Asset Inventory (`dcc_authenticator_assets.zip`)

| File Path in Package | Format | Usage |
| --- | --- | --- |
| `brand/app_icon_dcc.ico` | ICO (16–256px) | Windows `.exe` & taskbar icon (with `dcc` mark) |
| `brand/app_icon_dcc.png` | PNG (1:1) | High-res app icon for About dialog & store |
| `brand/tray_icon_dcc.ico` | ICO (16–256px) | System tray & window title bar icon (mark only) |
| `brand/app_icon_dcc_mark_only.png` | PNG (1:1) | Lock screen & dark-surface symbol mark |
| `brand/logo_mark_only.png` | PNG (1:1) | Light-surface symbol mark |
| `brand/logo_dongcatchay.png` | PNG (1:1) | Full `dongcatchay` brand lockup |
| `brand/banner_dongcatchay.png` | PNG (16:9) | Store / README / landing feature banner |
| `mockups/ui_dashboard_and_pin_otp.png` | PNG (16:9) | Reference mockup: Dashboard + `PIN OTP` |
| `mockups/ui_add_new_key.png` | PNG (16:9) | Reference mockup: Unified `Add new key` |
| `mockups/ui_settings.png` | PNG (16:9) | Reference mockup: Tabbed `Settings` |
| `mockups/ui_about.png` | PNG (16:9) | Reference mockup: `About` modal |