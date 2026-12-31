@echo off
setlocal
set "HERE=%~dp0"
if exist "%HERE%.venv\Scripts\python.exe" (
    "%HERE%.venv\Scripts\python.exe" "%HERE%ois_launcher.py" %*
) else (
    python "%HERE%ois_launcher.py" %*
)
