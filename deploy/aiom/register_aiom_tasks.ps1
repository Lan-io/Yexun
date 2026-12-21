<#
  Register the four AI-OM daily tasks to run as the local non-admin account aiomsvc
  ("run whether user is logged on or not"). S4U registration for another local account is
  refused on this host (E_ACCESSDENIED), so the tasks use a stored password: a fresh random
  password is generated here, handed only to Task Scheduler, and never shown or saved.
  Every run re-registers the four tasks (the password changes), keeping each task's current
  enabled/disabled state; a task that does not exist yet is created Disabled.
  Any other task that runs as aiomsvc (e.g. a hand-registered cleanup task) gets the new password too.
  The password change cannot be atomic: one failed registration does not stop the others, and the
  script ends with exit 1 listing the tasks still on the old password. Rerun it until it exits 0.
  -Test    : also run report/registration wrappers once as aiomsvc against a scratch data root.
  -Enable  : register all four enabled (cutover only, owner-approved). Same as -Fixed.
  -Disable : register all five (four fixed + nightly) disabled (rollback).
  LAN-196 sequential nightly batch: one more task, AI-OM-nightly (02:30, run_nightly.ps1), runs the
  four wrappers in order. It is created Disabled. The two schedules are never both on:
  -Sequential : AI-OM-nightly enabled; the four stage tasks stay enabled with NO trigger, so they only
                run when started by hand (single-stage rerun, docs/ops-windows-recovery.md). Owner-approved switch.
  -Fixed      : the four stage tasks back on their daily triggers, AI-OM-nightly disabled (rollback).
  No switch keeps every task's current state and trigger (password rotation only).
  LAN-191 model side-commentary: AI-OM-assist (run_assist.ps1, once a day at 13:00, LAN-237; LAN-228: it works
  through the queue once, so the model host is idle the rest of the day; an administrator may also start it from
  the cockpit), created Disabled and never touched by the switches above: -EnableAssist / -DisableAssist only
  (owner-approved). Registering a task replaces its security descriptor, so after AI-OM-assist is registered this
  script runs assist_run_acl.ps1, which gives aionweb (the cockpit web account) the right to START that one task
  and nothing else (skipped while aionweb does not exist). It does not touch any password.
  Host-specific template for aiom; runbook: docs/ops-migrate-gw-to-vm.md.
  Usage (elevated, on aiom): powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\register_aiom_tasks.ps1 [-Test] [-Fixed|-Enable|-Sequential|-Disable] [-EnableAssist|-DisableAssist]
#>
param([switch]$Test, [switch]$Enable, [switch]$Disable, [switch]$Sequential, [switch]$Fixed, [switch]$EnableAssist, [switch]$DisableAssist, [string]$ScratchRoot = 'C:\aiom-migration\parity')
$ErrorActionPreference = 'Stop'
if ($Enable) { $Fixed = [switch]$true }
if (@($Fixed, $Disable, $Sequential | Where-Object { $_ }).Count -gt 1) { throw '-Enable/-Fixed, -Sequential and -Disable are exclusive' }
if ($EnableAssist -and $DisableAssist) { throw '-EnableAssist and -DisableAssist are exclusive' }
$repo = 'C:\ai-om-platform'; $user = "$env:COMPUTERNAME\aiomsvc"
$chars = [char[]]'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#%^*-_=+'
$rng = [Security.Cryptography.RandomNumberGenerator]::Create(); $b = New-Object byte[] 40; $rng.GetBytes($b)
$pw = 'Aa1!' + (-join ($b | ForEach-Object { $chars[$_ % $chars.Length] }))
Set-LocalUser -Name aiomsvc -Password (ConvertTo-SecureString $pw -AsPlainText -Force)
function Wrapper-Action($script, $extraEnv) {
  $ps1 = Join-Path $repo "scripts\$script"
  if ($extraEnv) { $arg = "-NoProfile -ExecutionPolicy Bypass -Command `"$extraEnv & '$ps1'; exit `$LASTEXITCODE`"" }
  else { $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$ps1`"" }
  New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg -WorkingDirectory $repo
}
try {
  if ($Test) {
    foreach ($w in 'run_report_daily.ps1','run_registration_daily.ps1') {
      $n = "AI-OM-TEST-$($w -replace '\.ps1$','')"
      Register-ScheduledTask -TaskName $n -Action (Wrapper-Action $w "`$env:AION_DATA_ROOT='$ScratchRoot';") -User $user -Password $pw -RunLevel Limited -Settings (New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 30)) -Force | Out-Null
      Start-ScheduledTask -TaskName $n; Start-Sleep 2
      while ((Get-ScheduledTask -TaskName $n).State -eq 'Running') { Start-Sleep 2 }
      "$n result=$((Get-ScheduledTaskInfo -TaskName $n).LastTaskResult)"
      Unregister-ScheduledTask -TaskName $n -Confirm:$false
    }
  }
  # Always re-register the real tasks: the password just changed.
  if ($true) {
    $defs = @(
      @{N='AI-OM-basic-daily';        S='run_basic_all.ps1';          T='02:30'; L=(New-TimeSpan -Hours 3);    D='AI-OM-Platform daily read-only basic --all'},
      @{N='AI-OM-standard-daily';     S='run_standard_all.ps1';       T='03:30'; L=(New-TimeSpan -Hours 4);    D='AI-OM-Platform daily read-only standard --all'},
      @{N='AI-OM-report-daily';       S='run_report_daily.ps1';       T='04:00'; L=(New-TimeSpan -Minutes 30); D='AI-OM-Platform daily inspection report (HTML + analysis.json, no markdown)'},
      @{N='AI-OM-registration-daily'; S='run_registration_daily.ps1'; T='04:15'; L=(New-TimeSpan -Minutes 30); D='AI-OM-Platform daily registration.xlsx then rebuild cockpit index (after report 04:00)'}
    )
    # LAN-196: the four stages in order from one task. Stage limits in run_nightly.ps1 add up to under 3 hours.
    $nightlyDef = @{N='AI-OM-nightly'; Script='run_nightly.ps1'; At='02:30'; L=(New-TimeSpan -Hours 4); D='AI-OM-Platform nightly batch: basic, standard, report, registration in order (LAN-196)'}
    foreach ($d in $defs) { $d.Mode = 'fixed' }
    $nightlyDef.S = $nightlyDef.Script; $nightlyDef.T = $nightlyDef.At; $nightlyDef.Mode = 'sequential'
    $defs += $nightlyDef
    # LAN-191 / LAN-228 / LAN-237: model side-commentary queue, once a day at 13:00 (host local time, UTC+8 on aiom);
    # not part of the nightly batch. 2 hours: up to 30 minutes waiting for the batch (a hand start only), a 60-minute
    # queue budget, then the last item.
    $assistDef = @{N='AI-OM-assist'; Script='run_assist.ps1'; At='13:00'; L=(New-TimeSpan -Hours 2); D='AI-OM-Platform model side-commentary, one pass a day at 13:00 or started from the cockpit (LAN-191, LAN-228, LAN-237)'}
    $assistDef.S = $assistDef.Script; $assistDef.T = $assistDef.At; $assistDef.Mode = 'assist'
    $defs += $assistDef
    # LAN-172: a failure must not leave the remaining tasks on the old password.
    $stale = @()
    foreach ($d in $defs) {
      try {
        $set = @{ StartWhenAvailable=$true; AllowStartIfOnBatteries=$true; DontStopIfGoingOnBatteries=$true; ExecutionTimeLimit=$d.L }
        $existing = Get-ScheduledTask -TaskName $d.N -ErrorAction SilentlyContinue
        $keepOn = $existing -and $existing.State -ne 'Disabled'
        # @($null).Count is 1: count real triggers only, or a trigger-less task reads as scheduled.
        $keepManual = $existing -and @($existing.Triggers | Where-Object { $_ }).Count -eq 0
        if ($d.Mode -eq 'assist') {
          if ($EnableAssist) { $on = $true } elseif ($DisableAssist) { $on = $false } else { $on = [bool]$keepOn }
        }
        elseif ($Disable) { $on = $false }
        elseif ($Fixed) { $on = $d.Mode -eq 'fixed' }
        elseif ($Sequential) { $on = $true }
        else { $on = [bool]$keepOn }
        # A stage task is manual-only (no trigger) while the sequential schedule is in use.
        $manualOnly = $false
        if ($d.Mode -eq 'fixed') {
          if ($Sequential) { $manualOnly = $true }
          elseif (-not $Fixed) { $manualOnly = [bool]$keepManual }
        }
        if (-not $on) { $set.Disable = $true }
        $reg = @{ TaskName=$d.N; Action=(Wrapper-Action $d.S $null); User=$user; Password=$pw; RunLevel='Limited'; Description=$d.D; Force=$true }
        if (-not $manualOnly) { $reg.Trigger = New-ScheduledTaskTrigger -Daily -At $d.T }
        if ($d.Mode -eq 'assist') {
          # LAN-228: daily trigger only, no repetition (the old 30-minute repetition kept the model loaded all day).
          # A missed 13:00 start is not caught up later in the day.
          $set.MultipleInstances = 'IgnoreNew'
          $set.StartWhenAvailable = $false
        }
        $settings = New-ScheduledTaskSettingsSet @set
        Register-ScheduledTask @reg -Settings $settings | Out-Null
      } catch { $stale += $d.N; "register failed: $($d.N): $($_.Exception.Message)" }
    }
    # LAN-237: registering AI-OM-assist replaced its security descriptor; put aionweb's right to start it back.
    # Only that one task, only the right to run it. A failure here is not a password problem: rerun the step alone.
    $aclFailed = $false
    if (Get-LocalUser -Name 'aionweb' -ErrorAction SilentlyContinue) {
      try { & (Join-Path $PSScriptRoot 'assist_run_acl.ps1') } catch { $aclFailed = $true; "assist run right failed: $($_.Exception.Message)" }
    } else { 'aionweb not found: assist run right skipped' }
    # Other tasks stored with the aiomsvc password (not created by this script): update the password in place.
    $own = $defs | ForEach-Object { $_.N }
    $others = Get-ScheduledTask | Where-Object { $_.Principal.UserId -match '(^|\\)aiomsvc$' -and $own -notcontains $_.TaskName }
    foreach ($t in $others) {
      try { Set-ScheduledTask -TaskName $t.TaskName -TaskPath $t.TaskPath -User $user -Password $pw | Out-Null; "password updated: $($t.TaskPath)$($t.TaskName)" }
      catch { $stale += "$($t.TaskPath)$($t.TaskName)"; "password update failed: $($t.TaskName): $($_.Exception.Message)" }
    }
    Get-ScheduledTask -TaskName 'AI-OM-*' | ForEach-Object { '{0,-26} {1,-9} triggers={2} {3} {4} {5}' -f $_.TaskName,$_.State,@($_.Triggers | Where-Object { $_ }).Count,$_.Principal.UserId,$_.Principal.LogonType,$_.Principal.RunLevel }
    if ($aclFailed) { 'Run deploy\aiom\assist_run_acl.ps1 again (elevated); the cockpit run button stays refused until it succeeds.' }
    if ($stale.Count -gt 0) {
      "STALE PASSWORD (will fail to log on): $($stale -join ', '). Rerun this script."
      exit 1
    }
    if ($aclFailed) { exit 1 }
  }
} finally { Remove-Variable pw -ErrorAction SilentlyContinue }
