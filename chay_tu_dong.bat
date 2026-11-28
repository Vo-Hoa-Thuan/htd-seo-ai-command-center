@echo off
setlocal
cd /d "%~dp0"
echo Mo SEO Agent: chon phuong an, duyet Plan, kiem tra QA va tu xuat bai.
call "%~dp0run_windows.bat"
exit /b %errorlevel%
