<#
  Host-specific values for the aiom deploy scripts (addresses, host name), kept out of Git (LAN-184).
  The real file lives on aiom only: C:\ProgramData\aiom-setup\aiom-host.psd1 (Administrators + SYSTEM).
  Template with documentation addresses: deploy\aiom\aiom-host.example.psd1. Runbook: docs/ops-migrate-gw-to-vm.md.
  Dot-source this file, then call Get-AiomHost. It throws before the caller changes anything when the file
  is missing, has an unknown key, or a value is not a plain IPv4 address / CIDR / host name.
#>
function Get-AiomHost {
  param([Parameter(Mandatory = $true)][string]$Path)
  if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    throw "aiom host config not found: $Path. Copy deploy\aiom\aiom-host.example.psd1 there and fill in this host's values (docs/ops-migrate-gw-to-vm.md)."
  }
  # Parse as data the way Import-PowerShellDataFile does, without that cmdlet: Windows PowerShell 5.1 started
  # from pwsh 7 (aiom's SSH shell) inherits pwsh's module path and cannot load it. SafeGetValue rejects code.
  $full = (Resolve-Path -LiteralPath $Path).ProviderPath
  $tokens = $null; $errs = $null
  $ast = [System.Management.Automation.Language.Parser]::ParseFile($full, [ref]$tokens, [ref]$errs)
  if ($errs.Count -gt 0) { throw "aiom host config ${Path}: not a valid data file: $($errs[0].Message)" }
  $table = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.HashtableAst] }, $false)
  if ($null -eq $table) { throw "aiom host config ${Path}: expected one @{ ... } table" }
  try { $cfg = $table.SafeGetValue() } catch { throw "aiom host config ${Path}: only plain values are allowed: $($_.Exception.Message)" }
  $problems = @()
  $known = @('OfficeIp', 'ZeroTierIp', 'TrustedCidrs', 'HostName')
  foreach ($k in $cfg.Keys) { if ($known -notcontains $k) { $problems += "unknown key '$k'" } }

  function Test-Ipv4([object]$Value) {
    $ip = $null
    ($Value -is [string]) -and [System.Net.IPAddress]::TryParse($Value, [ref]$ip) -and
      ($ip.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork) -and ($ip.ToString() -eq $Value)
  }
  foreach ($k in 'OfficeIp', 'ZeroTierIp') {
    if (-not (Test-Ipv4 $cfg[$k])) { $problems += "$k must be an IPv4 address like 192.0.2.10" }
  }
  $cidrs = @($cfg['TrustedCidrs'])
  if ($null -eq $cfg['TrustedCidrs'] -or $cidrs.Count -eq 0) { $problems += 'TrustedCidrs must list at least one network' }
  foreach ($c in $cidrs) {
    $parts = "$c" -split '/'
    # Prefix length (/24) or dotted mask (/255.255.255.0): New-NetFirewallRule takes both, Get-NetFirewallAddressFilter shows masks.
    $okLen = ($parts.Count -eq 2) -and ((($parts[1] -match '^\d{1,2}$') -and ([int]$parts[1] -le 32)) -or (Test-Ipv4 $parts[1]))
    if (-not ($c -is [string]) -or -not $okLen -or -not (Test-Ipv4 $parts[0])) {
      $problems += "TrustedCidrs entry '$c' must look like 192.0.2.0/24 or 192.0.2.0/255.255.255.0"
    }
  }
  $name = $cfg['HostName']
  if (-not ($name -is [string]) -or $name -notmatch '^[A-Za-z0-9][A-Za-z0-9-]{0,62}$') {
    $problems += 'HostName must be the Windows computer name (letters, digits, hyphens)'
  }
  if ($problems.Count -gt 0) { throw ("aiom host config ${Path}: " + ($problems -join '; ')) }
  [pscustomobject]@{
    OfficeIp     = $cfg['OfficeIp']
    ZeroTierIp   = $cfg['ZeroTierIp']
    TrustedCidrs = [string[]]$cidrs
    HostName     = $name
  }
}
