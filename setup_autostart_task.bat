@echo off
setlocal

set "TASK_NAME=RobocopySyncGUI_Autostart"
set "SCRIPT_DIR=%~dp0"
set "SCRIPT_PATH=%SCRIPT_DIR%robocopy_gui.py"

echo ==========================================
echo   Taskplaner-Autostart fuer Robocopy GUI
echo ==========================================
echo.

if not exist "%SCRIPT_PATH%" (
    echo [FEHLER] Script nicht gefunden:
    echo %SCRIPT_PATH%
    pause
    exit /b 1
)

where pythonw >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] pythonw wurde nicht gefunden.
    echo Bitte Python (mit PATH) installieren oder PATH pruefen.
    pause
    exit /b 1
)

for /f "delims=" %%P in ('where pythonw') do (
    set "PYTHONW_PATH=%%P"
    goto :gotpythonw
)

:gotpythonw
echo Pythonw: %PYTHONW_PATH%
echo.

echo [1/2] Bestehenden Task (falls vorhanden) entfernen...
schtasks /Delete /TN "%TASK_NAME%" /F >nul 2>&1

echo [2/2] Neuen Task anlegen (bei Benutzeranmeldung)...
schtasks /Create ^
 /TN "%TASK_NAME%" ^
 /SC ONLOGON ^
 /TR "\"%PYTHONW_PATH%\" \"%SCRIPT_PATH%\" --autostart" ^
 /RL LIMITED ^
 /F

if errorlevel 1 (
    echo [FEHLER] Task konnte nicht angelegt werden.
    pause
    exit /b 1
)

echo.
echo [OK] Task wurde angelegt: %TASK_NAME%
echo Testen mit:
echo   schtasks /Run /TN "%TASK_NAME%"
echo Entfernen mit:
echo   schtasks /Delete /TN "%TASK_NAME%" /F
echo.
pause
exit /b 0
