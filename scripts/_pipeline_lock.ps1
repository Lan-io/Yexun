# Shared exclusive pipeline lock for the four daily wrappers (LAN-130).
# CreateFileW FILE_SHARE_NONE, inheritable handle. Not a PID file.
# A second open fails while any handle is open, including a python child
# that inherited this handle after powershell.exe exits.
# Busy -> $null (caller exits 3). Other open errors -> "error" (caller exits 4).
# Wait-AionPipelineLock (LAN-186) retries a busy lock for a bounded time and
# writes wait=lock / lock=acquired marker lines into the stage log first, so the
# cockpit can tell a waiting stage from a missed one.
# Do not parse settings.yaml here.

$script:AionLockSource = @"
using System;
using System.Runtime.InteropServices;
public class AionExclusiveLock {
    [StructLayout(LayoutKind.Sequential)]
    struct SECURITY_ATTRIBUTES {
        public int nLength;
        public IntPtr lpSecurityDescriptor;
        public bool bInheritHandle;
    }
    [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)]
    static extern IntPtr CreateFileW(
        string name, uint access, uint share, ref SECURITY_ATTRIBUTES sa,
        uint disp, uint flags, IntPtr template);
    [DllImport("kernel32.dll", SetLastError=true)]
    public static extern bool CloseHandle(IntPtr handle);
    public static int LastError;
    static readonly IntPtr INVALID = new IntPtr(-1);
    public static IntPtr TryOpen(string path) {
        LastError = 0;
        var sa = new SECURITY_ATTRIBUTES();
        sa.nLength = Marshal.SizeOf(typeof(SECURITY_ATTRIBUTES));
        sa.bInheritHandle = true;
        IntPtr handle = CreateFileW(
            path, 0x80000000u | 0x40000000u, 0, ref sa, 4, 0x80, IntPtr.Zero);
        if (handle == INVALID || handle == IntPtr.Zero) {
            LastError = Marshal.GetLastWin32Error();
            return IntPtr.Zero;
        }
        return handle;
    }
}
"@

function Enter-AionExclusiveLock {
    param([Parameter(Mandatory = $true)][string]$Path)
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    if (-not ("AionExclusiveLock" -as [type])) {
        Add-Type -TypeDefinition $script:AionLockSource -Language CSharp
    }
    $handle = [AionExclusiveLock]::TryOpen($Path)
    if ($handle -eq [IntPtr]::Zero) {
        if ([AionExclusiveLock]::LastError -eq 32) {
            return $null
        }
        return "error"
    }
    return [PSCustomObject]@{
        Handle = $handle.ToInt64()
        Raw    = $handle
    }
}

function Close-AionExclusiveLock {
    param($Lock)
    if ($null -eq $Lock -or $Lock -eq "error") {
        return
    }
    [AionExclusiveLock]::CloseHandle($Lock.Raw) | Out-Null
}

function Write-AionStageMark {
    # One stamped marker line in the stage log, before the data root is resolved:
    # $env:AION_DATA_ROOT\logs when set, else the program root's logs\ (the
    # cockpit reads both, src/aion/cockpit/pipeline.py). Never a start/exit line.
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$LogPrefix,
        [Parameter(Mandatory = $true)][string]$Text
    )
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $day = Get-Date -Format "yyyy-MM-dd"
    $line = "[{0}] {1}" -f $stamp, $Text
    $hint = $env:AION_DATA_ROOT
    if (-not $hint) {
        $hint = $RepoRoot
    }
    $logDir = Join-Path $hint "logs"
    if (-not (Test-Path -LiteralPath $logDir)) {
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    }
    $stageLog = Join-Path $logDir ("{0}-{1}.log" -f $LogPrefix, $day)
    Add-Content -LiteralPath $stageLog -Value $line -Encoding utf8
    Write-Host $line
    return $line
}

function Write-AionLockSkip {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$Stage,
        [Parameter(Mandatory = $true)][string]$LogPrefix,
        [Parameter(Mandatory = $true)][string]$Reason,
        [int]$WaitedSeconds = -1
    )
    $text = "skip=lock reason={0} stage={1}" -f $Reason, $Stage
    if ($WaitedSeconds -ge 0) {
        $text = "{0} waited={1}s" -f $text, $WaitedSeconds
    }
    $line = Write-AionStageMark -RepoRoot $RepoRoot -LogPrefix $LogPrefix -Text $text
    $skipDir = Join-Path $RepoRoot "temp\recovery"
    if (-not (Test-Path -LiteralPath $skipDir)) {
        New-Item -ItemType Directory -Path $skipDir -Force | Out-Null
    }
    Add-Content -LiteralPath (Join-Path $skipDir "pipeline-skips.log") -Value $line -Encoding utf8
}

function Wait-AionPipelineLock {
    # Bounded wait for the pipeline lock (LAN-186). Returns an object:
    #   Outcome "acquired" (Lock set), "busy" (still held after MaxWaitSeconds),
    #   or "error" (open failed for another reason; no retry). Waited = seconds.
    # MaxWaitSeconds 0 keeps the old single attempt. Nothing is written when the
    # first attempt succeeds, so an uncontended night logs exactly as before.
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$Stage,
        [Parameter(Mandatory = $true)][string]$LogPrefix,
        [Parameter(Mandatory = $true)][int]$MaxWaitSeconds,
        [int]$PollSeconds = 15
    )
    $begin = Get-Date
    $lock = Enter-AionExclusiveLock -Path $Path
    if ($lock -eq "error") {
        return [PSCustomObject]@{ Outcome = "error"; Lock = $null; Waited = 0 }
    }
    if ($null -ne $lock) {
        return [PSCustomObject]@{ Outcome = "acquired"; Lock = $lock; Waited = 0 }
    }
    if ($MaxWaitSeconds -le 0) {
        return [PSCustomObject]@{ Outcome = "busy"; Lock = $null; Waited = 0 }
    }
    if ($PollSeconds -lt 1) {
        $PollSeconds = 1
    }
    Write-AionStageMark -RepoRoot $RepoRoot -LogPrefix $LogPrefix -Text ("wait=lock stage={0} max={1}s" -f $Stage, $MaxWaitSeconds) | Out-Null
    $deadline = $begin.AddSeconds($MaxWaitSeconds)
    while ($true) {
        $left = ($deadline - (Get-Date)).TotalMilliseconds
        if ($left -le 0) {
            break
        }
        Start-Sleep -Milliseconds ([int][Math]::Min($PollSeconds * 1000, $left))
        $lock = Enter-AionExclusiveLock -Path $Path
        $waited = [int][Math]::Round(((Get-Date) - $begin).TotalSeconds)
        if ($lock -eq "error") {
            return [PSCustomObject]@{ Outcome = "error"; Lock = $null; Waited = $waited }
        }
        if ($null -ne $lock) {
            Write-AionStageMark -RepoRoot $RepoRoot -LogPrefix $LogPrefix -Text ("lock=acquired stage={0} waited={1}s" -f $Stage, $waited) | Out-Null
            return [PSCustomObject]@{ Outcome = "acquired"; Lock = $lock; Waited = $waited }
        }
    }
    $waited = [int][Math]::Round(((Get-Date) - $begin).TotalSeconds)
    return [PSCustomObject]@{ Outcome = "busy"; Lock = $null; Waited = $waited }
}
