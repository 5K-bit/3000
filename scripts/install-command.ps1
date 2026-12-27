# Makes "3000" work from any folder on this Windows account. Safe to run again.
#   powershell -ExecutionPolicy Bypass -File scripts\install-command.ps1
# - copies the 3000 launcher to ~\bin (added to your PATH if it is missing)
# - sets THREE_THOUSAND_DATA_DIR so events and snapshots always go to this repo's data folder
# - adds a marked block to your PowerShell profile: PowerShell reads a bare 3000 as a number,
#   so pressing Enter on "3000" or "3000 <command>" runs "& 3000 ..." instead
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $repo ".venv\Scripts\3000.exe"
if (-not (Test-Path $launcher)) { throw "Not installed yet: run  .venv\Scripts\python.exe -m pip install -e .  first." }

$bin = Join-Path $HOME "bin"
New-Item -ItemType Directory -Force $bin | Out-Null
Copy-Item $launcher (Join-Path $bin "3000.exe") -Force
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($userPath -split ";" | ForEach-Object { $_.TrimEnd("\") }) -notcontains $bin) {
    [Environment]::SetEnvironmentVariable("Path", ("$userPath".TrimEnd(";") + ";$bin").TrimStart(";"), "User")
}
[Environment]::SetEnvironmentVariable("THREE_THOUSAND_DATA_DIR", (Join-Path $repo "data"), "User")

$block = @'
# >>> 3000 command >>>
if (Get-Module PSReadLine) {
    Set-PSReadLineKeyHandler -Chord Enter -BriefDescription Run3000 -Description "Run 3000 as a command, not a number" -ScriptBlock {
        $line = $null; $cursor = $null
        [Microsoft.PowerShell.PSConsoleReadLine]::GetBufferState([ref]$line, [ref]$cursor)
        if ($line -match '^\s*3000(\s+(--)?[a-z][^\r\n]*)?\s*$') {
            [Microsoft.PowerShell.PSConsoleReadLine]::Replace(0, $line.Length, "& " + $line.Trim())
        }
        [Microsoft.PowerShell.PSConsoleReadLine]::AcceptLine()
    }
}
# <<< 3000 command <<<
'@
$profilePath = $PROFILE.CurrentUserCurrentHost
New-Item -ItemType Directory -Force (Split-Path -Parent $profilePath) | Out-Null
$current = if (Test-Path $profilePath) { [IO.File]::ReadAllText($profilePath) } else { "" }
$clean = [regex]::Replace($current, '(?s)\r?\n?# >>> 3000 command >>>.*?# <<< 3000 command <<<\r?\n?', '')
$new = $clean.TrimEnd() + "`r`n`r`n" + ($block -replace "\r?\n", "`r`n") + "`r`n"
if ($new -ne $current) {
    if ($current) { Copy-Item $profilePath "$profilePath.before-3000.bak" -Force }
    [IO.File]::WriteAllText($profilePath, $new.TrimStart(), (New-Object Text.UTF8Encoding $true))
}
Write-Host "Done. Open a new terminal and type: 3000"
