@echo off
:: DCC Authenticator - Set Windows Hello Face as Default Logon Provider
title DCC Authenticator - Set Windows Hello Face Default

echo ============================================================
echo   DCC Authenticator: Set Windows Hello Face as Default
echo ============================================================
echo.

:: Check for Administrator permissions
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [!] Administrator privileges required.
    echo     Requesting elevation...
    powershell -NoProfile -Command "Start-Process cmd -Verb RunAs -ArgumentList '/c \"\"%~f0\"\"'"
    exit /b
)

set FACE_GUID={8AF662BF-65A0-4D0A-A540-A338A999D36F}

:: Detect user SID from LogonUI
for /f "tokens=2*" %%A in ('reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI" /v LastLoggedOnUserSID 2^>nul ^| findstr "LastLoggedOnUserSID"') do set USER_SID=%%B

if "%USER_SID%"=="" (
    for /f "tokens=2" %%A in ('whoami /user ^| findstr "S-1-5-"') do set USER_SID=%%A
)

echo [*] Detected User SID: %USER_SID%
echo [*] Target Face Provider: %FACE_GUID%
echo.

if not "%USER_SID%"=="" (
    reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI\UserTile" /v "%USER_SID%" /t REG_SZ /d "%FACE_GUID%" /f >nul
)
reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI" /v "LastLoggedOnProvider" /t REG_SZ /d "%FACE_GUID%" /f >nul

echo [SUCCESS] Windows Hello Face has been configured as the default provider!
echo           Windows will now activate your Face camera instead of PIN.
echo.
pause
