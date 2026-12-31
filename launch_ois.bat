@echo off
setlocal
set "HERE=%~dp0"
set "VENV_PY=%HERE%.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
    echo [ois-launcher] First-time setup: creating .venv and installing dependencies...
    python -m venv "%HERE%.venv"
    if errorlevel 1 (
        echo Error: Python 3 not found. Install Python from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    "%VENV_PY%" -m pip install --upgrade pip >nul 2>&1
    "%VENV_PY%" -m pip install -r "%HERE%requirements.txt"
) else (
    "%VENV_PY%" -c "import pefile" >nul 2>&1 || "%VENV_PY%" -m pip install -r "%HERE%requirements.txt"
)

if "%~1"=="" goto :run_plain
if "%~1"=="--from-game" goto :run_plain
if "%~1"=="--steam-cmd" goto :run_plain
"%VENV_PY%" "%HERE%ois_launcher.py" --steam-cmd %*
goto :eof

:run_plain
"%VENV_PY%" "%HERE%ois_launcher.py" %*
