@echo off
setlocal
py -3 --version >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0play.py"
    if errorlevel 1 pause
    exit /b
)
python --version >nul 2>&1
if not errorlevel 1 (
    python "%~dp0play.py"
    if errorlevel 1 pause
    exit /b
)
echo Please install Python 3.11 or newer from https://www.python.org/downloads/
echo Then open this file again.
pause
