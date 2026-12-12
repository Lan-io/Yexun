# aiom host config template (LAN-184). Documentation addresses only (RFC 5737); never commit real values.
# On aiom: copy to C:\ProgramData\aiom-setup\aiom-host.psd1 and fill in. Runbook: docs/ops-migrate-gw-to-vm.md.
@{
  # Office-network address of aiom (devices' ACLs allow it; certificate CN and SAN).
  OfficeIp     = '192.0.2.10'
  # ZeroTier address of aiom (certificate SAN).
  ZeroTierIp   = '198.51.100.10'
  # Sources allowed to reach nginx 80/443 (firewall rule): ZeroTier network and the office range.
  TrustedCidrs = @('198.51.100.0/24', '203.0.113.0/24')
  # Windows computer name of aiom (certificate SAN; must match the private CA's name constraint).
  HostName     = 'AIOM-EXAMPLE'
}
