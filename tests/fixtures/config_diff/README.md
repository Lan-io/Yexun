# Config diff fixtures (LAN-189)

Hand-written configuration snippets in each vendor's syntax, used only to test the config diff
(`aion.analysis.config_diff`). They are **not** captured device output and come from no device.
Addresses are RFC 5737; every secret is invented.

Each `<vendor>_prev.cfg` / `<vendor>_curr.cfg` pair holds one added line, one removed line, one modified
line, a re-encrypted cipher (must not show as a change), a plaintext secret that changes (must be redacted);
the Huawei pair also has a changed `!Last configuration was updated` clock line (must not show as a change).
