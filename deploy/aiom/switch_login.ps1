<#
  Cockpit sign-in on aiom: change between personal accounts and the shared access code (LAN-218).
  Only the nginx configuration changes. Both sign-in services keep running, so going back needs nothing else:
  accounts -> nginx-aion-aiom-accounts.conf (serve_auth.py, 127.0.0.1:8770)
  gate     -> nginx-aion-aiom.conf          (demo_gate.py,  127.0.0.1:8767)
  Order: the wanted service must answer, then "nginx -t" must accept the new file, then nginx restarts (a few seconds).
  If the cockpit does not answer as expected afterwards, the previous file is put back. Everybody signs in again.
  Switching to accounts needs the owner's OK. Runbook: docs/ops-migrate-gw-to-vm.md.
  Usage (elevated, on aiom, not between 02:30 and 04:30):
    powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\switch_login.ps1 -Mode accounts
    powershell -NoProfile -ExecutionPolicy Bypass -File deploy\aiom\switch_login.ps1 -Mode gate
  Exit codes: 0 = switched or already there; 1 = not switched, the previous sign-in is in place; 2 = needs a look now.
#>
param([Parameter(Mandatory = $true)][ValidateSet('accounts', 'gate')][string]$Mode)
$ErrorActionPreference = 'Stop'
$ng = 'C:\aion-web\nginx'; $live = "$ng\conf\nginx.conf"; $next = "$ng\conf\nginx.next.conf"; $prev = "$ng\conf\nginx.prev.conf"
$want = @{
  accounts = @{ File = 'nginx-aion-aiom-accounts.conf'; Port = 8770; Header = 'accounts'; Task = 'AION-web-auth' }
  gate     = @{ File = 'nginx-aion-aiom.conf'; Port = 8767; Header = '1'; Task = 'AION-web-gate' }
}[$Mode]

function Get-Code([string[]]$CurlArgs) {
  # curl.exe, not Invoke-WebRequest: 5.1 throws on 401 and cannot skip the private CA. No output = 000.
  $out = & curl.exe -s -o NUL --max-time 5 -w '%{http_code}' @CurlArgs
  "$out"
}
function Test-Cockpit([string]$Header) {
  foreach ($i in 1..20) {
    $head = (& curl.exe -s -k -D - -o NUL --max-time 5 'https://127.0.0.1/_gate/') -join "`n"
    if (($head -match '^HTTP/\S+ 200') -and ($head -match "(?im)^x-aion-gate:\s*$Header\s*$") -and
        ((Get-Code @('-k', 'https://127.0.0.1/api/days')) -eq '401')) { return $true }
    Start-Sleep -Milliseconds 500
  }
  return $false
}
function Restart-Nginx {
  Stop-ScheduledTask -TaskName 'AION-web-nginx' -ErrorAction SilentlyContinue
  Get-Process nginx -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-ScheduledTask -TaskName 'AION-web-nginx'
}

# 1. the wanted service lets nobody in without signing in (401); 503 = no account file, 000 = not running
$code = Get-Code @("http://127.0.0.1:$($want.Port)/_gate/auth")
if ($code -ne '401') {
  "[error] $($want.Task) answers $code instead of 401; nothing changed"
  if ($Mode -eq 'accounts') { '        create the first administrator with manage_accounts.py init-admin, then run this again' }
  exit 1
}

# 2. the new file must load
Copy-Item (Join-Path $PSScriptRoot $want.File) $next -Force
# "Continue": nginx writes its result to stderr, which "Stop" would turn into an exception.
$ErrorActionPreference = 'Continue'
$said = & "$ng\nginx.exe" -p "$($ng -replace '\\', '/')/" -c conf/nginx.next.conf -t 2>&1 | ForEach-Object { "$_" }
$rc = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($rc -ne 0) {
  Remove-Item $next -Force
  '[error] nginx does not accept the new configuration; nothing changed'; $said
  exit 1
}

# 3. switch
if ((Get-FileHash $next).Hash -eq (Get-FileHash $live).Hash) {
  Remove-Item $next -Force
  if (Test-Cockpit $want.Header) { "[ok] already on $Mode"; exit 0 }
  "[error] already on $Mode, but the cockpit does not answer as expected"; exit 2
}
Copy-Item $live $prev -Force
Move-Item $next $live -Force
Restart-Nginx
if (Test-Cockpit $want.Header) { "[ok] cockpit sign-in: $Mode (previous configuration: $prev)"; exit 0 }

# 4. put the previous one back
Copy-Item $prev $live -Force
Restart-Nginx
$old = if (Select-String -Path $live -SimpleMatch 'add_header X-Aion-Gate "accounts"' -Quiet) { 'accounts' } else { '1' }
if (Test-Cockpit $old) { "[error] the cockpit did not answer as expected on $Mode; the previous sign-in is back"; exit 1 }
'[error] the cockpit does not answer with the previous configuration either: check AION-web-* and C:\aion-web\nginx\logs\error.log'
exit 2
