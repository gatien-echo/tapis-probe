@echo off
REM demarrer.bat - lance le lecteur de tapis
REM Etape 1 : on liste les appareils Bluetooth a portee.
REM Etape 2 : on se connecte et on publie les donnees.

if not exist venv\Scripts\python.exe (
    echo L'environnement n'existe pas. Lance d'abord "installation.bat".
    pause
    exit /b 1
)

echo === Etape 1 : appareils Bluetooth a portee ===
echo Allume le tapis et demarre la ceinture quelques secondes.
echo.
venv\Scripts\python ble_ftms.py --list
echo.
echo ================================================================
echo Si le tapis apparait ci-dessus avec 00001826 dans les services,
echo appuie sur une touche pour te connecter.
echo Sinon, verifie qu'il est allume et relance ce fichier.
echo ================================================================
pause

venv\Scripts\python ble_ftms.py --control
pause
