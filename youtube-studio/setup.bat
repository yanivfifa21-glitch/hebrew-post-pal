@echo off
cd /d "%~dp0"
python --version >nul 2>&1 || (echo Python is not installed. Install it from python.org and tick "Add python.exe to PATH". & pause & exit /b 1)
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
echo.
echo Done. Use studio.bat from now on.
pause
