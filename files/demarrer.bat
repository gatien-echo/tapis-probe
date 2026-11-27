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
echo OK.

echo.
echo === Etape 1 : appareils Bluetooth a portee ===
echo Allume le tapis et demarre la ceinture quelques secondes.
echo.
%PYEXE% ble_ftms.py --list
echo.
echo ================================================================
echo Les adresses aleatoires sont des telephones ou des ecouteurs.
echo Le tapis a une adresse FIXE. Appuie sur une touche pour lancer
echo la recherche, qui se connectera a chaque appareil pour trouver
echo celui qui expose FTMS (00001826).
echo ================================================================
pause

echo.
echo === Etape 2 : recherche du tapis ===
%PYEXE% ble_ftms.py --probe
echo.
echo Si le tapis a ete trouve, note son adresse MAC et appuie sur
echo une touche pour lancer la lecture avec le controle FTMS.
echo (La commande exacte s'affiche juste au-dessus.)
pause

echo.
echo === Etape 3 : lecture et flux pour OBS ===
%PYEXE% ble_ftms.py --control
pause
