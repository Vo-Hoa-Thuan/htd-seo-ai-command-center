@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -B -X utf8 scripts\check_operations.py --startup
set "check_result=%errorlevel%"
echo.
echo Chi kiem tra cau hinh va database tai may. Khong goi API hoac gui WordPress.
pause
exit /b %check_result%
