<#
  Cockpit Q&A on aiom: the embedding server (LAN-207).
  - llama-server (llama.cpp v1.2.0, build b13368, MIT) with bge-small-zh-v1.5 Q8 (MIT): turns a question into a
    vector so the router can tell its category. CPU only, 2 threads, low priority, 127.0.0.1:8768, offline, no UI, no log.
  - Runs as the local non-admin account aionqa (batch logon only) from the startup task AION-qa-embed. It does not
    touch the AION-web-* or AI-OM-* tasks, nginx, the firewall or the access gate.
  Inputs, copied to C:\ProgramData\aiom-setup\dl beforehand and checked by SHA-256 here: the two files in $files.
  Re-run safe. Host-specific template (paths) for aiom; runbook: docs/ops-migrate-gw-to-vm.md.
  Usage (elevated, on aiom): powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\setup_qa.ps1
  Remove: Unregister-ScheduledTask AION-qa-embed; the router then falls back to character similarity.
#>
$ErrorActionPreference = 'Stop'
$dl = 'C:\ProgramData\aiom-setup\dl'; $base = 'C:\aion-qa'; $u = 'aionqa'
$zip = 'llama-b13368-bin-win-cpu-x64.zip'; $model = 'bge-small-zh-v1.5-q8_0.gguf'
$files = @{
  $zip   = '6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f'
  $model = '5a88d266870fbd27c6f329df60de80e2d4cf3bbd5e6f080bd5c1b2e5abb12039'
}

# 1. inputs: stop before any change when a file is missing or differs
foreach ($f in $files.Keys) {
  $p = Join-Path $dl $f
  if (-not (Test-Path $p)) { throw "missing input: $p" }
  if ((Get-FileHash $p -Algorithm SHA256).Hash -ne $files[$f]) { throw "SHA-256 mismatch: $p" }
}

function New-RandomPassword {
  $chars = [char[]]'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#%^*-_=+'
  $rng = [Security.Cryptography.RandomNumberGenerator]::Create(); $b = New-Object byte[] 40; $rng.GetBytes($b)
  'Aa1!' + (-join ($b | ForEach-Object { $chars[$_ % $chars.Length] }))
}
function Set-Rights($name) {
  $sid = (Get-LocalUser $name).SID.Value
  $tmp = Join-Path $env:TEMP "aion-secpol-$name"; New-Item -ItemType Directory -Force $tmp | Out-Null
  secedit /export /cfg "$tmp\cur.inf" /areas USER_RIGHTS | Out-Null
  $lines = Get-Content "$tmp\cur.inf"
  $out = @('[Unicode]','Unicode=yes','[Version]','signature="$CHICAGO$"','Revision=1','[Privilege Rights]')
  foreach ($k in 'SeBatchLogonRight','SeDenyInteractiveLogonRight','SeDenyRemoteInteractiveLogonRight','SeDenyNetworkLogonRight') {
    $cur = ($lines | Where-Object { $_ -match "^$k\s*=" }) -replace "^$k\s*=\s*",''
    $set = @($cur -split ',' | Where-Object { $_ }); if (($set -notcontains "*$sid") -and ($set -notcontains $name)) { $set += "*$sid" }
    $out += "$k = " + ($set -join ',')
  }
  $out | Set-Content "$tmp\new.inf" -Encoding Unicode
  secedit /configure /db "$tmp\new.sdb" /cfg "$tmp\new.inf" /areas USER_RIGHTS /quiet | Out-Null
  Remove-Item -Recurse -Force $tmp
}

# 2. account
if (-not (Get-LocalUser $u -ErrorAction SilentlyContinue)) {
  $p = New-RandomPassword
  New-LocalUser -Name $u -Password (ConvertTo-SecureString $p -AsPlainText -Force) -PasswordNeverExpires -UserMayNotChangePassword -AccountNeverExpires -Description 'AION cockpit Q&A (non-admin)' | Out-Null
  Remove-Variable p; 'created aionqa'
}
Set-Rights $u

# 3. program and model: read-only for the account; only the server and its libraries are unpacked
$dir = "$base\llama-b13368"
Get-ScheduledTask -TaskName 'AION-qa-embed' -ErrorAction SilentlyContinue | Stop-ScheduledTask
New-Item -ItemType Directory -Force $base, $dir, "$base\models" | Out-Null
icacls $base /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' "${u}:(OI)(CI)RX" /Q | Out-Null
if (-not (Test-Path "$dir\llama-server.exe")) {
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $z = [IO.Compression.ZipFile]::OpenRead((Join-Path $dl $zip))
  try {
    foreach ($e in $z.Entries) {
      # everything but the RPC backend (known advisories, not needed) and the other command-line tools
      if ($e.Name -and (($e.Name -like '*.dll' -and $e.Name -ne 'ggml-rpc.dll') -or $e.Name -eq 'llama-server.exe' -or $e.Name -like 'LICENSE*')) {
        [IO.Compression.ZipFileExtensions]::ExtractToFile($e, (Join-Path $dir $e.Name), $true)
      }
    }
  } finally { $z.Dispose() }
}
Copy-Item (Join-Path $dl $model) "$base\models\$model" -Force

# 4. startup task, registered with a fresh random password known to Task Scheduler only
$arg = "-m $base\models\$model --embeddings --pooling cls --host 127.0.0.1 --port 8768 -t 2 -c 512 -np 1 --prio -1 --offline --no-ui --no-slots --log-disable"
$p = New-RandomPassword
try {
  Set-LocalUser -Name $u -Password (ConvertTo-SecureString $p -AsPlainText -Force)
  $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -Priority 7
  $trigger = New-ScheduledTaskTrigger -AtStartup; $trigger.Delay = 'PT30S'
  $action = New-ScheduledTaskAction -Execute "$dir\llama-server.exe" -Argument $arg -WorkingDirectory $dir
  Register-ScheduledTask -TaskName 'AION-qa-embed' -Action $action -Trigger $trigger -Settings $settings -User "$env:COMPUTERNAME\$u" -Password $p -RunLevel Limited -Description 'Cockpit Q&A embedding server (loopback only, LAN-207)' -Force | Out-Null
} finally { Remove-Variable p -ErrorAction SilentlyContinue }
Start-ScheduledTask -TaskName 'AION-qa-embed'

# 5. wait until it answers
$ok = $false
foreach ($i in 1..40) {
  try { if ((Invoke-WebRequest 'http://127.0.0.1:8768/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $ok = $true; break } } catch { Start-Sleep -Milliseconds 500 }
}
'{0,-16} {1} health={2}' -f 'AION-qa-embed', (Get-ScheduledTask -TaskName 'AION-qa-embed').State, $ok
Get-NetTCPConnection -LocalPort 8768 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { "listen $($_.LocalAddress):$($_.LocalPort)" }
if (-not $ok) { exit 1 }
