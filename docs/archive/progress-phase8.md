# Progress Archive — Phase 8

Oldest Phase 8 rows of `PROGRESS.md` §2, moved here verbatim on 2027-01-01 to keep the board within budget.
Not loaded by default. The same tickets are also recorded in `CHANGELOG.md`.
Active work continues in [`PROGRESS.md`](../../PROGRESS.md).
Earlier phases: [`progress-phase7.md`](progress-phase7.md).

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-294 | `045dc34` | #326 | Preserve bare `\r`, handle `CSI 2K`/`1K`, retain `_resync_needed`/`partial` on pager failure, and abort fatal `_connect_once` errors |
| LAN-300 | `5a79de7` | #322 | Share `same_site(headers)` and reject cross-site `POST /_gate/login` and `/_gate/logout` with HTTP 400 before lockout/cookie updates |
| LAN-293 | `c5e382d` | #321 | Align recovery `_summary_problem()` with `collect_batch()` skipped-device counts and reject negative counts |
| LAN-288 | `e542a01` / `6adc205` | #319 / #320 | Read-only API weak ETag / `304`, bounded LRU `ConditionalCache`, historical smart polling, `GET /api/quality`, 7-dim quality + M8.2 insights UI, and `aionweb` `raw/` ACL hotfix (#320) |
| LAN-287 | `4e4a189` | #318 | `/deck` troubleshooting loop, history keyboard navigation, shortcut guard, and collapsible rail labels |
| LAN-286 | `385d838` | #317 | Ultrawide column and overview matrix keyboard/touch; no API, risk, or production change |
| LAN-285 | `34c71d2` | #316 | Config change-domain tags and 3-day temporal risk overlap on `GET /api/device/<id>/trend`, with SQLite / hybrid / disk fallback and no schema bump |
| LAN-284 | `769e9bf` | #315 | Populate SQLite v4 `port_transitions`, add pure-stdlib port transition/flapping/error-growth insights (`aion.intelligence.ports`) with LAN-242 partial-capture guards, and integrate `insights.ports` in `GET /api/device/<id>/trend` (`PENDING_PRODUCTION_DATA_WINDOW`) |
| LAN-283 | `3db0b625` | #314 | Populate SQLite v4 `device_metrics` & `risk_facts`, add 30/90d robust health trends (`aion.intelligence.trends`) and risk recurrence/flapping (`aion.intelligence.recurrence`), and expose SQLite-backed `GET /api/device/<id>/trend` auxiliary insights with disk fallback |
| LAN-282 | `1b4aaaa` | #313 | Offline 7-dimension parse quality evaluator (`aion.quality`), atomic `reports/<day>/quality.json` sidecar, demo sanitizer allowlist, and one-time SQLite v3→v4 migration |
| LAN-281 | `091acd1` | #312 | `SectionDiag` protocol, 6-parser diagnostics instrumentation, LAN-280 upstream reconciliation, atomic `parse_diagnostics_<profile>.json` sidecar, and demo sanitizer allowlist |
| LAN-280 | `aa319b3` | #311 | Collect metadata enrichment (`section`/`sections`/`rejected`/`reject_status`/`truncated`/`duration_ms`/`raw_lines`, `stage_error_kind`), unified CLI reject detection, and `identity.json` `field_sources` |
| LAN-279 | `f0533c9` | #310 | Unify resolved vs `unconfirmed` (`not_collected` / `not_evaluated`) semantics in `aion.analysis.evaluation` & `day_trends`, across HTML/MD reports, `RiskReports`, cockpit API/UI, AI briefing/Q&A, and legacy report read compatibility |
| LAN-278 | `dfa9860` | #309 | Sanitize `tests/fixtures/` (IPv4/MAC/ESN/account/hostname/org hints), add synthetic H3C basic fixtures (`h3c_s10506`, `h3c_s5120ei`), and extend `test_lan184_host_config.py` privacy gate |
| LAN-292 | `8d46e70` | #308 | Replace 3× `icacls.exe` calls in Windows `restrict_private()` with Win32 `SetNamedSecurityInfoW` (~47× faster for real `aiom` restore scale) and log `LAN-274` cloud-demo sync |
| LAN-274 | — | — | Sync `cloud-demo` (`20261229-163224`, `f6f633a`), verify `aiom` `nginx gzip`, and align repo docs |
| LAN-291 | `f6f633a` | #307 | Post-PR #306 EGM audit hardening: backup `known_hosts` bind, derived-index/lock/tmp exclusions, pre-scrypt & ACL owner checks, PS5.1 wrapper, `setup_aion_web.ps1` admin backup dir & TLS rollback order, SQLite downgrade guard & WAL retry, doc sync |
| LAN-277 | `70fdd3d` | #306 | Encrypted platform-state backup, verify, restore, and key rotation (AES-256-GCM format v2, scrypt N=2^17, SQLite hot backup) |
| LAN-276 | `3a81d5b` | #305 | `setup_aion_web.ps1` pre-check/rollback, gzip templates, and `/export/` download-audit byte tracking (live on `aiom` since 2026-12-28) |
| LAN-290 | `c2793e5` | #304 | Raise `log_triage` retry `temperature` (`0.2 → 0.5 → 0.7`, cap `0.8`) after `max_tokens` cutoffs to break thinking loops |
| LAN-289 | `9978d3c` | #303 | Raise `briefing-v3` `max_tokens` from 6000 to 24000 and show live AI queue progress in `run-state.json`, overview AI box, and collection stage |
| LAN-275 | `b318eda` | #302 | Harden SQLite v3 index reliability: cross-process/thread write mutex, temp-DB atomic rebuild, corruption recovery, cleanup sync, and WAL `auth.db` |
