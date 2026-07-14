@echo off
setlocal
cd /d "%~dp0"
title Wechat Money Ledger

where python.exe >nul 2>nul
if errorlevel 1 goto :python_missing

if exist ".venv\Scripts\python.exe" goto :install
echo [Wechat Money] Creating the local Python environment...
python.exe -m venv ".venv"
if errorlevel 1 goto :error

:install
echo [Wechat Money] Checking dependencies...
"%~dp0.venv\Scripts\python.exe" -m pip install -q -r "%~dp0requirements.txt"
if errorlevel 1 goto :error

echo [Wechat Money] Starting at http://127.0.0.1:5058
"%~dp0.venv\Scripts\python.exe" "%~dp0app.py"
exit /b %errorlevel%

:python_missing
echo [Wechat Money] Python was not found. Install Python 3.10 or newer first.
pause
exit /b 1

:error
echo.
echo [Wechat Money] Startup failed. Review the error message above.
pause
exit /b 1
