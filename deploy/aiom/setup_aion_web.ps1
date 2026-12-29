<#
  AION cockpit on 443 for the collector VM (aiom).
  nginx :80/:443 -> access gate (demo_gate.py, 127.0.0.1:8767) -> cockpit API (serve_cockpit_api.py, 127.0.0.1:8766).
  Personal accounts (LAN-218): serve_auth.py, 127.0.0.1:8770, runs next to the gate. Which of the two nginx asks is
  decided by switch_login.ps1; a re-run of this script keeps the current choice, a first run starts with the gate.
  All of them run as the local non-admin account aionweb from startup tasks (AION-web-*). aionweb can read the
  program/data roots but cannot write them, cannot log on interactively, by RDP or over the network, and has no
  access to the collection account's SSH keys. Task password: random, given to Task Scheduler only, never shown.
  Re-run safe. TLS: private CA (name-constrained to this host) + 825-day server certificate.
  Host-specific template (paths) for aiom; runbook: docs/ops-migrate-gw-to-vm.md.
  Inputs: nginx-aion-aiom.conf, nginx-aion-aiom-accounts.conf and aiom_host.ps1 next to this script; the signature-checked nginx zip in
  C:\ProgramData\aiom-setup\dl; the host config (addresses, host name; not in Git, LAN-184) at -HostConfig,
  default C:\ProgramData\aiom-setup\aiom-host.psd1 (template: aiom-host.example.psd1). Stops before any change
  when the host config is missing or invalid.
  LAN-276: same order as switch_login.ps1. $ErrorActionPreference is Stop. A native command is
  Continue only for that call, then $LASTEXITCODE is read and Stop is restored. The new nginx file is
  written beside the live one and checked with "nginx -t" (step nginx-test) before it replaces it.
  Each replaced file is copied to a timestamped backup first. The service is reloaded (step restart)
  and a health probe runs (step health-probe). The four AION-web-* tasks share one password. If a
  later step fails, the previous files are restored. When that password was set, every task is
  registered and started again with it. Otherwise the service is reloaded again. The probe runs only
  after that recovery. rollback succeeded requires the file restore, all four tasks or the reload,
  and the probe. A failed restore lists each task and reason and exits 2. The account password is not
  changed back. -Scope config is the file swap, reload, and probe. -Scope tasks is that plus the task
  transaction, with -TaskCommand standing in for Task Scheduler.
  Usage (elevated, on aiom): powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\setup_aion_web.ps1 [-RenewCert]
#>
param(
  [switch]$RenewCert,
  [string]$HostConfig = 'C:\ProgramData\aiom-setup\aiom-host.psd1',
  [string]$WebRoot = 'C:\aion-web',
  [string]$RepoRoot = 'C:\ai-om-platform',
  [string]$SetupRoot = 'C:\ProgramData\aiom-setup',
  [string]$GateRoot = 'C:\ProgramData\aion-gate',
  [string]$AuthRoot = 'C:\ProgramData\aion-auth',
  [string]$NginxExe = '',
  [string]$HealthCommand = '',
  [string]$RestartCommand = '',
  [string]$TaskCommand = '',
  [string]$StageCommand = '',
  [ValidateSet('full', 'config', 'tasks')]
  [string]$Scope = 'full'
)
$ErrorActionPreference = 'Stop'
# LAN-184: host values come from a local file; load and check them before anything changes.
. (Join-Path $PSScriptRoot 'aiom_host.ps1')
if (-not (Get-Command Get-AiomHost -ErrorAction SilentlyContinue)) { throw "aiom_host.ps1 not found next to $PSCommandPath" }
$hostCfg = Get-AiomHost -Path $HostConfig
$setup = $SetupRoot; $web = $WebRoot; $ng = "$web\nginx"; $gate = $GateRoot; $auth = $AuthRoot
$repo = $RepoRoot; $py = "$repo\.venv\Scripts\python.exe"; $u = 'aionweb'; $ver = 'nginx-1.30.7'
$openssl = 'C:\Program Files\Git\ucrt64\bin\openssl.exe'
$script:Replaced = @()
$script:Created = @()
$script:BackupDir = ''
$script:Swapped = $false
$script:PasswordApplied = $false
$script:CurrentPassword = ''
$script:PasswordFile = ''
$script:WebTaskNames = @('AION-web-cockpit', 'AION-web-gate', 'AION-web-auth', 'AION-web-nginx')

function New-RandomPassword {
  $chars = [char[]]'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#%^*-_=+'
  $rng = [Security.Cryptography.RandomNumberGenerator]::Create(); $b = New-Object byte[] 40; $rng.GetBytes($b)
  'Aa1!' + (-join ($b | ForEach-Object { $chars[$_ % $chars.Length] }))
}
function Set-Rights($name) {
  $sid = (Get-LocalUser $name).SID.Value
  $tmp = Join-Path $env:TEMP "aion-secpol-$name"; New-Item -ItemType Directory -Force $tmp | Out-Null
  $ErrorActionPreference = 'Continue'
  $null = & secedit /export /cfg "$tmp\cur.inf" /areas USER_RIGHTS
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step account: secedit export exit $rc" }
  $lines = Get-Content "$tmp\cur.inf"
  $out = @('[Unicode]','Unicode=yes','[Version]','signature="$CHICAGO$"','Revision=1','[Privilege Rights]')
  foreach ($k in 'SeBatchLogonRight','SeDenyInteractiveLogonRight','SeDenyRemoteInteractiveLogonRight','SeDenyNetworkLogonRight') {
    $cur = ($lines | Where-Object { $_ -match "^$k\s*=" }) -replace "^$k\s*=\s*",''
    $set = @($cur -split ',' | Where-Object { $_ }); if (($set -notcontains "*$sid") -and ($set -notcontains $name)) { $set += "*$sid" }
    $out += "$k = " + ($set -join ',')
  }
  $out | Set-Content "$tmp\new.inf" -Encoding Unicode
  $ErrorActionPreference = 'Continue'
  $null = & secedit /configure /db "$tmp\new.sdb" /cfg "$tmp\new.inf" /areas USER_RIGHTS /quiet
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step account: secedit configure exit $rc" }
  Remove-Item -Recurse -Force $tmp
}
function Get-BytesHash([string]$Path) {
  # Get-FileHash disappears when Windows PowerShell 5.1 inherits a PowerShell 7 module path.
  $sha = $null
  $stream = $null
  try {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = [System.IO.File]::Open(
      $Path,
      [System.IO.FileMode]::Open,
      [System.IO.FileAccess]::Read,
      [System.IO.FileShare]::ReadWrite
    )
    $bytes = $sha.ComputeHash($stream)
  } catch {
    throw "step backup: hash of $Path failed: $($_.Exception.Message)"
  } finally {
    if ($stream) { $stream.Dispose() }
    if ($sha) { $sha.Dispose() }
  }
  return ([System.BitConverter]::ToString($bytes)).Replace('-', '')
}
function Initialize-BackupDir([string]$ConfDir) {
  if ($script:BackupDir) { return }
  $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
  if ($Scope -eq 'full') {
    $backupBase = Join-Path $setup 'backups'
    $script:BackupDir = Join-Path $backupBase "web-$stamp"
    New-Item -ItemType Directory -Force -Path $script:BackupDir | Out-Null
    $ErrorActionPreference = 'Continue'
    icacls $script:BackupDir /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' /Q | Out-Null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step backup: icacls backup dir exit $rc" }
    return
  }
  $script:BackupDir = Join-Path $ConfDir "backup-$stamp"
  New-Item -ItemType Directory -Force -Path $script:BackupDir | Out-Null
}
function Save-Previous([string]$Live) {
  if (-not $script:BackupDir) { Initialize-BackupDir (Join-Path $ng 'conf') }
  if (-not (Test-Path -LiteralPath $Live)) {
    $script:Created += $Live
    return
  }
  $name = '{0}-{1}' -f @($script:Replaced).Count, [IO.Path]::GetFileName($Live)
  $dest = Join-Path $script:BackupDir $name
  Copy-Item -LiteralPath $Live -Destination $dest -Force -ErrorAction Stop
  if ((Get-BytesHash $Live) -ne (Get-BytesHash $dest)) { throw "step backup: copy of $Live does not match" }
  $script:Replaced += @{ Live = $Live; Backup = $dest }
}
function Restore-ReplacedFiles {
  $ok = $true
  foreach ($item in @($script:Replaced)) {
    try {
      if (-not (Test-Path -LiteralPath $item.Backup)) { $ok = $false; continue }
      Copy-Item -LiteralPath $item.Backup -Destination $item.Live -Force -ErrorAction Stop
      if ((Get-BytesHash $item.Backup) -ne (Get-BytesHash $item.Live)) { $ok = $false }
    } catch { $ok = $false }
  }
  foreach ($path in @($script:Created)) {
    try {
      if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force -ErrorAction Stop }
      if (Test-Path -LiteralPath $path) { $ok = $false }
    } catch { $ok = $false }
  }
  return [bool]$ok
}
function Invoke-WebProbe {
  if ($HealthCommand) {
    # Continue: a stand-in's stderr must not become an exception. $LASTEXITCODE is the result.
    $ErrorActionPreference = 'Continue'
    & $HealthCommand
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    return ($rc -eq 0)
  }
  foreach ($i in 1..20) {
    $ErrorActionPreference = 'Continue'
    $out = & curl.exe -s -k -o NUL --max-time 5 -w '%{http_code}' 'https://127.0.0.1/_gate/'
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if (($rc -eq 0) -and ("$out".Trim() -eq '200')) {
      $ErrorActionPreference = 'Continue'
      $apiOut = & curl.exe -s -o NUL --max-time 5 -w '%{http_code}' 'http://127.0.0.1:8766/api/days'
      $apiRc = $LASTEXITCODE
      $ErrorActionPreference = 'Stop'
      if (($apiRc -eq 0) -and ("$apiOut".Trim() -eq '200')) { return $true }
    }
    Start-Sleep -Milliseconds 500
  }
  return $false
}
function Get-WebTaskDefinitions {
  @(
    @{ N = 'AION-web-cockpit'; E = $py; A = 'scripts\serve_cockpit_api.py --port 8766'; W = $repo },
    @{ N = 'AION-web-gate'; E = $py; A = "scripts\demo_gate.py --config $gate\gate.json --state $gate\state.json serve --port 8767 --mode prod"; W = $repo },
    @{ N = 'AION-web-auth'; E = $py; A = "scripts\serve_auth.py --db $auth\auth.db --port 8770"; W = $repo },
    @{ N = 'AION-web-nginx'; E = "$ng\nginx.exe"; A = "-p $($ng -replace '\\','/')/"; W = $ng }
  )
}
function Invoke-TaskTool([string]$Action, [string]$Name) {
  if ($TaskCommand) {
    $ErrorActionPreference = 'Continue'
    & $TaskCommand $Action $Name $script:PasswordFile
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step tasks: $Action $Name exit $rc" }
    return
  }
  if ($Action -eq 'password') {
    Set-LocalUser -Name $Name -Password (ConvertTo-SecureString $script:CurrentPassword -AsPlainText -Force)
    return
  }
  $def = @(Get-WebTaskDefinitions | Where-Object { $_.N -eq $Name }) | Select-Object -First 1
  if (-not $def) { throw "step tasks: unknown task $Name" }
  if ($Action -eq 'register') {
    if (-not $script:TaskSettings) {
      $script:TaskSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    }
    Stop-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $trigger.Delay = 'PT30S'
    Register-ScheduledTask -TaskName $def.N -Action (New-ScheduledTaskAction -Execute $def.E -Argument $def.A -WorkingDirectory $def.W) -Trigger $trigger -Settings $script:TaskSettings -User "$env:COMPUTERNAME\$u" -Password $script:CurrentPassword -RunLevel Limited -Description 'AION cockpit web stack (127.0.0.1 upstreams behind nginx + access gate)' -Force | Out-Null
    return
  }
  if ($Action -eq 'start') {
    if ($Name -eq 'AION-web-nginx') {
      Get-Process nginx -ErrorAction SilentlyContinue | Stop-Process -Force
    }
    Start-ScheduledTask -TaskName $Name
    return
  }
  throw "step tasks: unknown action $Action"
}
function Update-WebAccountPassword {
  $script:CurrentPassword = New-RandomPassword
  # The stand-in hashes this file. Production keeps the password in memory and in Task Scheduler only.
  if ($TaskCommand) {
    $script:PasswordFile = Join-Path $web 'task-password.txt'
    Set-Content -LiteralPath $script:PasswordFile -Value $script:CurrentPassword -NoNewline -Encoding ascii
  }
  Invoke-TaskTool 'password' $u
  $script:PasswordApplied = $true
}
function Register-WebTasks {
  foreach ($def in @(Get-WebTaskDefinitions)) { Invoke-TaskTool 'register' $def.N }
}
function Start-WebTasks {
  foreach ($name in $script:WebTaskNames) { Invoke-TaskTool 'start' $name }
}
function Restore-WebTasks {
  # Every task is attempted. A failure is recorded and does not skip the rest.
  # A generic list, not +=: Windows PowerShell unwraps a one-item array and then concatenates the next string.
  $failed = [System.Collections.Generic.List[string]]::new()
  $env:AION_TASK_PHASE = 'restore'
  try {
    foreach ($name in $script:WebTaskNames) {
      try { Invoke-TaskTool 'register' $name } catch { $failed.Add("$name register: $($_.Exception.Message)") }
      try { Invoke-TaskTool 'start' $name } catch { $failed.Add("$name start: $($_.Exception.Message)") }
    }
  } finally {
    Remove-Item Env:\AION_TASK_PHASE -ErrorAction SilentlyContinue
  }
  return @($failed.ToArray())
}
function Clear-TaskPassword {
  if ($script:PasswordFile -and (Test-Path -LiteralPath $script:PasswordFile)) {
    Remove-Item -LiteralPath $script:PasswordFile -Force -ErrorAction SilentlyContinue
  }
  $script:CurrentPassword = ''
}
function Restart-WebServices {
  if ($RestartCommand) {
    $ErrorActionPreference = 'Continue'
    & $RestartCommand
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw 'step restart: the service did not reload' }
    return
  }
  Stop-ScheduledTask -TaskName 'AION-web-nginx' -ErrorAction SilentlyContinue
  Get-Process nginx -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-ScheduledTask -TaskName 'AION-web-nginx'
}
function Stop-Upgrade([string]$Message) {
  # [Environment]::Exit is not caught by try. exit inside try would be, and a failed rollback could be ignored.
  if (-not $script:Swapped -and -not $script:PasswordApplied) {
    Clear-TaskPassword
    [Console]::Out.WriteLine("[error] $Message; nothing changed")
    [Environment]::Exit(1)
  }
  $reasons = [System.Collections.Generic.List[string]]::new()
  $filesOk = $true
  if ($script:Swapped) {
    $filesOk = [bool](Restore-ReplacedFiles)
    if (-not $filesOk) { $reasons.Add('file restore failed') }
  }
  if ($script:PasswordApplied) {
    foreach ($line in @(Restore-WebTasks)) { if ($line) { $reasons.Add([string]$line) } }
  } elseif ($script:Swapped -and $filesOk) {
    try { Restart-WebServices } catch { $reasons.Add([string]$_.Exception.Message) }
  }
  try {
    if (-not (Invoke-WebProbe)) { $reasons.Add('step health-probe: the service did not answer after restore') }
  } catch {
    $reasons.Add("step health-probe: $($_.Exception.Message)")
  }
  Clear-TaskPassword
  if ($reasons.Count -gt 0) {
    [Console]::Out.WriteLine("[error] $Message; rollback failed")
    foreach ($line in $reasons) { [Console]::Out.WriteLine("[error] $line") }
    [Environment]::Exit(2)
  }
  [Console]::Out.WriteLine("[error] $Message; rollback succeeded")
  [Environment]::Exit(1)
}
function Install-NginxConfig {
  $confDir = Join-Path $ng 'conf'
  if (-not (Test-Path -LiteralPath $confDir)) { throw 'step nginx-test: nginx conf directory is missing' }
  $live = Join-Path $confDir 'nginx.conf'
  $next = Join-Path $confDir 'nginx.next.conf'
  # LAN-218: keep the sign-in that is in use.
  $conf = 'nginx-aion-aiom.conf'
  if ((Test-Path -LiteralPath $live) -and (Select-String -Path $live -SimpleMatch 'add_header X-Aion-Gate "accounts"' -Quiet)) { $conf = 'nginx-aion-aiom-accounts.conf' }
  Copy-Item -LiteralPath (Join-Path $PSScriptRoot $conf) -Destination $next -Force -ErrorAction Stop
  $prefix = ($ng -replace '\\', '/') + '/'
  $exe = if ($NginxExe) { $NginxExe } else { Join-Path $ng 'nginx.exe' }
  # "Continue": nginx writes its result to stderr, which "Stop" would turn into an exception. Same as switch_login.ps1.
  # The candidate is conf/nginx.next.conf. The live file is not what -c points at.
  $ErrorActionPreference = 'Continue'
  $nginxOut = & $exe -p $prefix -c 'conf/nginx.next.conf' -t 2>&1 | ForEach-Object { "$_" }
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) {
    Remove-Item -LiteralPath $next -Force -ErrorAction SilentlyContinue
    if ($nginxOut) { [Console]::Out.WriteLine(($nginxOut | Out-String).TrimEnd()) }
    throw 'step nginx-test: nginx does not accept the new configuration'
  }
  if ($StageCommand) {
    try { . $StageCommand } catch {
      Remove-Item -LiteralPath $next -Force -ErrorAction SilentlyContinue
      throw $_
    }
  }
  Initialize-BackupDir $confDir
  if (Test-Path -LiteralPath $live) {
    $dest = Join-Path $script:BackupDir 'nginx.conf'
    Copy-Item -LiteralPath $live -Destination $dest -Force -ErrorAction Stop
    if ((Get-BytesHash $live) -ne (Get-BytesHash $dest)) { throw 'step backup: copy of nginx.conf does not match' }
    $script:Replaced += @{ Live = $live; Backup = $dest }
  } else {
    $script:Created += $live
  }
  try {
    Copy-Item -LiteralPath $next -Destination $live -Force -ErrorAction Stop
  } catch {
    Remove-Item -LiteralPath $next -Force -ErrorAction SilentlyContinue
    throw "step nginx-install: $($_.Exception.Message)"
  }
  $script:Swapped = $true
  $want = Get-BytesHash $next
  $got = Get-BytesHash $live
  Remove-Item -LiteralPath $next -Force -ErrorAction SilentlyContinue
  if ($want -ne $got) { throw 'step nginx-install: the installed file does not match the candidate' }
  "nginx template: $conf"
}

if ($Scope -eq 'config' -or $Scope -eq 'tasks') {
  try {
    if (($Scope -eq 'tasks') -and -not $TaskCommand) { throw 'step tasks: a task stand-in is required' }
    Install-NginxConfig
    if ($Scope -eq 'config') { Restart-WebServices }
    if ($Scope -eq 'tasks') {
      Update-WebAccountPassword
      Register-WebTasks
      Start-WebTasks
    }
    if (-not (Invoke-WebProbe)) { throw 'step health-probe: the service did not answer' }
    [Console]::Out.WriteLine('[ok] step health-probe: service answered')
  } catch {
    $text = $_.Exception.Message
    if (-not $text) { $text = "$_" }
    Stop-Upgrade $text
  }
  Clear-TaskPassword
  [Environment]::Exit(0)
}

try {
  # 1. account
  if (-not (Get-LocalUser $u -ErrorAction SilentlyContinue)) {
    $created = New-RandomPassword
    New-LocalUser -Name $u -Password (ConvertTo-SecureString $created -AsPlainText -Force) -PasswordNeverExpires -UserMayNotChangePassword -AccountNeverExpires -Description 'AION cockpit web (non-admin)' | Out-Null
    Remove-Variable created
    'created aionweb'
  }
  Set-Rights $u

  # 2. nginx files
  if (-not (Test-Path "$ng\nginx.exe")) {
    New-Item -ItemType Directory -Force $web | Out-Null
    Expand-Archive "$setup\dl\$ver.zip" -DestinationPath $web -Force -ErrorAction Stop
    Move-Item "$web\$ver" $ng -ErrorAction Stop
  }
  # Users read-only under the web root (the C:\ default would let any user create files there).
  $ErrorActionPreference = 'Continue'
  icacls $web /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' 'Users:(OI)(CI)RX' /Q | Out-Null
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step acl: icacls web exit $rc" }
  foreach ($d in 'logs','temp') {
    New-Item -ItemType Directory -Force "$ng\$d" | Out-Null
    $ErrorActionPreference = 'Continue'
    icacls "$ng\$d" /grant "${u}:(OI)(CI)M" /Q | Out-Null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step acl: icacls $d exit $rc" }
  }
  # LAN-170: read-only on backups/ for /export/backup/<day>/<id>.cfg (setup_aiomsvc.ps1 adds the same). Never raw/.
  if (Test-Path "$repo\backups") {
    $ErrorActionPreference = 'Continue'
    icacls "$repo\backups" /grant "${u}:(OI)(CI)RX" /Q | Out-Null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step acl: icacls backups exit $rc" }
  }
  # LAN-110: read-only on logs/ for /api/pipeline (tonight's wrapper start / exit / skip=lock lines). The program root
  # already gives Users RX by inheritance; this grant states it explicitly. Never write access.
  $ErrorActionPreference = 'Continue'
  if (Test-Path "$repo\logs") { icacls "$repo\logs" /grant "${u}:(OI)(CI)RX" /Q | Out-Null }
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ((Test-Path "$repo\logs") -and ($rc -ne 0)) { throw "step acl: logs grant exit $rc" }
  # LAN-230: cockpit hold list. Modify on config\holds only; config\ itself stays read-only.
  # setup_aiomsvc.ps1 applies the same ACL (whichever script runs last).
  $holds = Join-Path $repo 'config\holds'
  New-Item -ItemType Directory -Force $holds | Out-Null
  $ErrorActionPreference = 'Continue'
  icacls $holds /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' 'Users:(OI)(CI)RX' 'aionweb:(OI)(CI)M' /Q | Out-Null
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step acl: icacls holds exit $rc" }

  # LAN-237: the cockpit run button starts the scheduled task AI-OM-assist as aionweb. Grants that one right on that one
  # task's security descriptor (assist_run_acl.ps1; idempotent; skipped while the task is not registered yet).
  # No password is touched and no folder gets write access for this.
  try { & (Join-Path $PSScriptRoot 'assist_run_acl.ps1') } catch { "assist run right failed: $($_.Exception.Message) (rerun deploy\aiom\assist_run_acl.ps1)" }

  # 3. TLS (before Install-NginxConfig so nginx -t checks fresh/renewed certificates and logs/ exists).
  $ca = "$setup\ca"; $tls = "$ng\conf\tls"
  New-Item -ItemType Directory -Force $ca, $tls | Out-Null
  $ErrorActionPreference = 'Continue'
  icacls $ca /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' /Q | Out-Null
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step acl: icacls ca exit $rc" }
  if (-not (Test-Path "$ca\ca.crt")) {
    Set-Content "$ca\ca.cnf" -Encoding ascii -Value @(
      '[req]','distinguished_name=dn','x509_extensions=v3_ca','prompt=no','[dn]','CN=AION Local CA (aiom)','[v3_ca]',
      'basicConstraints=critical,CA:TRUE,pathlen:0','keyUsage=critical,keyCertSign,cRLSign','subjectKeyIdentifier=hash',
      "nameConstraints=critical,permitted;IP:$($hostCfg.OfficeIp)/255.255.255.255,permitted;IP:$($hostCfg.ZeroTierIp)/255.255.255.255,permitted;IP:127.0.0.1/255.255.255.255,permitted;DNS:localhost,permitted;DNS:$($hostCfg.HostName)")
    $ErrorActionPreference = 'Continue'
    $null = & $openssl req -x509 -new -newkey rsa:3072 -nodes -keyout "$ca\ca.key" -out "$ca\ca.crt" -days 3650 -sha256 -config "$ca\ca.cnf" 2>$null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step tls: CA creation failed rc=$rc" }
    'created private CA'
  }
  if ($RenewCert -or -not (Test-Path "$tls\server.crt")) {
    Set-Content "$ca\server.ext" -Encoding ascii -Value @(
      'basicConstraints=CA:FALSE','keyUsage=critical,digitalSignature,keyEncipherment','extendedKeyUsage=serverAuth',
      "subjectAltName=IP:$($hostCfg.OfficeIp),IP:$($hostCfg.ZeroTierIp),IP:127.0.0.1,DNS:localhost,DNS:$($hostCfg.HostName)")
    $ErrorActionPreference = 'Continue'
    $null = & $openssl req -new -newkey rsa:2048 -nodes -keyout "$ca\server.key" -out "$ca\server.csr" -subj "/CN=$($hostCfg.OfficeIp)" 2>$null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step tls: CSR failed rc=$rc" }
    $ErrorActionPreference = 'Continue'
    $null = & $openssl x509 -req -in "$ca\server.csr" -CA "$ca\ca.crt" -CAkey "$ca\ca.key" -CAcreateserial -out "$ca\server.crt" -days 825 -sha256 -extfile "$ca\server.ext" 2>$null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -ne 0) { throw "step tls: signing failed rc=$rc" }
    foreach ($name in 'server.crt','server.key') { Save-Previous (Join-Path $tls $name) }
    Copy-Item "$ca\server.crt","$ca\server.key" $tls -Force -ErrorAction Stop
    $script:Swapped = $true
    Remove-Item "$ca\server.key","$ca\server.csr"
    'issued server certificate'
  }
  $ErrorActionPreference = 'Continue'
  icacls $tls /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' "${u}:(OI)(CI)R" /Q | Out-Null
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step acl: icacls tls exit $rc" }
  Save-Previous (Join-Path $web 'aion-local-ca.crt')
  Copy-Item "$ca\ca.crt" "$web\aion-local-ca.crt" -Force -ErrorAction Stop
  $script:Swapped = $true
  $ErrorActionPreference = 'Continue'
  & $openssl x509 -in "$tls\server.crt" -noout -subject -enddate -ext subjectAltName 2>$null
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step tls: certificate read failed rc=$rc" }
  Install-NginxConfig

  # 4. gate state dir (code hash + session secret + lockout state)
  New-Item -ItemType Directory -Force $gate | Out-Null
  $ErrorActionPreference = 'Continue'
  icacls $gate /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' "${u}:(OI)(CI)M" /Q | Out-Null
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step acl: icacls gate exit $rc" }

  # LAN-218: accounts, sessions, audit, and the RADIUS shared secret if there is one. Nobody but aionweb and administrators.
  New-Item -ItemType Directory -Force $auth | Out-Null
$ErrorActionPreference = 'Continue'
icacls $auth /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' "${u}:(OI)(CI)M" /Q | Out-Null
$rc = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
  if ($rc -ne 0) { throw "step acl: icacls auth exit $rc" }

  # 5. firewall
  Get-NetFirewallRule -DisplayName 'AIOM cockpit HTTPS 80/443 (trusted only)' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  New-NetFirewallRule -DisplayName 'AIOM cockpit HTTPS 80/443 (trusted only)' -Direction Inbound -Protocol TCP -LocalPort 80,443 -RemoteAddress $hostCfg.TrustedCidrs -Profile Any -Action Allow | Out-Null
  if (-not $?) { throw 'step firewall: New-NetFirewallRule failed' }

  # 6. startup tasks. One password, then the same register and start functions used on restore.
  Update-WebAccountPassword
  Register-WebTasks
  Start-WebTasks
  Start-Sleep 5
  if (-not (Invoke-WebProbe)) { throw 'step health-probe: the service did not answer' }
  '[ok] step health-probe: service answered'
  Get-ScheduledTask -TaskName 'AION-web-*' | ForEach-Object { '{0,-18} {1,-8} last={2}' -f $_.TaskName,$_.State,(Get-ScheduledTaskInfo -TaskName $_.TaskName).LastTaskResult }
  $ErrorActionPreference = 'Continue'
  & netstat.exe -ano | findstr LISTENING | findstr /R ":80 :443 :8766 :8767 :8770"
  $rc = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  Clear-TaskPassword
} catch {
  $text = $_.Exception.Message
  if (-not $text) { $text = "$_" }
  Stop-Upgrade $text
}
exit 0
