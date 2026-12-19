@echo off
rem Lance l'interface de saisie DBGarden sous Windows (installe l'environnement au premier lancement).
cd /d "%~dp0.."
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv || goto erreur
    .venv\Scripts\python -m pip install --upgrade pip
)
.venv\Scripts\python -m pip install -q -r requirements.txt || goto erreur
.venv\Scripts\python main.py
goto :eof
:erreur
echo.
echo Echec de l'installation : verifie que Python 3.12 (64 bits) est installe.
pause
