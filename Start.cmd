@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run.py
) else (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python run.py
    ) else (
        py -3 run.py
    )
)
if errorlevel 1 pause
