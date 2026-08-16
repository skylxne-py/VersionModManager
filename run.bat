@echo off
REM Launch Version Mod Manager using the project's virtual environment.
setlocal
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "PYW=%ROOT%.venv\Scripts\pythonw.exe"

if not exist "%PY%" (
    echo [VMM] Virtual environment not found. Creating it now...
    python -m venv "%ROOT%.venv" || goto :error
    "%PY%" -m pip install --upgrade pip >nul
    "%PY%" -m pip install -r "%ROOT%requirements.txt" || goto :error
)

REM No arguments: launch detached with no console window.
REM With arguments (e.g. --selftest): run in this console so output is visible.
if "%~1"=="" (
    start "" "%PYW%" "%ROOT%main.py"
) else (
    "%PY%" "%ROOT%main.py" %*
)
exit /b 0

:error
echo [VMM] Setup failed. Is Python 3.10+ installed and on PATH?
pause
exit /b 1
