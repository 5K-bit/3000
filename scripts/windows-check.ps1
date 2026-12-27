# End-to-end check for Windows. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\windows-check.ps1
# Optional: set $env:OBEOS_EVENT_URL first to also test delivery to a running OBEOS Event API, e.g.
#   $env:OBEOS_EVENT_URL = "http://127.0.0.1:8000/events/v1/publish"
# Optional: choose the camera (default 0), e.g. $env:THREE_THOUSAND_SOURCE = "auto"
# Creates .venv if missing, installs, runs pytest, then exercises the real camera.
$ErrorActionPreference = "Continue"
$results = [ordered]@{}
function Step($name, [scriptblock]$body) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    try { & $body; $ok = ($LASTEXITCODE -eq 0 -or $null -eq $LASTEXITCODE) } catch { Write-Host $_; $ok = $false }
    $script:results[$name] = if ($ok) { "PASS" } else { "FAIL" }
}

if (-not (Test-Path .venv)) { python -m venv .venv }
$py = ".\.venv\Scripts\python.exe"

Step "install"        { & $py -m pip install -q -e ".[dev]" }
Step "pytest"         { & $py -m pytest }
Step "health"         { & $py -m three_thousand.cli health }
Step "diagnose"       { & $py -m three_thousand.cli diagnose }
Step "status"         { & $py -m three_thousand.cli status }
Step "snapshot"       {
    & $py -m three_thousand.cli snapshot
    if ($LASTEXITCODE -ne 0) { return }
    $f = Get-ChildItem data\snapshots\*.jpg | Sort-Object LastWriteTime | Select-Object -Last 1
    Write-Host "Newest snapshot: $($f.FullName) ($($f.Length) bytes)"
    if ($f.Length -lt 2000) { Write-Host "Snapshot suspiciously small"; $global:LASTEXITCODE = 1 }
    Write-Host "Opening the snapshot: it should show what the camera sees (not a black image)." -ForegroundColor Yellow
    try { Start-Process $f.FullName } catch { Write-Host "Could not open it automatically; open it by hand." }
}
Write-Host "`nNext: 10 seconds of motion detection. Keep waving at the camera the whole time." -ForegroundColor Yellow
3..1 | ForEach-Object { Write-Host "Starting in $_..."; Start-Sleep -Seconds 1 }
Step "watch (10s)"    {
    & $py -m three_thousand.cli watch --max-frames 50 --interval-seconds 0.2 --cooldown-seconds 2 | Tee-Object -Variable watchOut
    $code = $LASTEXITCODE
    if ($code -eq 0 -and ($watchOut | Out-String) -notmatch "Motion detected") {
        Write-Host "No motion was detected. Read the 'Processed ... peak motion' line above:" -ForegroundColor Yellow
        Write-Host "  mean brightness near 0 = the camera image is black (cover/shutter/no light);" -ForegroundColor Yellow
        Write-Host "  peak 0.0000 = the picture never changed (frozen camera);" -ForegroundColor Yellow
        Write-Host "  peak below the threshold = the motion was too small: wave closer/larger." -ForegroundColor Yellow
        $code = 1
    }
    $global:LASTEXITCODE = $code
}
Step "events"         { & $py -m three_thousand.cli events --limit 5 }

if ($env:OBEOS_EVENT_URL) {
    Step "publish-test" { & $py -m three_thousand.cli publish-test }
} else {
    Write-Host "`n(publish-test skipped: set `$env:OBEOS_EVENT_URL to a running OBEOS Event API to include it)" -ForegroundColor DarkGray
    $results["publish-test"] = "SKIP"
}

Write-Host "`n=== SUMMARY ===" -ForegroundColor Cyan
$results.GetEnumerator() | ForEach-Object { Write-Host ("{0,-14} {1}" -f $_.Key, $_.Value) }
if ($results.Values -contains "FAIL") { exit 1 }
