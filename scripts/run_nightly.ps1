# Sequential nightly batch (LAN-196): one entry runs the four daily wrappers in
# order - basic, standard, report, registration - each starting only after the
# previous one has exited. This removes the fixed-time collisions of the four
# separate tasks (02:30 / 03:30 / 04:00 / 04:15).
#
# Each stage is the unchanged wrapper run as its own powershell.exe child, so the
# wrapper still takes the pipeline lock, writes its own start / exit lines and
# keeps its own limits (basic 3000 s). A failed stage does not stop the later
# ones; every stage result is recorded in logs\nightly-<day>.log under the data
# root, which the cockpit reads (src/aion/cockpit/pipeline.py).
#
# Per-stage outer limit: if a wrapper is still running after its limit, its whole
# process tree is killed (taskkill /T /F, which also closes the inherited pipeline
# lock handle), and timeout=stage plus exit=5 are appended to that stage's log, the
# same lines basic writes at its own limit.
#
# This entry holds temp\recovery\nightly.lock for its whole run, so two nightly
# runs never overlap. It does not hold the pipeline lock between stages.
# Manual single-stage reruns stay as before: run the stage wrapper directly.
#
# Exit codes: 0 all stages exit 0; 1 at least one stage did not; 3 another nightly
# run holds nightly.lock; 4 the lock could not be opened.
# Task Scheduler passes no arguments; the parameters exist for tests.

param(
    [ValidateRange(1, 14400)][int]$BasicLimitSeconds = 3300,
    [ValidateRange(1, 14400)][int]$StandardLimitSeconds = 3000,
    [ValidateRange(1, 14400)][int]$ReportLimitSeconds = 1800,
    [ValidateRange(1, 14400)][int]$RegistrationLimitSeconds = 1800
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $RepoRoot

. (Join-Path $PSScriptRoot "_pipeline_lock.ps1")

$Stages = @(
    @{ Name = "basic";        Script = "run_basic_all.ps1";          Prefix = "basic-all";    Limit = $BasicLimitSeconds },
    @{ Name = "standard";     Script = "run_standard_all.ps1";       Prefix = "standard-all"; Limit = $StandardLimitSeconds },
    @{ Name = "report";       Script = "run_report_daily.ps1";       Prefix = "report-daily"; Limit = $ReportLimitSeconds },
    @{ Name = "registration"; Script = "run_registration_daily.ps1"; Prefix = "registration"; Limit = $RegistrationLimitSeconds }
)

$NightlyLock = Enter-AionExclusiveLock -Path (Join-Path $RepoRoot "temp\recovery\nightly.lock")
if ($NightlyLock -eq "error") {
    Write-AionStageMark -RepoRoot $RepoRoot -LogPrefix "nightly" -Text "skip=lock reason=lock_error stage=nightly" | Out-Null
    exit 4
}
if ($null -eq $NightlyLock) {
    Write-AionStageMark -RepoRoot $RepoRoot -LogPrefix "nightly" -Text "skip=lock reason=nightly_busy stage=nightly" | Out-Null
    exit 3
}

try {
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $VenvPython) {
    $Python = $VenvPython
} else {
    $Python = "python"
}

. (Join-Path $PSScriptRoot "_data_root.ps1")
$DataRoot = Get-AionDataRoot -RepoRoot $RepoRoot -Python $Python
$LogDir = Join-Path $DataRoot "logs"
if (-not (Test-Path -LiteralPath $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir | Out-Null
}
# One business day for the whole run: the wrappers started after midnight use
# the same calendar day, since the run starts at 02:30.
$Day = Get-Date -Format "yyyy-MM-dd"
$LogFile = Join-Path $LogDir ("nightly-{0}.log" -f $Day)

function Write-NightlyLine {
    param([Parameter(Mandatory = $true)][string]$Text)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Text
    Add-Content -LiteralPath $LogFile -Value $line -Encoding utf8
    Write-Host $line
}

$Shell = Join-Path $PSHOME "powershell.exe"
if (-not (Test-Path -LiteralPath $Shell)) {
    $Shell = "powershell.exe"
}

Write-NightlyLine ("start mode=sequential stages={0}" -f (($Stages | ForEach-Object { $_.Name }) -join ","))
$Failed = @()
foreach ($Stage in $Stages) {
    $Wrapper = Join-Path $PSScriptRoot $Stage.Script
    Write-NightlyLine ("stage={0} begin limit={1}s" -f $Stage.Name, $Stage.Limit)
    $Begin = Get-Date
    $Code = $null
    if (-not (Test-Path -LiteralPath $Wrapper)) {
        Write-NightlyLine ("stage={0} wrapper_missing script={1}" -f $Stage.Name, $Stage.Script)
        $Code = 1
    } else {
        $Info = New-Object System.Diagnostics.ProcessStartInfo
        $Info.FileName = $Shell
        $Info.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}"' -f $Wrapper
        $Info.WorkingDirectory = $RepoRoot
        $Info.UseShellExecute = $false
        $Child = [System.Diagnostics.Process]::Start($Info)
        if (-not $Child.WaitForExit([int]$Stage.Limit * 1000)) {
            & taskkill.exe /PID $Child.Id /T /F 2>&1 | Out-Null
            $Child.WaitForExit(60000) | Out-Null
            $Code = 5
            $StageLog = Join-Path $LogDir ("{0}-{1}.log" -f $Stage.Prefix, $Day)
            $Now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
            Add-Content -LiteralPath $StageLog -Value ("[{0}] timeout=stage stage={1} limit={2}s by=nightly" -f $Now, $Stage.Name, $Stage.Limit) -Encoding utf8
            Add-Content -LiteralPath $StageLog -Value ("[{0}] exit=5" -f $Now) -Encoding utf8
            Write-NightlyLine ("stage={0} timeout limit={1}s" -f $Stage.Name, $Stage.Limit)
        } else {
            $Code = $Child.ExitCode
        }
        $Child.Dispose()
    }
    $Seconds = [int][Math]::Round(((Get-Date) - $Begin).TotalSeconds)
    Write-NightlyLine ("stage={0} end code={1} seconds={2}" -f $Stage.Name, $Code, $Seconds)
    if ($Code -ne 0) {
        $Failed += $Stage.Name
    }
}

if ($Failed.Count -gt 0) {
    Write-NightlyLine ("end failed={0}" -f ($Failed -join ","))
    exit 1
}
Write-NightlyLine "end failed=none"
exit 0
} finally {
    Close-AionExclusiveLock -Lock $NightlyLock
}
