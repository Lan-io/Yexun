# Security Policy

## Reporting a vulnerability

Please report security issues privately through GitHub:
open the repository's **Security** tab and choose **Report a vulnerability**
([direct link](https://github.com/Lan-io/Yexun/security/advisories/new)).

Do not open a public issue, pull request or discussion for a suspected vulnerability.
Include the affected file or component, the steps to reproduce and the impact you expect.
Remove hostnames, management addresses, device configuration and keys from anything you attach.

## Supported versions

Only the `main` branch is maintained. Fixes are not backported.

## Security design

Yexun inspects production network devices, so the collector is built to be read-only and to fail
closed. The points below describe the current code; the linked files are the reference.

### Read-only device access

- Every command the collector, the series commands, the probe scripts and the SSH session can send
  must be a single line starting with a vendor read-only verb: `display` (Huawei, H3C) or `show`
  (DPtech).
- The only other commands allowed are two session-level paging commands that last for the current
  session only: `screen-length 0 temporary` (Huawei) and `screen-length disable` (H3C).
- [`tests/test_readonly_commands.py`](tests/test_readonly_commands.py) enforces this in CI (including an
  AST check over `scripts/probe_*.py`). A new vendor, verb or paging command requires a deliberate
  change to that test.
- At runtime, [`src/aion/readonly.py`](src/aion/readonly.py) is enforced fail-closed inside
  `SSHClient.run()` before any bytes are sent, rejecting non-read-only verbs, `?` and ASCII control
  characters (`ReadOnlyCommandError`, non-retryable). Session paging commands are isolated to
  `_run_paging_disable()`.
- The collector is meant to run under a read-only device account.

### SSH authentication and host keys

- Authentication is public key only. The session layer ([`src/aion/ssh/client.py`](src/aion/ssh/client.py))
  has no password authentication path, and it does not search for keys or use an SSH agent by
  default.
- The peer host key is checked against an OpenSSH `known_hosts` file before authentication:
  - known host, matching key: the connection continues;
  - known host, different key: the connection is refused and not retried;
  - unknown host: the key is accepted on first use (TOFU), appended to `known_hosts` and logged
    with its SHA256 fingerprint.
- Host-key verification cannot be switched off. See [`docs/ops-ssh-hostkeys.md`](docs/ops-ssh-hostkeys.md).
- `allow_legacy_algorithms` is `true` in the example settings so that older devices can connect:
  SHA-1 key exchange is offered after the modern algorithms. It can be set to `false` globally or
  per device in the inventory.

### Cockpit, Q&A, backups and demo

- The cockpit API, the sign-in service and the access-code gate bind to `127.0.0.1` only. Remote
  access goes through a reverse proxy with TLS. Production uses personal accounts (see
  `docs/accounts.md`); the access code is used for the public demo and kept as a fallback.
- Standalone HTTP services emit immutable offline CSP and security headers (`default-src 'self'`,
  `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`) aligned
  with the nginx templates via [`src/aion/security_headers.py`](src/aion/security_headers.py).
- Access-code gate `POST /_gate/login` and `/_gate/logout` enforce same-site checks (`same_site`)
  and return HTTP `400` on cross-site requests before updating lockout state or cookies.
- Q&A local model endpoint checks (`local_host`) enforce an explicit allowlist of loopback and
  private IP literals (IPv4/IPv6 loopback, RFC 1918 and IPv6 ULA), rejecting DNS hostnames and
  public/special ranges.
- Optional platform-state backups ([`scripts/backup_platform_state.py`](scripts/backup_platform_state.py))
  encrypt archives with AES-256-GCM and `scrypt` (format v2), use hot SQLite backups, restrict
  private file permissions, and never rely on DPAPI; see `docs/ops-platform-backup.md`.
- The public demo serves only datasets produced by `scripts/build_demo_dataset.py`, which sanitizes
  hostnames, addresses and free-text identifiers and fails on a detected leak.
- Public test fixtures under `tests/fixtures/` are guarded by a permanent privacy gate in
  [`tests/test_lan184_host_config.py`](tests/test_lan184_host_config.py) covering IPs, MACs,
  serials/ESNs, accounts, paths, floor hostnames and org hints with a narrow, justified allowlist.
- Device inventories, credentials, SSH keys, raw device output and runtime data are not part of the
  repository.
