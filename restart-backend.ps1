# Restarts ONLY this checkout's backend (:8000). Double-click
# "Restart Backend.bat" instead of running this by hand.
#
# WHY IT EXISTS. The backend reads the code once at startup, so a fix can be
# pushed, pulled and still invisible, because the process serving :8000
# started days earlier. Closing the BROWSER does nothing — the browser is only
# a window onto this process. (Since 2026-12-03 the server also watches
# backend/app/ and reloads itself, so after ONE restart on this change a plain
# `git pull` is enough; this script is for that first restart, for changes to
# run_local.py or .env, and for a backend that has died.)
#
# Portable on purpose: everything is derived from this file's own location, so
# it works in anyone's clone, not just the machine it was written on.

$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
$logs = Join-Path $root "logs"

if (-not (Test-Path $python)) {
    Write-Host "  Could not find the virtual environment at:"
    Write-Host "    $python"
    Write-Host "  Create it first (from backend\): python -m venv .venv"
    Write-Host "    then: .venv\Scripts\python.exe -m pip install -e "".[dev]"""
    exit 1
}
if (-not (Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }

$conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($conn) {
    $old = Get-CimInstance Win32_Process -Filter "ProcessId=$($conn.OwningProcess)"
    Write-Host "  Stopping the old backend (PID $($old.ProcessId), running since $($old.CreationDate))"
    Stop-Process -Id $conn.OwningProcess -Force
    Start-Sleep -Milliseconds 800
} else {
    Write-Host "  Nothing was listening on :8000 - the backend was already down."
}

Write-Host "  Starting a fresh one..."

# A backend started from inside the Claude desktop app belongs to that app's
# job object and dies the next time Claude updates itself (2026-10-01). Where
# the keep-alive scheduled task exists, start through it — Task Scheduler's
# children are not in that job. Otherwise launch it directly.
$task = Get-ScheduledTask -TaskName "Credit Memo Builder keep-alive" -ErrorAction SilentlyContinue
if ($task) {
    Start-ScheduledTask -TaskName "Credit Memo Builder keep-alive"
} else {
    Start-Process -FilePath $python `
        -ArgumentList "run_local.py" `
        -WorkingDirectory (Join-Path $root "backend") `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs "backend.out.log") `
        -RedirectStandardError (Join-Path $logs "backend.err.log")
}

$up = $null
foreach ($i in 1..20) {
    Start-Sleep -Seconds 1
    $up = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($up) { break }
}

Write-Host ""
if ($up) {
    $new = Get-CimInstance Win32_Process -Filter "ProcessId=$($up.OwningProcess)"
    Write-Host "  OK - backend is up (PID $($new.ProcessId), started $($new.CreationDate))"
    Write-Host "  Reload the page in your browser."
} else {
    Write-Host "  It has not come back up yet. Check logs\backend.err.log;"
    Write-Host "  restarting the computer also starts it, where a logon task is set up."
}
