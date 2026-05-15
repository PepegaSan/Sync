@echo off
setlocal

echo ==========================================
echo   Robocopy GUI - Abhaengigkeiten installieren
echo ==========================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] Python wurde nicht gefunden.
    echo Bitte Python installieren und erneut ausfuehren.
    pause
    exit /b 1
)

echo [1/3] Pip aktualisieren...
python -m pip install --upgrade pip
if errorlevel 1 (
    echo [FEHLER] Konnte pip nicht aktualisieren.
    pause
    exit /b 1
)

echo.
echo [2/3] Benoetigte Pakete installieren...
python -m pip install --upgrade pystray pillow
if errorlevel 1 (
    echo [FEHLER] Konnte Pakete nicht installieren.
    pause
    exit /b 1
)

echo.
echo [3/3] Kurztest (Imports)...
python -c "import pystray; import PIL; print('OK: pystray und pillow installiert')"
if errorlevel 1 (
    echo [FEHLER] Import-Test fehlgeschlagen.
    pause
    exit /b 1
)

echo.
echo [OK] Installation abgeschlossen.
echo Du kannst jetzt starten mit:
echo   pythonw "%~dp0robocopy_gui.py"
echo oder per Doppelklick auf:
echo   start_robocopy_gui.vbs
echo.
pause
exit /b 0
