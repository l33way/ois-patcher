@echo off
setlocal
set "HERE=%~dp0"
set "PY=python"
if exist "%HERE%.venv\Scripts\python.exe" set "PY=%HERE%.venv\Scripts\python.exe"

if "%~1"=="" goto :run_plain
if "%~1"=="--from-game" goto :run_plain
if "%~1"=="--steam-cmd" goto :run_plain
"%PY%" "%HERE%ois_launcher.py" --steam-cmd %*
goto :eof

:run_plain
"%PY%" "%HERE%ois_launcher.py" %*
