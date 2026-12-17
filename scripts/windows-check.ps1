# End-to-end check for Windows. Run from the repo root:  powershell -ExecutionPolicy Bypass -File scripts\windows-check.ps1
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
$cli = { param($a) & $py -m three_thousand.cli @a }

Step "install"        { & $py -m pip install -q -e ".[dev]" }
Step "pytest"         { & $py -m pytest }
Step "status"         { & $py -m three_thousand.cli status }
Step "snapshot"       {
    & $py -m three_thousand.cli snapshot
    if ($LASTEXITCODE -ne 0) { return }
    $f = Get-ChildItem data\snapshots\*.jpg | Sort-Object LastWriteTime | Select-Object -Last 1
    Write-Host "Newest snapshot: $($f.FullName) ($($f.Length) bytes)"
    if ($f.Length -lt 2000) { Write-Host "Snapshot suspiciously small"; $global:LASTEXITCODE = 1 }
}
Write-Host "`nWave at the camera during the next step (10 seconds)..." -ForegroundColor Yellow
Step "watch (10s)"    { & $py -m three_thousand.cli watch --max-frames 50 --interval-seconds 0.2 --cooldown-seconds 2 }
Step "events"         { & $py -m three_thousand.cli events --limit 5 }

Write-Host "`n=== SUMMARY ===" -ForegroundColor Cyan
$results.GetEnumerator() | ForEach-Object { Write-Host ("{0,-14} {1}" -f $_.Key, $_.Value) }
Write-Host "Note: 'watch' passes even with no motion; check above for a 'Motion detected' line."
