@echo off
REM installation.bat - prepare l'environnement Python pour le lecteur de tapis
REM Double-clique ce fichier une seule fois.

echo === Preparation de l'environnement ===
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python n'est pas installe ou pas dans le PATH.
    echo Installe-le depuis https://www.python.org/downloads/
    echo et coche "Add python.exe to PATH" pendant l'installation.
    pause
    exit /b 1
)

echo Creation de l'environnement virtuel...
python -m venv venv
if errorlevel 1 (
    echo Echec de la creation du venv.
    pause
    exit /b 1
)

echo Installation des dependances...
venv\Scripts\python -m pip install --upgrade pip --quiet
venv\Scripts\pip install bleak websockets
if errorlevel 1 (
    echo Echec de l'installation des dependances.
    pause
    exit /b 1
)

echo.
echo === Termine. Tu peux maintenant lancer "demarrer.bat" ===
pause
