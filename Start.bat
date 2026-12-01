@echo off
setlocal
set "BBB_APP_FILE=%~dp0start.py"
if not exist "%BBB_APP_FILE%" set "BBB_APP_FILE=%~dp0BBB-Presentation-Downloader.pyz"
py -3 --version >nul 2>&1
if not errorlevel 1 (
    py -3 "%BBB_APP_FILE%"
    if errorlevel 1 pause
    exit /b
)
python --version >nul 2>&1
if not errorlevel 1 (
    python "%BBB_APP_FILE%"
    if errorlevel 1 pause
    exit /b
)
echo Please install Python 3.11 or newer from https://www.python.org/downloads/
echo Then open this file again. Git, Node.js and npm are not required.
pause
