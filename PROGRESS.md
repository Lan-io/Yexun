# Progress — Yexun（夜巡）

**Last Updated**: 2026-12-31
**Current Phase**: Phase 8 — Data observability, operational intelligence & production hardening (M8.0–M8.2 complete, M8.3 in progress; Phase 7 core complete, LAN-198 parked in Backlog). Phase 6 closed 2026-12-13.
**Archives** (not loaded by default; read only for a specific ticket's history):
[Phase 0–5](docs/archive/progress-phase0-5.md) ·
[Phase 6](docs/archive/progress-phase6.md) ·
[Phase 7](docs/archive/progress-phase7.md) ·
per-ticket detail is in `CHANGELOG.md` and the PR description.

This file is a status board, not a log. Update rules: `AGENTS.md` → 文档同步与写入预算.

---

## 1. Active

- **M8.3 status**: Complete (`LAN-286` `385d838` #317, `LAN-287` `4e4a189` #318, `LAN-288` `e542a01` #319); hotfix for `aionweb` `raw/` ACL isolation in `/api/quality` on `fix-lan-288-quality-raw-acl`. Production 24h observation stays an independent owner-approved follow-up.
- **M8.2 merged pending prod window (`LAN-284`)**: `769e9bf` #315 (`port_transitions` & `insights.ports`) merged to `main`, remains `PENDING_PRODUCTION_DATA_WINDOW` until ≥ 7 consecutive days of live LAN-242 full port data accumulate on `aiom` with owner approval.
- **M8.1 status**: Complete (`LAN-280` `aa319b3` #311, `LAN-281` `091acd1` #312, `LAN-282` `1b4aaaa` #313).
- **M8.0 status**: Complete (`LAN-279` merged at `f0533c9` #310; `LAN-274` closed 2026-12-29 with `cloud` demo synced to `20261229-163224` at `f6f633a`).
- **Live production (`aiom`)**: runs `e542a01` (SQLite v4 rebuilt across 140 days on 2026-12-31, `cryptography 51.0.1`, LAN-276 nginx `gzip`/`X-Aion-User`, `briefing-v3`, `logs-v3` retry temperature, `auth.db` WAL, `cockpit.sqlite` DELETE). `LAN-240`, `LAN-252`, and `LAN-213` are closed (`Done`). Next Phase 7 parked item: `LAN-198` (Windows model host for config-level use cases).
- LAN-75 / 76 / 77 / 78 cancelled. Model-assist rules: `AGENTS.md` Hard Rules, `docs/assist.md`.

## 2. Recently Done (one line each; detail in `CHANGELOG.md`)

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-288 | `e542a01` | #319 | Read-only API weak ETag / `304`, bounded LRU `ConditionalCache`, historical smart polling, `GET /api/quality`, and 7-dim quality + M8.2 insights UI |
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
| LAN-269 | `b0c9b1d` | #301 | Public repo audit: update README/SVGs, scrub privacy residuals, fix issue template label, align GitHub ruleset and Linear project `Yexun` |
| LAN-268 | `eb62a14` | #300 | Fix cockpit review consistency issues (D1–D7, O1, §7 nav risk count): port counts, interface filter scope, warnings, durations, 90-night nav |

Keep at most ~20 rows. Move older rows to the archive.

## 3. Production State & Standing Prohibitions

These hold until an explicit owner decision changes them.

- Daily chain: `AI-OM-nightly` at 02:30 runs basic → standard → report → registration in order (LAN-196);
  the four stage tasks keep no trigger (`-Fixed` restores 02:30 / 03:30 / 04:00 / 04:15).
  `StartWhenAvailable` is set; it is **not** ordered catch-up. Do not add `EndBoundary`.
- The four wrappers take `temp/recovery/pipeline.lock`; on a conflict standard / report / registration wait a bounded time
  (LAN-186), then exit 3 and **skip**; basic skips at once and has a 3000 s hard limit (exit 5).
- Recovery coordinator (LAN-130) **will not be built** (2026-12-18, LAN-201: gw-era design, overlap solved by LAN-196 / LAN-186,
  auto re-collection not worth it). Missed or skipped stages are handled by hand: `docs/ops-windows-recovery.md` 手动恢复.
  Its code was deleted in LAN-202 (owner confirmed 2026-12-18); `aion.recovery.state` / `lock` stay.
- Never re-collect a past date. Do not backfill 2026-10-15. A historical report is
  rebuilt with `generate_daily_report.py` from data already on disk.
- Pending owner decision: report-only regeneration for 2026-10-08 (no re-collection).
- dev-14 / dev-15 FAN1 fault is known and reported (no spare parts, 2026-11-01). The daily P1
  `env_fan_fault` stays by design; do not suppress or special-case it.
- LAN-132 reader tests are synthetic; they do not prove the live dev-05 pager miss is gone.
- Cloud demo security red lines (sanitized output only, LAN-156 gate, `127.0.0.1` bind, gate code never in a file)
  moved to `AGENTS.md` Hard Rules on 2026-12-05.
- aiom is the only collector since 2026-11-24, with no standby: gw was retired 2026-12-13 (LAN-187) and holds no AI-OM
  tasks, code or keys, so there is no gw rollback. Recover on aiom (`docs/ops-windows-recovery.md`) or move per `docs/ops-windows-migrate.md`.
- aiom holds no GitHub credentials; code reaches it only by `git push` from the dev machine (`main` only for
  `C:\ai-om-platform`). Its cockpit runs as `AION-web-*` startup tasks (owner decision 2026-11-20), never `0.0.0.0`
  for the Python services.
- Owner name + phone in the report footer / registration come only from aiom `config/settings.yaml` `report`; never commit them (`docs/ops-migrate-gw-to-vm.md`).
- Cockpit sign-in on aiom is by personal account (2026-12-18, owner). Rollback: `switch_login.ps1 -Mode gate`; code before accounts (LAN-214–LAN-218): `dbfb7cd`. Keep `AION-web-gate`, its code and the Q&A passcode until the owner decides.
- Model side-commentary (2026-12-18, owner): aiom `assist` section → dev Mac (`personal`, summary + log), token in `config/assist-dev-mac.token`. Rollback: restore `config/settings.yaml.bak-assist-20261218`, `register_aiom_tasks.ps1 -DisableAssist`.

## 4. Pitfalls (keep short; one line each)

- The real inventory is `config/device-inventory.json` (gitignored, per machine; a fresh clone has none — copy it in). Tests read `docs/device-inventory.example.json`. Clones from before the 2026-12-10 history rewrite must not push: re-clone.
- Collect passes only ok outputs to parsers. Every parser section must declare its
  `inputs`, or command failures stay silent.
- Wire every new parsed field into `load_day` / risk, or it is dead signal.
- `plugin.parse(commands=...)` is the **planned** table, not the execution result.
  An H3C table with no `alarms` rows is an empty chain: unevaluated, one
  `command_failed` hint in `load_day`, never a fallback to `H3C_ALARM_CANDIDATES`.
- Import boundaries (`tests/test_import_boundaries.py`): `aion.parsers.*` must not
  import `profiles` / `vendors` / `collect` / `ssh`; root `aion` imports no `aion.*`.
  Allowed long-term edges: `profiles.basic|standard → vendors`, `config → thresholds`.
- `trend.counts` counts device + problem + port, not risk rows; use `dayChanges` (`frontend/src/lib/changes.ts`) for figures shown next to a row count.
- `day_index.risk_total` counts devices with a P0–P3 rollup, not risk rows.
- Use local `date.today()` (via `_local_today`), not UTC, for the business day.
  Tests patch `_local_today`.
- A same-day production rerun overwrites that day's `raw/` `data/` `reports/`
  `backups/`. Copy and hash first.
- Wrapper lock tests must copy `run_basic_all.ps1` + `_pipeline_lock.ps1` into a temp
  repo. Holding the source-tree `pipeline.lock` can make a real daily stage exit 3.
- Do not widen `_SCAN_WINDOW` to hide an erased pager; render the visible screen.
- `display health` on Huawei USG9560 is CPU/memory, not a temperature source.
- CI runs on `windows-latest` only: recovery lock tests use kernel32.
- Task Scheduler runs wrappers with `powershell.exe` 5.1: a `.ps1` must be ASCII or UTF-8 with BOM.
- Demo sanitizer must cover free-text identifiers too (log login names, report footer); spot-check output.
- Server 2022: the built-in OpenSSH.Server capability shares the `sshd` service name with the MSI build; a CU
  reboot can wipe the MSI service. Keep only the MSI build. OpenSSH 10.x rejects `GSSAPIAuthentication`: run `sshd -t`.
- aiom: S4U registration for another local account is refused; tasks use Password logon via `deploy/aiom/` scripts.
- Fleet health is the healthy-device rate (`aion.health`); never sum deductions across devices again.
- Cloud demo port 22 is ufw `LIMIT` (6 new connections / 30 s): reuse one SSH connection (ControlMaster), as `publish_demo.py` does.
- aiom program root is read-only for aiomsvc: a new data-root folder (e.g. `assist/`) needs its `(OI)(CI)M` grant in `setup_aiomsvc.ps1`, or the task fails with `PermissionError`.
- `aionweb` has no ACL on `raw/`: cockpit read-only API and ETag code must catch `OSError`/`PermissionError` on any `raw/` check (`Path.is_dir()` raises `PermissionError` on Windows).
- The cockpit resolves its data root once at start-up: after switching `current`, restart `aion-cockpit`.
- ZeroTier to aiom down: jump via gw to aiom's office IP with `HostKeyAlias=<aiom ZeroTier IP>` (strict check); `publish_demo.py --aiom-host` takes the alias.

## 5. Open Follow-ups (not tickets yet)

- LAN-125: devices an interrupted batch never reached have no row status (needs
  inventory-based eligibility); single-device rerun vs summary (B7); `alarm_text`
  power/fan "failed" keywords (B5); S12700E fan and Huawei `NotSupply` semantics
  (need live raw / ops decision).
- Cockpit acceptance skill: `verify-cockpit` (LAN-67 contract) was removed with the old
  workbench in LAN-155; open a ticket if a skill for the new pages is wanted.
- Demo: `registration.xlsx` is withheld (binary, not sanitized); a sanitized workbook needs openpyxl
  rewriting and its own ticket. Tile board on very wide screens still groups by role row.
- Security review 2026-11-20 (open): per-device `legacy_algorithms: false` needs one approved single-device real check before any inventory flip.
