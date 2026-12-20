# Wrapper for the daily model side-commentary pass (LAN-191, LAN-228).
# Invoked by Task Scheduler (AI-OM-assist, once a day at 03:00); not part of the
# nightly batch. scripts/run_assist.py waits until that day's batch has finished and
# the nightly locks are free, checks assist.enabled, works through the queue once and
# writes one line per run to logs\assist-<day>.log under the data root. Exit 0 also
# when the model host is offline. This wrapper only finds the interpreter and passes
# the exit code on.
# It takes no lock: the model task must never hold a nightly lock.

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $RepoRoot

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $VenvPython) {
    $Python = $VenvPython
} else {
    $Python = "python"
}
$Script = Join-Path $RepoRoot "scripts\run_assist.py"

$Code = $null
try {
    & $Python -u $Script
    $Code = $LASTEXITCODE
} catch {
    $Code = $null
}
if ($null -eq $Code) {
    $LogDir = Join-Path $RepoRoot "logs"
    if (-not (Test-Path -LiteralPath $LogDir)) {
        New-Item -ItemType Directory -Path $LogDir | Out-Null
    }
    $Line = "[{0}] outcome=error python did not start: {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Python
    Add-Content -LiteralPath (Join-Path $LogDir ("assist-{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))) -Value $Line -Encoding utf8
    exit 1
}
exit $Code
