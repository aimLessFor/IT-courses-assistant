@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run.py --setup
) else (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python run.py --setup
    ) else (
        py -3 run.py --setup
    )
)
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m bot.panel.local %1
if not errorlevel 1 exit /b 0
:failed
pause
exit /b 1
