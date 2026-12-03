@echo off
REM Build DCCAuthenticator.exe (no console window) using PyInstaller
cd /d "%~dp0"

echo [1/3] Checking PyInstaller...
python -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo Installing PyInstaller...
    python -m pip install pyinstaller || goto :fail
)

echo [2/3] Building package (may take a few minutes)...
python -m PyInstaller --noconfirm --clean --noconsole --onefile ^
    --name DCCAuthenticator ^
    --icon "dcc_authenticator\assets\app_icon_dcc.ico" ^
    --add-data "dcc_authenticator\assets;dcc_authenticator\assets" ^
    --hidden-import pystray._win32 ^
    --hidden-import winsdk.windows.security.credentials.ui launcher.py || goto :fail

echo [3/3] Done!
echo.
echo EXE file:  dist\DCCAuthenticator.exe
echo Keep the whole dist\ folder together if copying to another machine.
goto :eof

:fail
echo.
echo BUILD FAILED - see the error above.
pause
exit /b 1
