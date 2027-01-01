# Progress Archive — Phase 8

Oldest Phase 8 rows of `PROGRESS.md` §2, moved here verbatim on 2027-01-01 to keep the board within budget.
Not loaded by default. The same tickets are also recorded in `CHANGELOG.md`.
Active work continues in [`PROGRESS.md`](../../PROGRESS.md).
Earlier phases: [`progress-phase7.md`](progress-phase7.md).

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-274 | — | — | Sync `cloud-demo` (`20261229-163224`, `f6f633a`), verify `aiom` `nginx gzip`, and align repo docs |
| LAN-291 | `f6f633a` | #307 | Post-PR #306 EGM audit hardening: backup `known_hosts` bind, derived-index/lock/tmp exclusions, pre-scrypt & ACL owner checks, PS5.1 wrapper, `setup_aion_web.ps1` admin backup dir & TLS rollback order, SQLite downgrade guard & WAL retry, doc sync |
| LAN-277 | `70fdd3d` | #306 | Encrypted platform-state backup, verify, restore, and key rotation (AES-256-GCM format v2, scrypt N=2^17, SQLite hot backup) |
| LAN-276 | `3a81d5b` | #305 | `setup_aion_web.ps1` pre-check/rollback, gzip templates, and `/export/` download-audit byte tracking (live on `aiom` since 2026-12-28) |
| LAN-290 | `c2793e5` | #304 | Raise `log_triage` retry `temperature` (`0.2 → 0.5 → 0.7`, cap `0.8`) after `max_tokens` cutoffs to break thinking loops |
| LAN-289 | `9978d3c` | #303 | Raise `briefing-v3` `max_tokens` from 6000 to 24000 and show live AI queue progress in `run-state.json`, overview AI box, and collection stage |
| LAN-275 | `b318eda` | #302 | Harden SQLite v3 index reliability: cross-process/thread write mutex, temp-DB atomic rebuild, corruption recovery, cleanup sync, and WAL `auth.db` |
