@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\launch_app.ps1"
if errorlevel 1 (
    echo.
    echo Khong mo duoc HTD SEO AI. Xem thong bao loi phia tren.
    pause
    exit /b 1
)
exit /b 0
 