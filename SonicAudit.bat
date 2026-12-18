@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
set "PYTHONPATH=%ROOT%src"
set "PYTHONUTF8=1"

if exist "%ROOT%.venv\Scripts\python.exe" (
    set "PY=%ROOT%.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

echo Starting SonicAudit Hi-Fi Forensic Studio...
"%PY%" -m sonicaudit ui --port 8765
pause
