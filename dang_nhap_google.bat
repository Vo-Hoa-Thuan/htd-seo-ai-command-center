@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================================
echo   KICH HOAT XAC THUC GOOGLE OAUTH2 - HTD COMMAND CENTER
echo ============================================================================
echo.
echo Dang goi trinh duyet mo trang dang nhap Google...
echo.

call .venv\Scripts\activate.bat
python -u scripts\login_google.py

echo.
pause
