# Progress — Yexun（夜巡）

**Last Updated**: 2027-01-02
**Current Phase**: Phase 8 — Data observability, operational intelligence & production hardening (M8.0, M8.1, M8.3 complete; M8.2 implementation complete, LAN-284 pending owner-approved read-only replay; Phase 7 core complete, LAN-198 parked in Backlog). Phase 6 closed 2026-12-13.
**Archives** (not loaded by default; read only for a specific ticket's history):
[Phase 0–5](docs/archive/progress-phase0-5.md) ·
[Phase 6](docs/archive/progress-phase6.md) ·
[Phase 7](docs/archive/progress-phase7.md) ·
[Phase 8](docs/archive/progress-phase8.md) ·
per-ticket detail is in `CHANGELOG.md` and the PR description.

This file is a status board, not a log. Update rules: `AGENTS.md` → 文档同步与写入预算.

---

## 1. Active

- **M8.3 status**: Complete and closed (`LAN-273` `Done`; `LAN-286` `385d838` #317, `LAN-287` `4e4a189` #318, `LAN-288` `e542a01` #319 + ACL hotfix `6adc205` #320; 24h+ stability, Edge `304`, `b6c3e38` checks, and `2027-01-02` nightly/assist/indexes in `docs/ops-m83-observation.md`). Follow-ups merged to `main`: `LAN-312` (`db3baaf` #340), `LAN-313` (`92c6437` #341), `LAN-314` (`bfafc1c` #342), `LAN-315` (`4884ad7` #343).
- **M8.2 status**: Implementation complete (`LAN-283` `3db0b625` #314, `LAN-285` `34c71d2` #316, `LAN-284` `769e9bf` #315); `LAN-284` read-only production replay (`2026-12-26`–`2027-01-01` 7/7 full, 142 indexed dates `2026-08-10`–`2027-01-02` 743/743 exact match, API parity 22/22) passed in `docs/ops-lan284-production-replay-2027-01-02.md` and `docs/intelligence-ports.md` §7 — PR pending review, awaiting owner closeout (`LAN-284` / `LAN-272` remain `In Review`).
- **M8.1 status**: Complete and closed (`LAN-271` `Done`; `LAN-280` `aa319b3` #311, `LAN-281` `091acd1` #312, `LAN-282` `1b4aaaa` #313).
- **M8.0 status**: Complete and closed (`LAN-270` `Done`; `LAN-279` merged at `f0533c9` #310; `LAN-274` closed 2026-12-29 with `cloud` demo synced to `20261229-163224` at `f6f633a`).
- **Live production (`aiom`)**: runs `62ab28f` (PR #339; upgraded from `b6c3e38` on `2027-01-02 15:28`, SQLite v4 across 142 indexed dates `2026-08-10`–`2027-01-02`, `2027-01-02` nightly `failed=none` & `assist` `drained`, `LAN-308` 3 composite indexes verified, `cryptography 51.0.1`, LAN-276 nginx `gzip`/`X-Aion-User`, `auth.db` WAL, `cockpit.sqlite` DELETE). `LAN-240`, `LAN-252`, `LAN-213`, `LAN-270`, `LAN-271`, and `LAN-273` are closed (`Done`). Next Phase 7 parked item: `LAN-198` (Windows model host for config-level use cases).
- LAN-75 / 76 / 77 / 78 cancelled. Model-assist rules: `AGENTS.md` Hard Rules, `docs/assist.md`.

## 2. Recently Done (one line each; detail in `CHANGELOG.md`)

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-316 | — | — | Align Linear project metadata, close M8.0/M8.1 parents (`LAN-270`/`LAN-271`), sync `PROGRESS.md`/`PROJECT.md` to `aiom` `62ab28f`, and unify M8.2 pending-replay wording |
| LAN-311 | `62ab28f` | #339 | Record M8.3 24h+ `aiom` stability, `b6c3e38` deploy smoke checks, `2027-01-02` nightly/assist/indexes, Edge `304`/zero-polling evidence, `LAN-284` 7/7 window, and `LAN-273` closeout in `docs/ops-m83-observation.md` |
| LAN-315 | `4884ad7` | #343 | Add `/api/days` and `/api/timeline` ETag boundary regression tests (presence vs stat metadata, missing-dir skip, `seen_before`, SQLite header/WAL/SHM, auth-before-`304`) and note APFS-only benchmark limit |
| LAN-314 | `bfafc1c` | #342 | Tighten `monthDay()` to return `""` for non-strings, empty strings, and invalid dates; add `monthDay`/`dayTitle`/`nightTitle` regression tests (rebuilt `frontend/dist/`) |
| LAN-313 | `92c6437` | #341 | Share single-pass `os.scandir` `DaysScan` across `/api/days` ETag + assembly, single-stat `dir_exists`, and `dir_names` for `/api/timeline` `seen_before` |
| LAN-312 | `db3baaf` | #340 | Fix `Help` `Escape` close/refocus, `Nights`/`monthDay` missing-date title guard, and `Roll` `.sr` final value (rebuilt `frontend/dist/`) |
| LAN-305 | `6267ae8` | #337 | Fix DPtech/H3C negative UTC offsets, add 5-min future-skew bound to `within_last_hours`, and count non-absent DPtech power/fan as `present` |
| LAN-309 | `19df8d9` | #336 | Add per-run `JsonReadCache` in `aion.storage` shared across `load_day` and `evaluate_day`/`write_day_quality` (no `raw/` caching) |
| LAN-307 | `c6ba941` | #335 | Add raw/normalized diff fast paths, drop regex in `_strip_timestamps`, and add rolling backup cache with intervening-day probing in SQLite rebuilds |
| LAN-302 | `e16c732` | #331 | Add `OSError`-safe path helpers, guard all 49 cockpit/quality probes, and add symlink/root-containment checks in `cleanup.py` and `backup_continuity.py` |
| LAN-303 | `7469b5b` | #334 | Extract stdlib `aion.readonly` (preserving `LAN-297` rules/AST guard), enforce fail-closed `SSHClient.run()`, and isolate paging commands |
| LAN-308 | `0d0bdea` | #333 | Add 3 composite `(device_id, day)` indexes in SQLite v4 schema without bumping `SCHEMA_VERSION` or adding `ANALYZE` |
| LAN-304 | `004fb9d` | #332 | Guard 7 CLI-rejected primary fallback sites across Huawei/H3C/DPtech standard parsers and parse Huawei active alarms row-first |
| LAN-306 | `bacc6d2` | #330 | Share immutable `OFFLINE_CSP`/`SECURITY_HEADERS` matching nginx templates across cockpit, auth, and gate standalone HTTP services |
| LAN-301 | `41846f4` | #329 | Sync A-batch (`LAN-293`–`LAN-300`) handoff docs, archive oldest rows, and restore `etag.py` PEP 8 blank lines |
| LAN-299 | `29dcedb` | #323 | Coalesce cockpit `Turns` across users by `self.path`, bypass queue for `304`, and replace `_ETAG_TOKEN_RE` with a linear scanner |
| LAN-298 | `cec06ad` | #328 | Catch `OSError` in backup restore cleanup, reject symlinks in POSIX `restrict_private`, guard `rotate_key`, and use `?mode=ro` in `_inspect_existing_index` |
| LAN-297 | `7eaac43` | #327 | Move inline `logbuffer starttime` probe commands into `PROBES` with AST guard and block `?`/control chars in read-only guards |
| LAN-296 | `0194357` | #324 | Replace Q&A `local_host` `is_global` denylist/hostname fallback with explicit loopback/private IP literal allowlist |
| LAN-295 | `094d6e7` | #325 | Skip interface separator lines early in Huawei/H3C/DPtech basic parsers and scope Huawei `administratively` match to status columns |
| LAN-294 | `045dc34` | #326 | Preserve bare `\r`, handle `CSI 2K`/`1K`, retain `_resync_needed`/`partial` on pager failure, and abort fatal `_connect_once` errors |
| LAN-300 | `5a79de7` | #322 | Share `same_site(headers)` and reject cross-site `POST /_gate/login` and `/_gate/logout` with HTTP 400 before lockout/cookie updates |
| LAN-293 | `c5e382d` | #321 | Align recovery `_summary_problem()` with `collect_batch()` skipped-device counts and reject negative counts |
| LAN-288 | `e542a01` / `6adc205` | #319 / #320 | Read-only API weak ETag / `304`, bounded LRU `ConditionalCache`, historical smart polling, `GET /api/quality`, 7-dim quality + M8.2 insights UI, and `aionweb` `raw/` ACL hotfix (#320) |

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
