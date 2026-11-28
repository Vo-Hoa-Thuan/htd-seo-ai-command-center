param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$appRoot = Split-Path -Parent $PSScriptRoot
$appUrl = 'http://127.0.0.1:8501'
$launcherMutex = New-Object System.Threading.Mutex($false, 'Local\HTDSEOAI_Launcher_8501')
$ownsLauncher = $false

function Test-AppReady {
    try {
        $reply = Invoke-WebRequest -UseBasicParsing -Uri "$appUrl/_stcore/health" -TimeoutSec 1 -MaximumRedirection 0
        return $reply.StatusCode -eq 200 -and $reply.Content.Trim() -eq 'ok'
    } catch { return $false }
}

try {
    try { $ownsLauncher = $launcherMutex.WaitOne(20000) }
    catch [System.Threading.AbandonedMutexException] { $ownsLauncher = $true }
    if (-not $ownsLauncher) { throw 'Another launcher is busy. Please try again shortly.' }
    if (-not (Test-AppReady)) {
        $appPython = Join-Path $appRoot '.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $appPython -PathType Leaf)) {
            throw 'Missing .venv Python. Restore the installed environment before opening the app.'
        }
        if (-not (Test-Path -LiteralPath (Join-Path $appRoot '.env') -PathType Leaf)) {
            throw 'Missing .env configuration. Restore your existing configuration before opening the app.'
        }
        & $appPython -B -X utf8 (Join-Path $appRoot 'scripts\check_operations.py') --startup
        if ($LASTEXITCODE -ne 0) {
            throw 'Startup checks failed. No app or worker started. Review the reported configuration/database checks.'
        }
        $logDir = Join-Path $appRoot 'logs'
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
        $appProcess = Start-Process -FilePath $appPython -ArgumentList @(
            '-B', 'scripts/run_app.py',
            '--server.address', '127.0.0.1', '--server.port', '8501',
            '--server.headless', 'true', '--browser.gatherUsageStats', 'false'
        ) -WorkingDirectory $appRoot -WindowStyle Hidden -PassThru `
          -RedirectStandardOutput (Join-Path $logDir 'app_launcher.out.log') `
          -RedirectStandardError (Join-Path $logDir 'app_launcher.err.log')
        $ready = $false
        for ($attempt = 0; $attempt -lt 60; $attempt++) {
            if (Test-AppReady) { $ready = $true; break }
            if ($appProcess.HasExited) { break }
            Start-Sleep -Milliseconds 500
        }
        if (-not $ready) {
            if (-not $appProcess.HasExited) {
                & taskkill.exe /PID $appProcess.Id /T /F 2>$null | Out-Null
            }
            throw 'App is not ready. See logs/app_launcher.err.log. No data was reset.'
        }
        Write-Output 'HTD SEO AI started.'
    } else {
        Write-Output 'HTD SEO AI is already running; using the existing app.'
    }
} catch {
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if ($ownsLauncher) { $launcherMutex.ReleaseMutex() }
    $launcherMutex.Dispose()
}

if (-not $NoBrowser) { Start-Process ($appUrl + '/SEO_Agent') }
