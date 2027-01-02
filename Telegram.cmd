@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
echo Временный запуск Mini App для демонстрации.
echo Cloudflare получит доступ к трафику панели через публичный HTTPS-адрес.
echo Используйте учебные данные. Для остановки нажмите Ctrl+C.
choice /C YN /M "Открыть временный адрес и запустить бота? Y - да, N - выход"
if not "%errorlevel%"=="1" exit /b 0
where cloudflared.exe >nul 2>nul
if not errorlevel 1 goto launch
if exist "%ProgramFiles%\cloudflared\cloudflared.exe" goto launch
if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" goto launch
where winget.exe >nul 2>nul
if errorlevel 1 goto missing
choice /C YN /M "Установить cloudflared через WinGet? Y - да, N - выход"
if not "%errorlevel%"=="1" exit /b 0
winget install --id Cloudflare.cloudflared --exact --source winget
if errorlevel 1 goto missing
:launch
set "IT_COURSES_TUNNEL=1"
call "%~dp0Start.cmd"
exit /b
:missing
echo Установите cloudflared и запустите Telegram.cmd заново.
echo https://developers.cloudflare.com/tunnel/downloads/
pause
exit /b 1
