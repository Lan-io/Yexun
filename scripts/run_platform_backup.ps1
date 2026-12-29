# Platform-state backup wrapper (LAN-277).
# Calls scripts\backup_platform_state.py. Does not register a scheduled task.
# Does not embed a passphrase, key, token, or platform root. DPAPI is not used.
# -Root must be an existing directory; -Output must not exist yet.
# For rotate-key, -Keyring and -PassphraseFile are created when absent.

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("backup", "verify", "restore", "rotate-key")]
    [string]$Command,
    [string]$Root = "",
    [string]$Output = "",
    [string]$Archive = "",
    [string]$Dest = "",
    [string]$Keyring = "",
    [string]$KeyId = "",
    [string]$PassphraseFile = "",
    [string[]]$Bind = @()
)

$ErrorActionPreference = "Stop"
function Stop-Backup([string]$Message) {
    [Console]::Error.WriteLine($Message)
    exit 2
}
if ($Command -eq "backup" -and $Root -eq "") { Stop-Backup "Root is required" }
if ($Command -eq "backup" -and $Output -eq "") { Stop-Backup "Output is required" }
if (($Command -eq "verify" -or $Command -eq "restore") -and $Archive -eq "") { Stop-Backup "Archive is required" }
if ($Command -eq "restore" -and $Dest -eq "") { Stop-Backup "Dest is required" }
if ($Command -eq "rotate-key" -and ($Keyring -eq "" -or $KeyId -eq "" -or $PassphraseFile -eq "")) {
    Stop-Backup "rotate-key needs Keyring, KeyId, and PassphraseFile"
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$Entry = Join-Path $PSScriptRoot "backup_platform_state.py"
if (-not (Test-Path -LiteralPath $Python)) { Stop-Backup "venv python was not found" }
if (-not (Test-Path -LiteralPath $Entry)) { Stop-Backup "backup entry was not found" }

$argList = @("-u", $Entry, $Command)
function Add-Pair([string]$Name, [string]$Value) {
    if ($Value -ne "") {
        $script:argList += @($Name, $Value)
    }
}
Add-Pair "--root" $Root
Add-Pair "--output" $Output
Add-Pair "--archive" $Archive
Add-Pair "--dest" $Dest
Add-Pair "--keyring" $Keyring
Add-Pair "--key-id" $KeyId
Add-Pair "--passphrase-file" $PassphraseFile
foreach ($item in $Bind) {
    $script:argList += @("--bind", $item)
}

$ErrorActionPreference = 'Continue'
& $Python -X utf8 @argList
$rc = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($null -eq $rc) { exit 1 }
exit $rc
