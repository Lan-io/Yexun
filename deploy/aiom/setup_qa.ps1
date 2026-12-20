<#
  Cockpit Q&A on aiom: the embedding server (LAN-207) and the Q&A service (LAN-208).
  - llama-server (llama.cpp v1.2.0, build b13368, MIT) with bge-small-zh-v1.5 Q8 (MIT): turns a question into a
    vector so the router can tell its category. CPU only, 2 threads, low priority, 127.0.0.1:8768, offline, no UI, no log.
  - serve_qa.py on 127.0.0.1:8769 (startup task AION-qa-service). Off until assist.qa.enabled is true in settings.yaml,
    and it refuses every question until the owner sets a passcode:
      .venv\Scripts\python.exe scripts\demo_gate.py --config C:\ProgramData\aion-qa\gate.json --state C:\ProgramData\aion-qa\state.json set-code
  - Both run as the local non-admin account aionqa (batch logon only). It reads the program and the summaries, the
    model token, and writes only assist\qa (records, model lock) and C:\ProgramData\aion-qa. The script does not
    touch the AION-web-* or AI-OM-* tasks, nginx, the firewall or the access gate.
  Inputs, copied to C:\ProgramData\aiom-setup\dl beforehand and checked by SHA-256 here: the two files in $files.
  Re-run safe. Host-specific template (paths) for aiom; runbook: docs/ops-migrate-gw-to-vm.md.
  Usage (elevated, on aiom): powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\setup_qa.ps1
  Remove: Unregister-ScheduledTask AION-qa-service, AION-qa-embed. Without the embedding server the router falls back
  to character similarity.
#>
$ErrorActionPreference = 'Stop'
$dl = 'C:\ProgramData\aiom-setup\dl'; $base = 'C:\aion-qa'; $u = 'aionqa'
$repo = 'C:\ai-om-platform'; $gate = 'C:\ProgramData\aion-qa'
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
Get-ScheduledTask -TaskName 'AION-qa-*' -ErrorAction SilentlyContinue | Stop-ScheduledTask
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
# Builds made with Visual Studio 2022 17.10+ crash (0xC0000005) on a VC++ runtime older than 14.40, and aiom has 14.29.
# A private copy next to llama-server.exe is loaded first; the system runtime stays as it is. Source: Edge on this
# machine, Microsoft-signed. Copied once, so a later Edge update changes nothing here.
$crt = 'msvcp140.dll','msvcp140_codecvt_ids.dll','vcruntime140.dll','vcruntime140_1.dll'
if (@($crt | Where-Object { -not (Test-Path "$dir\$_") }).Count) {
  $edge = Get-ChildItem "${env:ProgramFiles(x86)}\Microsoft\Edge\Application" -Directory |
    Where-Object { Test-Path "$($_.FullName)\msvcp140.dll" } | Sort-Object { [version]$_.Name } | Select-Object -Last 1
  if (-not $edge) { throw 'no VC++ runtime 14.40+ found (looked in Edge)' }
  foreach ($f in $crt) {
    $s = Join-Path $edge.FullName $f; $sig = Get-AuthenticodeSignature $s
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { throw "bad signature: $s" }
    if ((Get-Item $s).VersionInfo.FileVersionRaw -lt [version]'14.40') { throw "VC++ runtime older than 14.40: $s" }
    Copy-Item $s $dir -Force
  }
}

# assist\qa: records of questions and the model lock shared with the daily model task (aiomsvc). Not readable by Users.
$qa = "$repo\assist\qa"
New-Item -ItemType Directory -Force $qa, $gate | Out-Null
icacls $qa /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' "${u}:(OI)(CI)M" 'aiomsvc:(OI)(CI)M' /Q | Out-Null
if (Get-ChildItem $qa -Force | Select-Object -First 1) { icacls "$qa\*" /reset /T /C /Q | Out-Null }
# passcode hash, session secret, failed sign-ins
icacls $gate /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' "${u}:(OI)(CI)M" /Q | Out-Null
foreach ($t in Get-ChildItem "$repo\config" -Filter 'assist-*.token') { icacls $t.FullName /grant "${u}:R" /Q | Out-Null }

# 4. startup tasks, registered together with a fresh random password known to Task Scheduler only
$arg = "-m $base\models\$model --embeddings --pooling cls --host 127.0.0.1 --port 8768 -t 2 -c 512 -np 1 --prio -1 --offline --no-ui --no-slots --log-disable"
$p = New-RandomPassword
try {
  Set-LocalUser -Name $u -Password (ConvertTo-SecureString $p -AsPlainText -Force)
  $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -Priority 7
  $trigger = New-ScheduledTaskTrigger -AtStartup; $trigger.Delay = 'PT30S'
  $defs = @(
    @{N='AION-qa-embed'; E="$dir\llama-server.exe"; A=$arg; W=$dir; D='Cockpit Q&A embedding server (loopback only, LAN-207)'},
    @{N='AION-qa-service'; E="$repo\.venv\Scripts\python.exe"; A="scripts\serve_qa.py --port 8769 --gate-config $gate\gate.json --gate-state $gate\state.json"; W=$repo; D='Cockpit Q&A service (loopback only, LAN-208)'}
  )
  foreach ($d in $defs) {
    $action = New-ScheduledTaskAction -Execute $d.E -Argument $d.A -WorkingDirectory $d.W
    Register-ScheduledTask -TaskName $d.N -Action $action -Trigger $trigger -Settings $settings -User "$env:COMPUTERNAME\$u" -Password $p -RunLevel Limited -Description $d.D -Force | Out-Null
  }
} finally { Remove-Variable p -ErrorAction SilentlyContinue }
foreach ($d in $defs) { Start-ScheduledTask -TaskName $d.N }

# 5. wait until both answer
$ok = $true
foreach ($c in @(@{N='AION-qa-embed'; U='http://127.0.0.1:8768/health'}, @{N='AION-qa-service'; U='http://127.0.0.1:8769/api/qa/status'})) {
  $up = $false
  foreach ($i in 1..40) {
    try { if ((Invoke-WebRequest $c.U -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $up = $true; break } } catch { Start-Sleep -Milliseconds 500 }
  }
  '{0,-16} {1} answers={2}' -f $c.N, (Get-ScheduledTask -TaskName $c.N).State, $up
  if (-not $up) { $ok = $false }
}
Get-NetTCPConnection -LocalPort 8768,8769 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { "listen $($_.LocalAddress):$($_.LocalPort)" }
if (-not $ok) { exit 1 }
