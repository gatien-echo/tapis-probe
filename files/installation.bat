@echo off
setlocal
REM installation.bat - prepare l'environnement Python pour le lecteur de tapis
REM Gere deux cas : Python classique (venv) et Python du Microsoft Store
REM (qui ne peut pas creer de venv : on installe alors dans le profil).

echo === Preparation de l'environnement ===
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python n'est pas installe ou pas accessible.
    echo Installe-le depuis https://www.python.org/downloads/
    echo et coche "Add python.exe to PATH" pendant l'installation.
    echo.
    echo Evite la version du Microsoft Store : elle ne permet pas les environnements virtuels.
    pause
    exit /b 1
)

echo Tentative de creation de l'environnement virtuel...
python -m venv venv >nul 2>&1

if exist venv\Scripts\python.exe (
    echo Environnement virtuel cree.
    venv\Scripts\python -m pip install --upgrade pip --quiet
    venv\Scripts\pip install bleak websockets
    if errorlevel 1 goto echec
    echo.
    echo === Termine. Lance maintenant "demarrer.bat" ===
    pause
    exit /b 0
)

echo.
echo Environnement virtuel impossible avec ce Python (version Microsoft Store).
echo Installation dans le profil utilisateur a la place...
echo.
python -m pip install --user --upgrade pip --quiet
python -m pip install --user bleak websockets
if errorlevel 1 goto echec

echo.
echo === Termine. Lance maintenant "demarrer.bat" ===
echo.
echo Remarque : pour une installation propre, desinstalle le Python du Microsoft Store
echo et prends celui de python.org (coche "Add python.exe to PATH").
pause
exit /b 0

:echec
echo.
echo Echec de l'installation des dependances.
echo Essaie d'installer Python depuis https://www.python.org/downloads/
echo puis relance ce fichier.
pause
exit /b 1
