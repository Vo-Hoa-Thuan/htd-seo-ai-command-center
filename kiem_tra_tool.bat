@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
set "test_failure=0"
set "test_log_dir=logs\checks_%RANDOM%_%RANDOM%"
echo HTD SEO AGENT - KIEM TRA CODE
echo MOCK: khong goi API that, khong gui WordPress, dung DB tam rieng.
echo.
if not exist ".venv\Scripts\python.exe" (
    echo LOI: Khong tim thay Python trong .venv cua du an.
    set "test_failure=1"
    goto finish
)
if /i "%~1"=="--quick" goto quick
if /i "%~1"=="--full" goto full
echo 1. Kiem tra nhanh: giao dien Agent, Plan, worker va gui nhap mock.
echo 2. Toan bo test: toi da 30 phut; moi module toi da 120 giay.
choice /c 12 /n /m "Chon 1 hoac 2: "
if errorlevel 2 goto full
goto quick

:quick
if not exist "%test_log_dir%" mkdir "%test_log_dir%"
for %%T in (test_42_seo_agent test_45_agent_plan_execution test_46_cloud_worker test_47_agent_auto_draft test_48_priority_campaign test_63_manual_operations test_64_operation_preflight) do (
    echo Dang kiem tra %%T ...
    ".venv\Scripts\python.exe" -B scripts\recovery_verify.py --timeout 60 -- -q "tests\%%T.py" -p no:cacheprovider --tb=short --junitxml="%test_log_dir%\user_%%T.xml" >"%test_log_dir%\user_%%T.log" 2>&1
    if errorlevel 1 set "test_failure=1"
    type "%test_log_dir%\user_%%T.log"
    echo.
)
goto finish

:full
".venv\Scripts\python.exe" -B scripts\run_tests.py
if errorlevel 1 set "test_failure=1"
goto finish

:finish
echo.
if "%test_failure%"=="0" (
    echo PASS - cac kiem tra da chon deu dat. Xem chi tiet trong logs.
) else (
    echo FAIL hoac TIMEOUT - xem module bao loi va log. Khong tinh la PASS.
)
echo Test MOCK khong chung minh API that, chat luong bai that hoac cloud 24/7.
if "%~1"=="" pause
exit /b %test_failure%
