@echo off
setlocal
cd /d "%~dp0"

echo Installing Sync GUI dependencies ...
python -m pip install --upgrade pip
python -m pip install pystray pillow
if errorlevel 1 (
  echo Install failed. Is Python on PATH?
  pause
  exit /b 1
)

echo.
echo Done. Start: start_robocopy_gui.vbs  or  python robocopy_gui.py
pause
