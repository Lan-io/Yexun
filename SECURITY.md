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
- [`tests/test_readonly_commands.py`](tests/test_readonly_commands.py) enforces this in CI. A new
  vendor, verb or paging command requires a deliberate change to that test.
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

### Cockpit and demo

- The cockpit API, the sign-in service and the access-code gate bind to `127.0.0.1` only. Remote
  access goes through a reverse proxy with TLS. Production uses personal accounts (see
  `docs/accounts.md`); the access code is used for the public demo and kept as a fallback.
- The public demo serves only datasets produced by `scripts/build_demo_dataset.py`, which sanitizes
  hostnames, addresses and free-text identifiers and fails on a detected leak.
- Device inventories, credentials, SSH keys, raw device output and runtime data are not part of the
  repository.
