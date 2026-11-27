@echo off
setlocal
REM demarrer.bat - lance le lecteur de tapis
REM Utilise le venv s'il existe, sinon le Python du systeme.

set PYEXE=python
if exist venv\Scripts\python.exe set PYEXE=venv\Scripts\python.exe

echo === Verification des dependances ===
%PYEXE% -c "import bleak, websockets" >nul 2>&1
if errorlevel 1 (
    echo Les dependances manquent. Lance d'abord "installation.bat".
    pause
    exit /b 1
)

echo.
echo === Etape 1 : appareils Bluetooth a portee ===
echo Allume le tapis et demarre la ceinture quelques secondes.
echo.
%PYEXE% ble_ftms.py --list
echo.
echo ================================================================
echo Si le tapis apparait ci-dessus avec 00001826 dans les services,
echo appuie sur une touche pour te connecter.
echo Sinon : verifie le dongle, rallume le tapis, ou lance la ceinture.
echo ================================================================
pause

echo.
echo === Etape 2 : connexion et lecture ===
%PYEXE% ble_ftms.py --control
pause
