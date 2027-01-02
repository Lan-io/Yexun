# Changelog

All notable changes to Yexun (formerly `AI-OM-Platform`) are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]

### GitHub presentation & v0.7.0 release prep (2027-01-02, draft branch `docs/github-presentation-v0.7.0`)

- **Changed**: updated `README.md`, `README.zh-CN.md`, `SECURITY.md`, `AGENTS.md`, `PROJECT.md`, `PRODUCT.md`, `PROGRESS.md`, `docs/conventions.md`, `docs/intelligence-ports.md`, `docs/ops-lan284-production-replay-2027-01-02.md`, `docs/ops-migrate-gw-to-vm.md`, `docs/ops-windows-basic-schedule.md`, `config/settings.example.yaml`, and `docs/images/architecture*.svg` to reflect Phase 7 core completion, Phase 8 closure (`LAN-270`–`LAN-273` / `LAN-284` `Done`), runtime read-only guard, `quality.json`, SQLite v4, weak ETag/`304`, `Three.js` MIT attribution, and `readonly` placeholder sanitization in docs/config examples.
- **Added**: `docs/images/social-preview.png` (1280×640 dark-theme GitHub Social Preview draft).
- **Boundary**: documentation and static visual assets only; zero changes to code, tests, CI, `LICENSE`, font OFL files, Git tags, or releases.

## [0.7.0] - 2027-01-02 (Draft — not yet tagged or released)

Spans Phase 6 closeout, Phase 7 core delivery (configuration diffs/baseline, optional local-model side commentary and Q&A, personal accounts, and redesigned dark cockpit), and Phase 8 completion (SQLite v3→v4 reliability/observability, 7-dimension parse quality, deterministic historical insights, encrypted platform backups, API ETag/304, runtime read-only guard, and M8.3 hardening).

**Highlights (157 commits, `v0.6.0..852b3c6`, PR #188–#345)**:

- **Production Stability & Security**: sequential `02:30` nightly batch (`LAN-196`), bounded lock waits & `basic` hard timeout (`LAN-186`), `gw` retirement (`LAN-187`), stdlib runtime fail-closed read-only guard in `SSHClient.run()` (`LAN-297`, `LAN-303`), CR/CSI pager hardening (`LAN-294`), SQLite atomic rebuilds & cross-process write lock (`LAN-275`, `LAN-298`), AES-256-GCM platform-state backups with fast Win32 DACL (`LAN-277`, `LAN-291`, `LAN-292`), Web upgrade pre-check/rollback/gzip (`LAN-276`), personal accounts/TOTP/RADIUS/audit (`LAN-214`–`LAN-219`), offline CSP/security headers (`LAN-306`), gate CSRF checks (`LAN-300`), Q&A private/loopback IP allowlist (`LAN-296`), `OSError`/symlink guards (`LAN-302`), and `tests/fixtures/` full privacy sanitization + gate (`LAN-184`, `LAN-278`).
- **Historical Intelligence & Quality Observability**: enriched collect metadata & unified CLI reject attribution (`LAN-280`), 6-parser `SectionDiag` sidecars (`LAN-281`), 7-dimension `quality.json` evaluator & one-time SQLite v3→v4 migration (`LAN-282`), 30/90-day health trends & risk recurrence (`LAN-283`), full-port `port_transitions` & Huawei per-port error tracking (`LAN-242`, `LAN-284`, 142-day production replay `PASS` 743/743), config diffs/baseline & 3-day temporal risk overlap (`LAN-189`, `LAN-194`, `LAN-285`), plus optional off-by-default daytime local-model commentary (`briefing-v4`, log triage, config explanations, fault guidance cards, manual trigger) and Q&A (`LAN-188`–`LAN-210`, `LAN-228`, `LAN-237`, `LAN-254`, `LAN-267`, `LAN-289`, `LAN-290`).
- **Operational Cockpit & Responsive Experience**: dark-first redesign with dot-matrix moon branding and removal of legacy `/old` and `/wall` (`LAN-241`–`LAN-266`), risk holds (`LAN-223`, `LAN-230`), end-to-end troubleshooting loop (`LAN-287`), 7-dim quality & auxiliary insights UI (`LAN-288`), 4K/21:9/32:9 ultrawide layouts, `>=44px` phone matrix touch target, and WebGL-less 2D fallback (`LAN-263`, `LAN-286`).
- **API Performance**: weak ETag / `304 Not Modified` with auth-before-`304` and historical smart polling (`LAN-288`), cross-user `Turns` coalescing with queue bypass on `304` (`LAN-262`, `LAN-299`), single-pass `os.scandir` `DaysScan` for `/api/days` & `/api/timeline` (`LAN-313`, `LAN-315`), composite `(device_id, day)` SQLite v4 indexes (`LAN-308`), diff fast paths & rolling backup cache (`LAN-307`), and shared per-day `JsonReadCache` (`LAN-309`).
- **Accessibility & Data Integrity**: full keyboard navigation with IME/input shortcut guards, `Escape` focus restore, `Roll` `.sr` final-value announcement, `Nights` missing-date guard (`LAN-286`, `LAN-287`, `LAN-312`, `LAN-314`), unified `resolved` vs `unconfirmed` risk recovery semantics (`LAN-279`), interface separator/admin-down fixes (`LAN-295`), CLI-reject fallback filtering & row-first Huawei alarms (`LAN-304`), and negative UTC offsets / DPtech presence counts (`LAN-305`).
- **Upgrade notes**: adds runtime dependency `cryptography>=51.0.1,<52`; SQLite `cockpit.sqlite` upgrades one-way from `"3"` to `"4"` (older code rejects downgrade; rebuild from file SSoT with `--all-days` if rolling back); `/old` and `/wall` are removed; stricter runtime guards (`SSHClient.run()`, offline CSP, gate CSRF, Q&A literal private/loopback IP allowlist).

Note: tag `v0.7.0` has not been created yet; compare links at the bottom of this file will be updated when `v0.7.0` is tagged.

### LAN-284: Production read-only replay verification and acceptance report (2027-01-02)

- **Added** (`docs/ops-lan284-production-replay-2027-01-02.md`): recorded read-only `aiom` precheck (`2026-12-26`–`2027-01-01` 7/7 full, `2027-01-02` also full, `2026-12-25` 18 partial / 4 full boundary), SQLite v4 audit (`version=4`, `quick_check=ok`, 142 indexed/collected dates `2026-08-10`–`2027-01-02`, 743 `port_transitions` rows, 0 anomalies, unchanged SHA-256), isolated temp-copy replay parity (full-history 743/743 and incremental 62/62 / 7d 55/55 exact match across all 16 columns), truncation/vendor-counter/physical-port/risk boundary checks (Huawei 946/946 verified from `2026-09-25` and 77/77 full-day sum reconciliation; H3C/DPtech `counter_unavailable`), and `sqlite_v4` vs `disk_fallback` API parity (22/22 across `2026-12-26`, `2027-01-01`, `2027-01-02`). Conclusion: `PASS`; PR pending independent review before closing `LAN-284`.
- **Changed** (`docs/intelligence-ports.md`, `PROGRESS.md`): updated `docs/intelligence-ports.md` §7 from `PENDING_PRODUCTION_DATA_WINDOW` to `PASS — 2027-01-02` linking the acceptance report (keeping structured Huawei `in_errors`/`out_errors` and H3C/DPtech per-port counters as independent future follow-ups); aligned `PROGRESS.md` M8.2 status and 142 indexed-date wording.
- **Boundary**: documentation only; zero changes to code, SQLite schema/`SCHEMA_VERSION`, CI, `aiom` files/services, or Linear ticket state.

### LAN-316: Align Linear project metadata, Phase 8 status wording, and `aiom` `62ab28f` docs (2027-01-02)

- **Changed** (`PROGRESS.md`, `PROJECT.md`, `docs/archive/progress-phase8.md`): aligned repo status docs with Linear (`P-LAN-1`, `LAN-270`/`LAN-271` closed `Done`, `LAN-284`/`LAN-272` kept `In Review` awaiting owner-approved read-only replay), updated live `aiom` version to `62ab28f` (PR #339, deployed `2027-01-02 15:28`), filled `LAN-311` commit/PR ref, updated `PROJECT.md` Phase 8 summary to `SQLite v3→v4`, and archived `LAN-287` verbatim to keep `PROGRESS.md` at 24 rows and 130 lines (≤ 150).
- **Boundary**: documentation and Linear metadata only; zero changes to code, tests, CI, `LAN-284` replay state, or production host state.

### LAN-311: Sync M8.3 observation evidence and `b6c3e38` production status (2027-01-01; updated 2027-01-02)

- **Added** (`docs/ops-m83-observation.md`): recorded T+0 / T+24.9h read-only stability checks on `aiom` (`6adc205` / PR #320, 24h53m uptime, `2027-01-01` nightly batch 22/22 with `quality.json` and `unconfirmed=0`, `AI-OM-assist` 7/7 `drained`, SQLite v4 141 days), `b6c3e38` deployment smoke checks (CI `53148258899` 8/8 `success`, `index.html` blob parity, CSRF `400`, single CSP/XFO headers, Q&A `200`, 13/13 conditional API `200`/`304`), Edge SPA 5/5 `304` + `Permissions-Policy` attribution, controlled browser `47/47` `200` with 2m40s+ historical zero polling, `2027-01-02` nightly (`failed=none`, `healthy_rate=72`, `unconfirmed=0`) and `assist` (`drained`) plus verified `LAN-308` 3 composite indexes across 142 SQLite v4 days, `LAN-284` 7/7 full-port window, and `LAN-273` closeout (`Done`). Noted `LAN-312`–`LAN-315` (#340–#343) merged to `main`.
- **Changed** (`PROGRESS.md`, `docs/archive/progress-phase8.md`): updated live `aiom` version to `b6c3e38` (142 days through `2027-01-02`), marked M8.3 complete (`LAN-273` `Done`), preserved `LAN-312`–`LAN-315` rows with merged commit/PR refs, updated `LAN-288` row to include hotfix PR #320 (`6adc205`), noted `LAN-284` 7/7 consecutive full-port days, and archived `LAN-286` verbatim to keep `PROGRESS.md` at 24 rows and 130 lines (≤ 150).
- **Boundary**: documentation only; zero changes to code, tests, CI, or production host state.

### LAN-315: Add `/api/days` and `/api/timeline` ETag invalidation boundary tests (2027-01-01)

- **Added** (`tests/test_lan288_etag_quality.py`): `TestLan315EtagBoundaries` covering `/api/days` date/device/marker add-remove lifecycle and file-vs-dir toggles; presence-only `/api/days` vs stat-based `/api/timeline` metadata invalidation (summaries, `analysis.json`, HTML, XLSX, plus inner device JSON no-op); `/api/timeline` missing/`not_dir` window dir skip-stat, `seen_before` zero `DirEntry.stat()`/`os.stat()` + historical add/remove, and 30d report lookback boundary; SQLite main 100-byte header digest (pinned `os.stat`), delete/rebuild, synthetic `-wal`/`-shm` add/edit/delete, and uncheckpointed real WAL transactions; auth-before-`304`, per-user ETag isolation, and HTTP fast-`304` assembly skip.
- **Boundary**: tests and docs only; no changes to API schemas, SQLite `SCHEMA_VERSION`, `Cache-Control`/`Vary`, auth order, or global caching.
- **Benchmark**: reproduced 141d×22dev synthetic comparison (`b6c3e38` vs `14c4777`) on macOS APFS only (directional, not production Windows/NTFS): `/api/days` `26.16 -> 5.16 ms` (`os.stat` `7905 -> 5`, `os.listdir` `284 -> 0`), `/api/timeline?days=30` `17.87 -> 12.48 ms` (`os.stat` `670 -> 499`, `DirEntry.stat()` `2442 -> 0`); response JSON and byte lengths match identically. Windows/NTFS could not be measured locally without touching production `aiom` or modifying CI workflows.

### LAN-314: Tighten `monthDay()` fallback for invalid non-empty dates (2027-01-01)

- **Fixed** (`frontend/src/next/lib/dates.ts`): return `""` instead of echoing raw `ymd` when `parseYmd(ymd)` returns `null`, unifying the invalid-input contract for non-strings, empty strings, malformed formats, and nonexistent calendar dates without changing valid `YYYY-MM-DD` output or `parseYmd()`.
- **Tests & Build** (`frontend/tests/nextNights.test.mjs`, `frontend/dist/`): added regression tests covering non-strings, empty/whitespace strings, malformed formats, invalid calendar dates (`2027-02-29`, `2027-02-30`, `2027-04-31`, `2027-13-01`, `2027-00-10`, `2027-01-00`, `0099-01-01`), random non-date text, `dayTitle()`, and `nightTitle()` (`single = false` / `true`); rebuilt `frontend/dist/` (no new Chinese characters or dependencies).
- **Boundary**: stacked on PR #340 (`lan-312-deck-p3-a11y`) where `nightTitle()` lives; no API, risk semantics, style, dependency, or other frontend module changes.

### LAN-313: Eliminate duplicate directory scans in `/api/days` and `/api/timeline` (2027-01-01)

- **Changed** (`src/aion/cockpit/deck.py`, `src/aion/cockpit/etag.py`, `src/aion/cockpit/api.py`): added immutable per-request `DaysScan`/`scan_available_days()` using `os.scandir()` (zero extra per-entry `stat()` on non-symlink entries) and shared it between `compute_api_etag()` and `list_available_days()` in `_assemble_api_turn()` / `dispatch()`; changed `_Hasher.dir_exists()` to a single `os.stat()` + `stat.S_ISDIR()`; added `_Hasher.dir_names()` for `/api/timeline` `seen_before` directories (eliminating per-device-dir `stat()` on historical days); skipped inner `stat_file()` calls when `/api/timeline` day directories are missing.
- **Boundary**: zero changes to response schemas, weak ETag invalidation boundaries, `Cache-Control: private, no-store`, `Vary`, auth-before-`304`, `aionweb` `raw/` ACL isolation, SQLite `SCHEMA_VERSION`, or dependencies; no global cache added.
- **Tests**: added `/api/days` single-scan, `/api/timeline` `seen_before` invalidation, and `OSError` isolation tests in `tests/test_lan288_etag_quality.py`; 141d×22dev synthetic benchmark: `/api/days` `27.11 -> 5.33 ms` (`os.stat` `7903 -> 5`, `os.listdir` `284 -> 0`), `/api/timeline?days=30` `15.39 -> 10.12 ms` (`os.stat` `751 -> 580`, plus zero per-entry `DirEntry.stat()` on earlier days).

### LAN-312: Fix Help Escape close, empty Nights date title, and Roll a11y final value (2027-01-01)

- **Fixed** (`frontend/src/next/Shell.tsx`): close the legend/shortcut `Help()` `<details>` sheet on `Escape`, clear `data-popup`, and restore focus to `<summary>`.
- **Fixed** (`frontend/src/next/lib/dates.ts`, `frontend/src/next/lib/nights.ts`, `frontend/src/next/parts/Nights.tsx`): guard missing/non-string dates in `monthDay()`, add `nightTitle()` so night tooltips never render literal `undefined` (e.g. `undefined P1`), and fall back to index keys when `dates[i]` is absent.
- **Fixed** (`frontend/src/next/parts/Roll.tsx`): render animated values inside `aria-hidden="true"` and expose the final `value` via the existing `.sr` utility so screen readers never announce intermediate animation frames.
- **Tests & Build**: added `monthDay`/`nightTitle` unit tests in `frontend/tests/nextNights.test.mjs`, added `Escape` focus-restore check in `tests/test_lan260_browsers.py`, and rebuilt `frontend/dist/` (no new Chinese characters or dependencies).

### LAN-310: Sync B-batch handoff docs and archive oldest Phase 8 rows (2027-01-01)

- **Changed** (`CHANGELOG.md`, `PROGRESS.md`, `docs/archive/progress-phase8.md`): recorded merged Stitch Loop B-batch tickets `LAN-302`–`LAN-309` (PR #330–#337) and A-batch closeout `LAN-301` (PR #329), and moved `LAN-285`–`LAN-278` plus `LAN-292` verbatim into `docs/archive/progress-phase8.md` to keep `PROGRESS.md` at 20 rows and 126 lines (≤ 150).
- **Boundary**: documentation only; zero code, API, risk, CI, or production changes.

### LAN-305: Fix negative UTC offsets, log upper bound, and DPtech presence counts (`6267ae8`, #337, 2027-01-01)

- **Fixed** (`src/aion/parsers/dptech_standard.py`, `src/aion/parsers/h3c_standard.py`, `src/aion/parsers/_common.py`): extracted sign before `divmod` on `abs(total_seconds)` in DPtech clock formatting (preserving negative fractional and sub-hour offsets), allowed `[+-]` offsets in H3C `_tz_from_clock`, added `max_future_skew: timedelta = timedelta(minutes=5)` upper bound to `within_last_hours`, and counted non-absent DPtech power/fan units as `present` while keeping `supplying` limited to `normal`.
- **Tests**: updated `test_abnormal_power_stays_a_fault_state` and added regression tests in `tests/test_dptech_standard.py`, `tests/test_h3c_standard.py`, and `tests/test_parsers_common.py`.

### LAN-309: Share per-day `JsonReadCache` across `load_day` and `evaluate_day` (`19df8d9`, #336, 2027-01-01)

- **Changed** (`src/aion/storage.py`, `src/aion/analysis/load_day.py`, `src/aion/quality/evaluator.py`, `src/aion/report/cli.py`): added per-run `JsonReadCache`/`JsonReadResult` in leaf module `aion.storage` (zero `aion.*` imports, no global state, distinguishing `ok`/`missing`/`os_error`/`json_error` and Windows directory `PermissionError`), threaded optional `read_cache=None` through `load_day` and `evaluate_day`/`write_day_quality` without caching `raw/`, and shared one cache per `generate_daily_report()` run (100-device benchmark: duplicate opens `503 -> 0`, `Path.stat` `-70.9%`).
- **Tests**: added `tests/test_lan309_json_read_cache.py`.

### LAN-307: Add diff fast paths and rolling backup cache in SQLite rebuilds (`c6ba941`, #335, 2027-01-01)

- **Changed** (`src/aion/analysis/config_diff.py`, `src/aion/analysis/backup_continuity.py`, `src/aion/cockpit/index.py`): added raw-string and canonical line-list equality fast paths plus `classify_normalized_config_change_domains`, removed uncompiled regex in `_strip_timestamps`, added `list_backup_dates`/`probe_and_read_safe_backup_text`, avoided re-sorting descending `backup_dates`, and threaded single-pass backup dates and `_BackupDeviceState` rolling cache through full-history rebuilds/backfills with intervening backup-only day probing and fail-closed `invalid` handling (14d×12dev 2,007-line rebuild: `379.70 ms`, `154` probes).
- **Tests**: expanded `tests/test_p8_intel_config_correlations.py` and `tests/test_lan189_config_diff.py`.

### LAN-302: Guard cockpit `OSError` probes and symlink traversal (`e16c732`, #331, 2027-01-01)

- **Fixed** (`src/aion/paths.py`, `src/aion/quality/evaluator.py`, `src/aion/cockpit/{etag,read_model,deck,backups,pipeline,assist_view}.py`, `src/aion/cleanup.py`, `src/aion/analysis/backup_continuity.py`): added shared `safe_is_dir`, `safe_is_file`, `safe_is_symlink`, and `is_within_root` helpers; reduced unguarded `.is_dir()`/`.is_file()` probes outside `try` across the 7 quality/cockpit modules from 49 to 0; wrapped `assist_view.py` `glob()` and `read_model.py` `iterdir()`; enforced symlink and containment guards in `cleanup.py` and `backup_continuity.py` without touching `.ps1` scripts.
- **Tests**: added `tests/test_lan302_guards.py`.

### LAN-303: Enforce shared runtime read-only guard in `SSHClient` (`7469b5b`, #334, 2027-01-01)

- **Changed** (`src/aion/readonly.py`, `src/aion/ssh/client.py`, `src/aion/collect.py`, `src/aion/assist/check.py`, `scripts/probe_*.py`): extracted stdlib-only `aion.readonly` (`READ_VERBS`, `FORBIDDEN_CHARS`, `readonly_violation`) preserving `LAN-297` `?`/control-char rules and AST guard; enforced fail-closed validation in `SSHClient.run()` raising non-retryable `ReadOnlyCommandError` before sending bytes; isolated `_DISABLE_PAGING_COMMANDS` to `_run_paging_disable()`; passed `vendor` from `collect.py` and all four probe scripts; delegated `assist/check.py` and `tests/test_readonly_commands.py`.
- **Tests**: updated `tests/test_lan132_pager.py` and expanded `tests/test_ssh_client.py` (`TestRuntimeReadOnlyGuard`).

### LAN-308: Add composite `(device_id, day)` indexes in SQLite v4 schema (`0d0bdea`, #333, 2027-01-01)

- **Changed** (`src/aion/cockpit/index.py`, `src/aion/cockpit/queries.py`): added `CREATE INDEX IF NOT EXISTS` for `idx_device_index_dev_day`, `idx_risk_facts_dev_day`, and `idx_port_transitions_dev_day` while keeping `SCHEMA_VERSION = "4"`, `DELETE` journal mode, and `?mode=ro` compatibility without adding `ANALYZE`; updated `load_port_transitions_range` docstring.
- **Tests**: expanded `tests/test_p8_sqlite_reliability.py` and updated `EXPLAIN QUERY PLAN` assertions in `tests/test_p8_intel_ports.py`.

### LAN-304: Guard standard parser fallbacks and parse Huawei alarms row-first (`004fb9d`, #332, 2027-01-01)

- **Fixed** (`src/aion/parsers/huawei_standard.py`, `src/aion/parsers/h3c_standard.py`, `src/aion/parsers/dptech_standard.py`): ignored CLI-rejected primary outputs across all seven fallback sites (Huawei temperature/NTP, H3C IRF/power/NTP, DPtech power/fan) while preserving `cli_reject_in_raw` diagnostics, and parsed structured Huawei alarm rows before checking standalone `NO alarm` notices; left `cli_reject.py` and `collect.py` untouched.
- **Tests**: added fallback and row-first alarm regressions in `tests/test_huawei_standard.py`, `tests/test_h3c_standard.py`, and `tests/test_dptech_standard.py`.

### LAN-306: Align standalone web service headers with nginx CSP (`bacc6d2`, #330, 2027-01-01)

- **Changed** (`src/aion/security_headers.py`, `src/aion/cockpit/api.py`, `src/aion/auth/service.py`, `src/aion/demo/gate.py`): added immutable `SECURITY_HEADERS` and `OFFLINE_CSP` matching both `aiom` nginx templates and emitted them across all standalone HTTP service responses while preserving `same_site`, `Turns`, `Cache-Control`, `Set-Cookie`, `Location`, and caller-supplied headers; left `deploy/` nginx templates untouched.
- **Tests**: updated `tests/test_cockpit_frontend.py` and added header/parity checks in `tests/test_lan215_auth_service.py`, `tests/test_demo_gate.py`, and `tests/test_lan218_web_stack.py`.

### LAN-301: Sync A-batch handoff docs and restore `etag.py` PEP 8 spacing (`41846f4`, #329, 2027-01-01)

- **Changed** (`CHANGELOG.md`, `PROGRESS.md`, `docs/archive/progress-phase7.md`, `docs/archive/progress-phase8.md`): recorded merged Stitch Loop A-batch and pilot tickets `LAN-293`–`LAN-300` (PR #321–#328) and archived oldest `PROGRESS.md` §2 rows (`LAN-268`/`LAN-269` to Phase 7 archive, `LAN-274`/`LAN-275`/`LAN-276`/`LAN-277`/`LAN-289`/`LAN-290`/`LAN-291` to Phase 8 archive) to stay at ~20 rows and ≤ 150 lines.
- **Changed** (`src/aion/cockpit/etag.py`): restored the two PEP 8 blank lines above `def _strip_weak` dropped in PR #323 (`LAN-299`).
- **Boundary**: documentation and blank-line formatting only; zero runtime, API, risk, or production changes.

### LAN-299: Coalesce cockpit `Turns` across users and bypass queue for `304` (`29dcedb`, #323, 2027-01-01)

- **Changed** (`src/aion/cockpit/api.py`, `src/aion/cockpit/etag.py`): keyed `Turns` strictly by `self.path` so concurrent viewers share user-agnostic assembly, bypassed `Turns` queue for matching `304 Not Modified`, replaced `_ETAG_TOKEN_RE` with a linear scanner, and preserved per-user weak ETag scoping, `Cache-Control: private, no-store`, `Vary`, `/api/pipeline` non-caching, and `aionweb` `raw/` `PermissionError` resilience.
- **Tests**: added HTTP regression tests in `tests/test_lan262_turns.py` and `tests/test_lan288_etag_quality.py`.

### LAN-298: Harden backup restore cleanup, POSIX symlink guard, and RO index inspect (`cec06ad`, #328, 2027-01-01)

- **Fixed** (`src/aion/backup/platform_state.py`, `scripts/backup_platform_state.py`, `src/aion/cockpit/index.py`): caught `(BackupError, OSError)` around `restrict_private(dest)` so `wipe_tree(dest)` always runs, switched POSIX `restrict_private` to `path.lstat()` rejecting symlinks, prevented `rotate_key` overwrite races and wiped newly created passphrase files on failure, and opened `_inspect_existing_index` with `?mode=ro`.
- **Tests**: added regression tests in `tests/test_lan277_platform_backup.py` and `tests/test_p8_sqlite_reliability.py`.

### LAN-297: Cover inline probe commands and control chars in read-only guard (`7eaac43`, #327, 2027-01-01)

- **Changed** (`scripts/probe_huawei_standard.py`, `scripts/probe_h3c_standard.py`, `src/aion/assist/check.py`, `tests/test_readonly_commands.py`): moved inline `logbuffer starttime` probes into `PROBES` `extras`, added an AST guard covering all `scripts/probe_*.py`, and rejected `?` plus ASCII control chars (`< 0x20`, `0x7F`) in both `readonly_violation` and `command_violation`.
- **Tests**: expanded `tests/test_readonly_commands.py` and `tests/test_lan190_assist.py`.

### LAN-296: Enforce private/loopback IP allowlist in Q&A `local_host` (`0194357`, #324, 2027-01-01)

- **Fixed** (`src/aion/assist/qa/engine.py`): replaced the `is_global` denylist and hostname fallback with an explicit literal IP allowlist (IPv4/IPv6 loopback, RFC 1918 private IPv4, and IPv6 ULA) after unwrapping `ipv4_mapped`, rejecting DNS hostnames and public/special ranges with `AssistRefused("not_local", ...)`.
- **Tests**: expanded `tests/test_lan206_qa.py`.

### LAN-295: Skip interface separator lines early and scope Huawei `admin_down` match (`094d6e7`, #325, 2027-01-01)

- **Fixed** (`src/aion/parsers/huawei_basic.py`, `src/aion/parsers/h3c_basic.py`, `src/aion/parsers/dptech_basic.py`): skipped `is_separator_line(line)` at the top of the row loop so dividers are never counted as ports, and restricted Huawei `administratively` matching to status columns instead of full lines.
- **Tests**: added regression tests in `tests/test_huawei_basic_firewall.py`, `tests/test_h3c_basic.py`, and `tests/test_dptech_basic_switch.py`.

### LAN-294: Preserve CR pager erasure and resync state in SSH client (`045dc34`, #326, 2027-01-01)

- **Fixed** (`src/aion/ssh/client.py`): preserved bare `\r` in `_decode_incoming()`, added `CSI 2K`/`1K` erasure in `_Screen._apply()`, set `_resync_needed = True` with `partial=collected` on `max_more_pages` overflow or page-send failure, cleared `_resync_needed` only after resync succeeds, and aborted `_connect_once()` on fatal channel errors.
- **Tests**: added regression tests in `tests/test_lan132_pager.py` and `tests/test_ssh_client.py`.

### LAN-300: Enforce same-site checks on access-code gate POST handlers (`5a79de7`, #322, 2027-01-01)

- **Fixed** (`src/aion/demo/gate.py`, `src/aion/auth/service.py`): moved `same_site(headers)` into `gate.py` (re-exported in `auth/service.py`) and enforced it on `POST /_gate/login` and `POST /_gate/logout` before updating lockout state or emitting `Set-Cookie`, returning HTTP `400` on cross-site requests while keeping `404` for unknown paths.
- **Tests**: added HTTP CSRF/lockout regression tests in `tests/test_demo_gate.py`.

### LAN-293: Align recovery summary validation with skipped device counts (`c5e382d`, #321, 2027-01-01)

- **Fixed** (`src/aion/recovery/state.py`): rejected negative count fields, checked `succeeded + failed != attempted` and `len(devices) != attempted + skipped`, and validated `skipped_rows == skipped` so batches with skipped devices are no longer misclassified as `summary_counts`.
- **Tests**: added skipped-device, all-skipped, negative-count, and row-mismatch tests in `tests/test_lan130_recovery.py`.

### LAN-288 hotfix: Guard `raw/` `PermissionError` in `/api/quality` under `aionweb` (2026-12-31)

- **Fixed** (`src/aion/cockpit/deck.py`, `src/aion/cockpit/etag.py`): catch `OSError` / `PermissionError` when checking `raw/<day>` existence in `_quality_freshness()` (returning `raw_present: None` instead of crashing `GET /api/quality` under `aiom`'s ACL-isolated `aionweb` account) and in `etag.py` `dir_entries()`.
- **Changed** (`frontend/src/api/types.ts`, `frontend/src/next/lib/quality.ts`, `frontend/dist/`): type `QualityFreshness.raw_present` as `boolean | null` and render `"只读服务不读 raw/"` when `raw_present === null` and no `raw_expired` dimension is present (stays within `NotoSansSC-Interface.woff2`).
- **Tests**: added `PermissionError` regression tests in `tests/test_lan288_etag_quality.py` and `frontend/tests/lan288.test.mjs`; synced `PROGRESS.md`.

### LAN-288: Read-only API ETag, historical smart polling, and quality / auxiliary insights UI (2026-12-31)

- **Added** (`src/aion/cockpit/etag.py`, `src/aion/cockpit/api.py`, `src/aion/cockpit/deck.py`, `src/aion/cockpit/queries.py`): read-only `GET /api/quality?date=YYYY-MM-DD` (reads `reports/<day>/quality.json` with SQLite v4 `quality_day`/`quality_device` fallback and explicit `quality_missing` empty state); weak ETag (`W/"..."`) + `If-None-Match` (`304 Not Modified`) with multi-source dependency fingerprinting across read-only JSON endpoints (`/api/pipeline` excluded due to live clock dependency), auth-before-304 ordering, per-user ETag scoping, and `Cache-Control: private, no-store` + `Vary: Cookie, Authorization, X-Aion-User`.
- **Changed** (`frontend/src/lib/polling.ts`, `frontend/src/api/client.ts`, `frontend/src/next/state.tsx`): in-memory `ConditionalCache` sending `If-None-Match` on revalidation, preserving existing data and real `updatedAt` on `304`, coalescing concurrent same-URL fetches, guarding against stale rapid-switch overwrites, and pausing periodic background polling on clearly immutable historical dates.
- **Added** (`frontend/src/next/lib/quality.ts`, `insights.ts`, `parts/QualityPanel.tsx`, `parts/InsightsPanel.tsx`, `Collect.tsx`, `Device.tsx`, `risks/Unparsed.tsx`, `risks/Detail.tsx`, `styles/parts.css`): integrated LAN-282 7-dimension quality, data freshness, and device capability coverage matrix into Collect and Risks (`解析提示`), and LAN-283/284/285 health trends, risk recurrence/flapping, port transitions/error growth, and config-change temporal correlations (with explicit non-causality disclaimer and `insufficient_history`/`counter_unavailable`/`not_evaluated`/`raw_expired` empty states) into Device and Risks without altering P0–P3, Todo order, or the sole orange `--lamp`.
- **Boundary**: zero changes to SSH collection, `risk_engine.py`, SQLite v4 schema, third-party dependencies, production hosts/tasks, or branch protection; production 24h observation remains an independent owner-approved follow-up.
- **Tests**: added `tests/test_lan288_etag_quality.py`, `frontend/tests/lan288.test.mjs`, and nginx/browser cases in `tests/test_lan218_web_stack.py` & `tests/test_lan260_browsers.py`; verified `pytest`, `pyright`, `lint_markdown.py`, `npm test`, `npm run build`, demo leak scan, and Playwright Chromium.

### LAN-287: Connect the cockpit troubleshooting loop (2026-12-31)

- **Added** (`frontend/src/next/`): a device problem opens the existing risk page; that page links to history and hardware with the same device id; history keeps `?device=` and links to that device; the device page copies the id; the backup link uses `diff=<id>@<date>`.
- **Added**: history charts take arrows, Home, End and Enter; the night list takes j/k and does not navigate by itself. Shortcuts do nothing in an input, textarea, or contenteditable, in a dialog or popup, with Ctrl/Alt/Meta, or during IME composition.
- **Changed** (`Shell.tsx`): from 1024px the side navigation shows the page name and can collapse; below that, down to the phone bar, an explicit control shows the names. A legend and shortcut sheet sits in the shell, not a new page.
- **Boundary**: no API, schema, collection, risk grades, Todo order, orange-light meaning, hold rules, permissions, production, dependency, or branch-protection change. `browsers` stays optional.
- **Tests**: `npm test` twice and `npm run build`; Playwright new cases twice, plus the existing ultrawide and overview-matrix keyboard checks.

### LAN-286: 4K, 21:9/32:9 layout and touch on the history matrix (2026-12-31)

- **Changed** (`frontend/src/next/styles/`): from 2200px the page column is the full stage, then grows at 40% of further viewport growth up to 3920px, so 2199/2200/2201 do not jump down. 3440×1440, 3840×1600, 5120×2160, 5120×1440 and 16:9 3840×2160 stay wider than 1920 without a page zoom. Type and `--night-w` stay on the 1640px rule. Reading lines cap at 72ch. Overview night cells cap at 32px; from 3300px the matrix card stays about that wide. From 2200px the inspection-run card itself stays within 960px, so the bars are not stretched and the card has no empty side. History charts use the page column. 1440 and 1920 rules are unchanged. Dark colours are unchanged.
- **Changed** (`Matrix.tsx`, `lib/matrixTap.ts`): a keyboard user reaches one matrix cell with nothing selected; arrows move that cell; the first activation selects and shows device, date and status, and the same cell again opens the device page. On a 390px phone the night is chosen with a control at least 44px on both axes, not the small cells. A night with no sample says 没有数据, not 正常. The selected cell is a pressed button outside `aria-hidden`. A mouse click, the device-name button and the Axis slider keep their old behaviour.
- **Tests**: `frontend/tests/matrixTap.test.mjs` imports the shipped rule. `tests/test_lan260_browsers.py` keeps one suite: six base viewports for every page, the four ultrawide sizes on overview, device, risks and history (proportion, WCAG AA), plus keyboard entry, a 44px phone target that follows the chosen device, the 2199/2200/2201 column, and a run card that stays within 960px.
- **Boundary**: no backend, schema, collection, risk, production, dependency, or branch-protection change. LAN-287 and LAN-288 are not in this diff. Whether `browsers` should be a required check is discussed in the PR only.

### LAN-285: Config change domain tags & 3-day temporal risk correlations (converged scope, 2026-12-30)

- **Added** (`src/aion/analysis/backup_continuity.py`, `src/aion/analysis/config_diff.py`): extracted `probe_and_read_safe_backup_bytes()` / `read_safe_backup_bytes()` / `load_backup_pair_text()` (reused by `cockpit.backups.open_backup_file()`, failing closed on symlinks, `> 4 MiB`, unreadable, or binary NUL files) and indentation-aware `section_headers()` / `GLOBAL_SECTION` (re-exported by `assist.configs` to preserve `cockpit`/`intelligence` layering); added `classify_config_change_domains()`, `serialize_change_domains()`, `parse_change_domains()`, and `compute_day_config_change_domains()` over allowlisted `aaa`/`acl`/`interface`/`ntp`/`other`/`routing`/`snmp`/`stp`/`vlan` with `[]` (confirmed unchanged) vs `NULL` (incomparable/unreadable) semantics and zero-secret leakage.
- **Added** (`src/aion/intelligence/recurrence.py`, `src/aion/intelligence/__init__.py`): added `analyze_config_risk_correlations()` reusing `analyze_device_recurrence()` episodes and `aion.analysis.evaluation.disappearance_reason()` over fixed `T`..`T+3` calendar windows; links only confirmed new onsets whose `R - 1` day has confirmed absence, marks `relation_type = "temporal_overlap"` with explicit non-causality disclaimer, and preserves `window_complete` on matches.
- **Fixed** (`src/aion/intelligence/recurrence.py`): review fix requiring full `T - 1` through `T + 3` collection and section-evaluation evidence before emitting `no_temporal_overlap`; partial, uncollected, unevaluated, or still-open (`end < T + 3`) windows with no positive match now return `insufficient_history` (`observation_window_incomplete` / `incomplete_observation_window` / `no_evaluable_observation_window`) across SQLite v4, hybrid, and disk fallback.
- **Changed** (`src/aion/cockpit/index.py`, `src/aion/cockpit/deck.py`): populates `device_metrics.config_change_domains` idempotently across incremental, `--all-days`, corruption-recovery, and v3→v4 backfill rebuilds; extends `GET /api/device/<id>/trend` with `insights.config_correlations` and `insights.source.correlations` while keeping old fields compatible and maintaining SQLite v4 / hybrid / disk fallback parity (incl. `start_30 - 1` lookback and hybrid `prior_unread` tracking).
- **Docs & Tests**: updated `docs/intelligence-trends.md`, `PROGRESS.md` (recording `LAN-284` merged at `769e9bf` #315 with `PENDING_PRODUCTION_DATA_WINDOW`, marking `LAN-285` active), `docs/archive/progress-phase7.md`, and added `tests/test_p8_intel_config_correlations.py` (Huawei/H3C/DPtech domains, `[]`/`NULL`/symlink/binary guards, zero secret persistence, incremental vs `--all-days` parity, lag 0–3/4 & gap guards, full-window review regressions, SQLite/hybrid/disk parity, demo leak scan clean).
- **Boundary**: no new modules/HTTP routes/CLI/dependencies, no `SCHEMA_VERSION` or DDL change, no change to `risk_engine.py`, `analysis.json`, P0–P3/health/score/holds, `frontend/`, SSH commands, or production tasks; fault pre/during/post comparison and peer comparison are explicitly out of scope.

### LAN-284: Full port history, state transitions, flapping & credible per-port error tracking (2026-12-30)

- **Added** (`src/aion/intelligence/ports.py`, `src/aion/intelligence/__init__.py`): pure-stdlib port snapshot normalization (`aion.analysis.alarm_text.normalize_ifname()` + `aion.parsers._ports.is_physical_port()` on raw names before normalization, deduplicated), sparse cross-day transition diffing (`up_to_down`, `down_to_up`, `state_change`, `new_port`, `missing_port`, `error_growth`, `counter_reset`) with strict pre-LAN-242 truncated-history (`len(interfaces_sample) < total` / command `truncated`) intersection-only guards, and deterministic Auxiliary Insights (`newly_down_ports`, `flapping_ports` at `up_down_transitions_30d>=3`, `error_growing_ports`, `timeline`; `signal_strength` in `{"info", "attention"}` only).
- **Per-port error counter scope**: supports explicit structured `in_errors`/`out_errors` rows and verified Huawei 7-column `display interface brief` rows cross-checked against `error_in_sum`/`error_out_sum` (positive deltas only; `curr < prev` sets `counter_reset=1`, `delta=NULL`); H3C (`display interface brief` / `display brief interface`), DPtech (`show interface status` / `show ip interface brief`), and unverified/headerless layouts return `counter_unavailable` without distributing device sums or guessing free text (`< 2` valid basic days → `insufficient_data`).
- **Changed** (`src/aion/cockpit/index.py`, `src/aion/cockpit/queries.py`, `src/aion/cockpit/deck.py`): populates reserved SQLite v4 `port_transitions` across single-day incremental (resolving prior valid basic day across gaps), `--all-days`, corruption-recovery, and v3→v4 backfill rebuilds without altering `SCHEMA_VERSION = "4"` or table DDL; adds `load_port_transitions_range()` using `idx_port_transitions_dev_port_day`; integrates read-only `insights.ports` into `GET /api/device/<id>/trend` with full SQLite/hybrid/disk fallback parity and zero leak of raw `line`/descriptions/paths.
- **Docs & Tests**: added `docs/intelligence-ports.md` and `tests/test_p8_intel_ports.py` (25+ scenarios, demo leak scan, 90d × 25 multi-vendor benchmark: 0.60 s full rebuild, 0.03 s incremental, 0.13 ms SQLite port query, 1.75 ms trend API median, 0.39 MB `port_transitions` table `< 5 MB`); synced `PROGRESS.md` (closing `LAN-283` at `3db0b625` #314, marking `LAN-284` active).
- **Boundary & Production Gate**: zero change to SQLite schema/version, SSH commands, `risk_engine.py`, `analysis.json`, P0–P3/health/score/holds, `frontend/`, or dependencies; production replay remains `PENDING_PRODUCTION_DATA_WINDOW` until ≥ 7 days of live LAN-242 full port data accumulate with separate owner approval.

### LAN-283: SQLite v4 `device_metrics`/`risk_facts` population, health trends, and risk recurrence insights (2026-12-30)

- **Added** (`src/aion/intelligence/trends.py`, `src/aion/intelligence/recurrence.py`, `src/aion/intelligence/__init__.py`): pure-stdlib 30/90-day robust health trend engine (`median`, `MAD`, calendar-day Theil-Sen slope, Kendall's tau-a, Iglewicz-Hoaglin spike vs sustained-drift classification, `< 7` valid days → `insufficient_history`) over `cpu_percent`, `memory_percent`, `temp_max_c`, and `device_score`; deterministic `(device_id, code, port)` risk recurrence engine (`active_days`, `episodes_30d`, gap-bridging `streak_days`, `unverified_gap_days`, fixed conservative `is_flapping` rule `episodes_30d >= 3`) reusing `aion.analysis.evaluation` and `day_trends` semantics; Auxiliary Insights only (`insight_type` + `signal_strength` in `{"info", "attention"}`).
- **Changed** (`src/aion/cockpit/index.py`, `src/aion/cockpit/queries.py`): populates SQLite v4 `device_metrics` and `risk_facts` idempotently during single-day, `--all-days`, corruption-recovery, and v3→v4 backfill rebuilds in chronological order without altering `SCHEMA_VERSION = "4"` or table DDL (`config_change_domains` stays `NULL`, `port_transitions` stays empty); adds read-only indexed range query helpers.
- **Changed** (`src/aion/cockpit/deck.py`): optimizes `GET /api/device/<id>/trend` (`assemble_device_trend`) with SQLite v4 range queries (~3 ms median) and additive read-only `insights` payload while keeping `device_id`/`end`/`points` fully compatible and preserving disk fallback when SQLite v4 is absent, v3, corrupt, or partially unindexed.
- **Docs & Tests**: added `docs/intelligence-trends.md` and `tests/test_p8_intel_trends_recurrence.py` (15+ functional scenarios, demo zero-leak verification, and reproducible 90d × 25 devices benchmark: 0.59 s full rebuild, 0.03 s incremental, 3.0 ms median query); updated `tests/test_lan282_quality_sqlite_v4.py` reserved-table check (keeping `port_transitions` empty), `PROGRESS.md` (closing M8.1 / LAN-282 and marking M8.2 / LAN-283 active), and `docs/archive/progress-phase7.md`.
- **Boundary**: zero change to SQLite schema/version, `risk_engine.py`, `analysis.json`, P0–P3/health/score/hold semantics, SSH commands, `frontend/`, or third-party dependencies.

### LAN-282: 7-dimension parse quality evaluator and one-time SQLite v3→v4 migration (2026-12-30)

- **Added** (`src/aion/quality/`, `src/aion/paths.py`): deterministic offline 7-dimension quality evaluator (`collection_success`, `command_success`, `output_completeness`, `parse_success`, `field_coverage`, `unknown_content`, `capability_coverage`) reusing LAN-280 `meta_<profile>.json`/`identity.json.field_sources` and LAN-281 `SectionDiag`, strictly separating `basic`/`standard`, pooling `(profile, vendor, model, software_version)` groups without guessing, degrading expired raw to `raw_expired`/`not_evaluated` and legacy pre-LAN-281 days to `diagnostics_missing`, and rejecting `parse_failed` default zeros and `inventory` fallbacks from coverage.
- **Changed** (`src/aion/report/cli.py`, `src/aion/demo/sanitize.py`): generates atomic `reports/<day>/quality.json` sidecar inside `generate_daily_report()` with error isolation so sidecar failures never block formal reports; extends demo sanitizer with controlled-enum allowlists for `quality.json` passing `scan_for_leaks()`.
- **Changed** (`src/aion/cockpit/index.py`, `src/aion/cockpit/cli.py`): sole Phase 8 SQLite `SCHEMA_VERSION` `"3" -> "4"` upgrade declaring `quality_day`, `quality_device`, and minimal reserved tables (`device_metrics`, `risk_facts`, `port_transitions`, left empty in LAN-282); reuses LAN-275 temp-DB + verify + WAL settle + atomic replace with historical quality backfill via existing `--all-days` / rebuild path and read-only DB isolation.
- **Docs & Tests**: added `docs/quality-assessment.md` and `tests/test_lan282_quality_sqlite_v4.py` (all 7 dims, edge cases, v3→v4 migration, 4-stage fault injection, demo leak scan, 22-device benchmark median ~9.1 ms); updated `docs/conventions.md`, `PROGRESS.md`, and 6 schema-version assertions in existing cockpit tests.
- **Boundary**: zero change to `risk_engine.py`, `analysis.json`, P0–P3/health semantics, SSH commands, existing `day_index`/`device_index` columns, or third-party dependencies; no new CLIs or production DB changes.

### LAN-281: SectionDiag protocol and three-vendor basic/standard parser diagnostics (2026-12-30)

- **Added** (`src/aion/parsers/diagnostics.py`, `src/aion/parsers/_common.py`, `src/aion/paths.py`): stdlib-only `SectionDiag` contract (11 fields, 5 allowed statuses, hard list caps, controlled allowlists for `unknown_tokens` and `notes`, snake_case check on `fallback_fields`), `reconcile_section_diagnostics()` against LAN-280 `meta_<profile>.json`, and `parse_diagnostics_file()`.
- **Changed** (`src/aion/parsers/{huawei,h3c,dptech}_{basic,standard}.py`, `src/aion/parsers/__init__.py`, `src/aion/vendors/*.py`, `src/aion/collect.py`): wired optional keyword-only `diagnostics: list[SectionDiag] | None = None` through all 6 parsers and plugins; writes atomic sidecar `data/<day>/<id>/parse_diagnostics_<profile>.json` with I/O isolation so sidecar write failures never affect business outputs.
- **Changed** (`src/aion/demo/sanitize.py`): preserves only allowlisted `SectionDiag` `notes`, `unknown_tokens`, and safe `fallback_fields` while dropping any non-controlled entries and continuing to drop `notes` on inventory and all other objects.
- **Docs & Tests**: added `docs/parse-diagnostics.md` and `tests/test_lan281_section_diagnostics.py`; updated `docs/profiles.md`, `docs/conventions.md`, `tests/test_demo_sanitize.py`, `PROGRESS.md`.
- **Boundary**: zero change to SSH commands, command tables, returned business dicts, `standard_parse_baseline.json`, `risk_engine.py`, SQLite `SCHEMA_VERSION`, or dependencies; import boundaries and readonly guards untouched.

### LAN-280: Collect metadata enrichment, unified CLI reject & stage attribution (2026-12-30)

- **Added** (`src/aion/collect.py`, `src/aion/ssh/client.py`, `src/aion/vendors/`, `src/aion/parsers/*_standard.py`): backward-compatible `meta_<profile>.json` / `meta.json` fields: top-level `stage_error_kind` (`ssh` / `parse` / `io` / `null`), and per-command `section`, `sections` (reusing `CollectCommand.section` and parser `inputs` without picking one section for multi-section commands like DPtech `environment`), `rejected`, `reject_status` (`confirmed_unsupported` vs `rejected_unconfirmed`), `truncated` (from actual cap / `max_more_pages`, never guessed by length), monotonic `duration_ms`, and `raw_lines` (integer count only).
- **Added** (`src/aion/collect.py`): `identity.json` `field_sources` (`device` / `inventory` / `missing` for `hostname`, `model`, `software_version`) without changing existing values/precedence or adding `software_version` inventory fallback; `_recorded_software_version()` rejects non-`device` `field_sources.software_version` while staying compatible with legacy `identity.json`.
- **Changed** (`src/aion/cli_reject.py`, `src/aion/parsers/h3c_basic.py`, `dptech_basic.py`, `huawei_standard.py`, `scripts/probe_*.py`): unified English/Chinese CLI reject detection with line-anchored & max-line false-positive guards, removed duplicated private `_looks_like_cli_error()` / probe regex copies, and kept `paging_disable_rejected()` separate and unchanged.
- **Fixed** (`src/aion/demo/sanitize.py`): skipped `field_sources` in identifier learning and host-key rewriting so provenance tokens (`device` / `inventory` / `missing`) are preserved without being pseudonymized as hostnames.
- **Docs & Tests**: updated `docs/profiles.md`, `docs/conventions.md`, `PROGRESS.md`; added `tests/test_lan280_collect_meta_cli_reject.py` and extended `tests/test_demo_sanitize.py`.
- **Boundary**: no new SSH commands, no changes to basic command tables, parser business values, P0–P3 risk rules, host-key checks, or production/historical data; no new dependencies.
- **Verified**: `pytest tests` (2047 passed, 64 skipped on macOS POSIX, 913 subtests passed), `pyright src scripts tests` (0 errors), `scripts/lint_markdown.py` (38 files), plus `test_readonly_commands.py`, `test_import_boundaries.py`, and `test_demo_sanitize.py`.

### LAN-279: Unify risk recovery and `unconfirmed` semantics across analysis, reports, cockpit, and AI (2026-12-29)

- **Added** (`src/aion/analysis/evaluation.py`): single source of truth for whole-device collection completeness (both `basic_status == "ok"` and `standard_status == "ok"` explicitly required, including on legacy reports and `collect_fail` recovery; missing/`None`/non-`ok` status maps to `not_collected`) and per-risk section evaluation (`disappearance_reason()` returning `None`, `not_collected`, or `not_evaluated`). Sets `alarm_other` to depend only on `alarms`, preserves dual-source (`alarms` + `logs`) baseline exemption for other `alarm_*` codes (never exempting when all sources are missing), and guards against `env_power_fault` dedup suppression by `alarm_power_fault` as well as port-level partial disappearances when evaluation failed.
- **Changed** (`src/aion/analysis/load_day.py`, `risk_engine.py`, `day_trends.py`, `risk_age.py`): added structured `section` keys to section-level `parse_warnings` (keeping legacy Chinese-prefix fallback and unchanged warning trigger scope for missing `environment.json`); moved `parse_warnings` population into `analyze_day()` ahead of `apply_day_trends()`; added `trend.unconfirmed` and `trend.counts.unconfirmed` with `reason` / `reason_label` (`not_collected` / `not_evaluated`), keeping `trend.resolved` strictly for confirmed disappearances.
- **Changed** (`src/aion/report/templates/daily_report.html`, `styles.css`, `renderer.py`, `cli.py`): kept 「今日消失」 for `resolved` and rendered `unconfirmed` badges (`未确认 · 未采集/未评估`) and counts in HTML and debug Markdown while remaining compatible with legacy `analysis.json`.
- **Changed** (`src/aion/cockpit/risk_nights.py`, `deck.py`, `src/aion/assist/briefing.py`, `qa/device_source.py`): delegated `RiskReports` to `aion.analysis.evaluation`; added `RiskReports.normalize_trend()` at the read boundary for `/api/fleet`, `/api/device/<id>`, `/api/timeline`, and AI briefing/Q&A so historical reports lacking `trend.unconfirmed` are normalized on read without modifying files on disk; bumped `briefing` to `briefing-v4` with explicit prompt instructions and `UseCase.annotate` contract enforcement so user-visible briefings always report non-held `unconfirmed` counts as not recovered without leaking held risks or altering the JSON schema.
- **Changed** (`frontend/src/` + rebuilt `frontend/dist/`): removed duplicated frontend recovery logic (`lookedAt()`, `NOT_COLLECTED` status split in `changes.ts`, P3 `lost()` in `risks.ts`), surfaced `未确认 N 项` in the overview headline (`overview.ts`, `Todo.tsx`), and prevented unconfirmed ports from appearing as recovered in port replacement hints.
- **Boundary**: zero change to P0–P3 severity, thresholds, deductions, fleet health rate, device commands, collection, or production/historical data; preserves one-way `cockpit -> analysis` import boundaries.
- **Verified**: `pytest tests` (2021 passed, 64 skipped on macOS POSIX), `pyright src scripts tests` (0 errors), `scripts/lint_markdown.py` (38 files), and frontend `npm test` (293 passed) + `npm run build` with matching committed `frontend/dist/`.

### LAN-278: `tests/fixtures/` privacy governance, H3C basic fixtures, and permanent scan gate (2026-12-29)

- **Audited** (`tests/fixtures/`, 131 existing files): RFC 1918 & non-RFC 5737 IPv4, IPv6, delimited & bare 12-hex MACs, ESNs/serials, usernames/SSH keys, hostnames/org hints, local paths, emails, and phone numbers.
- **Sanitized** (26 files incl. 4 regenerated `standard_parse_baseline.json`; 403 raw replacements, zero original values logged): 112 IPv4 addresses (RFC 1918 + CGNAT/internal/HA-pair → RFC 5737), 16 MACs (delimited Huawei + bare 12-hex DPtech → locally administered unicast `02...`), 2 hardware ESNs → zero-padded placeholders, 20 account & 5 SSH key references → `operator`/`readonly*`, 245 physical-floor hostname occurrences → `SITE-A-<role>-<model>-<id>`, and 3 education-ISP tags → `ISP-4`. Kept VLAN-description collision formatting intact for `test_lan242_all_ports.py`.
- **Added** (`tests/fixtures/h3c_s10506/`, `tests/fixtures/h3c_s5120ei/`, `tests/test_h3c_basic.py`): 11 synthetic H3C Basic fixture files (5 CMW7 + 6 CMW5) covering Comware 7 multi-slot chassis (`display interface brief`, route-mode `RAGG1`) and Comware 5 single-box switch (`display brief interface` fallback), wired into `test_h3c_basic.py` and `test_lan173_regression.py`.
- **Added** (`tests/test_lan184_host_config.py`): permanent `TestFixturePrivacy` gate covering every file under `tests/fixtures/` (no broad exclusions) with a 33-entry per-(file, category, value) allowlist for NTP local-clock driver `127.127.1.0` (2 files) and approved synthetic placeholders (`operator`, `readonly*`, `admin`, `oldops`, `ops`, `tmp`, `nms-user`), verified active via leave-one-out self-check.
- **Boundary**: zero edits under `src/`, no parser logic/output-semantic changes, no SQLite/`SCHEMA_VERSION` change, no Git history rewrite, no device/production access.

### LAN-292: Win32 `SetNamedSecurityInfoW` private DACL & cloud-demo sync log (2026-12-29)

- **Changed** (`src/aion/backup/platform_state.py`): replaced the 3× `icacls.exe` subprocess calls in Windows `restrict_private()` with `_windows_set_private_dacl()` (`ConvertStringSecurityDescriptorToSecurityDescriptorW` + `GetSecurityDescriptorDacl` + `SetNamedSecurityInfoW` with `DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION`). Grants full access only to `SYSTEM`, `Administrators`, and the current user SID, keeps the `acl_allows_other_users()` post-check, removes unused `_icacls()`, and cuts real `aiom` unpack time (~33k files) from ~39 min to ~50 s.
- **Docs**: recorded `LAN-274` `cloud-demo` sync (`20261229-163224`, `f6f633a`) in `docs/ops-cloud-demo.md` and `PROGRESS.md`; filled `LAN-291` commit/PR (`f6f633a`, `#307`).
- **Boundary**: zero change to archive format, KDF, collection scope, or ACL strength.

### LAN-291: Post-PR #306 EGM audit hardening (2026-12-29)

- **Fixed** (`src/aion/backup/platform_state.py`, `scripts/backup_platform_state.py`, `scripts/run_platform_backup.ps1`): `--bind known_hosts=...` now overrides `ssh.known_hosts: ~/.ssh/known_hosts`; `data/cockpit.sqlite`, `*.lock`, and `.cockpit.sqlite.*.tmp` are excluded from archives with O(1) path dedup; Tier-2 dir containing a regular file reports `not-a-directory`; UTF-8 BOM decoded via `utf-8-sig`; non-mapping `paths` fails closed; Tier-2 JSON/YAML syntax warnings are recorded in `notes` without blocking Tier-1 backups, and `verify_unpacked()` validates `tier` is strictly `1` or `2`.
- **Fixed** (same module): ciphertext length checked before `scrypt`, `max_bytes` enforced on archive read, POSIX `lstat`/`geteuid` and Windows owner SID verified in ACL checks, `_windows_user_sid` cached and `_mkdir_private` tracks secured dirs, `os.replace` retries on transient Windows locks while restoring removed empty `dest`, `_check_sqlite_member` opens read-only, `prompt_passphrase` strips one trailing newline, CLI validates `--key-id` before prompting/creating passphrase files, and `run_platform_backup.ps1` uses `Continue` + `-X utf8` around Python.
- **Fixed** (`deploy/aiom/setup_aion_web.ps1`): `-Scope full` stores rollback backups under admin-only `$setup\backups\web-*`, runs TLS issuance/renewal before `Install-NginxConfig` (`nginx -t`) and sets `$script:Swapped = $true` after TLS/CA copies so later failures trigger rollback, and probes both `https://127.0.0.1/_gate/` and `http://127.0.0.1:8766/api/days` (keeps unindented `icacls $auth` line required by `test_lan218_web_stack.py`).
- **Fixed** (`src/aion/cockpit/index.py`, `src/aion/recovery/state.py`): `_ensure_schema()` rejects newer schema versions instead of downgrading; `_query_day_index_wal_copy()` skips `-shm`; `_read_day_index()` retries unstable fingerprints and returns `index_unreadable` instead of torn rows.
- **Docs**: synchronized `docs/ops-platform-backup.md`, `PROGRESS.md`, `AGENTS.md`, `docs/conventions.md`, `PROJECT.md`, `README.md`, `README.zh-CN.md`, `DESIGN.md`, `PRODUCT.md`, and `docs/designs/yexun-brand.md`.

### LAN-277: Encrypted platform-state backup and restore (2026-12-28)

- **Added** (`src/aion/backup/platform_state.py`, `scripts/backup_platform_state.py`): AES-256-GCM archives via `cryptography` `AESGCM`. New archives are format v2 with `hashlib.scrypt` N=2^17, r=8, p=1 and a 256 MiB maxmem margin. v1 still decrypts at N=2^15, r=8, p=1. Unknown versions are rejected before scrypt. Header bytes are the AEAD associated data. `auth.db` is copied with `sqlite3.Connection.backup()`. The root is explicit; there is no default production path.
- **Added**: public-key inventory SSH keys and the configured `known_hosts` path are tier-1. `data/`, `reports/`, and `backups/` come from the resolved data root. Interactive passphrase entry fails closed off a TTY. Plaintext is capped at 512 MiB. A failed keyring replace rolls back the previous file.
- **Added** (`scripts/run_platform_backup.ps1`, `docs/ops-platform-backup.md`): the wrapper forwards explicit arguments and does not register a task. The runbook covers restore on another machine and another Windows user, Copy A and Copy B, separate key custody, and the lost-key boundary.
- **Changed** (`requirements.txt`): pin `cryptography>=51.0.1,<52` after the LAN-205 checks (Apache-2.0 OR BSD-3-Clause, PyPI release 2026-12-03, OSV clean for 51.0.1, Windows cp311 wheel plus `cffi` and `pycparser`).
- **Boundary**: no production read, backup, restore, permission change, or config change. DPAPI is not enabled. Passphrases stay out of Git, scripts, and command lines.
- **Fixed**: SQLite `-wal`, `-shm`, and `-journal` symlinks and Windows reparse points are refused before the database is opened, on the direct backup path and the staged copy. The 512 MiB cap is applied before the next member is read and again after decrypt, so verify and restore reject an oversized archive. `--bind settings=<file>` supplies the same data root used to keep the archive, passphrase file, and keyring outside that root.
- **Verified**: synthetic round trip (two SSH keys, separate data root, both recovery copies), KDF whitelist, keyring rollback, and read-only SQLite snapshot. Tests do not execute `run_*.ps1`.

### LAN-276: Web upgrade pre-check, gzip, and download-audit reconciliation (2026-12-28)

- **Changed** (`deploy/aiom/setup_aion_web.ps1`): `$ErrorActionPreference` is `Stop`. A native command is `Continue` only for that call, then `$LASTEXITCODE` is checked and `Stop` returns. `nginx -t` (step `nginx-test`) runs on `nginx.next.conf` before the live file changes. Replaced files go to a timestamped `conf\backup-...` first. The service is reloaded (step `restart`) and a health probe (step `health-probe`) runs after.
- **Changed** (same script): the four `AION-web-*` tasks share one password and one register/start path. If registration, start, reload, or the probe fails, the previous files are restored and every task is registered and started again with that current password. `rollback succeeded` requires the file restore, all four tasks, and a passing probe. Otherwise each failed task and its reason is listed and the script exits 2 (`rollback failed`). The account password is not changed back.
- **Changed** (`deploy/aiom/nginx-aion-aiom.conf`, `nginx-aion-aiom-accounts.conf`): the same built-in gzip policy for CSS, JavaScript, JSON, SVG, and XML. `/export/` copies `X-Aion-User` from the sign-in subrequest. A browser-supplied name is not used.
- **Changed** (`src/aion/cockpit/api.py`): each `/export/` response writes one `download-audit` line. 「已传输」 is the number of bytes written onto the response body, not the file size and not a TCP acknowledgement. Status is `complete`, `missing`, `interrupted`, or `failed`.
- **Boundary**: rollback does not undo `aionweb`, certificates, the firewall rule, or the task password. Tasks are not left registered with the previous password. `export` and `export_denied` rows are unchanged. No production nginx edit and no new dependency. Stdlib response writes do not report TCP-acked bytes.

### LAN-290: Raise `log_triage` retry `temperature` after `max_tokens` cutoffs (2026-12-28)

- **Changed** (`src/aion/assist/run.py`, `src/aion/assist/queue.py`, `src/aion/assist/logs.py`): added optional `UseCase.cutoff_retry_temperatures` (default `()`) and `retry_temperature()` (capped at `0.8`, never lowering below base). `logs-v3` opts into `(0.5, 0.7)` so retries strictly after `transport: answer cut off at max_tokens` break deterministic thinking loops (`2026-12-28` looped twice at `temperature=0.2`). Non-cutoff retries keep `0.2`, `provenance.temperature` records overrides, and `ANSWER_TOKENS` stays `24000` (since `12-26`/`12-27` passed at ~10k–14.7k tokens).
- **Docs & Tests**: updated `docs/assist.md`, `tests/test_lan191_assist_queue.py`, and `tests/test_lan193_logs.py`.
- **Boundary**: `briefing-v3`, `fault-guide-v2`, `config/`, `deploy/`, guardrails, `PROMPT_VERSION`, and `input_hash` unchanged; no new dependency.

### LAN-289: Raise briefing `max_tokens` to 24000 and add live AI queue progress (2026-12-28)

- **Fixed** (`src/aion/assist/briefing.py`, `briefing-v3`): raised `max_tokens` from `6000` to `24000` (matching `logs-v3`, fits 32K context) and added a concise-thinking hint after production `2026-12-26..28` briefing runs all hit `answer cut off at max_tokens`.
- **Added** (`src/aion/assist/runstate.py`, `src/aion/assist/queue.py`, `src/aion/assist/cli.py`): optional `progress` (`processed` / `total` / `done` / `failed` / `retried`) persisted atomically to `assist/run-state.json` on queue start and after each item; validated on read, cleared on finish/interrupt, and backward-compatible with older files lacking `progress`. `GET /api/auth/assist-run` exposes it automatically (admin only).
- **Added** (`frontend/src/lib/assistRun.ts`, `frontend/src/next/lib/ai.ts`, `frontend/src/next/lib/collect.ts`, `frontend/src/next/pages/overview/AiBox.tsx`, `frontend/src/next/styles/overview.css`): monochrome theme-matched `3px` progress track with `tabular-nums` counts (`完成 / 重试 / 失败`, `x / y`) and `role="progressbar"`, honoring `prefers-reduced-motion`; collection stage also appends `已处理 x / y`.
- **Docs & Tests**: updated `docs/assist.md`, `docs/cockpit-content.md`, `tests/test_lan254_briefing_order.py`, `tests/test_lan237_assist_run.py`, `tests/test_lan191_assist_queue.py`, `frontend/tests/assistRun.test.mjs`, `frontend/tests/nextAi.test.mjs`, `frontend/tests/nextRecords.test.mjs`.
- **Boundary**: `fault_guide.py`, `logs.py`, `config/`, `deploy/`, risk rules, and collection untouched; no new endpoint, permission, or dependency.

### LAN-275: Harden SQLite v3 index reliability, WAL settle, recovery checks, cleanup sync, and auth concurrency (2026-12-27)

- **Changed** (`src/aion/cockpit/index.py`, `src/aion/cockpit/cli.py`): `rebuild_index()` now inspects the live DB without deleting it, builds/backups into a unique temp DB, verifies `SCHEMA_VERSION == "3"`, settles via `_settle_journal_for_readers()` (`wal_checkpoint(TRUNCATE)` + `journal_mode=DELETE` + `integrity_check` with bounded retries, raising `IndexSettleError` instead of swallowing `OperationalError`), and atomically replaces the target with `PermissionError` retry. Confirmed corruption (including 0-byte or table-less files) triggers full-history recovery (`--all-days` equivalent) with `recovered_all_days=True` and a stderr warning. Failures leave the existing DB intact and clean up temp files.
- **Changed** (`src/aion/cockpit/index.py`): added `_meta_profile_data()` fallback in `rebuild_day()` when `summary_<profile>.json` is absent (mirroring `aion.analysis.load_day`, keeping `eligible=None` for interrupted batches) and `prune_index_days()` for safe temp-DB ghost-row pruning (`data_present=0` when only `reports/` remains). `collected_rows()` stays summary-only.
- **Changed** (`src/aion/recovery/state.py`): `_read_day_index()` queries DELETE-mode indexes directly via `?mode=ro` with a thread-safe `(mtime_ns, size, ino, header, wal_fp)` cache (zero `shutil.copy2` calls; WAL-mode fallback copy only on cache miss; errors never cached). `_classify_registration()` checks `exit != 0`, `rebuilt_at < log.starts[-1]`, 0-byte `registration.xlsx`, and distinguishes `registration_partial` from `registration_not_current`.
- **Changed** (`src/aion/cleanup.py`): `run_cleanup()` prunes expired ghost rows from `cockpit.sqlite` (exiting 1 on failure without touching the live DB), removes expired `assist/` dated dirs/records/final queue items, and removes >24 h orphan `*.tmp` (`-wal`/`-shm`/`-journal`) files while skipping in-use files (`PermissionError`) and never touching `temp/recovery/`, live DBs, or lock files.
- **Changed** (`src/aion/auth/store.py`, `src/aion/auth/cli.py`): enabled WAL mode (after schema check) with `synchronous=NORMAL`, explicit `busy_timeout=10000`, bounded `BEGIN IMMEDIATE` / `seen_at` busy retries, `WHERE seen_at <= ?` guard on `sessions.seen_at` updates, guarded `ROLLBACK`, and `-wal`/`-shm` cleanup on failed `init-admin`.
- **Added** (`src/aion/cockpit/lock.py`, `src/aion/cockpit/index.py`, `src/aion/cleanup.py`): unified cross-process and cross-thread write mutex (`index_write_lock`, 30 s bounded timeout, stable 0-byte `.<db>.lock` sidecar keyed by canonical DB path; in-process `threading.Lock` + `fcntl.flock` on POSIX / `msvcrt.locking` on Windows) covering the full inspect → backup → modify → verify → settle → replace lifecycle of `rebuild_index()`, `prune_index_days()`, and non-dry-run `run_cleanup()` (directory deletion + index sync). Internal unlocked helpers enforce lock ownership (`assert_index_lock_held`), avoiding re-entry deadlock when `prune_index_days()` recovers a corrupt DB via `_rebuild_index_unlocked()`.
- **Added** (`tests/test_p8_sqlite_reliability.py`, `tests/test_p8_sqlite_write_locking.py`): 27 tests (18 reliability + 9 concurrency/mutex) covering corruption full-history recovery, mid-rebuild failure preservation, concurrent readers vs atomic replace (incl. Windows handle lock), WAL checkpoint/DELETE settle failures, interrupted batch `meta` fallback and registration state consistency, cleanup index/assist/orphan-tmp sync, no-copy cache invalidation, 16-thread `auth.db` concurrency, thread/multiprocess write serialization (`rebuild` + `prune` + `run_cleanup`), timeout safety, `os._exit` crash lock release, and strict v3 schema assertions.
- **Boundary**: `cockpit.sqlite` stays `SCHEMA_VERSION = "3"` with unchanged tables/columns; `auth.db` stays `SCHEMA_VERSION = 1`. No changes to `risk_engine.py`, `deploy/`, `scripts/run_*.ps1`, or production configs; no SSH or live `aiom` access.
- **Verified**: `pytest tests` (1922 passed, 44 skipped on macOS POSIX), `pyright src scripts tests` (0 errors), `scripts/lint_markdown.py` (37 files). Windows CI validation tracked on PR #302.

### LAN-269: Audit README, architecture diagrams, templates, privacy hygiene, and Linear metadata (2026-12-26)

- **Changed** (`README.md`, `README.zh-CN.md`): removed deleted `Noto Serif SC` font entry from License; updated test counts and CI coverage (~1,900 pytest tests, ~290 frontend tests, `web-stack`, 4-browser `browsers`); described redesigned dark-first cockpit features (full-port chassis panel, 30-night per-risk timeline, 3D/static architecture fallback, turn-queued API, optional local AI commentary); added `DESIGN.md` and `docs/cockpit-guide.md` to documentation table.
- **Changed** (`docs/images/architecture.svg`, `docs/images/architecture.zh-CN.svg`): updated edge auth label to personal accounts, replaced `/wall` with Q&A, added optional local AI pill (`13:00 / Q&A`).
- **Fixed** (`.github/ISSUE_TEMPLATE/feature_request.yml`): changed non-existent `enhancement` label to `Feature`.
- **Changed** (privacy hygiene): replaced a real SSH login username with `ops_user` in Huawei S12700E logbuffer fixture and baseline JSON; replaced co-hosted service name in `tests/test_publish_demo.py` and `CHANGELOG.md`; removed local absolute user paths from `docs/designs/`; removed cloud-host patch count, co-hosted service name, and deleted branch note from `PROGRESS.md`.
- **Changed** (`docs/conventions.md`, `PROGRESS.md`): aligned Linear project name to `Yexun`, documented no-agent `Co-Authored-By` commit policy, recorded `LAN-268` commit/PR, and marked `LAN-75` cancelled.
- **Boundary**: docs, SVGs, issue template, test placeholders, and single fixture username only; no git history rewrite, no `v0.7.0` tag yet, no RFC 1918/MAC fixture edits, no runtime or frontend build changes.

### LAN-268: Fix cockpit review consistency issues (2026-12-26)

- **Fixed (D1, D2, D6)** (`panel.ts`, `chassis.ts`, `device.ts`, `Stage.tsx`, `Sections.tsx`, `Problems.tsx`, `useFront.ts`, `Detail.tsx`): `portCounts()` now includes management ports to match `panel`, `portsInUse`, `portsSummary`, and backend `physical_total`/`physical_up` (legend says `其中管理口 …`); full interface drawers gain an `全部（含逻辑口） / 仅物理口` scope toggle defaulting to all rows; truncated samples show `仅存 kept/total 行` (dropping hardcoded `前 N 个`), label the status filter `已存 kept/total`, and report missing interface names referenced by risks (skipping non-interface hardware labels).
- **Fixed (D4)** (`device.ts`, `Problems.tsx`): added `unparsedView()` so the device page keeps the overview's total `parse_warnings` count and explicitly notes entries shown under `告警与日志`.
- **Fixed (D5, D3, O1, §7)** (`Sections.tsx`, `docs/cockpit-guide.md`, `dates.ts`, `state.tsx`, `History.tsx`, `Shell.tsx`): `查看解析提示` links to `/deck/risks/parse`; guide line updated to OS `prefers-reduced-motion` (LAN-264); `cockpitLink()` preserves `days=90` when returning to `/deck/history`; nav risk badge reuses `riskBook(fleet.data).total`.
- **Fixed (D7)** (`units.ts`, `parts/Duration.tsx`, `collect.ts`, `board.ts`, `Figures.tsx`, `RunBoard.tsx`, `History.tsx`, `history.css`): unified `basic`/`standard` duration clock on `runs.<round>` (falling back to pipeline timestamps when absent) and exact `durationText`/`<Duration>` rendering, removed `roundDuration`, and widened the mobile history `用时` column (`48px` → `68px`).
- **Docs**: updated `docs/cockpit-content.md` port legend rule and `docs/cockpit-guide.md`.
- **Boundary**: frontend and docs only; no change to collection, parsers, risk rules, API schemas, nginx, or dependencies.
- **Verified**: `node --test "tests/*.test.mjs"` (291/291), `npm run build`, `pytest tests` (1897 passed, 42 skipped), `pyright` (0 errors), `lint_markdown.py` (37 files), live browser check on temp sample data.

### LAN-267: Fix `log_triage` thinking cutoffs and `fault_guide` false-positive checks (2026-12-25)

- **Changed** (`src/aion/assist/logs.py`, `logs-v3`): trimmed `LINE_MAX` to 240 and `INPUT_CHARS` to 7500 while keeping round-robin coverage across devices, raised `ANSWER_TOKENS` to 24000 (still under 32K tokens total), and instructed the model to group concisely without re-checking drafts line by line.
- **Fixed** (`src/aion/assist/check.py`): `fact_errors` now also allows numbers embedded inside identifier tokens of `model_input` (`GigabitEthernet4/1/2` → `4`, `Vlanif522` → `522`, `40GE1/0/1` → `40`, `1`). IPv4 octets and invented numbers remain rejected; `numbers_in` is unchanged.
- **Fixed** (`src/aion/assist/fault_guide.py`, `fault-guide-v2`): `steps` keeps blocking every `ACTION_WORDS` entry; `causes` now allows factual root-cause descriptions (e.g., 「对端设备重启」) while still blocking advisory/imperative change phrasing via `_CAUSE_ADVICE` (and `_WRITE_WORDS` across all fields).
- **Boundary**: no change to collection, risk rules, read-only command checks, or data levels. No dependency.
- **Verified**: real-model eval on `ornith-1.5-35b-a3b-uncensored-mlx`: `logs-v3` sample 7/7 (mean 30.1 s) & 21-device stress test 23.7 s (4 clean groups, 0 cutoffs); `fault-guide-v2` 3/3 `alarm_port_down` (18–31 s) & sample 6/7 (1 legitimate catch of unmentioned `123`); full `pytest`, `pyright`, and `lint_markdown.py`.

### LAN-254: AI commentary says whom to handle first and why (2026-12-25)

- **Changed**: briefing prompt `briefing-v2`. One or two sentences with the order, then per device why it comes there and what to check first. Fault names, ports, days and figures are already in the device rows and are not to be repeated. A quiet night gets one fixed sentence.
- **Changed**: the briefing input carries the rule engine's `impact` sentence of each risk, so a reason has something to stand on. Still summary level.
- **Changed**: risks on hold are left out of the input and only counted, by the rule of the overview, so the model cannot put a device that waits for a spare part first. The level of the night is that of the risks still to handle, a device on hold is not among the busiest devices, and figures that count it (health rate, counts, trend) are left out that night. Another risk of the same device is still sent. The hold list is read, never written.
- **Added**: `eval_assist.py --briefing-cases` runs the prompt over eight made-up nights (one fault, none, hints only, several, one on hold, all on hold, the device on hold with the highest CPU, failed collections), prints whole answers and points out a risk that is said again and a device nobody asked about. No data root needed.
- **Boundary**: the answer format, its limits and every check are unchanged; repeating a fault is a matter of style and never drops an answer. No other use case, no permission, schedule or page change. Local model only.
- **Verified**: full pytest, pyright, Markdown lint; real-model eval on `ornith-1.5-35b-a3b-uncensored-mlx` (2026-12-25): 8/8 passed checks, 0 named another/held device, 3 repeated only generic subsystem words (`电源模块`, `CPU`, `NTP`, `采集失败`, `风扇故障`).

### LAN-266: Remove legacy cockpit (`/old`) and presentation mode (`/wall`) (2026-12-25)

- **Removed**: legacy cockpit pages, components, styles, `/wall` presentation mode (`frontend/src/{App.tsx,deck.tsx,state.tsx,pages/,wall/,components/,styles/}`), unused legacy libs (`glass.ts`, `chain.ts`, `fleet.ts`, `health.ts`, `entry.ts`), `NotoSerifSC` subset fonts/license, and `glass.test.mjs` / `health.test.mjs`.
- **Changed**: `frontend/src/main.tsx` now mounts `./next/main` directly with inline `bootFailed` and keeps `loadPage` reload-once protection (LAN-225). `src/aion/auth/service.py` `page_of` allowlist narrowed from `deck|old|wall|next` to `deck|next`.
- **Changed**: updated frontend/Python tests, living docs (`DESIGN.md`, `PRODUCT.md`, READMEs, `docs/{accounts,cockpit-content,conventions,ops-migrate-gw-to-vm,ops-windows-cockpit}.md`, `docs/designs/yexun-wall.md`), and archived older `PROGRESS.md` rows to `docs/archive/progress-phase7.md`.
- **Boundary**: kept `frontend/src/api/*`, `frontend/src/next/`, all shared `frontend/src/lib/*`, and active fonts (`HedvigLettersSerif`, `HostGrotesk`, `NotoSansSC`, `YexunMono`). No nightly, risk rule, or `AI-OM-assist` changes. No dependency.
- **Verified**: `npm run build`, frontend tests, full `pytest`, `pyright`, `lint_markdown.py`, and CI checks (incl. `browsers` and `web-stack`).

### LAN-265: Overview device-state card fills the side column when AI box is absent (2026-12-25)

- **Fixed**: when `AiBox` is not rendered (cloud demo, sample data or assist disabled), `.side` left a ~290 px empty gap below the device-state ring. `.side:has(> :only-child)` now lets the device-state card fill the column and centers its ring cleanly at desktop, tablet and phone widths.
- **Boundary**: CSS only in `frontend/src/next/styles/overview.css`; when `AiBox` is shown (e.g. `aiom`), layout is unchanged. No dependency.

### LAN-251: The new cockpit opens at `/deck`, the old one moves to `/old` (2026-12-24)

- **Changed**: `/`, `/deck` and everything below it is the new cockpit. The old one keeps all its pages under `/old` until it is removed; `/wall` stays where it was.
- **Added**: old bookmarks lead to their new pages (`frontend/src/next/lib/moved.ts`): `/deck/fleet` to the overview or, with `?inspect=`, to the device, `/deck/timeline` to the history, `/deck/ops` to the collection, the tabs and a chosen risk of `/deck/risks`, and `/next/*` to `/deck/*`. The night, the period and a chosen change come along.
- **Changed**: after the sign-in addresses under `/old` are taken too.
- **Changed**: `docs/cockpit-guide.md`, which the Q&A reads, describes the new pages; the old names stay in it, so questions with either name find the same section. New page names in the router examples.
- **Changed**: the pictures of both READMEs; `DESIGN.md`, `PRODUCT.md` and `yexun-brand.md` no longer call the new look not built.
- **Way back**: open `/old`; or revert this one commit, which needs no restart; or the commit before the upgrade (`docs/ops-migrate-gw-to-vm.md`「切换到新界面」).
- **Boundary**: no page is changed. No API, batch or nginx change, no dependency. Not deployed; merges after the owner has seen the new cockpit.

### LAN-233: The Q&A answers questions that begin like an order (2026-12-24)

- **Fixed**: 「帮我看看哪些设备关闭了端口」, 「帮我查一下最近重启过的设备」, 「给我看看今天有没有设备重启」 and 「把今天有端口关闭的设备列一下」 were refused as operations. The rule layer now reads clause by clause and defaults to refusing operation verbs unless the clause clearly asks about past events, causes, methods or status.
- **Fixed**: orders the rule missed are refused there, not only by the router: 「把端口关了」, 「能不能重启下这台防火墙」, 「把配置改一下」, 「麻烦把这条策略禁用」, device-first, mixed English/Chinese, spaced/traditional variants, conditional actions, platform mutations and device command execution.
- **Added**: a sentence that asks to look and to operate (「看看 dev-01，然后重启它」) is refused as a whole with its own answer, 「…请去掉操作的话单独再问一次」.
- **Boundary**: scope, data levels, read-only command check and accounts are unchanged; nothing is ever executed on a device. No dependency. Not deployed.
- **Verified**: full `pytest` (over 220 operation/query sentences, 16 new labelled questions), pyright, Markdown lint; router rates with characters only verified on holdout and an independent test set.

### LAN-264: Things move in the new cockpit, without a switch for it (2026-12-24)

- **Removed** at the owner's word: the motion switch at the foot of the side bar and in the phone menu of `/next`, its icons, and the choice it kept in the browser. A choice kept from before no longer counts and is deleted when the page opens.
- **Unchanged**: where the system asks for less motion, everything stands still, now by one media rule. The dark and light look keep their switch. A computer without a graphics card gets the still picture of the architecture (LAN-263).
- **Added** to the browser tests: things move although the old choice is there, no switch is left, and nothing moves where the system says so.
- **Boundary**: `/deck` and the sign-in page never had the switch. No dependency. Not deployed.
- **Verified**: full `pytest`, pyright, frontend tests; pictures at 1440 x 900 (dark, light), 1280 x 600 and 390 px.

### LAN-263: The architecture page without a graphics card shows its picture at once (2026-12-24)

- **Changed**: before anything of the 3D part is loaded, the page asks the browser whether this computer has a graphics card (`frontend/src/next/lib/space.ts`: the browser's own word on slow graphics, then the name of the renderer; a no is asked again without the wish for speed, since Firefox also says no when only its own pages are put together without the card). Without a card or without WebGL 2 the still picture stands there from the start: no 578 KB of three.js, no computing, nothing on the console. The line 「立体图没有打开」 stands there only when the view in space was tried and failed. In doubt it counts as a card.
- **Added**: the components on the still picture can be pressed like those in space, and the part or step chosen is marked on it (`frontend/src/next/lib/archStill.ts`).
- **Fixed**: the backup page no longer counts a device as missed on nights before it was first collected; its figure is that of the overview, the collection and the history page.
- **Added** to the browser tests: the three cases (card, software, no 3D); all pages in the light look, at 1920 and at 768 px, checked for what sticks out, errors and text with a contrast under 4.5. About 30 s more per browser.
- **Boundary**: computers with a card see no change. `/deck` is unchanged. No dependency. Not deployed.
- **Verified**: full `pytest`, pyright, frontend tests; pictures at 1440 and 390 px compared with the view in space: the same 26 components and names.

### LAN-262: Several people can open the cockpit at the same moment (2026-12-24)

- **Changed**: the read-only API works out one answer at a time (`src/aion/cockpit/turns.py`). Threads side by side only took the interpreter from each other. First come, first served, also while others keep asking. The same question asked while it waits is answered once; work that has begun is never joined, so no answer is older than its request and nothing is cached. Work of more than a second no longer holds the next one.
- **Changed**: JSON without indent (a third smaller, written by the C encoder); 128 waiting connections instead of 5, for the sign-in, gate and Q&A services too; nginx asks the first two once per file.
- **Fixed**: files and downloads take no turn, and answers are sent outside of it. A client that says nothing is dropped after 30 s, one that takes nothing after 300 s; a closed page leaves no traceback in the log.
- **Changed**: a first opening of the overview asks for 17 files and answers instead of 38: one shared script for what both cockpits use, and one font file for the characters of the interface instead of thirteen (207 KB for about 700 KB). Every glyph is drawn as before.
- **Changed** (nginx on aiom): 100 requests at once and a burst of 160 per address (40 and 100). Five first openings at the same moment used to be refused 61 of 175 requests. Limits on signing in are unchanged. Works after `setup_aion_web.ps1` ran again.
- **Fixed** (from the second full test): a device that both rounds skipped no longer counts as collected on the collection page, which now has the figure of the overview and the history and says 「2 台跳过」.
- **Fixed**: the questions page says 「登录身份未取到」 with a retry when the identity could not be read, not 「问答没有启用」.
- **Fixed**: too many requests read 「请求太频繁，请稍后再试」 on the holds, accounts, audit and questions pages too, in both cockpits.
- **Verified**: overviews at once, sample data of 22 devices and 31 nights: 1 / 3 / 6 took 0.67 / 2.8 / 6.1 s, now 0.24 / 0.26 / 0.29 s; six with another device and night each 5.6 s, now 1.0 s; one request after another 0.23 s, now 0.19 s. 740 answers are the same item by item. Full `pytest` with nginx, pyright, frontend tests.
- **Boundary**: no process, service or dependency more; read-only and `127.0.0.1` only as before. aiom itself was not measured. Not deployed.

### LAN-261: Six wrong figures and missing words from the first full test, and five small ones (2026-12-24)

- **Fixed**: a night whose last steps did not finish has no index row; the pages then read what was collected from the summaries of the two rounds. They used to show 0 of 22 (`collected_rows` in `src/aion/cockpit/index.py`).
- **Added**: a page whose refresh fails says so in one small line, 「刷新没有成功，数字停在 14:05。」, keeps its figures, tries again every minute and at once when the network is back; the line then goes by itself.
- **Fixed**: 「较前日新增」 of the history page counts new risks like the risk page (new field `new_risks` of the timeline), not ports.
- **Fixed**: a hold file that cannot be read is 「没有读到」 (new field `unread`), not an empty list. An identity that could not be read says so, with a retry. Reasons are in Chinese; codes and English stay out.
- **Changed**: a device never collected up to that night is not counted as missed, on the overview, the collection and the history page; one that was collected before the nights shown is (new field `seen_before`); the browser tab of a device page carries its name; a fault guide to be tried again says 「下次运行时再解读」.
- **Added**: after the sign-in the page asked for opens. Only addresses under `/next`, `/deck` and `/wall` are taken, matched as a whole (`page_of`); everything else opens the start page. Too many tries at once get a page in Chinese instead of the one of nginx.
- **Boundary**: collection, the batch and the risk rules are unchanged; the lock and the request limits too. `/deck` keeps its figures on a finished night. The nginx part works after `setup_aion_web.ps1` ran again (steps in `docs/ops-migrate-gw-to-vm.md`). No dependency. Not deployed.
- **Verified**: full `pytest` with nginx, pyright, frontend tests, Markdown lint; 78 browser checks at 1440 and 390 px.

### LAN-260: The new cockpit in real browsers, with every change (2026-12-24)

- **Added**: CI job `browsers`: Chromium, Firefox and WebKit on Linux, Edge on Windows. `tests/test_lan260_browsers.py` opens every page of `/next` and the sign-in page at desktop and phone width, behind the nginx template of aiom, the real sign-in service and the real read-only API, on the sample data. It checks: nothing sticks out sideways, no error in the console and no failed request, the place on the page after another page, back, reload and another night, the phone worked with a finger, the note of an old backup link in view at once, no file for a read-only account.
- **Added**: a failed test leaves a picture and a trace in the artifacts of the run, for 7 days.
- **Changed**: the nginx and sign-in set-up of `tests/test_lan218_web_stack.py` can be used by other tests and also stops nginx on Windows.
- **Dependency**: `playwright` 1.66.1 for this job only; not in `requirements.txt`, not on aiom. Evaluation in the PR.
- **Boundary**: tests, CI and documents only. The job is not a required check yet. Without `AION_BROWSER` the file is skipped.

### LAN-235: A viewer's open page stays signed in, an administrator's ends after two idle hours (2026-12-24)

- **Changed**: a viewer stays signed in as long as a page is open (a wall screen); two hours without any request still end the session. No absolute limit for local viewers; viewers whose password RADIUS checks keep the 8 hours. Their cookie carries no lifetime and goes with the browser.
- **Fixed**: the refresh of an open page no longer keeps an administrator signed in: two hours after the last press, key, wheel or page opened the session ends, 8 hours stay the limit. Both cockpits send `X-Aion-Idle` (seconds since then) with every request; the Q&A service passes it on. It can only end a session earlier: missing means now, as before, and junk means no act. The role is read from the account file each time.
- **Unchanged**: kick, disable, role, password and second-factor changes end every session at once, however long it has been open.
- **Fixed**: a downloaded file, risk code, vendor or device word called `constructor` or `toString` is shown as it was written. The tables that translate such words know only their own entries (`frontend/src/lib/words.ts`).
- **Boundary**: no database change (going back needs none), no nginx change, no dependency; downloads, permissions, lock and audit are unchanged. Not deployed.
- **Verified**: full `pytest` with nginx, pyright, frontend tests, Markdown lint; sessions of both roles over 2 hours, 8 hours and 26 to 100 hours on a false clock; 39 browser checks of the header in both cockpits.

### LAN-234, LAN-236: The day of a download in the audit; sign-in on the architecture page (2026-12-24)

- **Fixed** (LAN-234): the audit keeps the day of a downloaded report or registration table: `/export/registration.xlsx?date=2026-12-23`. It used to drop it. The day is read as the read-only API reads it (none means today); one that is no date is marked `bad_date` and its text is not kept. Leading slashes are folded before the address is read, so `//export/…` keeps its path, and `//api/qa/ask` is an asked question too.
- **Added** (LAN-234): `/next/accounts/audit` says 「拂晓简报 12月22日」, 「登记表 …」 or the device and 「配置备份 …」. Older lines say 「没有记日期」. A manual run of the AI pass names the scheduled task.
- **Changed** (LAN-236): the entry on the architecture page names the sign-in service (`:8770`), the lock (5 failures within 1 hour, 15 minutes) and the session (8 hours, 2 hours idle); the Q&A service names the embedding service (`:8768`). A test compares them with the back end. The map is shared, so `/deck/arch` shows the same two texts; that is all that changes there.
- **Fixed** (LAN-258): with the result of one round only, the large figure of `/next/collect` says 「基础巡检成功」, not 「采集成功」.
- **Boundary**: who may download, lock and session limits are unchanged; no API, database or dependency change. Not deployed.
- **Verified**: full `pytest`, pyright, frontend tests, Markdown lint; browser checks of the audit and the architecture page at 390 to 1920 px.

### LAN-258: Four fixes after the review of collection and backups (2026-12-24)

- **Fixed**: `/next/collect` says when the batch log of last night could not be read, with the reason and a retry. While it is still being read, at the first opening or after the retry, that is said too. A round without a run file is then 「读取中」 or 「未取到」, not 「没有记录」, its sessions read 「—」, not 「未采集」, and the title does not call the night a good one.
- **Fixed**: the sessions stand in the order they started, not by device id, so they make a staircase whatever the devices are numbered.
- **Fixed**: `/next/backups?diff=…` for a change that is not there (older than the 30 nights, no change that night, unknown device, damaged link) says so. It used to show the newest change, which may be of another device. It is said above the wall on a narrow screen, beside it on a wide one.
- **Fixed**: a device collected again by hand later that day no longer changes the result of the night on `/next/collect`: failures are counted from the run files like the counts of the rounds, and such a session has no bar. A round that was stopped has no run file; its end is then the one in the batch log. The folded table of commands and sizes still shows the files as they are now.
- **Boundary**: frontend and documents only; no API or dependency change; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (279), Markdown lint; checks in a browser at 390, 1100 and 1440 px.

### LAN-248: Questions and accounts of the new cockpit on the board (2026-12-24)

- **Added**: `/next/ask`: one column, the newest question on top. The model stands beside the title as its body of the architecture page, lit while it is there. Queued, thinking, refused, no data, not certain, offline and lost each have a word; an answer needs none. Sources and the day of the data stand under it, commands are folded. With the model offline nothing can be sent and the answers stay.
- **Added**: `/next/accounts` and `/next/accounts/audit` (administrators only). An account opens beside the table, which makes room; only what applies to it is offered, and only what was changed is sent. Times are Taipei whatever the viewing computer is set to. On a phone an account and an audit line are one short block each. A hold in the audit names the device and the problem as the risk page does, not by device id and risk code; one nobody knows any more is shown as stored.
- **Fixed**: a length a few seconds short of a full hour reads 「2 小时」, not 「1 小时 60 分」. Another night on the history page keeps the 90 nights chosen, and two quick presses on the night before no longer lose the scroll position.
- **Removed**: the placeholder that sent unbuilt entries to the current cockpit; every entry of the menu is built.
- **Boundary**: frontend and documents only: scope and refusals of the Q&A, passcode, permissions, account operations and audit are unchanged, no API or dependency change; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (273; two new guards: every risk code of the nightly report has a Chinese name, and no two pages style the same class), Markdown lint; 143 browser checks (every state of a question, every account operation, viewer, gate code, demo, 320 to 1920 px), no text under 4.5:1 in both themes. Not checked: Safari, Windows, the real model, aiom.

### LAN-250: Sign-in pages, outage page and report header in the new look (2026-12-24)

- **Changed**: every sign-in page (account, second factor, first and later password change, TOTP set-up, gate code of aiom and of the demo) is the dark board with the dot moon. The moon lights up once, cell by cell, on the way in; not after a wrong password, not on a later step, not where the system asks for less motion.
- **Changed**: the four times of day stay, as light on the horizon in a field of the same squares. Horizon and light belong to the footer, so on a low window the page scrolls and nothing runs through the form.
- **Changed**: 「内网生产环境」 moved to the foot of the page; the small print under the name is gone. All messages are unchanged.
- **Changed**: the 503 page of the three nginx templates is the same page with the 36 px mark, one text in all three.
- **Changed**: 拂晓简报 opens with the mark and name for a light ground, then its own mark and title. Nothing below the header changes.
- **Added**: `src/aion/demo/gate_mark.py`: the marks of these pages in a short form (3 KB for the 61 KB file), compared cell by cell with the brand files by a test.
- **Boundary**: looks only: no change to accounts, locking, sessions, form fields, addresses, headers or CSP; no script on the pages; no dependency. The tab icon of `/deck` is unchanged. Not deployed.
- **Verified**: full tests, pyright, Markdown lint; 95 views (1440 to 320 px, low windows) without overflow; 39 checks through the three real nginx templates and services with test accounts. Not checked: Safari, Windows with 微软雅黑, aiom.

### LAN-258: Backups of the new cockpit on the board (2026-12-24)

- **Changed**: `/next/backups` is one wall: a line per device, a square per night, lit where the configuration changed. One change is read beside it, the newest until another square is pressed; before, the page opened without any and the difference pushed the list apart.
- **Changed**: words that repeated are gone: no 「已备份」 on every line, no sentence with the counts that stand on the filters, a small icon instead of 「下载」 twenty times. The legend lists only what the 30 nights have.
- **Changed**: a baseline rule shows the devices that were checked, one brick each, with those it caught lit; what a hit means moved to the heading as a tooltip that screen readers read.
- **Boundary**: frontend and documents only; no API, permissions (downloads stay with administrators), masking, baseline rules, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (259), Markdown lint; 62 browser checks (filters, address, keyboard, touch, viewer, demo, 320 to 1920 px) and 13 states with missing data, no text under 4.5:1 in both themes. Not checked: Safari, Windows, production data.

### LAN-258: Collection of the new cockpit on the board (2026-12-24)

- **Changed**: `/next/collect` opens with how many devices were collected and the five steps of the batch as the small bodies of the architecture page; a step with failed devices stands on a lit plate. Below, the sessions in the order they ran, on full minutes: one device after the other makes a staircase. Failed devices stand above it with their reason.
- **Changed**: no number is written twice. The large figure has the count, a round says only what is missing from it (「失败 1 台」, 「成功 8 台，未采集 14 台」 where it broke off); the table of batch counts is gone. While a round runs the figure counts that round and says so.
- **Changed**: steps that wait are dark and no longer repeat 「上一段结束后」; the two times of a device are named 「基础用时」 and 「标准用时」.
- **Fixed**: AI 解读 on a night without a report says 「没有内容可解读」 instead of 「已完成」 with a duration; a round without a run file is no longer said to have no end where the batch log has it.
- **Boundary**: frontend and documents only; no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (260), Markdown lint; 99 browser checks (running, failed, timed out and missing batches, an older night, viewer, demo, 320 to 1920 px), no text under 4.5:1 in both themes. Not checked: Safari, Windows, production data.

### LAN-258: History of the new cockpit on the board (2026-12-24)

- **Changed**: `/next/history` leads with the healthy rate, the largest figure and curve of the page; under it on the same dates the devices with a P0–P2 risk, one brick each, then collection and duration. Pointing at a night reads all of them, the smaller figures too.
- **Changed**: the figures that were folded away stand beside the table of nights; on a phone a night takes two lines instead of six.
- **Fixed**: a device whose risks are all on hold is striped, not lit; a failed collection of an earlier night is no longer orange.
- **Removed**: `useNightAxis` and `linePath`, replaced by the curve and the picking of a night that the overview uses.
- **Boundary**: frontend and documents only; no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (259), Markdown lint; 66 browser checks (30 and 90 nights, viewer, touch, nights without a report or data, 320 to 1920 px), no text under 4.5:1 in both themes. Not checked: Safari, Windows, production data.

### LAN-183: No cancelled pr-lint run on a pull request (2026-12-24)

- **Fixed**: a push followed at once by an edited description started two `pr-lint` runs for the same commit. The concurrency group cancelled one of them; when that was the newer one, the required check read "cancelled" and blocked the merge until it was run again by hand (seen on #281). The group is gone, so both runs finish.
- **Boundary**: the triggers and the check itself (title, ticket, template) are unchanged. `ci.yml` keeps its group.
- **Verified**: `tests/test_check_pr.py` (new test reads the workflow), Markdown lint; the pull request itself was edited right after it was opened, and both runs finished.

### LAN-258: Risks and hold list of the new cockpit on the board (2026-12-24)

- **Changed**: a risk opens with its device drawn and this one place pointed at, then how many nights it has been there, its 30 nights, what it means, what it was judged by and the guidance. The list beside it keeps its place while a long risk is read; its head counts the risks, one square each.
- **Changed**: 较前日变化 puts what is new, gone and unconfirmed on the left and what goes on beside them, each with its nights in a row. Alarms and unread items stand in panels.
- **Changed**: `/next/holds` shows one panel per hold with the days left to its review and its 30 nights; ended holds are one line each below, with the night they really ended.
- **Fixed**: on the hold list, nights that could not be read, a problem on none of the 30 reports and a device list that did not load are said instead of leaving a gap.
- **Fixed**: the numbers on the level and kind filters no longer count recovered risks, so they add up to the number above the list.
- **Moved**: what decides whether a front can be drawn from the overview to `parts/useFront.ts`, shared with the risks.
- **Boundary**: frontend and documents only; no API, permissions, risk levels, hold rules, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (258), Markdown lint; 156 browser checks of risks and holds, those of the overview and the device page, 25 states with missing data, no text under 4.5:1 in both themes. Not checked: Safari, Windows, production data.

### LAN-257: The night on the architecture page as a line of small bodies (2026-12-24)

- **Changed**: the bar under the map of `/next/arch` shows the seven steps as small bodies in the shading of the map, joined by a line that lights up while the night plays. Under each only its name: no times, no 「随后」「随时」「手动」. The button is an icon, and pauses instead of starting over.
- **Changed**: on a phone all seven fit on the screen; the bar no longer scrolls sideways.
- **Fixed**: the bar and the details of a component let nothing of the map shine through.
- **Changed**: `DESIGN.md` names rows of empty words as a sign of going off course.
- **Boundary**: frontend and documents only; `/deck/arch` keeps its bar. Not deployed.
- **Verified**: frontend tests (255), Markdown lint, browser checks of the page from 320 to 1920 px in both themes, with and without WebGL. Not checked: Safari, Windows.

### LAN-258: Device page of the new cockpit on the board (2026-12-24)

- **Changed**: `/next/device/<id>` leads with the device itself, drawn as on the overview with the two most urgent risks pointed at; the risks with their own nights and the hardware stand beside it. Below: score, CPU, memory, highest temperature and nights with a risk, each with 30 nights on one axis; alarms and logs always open; the other sections as a row of buttons, one open at a time.
- **Changed**: a night without data shows the dashed outline of the last collected night with its date instead of no panel. Where no front can be drawn (part of the ports kept, no port data) one line says why and the page closes up.
- **Fixed**: a failed read of the 30 nights is said once, and only for what is missing: the figures keep their nights when only the risks could not be read, and the other way round.
- **Moved**: `Figure`, `Curve`, the light on the edges and the picking of a night from the overview to `parts/`; `device/Panel.tsx` and `device/Trends.tsx` are gone.
- **Changed**: on the architecture page the picture makes room for the details again while nobody has moved it; a distance set by hand stays.
- **Boundary**: frontend and documents only; no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (255), Markdown lint; 164 browser checks of the device page (every device, missing data, viewer, keyboard, touch, 320 to 2560 px), those of the overview and the risks, no text under 4.5:1 in both themes. Not checked: Safari, Windows, production data.

### LAN-257: The architecture of the new cockpit in space (2026-12-24)

- **Added**: `/next/arch` shows the platform on three plates in space (`pages/arch/`, three.js): bodies for every component, lines that carry light where data runs, a lamp that walks from the devices to the cockpit. A component lights up with its neighbours and says what it does; one part or one step of the night can be shown alone.
- **Added**: the same components as a list for keyboard, screen reader and phone; still pictures with that list where WebGL is missing, the file did not load or the graphics card took the context back.
- **Added**: dependency `three` 0.187.0 (MIT, no dependencies of its own; evaluation in the PR) with its licence. It is a file of its own (578 kB, 148 kB packed) that only this page loads. Types for development: `@types/three`.
- **Changed**: the texts of the map say accounts instead of the gate code and the Q&A passcode, taken from #269. `/deck/arch` shares them, so its words change with it; nothing else there does.
- **Kept light**: 30 frames a second when left alone, none out of sight or with less motion; fewer pixels, then no shadows, then a still picture on slow hardware. Leaving the page frees the graphics memory.
- **Fixed**: the drawing of the run on the overview no longer covers the times below it for a moment when the panel gets lower.
- **Fixed**: the read-only API names the type of `.webp` itself; Python 3.11 on aiom does not know it.
- **Boundary**: frontend, documents and that one type; no permissions, risk levels or nightly batch. Not deployed.
- **Verified**: frontend tests (252), cockpit tests, Markdown lint; browser checks in Chromium with software drawing, touch included. Not tried: a real graphics card, Safari, Firefox, Windows.

### LAN-256: Overview of the new cockpit as a board, with the device drawn (2026-12-24)

- **Changed**: `/next` opens on a board of panels in the dark look: load of every device as a dot matrix, four figures with their 30 nights, what to handle, one device in full, device states, AI 解读, 30 nights of every device, and the run of the night session by session. Pointing at a night in any chart shows its figures everywhere, a click opens it. The table and the drawer are gone.
- **Added**: `parts/Chassis.tsx` with `lib/chassis.ts`: the front of a device laid out from the interface names, fans and power supplies of the night, with the faulty port, fan, power supply or processor lit and named. A device without data shows a dashed outline of its last collected night, with that date. A chassis is drawn card by card with the slot numbers of its port names. When ports would become specks it falls back to plain dots under the same rules, with every risk listed. The device page takes the same part later.
- **Changed**: the page shows the most urgent device that has data first and keeps a device picked by hand over nights. The number of ports in use is no longer marked for a port that is down; the port itself is. AI 解读 is always open.
- **Changed**: what is missing is said as missing: a round that is running, stopped or without a record is named and never called done, the length of the night counts only finished rounds, and a failed read of the 30 nights says so while the night's own figures stay.
- **Changed**: the line on the batch stands in the board's first panel on the overview, under the top bar elsewhere.
- **Boundary**: frontend and documents only, drawn with SVG and CSS; no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (243), Markdown lint; 113 browser checks (no report, batch running or failed, quiet night, no devices, API errors, viewer, keyboard, touch, less motion, 320 to 2560 px), no text under 4.5:1 in both themes; the browser checks of LAN-245 to LAN-247. Not checked: Safari, Windows, production data.

### LAN-250: A refused sign-in form no longer breaks the connection (2026-12-24)

- **Fixed**: the gate, the sign-in service and the Q&A service answered a form that was too long or of the wrong type without reading it, then closed the connection with those bytes unread. The system may then reset the connection before the answer is read. This made `test_rejects_bad_bodies` fail now and then on Windows (WinError 10053); behind nginx a visitor could get 「暂不可用」 in place of the note that the form was refused.
- **How**: the answer goes out at once as before; what is left of the body, at most 8 KB and 2 seconds, is taken in before the connection closes (`FormHandler` in `src/aion/demo/gate.py`).
- **Boundary**: what is accepted or refused, the lock, sessions and the length limits are unchanged. Not deployed.
- **Verified**: the new tests fail on the old code each time and pass now, for all three services; the old test in a loop; pyright, Markdown lint.

### LAN-255: The browser keeps fonts and scripts between visits (2026-12-24)

- **Fixed**: the cockpit service sent no caching header with its files, so every reload fetched the fonts and scripts again. Files under `assets/` carry a digest of their content in the name and are now sent with `private, max-age=31536000, immutable`.
- **Kept fresh**: every other file, `index.html` and the tab icons among them, keeps its name when it changes and is sent with `no-cache`. A test fails when a file without a digest is put under `assets/`. API answers and 404s are as before.
- **Boundary**: `src/aion/cockpit/api.py` only. The nginx templates pass the header through and did not need a change. Not deployed.
- **Verified**: cockpit tests, pyright, Markdown lint; through a running service a browser fetched 1.28 MB on the first visit and nothing on the reload.

### LAN-259: The dot-matrix moon as the mark of the new cockpit (2026-12-24)

- **Changed**: `/next` shows the mark the owner chose, a moon of light squares with one orange cell: 36 px in the rail and on the phone's top bar, 16 px on the 拂晓简报 button (half a sun of the same squares). Drawn at its own size on whole pixels, never scaled.
- **Changed**: the tab icon of `/next` follows the system's light or dark tab strip. Two files and a few lines of script, because the style sheet inside `favicon.svg` is stopped by the header of a cockpit started without nginx.
- **Added**: all brand files in `docs/designs/assets/`; the rules in `docs/designs/yexun-brand.md`「标志」. A test holds the drawn cells and colours to those files.
- **Boundary**: `/next` and documents only. `/deck`, its tab icon, the sign-in page and the report header keep the old mark; the last two follow with LAN-250. Not deployed.
- **Verified**: frontend tests (225), Markdown lint; positions and pixels in a browser at 1440, 390 and 360 px, both themes; tab icons under the strict header of a cockpit without nginx.

### LAN-255: Dark look, fonts and icon rail of the new cockpit under /next (2026-12-24)

- **Changed**: `/next` is dark by default, black, white and grey. The lamp orange only marks what last night left to do, green only what recovered; levels read by height, hatching and the written level. The light theme stays as a choice in the account menu. Values live in `src/next/styles/base.css`.
- **Changed**: the menu is a 60 px icon rail with names on hover and focus; the risk count moved into its name, no orange dot. The top bar has the breadcrumb and a white 拂晓简报 button. A switch in the rail stops all motion.
- **Added**: Hedvig Letters Serif for big numbers, Host Grotesk for Latin, Noto Sans SC for Chinese in 97 slices by `unicode-range` (4.4 MB in the repository, a browser takes only the slices it needs, none where PingFang SC is installed). All SIL OFL 1.1, licences beside them, copied by `frontend/tools/build_next_fonts.py`; no new npm dependency. **Removed**: Yexun Sans.
- **Changed**: `DESIGN.md` fixes the look (owner, 2026-12-24): eight traits with what counts as off track, four reference pictures in `docs/designs/baseline/`, a checklist of ten; layout and drawing stay free. What pages say and how states read moved to `docs/cockpit-content.md`.
- **Removed**: explanatory lines under titles (hold list, backups).
- **Boundary**: frontend and documents only; no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. The new mark follows on its own. Not deployed.
- **Verified**: frontend tests (224), Python tests (1571), Markdown lint; 10 page states in both themes with no text under 4.5:1; 390, 1440 and 1920 px; the browser checks of LAN-243 to LAN-247; `/deck` and `/wall` pixel-equal to main at 16 views. Not checked: Safari, Windows, production data.

### LAN-243: A page of the new cockpit starts at its top (2026-12-24)

- **Fixed**: opening another page or device from further down kept the old scroll position, so the new page began in its middle. It starts at its top now. Another night, risk or tab does not count as another page, and going back is left to the browser.
- **Boundary**: `/next` only. Not deployed.
- **Verified**: frontend tests (212), Markdown lint; before and after in a browser at 1440 and 390 px.

### LAN-247: History, collection and backups of the new cockpit under /next (2026-12-24)

- **Added**: `/next/history`: healthy rate, devices with P0–P2, collection success and length of the rounds over one date axis, for 30 or 90 nights. Pointing at a night changes all four figures, a click opens it. Below, one line per night with its report and registration (administrators only), ten first, then all. The line breaks where a night has no report.
- **Added**: `/next/collect`: the five stages with their real start and end and the words of `lib/pipeline.ts`; later stages say 「上一段结束后」, never a planned time. Every device has a bar per session, failed ones first with the reason and the nights before. An older night says only what its files hold.
- **Added**: `/next/backups`: a line per device with 30 nights across months, filters, the difference of a night under its line, and the baseline check by rule. The AI box is not drawn when no model host takes configurations.
- **Kept**: what the current pages show beyond the mockup (risk rows, new ones, alarms, NTP, commands and bytes per device, counts of a round) is folded under 更多数字 and 每台设备的命令数和输出大小. The recoveries per night are not taken over: the report counts what was not read as recovered, the new cockpit does not (LAN-246).
- **Changed**: collection success per night counts a device from its first night on, and one that left the inventory only while it has records, so an old night does not read 21/22 for a device that did not exist.
- **Boundary**: frontend only: no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (211), Markdown lint; about 35 browser views (light, dark, 390 to 1920 px) in two rounds against the mockup; 205 browser checks, among them all batch states, viewer without files, and figures equal to the real API on sample data; `/deck` pixel-compared at 28 views. Not checked: production data, Windows with 微软雅黑, a screen reader.

### LAN-246: Risks and hold list of the new cockpit under /next (2026-12-24)

- **Added**: `/next/risks`: every risk of the night in four groups (昨夜新增, 持续未恢复, 已挂起, 昨夜恢复), P3 included, with search, level and kind filters. Beside the list, or alone on a phone: 30 nights of that risk, impact, advice, the other fans or power supplies of the device, what it was judged by, and 故障指导. Each risk has its own address `/next/risks/<device>/<code>`. 较前日变化, 告警原文 and 解析提示 stay as tabs.
- **Added**: `/next/holds` (administrators only): due holds first, ended ones last, 30 nights with or without the problem, change, 提前恢复 and 移出清单 with a second press. Same requests as before, by device and risk code.
- **Fixed**: a night on which the output behind a risk could not be read counted as a recovery: the hold ended for good and the risk read 「昨夜恢复」. `/api/device/{id}/risks` now says `not_evaluated`, and `/api/fleet` marks each resolved row with `night`. This covers fans, power, temperature, NTP, CPU, memory and alarms; a failed collection and a missing backup never had the gap. An alarm source that already gave nothing while the risk was there does not count, so no hold stays for ever.
- **Changed**: `inspected[].ntp_synchronized` is new in `analysis.json`, because an unreadable NTP state left no trace there. Under /next such risks are listed as 未确认. A power alarm that takes the place of 电源故障 in the report no longer ends a hold on the latter.
- **Boundary**: no change to risk levels, scores, healthy rate, report text, permissions, nightly order or dependencies; `/deck` pages are unchanged, but their hold list follows the same fix. Not deployed.
- **Verified**: 34 new tests write the reports with the real report code; frontend tests (193), full pytest, pyright, Markdown lint; about 40 browser views (light, dark, 390 to 1920 px) compared with the mockup; 156 browser checks, among them the body of every hold request and what a viewer sees; the sample data through the real API; `/deck` pixel-compared at 28 views. Not checked: production data, Windows with 微软雅黑, a screen reader.

### LAN-243: Back and forward in the new cockpit return to where a page was left (2026-12-24)

- **Fixed**: going back to a page whose data was still loading ended at its top, because the browser restores the position while the page is short. `/next` keeps the position per history entry itself, waits until the page is long enough (20 s at most) and holds it there for 3 s, so a part above that comes late does not push it down.
- **Kept**: a link starts at the top; another night, risk or tab moves nothing. Any scrolling, press or scroll key of the reader ends the wait. A page that fails to load shows its top.
- **Also**: a reload, and coming back from a page outside `/next`, return to the place too (session storage of the tab, 50 places; without it they start at the top).
- **Boundary**: `/next` only (`lib/scroll.ts`, `parts/useScrollPlace.ts`); the current cockpit keeps the browser's behaviour. Not deployed.
- **Verified**: frontend tests (220), Markdown lint; 18 browser checks each at 1440 and 390 px, 11 and 12 of them passed before; the earlier page checks still pass.
- **Known**: a long list opened before leaving is closed again on the way back; if the page is then too short for the place, its top is shown.

### LAN-243: Another night in the new cockpit stays where the reader is (2026-12-24)

- **Fixed**: another night, or 30/90 nights on the history page, shortened the page while its data loaded, and it then stayed at its top. `/next` now returns to the position once the page is long enough; a shorter night stops at the lowest position it has.
- **Also**: the same when the newest night moves on by itself in a page left open, and for several nights in a row while the first still loads.
- **Kept**: scrolling of the reader, the scroll bar included, ends it. A failed load shows its message; retry moves nothing.
- **Boundary**: `/next` only (`lib/scroll.ts`, `parts/useScrollPlace.ts`); the current cockpit is unchanged. The device page has no 90 nights. Not deployed.
- **Verified**: frontend tests (224), Markdown lint; 51 browser checks each at 1440 and 390 px over all pages, 14 and 13 of them passed before; the earlier page checks still pass.

### LAN-245: Device page of the new cockpit under /next (2026-12-24)

- **Added**: `/next/device/<id>`: every current problem once, with impact, advice and its own 30 nights (LAN-253); a panel with every physical port, power supply and fan; levels, configuration changes, CPU, memory and temperature over one date axis; hardware and configuration; six sections (alarms and logs, interfaces, heat and memory, members, identity, commands) whose title line says whether something is wrong. 上一台 / 下一台 follow the order of the overview.
- **Added**: the panel is built from interface names only (`frontend/src/next/lib/panel.ts`), one set of rules for the three vendors: a block per member or chassis, a line per slot, a group per kind. Only a port named by a risk is lit. A night that kept 50 rows is not drawn as if it were whole.
- **Added**: what was not collected reads as such: 「活跃告警未评估」, 「—」 with the date of the last success, half a night with what is missing. DPtech has no active alarm command, so the page says that instead of 「无」. A night on which a port problem was about another port does not count for this one, and a night without the risk reads 「没有这条风险」, not 「正常」.
- **Changed**: a new port risk in place of another port reads 「昨夜新增，前一夜是 …」 on the overview and here, because the band of the device is already coloured.
- **Fixed**: a night with no record of a good basic pass (report status `data` or `—`) counted as collected, so a CPU or memory hold could end early (follow-up to LAN-253).
- **Kept**: everything the current device page shows, except that score, ports, alarms, logs and configuration size over time are folded under 更多趋势.
- **Boundary**: the page has no thresholds. Apart from that fix nothing outside the frontend changes: no API, permissions, risk levels, nightly batch or dependencies; `/deck` is unchanged. Not deployed.
- **Verified**: frontend tests (183; the port pattern is compared with the parser's), full pytest, pyright, Markdown lint; about 35 browser views (light, dark, 390 to 1920 px) compared with the mockup; 139 browser checks, port counts of all 22 sample devices equal to the overview, five device models through the real API; `/deck` pixel-compared at 28 views. Not checked: production data, Windows with 微软雅黑, a screen reader.

### LAN-253: Nights of one risk as a read-only query (2026-12-24)

- **Added**: `GET /api/device/{id}/risks?date=&days=&code=`: per risk code and night `present` with that night's level, `absent`, `not_collected` or `no_report`. Without `code` it returns every code seen on the device in those nights, last night's first. 30 nights by default. A night without a report is never `absent`. `ports` names the ports of a port risk that night: the report keeps one row per device and code, so another port going down is the same risk here.
- **Changed**: the hold list and this query share one reader (`RiskReports` in `src/aion/cockpit/risk_nights.py`), so a gap reads the same in both.
- **Fixed**: a night whose basic pass failed while standard went through counted as collected, so a CPU or memory hold ended for good although nobody knew the value. Such a night is now unknown in both places.
- **Boundary**: reads the stored `analysis.json` files only. No collection, risk rule, permission or page change; the pages that draw it are LAN-245 and LAN-246. Not deployed.
- **Verified**: 15 new tests: a gap, a missing or damaged report, a failed collection, dates before all reports, an unknown code, and agreement with the risk list of each night on the sample data; the older hold list tests are unchanged and pass. Full pytest, pyright, Markdown lint. Not verified: production data.

### LAN-244: Overview of the new cockpit under /next (2026-12-24)

- **Added**: `/next` opens on the overview: how many devices need handling, what is new, recovered and on hold, one block per device and night over the 30-night bands, and one table with every device once (待处理, 已挂起, 关注, 正常) with CPU, memory, temperature, power and fans, ports and backup. Filters by group and role, a side drawer per device, hold / edit hold for administrators, AI 解读 open by default with 立即执行.
- **Added**: every risk reads as part and fault (「0/FAN0 风扇故障」), only reordering the report's own words; an unknown sentence is shown as written. A value is marked only where the report has a risk; the page has no thresholds of its own.
- **Added**: a night collected without a report opens as 「昨夜简报未生成」 with failed and collected devices, never 正常. While the batch is still at work the page stays on the night before and says so in one line on every page.
- **Added**: `/api/fleet` passes `physical_total` and `physical_up`; the overview counts physical ports and keeps the old count for nights without them.
- **Fixed**: the current device page no longer says that at most 50 ports are kept; it says how many rows that night has.
- **Boundary**: figures come from the same functions as the current overview (`dayChanges`), and tests compare them. No change to risk levels, scores, permissions, nightly batch or dependencies; the AI text still follows the old prompt (LAN-254). Not deployed.
- **Verified**: frontend tests (152), full pytest, pyright, Markdown lint, `npm run build`; 46 browser views (ten data states, light and dark, 390 to 1920 px) compared with the mockup, headline and row order checked by script; 113 browser checks, a build under a sub-path, the sample data set through the real API; the current cockpit pixel-compared at 28 views, only the port sentence differs. Not checked: production data, Windows with 微软雅黑, a screen reader.

### LAN-243: Page frame of the new cockpit under /next (2026-12-24)

- **Added**: `/next`, a second app in the same `index.html` (`frontend/src/next/`): menu, top bar with date picker, month calendar, `[` / `]`, back to the newest night, device finder (`Ctrl+K`; name, address, vendor and role in Chinese or English, model), report downloads for those who may, account menu, light and dark theme, bottom bar on phones. Shared parts: mark, level tag, 30-night band with legend, table, empty / loading / not-available notes.
- **Added**: `next/lib/nights.ts` decides each column of the band. A collected night without a report is 「没有简报」, never 正常, although the API calls it `healthy`; failed, unrated and not-yet-managed nights are told apart too.
- **Added**: Yexun Sans 400 / 500 / 600 (renamed IBM Plex Sans Latin subset, SIL OFL 1.1, 60 KiB together); `build_yexun_fonts.py` builds it on its own.
- **Changed**: `main.tsx` loads one of the two apps by path; the old entry is `deck.tsx` and the old style sheets load with it only.
- **For now**: `/next` itself lists every device with its 30 nights; the other pages say they are not built yet and open the same night in the current cockpit. The current cockpit shows no link to `/next`.
- **Boundary**: no change to the API, server, permissions, risk levels or nightly batch, and no new dependency. Not deployed.
- **Verified**: frontend tests (123), full pytest, pyright, Markdown lint, `npm run build`; 14 addresses of the current cockpit pixel-compared before and after at two widths; 58 browser checks on `/next` with the production CSP, a sub-path build, viewer / administrator / gate / local sign-in. Not checked: real data, Windows with 微软雅黑, a screen reader.

### LAN-242: Keep every parsed port, count physical ports separately (2026-12-24)

- **Changed**: `interfaces_sample` in `interfaces.json` keeps every parsed row for Huawei, H3C and DPtech (was the first 50), so its length equals `total`. The field name stays; days collected earlier keep their 50 rows and are read the same way.
- **Added**: `physical_total` and `physical_up` count Ethernet ports, management port included (`src/aion/parsers/_ports.py`). VLAN, loopback, NULL, aggregation, tunnel, virtual, Reth, Bridge, sub-interfaces and Aux are left out; an unknown name counts as logical. `total`, `up`, `down`, `admin_down` and `other` keep their values and still include logical interfaces; the table per vendor is in `docs/profiles.md`. No reader uses the new fields yet.
- **Fixed**: the demo sanitizer dropped `description` keys but kept the description column inside a port's recorded row (`line`); DPtech and H3C descriptions such as carrier names went into the demo data. Rows now stop before that column, and an unknown layout keeps the interface name only.
- **Boundary**: no device command, collection, risk, score, report or register change; no frontend change (the current device page still says 最多保留 50 行). Not deployed; the online demo changes with its next publish.
- **Verified**: three sample days built from the same raw output before and after: `analysis.json`, report HTML and register identical byte for byte. S12700E sample opens with 232 rows. Full pytest, pyright, Markdown lint.

### LAN-241: Cockpit design rules, mockups and the refined mark (2026-12-23)

- **Changed**: `DESIGN.md` is rewritten for the redesign (LAN-240): a night-coloured frame around a white content sheet, a dark variant, one column per night for 30 nights, one overview table with each device once, a device panel with ports and fans, and operations wording for every fault. The old rules are in git history (`21080ee`).
- **Added**: mockups with fictional data: `docs/designs/mockups/yexun-day.html` and eight pictures in `docs/designs/mockups/yexun-day/` (overview light and dark, device, risks, wall, sign-in, phone, mark).
- **Changed**: the mark keeps the moon and the lamp, is thicker with rounded tips, and is lit by the lamp. Six files in `docs/designs/assets/`: hero, standard, small, light, light small and tab icon.
- **Changed**: merged with a second design proposal, `docs/designs/mockups/yexun-final.html` and its pictures now lead: side drawer, status and role filters, up to three risks per device, one port panel rule for stacks and chassis, backup status per night with line-by-line comparison, own mockups for history, collection and backups, bottom bar on phones, and a sign-in page refined from the live one. `/wall` and slogans are dropped.
- **Added**: the remaining pages and states, checked against the code: whole device page with what is open by default, holds, Q&A, accounts, architecture, every collection stage state, every AI commentary state, first and size-only backup changes, baseline checks, past dates, viewer accounts without any download. 75 pictures (WebP), index in `docs/designs/mockups/yexun-final/README.md`.
- **Changed after the independent review**: a hold belongs to one device and one risk, so holding one of two risks keeps the device pending; search covers vendor, role and model; the management address stays on narrow windows and phones; history switches between 30 and 90 nights; figures without a data source are gone (archive total, hold times, stage times on past dates).
- **Open for later tickets**: physical port counts for the ports-in-use column; nightly history of a single risk needs a read-only query; the commentary prompt still repeats the risk text; `archmap.ts` still names the gate code.
- **Docs**: `PRODUCT.md` D7 (wall), D8 (theme) and D9 (fonts) and the brand, wall and sign-in documents say what the new design replaces and that it is not built yet.
- **Boundary**: documents and pictures only. No change to `frontend/`, `src/`, `deploy/` or `frontend/public/favicon.svg`; the live cockpit looks the same.
- **Verified**: no address outside the documentation range and no real device name, address or note in the files (checked against the local inventory) or the pictures (looked at one by one); full pytest (1502 passed, 37 skipped on macOS), pyright, Markdown lint; 420 combinations of page, state and width without script errors, clipped text or sideways scroll.

### LAN-239: Revert cockpit v2 (2026-12-23)

- **Changed**: `d6226e1` (LAN-238) is reverted: pages, wall, sign-in and gate pages, styles, fonts, `frontend/dist`, tests and documents are back to `98906ab`. The owner used v2 on aiom and found it cluttered and too thin; a new redesign plan follows.
- **Back again**: a collected night without a report shows devices as 正常 (v2 showed 未判定). The other v2 fixes (empty-data notes, no sideways table scroll, sign-in contrast) go with it.
- **Boundary**: revert only, no new design or fix. The LAN-238 entry below stays as history. On aiom since 2026-12-23 (`21080ee`; rollback `d6226e1`).
- **Verified**: tree identical to `98906ab` apart from `CHANGELOG.md` and `PROGRESS.md`; full pytest (1502 passed, 37 skipped on macOS), pyright, Markdown lint, frontend tests (100), `npm run build` with no change to `frontend/dist`.

### LAN-238: Cockpit v2, every page redrawn around one night (2026-12-23)

- **Changed**: 总览 and 风险台账 are one page, 今日: one line per problem grouped by new / continuing / over two weeks / not collected / held / resolved / P3, one stroke per night for 30 nights, details in the side panel. The other pages are 设备, 历史, 配置 and 采集; 挂起清单, 账号与审计 and 关于夜巡 move to the menu; 问答 opens as a side panel on any page. Old addresses redirect.
- **Added**: page headers drawn from the night's data (one storey per device, moon phase = healthy share; checked with 22 and 240 devices). Light and dark themes follow the system and can be fixed in the menu.
- **Changed**: wall `/wall` redrawn with the same keys and `lock=1`; 需要处理 groups by kind of problem. Sign-in, second-factor and gate pages redrawn without script; the gate wording that `publish_demo.py` checks is unchanged.
- **Fixed**: a collected night without a report showed devices as 正常; it now shows 未判定. Empty data shows a note instead of empty charts. No table scrolls sideways at any width. Sign-in text passes AA on the dawn and day sky.
- **Removed**: the old pages and styles, and the bundled Noto Serif subsets (`build_yexun_fonts.py` now builds Yexun Mono only).
- **Docs**: `DESIGN.md`, `PRODUCT.md`, `docs/cockpit-guide.md` (also a Q&A source, old page names kept as aliases), `docs/designs/`, page names in the ops documents, README pictures; seven Q&A example questions with the new page names.
- **Boundary**: no change to the API, risk levels, scores, permissions, nightly batch or dependencies. On aiom since 2026-12-23. The aiom 503 page (nginx config) keeps the old look.
- **Verified**: full pytest (1504 passed, 37 skipped on macOS), pyright, Markdown lint, frontend tests (144), `npm run build`; screenshots in light and dark, with 22 and 240 devices, a night without a report, empty data and API errors. Not checked: Windows with 微软雅黑, a screen reader, saving against a live sign-in service.

### LAN-237: assist_run_acl.ps1 accepts the stored form of the grant (2026-12-21)

- **Fixed**: on aiom Task Scheduler stored the written `(A;;GRGX;;;<aionweb SID>)` as `(A;;0x1200a9;;;<aionweb SID>)` (the same read + execute rights). The check after writing compared the literal text, so `assist_run_acl.ps1` threw although the entry was stored, `register_aiom_tasks.ps1` exited 1, and every rerun rewrote the descriptor. Both forms now count as the grant: one `aionweb` entry in either form is "unchanged" on a rerun, and the check after writing accepts either.
- **Boundary**: same single entry on `\AI-OM-assist` only; no other task, folder, file or password. `-Remove` unchanged. The deployment of 2026-12-21 (`1a1a532`) already holds the right; this change only stops the false failure.
- **Verified**: new test in `tests/test_lan237_assist_run.py` (fails on the old script); the new check run read-only with PowerShell 5.1 on aiom against the live descriptor: rerun "unchanged", check after writing passes. Full pytest, pyright, Markdown lint.

### LAN-237: AI-OM-assist runs daily at 13:00, with an administrator's run button (2026-12-21)

- **Changed**: `AI-OM-assist` runs once a day at 13:00 (was 03:00), time limit 2 hours (was 5), wait for the nightly batch at most 30 minutes (was 180; at 13:00 the batch is long over, only a hand start can meet it). The 02:30 batch is untouched.
- **Added**: the pass probes the model host first. Offline is a skip (`run-state.json` result 「跳过（模型机离线）」), the day's inputs are still queued, nothing is retried that day, queued items wait for a hand start or the next 13:00. An empty queue with the host offline is a skip too.
- **Added**: `assist/run.lock` (kernel file lock, held for the whole pass) keeps the scheduled and the hand start apart; the second logs `outcome=already_running` and leaves the first one's state alone. `assist/run-state.json` (running / finished, result success | skipped | failed, reason) is written by the pass only. A state that says running while `run.lock` opens (the run died) reads as failed (interrupted) at once; when the lock cannot be asked (access denied, no lock file), after 2 hours. `disabled` and `batch_not_finished` now leave a state too.
- **Added**: overview 「AI 解读运行」 bar for administrators (not read-only accounts, gate-code mode, demo or local start): last run time and result, button 「立即执行」 (greyed while running, polls every 5 s while visible). `GET /api/auth/assist-run`, `POST /api/auth/assist-run-start` (409 busy / offline / disabled, 503, 403 for viewers, 400 cross-site). Offline is answered at once without starting anything. Every press is audited (`assist_run`), refusals too.
- **Added**: `deploy/aiom/assist_run_acl.ps1`: gives `aionweb` read + execute on the `\AI-OM-assist` task's security descriptor only (idempotent, `-Remove` rolls back), called by `register_aiom_tasks.ps1` after it registers the task and by `setup_aion_web.ps1`. The web process starts the task with a fixed `schtasks.exe /run /tn AI-OM-assist` (`shell=False`); it reads `config/settings.yaml` and `GET /models` without the token. No new write access under `config\`; the new step touches no password, but deploying reruns `register_aiom_tasks.ps1`, which rotates the `aiomsvc` password once as before.
- **Fixed** (CI): the page's lock probe opens `run.lock` with `CreateFileW` (`GENERIC_READ`, all share flags, `OPEN_EXISTING`, handle closed at once; `aion.recovery.lock.probe_open_error`) and only `ERROR_SHARING_VIOLATION` (32) reads as running. Python `open()` raises `PermissionError` without `winerror` on Windows, so a held lock read as free.
- **Changed**: `tests/test_lan190_assist.py` lets `auth/assist_run.py` (sign-in service) import `aion.assist`; nothing else outside `aion.assist` may.
- **Boundary**: scores, health rate, report text and the nightly chain do not read any of this. Not deployed; deploy and rollback in `docs/ops-migrate-gw-to-vm.md`.
- **Verified**: `tests/test_lan237_assist_run.py`, frontend `assistRun.test.mjs`, full pytest, pyright, Markdown lint, `npm run build`; screenshots at 500, 900, 1440 and 1920 px for idle/success, running, skipped and failed. Not verified on aiom: see the PR.

### LAN-230: Administrators suspend a risk from the cockpit (2026-12-20)

- **Added**: on the overview, an administrator sees 「挂起」 on a P0–P2 card (hover, keyboard or touch), on its change row, and when the device is open. The dialog asks for a reason (等备件 / 已报修 / 接受风险 / 其他), a review date and a note. Saving moves that row into 「已挂起」.
- **Added**: page 09 挂起清单 at `/deck/holds` lists device, problem, reason, review date, note, operator and registration date, and can change the date, the note, or restore early. Viewers see no entry. The sign-in service returns 403; no session stays 401.
- **Added**: writes go to `config/holds/risk-holds.yaml` through `/api/auth/hold-suspend`, `hold-update` and `hold-restore`. An older `config/risk-holds.yaml` is still read; the first web save writes the new file and leaves the old one. The file is checked first, copied aside under `config/holds/` (20 newest), then replaced. On aiom, `aionweb` may modify only `config\holds\`.
- **Changed** (review): the server sets the registration date to today. The review date must be after today and within a year. Comments, extra keys, or a note over 200 characters in the new file are left for a person (409); a web save drops comments. Dates are unquoted YAML dates, indented like the sample. A busy replace is retried, then 503. An unreadable inventory does not mark every row as unknown. A file that does not parse is shown and left untouched. Hand edits of a valid file still load, including the older four reasons.
- **Fixed**: a `#` inside a note, such as 机柜#3, is not a comment, so the next save still works. A `#` after a space is, including in `it's ok # 备注`. Comments in the old `config/risk-holds.yaml` do not block the first save. The sample has no comments, because a web-saved file cannot contain any. Once both files exist, the hold list says the old file is retired.
- **Added**: suspend, change and restore are audited (`hold_created`, `hold_updated`, `hold_restored`) with the operator and the before/after text.
- **Boundary**: display only. Health rate, risk level, scores, the report and nightly do not read the list. On the review date the risk is prominent again. No new dependency. Cockpit `GET /api/` stays read-only.
- **Verified**: `tests/test_lan230_hold_writes.py`, frontend tests, full pytest, pyright, Markdown lint, `npm run build`; screenshots at 500, 1440, 1920 and 2560 px.

### LAN-232: README, status board and ops docs match current main (2026-12-20)

- **Changed**: `README.md` / `README.zh-CN.md`: schedule is one sequential nightly batch; access is personal accounts (access code kept for the demo and as rollback); cockpit modules add Q&A and accounts / audit; `src/aion/auth/`, `src/aion/assist/` and `docs/accounts.md` listed; test count "about 1,400".
- **Changed**: `SECURITY.md`, `docs/cockpit-guide.md`, `docs/ops-migrate-gw-to-vm.md`, `docs/ops-windows-cockpit.md`, `docs/ops-windows-cleanup-schedule.md`, `docs/assist.md`: personal-account sign-in, Q&A by account, `aionqa` account row, 8770 bound to loopback, collection scope per profile, `AI-OM-assist` as the task after the nightly batch (LAN-228).
- **Boundary**: documentation only; no code, tests, config or CI.
- **Verified**: Markdown lint, full pytest, pyright.

### LAN-231: Tests for account sign-in and read-only downloads (2026-12-20)

- **Added**: `tests/test_auth_coverage.py`: password hashes (two salts, empty password, tampered and damaged hashes), the second-factor switch (unconfirmed secret, missing / wrong / expired / early codes), what ends an administrator's download right (demoted, disabled, signed out, idle), and a guard that lists every way the code hands out files.
- **Added**: `TestRealCockpitDownloads` in `tests/test_lan218_web_stack.py`: real nginx (accounts template), sign-in service and cockpit API on a fake data root; a read-only account gets 401 / 403 for every export and every odd spelling of its address, an administrator gets the file. The `stack` fixture takes a replaceable `backend`.
- **Changed**: the three damaged-hash tests were `expectedFailure` while `verify_password` raised; they pass as plain tests since LAN-229.
- **Boundary**: tests only; no product code, docs or CI change.
- **Verified**: full pytest, pyright; CI `tests` and `web-stack`.

### LAN-229: Three small bugs from the 2026-12-19 code review (2026-12-20)

- **Fixed**: Q&A read 「一周一共」「这一周三台」 as Monday / Wednesday and answered from the wrong day; 「周 / 星期」 after 一、两、几、每、半 or a digit is no longer a weekday (review H1).
- **Fixed**: Q&A redaction missed 「密码改成 / 设为 / 换成 X」 and hid `read` instead of the value in `community read X`; read / write / simple / cipher are skipped before the value (review M3).
- **Fixed**: `verify_password` raised `TypeError` / `OverflowError` for a damaged stored hash (negative or huge cost, non-ASCII digest), dropping the sign-in connection; it now returns false (review L9).
- **Boundary**: other review findings need the owner's call and are not in this change. PR #251's three `expectedFailure` tests for L9 pass after this fix and must lose their markers.
- **Verified**: `tests/test_lan229_review_fixes.py`, full pytest, pyright.

### LAN-228: Model side-commentary once a day after the nightly batch (2026-12-20)

- **Changed**: `AI-OM-assist` starts once a day at 03:00 (was every 30 minutes 08:00–22:00, which kept the model loaded on the model host all day). `run_assist.py` waits until that day's batch has finished (registration `exit=` / `skip=lock` line, or the sequential run's `end` line) and both nightly locks are free, at most `--wait-minutes` (180), then works through the queue once; `outcome=batch_not_finished` if the batch does not finish in time. `--no-wait` for a hand-started rerun.
- **Changed**: queue budget 20 → 60 minutes; task limit 25 minutes → 5 hours; no repetition, a missed 03:00 start is not caught up. The 08:00–22:00 window and `--force-window` are gone.
- **Added**: `src/aion/assist/schedule.py` (read-only "batch finished" check).
- **Docs**: `AGENTS.md` Hard Rule wording, `docs/assist.md`, `docs/cockpit-guide.md`, READMEs, architecture page text.
- **Boundary**: nightly stages, report and registration still never call the model; Q&A unchanged (its status probe is `GET /v1/models`, which LM Studio answers without loading a model). Needs a re-registration of `AI-OM-assist` on aiom.
- **Verified**: `tests/test_lan228_assist_daily.py`, full pytest, pyright, Markdown lint, frontend tests and `npm run build`.

### LAN-227: Risk cards on the overview (2026-12-19)

- **Changed**: the block grid in the overview's brief is now small cards grouped by new, under 14 days, 14 days and more, held and resolved. Each card says severity, problem, device and days; before, it said only severity and problem.
- **Changed**: new risks get a light tint and a thin coloured border instead of a solid fill; long-running, held and resolved ones step back. Group titles replace the legend. At most 8 cards per group; the list beside them keeps every row.
- **Added**: `shortHosts` drops the shared start of long hostnames, never so far that two devices look alike; the full name is in the tooltip and the accessible name.
- **Docs**: `DESIGN.md` has the risk card rule.
- **Boundary**: display only; grouping, counts, risk level, health rate and the change list unchanged.
- **Verified**: frontend tests, full pytest, pyright, `npm run build`; screenshots at 500, 1440, 1920 and 2560 px, and a day with many new risks.

### LAN-226: Readable device names on the overview (2026-12-19)

- **Changed**: where the model wrote an inventory device id (`dev-06`) in its briefing, log triage or fault guidance text, the cockpit shows the hostname. Whole ids of this inventory only; the result file keeps the model's words.
- **Changed**: long hostnames in the overview's risk rows wrap instead of being cut off, so switches with the same prefix can be told apart.
- **Boundary**: display only (`assist_view.py`, one style); prompts, checks, result files, risk level and health rate unchanged.
- **Verified**: `tests/test_lan226_assist_names.py`, full pytest, pyright, frontend tests, `npm run build`; screenshots with long names at 500, 1440, 1920 and 2560 px.

### LAN-225: No blank window after an upgrade (2026-12-19)

- **Fixed**: a tab opened before an upgrade went blank when it moved to another page, because the old page file was gone (404); the same happened when the session had ended. The tab now reloads itself once and gets the new version, or the sign-in page.
- **Added**: if that fails again within a minute, or a page fails to draw, a short note offers 「重新加载」 and 「返回总览」 instead of a blank window. Never a reload loop.
- **Boundary**: frontend only (`lib/lazyload.ts`, `PageGuard.tsx`); sign-in, nginx and nightly unchanged. Found while checking the owner's report of a page that did not open; aiom itself was up, and what the owner saw is not confirmed.
- **Verified**: `frontend/tests/lazyload.test.mjs`, full pytest, pyright, `npm run build`; a page file removed and put back in a browser.

### LAN-224: AI commentary open by default on the overview (2026-12-19)

- **Changed**: the overview's AI commentary is open instead of one line (owner decision, replaces that part of LAN-220). The first sentence stands alone in bold, each device worth a look has its own line. Past about 250 px the text fades out with 「展开全部」.
- **Added**: device names are buttons that scroll to the device's first risk row and mark its rows for a moment, opening a folded group or the held list when the row is in there. A device without a listed row opens its drawer.
- **Added**: the suggested read-only commands sit in 「排查命令」, closed at first, each with a copy button and the note that the platform does not run them.
- **Boundary**: frontend only; still plain text under 「AI 解读 · 仅供参考」. Model, prompt, result files, risk level and health rate unchanged; no new dependency.
- **Verified**: frontend tests, full pytest, pyright, `npm run build`; screenshots at 500, 1440, 1920 and 2560 px; jumps, keyboard and copy checked in the browser.

### LAN-223: Hold list for known risks (2026-12-19)

- **Added**: `config/risk-holds.yaml` (kept on the machine, sample in the repository) folds a known risk on the overview until its review date, with reason, note and who registered it. The detail opens as a floating layer with 30 daily dots; held cells are hatched in the risk grid and the device cells.
- **Added**: `holds` in `GET /api/fleet`. A hold expires on its review date and ends for good once the device was collected and the problem was absent; a missing report or a failed collection is not a recovery. A new port in a held row keeps the row in sight that day.
- **Added**: a wrong entry is named on the overview and skipped, the others still work. `since` (registration date) is required, so a recurrence can be told from the old fault without writing state.
- **Boundary**: display only, no write interface. Risk level, health rate, scores, report and nightly do not read the list; a demo root never reads the real one.
- **Verified**: `tests/test_lan223_risk_holds.py`, frontend tests, full pytest, pyright, `npm run build`; screenshots at 500, 1440, 1920 and 2560 px.

### LAN-222: Glass on floating layers only, with a switch (2026-12-19)

- **Changed**: the top bar, tooltips and the device drawer share one glass style (`--glass*` in `tokens.css`: 78% opaque, 14 px blur); tooltip and drawer get an 8 px radius. Content cards keep 2 px and stay solid, the page background stays one plain colour.
- **Removed**: blur behind dialogs and the phone date picker, and on the phone tab bar, so at most three blurred layers are on screen.
- **Added**: 「关闭玻璃效果」 in the side rail and the phone menu, kept per browser. Glass is also opaque with reduced transparency, forced colours, or no `backdrop-filter` support.
- **Changed**: muted text on glass uses `--ink-2`, so it stays AA over the brightest content below.
- **Boundary**: frontend styling only; no animation on blur, no new dependency.
- **Verified**: `frontend/tests/glass.test.mjs` computes contrast from the tokens; full pytest, pyright, `npm run build`; screenshots at 500, 1440, 1920 and 2560 px; switch checked in the browser.

### LAN-221: Device health cells and 30-day calendar on the overview (2026-12-19)

- **Changed**: the right column replaces the 30-day sparkline with one cell per device, grouped by role and worst first (click opens the device), and a calendar of the last 30 days with weeks from Monday (click picks the day). The change in points names the day it is compared with.
- **Added**: a day without a report stays on the calendar as an outlined cell; `--heat-1` to `--heat-5` colour steps (90, 75, 65 and 55 percent), quiet when healthy.
- **Boundary**: frontend only (`lib/health.ts`, `HealthPanel.tsx`). Health rate and device status are read as they are, not recomputed; no chart library.
- **Verified**: `frontend/tests/health.test.mjs` (month boundary, missing days, 30-day cap, colour bounds, every device kept), full pytest, pyright, `npm run build`; screenshots at 500, 1440, 1920 and 2560 px.

### LAN-220: Overview grouped by what changed today (2026-12-19)

- **Changed**: the middle column lists every P0–P2 row (was the first 5), grouped as new, continuing under 14 days, continuing 14 days or more, and resolved. Only new rows carry the severity colour; known rows keep an outline badge, the day count in small type and four age ticks.
- **Changed**: the left column shows three figures (devices inspected, risk rows and devices, new and resolved) and a grid with one cell per risk row. The AI commentary is one line until opened.
- **Fixed**: all of these count risk rows. `trend.counts` counts device + problem + port, so its "new 9 / resolved 3" could not be read against "12 risks"; the B2 panel, which still uses it, now says so.
- **Added**: a continuing row says how many of its ports are new today; a risk gone from a device that was not collected is listed as unconfirmed, not as resolved.
- **Boundary**: frontend only (`lib/changes.ts`, `DayChanges.tsx`). Risk level, health rate, scores and the report are unchanged; no new dependency.
- **Verified**: `frontend/tests/changes.test.mjs`, full pytest, pyright, `npm run build`; screenshots at 500, 1280, 1440, 1920 and 2560 px; grouping checked against the 2026-12-19 production report.

### LAN-219: Personal accounts live on aiom (2026-12-18)

- **Changed**: the aiom cockpit signs people in by personal account. Deployed `884cfb1`; the owner created the first administrator.
- **Verified**: `switch_login.ps1` refused before an administrator existed, then accounts → gate → accounts, each checked; nginx on aiom accepts the template; gate code file unchanged; nothing is served without signing in.
- **Accepted** (2026-12-19): the owner checked an administrator and a viewer account; the first nightly after the switch finished with result 0.
- **Boundary**: documentation only in the repository. Gate code and Q&A passcode are kept for rollback; RADIUS is off.

### LAN-218: Roles on downloads and Q&A, sign-in switch for aiom (2026-12-18)

- **Added**: `deploy/aiom/nginx-aion-aiom-accounts.conf`: personal accounts; all of `/export/` for administrators only, audited.
- **Added**: `deploy/aiom/switch_login.ps1 -Mode accounts|gate`: changes nothing unless the wanted service answers and `nginx -t` passes; puts the old file back when the cockpit does not answer as expected.
- **Changed**: with accounts, the Q&A service asks the sign-in service about the visitor's session instead of a passcode; records name who asked, and answers are only shown to them. With the access code the passcode stays.
- **Changed**: `setup_aion_web.ps1` also runs `AION-web-auth` (8770) and keeps the sign-in that is in use.
- **CI**: job `web-stack` runs both templates in a real nginx on Linux in front of the real sign-in services.
- **Boundary**: nothing deployed; production still uses the access code. The PowerShell scripts were not run on aiom.
- **Verified**: `tests/test_lan218_web_stack.py`, `tests/test_lan208_qa_service.py`, full pytest, pyright, `npm test`.

### LAN-217: Accounts and audit page, no downloads for viewers (2026-12-18)

- **Added**: `/api/auth/*` on the sign-in service (`src/aion/auth/api.py`): own identity for everybody signed in; accounts and audit for administrators. Role, origin and content type are checked on the server for every request.
- **Added**: cockpit page 08 账号与审计 (administrators only): create, edit, reset password or second factor, unlock, sign out, delete; audit by person and event.
- **Changed**: a viewer sees no download link anywhere in the cockpit; the name of the person signed in is shown, with links to the own password and second factor.
- **Boundary**: the page follows the proxy header `X-Aion-Gate: accounts`, which nothing sends before LAN-218; demo, local start and the gate code look the same as before. An administrator cannot weaken or delete the own account here.
- **Verified**: `tests/test_lan217_accounts_api.py`, `frontend/tests/accounts.test.mjs`, full pytest, pyright; signed in as administrator and viewer on sample data at 1440 and 375 px.

### LAN-216: RADIUS sign-in, off by default (2026-12-18)

- **Added**: `src/aion/auth/radius.py` — RADIUS PAP client with the standard library; signs every request, checks every reply and by default refuses replies without Message-Authenticator (CVE-2024-3596).
- **Added**: `manage_accounts.py` commands `radius-set`, `radius-secret`, `radius-test`, `radius-on`, `radius-off`, `radius-show`; RADIUS goes on only after a successful test sign-in, and the shared secret is typed at a prompt.
- **Changed**: for accounts marked RADIUS the server decides; their local password works only when no server replies, and that is audited. Local accounts never depend on the server.
- **Boundary**: off until the owner turns it on; no AAA server touched, not deployed, no TACACS+, no dependency.
- **Verified**: `tests/test_lan216_radius.py` (RFC 2865 example packets, loopback server: accept, reject, silence, forged and unsigned replies); full pytest, pyright, markdown lint. Not tried against the real AAA platform.

### LAN-215: Sign-in service and pages for personal accounts (2026-12-18)

- **Added**: `scripts/serve_auth.py` — threaded loopback service on 8770 with the access gate's `/_gate/` addresses, so nginx can switch between the two by upstream. Checks for nginx: signed in, administrator, download (administrators only, audited either way), Q&A switch.
- **Added**: sign-in, forced and voluntary password change, and second-factor pages in the gate page's look; no script, no outside resource.
- **Added**: second factor (TOTP, RFC 6238) with the standard library; a code works once, and wrong codes count towards the account lock even when the password is known.
- **Changed**: `gate.py` shares its page frame (`page_shell`); the gate page itself is the same.
- **Boundary**: nothing uses the service yet (nginx follows in LAN-218); not deployed; no dependency.
- **Verified**: `tests/test_lan215_auth_service.py` (RFC 6238 vectors, cross-site posts, roles, slow sign-in does not block others); full pytest, pyright, markdown lint; pages checked at desktop and phone width.

### LAN-214: Account core for personal cockpit sign-in (2026-12-18)

- **Added**: `src/aion/auth/` — accounts, sessions, lockout and audit in one SQLite file, stdlib only. scrypt passwords (12 characters or more), lock after 5 wrong attempts for 15 minutes, address pause after 20 in an hour, sessions of 8 hours at most and 2 hours idle.
- **Added**: `scripts/manage_accounts.py` — first administrator and recovery (password, lock, second factor); passwords only at an interactive prompt.
- **Added**: `docs/accounts.md` with the rules and roles (owner decision: viewers download nothing).
- **Boundary**: no service, page or nginx change yet; the access gate and the Q&A passcode work as before; not deployed; no dependency.
- **Verified**: `tests/test_lan214_auth_core.py` (parallel guesses, last administrator, sessions ended at once, no secret in audit or file); full pytest, pyright, markdown lint.

### LAN-212: Small fixes across the cockpit pages and docs (2026-12-18)

- **Fixed**: nightly stages after basic no longer show the old fixed clock times (03:30 / 04:00 / 04:15); the overview track and `/wall` show the recorded start, or 「随后」.
- **Fixed**: long error counts ran out of the fleet table column; stacked bars drew the axis as 1, 1, 0 for small counts; 「ok OK」 in the run table; baseline section numbered 03 without a 02; Gantt clock labels overlapped on phones.
- **Changed**: one wording for models on 采集作业 and `/wall` (nightly calls none; the cockpit uses only locally deployed, non-internet models); missed runs point to `docs/ops-windows-recovery.md`.
- **Docs**: sequential nightly in both READMEs, `PRODUCT.md`, the schedule guides and the README diagrams; fault cards and Q&A listed as done; keys `0`–`7`; no light theme; the cockpit opens on the overview (the entry and home pages are gone).
- **Boundary**: display text, styles and docs only; no API, nightly, gate or Q&A service change, no dependency.
- **Verified**: full pytest, pyright, frontend tests and build, markdown lint; sample-data screenshots from 390 to 2560 px.
- **Deployed**: LAN-211 and LAN-212 on aiom at `6500560`, outside the nightly; only `AION-qa-service` restarted (it reads the docs at start). Rollback commit: `b68a7ae`.

### LAN-211: Architecture page laid out again (2026-12-18)

- **Changed**: `06 系统架构` fills the deck at any width. `layoutMap(width)` spreads six stage columns left to right (现场 → 呈现), the file store is one tall box in the middle, and the local AI and cloud demo bands sit below. Text stays 14 px or larger for titles at 1440; the map and its detail strip fit one screen at 1920 × 1080.
- **Changed**: the line from the devices to the cockpit is drawn heavier; results go from `AI-OM-assist` (not the queue) to the commentary boxes, as the code does; stage bar in Chinese, without fixed times for the sequential nightly.
- **Added**: N05 门禁 + nginx, the gate every request on aiom passes; stage cards instead of a side-scrolling map below 1240 px.
- **Fixed**: subtitles ran out of their boxes; the inventory path was `docs/` (it is `config/`); the Q&A service had no facts.
- **Boundary**: frontend and user guide only; no API, nightly, gate or Q&A change, no dependency.
- **Verified**: `frontend/tests/archmap.test.mjs` (no overlaps, no line through a box, only the demo export crosses other lines); screenshots at 390 / 1100 / 1280 / 1440 / 1920 / 2560; full pytest, pyright, markdown lint, build.

### LAN-210: Cockpit Q&A on aiom (2026-12-18)

- **Fixed**: `setup_qa.ps1` gives `llama-server.exe` a private VC++ runtime (14.40+, copied from Edge on the same machine, Microsoft signature checked). aiom has 14.29, on which current llama.cpp builds crash at start; the system runtime is not changed.
- **Deployed**: `main` at `bdd8d6a`, the nginx `/api/qa/` locations, tasks `AION-qa-embed` and `AION-qa-service`, `assist.qa.enabled: true`. Rollback commit: `655e732`.
- **Boundary**: every question is refused until the owner sets the Q&A passcode. `AI-OM-*` tasks, the access gate and its code are unchanged.
- **Verified**: on aiom with a throwaway instance and passcode: four answered questions (8-32 s each), two refusals; CPU ranking and risk devices match that day's `analysis.json`. Cockpit, gate and loopback-only ports checked after each step.

### LAN-209: Cockpit page 07 问答 (2026-12-18)

- **Added**: `/deck/ask` — passcode form, question box with examples, progress (排队中 / 思考中) and distinct results (不回答 / 无数据 / 答不准 / 本地模型不在线), answers as plain text with sources, data day and the AI label.
- **Added**: Q&A service on the architecture map (N26) with its paths to the cockpit, the file store and the model host.
- **Changed**: eight tabs on the phone bar; rail shows `MODEL LOCAL` outside the demo; the map says `NO MODEL IN NIGHTLY`.
- **Boundary**: without the Q&A service (demo, local cockpit) the page says it is unavailable; other pages do not call it.
- **Verified**: real run on the sample data root with the Q&A service, the embedding server and the local model; `frontend/tests/ask.test.mjs`; full pytest, pyright, build.

### LAN-208: Cockpit Q&A service with its own passcode (2026-12-18)

- **Added**: `scripts/serve_qa.py` — loopback service on 8769 (`/api/qa/*`): passcode session, bounded question line, one worker, polling for the answer. Off unless `assist.qa.enabled`; refuses every question until a passcode is set.
- **Added**: `aion.assist.channel` — one model request at a time across the daytime queue and the Q&A service; a waiting question goes before the queue's next item.
- **Added**: local question records under `assist/qa/records`, removed after 30 days; nginx routes; `AION-qa-service` in `deploy/aiom/setup_qa.ps1`.
- **Changed**: `run_assist` takes the shared channel for each item; new outcome `qa_busy` when it waited 3 minutes (the item stays queued).
- **Boundary**: the read-only cockpit API, the access gate's behavior and the nightly tasks are unchanged. Not deployed yet (LAN-210).
- **Verified**: `tests/test_lan208_qa_service.py`; full pytest, pyright, markdown lint.

### LAN-207: Q&A router with a local embedding model (2026-12-18)

- **Added**: `EmbeddingRouter` (bge-small-zh-v1.5 vectors from a loopback llama-server plus character similarity) with the character-only router as fallback; `assist.qa.embedding_url` setting, loopback only; `scripts/eval_qa_router.py`.
- **Added**: `deploy/aiom/setup_qa.ps1` — checks the SHA-256 of the copied llama.cpp build and model, then registers `AION-qa-embed` under its own non-admin account `aionqa` (127.0.0.1:8768, 2 threads, low priority). Not run on aiom yet (LAN-210).
- **Changed**: 136 questions written by the local model and labelled by hand joined the labelled set; more router examples.
- **Boundary**: no Python dependency added; existing `AION-web-*` and `AI-OM-*` tasks untouched.
- **Verified**: holdout 165 questions: in-scope passed 96.8%, out-of-scope refused 97.2% (fallback 98.9% / 91.7%); `tests/test_lan207_qa_router.py`; full pytest, pyright, markdown lint.

### LAN-206: Cockpit Q&A core: rules, lookups, checked answers (2026-12-18)

- **Added**: `src/aion/assist/qa/` — rule refusals and secret redaction, a stdlib similarity router (`examples.json`), BM25 search over the repository documents, summary-level device lookups through the cockpit read models, and one model call through `run_use_case` with Q&A checks (cited ids exist, commands only for looked-up devices, no blame).
- **Added**: `scripts/ask.py` (`--dry-run` shows the material and sends nothing); `docs/cockpit-guide.md`, a user guide for the cockpit pages and the design reasons, also the first Q&A source.
- **Boundary**: command line only, no service or page yet. No material found means 「无数据」 without a model call; cloud hosts and public addresses are refused; nightly batch, report and cockpit API unchanged.
- **Verified**: `tests/test_lan206_qa.py`; full pytest, pyright, markdown lint; 7 questions on a sample root with the local ornith model answered or reported no data correctly, 5–19 s each.

### LAN-205: Cockpit Q&A rules, scope and labelled questions; dependency rule (2026-12-18)

- **Changed (rules)**: the cockpit calls no external model and only uses locally deployed, non-internet models (`AGENTS.md` Hard Rules 「驾驶舱问答」, `PROJECT.md`). The read-only API still calls no model; Q&A will be a separate loopback service.
- **Changed (rules)**: the blanket "no new dependencies" ban is replaced by a five-point review (license, maintenance, known vulnerabilities, pinned version, offline install on aiom) in `AGENTS.md` / `docs/conventions.md` / `CONTRIBUTING.md`. Netmiko and ntc-templates stay out.
- **Added**: `docs/assist.md` 「问答」: answer / refuse scope, processing order, data level, access limits; `tests/fixtures/assist/qa_questions.json` with calibration and holdout questions per category, guarded by `tests/test_lan205_qa_questions.py`.
- **Changed (docs)**: PROGRESS commit hashes for LAN-197 / 200 / 204 filled in.
- **Boundary**: documentation and test data only; nightly batch, report, registration still call no model; cloud hosts stay off.

### LAN-204: Log triage answer budget 16000, model host context 32K (2026-12-18)

- **Fixed**: after LAN-203 the 12-18 rerun sent 4856 prompt tokens and still hit `answer cut off at max_tokens`; the model was still thinking after ~2 minutes (no "Done reasoning"), so the 8000-token answer budget, not the input, was the limit.
- **Changed**: `src/aion/assist/logs.py` `ANSWER_TOKENS = 16000` (was 8000). `docs/assist.md`: log triage needs a host context of at least 32K and `timeout_s` ~600.
- **Changed (ops)**: dev Mac LM Studio reloaded with `--context-length 32768` under the same identifier (still bound to the ZeroTier address only); aiom `assist` `timeout_s` 300 → 600 (local config, backed up).
- **Boundary**: log triage answer limit only; other use cases, checks, nightly batch and report unchanged.
- **Verified**: new test that worst-case input plus `ANSWER_TOKENS` stays under 32K; full pytest, pyright, markdown lint; aiom 12-18 rerun after deploy (see PR).

### LAN-203: Log triage input fits the model context (2026-12-18)

- **Fixed**: aiom `2026-12-18_log_triage_day` failed 3 times with `answer cut off at max_tokens`: every day filled all 60 examples (~17k chars, ~8.6k tokens), which with the 8000-token answer budget overflows a 16k context on a thinking model.
- **Changed**: `src/aion/assist/logs.py` caps the serialized input at `INPUT_CHARS = 9000`, taking examples round-robin across devices, most frequent pattern first; the input carries `omitted` (patterns not sent) and the prompt says not to guess them. Prompt version `logs-v2`.
- **Boundary**: daytime log triage input only; checks, answer schema, `max_tokens`, nightly batch, report, risks and alarm rules unchanged. The failed 12-18 item stays failed (same item id); the next day queues under `logs-v2`.
- **Verified**: new budget / coverage / `omitted` tests in `tests/test_lan193_logs.py`; on aiom data for 12-16..12-18 the input is ~8.7k chars covering 20–21 devices (was ~10); full pytest, pyright, markdown lint.

### LAN-202: Delete the never-registered recovery coordinator (2026-12-18)

- **Removed**: `src/aion/recovery/coordinator.py`, `run.py`, `probe.py`, `scripts/recovery_check.py`, `scripts/run_recovery_check.ps1`, `config/recovery.example.yaml`, the coordinator / probe tests (LAN-130, LAN-172 probe config) and the unused `coordinator_lock_path`. Owner confirmed after the LAN-201 decision not to build it.
- **Kept**: `aion.recovery.state` (cockpit pipeline strip) and `aion.recovery.lock` (nightly wrappers, `run_nightly.ps1`, daytime assist); their lock, completion-check and wrapper tests stay in `tests/test_lan130_recovery.py`.
- **Changed**: `.gitignore` drops `config/recovery.yaml`, adds `/assist/` (daytime queue) and `config/settings.yaml.bak*`; module docstrings and `docs/ops-windows-recovery.md` no longer describe a coordinator.
- **Boundary**: no change to the nightly wrappers, lock paths, cockpit output or assist behaviour.
- **Verified**: full pytest, pyright, markdown lint; `git grep` finds no reference to the deleted modules outside the archive and CHANGELOG.

### LAN-201: Honest AI source line, model display name, assist band on the architecture map (2026-12-18)

- **Fixed**: the overview brief said 「规则引擎 · 不调用模型」 under a model commentary. With an answer shown the line now reads 「规则研判 + <显示名>解读」; without one it stays the rule-engine line (`briefSource` in `frontend/src/lib/assist.ts`).
- **Added**: `assist.hosts.<name>.display_name` (default 「本地模型」, 1–24 printable chars). The daytime task writes `model_labels` into `assist/status.json`; `/api/assist` maps each answer's provenance host to it and never returns the model file name.
- **Changed**: architecture map gains a DAYTIME AI band (本地模型, AI-OM-assist, 离线队列, 简报解读, 故障指导卡片) and an ASSIST phase; scheduler / lock nodes describe the sequential nightly; the recovery coordinator node and the "standby" style are gone.
- **Changed (docs)**: recovery coordinator (LAN-130) will not be built; `docs/ops-windows-recovery.md` rewritten as the manual-recovery doc with the reasons; schedule docs, `docs/conventions.md`, PROGRESS §3 follow. Coordinator-only code removal is LAN-202 (owner to confirm).
- **Boundary**: no change to queue logic, prompts, checks, risks, report or nightly batch; not deployed to aiom.
- **Verified**: `tests/test_lan201_assist_label.py`, updated briefing test (no file name in `/api/assist`), frontend tests (source line, map ids / edges), full pytest, pyright, markdown lint, `npm run build`; pages checked on a local sample root.

### LAN-199 deploy: daytime model side-commentary live on aiom (2026-12-18)

- **Fixed**: `deploy/aiom/setup_aiomsvc.ps1` grants aiomsvc modify on `assist/` (queue + `status.json`, LAN-191) like `data` / `reports` / `logs` / `temp`; the program root is read-only, so the first run on aiom failed with `PermissionError`.
- **Changed (ops)**: aiom `config/settings.yaml` gains the `assist` section (dev Mac, `personal`, summary + log, `response_format: prompt`); LM Studio on the Mac requires a token and listens only on its ZeroTier address. `docs/assist.md` notes where the new LM Studio UI keeps these options.
- **Boundary**: nightly batch, `-EnableAssist` switch, risks and report untouched; config-level use cases stay skipped (personal host).
- **Verified**: from aiom `/v1/models` 200 with token, 401 without; manual `AI-OM-assist` run `enqueued=12 done=11 retried=1`; `/api/assist` shows the briefing and 10 fault cards (read-only `display` commands). Rollback: restore `settings.yaml.bak-assist-20261218`, `register_aiom_tasks.ps1 -DisableAssist`.

### LAN-199 review fix: fault card only for the risk as it is that day (2026-12-16)

- **Fixed**: `/api/assist` `fault_guides` took the newest item with the risk's key, whatever risk content it was made for. A risk that changed while the daytime task had not run that day, or changed back (A, B, A: A's hash was seen, so nothing new is queued), got another content's card labelled 「风险未变」. The cockpit now takes the newest item whose level and problem text (kept answer's `risk`, or the queued input) match the day's row; a failed / expired item (input dropped) counts only on its own day; no match → no card.
- **Fixed**: with two rows for one device + code, the card is matched to the worse row, as the queue builder chooses it (before: the first row in file order).
- **Boundary**: cockpit read side only; queue, prompt, checks, risks, report and nightly batch unchanged; not deployed.
- **Verified**: `tests/test_lan199_fault_guide.py` new cases (the A/B/A case fails without the fix); full pytest, pyright, markdown lint. Real-model eval on the dev Mac (ornith 1.5 35B, `response_format: prompt`): sample root 7/7 (NTP), sample copy with four invented rule-engine risks (fan, optical Rx low, CPU, port down) 21/21, mean 15 s.

### LAN-199: Fault guidance cards on the risk ledger (2026-12-15)

- **Added**: `aion.assist.fault_guide` use case (summary level, pseudonymized, `fault-guide-v1`): one queue item per risk row of the day's `analysis.json` (worst first, at most 10, one per device + code). Input is the rule engine's own text for that risk plus the device model; no hostname, address, raw alarm text or date, so an unchanged risk is explained once.
- **Added**: answer = possible causes, troubleshooting steps, up to 5 read-only commands. Extra checks on top of the common ones: causes / steps not empty, commands only for the risk's device, no restart / reset / delete / config-change advice; numbers (port and slot numbers too) must be in the input.
- **Added**: cockpit `/api/assist` `fault_guides` keyed by `<device_id>::<code>` (newest card on or before the day); 风险台账 rows show a 「故障指导」 chip and, when expanded, the card under 「AI 解读 · 仅供参考 · 模型名」 as plain text, with "commands are run by a person, not the platform".
- **Changed**: `eval_assist.py` runs the 3 worst risks per day for this use case (`Registered.eval_entries`); rows carry `key`, `--compare` matches per risk.
- **Boundary**: daytime task only (registered disabled on aiom, not deployed); no change to risks, levels, health rate, report, nightly batch or device commands.
- **Verified**: `tests/test_lan199_fault_guide.py` with recorded fake answers (kept card, five rejected answer kinds, once-per-unchanged-risk, eval); frontend tests and build; full pytest, pyright, markdown lint; card checked in a local cockpit on a sample root.

### LAN-200: Current Linear milestone is Phase 7 (2026-12-15)

- **Changed (docs)**: `docs/conventions.md` 「Linear 票据与 PR」 names `Phase 7 — 配置分析、故障指导与本地模型辅助` as the current milestone for new tickets (it still said Phase 6, closed 2026-12-13).
- **Changed (docs)**: PROGRESS §1 lists the next batch (LAN-199, LAN-198); the #210 row says it is on aiom since 2026-12-15.
- **Boundary**: documentation only; no code, collection, nightly batch or aiom change.
- **Verified**: markdown lint.

### LAN-197: CodeQL path-injection review, PROGRESS rows (2026-12-15)

- **Reviewed**: the 12 open CodeQL `py/path-injection` alerts (open since 2026-12-12) in `cockpit/api.py`, `backups.py`, `deck.py`. None is reachable: `/api/device/<id>` and the backup download accept only `[A-Za-z0-9_-]` ids (plus a `..` segment check on the unquoted path), the date is a parsed `date`, static files are resolved and must stay inside the resolved `frontend/dist`, and `open_backup_file` re-checks symlinks and the resolved path. All 12 dismissed on GitHub as false positives with the reason per alert.
- **Changed**: `assemble_device_dossier` / `assemble_device_trend` refuse an id outside `[A-Za-z0-9_-]` for direct callers (before, `..` made the trend read `data/<day>/../*.json`); `DEVICE_ID_RE` now lives in `deck.py`, `backups.py` re-exports it.
- **Added**: traversal tests: unsafe ids in the deck assemblers, encoded `..` / backslash device routes, static paths with encoded `..`, backslashes and a symlink out of `dist`.
- **Changed (docs)**: PROGRESS §2 rows for #209 and #210, LAN-187 commit `9b1fe31`; 35 older §2 rows moved to `docs/archive/progress-phase6.md` §9. The cert hook name in `ops-cloud-demo.md` was already fixed by #209.
- **Boundary**: no change to API responses for valid ids, collection, the nightly batch, report or aiom.
- **Verified**: the new deck test fails without the guard; full pytest, pyright, markdown lint.

### LAN-196: aiom switched to the sequential nightly batch (2026-12-14)

- **Changed**: aiom (owner-approved) runs `main` `37ef9a8`: cockpit upgraded (`setup_aion_web.ps1`), tasks re-registered with `-Test -Sequential`: `AI-OM-nightly` enabled at 02:30, the four stage tasks enabled without a trigger (manual reruns), `AI-OM-assist` disabled. Rollback: `-Fixed`.
- **Fixed**: `register_aiom_tasks.ps1` counted `@($null)` as one trigger. A rotation-only run (no switch) would have put the stage triggers back next to `AI-OM-nightly`; the summary line also printed `triggers=1` for trigger-less tasks.
- **Verified**: on aiom (PowerShell 5.1 and 7) a trigger-less stage task counts 0 with the fix, 1 without; `tests/test_lan196_nightly.py` guards the pattern. Cockpit: gate 200, `/api/days` 401 unauthenticated, `gate.json` unchanged, 8766 / 8767 on `127.0.0.1`, served `index.html` blob equals the repo's. `-Test`: registration exit 0 as `aiomsvc`; report exit 2 only because the scratch root has no data for the day.

### Phase 7 review fixes (LAN-195 follow-up, 2026-12-14)

- **Fixed**: queue: an item whose data level the current host does not take stays queued (and expires after 7 days) instead of failing for good with `level_refused` after an `assist.current` switch.
- **Fixed**: queue: an answer cut off at `max_tokens` no longer ends the run as `offline`; the host answered, so the next item goes on.
- **Fixed**: client: a dropped response (`http.client` errors such as `IncompleteRead`) is a transport error, not an uncaught exception out of `run_once`.
- **Fixed**: fact check: numbers next to CJK text (`共3处`, `24台`) are checked against the input; Python `\w` matched CJK and hid them.
- **Fixed**: `docs/ops-cloud-demo.md` names the certbot hook as installed (`renewal-hooks/deploy/reload-nginx.sh`).
- **Boundary**: no change to device commands, the nightly batch, risk or report; Mac eval summaries re-checked with the new number rule: no change.
- **Verified**: `tests/test_phase7_review_fixes.py` (each fails without its fix); full pytest, pyright, markdown lint.

### LAN-195: Config change and baseline explanations, config level (2026-12-14)

- **Added**: `aion.assist.config_change` (`config-change-v2`): per device and change day, the masked / redacted diff against the previous backup (1 line of context, ≤ 120 lines, section header per hunk, never the whole file) → summary + what changed / possible impact per hunk group.
- **Added**: `aion.assist.baseline_explain` (`baseline-explain-v1`): per day, LAN-194 hits grouped by rule (title, note, device ids, ≤ 3 redacted example lines) → why each rule matters; compliance stays with the rules.
- **Added**: shared checks: hunk / rule ids from the input; no blame wording (责任, 集成商, 失误 …); no `system-view`, newlines or backticks, `undo` only when quoted from the diff. Program copies sections, rule titles and devices into kept answers.
- **Added**: `eval_only` host flag: the only way a personal host may list `config`; refused by the queue (`stopped:eval_only`) and by `run_use_case` unless `evaluate` (which now also refuses non-demo roots itself).
- **Changed**: `run_once` and default `evaluate` skip use cases the current host may not receive (not built, not queued; `skipped` in the run line / `skipped_use_cases`). `build_sample_dataset.py --fictional-configs` writes `aion.demo.configs` configs changing every other day.
- **Added**: `/api/assist` `config_changes` (by device) and `baseline`; AI blocks in the 配置备份 diff panel and section 03, hidden while nothing is queued.
- **Boundary**: not enabled in production until the Windows compute host (the current Mac host does not accept `config`); no risk / report change.
- **Verified**: `tests/test_lan195_config_explain.py` (a Mac-kind host never receives either use case: nothing built, queued or sent; eval_only refused by the queue; bad answers dropped; fragments masked and pseudonymized); Mac eval with ornith on fictional configs: baseline 7/7, config change 3/3 after v2; full pytest, pyright, frontend green.

### LAN-194: Configuration baseline check (2026-12-14)

- **Added**: `config/baseline-rules.yaml` (tracked, `version: 1`): first batch of 11 rules chosen by the owner, Huawei and H3C only (DPtech after its syntax is checked on aiom): Telnet on, SSH off, VTY not SSH-only, VTY without ACL (global `ssh server acl` counts), plain passwords, idle-timeout 0, HTTP (not HTTPS) on, FTP on, no NTP server, no loghost, SNMP v1/v2c community.
- **Added**: `src/aion/analysis/config_baseline.py`: rule loader (strict schema, regexes compiled at load) and engine with four checks (`present`, `absent`, `section_present`, `section_lacks`) on `normalized_lines` (banners and clock lines dropped, ciphers masked); shown lines pass `redact_snippet`, at most 3 per hit.
- **Added**: `GET /api/backups/baseline?date=` (`cockpit/baseline.py`): newest stored backup on or before the day (≤ 31 days back) per inventory device, through `open_backup_file`; rule ids, line numbers and redacted lines only, never the body; states checked / no_backup / not_covered.
- **Added**: 配置备份 section 03 「配置基线检查」 (`BackupBaseline`): hostname + management IP + vendor, hits with line refs, per-rule counts, rule notes; display only.
- **Boundary**: hits never enter P0–P3, the health rate, the report, registration or the nightly batch (test); no device access, no model, no remediation config.
- **Verified**: `tests/test_lan194_config_baseline.py` (each rule hits alone on one mutation of a clean fixture per vendor, clean fixtures hit nothing, secrets never shown, API states and look-back); frontend tests; full pytest and pyright green.

### LAN-193: Log triage suggestions (2026-12-14)

- **Added**: `src/aion/assist/logs.py`, second registered use case (log level, prompt `logs-v1`): the day's last-24-hour log lines that no `alarm_text` rule recognises (`classify_kind == "other"`), secrets masked, one example per message pattern with a count, ≤ 8 per device and ≤ 60 overall; no item on a day without such lines.
- **Added**: answer = summary + up to 8 groups (label, line ids, devices, ≤ 3 candidate keywords, reason); no levels, no suppress / ignore advice. Use-case checks: line ids exist, every keyword occurs in the group's own lines, devices equal those lines' devices. Kept answers get the example lines copied from the input (program data).
- **Added**: `UseCase.extra_check` / `UseCase.annotate` hooks in `aion.assist.run`.
- **Added**: `/api/assist` `logs` section; risk ledger panel 「未识别日志归类建议」 (`AssistLogs`, plain text, hidden when nothing was queued). Adoption stays human: a reviewed group becomes an `alarm_text` rule by PR.
- **Changed**: `eval_assist.py` runs every registered use case (or `--use-case`); report schema v2 (`runs`, per-use-case `use_cases`); `--compare` keyed by day and use case.
- **Boundary**: alarm rules, risks and the report unchanged (tests); nightly batch untouched; not deployed.
- **Verified**: `tests/test_lan193_logs.py` (sample root, fake host: pseudonymized send, kept answer with examples, invented keyword / unknown line / wrong devices dropped); Mac evaluation with ornith: 7/7, mean 32 s; frontend tests; full pytest and pyright green.

### LAN-192 (follow-up): ornith baseline, `response_format: prompt`, Mac evaluation (2026-12-14)

- **Changed**: baseline model on the dev Mac is ornith 1.5 35B (`ornith-1.5-35b-a3b-uncensored-mlx`, already installed); Qwen3.6-35B-A3B no longer required. Docs, settings docstring and test fixtures renamed.
- **Added**: per-host `response_format: json_schema | prompt` (default `json_schema`). `prompt` sends no `response_format` and appends the schema to the system message: LM Studio (MLX) with this thinking model returns a schema-constrained answer in `reasoning_content` with no thinking. Program-side schema and fact checks unchanged.
- **Changed**: briefing `max_tokens` 1200 → 6000 (thinking takes ~2k tokens); `finish_reason: length` reported as `answer cut off at max_tokens`.
- **Verified**: Mac evaluation on a 7-day sample root: 6/7 passed, mean 35 s; the failing day hit the token cap and was discarded. New tests for the format switch and cut-off; full pytest and pyright green.

### LAN-192: Briefing summary use case, cockpit AI note, `eval_assist.py` (2026-12-14)

- **Added**: `src/aion/assist/briefing.py`, first registered use case (summary level, prompt `briefing-v1`): input is only what `reports/<day>/analysis.json` already holds (risk level, counts, health rate, collection totals, top 12 risks worst first, trend counts, top 3 CPU / memory, backup summary); no management addresses, alarm text or config. Answer: 2–4 sentence summary, up to 5 focus devices, up to 5 read-only commands; all checked.
- **Added**: `GET /api/assist?date=` (`src/aion/cockpit/assist_view.py`, does not import the model package): reads `reports/<day>/assist/<id>.json` and `assist/status.json`; only `status: ok` answers, text capped; hostnames from the inventory.
- **Added**: Overview 拂晓简报 column shows 「AI 解读 · 仅供参考 · 模型名」 under the rule-engine lines (`AssistNote`, React text nodes only, no HTML / Markdown); queued / failed / expired / not queued states; hidden on roots where the daytime task never ran.
- **Added**: `scripts/eval_assist.py` (`aion.assist.evaluate`): runs the briefing over every day of a sample / demo root (refuses roots without `DEMO_MANIFEST.json`), same gates and checks, nothing written under the root; pass rate, mean time, failure reasons, `--compare` with an earlier report.
- **Docs**: `docs/assist.md` 简报摘要 / 评测集 / LM Studio checklist (Require Authentication, Serve on Local Network only when needed, firewall to aiom, no request logs); `docs/conventions.md` API list.
- **Boundary**: risk level, health rate, scores and the report never read the result files (test); nightly batch untouched; not deployed.
- **Verified**: `tests/test_lan192_briefing.py` (sample root + fake host: pseudonymized send, result next to the report, cockpit view, failed checks leave no text, HTML kept as JSON text, offline stays queued, eval); frontend `assist.test.mjs`; full pytest and pyright green.

### LAN-191: Offline queue and daytime `run_assist` (2026-12-14)

- **Added**: `src/aion/assist/queue.py`: per-item files under `<data root>/assist/queue/`, results under `reports/<day>/assist/`, summary `assist/status.json`; states queued / done / failed / expired; dedupe by input hash; oldest first; 3 attempts; expiry after 7 days; final items pruned after 30 days; inputs dropped once final.
- **Added**: `run_once`: nothing while disabled or while `pipeline.lock` / `nightly.lock` is held (probed and released at once, also between items); enqueue today's inputs from `usecases.REGISTRY` (empty until LAN-192); offline / no token stops the run without spending an attempt; HTTP errors stop it with one attempt; bad answers retry; unmasked secret / leak / level refusals fail at once; 20-minute budget.
- **Added**: `scripts/run_assist.py` (`aion.assist.cli`): 08:00–22:00 window, one line per run in `logs/assist-<day>.log`, exit 0 also when offline; 2 for settings / inventory / license errors. `scripts/run_assist.ps1` wrapper (no lock).
- **Changed**: `deploy/aiom/register_aiom_tasks.ps1` registers `AI-OM-assist` (every 30 min 08:00–22:00, 25 min limit, IgnoreNew), created Disabled, only `-EnableAssist` / `-DisableAssist` switch it. `aion.recovery.lock.nightly_lock_path`.
- **Boundary**: nightly batch untouched; no use case registered, no cockpit change (LAN-192); not deployed.
- **Verified**: `tests/test_lan191_assist_queue.py` (fake transport, recorded answers; Windows lock probe and wrapper exit code in CI); full pytest and pyright green.

### LAN-196: Sequential nightly batch (2026-12-14)

- **Added**: `scripts/run_nightly.ps1` runs the four unchanged wrappers in order (basic → standard → report → registration) as child `powershell.exe` processes; a failed stage does not stop the later ones; per-stage results in `logs/nightly-<day>.log`; own `temp/recovery/nightly.lock` (busy → exit 3), no pipeline lock held between stages.
- **Added**: outer per-stage limits (3300 / 3000 / 1800 / 1800 s): on timeout the stage's process tree is killed (`taskkill /T /F`) and `timeout=stage ... by=nightly` + `exit=5` are appended to that stage's log.
- **Changed**: `deploy/aiom/register_aiom_tasks.ps1` registers `AI-OM-nightly` (02:30, 4 h limit, created Disabled). `-Sequential` enables it and keeps the four stage tasks enabled without triggers (manual single-stage reruns); `-Fixed` (= `-Enable`) is the rollback; no switch keeps states and triggers.
- **Changed**: `/api/pipeline` reads the nightly log: stages an open run has not reached are `pending/queued`, a begun stage without its `start` is `running/nightly_started`; new `mode` / `nightly` fields. Cockpit strip shows 排队中 / 启动中 and 「随后」 instead of fixed times in sequential mode.
- **Boundary**: no change to collection commands, parsing, risk or report content; no `--all` beyond the existing wrappers; not deployed (aiom switch needs the owner).
- **Verified**: `tests/test_lan196_nightly.py` (cockpit states, budgets, registration switches; Windows-only orchestrator runs in CI); frontend tests; full pytest and pyright green.

### LAN-190: Model side-commentary base `aion.assist` (2026-12-14)

- **Added**: `src/aion/assist/` (stdlib + `aion` only, no caller yet): `settings.py` parses the `assist` section (default off; per-host data levels summary / log / config; personal hosts never config; cloud hosts summary-only and pseudonymized; `base_url` without credentials / query; unknown keys → `ConfigError`).
- **Added**: `client.py` OpenAI-compatible client over `urllib` (`/v1/models` probe, `/v1/chat/completions` with strict `json_schema`, Bearer token from its own file); no system proxy, no redirects, 2 MiB response cap.
- **Added**: `pseudonym.py` reuses `aion.demo.sanitize` (new public `learn_identifiers`), leak scan before sending, real names restored in answers; `check.py` schema subset + facts (device in inventory, read-only command predicate mirrored from `tests/test_readonly_commands.py`, no write words, every number present in the input); `run.py` gate → mask check → pseudonymize → token → probe → chat → restore → check, with provenance; `write_result` atomic.
- **Added**: `mask_ciphers` in `backup_continuity.py`; commented `assist:` block in `config/settings.example.yaml`; `config/*.token` gitignored; `docs/assist.md`「底座」.
- **Boundary**: nothing in the nightly path imports `aion.assist`; no queue, no scheduled task, no cockpit change (LAN-191 / LAN-192). No new dependency.
- **Verified**: `tests/test_lan190_assist.py` (recorded answers in `tests/fixtures/assist/`, no real model); full pytest and pyright green.

### LAN-189: Config diff view (2026-12-14)

- **Added**: `src/aion/analysis/config_diff.py` (`diff_config_text`, stdlib `difflib`): lines matched on the same canonical form as the changed / unchanged decision (clock tokens, banners, re-encrypted ciphers ignored); shown lines are the stored lines with ciphers as `<CIPHER>`, every shown line (context too) through `redact_snippet`, 300-char line cap, 400-line output cap with full `+/-` counts; stored-file line numbers.
- **Changed**: `backup_continuity.normalized_lines` returns `(canonical, masked, line_no)`; `normalize_backup_text` is built on it (output unchanged).
- **Added**: `GET /api/backups/diff?device=&date=` (`assemble_backup_diff` in `cockpit/backups.py`): inventory-checked id, reads both files through `open_backup_file` (same containment as the download), previous = newest older backup day with a readable `.cfg`; returns status (changed / unchanged / first / missing) and the redacted diff only, never a body. Works on demo roots; download stays off there.
- **Added**: cockpit 05 配置备份: a change-day square opens 「02 配置差异」 under the calendar (`?diff=<id>@<date>`, plain-text rendering, hunk headers, truncation notice); the day's `.cfg` download moves into that panel; other days still download on click. `frontend/dist` rebuilt.
- **Added**: `src/aion/demo/configs.py`: demo roots get fictional vendor-flavoured configs (one revision per `changed` day in the demo's own `analysis.json`, 198.18.0.0/15 addresses, header says fictional); `build_demo_dataset` writes them before the leak scan. The field `backups/` is still never read.
- **Docs**: `docs/conventions.md` API list, `docs/ops-cloud-demo.md` demo table.
- **Boundary**: no model, no device access, no dependency, no change to the calendar status, risk rules or reports. Not deployed.
- **Verified**: `tests/test_lan189_config_diff.py` (hand-written Huawei / H3C / DPtech fixture pairs: add / remove / modify lines, no cipher or plaintext secret in output, re-encryption and clock lines not a change, truncation, API statuses and rejections, symlink refusal, demo generator follows analysis and stays in the demo range); `frontend/tests/backups.test.mjs`; full tests, pyright, markdown lint, frontend tests and build; checked in a browser on a scratch demo root.

### LAN-188: Phase 7 rules for daytime model commentary (2026-12-14)

- **Changed**: `AGENTS.md`: runtime principle and a new Hard Rules block 「模型旁路解读」 (owner decision 2026-12-14): the nightly batch, daily report and registration still never call a model; a separate daytime job may call model hosts declared in `config/settings.yaml` `assist` (OpenAI-compatible, `enabled: false` by default, token in its own file). The model never touches devices, runs commands or changes risk levels, scores or report text; results are side files shown in the cockpit as 「AI 解读 · 仅供参考」, no outbound notifications. Data tiers (summary / log / config) per model host, default deny; personal devices never get production config; pseudonymize + leak scan before hosts that do not take real names; answers checked by program before they are kept. Source-of-truth row and planning ban updated.
- **Added**: `docs/assist.md`: domain doc (decisions, data-tier table, queue and display rules, per-ticket implementation status LAN-190–195).
- **Changed**: Phase 7 renamed 「配置分析、故障指导与本地模型辅助」 in `PROJECT.md`, `PROGRESS.md`, `README.md`, `README.zh-CN.md` (roadmap, overview, docs table); `src/aion/cockpit/api.py` docstring notes the cockpit only reads commentary files. LAN-76 / 77 / 78 cancelled, LAN-75 optional (Linear).
- **Boundary**: docs only (plus one docstring line); no behavior change, no internal addresses.
- **Verified**: full tests, pyright, markdown lint, `check_pr.py`.

### LAN-187: gw retired, move phase D (2026-12-13)

- **Ops** (owner-confirmed step by step, recorded in LAN-187): gw's four `AI-OM-*` tasks exported to XML on gw and unregistered; the two device read-only keys and the GitHub account key deleted from gw (fingerprints matched the dev-machine copies first); `D:\ai-om-platform` and the pre-rewrite clone backup deleted; gw `~/.ssh/config` entries for the deleted keys removed (backup kept on gw). No archive kept: aiom holds all 2026-08-10..11-24 data, code is on GitHub.
- **Changed**: `docs/ops-migrate-gw-to-vm.md`: machine table and phase C rollback marked historical; phase D rewritten as the execution record plus post-retirement rules (no standby collector; gw is only the ZeroTier-down jump to aiom; GitHub account key not rotated, with the rotation order); pitfall: `ssh.exe` started over SSH on gw hangs.
- **Changed**: `PROGRESS.md` (ops item out of §1, LAN-187 row in §2, §3 says there is no gw rollback, Phase 7 queued line says LAN-75–78 are reference only), `AGENTS.md` deployment line, the four schedule docs + cleanup doc (Interactive snippets are for an attended Windows collector, not aiom), `docs/ops-windows-recovery.md` (gw retired).
- **Boundary**: docs only. No code, no deploy; aiom, the cloud demo and the GitHub account key untouched. No internal addresses added.
- **Verified**: full tests, pyright, markdown lint, `check_pr.py`.

### LAN-110: Phase 6 close-out (2026-12-13)

- **Changed**: `PROGRESS.md`: Phase 6 marked closed 2026-12-13; LAN-110 and LAN-186 moved from §1 to §2 (`71cb075` #195, `d30e999` #196); Phase 7 queued for planning.
- **Changed**: `PROJECT.md`, `AGENTS.md`, `README.md`, `README.zh-CN.md`: Phase 6 complete, Phase 7 next.
- **Changed**: `docs/ops-windows-recovery.md` records the aiom deploy of `d30e999` (2026-12-12) and the first night (2026-12-13: four stages `exit=0`, no lock wait, no timeout); `docs/ops-cloud-demo.md` 上线记录 adds the 2026-12-12 release (`71cb075`, batch `20261212-180924`).
- **Boundary**: docs only; nothing deployed, aiom and the cloud demo untouched.
- **Verified**: full tests, pyright, markdown lint, `check_pr.py`.

### LAN-186: Bounded lock wait for the later stages, hard limit for basic (2026-12-12)

- **Added**: `Wait-AionPipelineLock` in `scripts/_pipeline_lock.ps1`: standard, report and registration retry a busy pipeline lock every 15 s for at most 1500 / 600 / 1200 s (ending 5 min before the next trigger; inside the 30-minute task limits), logging `wait=lock` and `lock=acquired`; when the wait runs out they skip with exit 3 and `skip=lock reason=wait_timeout ... waited=Ns`. An uncontended night logs exactly as before.
- **Added**: `scripts/_stage_timeout.ps1`: `run_basic_all.ps1` kills its `python*.exe` subtree after 3000 s (a 02:30 run ends by 03:20), logs `timeout=stage` and `exit=5`, and releases the lock. Collection writes are temp file + `os.replace`, so a kill leaves no half-written JSON.
- **Changed**: `/api/pipeline` and the overview strip: new non-alert state 等锁中, 「完成 · 等锁 N 分」 (`lock_wait_s`), 等锁超时 skips, basic 超时 (exit 5 with the timeout line); a wait with no outcome past its budget is ambiguous. `frontend/dist` rebuilt.
- **Changed**: `docs/ops-windows-recovery.md` 「等锁与 basic 时限」 and the status table; four schedule docs and `docs/conventions.md`. `PROGRESS.md` LAN-151 row archived.
- **Boundary**: owner-approved (2026-12-12) relaxation of LAN-110's 「不改时限」 for basic only; no trigger, task, `ExecutionTimeLimit` or `StartWhenAvailable` change, no new task, coordinator not deployed, no dependency. Not deployed to aiom.
- **Verified**: `tests/test_lan186_lock_wait.py` (cockpit states, marker lines are not starts/exits, budgets vs schedule and task limits; Windows: real wrappers in a temp repo with a held lock: wait then run, wait timeout, zero-wait skip, basic killed and lock freed); `tests/test_lan130_recovery.py` wrapper check updated; full tests, pyright, markdown lint, frontend tests and build.

### LAN-110: Tonight's pipeline status on the cockpit, manual recovery runbook (2026-12-12)

- **Added**: `src/aion/cockpit/pipeline.py` and `GET /api/pipeline`: per-request status of the four daily stages for the local day (complete, pending, running, skipped on `skip=lock`, failed, blocked, missing, ambiguous). Reads the wrapper logs (data root, plus the program root's `logs/` for `skip=lock` lines) and the artifacts via `classify_stage`; never takes the pipeline lock, never starts a stage, writes nothing, not stored in the index. Demo roots and roots without `logs/` are `unavailable`.
- **Added**: overview strip 「今晚流水线 n/4」 (`PipelineStrip`, `lib/pipeline.ts`); any stage not complete shows a bar with the reason and points at the runbook. `frontend/dist` rebuilt.
- **Changed**: `classify_stage(..., accept_rerun=True)` (display only): a collection log with two closed starts is judged by its last start / exit pair, so a deliberate manual rerun reads complete; the coordinator keeps the strict default. `DUE_AT` moved to `aion.recovery.state` and shared.
- **Changed**: `docs/ops-windows-recovery.md`: coordinator 暂不部署 (2026-12-05 decision) with re-evaluation triggers, cockpit status table, 手动恢复 runbook. Four schedule docs, `docs/conventions.md` API list and the aiom account table updated.
- **Changed**: `deploy/aiom/setup_aion_web.ps1` grants `aionweb` read-only on `logs/` (already inherited from the program root's Users RX).
- **Boundary**: no task, trigger, `StartWhenAvailable`, lock or collection change; coordinator not registered; nothing deployed to aiom or the cloud demo.
- **Verified**: `tests/test_lan110_pipeline_status.py`, `frontend/tests/pipeline.test.mjs`; full tests, pyright, markdown lint, frontend tests and build; checked in a browser against a synthetic root (skipped + blocked) and the sample demo root (无数据).

### LAN-185: Code owners, code of conduct, squash-only merging (2026-12-12)

- **Added**: `.github/CODEOWNERS` (every path owned by the maintainer, so each pull request requests a review) and `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1 by reference; private reports through the Security tab's private reporting, no email address).
- **Changed**: `CONTRIBUTING.md` links the code of conduct; `docs/conventions.md` 开发流程 says only squash merging is enabled and the squash commit title is the PR title, and names CODEOWNERS and the code of conduct.
- **Changed**: `PROGRESS.md` §2 LAN-148 and LAN-149 rows moved to `docs/archive/progress-phase6.md` §8; LAN-184 row filled in.
- **Boundary**: docs and GitHub metadata only; no code, test or ruleset change. The merge-method setting is a repository setting changed by the maintainer in Settings → General.
- **Verified**: full tests, pyright and markdown lint; `pr-lint` on this pull request.

### LAN-184: aiom addresses and host name out of Git (2026-12-12)

- **Added**: `deploy/aiom/aiom_host.ps1` (`Get-AiomHost`; parses the file as data like `Import-PowerShellDataFile`, which Windows PowerShell 5.1 cannot load when started from pwsh 7) and the template `deploy/aiom/aiom-host.example.psd1` (RFC 5737 addresses). The real file stays on aiom at `C:\ProgramData\aiom-setup\aiom-host.psd1`.
- **Changed**: `setup_aion_web.ps1` takes the office and ZeroTier addresses, allowed networks and host name from that file (`-HostConfig` to override) and stops before any change when it is missing, has an unknown key or a bad value. Same certificate, CA constraint and firewall rule values as before once the file holds the old values.
- **Changed**: `docs/ops-migrate-gw-to-vm.md` new section “主机配置” (one-time setup; read the old values back from the CA and the firewall rule); the aiom address in that runbook, `ops-windows-cockpit.md`, `ops-cloud-demo.md` and `PROGRESS.md` is now a placeholder. `AGENTS.md` hard rule added.
- **Added**: `.gitignore` for key, certificate and SSH client files, `.claude/settings.local.json` and `aiom-host.psd1`.
- **Added**: `tests/test_lan184_host_config.py`: no private address or Windows host name in root Markdown, `docs/**/*.md` or `deploy/`; the host config loads before the first change; on Windows, `Get-AiomHost` runs under PowerShell 5.1 against the template and bad files.
- **Boundary**: test fixtures (real device output) and design mockups (invented data) keep their addresses; git history unchanged. No collection, report or cockpit change. aiom needs the host config before the next `setup_aion_web.ps1` run.

### LAN-183: Development workflow and the pr-lint check (2026-12-12)

- **Added**: `scripts/check_pr.py` (stdlib only) and `.github/workflows/pr-lint.yml`: every pull request needs a `<type>(<scope>): <summary>` title, a `Fixes` / `Refs` / `Part of LAN-<n>` link (outside contributors: `Fixes #<n>`), the four template sections with "What changed" and "Related ticket" filled in, and at least one ticked verification box. Dependabot pull requests are skipped. The script also runs locally with `--title` and `--body-file`.
- **Added**: `docs/conventions.md` section “开发流程”: ticket first, branch names, PR title types, template sections, `gh pr create --body-file` (not `--body`), local self-check, required checks.
- **Changed**: `AGENTS.md` Source of Truth row and hand-off step (5) point to the new section; the PR gate line lists `tests`, `frontend`, `pr-lint` and CodeQL. `CONTRIBUTING.md` and the PR template mention the title format and `pr-lint`.
- **Boundary**: no collection, report or device-command change; no third-party Action. Making `pr-lint` a required check in the `main` ruleset is a repository setting, done after merge.
- **Verified**: `tests/test_check_pr.py`; full tests, pyright and markdown lint; `pr-lint` on this pull request.

### LAN-182: Actions pinned to commit SHAs, Dependabot config (2026-12-12)

- **Changed**: `ci.yml` pins `actions/checkout` (v5.1.0), `actions/setup-python` (v5.6.0) and `actions/setup-node` (v7.2.0) to commit SHAs, the same commits the `@v5` / `@v7` tags point to today; no behavior change.
- **Added**: `.github/dependabot.yml`: GitHub Actions monthly in one grouped PR; pip and npm security updates only (`open-pull-requests-limit: 0`); paramiko major versions ignored (SHA-1 KEX).
- **Changed**: `docs/conventions.md` 依赖与兼容范围: npm Dependabot PRs must rebuild and commit `frontend/dist/`; Dependabot PRs need no `PROGRESS.md` / `CHANGELOG.md` edit.
- **Boundary**: no version upgrade, no test change. Dependabot alerts and security updates are repository settings for the owner.

### LAN-181: Linear ticket and PR conventions (2026-12-12)

- **Added**: `docs/conventions.md` section “Linear 票据与 PR”: one project, one type label per ticket, current phase milestone, priority meanings, title and description style, parent/child tickets, `Fixes` / `Refs LAN-xxx` in pull requests, status flow.
- **Changed**: `.github/pull_request_template.md` asks for `Fixes LAN-xxx` or `Refs LAN-xxx`; `AGENTS.md` Source of Truth points to the new section; `CONTRIBUTING.md` says how maintainers link Linear.
- **Changed**: `PROGRESS.md` §2 oldest rows (LAN-146, LAN-144) moved to `docs/archive/progress-phase6.md` §8 to stay within the 150-line budget.
- **Boundary**: documentation only; no code, test or CI change. Linear issue templates and auto-archive are web settings, not in this ticket.

## [0.6.0] - 2026-12-12

First tagged version: Phase 6 (hardening, stabilization and packaging) from 2026-09-22 to 2026-12-12, and the first public release under the name Yexun. Earlier work is listed further down by phase name.

### LAN-180: v0.6.0 release (2026-12-12)

- **Changed**: `[Unreleased]` cut to `[0.6.0]`; version compare links added at the end of this file. `PROGRESS.md` moves LAN-179 to Recently Done.
- **Release**: tag `v0.6.0` on `main` after this merge, with a GitHub Release listing the main changes.
- **Boundary**: documentation and version marks only; no code, test or deployment change.

### LAN-179: CI registered again and hardened (2026-12-12)

- **Fixed**: after the 2026-12-10 history rewrite GitHub listed the CI workflow as deleted and ran nothing; editing `ci.yml` in a pull request registers it again.
- **Changed**: `ci.yml` adds `workflow_dispatch`, a read-only token (`permissions: contents: read`), `timeout-minutes` (tests 30, frontend 15) and a pip cache keyed on `requirements.txt`.
- **Boundary**: no test, collection or report change. Pinning actions to commit SHAs and `dependabot.yml` come in a separate ticket.
- **Verified**: both jobs on the pull request; markdown lint.

### sec: real inventory out of the repo (2026-12-10)

- **Changed**: the real inventory moved to `config/device-inventory.json` (gitignored; `docs/device-inventory.json` stays ignored too). `paths.inventory` defaults to it; new `aion.inventory.inventory_file(root)` reads `config/` first and falls back to the legacy `docs/` path, used by `analysis.load_day`, cockpit `deck` / `read_model`, `demo.sanitize` and the `publish_demo` recheck (sample / demo data roots still write `docs/`). Each machine's `config/settings.yaml` must point `paths.inventory` at the new path. Added `docs/device-inventory.example.json`: same 22 ids, vendors, models, device types, roles, tags and key-file pattern, with `SITE-A` / `SITE-B` hostnames, `192.0.2.0/24` addresses and a `readonly` account.
- **Changed**: test fixtures and tests use the site placeholders instead of the real site code, and device serial numbers keep only their 4-character part-code prefix (rest zeroed). `PRODUCT.md`, `PROJECT.md`, `docs/conventions.md` use the placeholders.
- **Tests**: the three tests that read the repo inventory (`test_inventory_config`, `test_huawei_basic_firewall` dev-07 key, `test_readonly_commands` device types) read the example; new check that example addresses are RFC 5737 and hostnames start with `SITE-`.
- **Docs**: `AGENTS.md` (inventory rule + source table), `docs/conventions.md`, both READMEs (copy the example), `config/settings.example.yaml`, PROGRESS pitfall.
- **Deploy note**: copy the inventory to `config/device-inventory.json` on every machine before pulling; the pull deletes the tracked `docs/` copy.
- **History**: rewritten afterwards with `git filter-repo` (vendor manuals, every old inventory version, org name, phone number, public addresses) and force-pushed; old clones must re-clone.
- **Boundary**: no command table, parser or risk rule changed.
- **Verified**: pytest 859 passed / 36 skipped without the real inventory present; pyright 0 errors; markdown lint.

### docs: README screenshots from the sample data (2026-12-09)

- **Changed**: the five cockpit screenshots in `docs/images/` (overview, risk ledger, fleet, device record, `/wall`) are retaken from the LAN-178 sample data root instead of the sanitized public demo, so a fresh clone shows the same screens; both READMEs say so. Risk ledger and fleet are 800×310 (the sample has few rows); the others keep 800×500 / 800×450.
- **Fixed**: README test count 865 → 894 (collected).
- **Captured**: headless Edge at 1600 px wide, scaled to 800 px; data from `build_sample_dataset.py --out <tmp>` (7 days, 5 devices), served with `AION_DATA_ROOT`. No production data involved.

### LAN-178: sample data root from test fixtures (2026-12-09)

- **Added**: `scripts/build_sample_dataset.py` / `aion.demo.sample`: writes a sample inventory (5 devices: Huawei S12700E, USG9560, AC6005, DPtech LSW6600, ADX3000; `sample-*` hostnames, `192.0.2.0/24`), runs the real `collect_batch` (basic + standard) for N days (default 7, max 31) with only the SSH client replaced by a fixture replay, then the daily report, registration workbook and cockpit index; writes `DEMO_MANIFEST.json` with `"dataset": "sample"`. Exit 0 / 2 (args, non-empty `--out`) / 1 (step failed, output removed).
- **Honest gaps**: no configuration in the fixtures, so the config command returns a placeholder line; a command without a fixture fails ("no fixture") and the report shows it as not evaluated; H3C (no basic fixtures) and S5720 (version only) are not included.
- **Changed**: `dataset_info` adds `kind` (`demo` / `sample`); the cockpit badge, `/wall` badge, rail tooltip and architecture page say `SAMPLE` / 示例数据 for sample roots instead of "sanitized field data"; `frontend/dist` rebuilt. `serve_cockpit_api.py` names the sample root on start.
- **Docs**: README (EN + zh-CN) no-device quick start (serve with `AION_DATA_ROOT`, not `--root`); CLI tables; `docs/conventions.md`; `.gitignore` `/sample-data/`.
- **Boundary**: `collect.py`, parsers, risk rules and the sanitizer are unchanged; nothing opens a network connection or reads `config/`, keys or the real inventory.
- **Verified**: `tests/test_sample_dataset.py` (16); pytest, pyright, markdown lint, frontend tests + build; fresh clone + fresh venv following the README, cockpit pages checked in a browser.

### LAN-177: surface rename to Yexun (2026-12-09)

- **Changed**: titles of `PROGRESS.md`, `PROJECT.md`, `AGENTS.md`, `docs/conventions.md`, `docs/profiles.md`, `docs/reporting.md` → `Yexun（夜巡）`; `PRODUCT.md` names the repository Yexun (formerly AI-OM-Platform); `frontend/package.json` and both `name` fields in `package-lock.json` `aion-cockpit` → `yexun-cockpit`; `collect.py --help` description and the `aion` package docstring say Yexun.
- **Unchanged on purpose**: Python package `aion` and all imports; `AI-OM-*` Task Scheduler names and their `-Description` text in `deploy/aiom/register_aiom_tasks.ps1` and `docs/ops-windows-*-schedule.md` (must match the tasks registered on aiom); systemd units `aion-*`; host `aiom`; `AION_BASE` / `X-Aion-Gate`; README "formerly" notes; CHANGELOG history and `docs/archive/`.
- **Verified**: `git grep "AI-OM-Platform"` outside CHANGELOG and archive leaves only the whitelist above; fresh `npm ci` accepts the lockfile, 15 frontend tests pass, build leaves `frontend/dist/` unchanged; pytest, pyright, markdown lint.

### LAN-176: frontend CI job (2026-12-09)

- **Added**: `frontend` job in `.github/workflows/ci.yml` on `ubuntu-latest` with Node 24: `npm ci`, `npm test`, `npm run build`, then fail if `git status --porcelain -- dist` is not empty (committed `frontend/dist/` must equal a fresh build; untracked new asset files count too).
- **Added**: `"test": "node --test \"tests/*.test.mjs\""` in `frontend/package.json` (a quoted glob: Node 24 treats a bare `tests/` argument as a module path and fails).
- **Fixed**: both READMEs said Node.js 20; the frontend tests import `.ts` directly and need native type stripping, so the requirement is now 22.18+. Frontend command block lists `npm test`.
- **Boundary**: the existing Windows `tests` job is unchanged; no source or `dist/` change.
- **Verified**: locally (Node 26) clean `npm ci` → 15 tests pass → build → dist unchanged; changing one source line without rebuilding makes the check report 37 dist entries.

### LAN-175: community files and security policy (2026-12-09)

- **Added**: `CONTRIBUTING.md` (setup commands from the README, frontend `node --test` (glob) + build with committed `dist/`, ground rules from `AGENTS.md`, PR expectations), `SECURITY.md` (private reporting via GitHub, now enabled; read-only command guard incl. the two session paging commands; public-key-only SSH; host keys TOFU then refuse on mismatch; legacy algorithms on by default and switchable; `127.0.0.1` binding), `.github/ISSUE_TEMPLATE/` (bug and feature issue forms, `config.yml` with blank issues off) and `.github/pull_request_template.md`.
- **Changed**: both READMEs state that a fresh clone has no data, so the cockpit starts empty and `build_demo_dataset.py` only sanitizes existing data; link CONTRIBUTING and SECURITY. A fixture-based sample dataset is LAN-178.
- **Boundary**: docs and templates only; no code, config, CI or deploy changes.
- **Verified**: pytest, pyright and markdown lint; security statements checked against `src/aion/ssh/client.py`, `tests/test_readonly_commands.py` and `config/settings.example.yaml`.

### docs: README polish and architecture diagram (2026-12-09)

- **Changed**: `README.md` and `README.zh-CN.md` rewritten in a more formal register; restructured as overview (with deployment table), features, architecture, design principles, supported platforms (vendor / model / role table), getting started (requirements, install, frontend, CLI table, configuration), screenshots, layout, development process, limitations, roadmap, documentation, license.
- **Changed**: the Mermaid flowchart is replaced by `docs/images/architecture.svg` and `architecture.zh-CN.svg` (self-contained SVG in the cockpit's dark palette: devices → production host pipeline → users and the sanitized demo, with the nightly schedule).
- **Removed**: counts that go stale (test count, commit / PR totals).
- **Boundary**: docs and images only; no code, config or deploy changes.
- **Verified**: markdown lint ok; both SVGs parse as XML and were checked rendered.

### config: report owner notice from local settings (2026-12-09)

- **Changed**: the organisation name and contact phone in the daily report footer (HTML + debug Markdown) and in `registration.xlsx` (title row 2, print footer) are no longer hard-coded. They come from the new `report` section (`org_name`, `team_name`, `contact_phone`) of the gitignored `config/settings.yaml`; `aion.report.branding` formats them.
- **Default**: without the section the notice is `© 网络运维团队　开发建设及维护` (workbook: `网络运维团队`), no phone; reports still generate. Non-string values (e.g. an unquoted phone) → `ConfigError` (exit 2).
- **Added**: `config/settings.example.yaml` field notes; `docs/ops-migrate-gw-to-vm.md` lists the fields to set on aiom before deploy; `tests/test_report_branding.py`. `tests/test_daily_report.py` asserts placeholder values or the default, never the real ones.
- **Boundary**: demo sanitizer unchanged (`_OWNER_NOTICE` still replaces any `©` line). Git history not rewritten. aiom not touched.
- **Verified**: with the real values configured, rendered HTML, Markdown and workbook text are identical to the previous output; pytest, pyright and markdown lint in the PR.

### docs: MIT license (2026-12-09)

- **Added**: `LICENSE` (MIT, copyright 2026 Lan-io). Owner decision 2026-12-09.
- **Changed**: both READMEs get a License section and badge; the "no license chosen yet" limitation is removed. Bundled fonts stay under SIL OFL 1.1 (their license files are unchanged).
- **Boundary**: no code changes.

### docs: public README and repository rename to Yexun (2026-12-09)

- **Added**: `README.md` (English) and `README.zh-CN.md`: what the tool does, where it runs (22 devices, 3 vendors, one Windows host), architecture, nightly batch, quick start, limitations, roadmap. No license chosen yet; the README says so.
- **Changed**: GitHub repository renamed `ai-om-platform` → `Yexun` (old URLs redirect). Python package `aion`, local paths such as `C:\ai-om-platform`, and task names are unchanged.
- **Removed from tracking**: `资料库/` (vendor manuals and datasheets, copyrighted). Files stay on disk; `.gitignore` now excludes the folder. Git history is not rewritten.
- **Changed** (fixtures): public uplink addresses in `tests/fixtures/dptech_adx3000/show_ip_interface_brief.txt` and `dptech_adx3000_standard/log.txt` replaced with RFC 5737 documentation addresses (same prefix lengths, no overlaps). No test asserts on them.
- **Added**: `docs/images/cockpit-*.png`, five 800 px screenshots of the gated cloud demo (sanitized data) used by both READMEs.
- **Boundary**: no code, inventory, private addresses or deploy files changed.
- **Verified**: see PR.

### check: LAN-173 on the aiom 2026-12-06 nightly batch (2026-12-06)

- **Scope**: owner choice A. No device contacted; read-only scripts on aiom compared 2026-12-05 (old `_clean_output`) with 2026-12-06 (new). Prints were aggregates only.
- **Batch**: four `AI-OM-*` tasks result 0; basic and standard 22/22 each; 417 raw files both days; `parse_warnings` 0 both days.
- **raw/**: files with 8+ space runs 0 → 205; lines with trailing whitespace 6225 → 0. Line counts equal for 409 of 417 files (8 changed with device output).
- **Parse**: 12-06 raw re-parsed as saved and with the old collapse: 44/44 device × profile results equal (19 identical, 25 equal after space normalisation). Wide runs only reach raw-line fields (`interfaces_sample[].line`, CPU / memory raw lines, log samples).
- **Report**: 12-06 analysis regenerated in a temp root with stored strings vs collapsed strings: 0 differences. Backups: all 22 equal under `normalize_backup_text`, matching the report's 无配置变更.
- `recent_log_events` drops on several devices follow the 24 h window, not LAN-173 (same counts either way).

### LAN-174: cockpit react-router 7.18.7 (2026-12-05)

- **Changed** (`frontend/`): `react-router-dom` 6.30.6 is replaced by `react-router` 7.18.7 (`^7.18.7`). Fifteen modules import from `react-router`. React 18.3.1 and Vite 6.4.5 stay at the locked versions. No framework mode, data router, or SSR.
- **Fixed**: `npm audit` is 0 (was 4 high + 1 moderate). `npm ls react-router-dom` is empty.
- **Rebuilt** `frontend/dist`.
- **Boundary**: declarative `BrowserRouter` only. Routes, query handling, and styles are unchanged. The v7 `startTransition` and relative-splat defaults were checked in the browser.
- **Verified**: `npm ci`; `tsc` + `vite build`; `node --test` 15 passed; synthetic-root browser smoke (PR body); `pytest` 830 passed / 35 skipped; `pyright` 0; markdown lint ok. aiom and the cloud demo are not updated here.
- **Deployed** 2026-12-05: aiom `e37b969` → `8d3e208` (also ships LAN-173; owner choice A) + `setup_aion_web.ps1`; cloud `:443` release/batch `20261205-204151` via `publish_demo.py --with-app`. `gate.json` sha256 unchanged on both.

### docs: LAN-111 closed, LAN-110 re-scoped, LAN-174 opened (2026-12-05)

- **LAN-111** closed without code: aiom registers the four tasks with Password logon (`register_aiom_tasks.ps1`), so no console window is left. aiom logs 2026-11-24 → 12-05: 48 stages, one `start` each, all `exit=0`, `NumberOfMissedRuns=0`. The Interactive snippets in `docs/ops-windows-*-schedule.md` (gw / manual installs) are unchanged.
- **LAN-110** re-scoped: the LAN-130 coordinator stays unregistered; the plan is a read-only cockpit status for tonight's four stages plus a manual recovery runbook. Evidence: basic ≈ 4 min, standard ≈ 3.5 min on aiom.
- **LAN-174** opened: `react-router` v7 for the `npm audit` advisories; its aiom push also ships LAN-173.
- **Boundary**: `PROGRESS.md` and `CHANGELOG.md` only; aiom was read (logs, task info), nothing changed there.

### LAN-173: keep rendered column spacing in raw/ and backups (2026-12-05)

- **Fixed** (`src/aion/ssh/client.py`): `_clean_output` no longer collapses runs of 8+ spaces or tabs. `raw/` and `backups/` keep the rendered screen after the echoed command, paging marker, trailing prompt, and leading/trailing blank lines are removed. Each line is `rstrip`ed, so a pager pad does not stay as a wide blank line and column alignment stays.
- **Parsers**: no regex change. Literal spaces are prose (`uptime is`, `There is no … information`, `Unrecognized command`), not column gaps. Widening isolated column gaps (a non-letter on at least one side → 10 spaces) and re-parsing the Huawei, H3C, and DPtech fixtures left the normalized parse unchanged. H3C basic has no fixture directory.
- **Boundary**: command tables, paging, and collect flow unchanged. No `--all` and no historical re-collect. One read-only `--device-id` basic+standard check per vendor is waiting on an owner device list.
- **Docs**: `docs/conventions.md` states that `raw/` and `backups/` are rendered text with trailing whitespace stripped and inline spaces kept.
- **Verified**: `pytest` 830 passed / 35 skipped; `pyright` 0; markdown lint ok. Live devices not contacted.

### ops: LAN-172 rollout to aiom and the cloud demo (2026-12-05)

- **aiom**: `git push aiom main` (`1e486ee` → `c1ca6c8`), `rebuild_cockpit_index.py --all-days` (114 days; journal WAL → DELETE, no `-wal`/`-shm` left), `setup_aion_web.ps1` exit 0. Gate page 200 with prod copy, 0 `<script>`; unauthenticated `/api/*` 401; `gate.json` sha256 unchanged; served `index.html` = repo blob. Index read by `aionweb` (Users RX): all 16 devices without a December change show their earlier `last_change`; no empty `standard_status` (item 1 confirmed fixed).
- **Cloud**: `publish_demo.py --with-app` → batch `20261205-160355`, nginx site updated (4 `error_page` 5xx fallbacks), self-check passed, `gate.json` unchanged, older release and batch removed. 15 of 16 unchanged devices show an earlier `last_change` (the 16th had no change in the 30-day window).
- **Host checks**: cloud certbot deploy hook is already installed as `reload-nginx.sh` 0755; time zones are UTC+8 without DST on both (cloud `Asia/Shanghai`, aiom China Standard Time) — equivalent to Asia/Taipei, left unchanged.
- **Ops**: ZeroTier to aiom and gw was down at 15:58 and back at 16:00; no jump host needed.

### LAN-172 final: auto refresh, OSPF and reporting decisions (2026-12-05)

- **Added** (`frontend/src/api/client.ts`, `state.tsx`): data refresh every 5 minutes while the page is visible, and at once when a page returns to view after 5 minutes; the cache is cleared and mounted resources refetch in place — no loader, last good data kept on failure, a 401 still goes to the gate. /wall without `?date=` follows the new latest day the next morning (19). `frontend/dist` rebuilt.
- **Changed** (`alarm_text.py`, owner-delegated decision): `ospfIfStateChange` into a working state (`IfState` 4–7 / PointToPoint / DR / BDR / DROther) is a recovery and not a risk; Down / Waiting / Loopback / unknown stay P2·3 (48).
- **Docs** (`docs/reporting.md`): P2 row for OSPF interface changes; generic level rows (Emergency/Alert/Critical/Fatal/Error → P1·6, Major → P2·3); P3 row now says non-access half-duplex and Huawei Minor, matching the code (access half-duplex and empty PSU slots are planned) (49).
- **Verified**: `pytest` 824 passed / 35 skipped; `pyright` 0; markdown lint ok; `tsc` ok; browser on a synthetic root: /wall switched 12-04 → 12-05 after a simulated 6-minute tick with no loader, no refresh before 5 minutes, data kept when the server was stopped.

### LAN-172: post-rebuild deep review — bug fixes (2026-12-05)

- **Fixed (cockpit/deploy)**: `rebuild_index` leaves the index in DELETE journal mode so `?mode=ro` opens it from a read-only dir (cloud `ProtectSystem=strict`, aiom `aionweb`) (1); gate answers a non-ASCII cookie / >4-field form instead of dropping the request (6); cloud nginx gets the aiom 5xx fallback pages (17); `certbot-reload-nginx.sh` is 100755 (5).
- **Fixed (publish)**: any error or Ctrl-C after the switch rolls back; bad base64 in the self-check no longer escapes (4); the `/tmp` upload dir is cleaned only after preflight reports it created it (10); aiom temp cleanup exits non-zero when a path is left (11).
- **Fixed (frontend)**: /wall evidence uses fault-token states only and supplying/present (2); zero inspected says collection failed, not "全部健康" (3); /wall ratio is succeeded/eligible (9); month/year arrows walk back from outside the data range (7); picker focus uses a state tick, Esc closes the backups month picker, any open picker blocks `[` `]` / digits (8); backups header sticks and a month switch no longer draws last month's grid (12, 13); dataset mode survives a failed `/api/days` (14); trend says 无数据 when a brief lacks the fields (15); missing exports have no href / tabindex -1 (16). `frontend/dist` rebuilt.
- **Fixed (SSH)**: TOFU append starts a fresh line; unparseable known_hosts → non-retryable SSHError naming the line (21); prompt regex anchors to the tail end (22); after an idle timeout the next command first waits for the prompt (31); a closed channel is reported at once (33); relative `ssh.known_hosts` resolves against the program root (36).
- **Fixed (analysis/report)**: port Down counted per second, not per log line (24); per-port `port_consecutive_days` (25); EMERGENCY/ALERT score as CRITICAL, Huawei Minor as Warning (27, 28); malformed yesterday fields read as empty (47); duplicate id-less meta warning dropped (46); H3C legacy memory row uses Used/Total (50).
- **Fixed (CLI/config)**: cleanup continues past an undeletable path and exits 1, rejects a future `--date-ref` (23, 37); split `--root` falls back to the program inventory (29, 38, 41); empty `ssh:` / `paths:` keep defaults, timeouts must be > 0 (32); inventory ids must be unpadded strings, unique case-insensitively, `enabled` boolean (35); xlsx strips control chars and writes `=` text as text (39, 40); thresholds reject nan/inf (45); recovery probe rejects nan timeout / overlong host (42); `register_aiom_tasks.ps1` keeps registering after a failure, updates other aiomsvc tasks, exits 1 on stale passwords (18); cleanup doc no longer claims aiom registers the cleanup task (20).
- **Not changed**: 19 (API caching), 34 (raw whitespace collapse — needs live-device check), 43 (by design), 48/49 (owner decision), host-only items (cloud certbot hook mode on the host, aiom index check, time zones).
- **Verified**: `pytest` 823 passed / 35 Windows-only skipped (new `tests/test_lan172_regression.py` + additions in cleanup / gate / publish / SSH / pager / LAN-123 tests; the SSH and split-root tests fail on the old code); `pyright` 0; markdown lint ok; `tsc` + `node --test` (15) ok; browser check on a synthetic root (sticky header, picker focus/Esc/shortcuts, disabled exports).

### docs + test: AGENTS.md rule fixes from the 2026-12-05 rule audit (2026-12-05)

- **Changed** (`AGENTS.md`, `PROJECT.md`): deployment text now matches production — aiom (Windows Server 2022 VM) is the only collector and serves the cockpit through nginx 443 + access gate (Python services bind `127.0.0.1` only); gw is the disabled rollback; the cloud demo host serves sanitized data only. Source-of-truth table points to `docs/ops-migrate-gw-to-vm.md`.
- **Changed** (`AGENTS.md`): ntc-templates reason corrected — it has some Huawei VRP / H3C Comware templates, but none for DPtech and none for the standard power / fan / alarm / log-buffer commands. Decision unchanged.
- **Added** (`tests/test_readonly_commands.py`): code-side read-only guard. Every command from the plugin tables (each vendor × basic/standard/deep × inventory device types), series commands, `scripts/probe_*.py` `PROBES` tables and the SSH session paging commands must be one line starting with the vendor read verb (Huawei / H3C `display`, DPtech `show`), with no pipe, redirect or separator; paging is pinned to `screen-length 0 temporary` / `screen-length disable`. Self-tests prove the checker rejects `save`, `system-view`, chained and redirected commands. The read-only Hard Rule now names this test.
- **Moved**: the two cloud demo security red lines from `PROGRESS.md` §3 into `AGENTS.md` Hard Rules (same content); §3 keeps a pointer.
- **Boundary**: docs and one new test only; no command table, collector, SSH or deploy change; no Linear ticket (audit follow-up).
- **Verified**: new test 9 passed (16 subtests); mutating a table entry to `save` makes it fail; `pyright` 0 errors on the new test; full `pytest` / `pyright` / markdown lint left to CI (paramiko not installed in the authoring sandbox).

### docs: LAN-171 + LAN-170 #153 rollout to aiom and the cloud demo (2026-12-04)

- **Merged**: #153 (`ec54b4b`), then `main` merged into #155 (PROGRESS conflict only; full `pytest` / `pyright` / lint on the merge, CI green on `f037fda`), #155 (`1e486ee`). LAN-171 Done; LAN-168 back to In Progress.
- **aiom**: new `nginx-aion-aiom.conf` passed `nginx -t` on aiom before rollout; `git push aiom main` (`9f8fa18` → `1e486ee`), `setup_aion_web.ps1` exit 0. Gate page 200, 16,064 bytes, 0 `<script>`, 0 URLs, prod copy + 「夜巡」 + `© 夜巡`, phase `ph-night` at 22:2x, no runtime info; one CSP header; unauthenticated `/api/*` 401; `gate.json` sha256 unchanged; `index.html` = repo blob; `backups/` ACL kept, `raw/` closed. `/api/backups` without `?month=` now P50 65 ms (was ~330 ms in-process).
- **Cloud**: `publish_demo.py --with-app` → batch `20261204-222445`, self-check passed, `gate.json` unchanged; demo gate page 16,074 bytes with the demo copy, 0 `<script>`.
- **Ops**: ZeroTier to aiom was down; reached aiom via gw on the office LAN with strict host-key checking (`HostKeyAlias`) and `--aiom-host`; a test login probe from 127.0.0.1 was cleared with `demo_gate.py unlock`.
- **Closed**: owner logged in on aiom and the cloud demo (2026-12-04); LAN-168 Done.
- **Docs**: `PROGRESS.md` (LAN-171 and LAN-168 → §2, pitfall line), `docs/ops-cloud-demo.md` rollout line.

### LAN-171 Stage 2: 夜巡 login page rebuild — direction A 巡轨 (2026-12-04)

- **Changed** (`src/aion/demo/gate.py`): gate page rewritten as one self-contained document (inline CSS/SVG, base64 `data:` images, zero script): hero mark with orbit track, trail and halo; 2.6s entrance (plain visits only, not error re-renders); slow idle loops; keyframes animate only `transform`/`opacity`; `prefers-reduced-motion` lands on the static end state; no card, raised input strip, grain texture, horizon light; footer `© 夜巡`.
- **Added**: `time_phase()` + `render_page(now=...)` — clock-only `ph-night` / `ph-patrol` (02:30–04:00) / `ph-dawn` (04:00–08:00) / `ph-day` (08:00–18:00) on `<html>`, fixed UTC+8 (`GATE_TZ`, no tzdata); the HTTP handler passes the gate's injectable clock.
- **Changed** (`deploy/aiom/nginx-aion-aiom.conf`): `@gate_down` 503 page is a static night-phase version of the same visual (hero mark, inline styles only, no form, < 4KB so it stays one nginx config token).
- **Docs**: `yexun-brand.md` gate hero mark + halo exception; `assets/yexun-mark-hero.svg`; `DESIGN.md` ambient tokens ratified; design note records the decisions.
- **Boundary**: form contract (`POST /_gate/login`, `code`), mode copy, the four notices, cookie / PBKDF2 / lock / rate limits unchanged; standard mark, favicon and `frontend/` unchanged (direction A keeps the geometry); nginx 429 untouched.
- **Verified**: `tests/test_demo_gate.py` 34 (8 new: phase boundaries, injected clock over HTTP, self-contained < 80KB in every state × phase × mode, copy, transform/opacity-only keyframes, no runtime info, 503 mark sync + < 4KB); `pytest tests` 776 passed / 35 Windows-only skipped; `pyright` 0 errors; page 15.7–16.2KB; browser under the production CSP at 1440 / 1920 / 375: no console errors, no overflow at 375.

### LAN-171 Stage 1: gate/login page & mark redesign — design proposal (2026-12-04)

- **Added** (`docs/designs/yexun-login.md`): design note — constraint mapping (CSP, exact `/_gate/` path, form contract, verbatim mode/notice copy, no runtime info), three mark directions (A 巡轨 keeps the geometry and adds rounded tips, an orbit track and a hero-only halo — recommended; B 落月 adds a horizon; C 轨环 a full orbit ring) with 64-grid / ≤32px / lockups, transform/opacity-only motion (2.6s entrance, slow idle loops, reduced-motion = static end state), four clock-only time phases (night / patrol 02:30–04:00 / dawn 04:00 / day), page layering without a card, states, texture options, size budget (~17KB measured), stage-2 checklist and cockpit extension ideas.
- **Added** (`docs/designs/mockups/yexun-login.html`): zero-script, no-external-resource mockup — live recommended page at real size with `:target` phase switching, mark boards, looping motion previews, phase comparison, 10 artboards (1440 / 1920 / 375 × prod / demo, wrong, locked), texture swatches.
- **Changed** (`DESIGN.md`): proposed ambient tokens `ambient-night` / `ambient-dawn` / `ambient-day` / `skyline-day` (gate page only).
- **Decided**: owner picked direction A 巡轨 (2026-12-04).
- **Open for owner**: halo exception to the brand "no glow" rule; ticket says locked shows remaining minutes but code locks until `unlock` (kept as code); 429 is nginx's own page; cloud host time zone.
- **Boundary**: design only — `src/aion/demo/gate.py`, `frontend/`, nginx templates, tests untouched.
- **Verified**: `lint_markdown.py`; mockup in the built-in browser at 1440×900 and 375×812: 0 `<script>`, 0 resource loads, no non-fragment `href`/`src`, no layout overflow at 375.

### docs: LAN-170 rollout to aiom and the cloud demo (2026-12-04)

- **aiom**: `git push aiom main` (`ac1fb28` → `9f8fa18`), `setup_aion_web.ps1` rerun (exit 0). `backups/` now lists `aionweb:(OI)(CI)(RX)`; `raw/` has no `aionweb`; `gate.json` sha256 unchanged; gate `--mode prod`; unauthenticated `/api/*` and `/export/backup/...` 401; served `index.html` = repo blob. No `requirements.txt` / index change, so no pip install or index rebuild.
- **aiom acceptance (real data)**: `/api/backups` over HTTP P50 57 ms / P95 67 ms (2026-12), P50 81 ms / P95 89 ms (2026-11). All 71 analysis-judged `changed` cells in 2026-11/12 equal the `inspected[].backup_status == "changed"` rows of `analysis.json` (0 mismatches). Download of `dev-09` 2026-12-03: sha256 equals the `.cfg` on disk (hashed only). Traversal and unknown ids 404. Without `?month=` the default lookup took ~330 ms in-process; fixed in #153.
- **Cloud**: `publish_demo.py --with-app` → batch `20261204-210552`, self-check passed, `gate.json` unchanged; demo `/api/backups` has 0 downloadable cells, `/export/backup/...` 404 `backup_download_disabled`, batch holds no `.cfg`.
- **Docs**: `PROGRESS.md` (LAN-170 → §2, LAN-171 next, #153 pending), `docs/ops-cloud-demo.md` rollout line.

### fix (cockpit): LAN-170 `/api/backups` default month without a full day scan (2026-12-04)

- **Fixed** (`src/aion/cockpit/backups.py`): with no `?month=`, the default month came from `list_available_days()`, which stats every day folder (aiom: ~330 ms in-process). It now walks `reports/` newest-first for `analysis.json`, then `data/`, the same rule as `/api/days` `latest`. The pre-month `last_change` query pre-filters on `"backup_status": "changed"` instead of `%changed%` (which also matched every `unchanged` row).
- **Boundary**: same payload; the page always sends `?month=` and was already 57–81 ms P50 over HTTP on aiom.
- **Verified**: new test pins the default month to `/api/days` `latest`; `pytest tests` and `pyright` clean.

### LAN-170 Slice 2: 05 配置备份 page (2026-12-04)

- **Added** (`frontend/src/pages/Backups.tsx`, `components/BackupCalendar.tsx`, `lib/backups.ts`, `styles/backups.css`): `/deck/backups` — own `?month=` (`DatePicker mode="month"`, default = month of the top-bar date) and `?changed=1` filter; KPI row; `role="grid"` device × day calendar with sticky device column (number, hostname → device page, vendor / model, `本月变更 N 次 · 最近 MM-DD`), weekend-dim and today-dot headers, column hover highlight.
- **Encoding**: analysis change = orange square + dark ◆; bytes-only change = orange outline; unchanged = translucent moonlight squares joined by 2px version-band links whose tone alternates after each change; first = outline; missing = dashed red + slash; none = faint dot. Hovering / focusing a change outlines its rollback candidate (`previous_date`) and the tip says `回退候选：MM-DD`. One-shot column fade-in (≤400ms) and change glow (600ms); all motion off under `prefers-reduced-motion`; `forced-colors` styles.
- **Interaction**: downloadable squares are native `<a href download>` to `/export/backup/<day>/<id>.cfg`; demo squares are buttons that only show 「演示环境不提供配置下载」; roving tabindex with arrows / Home / End, Enter downloads; `aria-label` like 「dev-05 12月3日 有变更 下载」.
- **Changed**: `Shell.tsx` `MODULES` inserts `05 配置备份 / BACKUPS`, 系统架构 → `06` (digit keys, palette, rail legend follow `MODULES`); phone tab bar 7 columns with a new glyph; `Architecture.tsx` header `06 / ARCHITECTURE`, module count from `MODULES.length`; `Device.tsx` backup note links to the new page; `docs/ops-windows-cockpit.md` module list and `0`–`6`.
- **Boundary**: no new dependency, no API change, `frontend/dist` rebuilt and committed.
- **Verified**: `node --test frontend/tests/backups.test.mjs` (9) + calendar tests, `npm run build`, `pytest tests` 768 passed / 35 Windows-only skipped, `pyright` 0 errors, markdown lint; browser on temp local + demo roots: 1440×900 fits 30/31 columns with no scroll, 375×812 grid-only horizontal scroll (page width = viewport), keyboard nav, downloaded bytes sha256 = file, demo has no links and `/export/backup` 404.

### LAN-170 Slice 1: config-backup calendar API & single-file download (2026-12-04)

- **Added** (`src/aion/cockpit/backups.py`, `api.py`): `GET /api/backups?month=YYYY-MM` — one row per inventory device (inventory order, no credential/path fields), one cell per day with `status` (`changed`/`unchanged`/`first`/`missing`/`none`), `basis` (`analysis` from `inspected[].backup_status` via the sqlite projection or `analysis.json`; `bytes` when the day has no analysis), `previous_date`, `bytes`, `delta_bytes`, `change_summary` (re-run through `redact_change_summary`), `downloadable`; per device `month_changes` / `last_change` (up to the requested month end; before the month from the index only). Default month = latest inspected day; bad month → 400.
- **Added**: `GET /export/backup/<YYYY-MM-DD>/<device-id>.cfg` — demo root 404 `backup_download_disabled`; path shape, calendar date, `^[A-Za-z0-9_-]+$` + current inventory, `aion.paths` + symlink refusal + `resolve()` containment, fstat regular non-empty; bytes returned as stored with `text/plain; charset=utf-8`, `attachment; filename="<id>_<date>.cfg"`, `no-store`; one stderr line `backup-download time device date ip bytes` (X-Real-IP validated), never the body.
- **Changed** (`deploy/aiom/setup_aiomsvc.ps1`, `setup_aion_web.ps1`): `aionweb` gets `(OI)(CI)RX` on `backups/` only; `raw/` stays closed.
- **Docs**: `conventions.md`, `ops-windows-cockpit.md`, `ops-cloud-demo.md`, `ops-migrate-gw-to-vm.md` (aiom download record = nginx `access.log`), `PRODUCT.md`.
- **Boundary**: no `.cfg` body read outside the download; no index schema change; `backup_continuity` / `risk_engine` / nginx templates untouched; no frontend change (Slice 2).
- **Verified**: `tests/test_cockpit_backups.py` (23), `pytest tests` 766 passed / 35 Windows-only skipped on macOS, `pyright` 0 errors, `lint_markdown.py`; 22 devices × 90 days synthetic root: month payload P95 7.4 ms (index) / 7.2 ms (analysis.json fallback).

### fix (cockpit): rail lock moved under KEYS, compact logout in the foot bar (2026-12-04)

- **Fixed** (`frontend/src/components/Shell.tsx`, `styles/components.css`, `frontend/dist`): owner feedback on LAN-169 — the full-width logout button clashed with the foot bar and sat right under 锁定侧栏, so a pin click could sign the user out. 锁定侧栏 is a layout control and now closes the KEYS group (visible only while the rail is open); the foot bar keeps the status dot and a compact 24px logout control in the same mono/hairline style (icon only when collapsed, icon + 退出 when open).
- **Boundary**: layout and styles only; logout is still a native `POST /_gate/logout` shown only with `X-Aion-Gate: 1`; mobile 更多 drawer unchanged.
- **Verified**: browser check through a local header-injecting proxy (collapsed / hover / pinned, 1440×900; pin and logout ~425px apart); `npm run build`; `pytest` cockpit frontend / gate / API tests; `pyright` 0 errors.

### LAN-169: cockpit calendar date picker & gate-conditional logout (2026-12-04)

- **Added** (`frontend/src/lib/calendar.ts`, `frontend/src/components/DatePicker.tsx`, `frontend/tests/calendar.test.mjs`): dependency-free calendar picker supporting `mode="day"` and `mode="month"` (for LAN-170), strict local-date math (no `toISOString()`), Monday-first 6-row grid, three day states (`has_report` / `no_report` / `no_data`), selected/latest/today indicators, year/month drill-down with empty/out-of-range disabling, roving-tabindex keyboard nav (`Arrow*`/`PageUp`/`PageDown`/`Enter`/`Esc`), 140ms reduced-motion-aware transitions, and `<=900px` bottom-sheet drawer.
- **Changed** (`frontend/src/components/Shell.tsx`, `client.ts`, `state.tsx`, `styles/*`, `frontend/dist/`): replaced desktop/mobile `<select>` with `DatePicker`, moved latest-day shortcut into picker footer (fixed `224px` trigger prevents topbar jitter), gated digit module shortcuts via `MODULES.length`, detected `x-aion-gate: 1` on `/api/days` to render `<form method="post" action="..._gate/logout">` in rail footer and mobile More drawer (`/wall` untouched), and rebuilt `frontend/dist`.
- **Changed** (`deploy/aiom/nginx-aion-aiom.conf`, `deploy/cloud-demo/nginx-aion-demo.conf`): added `add_header X-Aion-Gate "1" always;` at the `server` block level alongside existing security headers.
- **Tests** (`tests/test_demo_gate.py`): verified both nginx templates carry `X-Aion-Gate`, exactly one `Content-Security-Policy` with `form-action 'self'`, and zero location-level `add_header` overrides.
- **Boundary**: no changes to gate auth/session/cookie/PBKDF2, `deck.days` API shape, or `/wall`; no runtime dependencies added.
- **Verified**: `node --test frontend/tests/calendar.test.mjs` (6 passed, Node v26.13.1), `npm run build` (0 errors), `pytest tests` (743 passed, 35 Windows-only skipped on macOS), `pyright` (0 errors), `lint_markdown.py` (passed), browser verified on `:8766` (direct, no logout) and local mock gate proxy (login/logout 303 + 401, 1440/1024/375).

### docs: LAN-158 cloud demo rollout closeout (2026-12-04)

- **Docs** (`docs/ops-cloud-demo.md`): rollout record — `:443` on `e4b7b19` with batch `20261204-150532`, `:8443` v3 retired (service, site, ufw v4/v6, fail2ban `port = http,https`, directories; security group closed by the owner), health-check timer installed.
- **Docs** (`PROGRESS.md`): LAN-158 moved from §1 to §2; LAN-168 round 2 queued (LAN-169 → LAN-170, LAN-171 in parallel).
- **Boundary**: docs only. aiom pushed to `e4b7b19` (no `deploy/aiom/` change, setup not rerun); `gate.json` sha256 unchanged on both hosts; co-hosted non-project service untouched.
- **Verified**: `publish_demo.py --with-app` self-check passed twice (first with `--migrate-app-dir`); health check all-pass, and alerts when `aion-cockpit` is stopped; `lint_markdown.py`.

### fix (cloud demo): health check runs as a static system user (2026-12-04)

- **Fixed** (`deploy/cloud-demo/aion-healthcheck.service`): under `DynamicUser=yes` the unit cannot reach the system D-Bus ("Transport endpoint is not connected"), so all four `systemctl is-active` checks reported `unknown` and the first real run failed. The unit now runs as `User=aion-hc` / `Group=aion-hc` (no-login system account, created once) with `RemoveIPC=yes`; all other hardening unchanged.
- **Docs** (`docs/ops-cloud-demo.md`): health-check section names the account and adds the one-time `useradd`.
- **Tests** (`tests/test_publish_demo.py`): the unit must name `User=aion-hc` and carry no `DynamicUser=`.
- **Boundary**: unit account only; script, timer, gate, nginx and data unchanged. Found during the LAN-158 stage C rollout.
- **Verified**: on the cloud host a transient `systemd-run` with the same hardening and a static user passes all checks (exit 0); `DynamicUser=yes` alone reproduces the failure. `pytest tests/test_publish_demo.py`, `pyright`, `lint_markdown.py`.

### fix (audit): gate-expiry redirect, cross-platform recovery tests (2026-12-04)

- **Fixed** (`frontend/src/api/client.ts`, `frontend/dist`): an open cockpit tab behind the access gate (aiom, cloud demo) showed a data error after the 8-hour session expired or the code was changed; a 401 `{"error":"unauthorized"}` from nginx now returns the browser to `/_gate/`. The local cockpit API never answers 401, so the offline workbench is unchanged.
- **Fixed** (`tests/test_lan130_recovery.py`): the kernel32 lock / PowerShell wrapper suites skip off Windows instead of failing 33 tests, so `pytest tests` is green on the macOS dev machine; CI (windows-latest) still runs them all.
- **Docs**: `AGENTS.md` Commands notes the macOS interpreter path; `PROGRESS.md` records the LAN-158 merge, the owner's gate-code reset, LAN-111 status after the aiom move and pending cloud security updates.
- **Boundary**: no API, gate, nginx or data change; no device access.
- **Verified**: `pytest tests` (macOS, no ignore) green, `pyright` 0 errors, `lint_markdown.py`, `npm run build` (tsc + vite).

### LAN-158: one-command cloud demo publish, `:8443` v3 retired, daily health check (2026-12-04)

- **Added** (`scripts/publish_demo.py`, `src/aion/demo/publish.py`): dev-machine publish: aiom builds the sanitized dataset (`--rerender-reports`, leak -> exit 3), only the sanitized tarball comes back (aiom temp removed), local byte recheck against the repo inventory's identifying fields, `--with-app` `git archive` (clean tree + HEAD on `origin/main`), cloud `/opt/aion/releases/<stamp>` + `/srv/aion-demo/<stamp>` with atomic `ln -sfn` + `mv -T` switches, one-time `--migrate-app-dir`, `aion-demo` site / unit sync with backup and `nginx -t` restore, self-check (demo mode + `last_day`, demo gate copy, public 401, single CSP, `index.html`, `gate.json` sha256), rollback on failure (nothing deleted), then list-and-delete of older releases / batches / backups. 02:30–04:30 refused without `--force-window`. One ControlMaster connection per host (cloud port 22 is ufw `LIMIT`); stdlib + system `ssh` / `scp` only. Exit 0 / 2 / 3 / 4.
- **Added** (`deploy/cloud-demo/aion-healthcheck.{service,timer,sh}`): daily `DynamicUser` check of this project only (cockpit / gate / nginx / fail2ban active, 443 certificate < 3 days, `/_gate/` 200, unauthenticated `/api/days` 401); journald only, unit fails on alert.
- **Added** (`src/aion/demo/sanitize.py`, `build_demo_dataset.py --rerender-reports`): re-render each day's `daily_inspection.html` from the sanitized `analysis.json` with the current template, sanitize again; days that do not fit keep the sanitized original and print `[warn]`. Pseudonyms (demo IPv4 / IPv6 / MAC / serial) now map to themselves, so a second `sanitize_text` pass does not re-map them.
- **Removed** (`deploy/cloud-demo/`): `aion-cockpit-v3.service`, `nginx-aion-demo-v3.conf`; fail2ban `aion-gate` back to `port = http,https`. `.gitattributes`: `*.sh` always LF.
- **Docs**: `ops-cloud-demo.md` (publish usage, health check, aiom first step, restart-after-switch fact, shared-host rule; parallel preview section removed), `ops-migrate-gw-to-vm.md` (cockpit upgrade steps).
- **Boundary**: no gate code / cookie / lockout change, `gate.json` only hashed; production `reports/` never written; no collection.
- **Verified**: `pytest` (macOS, `--ignore=tests/test_lan130_recovery.py`), `pyright` 0 errors, `lint_markdown.py`; read-only aiom trial on the real last 30 days: 30/30 reports re-rendered, aiom leak scan and local recheck clean, temp dirs removed.

### LAN-167: daily report display name 「拂晓简报」 (2026-12-03)

- **Changed** (`src/aion/report/templates/daily_report.html`, `styles.css`, `renderer.py`, `docs/reporting.md`): renamed HTML `<title>` to `拂晓简报 · YYYY-MM-DD`, header eyebrow to `夜巡 · 只读巡检 · 未调用模型`, `<h1>` to `拂晓简报` with inline dark-bg Fuxiao SVG sub-mark (zero scripts/external links), footer sign-off `夜巡 · NIGHTWATCH` (without `©`, preserving existing `©` owner notice for demo sanitizer), debug `.md` heading to `# 拂晓简报（调试） {date}`, and noted the display name in `docs/reporting.md`.
- **Tests** (`tests/test_daily_report.py`): updated old title assertions and added `test_fuxiao_brief_branding_and_filenames` locking title, header, sub-mark path, zero `<script>`, `©` copyright preservation, no-`©` sign-off line, `.md` title, and unchanged filenames (`daily_inspection.html` / `analysis.json`).
- **Boundary**: display title/header/footer copy only; no changes to output filenames, `analysis.json`, risk/health rules, `registration.xlsx`, light-paper colors, `src/aion/demo/`, or `deploy/`.
- **Verified**: `pytest` (macOS with `--ignore=tests/test_lan130_recovery.py`), `pyright` 0 errors, `lint_markdown.py` 0 errors, offline `generate_daily_report.py --date 2026-09-15` on copied `prod-22` + browser & A4 portrait PDF preview.

### LAN-163: 夜巡 gate page & demo footer dual-mode alignment (2026-12-03)

- **Added** (`src/aion/demo/gate.py`): `--mode {prod,demo}` CLI option on `serve` (default `demo` for cloud compatibility) with distinct `prod` (`内网生产环境 · 请输入门禁码`) and `demo` (`演示环境 · 脱敏数据 · 请输入门禁码`) subtitles; dark-only Calibrated Obsidian styling (`#08090c`/`#101217`/`#ff6a2b` focus ring), inline 夜巡 mark + synced `YEXUN_PATH` wordmark SVG, base64 SVG favicon, zero `<script>`, zero external requests, and generic lockout footer/message.
- **Changed** (`deploy/aiom/setup_aion_web.ps1`, `deploy/aiom/nginx-aion-aiom.conf`, `src/aion/demo/sanitize.py`, `docs/ops-cloud-demo.md`, `docs/ops-migrate-gw-to-vm.md`): appended `--mode prod` to `AION-web-gate` (pure ASCII); replaced `@gate_down` 503 page with visitor-only 夜巡 dark HTML (zero `'`, `$`, `<script`, `AION-web`, or `docs/` paths, operator notes moved to nginx comments); updated `DEMO_OWNER_NOTICE` to `© 夜巡 演示环境 · 脱敏数据` and synced ops docs.
- **Tests** (`tests/test_demo_gate.py`, `tests/test_demo_sanitize.py`): verified CLI `--mode` defaults/validation, strict `prod`/`demo` copy separation, zero `<script>` / external URLs / implementation detail leaks, locked 403 rendering, `YEXUN_PATH` sync with `YexunWordmark.tsx`, `@gate_down` & `setup_aion_web.ps1` assertions, and `DEMO_OWNER_NOTICE`.
- **Boundary**: gate UI/mode, `deploy/aiom/`, sanitizer footer, and docs only; no changes to `aion_gate` cookie, `AION-web-*`/`aion-cockpit.service`, PBKDF2/lockout/session logic, `deploy/cloud-demo/aion-gate.service`, or `frontend/`.
- **Verified**: `pytest` 694 passed (`tests/test_lan130_recovery.py` Windows-only ignored on macOS; 42 passed in `test_demo_gate.py` + `test_demo_sanitize.py`), `pyright` 0 errors, `lint_markdown.py` passed (25 files), Chrome DevTools verified `--mode prod` and `--mode demo` at 1920×1080 and 390×844 (0 `<script>`, 0 external requests, 0 overflows, strict copy separation).

### LAN-165: 夜巡 presentation mode `/wall` (2026-12-03)

- **Added** (`frontend/src/wall/`, `App.tsx`, `state.tsx`): standalone `/wall` presentation route bypassing workbench `Shell` shortcuts, fixed 1920×1080 stage scaled with integer `left`/`top` and `transform-origin: 0 0` (zero `will-change`, zero bitmaps, 60px overscan safe area), five manually paged scenes (`overview`, `fleet`, `risks`, `trend`, `delivery`), URL `scene`/`lock`/`date` sync via `setSearchParams(..., { replace: true })`, presenter clicker/keyboard/window-third click navigation, `demo` badge + `演示不发布` chain state, blank loading / no-report / targeted `R` retry states, and rebuilt `frontend/dist`.
- **Changed** (`frontend/src/wall/FleetScene.tsx`, `RisksScene.tsx`, `docs/designs/yexun-wall.md`, `docs/ops-windows-cockpit.md`): runtime font-ready overflow fallbacks (Fleet density downgrade `cards -> compact -> summary`; Risks `problem -> codeLabel -> hide impact -> cap 2 cards`); corrected `yexun-wall.md` (`status === "healthy"` and `03:30 标准巡检`); documented clicker/multi-screen/overscan usage in `ops-windows-cockpit.md`.
- **Tests** (`tests/test_cockpit_frontend.py`): added `/wall` and `/wall?scene=fleet&lock=1` `index.html` fallback assertions.
- **Boundary**: frontend `/wall` and spec/ops docs only; no backend, risk-rule, `/deck/*`, `chain.ts`, or font subset changes.
- **Verified**: font subset check (283 non-ASCII chars, 0 missing), `npm run build` 0 errors, `impeccable detect` (src + live `/wall`) 0 findings, `pytest` 688 passed (`test_lan130_recovery.py` Windows-only ignored on macOS), `pyright` 0 errors, `lint_markdown.py` 0 errors, Edge DevTools 1920×1080/2560×1440/3840×2160 (100% & 200%)/1366×768/1024×768 + 22/demo/36/72 datasets + lock/empty/retry states (0 overflows, 0 console errors, 0 external requests).

### LAN-166: 夜巡 workbench hardening (2026-12-02)

- **Added** (`docs/designs/lan-166-workbench-plan.md`): 4-slice implementation plan and layout evaluation.
- **Changed (Slice 1/4 — `client.ts`, `state.tsx`, `ui.tsx`, `Shell.tsx`, `App.tsx`, styles, `DESIGN.md`)**: eliminated initial `/api/fleet` double-fetch waterfall (`latest ?? localToday()`), added `useResource.retry()` + `ErrorNote` retry button, preserved non-`date` query params in `setDate()`, redirected `/` and `/home` to `/deck` (removing `Gate.tsx`, `Landing.tsx`, `gate.css`), narrowed rail to `56px` with `216px` overlay/pin (`yexun-rail-pinned`), removed CSS `zoom` and `RailChain`, enforced WCAG AA `#08090c` ink on semantic solid badges (`#f2f1ec` on `not_run`/`no_data`/fallback `.sev`), and cleared all `codex-grid-background` findings.
- **Changed (Slice 2/4 — `fleet.ts`, `Fleetviz.tsx`, `Overview.tsx`, styles)**: redesigned `/deck` overview (4-stop nightly track, 3-col brief / 2-col no-report collapse, severity-sorted `OverviewBoard` with URL `?role=` chips, folded A3 distro/legend, `CPU Δ`/`MEM Δ` toggle, and dormant card telemetry) and unified risk-device counts via `riskDeviceCount(fleet)`.
- **Changed (Slice 3/4 — `DeviceDrawer.tsx`, `Fleet.tsx`, `Risks.tsx`, `Overview.tsx`, `Shell.tsx`, styles)**: added native `<dialog>` shared `DeviceDrawer` (`?inspect=`, `j`/`k`/`Esc`, 404/retry, neutral PSU, raw error `null`/`0` distinction, `unevaluated`/`clock_unreliable` focusable alerts, 14d trend), 9-column zero-overflow `Fleet` reusing cached 30d timeline for 14d micro-bars, semantic-colored `Risks` `R0` + keyboard-accessible `<button aria-expanded>` rows + full URL filter sync (`q`/`vendor`/`role`/`status`/`view`/`abn`/`tab`/`sev`/`code`/`inspect`), unified `Shell` `isEditableTarget` + `Esc` top-layer stack, and Slice 2 `Overview` review fixes.
- **Changed (Slice 4/4 — `Device.tsx`, `Timeline.tsx`, `Operations.tsx`, `Architecture.tsx`, `Overview.tsx`, `Fleetviz.tsx`, styles)**: reordered `Device` dossier (risk & env first, removed `<Barcode />`, neutral PSU with `env_power_fault` `SEV_COLOR` highlight, `headroom_ratio`/`hottest` & missing-upper-limit notice, strict `null`/`0` port errors, unified `alarmUnconfirmed` & focusable `clock_unreliable`, `设备分` spacing), moved `Timeline` `StatusMatrix` under KPIs with `?days=` URL sync, score/unscored tooltips, and `已巡检风险设备` label, upgraded `Operations` to 55/45 desktop split and fixed demo `withheld_exports` (`演示不发布`), fixed `Architecture` `1440×900`/`1920×1080` `NodeDetail` clipping and aligned risk-device count to `riskDeviceCount(fleet)`, and deduplicated `OverviewBoard` filtering/sorting.
- **Boundary**: frontend `/deck/*` workbench only (Slices 1–4); no backend, risk-rule, `/wall`, brand-foundation, or gate changes.
- **Verified**: `npm run build` 0 errors, `impeccable detect` `[]`, `pytest` 687 passed (`test_lan130_recovery.py` Windows-only skipped on macOS), `pyright` 0 errors, `lint_markdown.py` 0 errors, Edge DevTools 7 routes × 4 viewports (22-dev & demo) `scrollWidth <= innerWidth`, 5 states, 0 console errors, 0 external requests.

### LAN-166 input: overview layout mockup (2026-12-02)

- **Added** (`docs/designs/mockups/yexun-overview.html`): static, offline layout mockup for `/deck` 总览 with
  sample-data toggles (6 / 22 devices; risk / calm / no-report states) and canvas widths 1440 / 1920 / 390.
  Brief band becomes conclusion · today's P0–P2 list (host + management address) · 30-day health rate; the fleet
  board becomes one severity-sorted grid with role filter chips (no per-role rows); A3 outcome panel folds into the
  board header; 56px rail with hover overlay; nightly-pipeline track as the page-head signature.
- **Boundary**: docs only; no frontend code, no backend or risk-rule change. Sample data is fictional.
- **Verified**: checked in the browser at 1440×900, 1920×1080 and 390×844 with no horizontal overflow and
  0 console errors; markdown lint ok.

### LAN-164: 夜巡 brand & foundation (2026-12-02)

- **Added** (`YexunMark.tsx`, `YexunWordmark.tsx`, `frontend/tools/`): `YexunMark` (40px standard/small variants),
  `FuxiaoMark`, `YexunLockup`, and Noto Serif SC 900 SVG-path wordmarks (`夜巡`, `拂晓简报`); offline subsets for
  `Noto Serif SC` 600/900 + renamed `Yexun Mono` 400/500 (from IBM Plex Mono) with SIL OFL licenses.
- **Changed** (`tokens.css`, `index.html`, `favicon.svg`, `Shell.tsx`, pages): consolidated to dark-only Calibrated
  Obsidian palette + `--dawn`, replaced all visible `AION` brand strings and `日报` copy with `夜巡` / `拂晓简报`,
  fixed `.delta-row`/`.change-row` side-border finding, and rebuilt `frontend/dist`.
- **Removed**: `AionCore.tsx`, `BrandMark`, Paper light theme / theme toggle / `aion-theme` storage, and legacy
  `Geist` / `Geist Mono` / `AION Display` / `Oxanium` fonts. Internal `aion` identifiers, routes, and exports unchanged.
- **Verified**: `npm run build` 0 errors, `impeccable detect` 0 findings, `pytest` 687 passed (`test_lan130_recovery.py`
  skipped on macOS), `pyright` 0 errors, markdown lint ok, Edge DevTools 1440×900 & 1920×1080 0 errors/0 external requests.

### LAN-162: 夜巡 brand and presentation-mode specs (2026-12-02)

- **Added** (`docs/designs/yexun-brand.md`, `docs/designs/assets/`): display name 夜巡 / 拂晓简报, mark geometry and
  SVG paths, colour aliases, font roles. Display-only: `aion` package, env, cookie, task and file names unchanged.
- **Added** (`docs/designs/yexun-wall.md`, `docs/designs/mockups/`): `/wall` spec — fixed 1920×1080 stage, five
  manually paged scenes, `?scene=&lock=1` for multi-screen, field mapping to `/api/fleet` and `/api/timeline`,
  information budgets, 4K/DPI acceptance. No backend change.
- **Added** (`PRODUCT.md`, `DESIGN.md`): committed the LAN-162 product/design baselines with decisions D6–D9
  (name, `/wall`, dark only, Noto Serif SC subset + IBM Plex Mono). `docs/designs/lan-162-upgrade-proposal.md`
  kept as the audit input, marked partly superseded.
- **Changed**: the uncommitted tactical draft was archived to branch `wip/lan-162-tactical` (not for merge).
- **Verified**: docs only; markdown lint and pytest run locally.

### fix: post-audit cockpit, nginx CSP & test fixes (2026-11-29, no Linear ticket)

- **Fixed** (`frontend/src/lib/status.ts`, `tests/test_cockpit_code_labels.py`): added missing backend risk/warning
  codes (`cpu_critical`, `mem_critical`, `mem_high`, `temperature_abnormal`, `json_invalid`, `json_unexpected_type`,
  `missing_file`) to `CODE_LABEL` while keeping legacy keys, locked by an AST/module alignment test (runs standalone;
  also pins the variable-passed `command_failed` / `capability_unsupported`).
- **Fixed** (`deploy/aiom/`, `deploy/cloud-demo/`): added `proxy_hide_header` for `Content-Security-Policy`,
  `X-Frame-Options`, `X-Content-Type-Options`, and `Referrer-Policy` across all 3 nginx configs so upstream headers
  do not duplicate nginx's policy headers.
- **Fixed** (`Device.tsx`, `Operations.tsx`, `Charts.tsx`, `pages.css` + rebuilt `frontend/dist`): wrapped Device
  slot-memory and command tables in `.tbl-wrap` to remove horizontal overflow; fixed 5-card `.kpis-5` row and 5-tick
  Gantt axis spacing on Operations; prevented right-edge x-axis clipping and date collisions in `LineChart` / `Columns`.
- **Fixed** (`tests/test_data_root.py`, `docs/ops-windows-cockpit.md`): resolved `Path(tmp)` symlink mismatch on macOS;
  documented module `05 系统架构` and shortcuts `0`–`5`.
- **Verified**: `npm run build`, `pyright` 0 errors, markdown lint ok, `pytest` green (Windows lock suite verified on CI).

### Security: fixes from the 2026-11-20 read-only review (2026-11-25, no Linear ticket)

- **Fixed** (medium): `short_change_summary` snippets could carry plaintext SNMP community, `simple` password,
  `password` / `key` / `secret` / `pre-shared` lines into `analysis.json`, report HTML, `registration.xlsx`, the
  cockpit and the demo. Such snippet lines now read `敏感配置行已隐藏`; +/- counts and `normalize_backup_text`
  equality unchanged (a changed community still counts as a change). Demo `sanitize_text` redacts stored summaries.
- **Fixed** (low): the summary snippet is the first changed block; a later replace block no longer overwrites it.
- **Fixed** (low): `report/renderer.py:bar_svg` HTML-escapes bar labels.
- **Added** (hardening): optional per-device inventory boolean `legacy_algorithms` overrides
  `ssh.allow_legacy_algorithms` (absent / null = global; non-bool rejected). Global default, settings example and
  every inventory row unchanged, so production behaviour is the same. Unit tests only, no device contact.
- **Accepted risk**: `react-router-dom` 6.30.6 open-redirect advisories need v7; not upgraded here (PROGRESS §5).
- **Observed OK**: cockpit read-only WAL access: the 04:15 index rebuild ran fine on the new collector after the
  2026-11-24 cutover. No code change.
- **Verified**: `tests/test_security_review_20261125.py`; pytest, pyright 0 errors, markdown lint.

### chore: drop Droid (Factory.ai) (2026-11-25)

- **Removed**: `droid-wiki/` (50 generated pages) and `.github/workflows/droid.yml` (`@droid` trigger). The team
  dropped Droid because its subscription quota was too low; a replacement wiki will be written separately.
- **Changed**: `AGENTS.md`, `CLAUDE.md`, `PROGRESS.md`, `docs/conventions.md`, `.gitignore`, `.markdownlintignore`
  and `tests/test_lint_markdown.py` no longer reference Droid, `droid-wiki/` or `.factory/`. PR gating stays CI only.
- **Boundary**: docs / config / one test fixture list. No `src/` / `scripts/` change. History entries untouched;
  the wiki stays recoverable from git history.
- **Verified (macOS)**: pytest failure set identical to `main` (Windows-only cases), pyright 0 errors, markdown lint ok.

### ops: collector move gw → aiom, standby + cutover (2026-11-20 / 11-24)

- **Added**: `docs/ops-migrate-gw-to-vm.md`: machines, accounts, collection gate, cockpit on 443, push-from-Mac code
  delivery, phase A record / acceptance, phase B sync, phase C cutover / rollback, phase D decommission, pitfalls.
- **Added**: `deploy/aiom/`: `setup_aiomsvc.ps1` (account, logon rights, read-only program roots, `raw/` `backups/`
  closed to other users), `register_aiom_tasks.ps1` (four daily tasks as `aiomsvc`, Password logon, state kept), `setup_aion_web.ps1` + `nginx-aion-aiom.conf` (nginx 443 → LAN-156 gate → read-only API,
  as non-admin `aionweb`, private name-constrained CA). No keys, passwords or gate code in the repo.
- **Changed** (owner decisions): schedule docs note the aiom account principle (Interactive stays gw-only);
  cockpit / migrate docs note the aiom 443 exception. `AGENTS.md` lists `deploy/aiom/`; worktree pyright hint no
  longer hardcodes the old host's drive path.
- **Boundary**: docs + deploy templates. No `src/` / `scripts/` change. Cutover 11-24: gw tasks Disabled, aiom
  tasks enabled; device contact limited to handshake + auth-only checks (no shell, no commands).
- **Verified on aiom**: 56,884 runtime files sha256-identical to gw; pytest 711 passed, pyright 0 errors, markdown
  lint ok; reports / registration for 11-18..11-20 identical except timestamps; wrappers exit 0 as `aiomsvc` on a
  scratch data root; 443 gate flow (redirect, 401, login, 200) checked from the LAN. Cutover: 59,648 files
  sha256-identical after final sync; 22/22 host keys match, 22/22 read-only auth ok.

### LAN-160: Cockpit v3 polish + system architecture module (2026-11-02)

- **Fixed**: hover tooltips (device status strip, fleet tiles, charts, gantt) were offset from the cursor:
  `position: fixed` resolved against the animated `.page`. The tip now portals to `<body>`; restyled to the theme.
- **Changed**: overview re-laid out: KPI tiles carry small graphics (device cell bars, P0–P3 stack, load meters,
  signal lamps); the 30-day trend row no longer leaves dead space (change panel follows the chart height and
  scrolls); recommendations read in two columns; the duplicate severity panel is gone.
- **Changed**: less prose: landing subtitle / description / "how it works" paragraph removed, demo note moved into
  the DEMO badge tooltip, page subtitles shortened. Landing adds a 30-day healthy-rate strip; rail shows the
  nightly chain for the selected day.
- **Added**: module `05 系统架构` (`/deck/arch`, key `5`): 20 real components / 22 paths (scheduler → SSH →
  vendors / profiles → parsers → raw/ data/ → analysis → report / registration → index → API → UI, plus the
  sanitize → gate → cloud demo chain); packets on one rAF loop, phase replay, live per-component readouts.
  Landing entry: animated AION core.
- **Added**: fonts (OFL): Smiley Sans subset renamed "AION Display" for headlines (`frontend/tools/subset_display_font.py`),
  Oxanium for readouts. Licenses in `frontend/src/assets/fonts/`.
- **Added**: `deploy/cloud-demo/` v3 preview on `:8443` (`aion-cockpit-v3.service` → `127.0.0.1:8768`, same gate);
  fail2ban jail covers 8443. Boundary: frontend + deploy only; no API, collection, rule or threshold change.
- **Verified**: `npm run build`, pytest, pyright, markdown lint; headless Chrome sweep of every route (dark / light,
  1600 / 1100 / 390 px), no console errors, map at display refresh rate.

### LAN-157: H3C releases with no current-alarm command (2026-11-01)

- **Finding**: S5120-EI 2202 / S5120-SI 1513 / S5130S-HI R612x–R63xx manuals have no current-alarm command
  (only transceiver / RMON alarms). No live probe: no candidate to run. Evidence in the Linear comment.
- **Added**: `ConfirmedUnsupported` in `profiles/capabilities.py` (vendor + series token + software token +
  manual): `S5120`+`2202P06`, `S5120`+`1513P62`, `S5130S`+`6113` → `alarm`. Command table unchanged.
- **Added**: `meta_standard.json` per-command `unsupported` (CLI reject + registry match only; never timeouts).
  `load_day` then emits `capability_unsupported` instead of `command_failed`: still unevaluated, P3, no deduction.
- **Added**: raw-reject `alarm.txt` fixtures for the three families; `tests/test_lan157_regression.py`.
- **Changed**: cockpit shows parse-warning code labels and counts alarm-unevaluated devices (not zero alarms).
- Boundary: old meta keeps `command_failed`. **Verified**: pytest, pyright, markdown lint, `npm run build`.
- **Production** (main `d1a21e2`, 2026-11-01): same-day single-device standard rerun on dev-14/15/17/18/19
  (backed up first): alarm `unsupported=true`, other commands as at 03:30; risks / counts unchanged,
  5 × `command_failed` → `capability_unsupported`; cockpit lists exactly those 5 as alarm-unevaluated.

### Review: post-merge code review of #105–#114 (2026-11-01, in PR #115)

- **Fixed**: demo gate handler had no socket timeout; one stalled connection blocked every login and
  `auth_request` on the single-threaded server (now 10 s).
- **Fixed**: device dossier matched recommendations by hostname prefix, so `SW-1` also showed `SW-10`'s rows.
- **Fixed**: demo sanitizer now fails closed past 254 management addresses instead of writing invalid IPs.
- **Found, not code**: the collector checkout ran `e3c0980` (LAN-159 not pulled), index v2. Resolved
  2026-11-01: pulled `d1a21e2`, `rebuild_cockpit_index.py --all-days` (81 days, v3 columns).
  Reviewed without findings: LAN-159 health / index / read model, cockpit API path checks, sanitizer leak scan,
  nginx template, CI, markdown lint script.

### LAN-159: Healthy-device rate replaces the summed health score (2026-11-01)

- **Changed**: fleet metric is `healthy_rate` = inspected devices with no P0–P2 row / inspected (floored %),
  with `healthy_devices`; it no longer falls as the fleet grows. `inspected[].device_score` = 100 − that
  device's deductions (floor 0). Shared pure module `aion/health.py`. `health_score` is no longer written.
- **Changed**: daily report KPI shows the rate and "N/M 台无 P0–P2 风险"; device table has a 设备分 column.
- **Changed**: cockpit index schema v3 (`healthy_devices` / `healthy_rate`; `analysis_health_score` dropped on
  upgrade, un-rebuilt rows fall back to `analysis.json`). Overview gauge / brief / 30-day chart, landing,
  timeline use the rate; fleet table and device dossier show the device score. `frontend/dist` rebuilt.
- **Removed** (F-6): unused `DeviceRecord.alarm_max_severity`; `alarms.json` `max_severity` stays.
- Boundary: P0–P3 rules and deduction numbers unchanged; old `analysis.json` not rewritten (the cockpit
  derives the rate from `inspected` + `risks`). **Verified**: pytest, pyright, markdown lint clean; 30-day
  read-only replay: derived = re-run rate on every day (54–86%; old score 5–72); demo cockpit checked.

### Docs: status sync after LAN-156 (2026-11-01, no Linear ticket)

- **Changed**: PROGRESS §1 keeps only LAN-110; LAN-156 and LAN-152 (closed in Linear after the post-collection
  check: USG9560 temperature parsed, 5 H3C alarm hints still shown as unevaluated) added to §2; LAN-124/125/127
  rows moved to `docs/archive/progress-phase6.md` §7.
- **Removed**: stale follow-up F-9 (cockpit P1 label), resolved by LAN-155.
- **Changed**: follow-ups F-6 and the H3C alarm gap became LAN-159 / LAN-157; §1 lists the queued tickets.
  LAN-159 now also covers the health-score redesign. dev-14/15 fan fault moved to §3 as known and reported.
- **Changed**: PROJECT.md notes the demo access gate. No code change.

### LAN-156: Public cloud demo with access gate (2026-11-01)

- **Added**: `aion.demo.gate` + `scripts/demo_gate.py`: stdlib gate on `127.0.0.1:8767`, nginx `auth_request`
  target. PBKDF2-hashed code (never in the repo); 2 wrong codes per address lock it until `unlock`; 10 wrong
  codes per hour site-wide pause new logins for 1 h (open sessions keep working); 8 h HMAC session cookie
  (HttpOnly / Secure / SameSite=Strict). CLI: `serve`, `set-code`, `revoke`, `unlock`, `status`.
- **Added**: `deploy/cloud-demo/`: nginx (gate on every path, GET only, login rate limit, CSP and other
  security headers), hardened systemd units (no write paths, localhost-only network), fail2ban jail
  (80/443 only), certbot reload hook for Let's Encrypt IP certificates.
- **Fixed**: demo sanitizer leaked login names in device log phrasing (`SSH user X (IP: ...)`,
  `User X logged out`, `-User=X-IPAddr=`, `username ...: (X,`) and the report footer's organisation
  name and phone. Both are now replaced and the leak scan refuses to publish if either survives.
- Deployed to the cloud demo host; docs: `docs/ops-cloud-demo.md`. No cockpit API, collection, profile
  or threshold change. **Verified**: pytest, pyright, markdown lint clean; live gate lock/unlock checked.

### Chore: Markdown lint baseline and CI gate (2026-10-31, no Linear ticket)

- **Changed**: MD013 (line length) off in `.markdownlint.json` and `.pymarkdown.json`; it was 85% of
  findings, and hard-wrapping Chinese prose breaks sentences. The two configs now hold the same rules.
- **Changed**: `.markdownlintignore` also skips `droid-wiki/` (generated), `docs/archive/` (verbatim) and
  `tests/fixtures/` (probe records); these were 82% of editor findings.
- **Added**: `scripts/lint_markdown.py`: git-tracked `*.md` minus `.markdownlintignore`, run with
  `--config .pymarkdown.json` (pymarkdown never auto-loaded that file). `lint_markdown.ps1` wraps it.
  CI runs it (`pymarkdownlnt==0.9.40`). Tests: `tests/test_lint_markdown.py`.
- **Fixed**: blank line after 51 CHANGELOG headings (MD022/MD032); `<x>` in backticks (MD033);
  `CLAUDE.md` starts with a heading (MD041). Maintained docs: 18 files, 0 findings.
- **Removed**: `check_markdown_line_length.py`, `wrap_markdown_lines.py` (it dropped list indentation)
  and their test.
- No code, profile, threshold or schedule change. **Verified**: pytest, pyright, markdown lint all clean.

### Chore: Windows dev-environment hardening (2026-10-31, no Linear ticket)

- **Added**: `.gitattributes` (`* text=auto`, binary assets). The index was already all LF;
  `git add --renormalize .` changes nothing. Working-tree endings still follow `core.autocrlf`.
- **Added**: `tests/test_ps1_encoding.py`: `scripts/*.ps1` must be ASCII or UTF-8 with BOM, because
  Task Scheduler runs them with Windows PowerShell 5.1, which reads BOM-less UTF-8 as GBK.
- **Fixed**: non-ASCII `→` / `—` removed from `_data_root.ps1` (comments) and `lint_markdown.ps1`
  (an error string).
- **Changed**: CI and `AGENTS.md` run `pyright src scripts tests`; `scripts/` was never type-checked in CI.
- **Changed**: seven text-mode `subprocess.run` calls in tests add `errors="replace"`, so a GBK
  child output fails the assertion instead of raising `UnicodeDecodeError`.
- **Docs**: `docs/conventions.md` adds「文本 I/O 与 Windows 编码」; `AGENTS.md` Commands covers the venv-only
  interpreter, pyright from a worktree, and `powershell.exe` for wrapper checks. PROGRESS: LAN-155 moved to done.
- No `src/` change, no profile, threshold, schedule or device change.
- **Verified**: pytest all passed (default and `PYTHONUTF8=1`), pyright `src scripts tests` 0 errors.

### LAN-155: Cockpit rebuilt, promoted to `/`, final polish and demo datasets (2026-10-31)

- **Added**: new `frontend/` (React + Vite, SVG charts, offline Geist, light/dark), dist committed. Gate `/` →
  home `/home` → overview (daily brief), fleet, risk ledger, timeline, operations, device dossier.
- **Added**: `cockpit/deck.py`; read-only `GET /api/days|fleet|timeline`, `/api/device/{id}[/trend]`; status and
  risk level reuse `read_model.assemble_day`. `/api/days` reports `dataset` (`local` / `demo`).
- **Added**: responsive system (content cap, 2K/4K zoom, ≤ 900 px phone shell with tab bar, risk cards);
  deploy base `AION_BASE` for sub-path builds; Factory-style buttons; count-up readouts.
- **Added**: `scripts/build_demo_dataset.py` / `aion.demo.sanitize`: sanitized demo data root (hostnames,
  sites, IPs, MACs, serials, accounts, paths), index rebuilt, leak scan, `DEMO_MANIFEST.json`; demo roots
  never fall back to the program inventory. `docs/ops-cloud-demo.md`.
- **Removed**: old workbench UI, `/api/overview|day|history`, `/api/device/{id}/history`, v1-only read-model
  functions and UI-source tests, `.agents/skills/verify-cockpit`.
- **Kept**: sqlite index schema, rebuild CLI, daily chain, `/export/*`, 127.0.0.1 bind, CSP.
- **Verified**: pytest 668 passed, pyright 0 errors, frontend build; browser pass at 1440, 2560, 3840,
  390 (portrait / landscape), 820; sanitizer run on 30 live days, independent grep clean.

### Docs: Refresh and restructure droid-wiki (2026-10-29, no Linear ticket)

- **Changed**: `droid-wiki/` re-synced to main `b9a8584` (was `d007dd5`). Vendor
  registry, collection, parser and day-loading pages now describe series command
  selection (`profiles/capabilities.py`), `plumbed_sections()`, `parse(commands=...)`
  as the planned table, the H3C `alarm_outcome` / `foreign_commands` chain, and the
  import-boundary rules. Stale `section_command_names` references removed.
- **Changed**: `overview/architecture.md` rewritten as C4-style views (context,
  containers, layered packages + exact dependency table from the import graph,
  runtime sequence, nightly Gantt, data lineage, deployment) plus an
  invariants-to-tests table. All Mermaid diagrams render-checked.
- **Removed/merged**: 59 → 49 pages; `fun-facts`, `by-the-numbers`,
  `cleanup-opportunities/*` (→ `background/tech-debt.md`), `features/scheduling`
  and `features/licensing-and-data-root` (→ daily workflow / deployment),
  `development-workflow` and `tooling` (→ contribute index / testing). Contributor
  lines, ticket citations and dated incident logs dropped. `.wiki-meta.json` updated.
- No code, test, profile, threshold, CI, or scheduling change. No device SSH.

### Docs: Slim agent instruction files (2026-10-29, no Linear ticket)

- **Changed**: `PROGRESS.md` is a short status board (769 → ~110 lines): active
  tickets, done index, production prohibitions, pitfalls, follow-ups. Former
  sections 1–5 moved verbatim to `docs/archive/progress-phase6.md`.
- **Changed**: `AGENTS.md` adds `Commands`, a write budget for `PROGRESS.md` /
  `CHANGELOG.md`, multi-agent worktree rules, and a no-`@droid` rule (Droid
  review is paid and on demand); the handoff rule now points to the budget.
- **Added**: `CLAUDE.md` imports `AGENTS.md`, so all agents share one rule file.
- **Moved**: closed LAN-121 validation reports and the LAN-144 bug report from
  `docs/` to `docs/archive/`; path mentions in `CHANGELOG.md` and the archive
  are updated (the only change to the verbatim snapshot).
- **Fixed**: stale `.cursor/` path in `verify-cockpit/MARKDOWN.md`;
  `docs/conventions.md` names the three agents that share `AGENTS.md`.
- No code, test, profile, threshold, CI, or scheduling change. No device SSH.

### LAN-154 follow-up: Tighten review-flagged tests (2026-10-29)

- **Scope**: tests only, from the last Droid review of PR #100. The
  empty-chain check in `test_parser_names_follow_the_collect_edit` removed
  the `alarms` rows and then asserted that no `alarms` rows were left, so it
  could not fail. It now passes that table through `H3CPlugin.parse` and
  asserts `inputs.alarms == []` and `alarm_outcome == "unevaluated"`.
  `import ast` moves to the top of `tests/test_lan149_regression.py`.
  `_FrozenDateTime.now` in `tests/test_lan154_regression.py` builds its
  instant from `_FIXED` instead of repeating the literal.
- **Unchanged**: all source under `src/`, fixtures, baselines, and expected
  values. LAN-154 merged on main as `ecf063f` (PR #100).
- **Tests**: `pytest tests`: 701 passed, 51 subtests. `pyright src tests`:
  0 errors.

### LAN-154: Pass the planned command table into plugin.parse (2026-10-27)

- **Scope** (PR #100): `collect._parse_outputs` and `_collect_profile` pass the planned
  `commands` into `plugin.parse`. `VendorPlugin.parse` gains keyword-only
  `commands: Sequence[CollectCommand] | None = None` (the plan for this run,
  not the execution result; plugins that do not use it ignore it). H3C
  standard builds the alarm chain from `plumbed_sections()` rows in that
  table, in table order, and still checks it with `h3c_supplied_alarm_names`.
  `commands is None` falls back to `H3C_ALARM_CANDIDATES`. A non-None table
  with no `alarms` rows is an empty chain and stays unevaluated (fail-closed;
  it does not restore the candidate names). The chain is not filtered by
  `result.ok`, raw keys, or meta. `plumbed_rename_sections(vendor, declared)`
  is the dict/key check from the old `_rename_plumbed` and does not look up a
  plugin. `apply_series_commands` takes `rename_sections` (default empty, so
  no renames). `get_standard_commands` passes
  `plumbed_rename_sections(vendor, plugin.plumbed_sections())`.
  `section_command_names`, `_vendor_standard_commands`, and `_rename_plumbed`
  are deleted. `capabilities.py` no longer imports `aion.vendors`.
- **Allowlist**: the `aion.profiles.capabilities` → `aion.vendors` exception
  is removed. A new check rejects any `aion.*` import from the root package
  `aion`. The basic and standard facade exceptions stay, so
  `{aion.profiles, aion.vendors}` stays. The synthetic unlisted-site example
  moved from the deleted capabilities edge to `aion.profiles.basic` →
  `aion.vendors` because that exception was removed.
- **Unchanged**: `parse_h3c_standard` signature, regexes, Huawei and DPtech
  parse logic, `SeriesProfile`, the USG9560 registration, meta/data/analysis
  JSON fields, the basic command table, and P0–P3. No new dependency. No
  device SSH, no `--all`, and no write to production `raw/` `data/`
  `reports/` `backups/` `logs/` or SQLite. Does not close LAN-121.
- **Tests**: `pytest tests`: 701 passed, 51 subtests. `pyright src tests`:
  0 errors. Standard fixture baselines were recorded on `bbd52fb` before the
  source change. A function-local `from aion.vendors import get_plugin` in
  `capabilities.py` failed `test_capabilities_does_not_import_vendors`.
  Filtering the H3C alarm chain by `raw_outputs` keys failed
  `test_rejected_alarm_absent_from_raw_stays_on_the_chain` (`inputs.alarms`
  became `[]` instead of `["alarm"]`). Those probes were reverted.
- **Review follow-up**: the helper is named `plumbed_rename_sections`, so it
  no longer shares a name with the `rename_sections=` keyword. The module
  docstring in `capabilities.py` is reflowed. The empty-chain test now also
  runs `load_day` / `analyze_day` and asserts one `command_failed` 未评估
  hint, health score 100, and outcome `parse_warning`. LAN-154 test temp
  roots are removed after each test. The baseline test reuses the vendor
  tests' fixture loaders instead of copying them; the S5720 mapping moved
  from a `setUp` into `test_huawei_standard._load_s5720_raw`.

### LAN-153: Import boundary test and VendorPlugin.plumbed_sections (2026-10-27)

- **Scope**: `tests/test_import_boundaries.py` (new, stdlib `ast` only).
  `VendorPlugin.plumbed_sections() -> dict[str, tuple[str, ...]]` is the
  rename allowlist. `HuaweiPlugin` and `DPtechPlugin` return `{}`.
  `capabilities._rename_plumbed` calls that method instead of probing with
  `getattr`. H3C's `plumbed_sections` is unchanged. The dict and
  non-empty-string key checks stay. The local `from aion.vendors import
  get_plugin` in `_rename_plumbed` stays for PR2. No parser, command table,
  SeriesProfile, collect, Basic, P0–P3, risk-rule, or stored JSON change.
  `section_command_names` and `_vendor_standard_commands` are unchanged. No
  new dependency. No device SSH, no `--all`, and no write to production
  `raw/` `data/` `reports/` `backups/` `logs/` or SQLite. Does not close
  LAN-121.
- **Allowlist** (source module → target package). The functions that import
  the target must equal the listed set. A missing name is a stale exception.
  Any other function, and any module-level import, fails as
  `unlisted site <source> -> <target>: <function or <module>>:<line>`:
  - `aion.profiles.capabilities` → `aion.vendors`: temporary. Delete this
    entry when LAN-154 (PR2) merges. Sites: `_rename_plumbed`,
    `_vendor_standard_commands`.
  - `aion.profiles.basic` → `aion.vendors`: long-term registry facade since
    R1. Sites: `get_basic_commands`, `supports_basic_profile`.
  - `aion.profiles.standard` → `aion.vendors`: long-term, same reason.
    Sites: `get_standard_commands`, `supports_standard_profile`.
  - `aion.config` → `aion.thresholds`: long-term. `_validate_settings` reuses
    threshold parsing. This ticket does not break that cycle.
- **Cycles**: Allowlisted edges are removed and that package graph must have
  no cycle. On the full graph, strong components with more than one package
  must equal `{aion.config, aion.thresholds}` and
  `{aion.profiles, aion.vendors}`. LAN-154 deletes only the capabilities edge.
  The basic and standard facades stay, so the profiles/vendors component
  stays. An extra or larger component fails and names its packages. The
  unused `type_checking_imports` helper is gone.
- **Tests**: `pytest tests`: 694 passed, 40 subtests. `pyright src tests`:
  0 errors. Guard checks were reverted and are not in this change. A
  function-local `from aion.profiles import standard` in
  `src/aion/parsers/h3c_basic.py` failed
  `test_parsers_do_not_import_forbidden_packages`. Removing the local import
  in `_vendor_standard_commands` failed
  `test_allowlist_entries_are_not_stale`. An extra function importing
  `aion.vendors` from `capabilities.py`, and a module-level
  `import aion.vendors` in `profiles/basic.py`, failed the same test as
  unlisted sites. A function-local `from aion import paths` in
  `src/aion/thresholds.py` failed
  `test_full_package_components_match_the_known_set`. Those probes were
  reverted.

### Docs: Sync ticket and merge status (2026-10-27)

- **Scope**: `AGENTS.md` (active ticket), `PROGRESS.md` (status lines and a
  2026-10-27 decision entry), this file. No code, test, profile, report, or
  wrapper change. No collection, no device SSH, no `--all`.
- **Registration correction**: LAN-151 (`8ac01d4`, PR #94) and LAN-149
  (`0f6a474`, PR #90) were recorded as "this branch, not merged"; their status
  lines and changelog entries now say merged. LAN-121 is Done in Linear since
  2026-10-20 (closed by the owner as stale); `AGENTS.md` now names LAN-152, which
  is In Progress in Linear, as the active ticket. The Linear project AI-OM-Platform is back to In Progress with a
  current summary.

### LAN-151: Align CI dependency resolution with pyrightconfig.json (2026-10-23)

- **Scope**: `.github/workflows/ci.yml` (creates `.venv`, installs dependencies
  into it, runs pytest and pyright from it), `docs/conventions.md` (CI bullet
  notes the venv). No source, test, parser, profile, report, or wrapper change.
  No runtime dependency added. No model call, no device SSH, no `--all`, and no
  write to production `raw/` `data/` `reports/` `backups/` `logs/` or SQLite.
  Does not close LAN-121. Merged on main as `8ac01d4` (PR #94).
- **Before**: CI installed requirements into the runner's setup-python
  environment. `pyrightconfig.json` points `venvPath: "."` / `venv: ".venv"` at
  a venv the runner never created, so pyright logged
  `venv .venv subdirectory not found` and resolved imports from the system
  site-packages instead of the configured venv (still 0 errors).
- **After**: CI creates `.venv` in the workspace, installs `requirements.txt`
  plus `pytest==9.1.1` and `pyright==1.1.411` into it, and runs `pytest tests`
  and `pyright src tests` from `.venv/Scripts/python.exe`. Runner dependency
  resolution now matches the local machine and the pyright venv warning is gone.
- **Tests**: local `pytest tests`: 632 passed, 21 subtests. `pyright src tests`:
  0 errors. On the PR, the CI run must be green and the `Type check` step log
  must not contain the venv warning.

### LAN-150: Commit-level CI workflow (2026-10-22)

- **Scope**: `.github/workflows/ci.yml` (new: `pytest tests` and `pyright src tests` on push to
  `main` and on `pull_request`), `docs/conventions.md` (CI pyright bullet points at the
  workflow). No source,
  parser, profile, report, registration, or wrapper change. No runtime dependency added;
  `pytest` and `pyright` are dev tools already used locally and are pinned in the workflow to
  the local versions. No model call, no device SSH, no `--all`, and no write to production
  `raw/` `data/` `reports/` `backups/` `logs/` or SQLite. Does not close LAN-121. Merged on
  main as `db79593` (PR #92).
- **Before**: Actions was enabled (`allowed_actions: all`), but no workflow ran on push or on
  `pull_request` `synchronize`. PR #90 head `5561c33` reported 0 check runs and an empty
  `statusCheckRollup`, so API-based PR reviewers saw no CI status for the head commit.
- **After**: Every push to `main` and every PR update (including `synchronize`) runs the unit
  suite and the type check on GitHub and posts check runs on the head commit, so reviewers
  and the GitHub API see CI status. The CI job runs on `windows-latest`: the LAN-130 recovery
  lock is
  kernel32-based (`src/aion/recovery/lock.py`), so its tests cannot run on a Linux
  runner. The first run on `ubuntu-latest` failed 33 of them (`LockError(0)`) while
  601 passed. The job also pins `TEMP`/`TMP` to the long form
  `C:\Users\runneradmin\AppData\Local\Temp`, because the windows-latest default is
  the 8.3 short form and made `tempfile` paths differ from their `Path.resolve()`
  expansion.
- **Tests**: local `pytest tests`: 632 passed, 0 failed, 0 skipped. `pyright src tests`:
  0 errors. Both workflow YAML files parse. This PR is the first in the repository to
  carry CI checks. Its first CI run (`ubuntu-latest`) failed 33 kernel32 lock tests while
  601 passed, which moved the job to `windows-latest`. The first `windows-latest` run
  then failed only `test_data_root.py::test_settings_override_absolute_and_relative`
  (631 passed; the runner's 8.3 `TEMP` quirk), fixed by the long-form `TEMP`/`TMP` pin.
  The merged head `f55ff47` then passed all checks on `windows-latest`.

### LAN-149: Series-scoped standard temperature command for USG9560 (2026-10-22)

- **Scope**: `src/aion/profiles/capabilities.py`; `get_standard_commands` and
  `get_basic_commands`; collect reads same-day `identity.json` `software_version`
  and passes inventory `model` plus that string into command lookup and
  `plugin.parse`. Huawei USG temperature rows. H3C alarm candidate walker
  with no production fallback registered. `load_day` warns when every alarm
  candidate is non-table text. Tests: `tests/test_lan149_regression.py`,
  `tests/fixtures/huawei_usg9560_standard/temperature.txt`, and
  `tests/fixtures/h3c_s9810_standard/alarm.txt` (sanitized 2026-10-22 S9810
  `display alarm`). Docs:
  `docs/profiles.md`, `docs/reporting.md`. No Basic command added. No P0–P3,
  threshold, deduction, inventory, wrapper, or Task Scheduler change. No
  `--all`. No write to production `raw/` `data/` `reports/` `backups/` `logs/`
  or SQLite. Does not close LAN-121. Squash-merged on main as `0f6a474` (PR #90).
- **Before**: USG9560 `display temperature all` failed with too many parameters,
  so temperature stayed unevaluated. `display health` on that device is a
  CPU/memory table. Five H3C devices on three software trains (Comware 5.20 Release
  2202P06 and 1513P62, and Comware 7.1.070 Release 6113) reject `display alarm`.
  `display trapbuffer` is not a current-alarm source.
- **After**: A registered series may replace or append one standard CLI when
  the vendor, model token, and verified software token all match. USG9560
  collects `display temperature` only when same-day identity software contains
  `V500R001C60SPC500`. Any other release keeps `display temperature all`.
  Parsed rows keep slot, sensor, status, current °C, and Fatal as `upper_c`.
  All-NORMAL output does not open `temperature_abnormal`. A non-NORMAL status
  still uses deduction 5. CPU/memory health still leaves the temperature
  warning in place. Unknown models keep `display temperature all`. H3C
  production alarms stay `display alarm` only, so those five warnings stay
  unevaluable. Alarm text that is not an alarm table is omitted from `inputs`.
  If the chain accepts no alarm table, that text is `foreign_commands` and the
  section stays unevaluated. The multi-chassis header is not an alarm row.
  Review round 2 on PR #90.
- **Review round 3 (PR #90)**:
  - The production single-`alarm` path uses the same candidate validation as
    a chain. Successful non-table text on an ordinary model is
    `foreign_commands`, `inputs.alarms` is empty, and the section stays
    unevaluated. A four-field log line is no longer counted as an alarm.
  - Alarm rows are read with the columns of their own header
    (`Slot Level Info`, `Slot CPU Level Info`, `Chassis Slot CPU Level Info`).
    A row counts only when it fills every column and its level is a known
    severity word. Three-column rows parse. Multi-chassis rows set
    `max_severity` (F-5 closed). A header followed only by rows that do not
    fit is `unparsed`: not declared, not a valid zero, and a later candidate
    can still supply the table. `No alarm information.` stays a valid zero.
  - `model_has_series` and `software_has_token` share one `_has_whole_token`
    helper.
  - The `foreign_commands` warning reads 「不是告警表或行无法解析」.
  - `_SECTION_DEFAULTS` is removed. `section_command_names` takes the
    parser's own declared generic names (`generic_names`) and only applies
    series edits, so the generic chain has one owner and a new vendor or
    section needs no registry entry.
  - `test_lan125_regression` records the names a parser reads at runtime
    (in addition to the literal `_text(outputs, "...")` scan), so a
    candidate chain that reads a variable name is still checked against
    the vendor command table.
- **Replay (round 3)**: read-only re-parse of stored 2026-10-22 H3C
  `display alarm` text, no writes. S9810 stops counting the header row
  (`active_count` 2 → 1) and `max_severity` null → `ERROR`. The
  `power_fault` finding is the same, so scoring is unchanged. The other seven
  H3C devices are unchanged; the five rejecting S5120 / S5130S stay
  unevaluated.
- **Replay**: Temp root `temp/lan149-replay` only. Stored 2026-10-22 still
  shows the same six `command_failed` rows. A separate temp simulation of the
  verified temperature text clears only that USG warning. Production hashes
  were unchanged.
- **Tests (through round 3)**: `pytest tests` 668 passed, 0 failed, 0 skipped,
  29 subtests, exit 0. `pyright src tests` 0 errors.
- **Review round 4 (PR #90)**: Merge commit `a16cd28` brings `origin/main`
  `8ac01d4` (LAN-150 / PR #92 and LAN-151) onto this branch. Doc conflicts
  kept both the merged
  CI records and the LAN-149 notes. Workflow files were not rewritten.
  A rejected `alarm` candidate plus a fallback that runs and returns
  non-table text now shares one `command_failed` hint. The hint names the
  execution failure and the successful invalid output, and does not say
  every command failed. Invalid text stays in `foreign_commands` and out of
  `inputs.alarms`. All-failed, all-invalid, a valid fallback table, and a
  valid zero keep their previous wording. `docs/reporting.md` states the
  single-hint rule.
- **Tests (round 4)**: `pytest tests` 668 passed, 0 failed, 0 skipped,
  29 subtests, exit 0. `pyright src tests` 0 errors.
- **Review round 5 (PR #90)**: A punctuation-suffixed alarm header (`Info:`,
  `Info.`) matched the header regex and raised `ValueError` from
  `tokens.index("info")`, failing the whole standard parse. Those tokens are
  not a header. The alarm text stays unevaluated and stack, environment, and
  clock still parse. A wrapped Info line is an alarm only when the fields
  before `Level` are the chassis id (digits) or slot/CPU index (digits or
  `-`) named by that header. `port link error on board 3` and
  `link error detected at 08:00` do not increase `active_count` or
  `max_severity`. Real three-column, four-column, and multi-chassis rows,
  including the saved S10506 fixtures, keep their levels. The five rejecting
  H3C devices stay unevaluated. No Basic command, P0–P3, threshold,
  deduction, Task Scheduler, workflow, or production data change.
- **Tests (round 5)**: `pytest tests` 671 passed, 0 failed, 0 skipped,
  36 subtests, exit 0. `pyright src tests` 0 errors.
- **Review round 6 (PR #90)**: Removed the synthetic multi-chassis sample
  `tests/fixtures/h3c_s10506_standard/alarm_chassis.txt`. The fixture is the
  sanitized 2026-10-22 S9810 `display alarm` capture at
  `tests/fixtures/h3c_s9810_standard/alarm.txt`: the header is not an alarm
  row, the only data row is `Chassis 2 power 4 is faulty.`, and
  `max_severity` is `ERROR`. No invented alarm row was added.
  `_split_failed_empty` is the shared failed/empty classification for
  `_uncovered_section_message` and `_alarm_section_warning`. `_error_detail`
  is the shared error clip. `tried` names are already in the command meta.
  Warning text is unchanged, and a mixed chain still emits one
  `command_failed` hint. The USG9560 `V500R001C60SPC500` gate and the round 5
  parser checks stay. The five rejecting H3C devices stay unevaluated. No
  Basic command, P0–P3, threshold, deduction, Task Scheduler, or production
  data change.
- **Tests (round 6)**: `pytest tests` 671 passed, 0 failed, 0 skipped,
  36 subtests, exit 0. `pyright src tests` 0 errors.
- **Review round 7 (PR #90)**: A series `replaces` edit applies only when the
  existing command's `section` is the profile's section. A missing target, or
  a target in another section, leaves the command table unchanged and does
  not append, so another section's command and its unevaluated warning stay.
  `verified_software` is the selection gate: a blank token, missing identity,
  or any other release keeps the generic command and does not clear an
  unevaluated temperature warning. The unreachable
  `_warn_foreign_alarm_text` helper is removed. The single `command_failed`
  hint for foreign alarm text still comes from `_alarm_section_warning`.
  `parse_h3c_standard` no longer imports `aion.profiles`. The H3C plugin
  passes the series-edited alarm names. No Basic command, P0–P3, threshold,
  deduction, Task Scheduler, or production data change. The five rejecting
  H3C devices stay unevaluated.
- **Tests (round 7)**: `pytest tests` 677 passed, 0 failed, 0 skipped,
  36 subtests, exit 0. `pyright src tests` 0 errors.
- **Review round 8 (PR #90)**: A `replaces` edit whose new logical name
  already belongs to another command leaves the command table unchanged.
  `section_command_names` applies the same profiles collect applies, so the
  parser chain rejects that collision too.
  A rename applies only for H3C alarms, the section whose parser recomputes
  names through `section_command_names`. Other sections may change the CLI
  string and must keep the logical name. A command declared for exactly one
  parser section carries that section tag; a command declared for several
  sections stays untagged. `docs/reporting.md` keeps `foreign_commands` and
  the single merged `command_failed` hint and points at `docs/profiles.md`
  for series selection and H3C alarm layout.
  H3C `_ALARM_INPUTS` keeps only `logs`. The generic alarm chain is
  `H3C_ALARM_CANDIDATES` alone.
  `tests/fixtures/huawei_usg9560_standard/temperature.txt` is the stored
  2026-10-22 `display temperature` capture (61 NORMAL sensors, abnormal 0).
  The previous fixture was a trimmed excerpt and its E3MB row did not match
  a stored row. The USG9560 `V500R001C60SPC500` gate and the five rejecting
  H3C devices stay unevaluated. No Basic command, P0–P3, threshold,
  deduction, Task Scheduler, or production data change.
- **Tests (round 8)**: `pytest tests` 682 passed, 0 failed, 0 skipped,
  40 subtests, exit 0. `pyright src tests` 0 errors.
- **Review round 9 (PR #90)**: H3C alarms record `alarm_outcome`. `rows` and
  `empty` (explicit no-alarm text, or a recognized header with no data rows)
  are a valid result. `unevaluated` keeps one `command_failed` hint when the
  only successes are blank, including a rejected primary plus a blank
  fallback. Huawei and DPtech do not set the field, so a blank Huawei
  `alarm_active` success stays silent. The rename allow-list is
  `h3c_plumbed_inputs()` (alarms only), read by the H3C plugin.
  `RENAME_PLUMBED_SECTIONS` is removed. A section the parser does not read
  raises when commands are selected, so the generic command is not replaced.
  `verified_software` still gates USG9560: another release, a missing
  identity, or an unreadable identity keeps `display temperature all`.
  `tests/fixtures/huawei_usg9560_standard/temperature.txt` is the full
  2026-10-22 14:11:27 `display temperature` probe (git blob: 120 LF lines,
  61 NORMAL sensors), not an excerpt. The five rejecting H3C devices stay
  unevaluated. No Basic command, P0–P3, threshold, deduction, Task
  Scheduler, or production data change.
- **Tests (round 9)**: `pytest tests` 686 passed, 0 failed, 0 skipped,
  40 subtests, exit 0. `pyright src tests` 0 errors.
- **Final verification (PR #90)**: The temperature provenance test compares
  newline-normalized text. The git blob is 120 LF lines; a checkout may
  rewrite those endings, and the test does not require raw CRLF bytes.
  `docs/profiles.md` says the same. No command-selection or parser change.
  No Basic command, P0–P3, threshold, deduction, Task Scheduler, or
  production data change.
- **Tests (final verification)**: `pytest tests` 686 passed, 0 failed,
  0 skipped, 40 subtests, exit 0. `pyright src tests` 0 errors.

### LAN-148: Parse USG9560 and AC6005 standard environment tables (2026-10-21)

- **Scope**: `src/aion/parsers/huawei_standard.py` (power, fan, and temperature
  row parsers, and temperature source / `inputs` selection). Fixtures:
  `tests/fixtures/huawei_usg9560_standard/`, `huawei_ac6005_standard/`. Tests:
  `tests/test_lan148_regression.py`. `docs/reporting.md` states that `health`
  is a temperature read only when it contains temperature rows. No command
  table, P0–P3, threshold, deduction, inventory, wrapper, or Task Scheduler
  change. No device SSH, no `--all`, and no write to production `raw/`
  `data/` `reports/` `backups/` `logs/` or SQLite. Does not close LAN-121.
  Merged on main as `38208d9`.
- **Before**: Those layouts parsed as count 0 with `source` set, so the report
  showed `environment_unparsed`. USG `display health` is a CPU/memory table
  and was still recorded as temperature `source: health`. The composite
  `Abnormal(0)/Normal(2)` was not an item. AC `NORMAL 58 0 35` was not split
  into status, upper, lower, and current.
- **After**: USG power is 2 items (`16` and `17`, online `Yes`, mode `DC`,
  state column `Normal`, `composite` `Abnormal(0)/Normal(2)`). That composite
  is not `state`, so it is not `env_power_fault`. USG fans are slots 18 and
  19, each `Yes` at `50%`, mode `AUTO`, `state` null. USG temperature `source`
  is null and `inputs.temperature` is `["temperature"]` only. A failed
  `temperature` command therefore emits `command_failed` and does not look
  healthy. AC temperature is one `TEMP` row, status `NORMAL`, upper 58, lower
  0, current 35, `abnormal` 0, `max_c` 35. AC power is `PWRI` / `Yes` / `AC` /
  `Normal`. AC fan is `Slot 0` / `FAN0` / `Normal`. A `health` text that does
  contain temperature rows still falls back with `source: health`. S12700 and
  S5720 fixtures are unchanged. Unrecognized fan text still warns.
- **Replay**: Temp root `temp/lan148-replay` only, from stored 2026-10-20
  standard text for these two layouts. No collector, report, or registration
  run. Production raw, `environment.json`, `reports/2026-10-20/analysis.json`,
  and `data/cockpit.sqlite` SHA-256 values were unchanged.
- **Tests**: `pytest tests` 632 passed, 0 failed, 0 skipped, 21 subtests, exit 0.
  `pyright src tests` 0 errors.
- **Review fix (round 1, docs only)**: `droid-wiki/systems/parsers/index.md`
  marks the Huawei temperature fallback as conditional in the mermaid graph,
  the declared-inputs table, and the fallback paragraph: `temperature` is
  preferred whenever it is non-blank, and `health` is used only when it parses
  to at least one temperature row. The generic fallback sentence no longer
  implies that every fallback is chosen from primary blankness alone.
  `droid-wiki/primitives/profiles.md` and `docs/profiles.md` now say the parser
  prefers the primary instead of "picks whichever returned usable text", and
  the `health` row of the Huawei command table marks it as the temperature
  fallback (only when the output holds temperature rows). The LAN-125 decision
  line in `PROGRESS.md` cross-references the LAN-148 refinement. No parser,
  command table, risk, threshold, or deduction change. `pytest tests` 632
  passed, 21 subtests, exit 0; `pyright src tests` 0 errors.

### Wiki: Refresh Pages, Add Recovery Page, Remove Video (2026-10-21)

- **Scope**: User-requested housekeeping, no Linear ticket. `droid-wiki/` only, plus this record
  and the LAN-147 status line in `PROGRESS.md`. No `aion` runtime code change; no profile,
  command-table, threshold, or scheduling change. No collection, no device SSH, no Task
  Scheduler edit, and no write to production data.
- **Wiki update**: pages refreshed to the merged state of main (`d007dd5`): new
  `systems/recovery.md` page, refreshed statistics in `by-the-numbers.md`, coverage of the two
  GitHub Droid workflows and the pipeline lock, stale `.cursorignore`/`.vscode` references
  removed, and the two remaining ticket citations stripped. `.wiki-meta.json` page order
  updated (59 pages).
- **Video removal**: the committed `droid-wiki/video/` files (`overview.mp4`, poster, two
  caption tracks) were deleted, and the local gitignored `.factory/video/` build workspace
  (about 1.3 GB) was removed. The overview video is postponed to project wrap-up.
- **Registration correction**: LAN-147 was recorded as "this branch, not merged" although its
  squash merge is on origin/main as `d007dd5` (PR #87); `PROGRESS.md` and this entry now say
  merged. LAN-121 stays open.

### LAN-147: Parse remaining H3C standard environment tables (2026-10-20)

- **Scope**: `src/aion/parsers/h3c_standard.py` (`_parse_powerid_table`,
  `_parse_fan_trays`, `_parse_temperature`, and the power/fan fallbacks that
  call them). Fixtures: `tests/fixtures/h3c_s9810_standard/`,
  `h3c_s5120ei_standard/environment.txt`, `h3c_s5120si_standard/environment.txt`,
  `h3c_s5130s_standard/power.txt`. Tests: `tests/test_lan147_regression.py`.
  No command table, P0–P3, threshold, deduction, inventory, wrapper, or Task
  Scheduler change. No device SSH, no `--all`, and no write to production
  `raw/` `data/` `reports/` `backups/` `logs/` or SQLite. Does not close
  LAN-121. Merged on main as `d007dd5` (PR #87).
- **Before**: Those layouts parsed as count 0 with `source` set, so the report
  showed `environment_unparsed`. S9810 Chassis 2 PowerID 4 `Fault` never became
  a power item. The existing `display alarm` row still produced
  `alarm_power_fault`. S5120-EI fan `State : Fault` was already `env_fan_fault`.
  S5120-EI temperature `59` against upper `55` was not an item, so it was
  unevaluated rather than normal.
- **After**: S9810 power is 8 items, one `2/PWR4` `Fault`. Fan-tray output is
  4 trays and 24 speed rows, all `Normal`. Chassis temperature is 41 items
  (`1 / 1 / hotspot 1` = 28°C, warning limit 80; `1 / 10 / hotspot 2` = 48°C).
  S5120-EI `37` stays `Normal`; `59` with upper `55` is `AboveUpper` and
  `abnormal` stays 0, so no new `temperature_abnormal` P2. S5120-SI hotspot
  rows keep slot 1 and warning limit 105 (`45` and `60`, both `Normal`).
  S5130S power is two `Normal` / `AC` rows. A parsed alarm sample still yields
  only `alarm_power_fault` (P1, deduction 8); `env_power_fault` stays deduped.
  S5120-EI `env_fan_fault` stays P1. Unrecognized text in another section still
  warns. S10506 rows do not shift into the chassis columns.
- **Replay**: Temp root `temp/lan147-replay` only, from stored 2026-10-20 raw.
  No collector, report, or registration run. Production raw, `environment.json`,
  `reports/2026-10-20/analysis.json`, and `data/cockpit.sqlite` SHA-256 values
  were unchanged.
- **Tests**: `pytest tests` 620 passed, 0 failed, 0 skipped, 21 subtests, exit 0.
  `pyright src tests` 0 errors.

### LAN-146: State each port's own Down count (2026-10-20)

- **Scope**: `alarm_text.brief_problem`, `risk_engine` port-down rows, and
  `day_trends` port-down entries. Docs: `docs/reporting.md` and the analysis
  wiki notes. Tests: `tests/test_lan146_regression.py`. No parser, profile,
  threshold, deduction, inventory, wrapper, or Task Scheduler change. No device
  SSH, no `--all`, and no write to production `raw/` `data/` `reports/`
  `backups/` `logs/` or SQLite. Does not close LAN-121. Merged on main as
  `5396e60` (PR #86).
- **Misread**: After `collapse_port_repeats`, `brief_problem` kept `items[0].title`.
  That title already said the first port's 「当日 N 次」, then the sentence listed
  the other ports. `day_trends._entry` copied that group sentence onto every
  port row. Stored 2026-10-20 `analysis.json` shows it: dev-20 says 「当日 6 次」
  while the five ports sum to 30 (max 18); dev-08 says 「当日 2 次」 while the
  six ports sum to 36 (max 18). Deduction on each row was already 3.
- **Fix**: A multi-port Down sentence states the port count and the summed event
  count, then up to four `name×count` labels in first-seen order. One port still
  says 「当日 N 次 up/down」 when N > 1. The risk row gains `port_repeats`.
  `repeat_count` remains the max and `sample_count` remains the sum. A trend row
  for `alarm_port_down` uses that port's own count. Without a per-port count, a
  multi-port sentence is not copied; the row says 「次数见明细」. A one-port
  legacy sentence that names no other port is unchanged.
- **Replay**: Temp root `temp/lan146-replay` only, from the stored 2026-10-20
  dev-08 and dev-20 logs plus the stored 2026-10-19 analysis. Production
  `reports/2026-10-20/analysis.json`, `reports/2026-10-19/analysis.json`, and
  `data/cockpit.sqlite` SHA-256 values were unchanged. Replay sentences:
  dev-20 「5 个端口共 30 次：…29×6、…45×2、…40×18、…43×2 等」; dev-08 「6 个端口共
  36 次：…40×2、…29×18、…42×2、…41×2 等」. Each trend row names one port and that
  port's count, including …38×2 and …30×10. Both rows stay P2, deduction 3.
- **Tests**: `pytest tests` 602 passed, 0 failed, 0 skipped, 21 subtests, exit 0.
  `pyright src tests` 0 errors.

### LAN-144: Stop false DPtech backup diffs and H3C legend counts (2026-10-19)

- **Scope**: `backup_continuity.py`, `h3c_basic.py`, `tests/test_lan144_regression.py`,
  and this review note. No new dependency. No basic-profile command. No P0–P3 or
  deduction change. No Task Scheduler edit. No recovery-coordinator deploy.
  No `--all`, no device SSH, and no write to production `raw/` `data/` `reports/`
  `backups/` `logs/`. Merged on main as `d9f8610` (PR #80). Does not close LAN-121. Related to LAN-121.
  Open PR #59 is not modified.
- **Backup compare**: A DPtech `%@%@` ciphertext is one token and is re-encoded on
  each `show running-config`. A weekday inside that token was stripped first, and
  the `$digit$` rule then replaced only an inner slice, so two encodings did not
  compare equal. The whole token is now `<CIPHER>` before the timestamp pass and
  before that rule. `Building configuration...` and `Current configuration:`
  are preamble and are dropped. Lone `!` lines were already dropped. A real
  added command is still `changed`. Health score and `backup_missing` deductions
  stay as documented in `docs/reporting.md`. A one-space indent difference that
  is already in the stored 2026-10-18 versus 2026-10-19 `.cfg` bytes is left
  as `changed`; stripping indent is not part of this fix.
- **H3C brief**: After the first `Interface` header, the bridge-mode legend
  (`Brief information...`, `Link: ADM - ...`, Speed/Duplex/Type) was counted as
  rows, and `Link:` became a false `admin_down`. Those lines are skipped. A real
  `ADM` link row is unchanged.
- **Review**: `docs/archive/bug-report-2026-10-19.md`. Baseline before the fix:
  `pytest tests` 596 passed, 21 subtests, exit 0; `pyright src tests` 0 errors.
- **Tests**: `tests/test_lan144_regression.py` calls `parse_h3c_basic` and
  `analyze_day(load_day(...))`. `pytest tests`: 599 passed, 21 subtests, exit 0.
  `pyright src tests`: 0 errors.

### LAN-143: Correct Missed-Window and Recovery Ops Notes (2026-10-19)

- **Scope**: Documentation only. No Python, PowerShell, tests, config templates, `.gitignore`,
  or other runtime files. No Task Scheduler edit. `config/recovery.yaml` was not created.
  No collection, no device SSH, no network probe, and no rewrite of production
  `raw/` `data/` `reports/` `backups/` `logs/` or SQLite. Not a deploy approval.
  Does not close LAN-121. Does not authorize a recovery-task registration, a scheduler edit,
  a manual recollection, or a 2026-10-15 backfill.
- **Merge facts**: On current `main`, LAN-130 is squash `78b48d7` (PR #62), LAN-131 is squash
  `727fc05` (PR #64), and LAN-132 is squash `ad25ff4` (PR #66). `PROGRESS.md` had still called
  LAN-130 In Review / not Done and LAN-132 READY_FOR_REVIEW / not merged. Those status lines
  now say Done and cite those commits. LAN-131's Done line was already correct.
- **StartWhenAvailable**: The four daily runbooks no longer say a missed window is caught up
  after boot, and no longer say the four tasks start together in the same second after a wake.
  The flag is not safe serial recovery and does not promise dependency order. Recorded facts:
  on 2026-10-15, standard, report, and registration had no wrapper log and
  `NumberOfMissedRuns` stayed 1 at 16:46 and at 2026-10-16 00:23; the operational log was
  disabled, so no event states an engine reason. Same-second starts on 2026-09-25,
  2026-09-26, and 2026-10-08 are the overlap record and predate the pipeline lock.
  A lock conflict now exits 3 and skips the stage. That skip is not a queue.
- **Recovery status**: LAN-130 code is on main and is not registered. The 2026-10-19 LAN-142
  preflight stays `READY_FOR_OPERATOR_DECISION`. No safe office-network anchor was recommended.
  Host, port, timeout, and fallback are not approved. `config/recovery.yaml` is absent.
  LAN-121 is not finally accepted. `docs/ops-windows-recovery.md`, `docs/conventions.md`,
  the five Windows schedule notes, and the wiki pages that still said the wrappers had no lock
  use this same wording.
- **Not claimed**: That Task Scheduler skipped the 2026-10-15 stages because the triggers have
  an empty `EndBoundary`. The Microsoft remark and the task XML are consistent with that
  reading. The operational log does not say it.

### LAN-132: Judge the Pager and the Prompt on the Visible Screen (2026-10-18)

- **Scope**: SSH read loop only (`src/aion/ssh/client.py`). No change to `config_command_timeout`,
  `max_more_pages`, command tables, inventory, daily wrappers, or Task Scheduler. No hostname,
  address, or device branch. No production `--all`, no device SSH, and no production artifact
  change. Does not close LAN-121. Synthetic tests do not prove the live device.
- **Misread**: The raw tail can still hold a More token about 595 bytes before the end: 24
  backspaces, 24 spaces, 24 backspaces, then the prompt padded to the 200-column PTY.
  `_paging_more_span` scans only the last 512 raw bytes, so it does not send a space.
  `_looks_like_prompt` used to read that raw line, still saw the More text, and rejected the
  prompt. The read then hit the idle timeout. Deleting the backspace characters leaves the More
  text in place. Widening the 512 window does not apply the overwrite.
- **Fix**: `_terminal_visible` applies backspace, DEL, CR, and CSI cursor motion. The pager check
  and the prompt check share that screen, cached until the buffer changes or an active pager is
  consumed. An erased marker is not active and does not get a space. A marker that is still
  visible at the tail still gets one space. Queued bytes are read before the decision. An
  erase-only read still returns the raw buffer. `_clean_output` renders the same screen, then
  drops a trailing prompt. Whitespace-only lines after a redrawn prompt do not keep that prompt
  in the command text.
- **Review round 1 (PR #66)**: The ready-chunk drain re-checks the idle deadline on every chunk
  and before the prompt decision, so control-only echoes that keep the channel ready cannot run
  past the idle timeout. Each new chunk is applied to the existing screen once. A quiet poll
  reuses the cached tail. A full render in the read loop is limited to removing an active pager.
- **Tests**: `pytest tests` — 596 passed, 0 failed, 0 skipped, 21 subtests passed.
  `tests/test_lan132_pager.py` — 14 passed, 6 subtests passed (erased 595-byte trailer finishes
  with no space; a visible More still pages; several pages finish; a long body and a slow-growing
  body wait for the real prompt; a control-only flood still idle-times out; many slow chunks feed
  only the new text). `tests/test_ssh_client.py` passed in the same run.
  pyright `src tests`: 0 errors.

### LAN-131: Isolate the Wrapper Lock Regression from the Production Tree (2026-10-18)

- **Scope**: Test isolation only. The four daily wrappers, `_pipeline_lock.ps1`, exit 3 / 4,
  and stage order are unchanged. No Task Scheduler edit, no `config/recovery.yaml`, no collection,
  no SSH, and no recovery deployment. LAN-121 stays open. The coordinator stays undeployed.
  dev-05 is untouched.
- **Before**: `TestWrappers.test_held_pipeline_lock_skips_wrapper_before_python_stage` launched
  source-tree `scripts/run_basic_all.ps1` with cwd at the source root, held source-tree
  `temp/recovery/pipeline.lock`, and set `AION_DATA_ROOT` to a temp directory. The skip writer
  uses the script parent as the repo root, so `temp/recovery/pipeline-skips.log` was appended in
  the source tree. The stage log went to the temp `AION_DATA_ROOT`.
- **After**: The test copies `run_basic_all.ps1` and `_pipeline_lock.ps1` into a temp repo outside
  the source tree and launches that copy. It holds `<temp>/temp/recovery/pipeline.lock`, leaves
  `AION_DATA_ROOT` unset, and requires exit 3 with `pipeline_busy`, no `start` marker, and no
  collector stage. `<temp>/temp/recovery/pipeline-skips.log` and `<temp>/logs/basic-all-<day>.log`
  must resolve inside the temp root and outside the source repo. The production lock expression
  remains `Join-Path $RepoRoot "temp\recovery\pipeline.lock"` with no new wrapper parameter.
- **Evidence**: Source `temp/recovery/pipeline-skips.log` SHA-256 stayed
  `306f64ad36b997cf5996cca69b85a2cd8904312de8fe818638a68912a53b3b10` (729 bytes) across the
  isolated test, `tests/test_lan130_recovery.py`, and full `pytest tests`. Today's four stage logs,
  `temp/recovery/pipeline.lock`, and `data/cockpit.sqlite`
  (`10f5a57bdbc673c51a309ea1a9987669a0118ab1e42905d8020b32f64470a51f`) were unchanged.
  `config/recovery.yaml` is still absent. `raw/` `data/` `reports/` `backups/` `logs/` `temp/`
  file counts and byte sizes were unchanged.
- **Tests**: `pytest tests` — 582 passed, 0 failed, 0 deselected, 15 subtests passed.
  `tests/test_lan130_recovery.py` — 43 passed, 7 subtests passed. pyright `src tests`: 0 errors.
- **Other tests**: No other test executes a source-tree `run_*.ps1`. Static reads of wrapper text,
  `recovery_check.py` usage rejects, and `_print_data_root.py` stay as they were.

### LAN-130: Fail-Closed Serial Recovery Coordinator (2026-10-16)

- **Scope**: Implementation, contract tests, and ops notes for independent review. Not deployed.
  No Task Scheduler registration or edit. No production `raw/` `data/` `reports/` `backups/` change.
  No historical backfill. Not `READY_FOR_PRODUCTION`. Does not close LAN-121 and does not patch dev-05.
- **Locks**: Program-root `temp/recovery/pipeline.lock` is an inheritable exclusive file handle shared by
  `run_basic_all.ps1`, `run_standard_all.ps1`, `run_report_daily.ps1`, `run_registration_daily.ps1`,
  and the coordinator while a stage runs. `temp/recovery/coordinator.lock` is a separate singleton.
  A conflict exits 3 with `skip=lock` before the normal `start` line and before stage Python.
  Exit 4 is fail-closed. A PID note is not consulted. There is no timed lock steal.
  The coordinator runs stage scripts in-process and does not call the wrappers.
- **State machine**: Each check re-reads the collector-local today. Stages stay at 02:30 / 03:30 / 04:00 / 04:15.
  Exit 1 with a consistent full summary (including 21/22) is complete and is not collected again.
  An open start, a second collection start, meta without summary, or a summary/log contradiction does not
  auto-run a full collect. Report and registration may be repaired once. A date change between stages stops.
  Stage commands do not pass a historical date or an all-days switch. `--watch` defaults to 300 seconds and 72 checks.
- **Probe**: `config/recovery.example.yaml` is unapproved and empty. `config/recovery.yaml` is gitignored.
  Missing or unapproved rules refuse every stage start and do not call the probe. No office address is committed.
- **Docs**: `docs/ops-windows-recovery.md` records the two locks, exit 0 / 1 / 3 / 4, the state machine,
  why collection is not auto-rerun, and the deploy and rollback steps that still need an operator.
  Short pointers are in `docs/conventions.md` and the four daily schedule docs. Task times are unchanged.
- **Tests**: 564 tests pass (25 in `tests/test_lan130_recovery.py`). pyright `src tests`: 0 errors.
- **Still needs the operator**: which host and port to probe, and whether a fallback target is allowed;
  registering one interactive logon task for the same user (`IgnoreNew`, bounded watch inside the script,
  no four-task catch-up, no `EndBoundary`); rollback by unregistering that task if it was ever registered
  and removing the lock calls. Do not delete the 2026-10-15 basic artifacts.

### LAN-130 Review Round 1: Watch Budget Exhaustion and Stage Output Logs (2026-10-17)

- **Scope**: Fixes the two REQUEST_CHANGES items from the independent review of PR #62, plus their fake-clock
  and fake-runner tests. Still PR-only and not deployed; no Task Scheduler, SSH, probe, or production-data change.
- **Fixed (P1 — `run_watch` budget exhaustion)**: an exhausted check budget with pending stages no longer
  returns exit 0. The default budget is 72 checks x 300 s, covering a 00:00 start through the 04:15
  registration with lock-retry margin. The last budget check never sleeps toward a target and then exits;
  every sleep is followed by a state re-read. Lock-exhaustion stays exit 3 `retries_exhausted` (retryable);
  any other pending work at exhaustion is exit 4 `checks_exhausted` with `pending_until` logged. A watch
  that runs zero checks also fails closed. The midnight stop (`date_changed`) is unchanged.
- **Fixed (P2 — recovery stage output persistence)**: coordinator-run stages persist stdout/stderr per stage
  in `logs/recovery-{stage}-{day}.log` (`recovery begin stage=... day=...` line, both streams, then a
  `recovery end stage=... exit=N` line), separate from the wrapper marker log the state machine parses, so
  raw stage output cannot be misread as extra `start` records. The coordinator log links the two with
  `stage_output stage=... file=...` alongside the existing start/exit/stop records. An unopenable output log
  stops before the run (`stage_log_open_error`, exit 4, no `start` marker, stage stays not_started);
  post-run log write failures record `stage_log_error` without swallowing exceptions or rewriting exit codes,
  and stage completion is still judged from artifacts, so a log problem never fakes completion.
- **Docs**: `docs/ops-windows-recovery.md` — the 72-check watch bounds, `checks_exhausted` /
  `retries_exhausted` exhaustion semantics, exit-4 reasons, and the new recovery stage output log section.
- **Tests**: 574 tests pass (35 in `tests/test_lan130_recovery.py`, +10 for P1/P2: early 00:05 start
  traversing all four stage times, complete-day no-op watch, wait-exhaustion non-success, last-check
  boundary without a trailing sleep, sleep-to-target followed by a real check, lock-exhaustion retryable,
  midnight stop during a lock sleep, stdout/stderr persistence and marker-log separation, unopenable output
  log stop, runner-error exit/output recording). pyright `src tests`: 0 errors.

### LAN-130 Review Round 2: Live Open Start, Unreadable Logs, Midnight Re-check (2026-10-17)

- **Scope**: Fixes the three REQUEST_CHANGES items from the second independent review of PR #62
  (head `1ff8063`). Still PR-only and not deployed; no Task Scheduler, SSH, probe, or production-data
  change. No historical backfill. Not `READY_FOR_PRODUCTION`.
- **Fixed (P1 — live open start)**: an open `start` in a stage marker log is no longer judged as a
  permanent ambiguity before the pipeline lock is checked. When the lock is held by another process
  the stage is live, so the coordinator returns retryable exit 3 `stage_running` (a `skip=lock` line
  before any marker in both the stage log and the recovery log; a watch sleeps an interval and
  re-reads). When the lock is free the same open start is an orphaned crash and stays fail-closed
  exit 4 `start_without_exit`.
- **Fixed (P1 — unreadable stage logs)**: `parse_wrapper_log()` now reports a distinct read-error
  state (`LogParse.error`) when a log exists but `read_text` fails (exclusive handle, permissions, or
  broken encoding). Collection, report, and registration all classify that as ambiguous
  `log_unreadable` instead of an empty log, so a self-consistent stale summary can no longer make an
  unread stage look complete and let the day advance to report/registration.
- **Fixed (P2 — midnight re-check)**: after taking the pipeline lock and before writing the `start`
  line or invoking the runner, `_execute_stage()` re-validates the frozen business day. A probe or
  lock window that crosses local midnight stops with `date_changed` and no runner call, no start
  marker, and no stage output log.
- **Docs**: `docs/ops-windows-recovery.md` — exit-3 `stage_running` semantics, `log_unreadable`
  ambiguity for all three artifact kinds, and the post-lock date re-validation.
- **Tests**: 582 tests pass (43 in `tests/test_lan130_recovery.py`, +8: live open start is
  retryable; a watch waits out a live wrapper then finishes standard/report/registration without
  re-collecting the complete basic batch; parse read-error state; unreadable collection/report/
  registration logs ambiguous despite current artifacts; coordinator stops on an unreadable log;
  probe crossing midnight stops before the stage runs). pyright `src tests`: 0 errors.

### Repo Cleanup: Placeholder Dirs, Dead Script, Wiki Ticket Refs (2026-10-16)

- **Scope**: User-approved housekeeping, no Linear ticket. No `aion` runtime code change; one
  unreferenced script removed and 33 wiki pages plus `.wiki-meta.json` hand-curated.
- **Removed from the repo**: empty placeholder dirs `dashboard/` and `topology/` (only a `.gitkeep`
  each; zero references in code, tests, or docs; `docs/conventions.md` never listed them), and
  `scripts/cloud-agent-install.sh` (zero references anywhere; Linux `.venv/bin/` paths that do not
  exist on this Windows deployment; leftover of the abandoned platform-server design).
- **Wiki curation (`droid-wiki/`)**: the wiki is architecture-focused now. Deleted `lore.md`
  (the 105-line ticket chronicle) and synced `.wiki-meta.json` to 58 pages. Stripped every
  specific `LAN-NNN` / `PR #NN` citation (~150 across 25 pages), rewriting sentences so behavior
  statements stand on their own; commit-subject examples keep a generic `LAN-NNN` placeholder.
  `background/design-decisions.md` Record cells now cite durable docs only. Removed stale rows
  for deleted items (`.vscode/settings.json`, `topology/`, `dashboard/`, `cloud-agent-install.sh`);
  `how-to-contribute/tooling.md` states the post-cleanup tooling (`pyrightconfig.json` is the only
  type-analysis config; no `.vscode/` or `.devin/`).
- **Validation**: `rg 'LAN-\d+|PR #\d+'` and `rg -i lore` return nothing under `droid-wiki/`;
  `.wiki-meta.json` is consistent (pageCount 58 equals pageOrder length). No tests run because
  no `aion` code changed.

### Agent Tooling Cleanup: Remove Devin and VS Code Config (2026-10-16)

- **Scope**: User-approved housekeeping, no Linear ticket. Factory Droid is the primary tool;
  no runtime code, profile, report, or task change.
- **Removed**: `.devin/config.json` (Devin permission rules; Factory never reads it) and the whole
  `.vscode/` folder (`settings.json`, `extensions.json` were tracked; local-only `keybindings.json`
  and `settings.example.json` went with it). The Devin-era pylance-unwanted rationale no longer
  applies. The repo now keeps no shared IDE config; type analysis stays on root `pyrightconfig.json`
  and the interpreter is the program-root `.venv`.
- **`.gitignore`**: `.vscode/` and `.devin/` are now fully ignored (recreated local editor config
  stays out of Git) and `.pytest_cache/` was added (previously only in `.markdownlintignore`).
- **`docs/conventions.md`**: Section 4 rewritten for the Factory era. The ignore-responsibility table
  no longer describes the deleted `.cursorignore` / `.cursorindexingignore`; durable rules kept
  (`资料库/**/*.md` stays readable, `config/license.json` local-only).
- **Kept**: `.agents/skills/verify-cockpit/` (Droid compatibility path, loads in current sessions),
  `.markdownlint.json` / `.pymarkdown.json` / `.markdownlintignore` (lint tooling),
  `pyrightconfig.json` (editor-agnostic). Generated `droid-wiki/` pages still mention `.vscode` /
  `.devin`; regenerate the wiki to refresh them.

### Scripts: Fix Frontmatter False Positive in Markdown Line-Length Check (2026-10-16)

- **Scope**: Repo housekeeping, no Linear ticket. One lint helper script plus its regression tests;
  no runtime code, profile, report, or task change.
- **Bug**: `scripts/check_markdown_line_length.py` treated any `---` line as a YAML frontmatter
  delimiter, so a leading horizontal rule (the section separators in `CHANGELOG.md` / `PROGRESS.md`)
  opened a fake frontmatter block and every line up to the next `---` was skipped unchecked.
- **Fix**: `_frontmatter_end` requires frontmatter to open with `---` on line 1 and close with a
  matching `---`; any other `---` is a horizontal rule and the body around it is checked.
  Code-block and table exemptions are unchanged.
- **Effect**: Over the lint paths the checker now reports 308 over-limit lines (was 225): 83 hidden
  violations surfaced, including 67 in `CHANGELOG.md` and 60 in `PROGRESS.md`. Re-wrapping them is
  an optional follow-up; the lint stays a non-blocking gate per `docs/conventions.md`.
- **Tests**: 7 tests in `tests/test_lint_markdown_line_length.py` (horizontal rule, missing close
  delimiter, real frontmatter exemption, code/table exemption, empty file, CLI exit codes).
  pyright 0 errors on both changed files.

### Repo Hygiene: Ignore Factory Droid Generated Workspaces (2026-10-16)

- **Scope**: User-requested repo housekeeping, no Linear ticket. `.gitignore` only; no code, profile,
  report, or task change.
- **Added to `.gitignore`**: `.factory/settings.local.json`, `.factory/artifacts/`, and `.factory/video/`.
  The 2026-10-15 Factory Droid wiki-video pass created a 1.2 GB build workspace under
  `.factory/video/wiki/ai-om-platform/` (Kokoro TTS models ~160 MB, `node_modules/`, `.tts-venv/`,
  per-scene wav files, rendered mp4). Nothing under `.factory/` was ever tracked, so no history
  rewrite was needed.
- **Deliberate scope**: `.factory/` itself is NOT ignored. Per Factory docs it is Droid's project-level
  config home; team-shared `.factory/skills/*/SKILL.md`, `.factory/settings.json`, and
  `.factory/output-styles/` are designed to be committed, while `settings.local.json` (machine-local)
  and generated build workspaces stay local. GitHub's 100 MB per-file limit would reject the 108.8 MB
  `kokoro-v1.1-zh.int8.onnx` regardless.

### LAN-121: dev-05 idle timeout cause, after the 2026-10-16 batch

- **No code or task change**: Read stored `show running-config` partials only. No new SSH session, no scheduled-task edit, no historical re-collection.
- **2026-10-16 natural chain**: basic 02:30:01–02:39:09 exit 1 (21/22, dev-05 only); standard 03:30:01–03:33:22 exit 0 (22/22, including dev-05); report 04:00:01–04:00:03 exit 0; registration 04:15:01–04:15:02 exit 0. Health 18, `CRITICAL`, 13 risk rows, 10 risk devices. dev-05 is P0 `collect_fail` and P1 `backup_missing`. One ed25519 signature exception on dev-03 was followed by a completed command set; the failure list is only dev-05.
- **Cause**: On 2026-10-13, 2026-10-14, and 2026-10-16 the partial ends with the same 595-byte trailer after `--More(CTRL+C break)--`: 24 backspaces, 24 spaces, 24 backspaces, then the angle-bracket prompt padded to the 200-column PTY. `_paging_more_span` looks only at the last 512 bytes, so it does not send a page-continue space. `_looks_like_prompt` rejects the line while the More text remains, because backspaces are applied too late. Applying them makes the prompt check succeed. Forty-eight earlier 24-backspace runs show that previous pages were consumed. The 2026-10-15 success file is cleaned and does not keep the trailer. The 300s idle timeout is this miss. The reader change is LAN-132. This entry stays the field record. LAN-121 stays open.
- **Record**: `docs/archive/LAN-121-phase4-followup-2026-10-16.md` section 10. LAN-121 stays open. Missed-window catch-up is still not claimed fixed.

### LAN-121 Phase 4: isolated HTTP, missed-batch evidence, dev-05 record (2026-10-16)

- **No code or production change**: Did not collect, did not start the four scheduled tasks, did not rebuild production `data/cockpit.sqlite`, and did not edit task definitions. LAN-121 stays open.
- **Cockpit HTTP on a fresh isolate of 2026-10-14**: `serve_cockpit_api.py --root` on `127.0.0.1:8767`, copied sqlite, no index rebuild. Overview, day, history, device detail, the 13 risk rows (`risk_total` 10 devices), and html/xlsx export match `analysis.json`. dev-05 stays `collect_failed` / P0 `collect_fail` plus P1 `backup_missing`. dev-14/dev-15 stay `env_fan_fault`. Forbidden static paths and traversal return 404. Headless Chrome rendered the home, day, and device pages. The numeric health score is the API field and the exported HTML label. Production sqlite hash unchanged.
- **2026-10-15 miss**: Still Basic-only. At 2026-10-16 00:23, Standard, report, and registration still had `NumberOfMissedRuns=1` after the 08:59 logon. The operational log is disabled. A temporary one-shot task with `StartWhenAvailable` did not start and was removed. That test does not reproduce the reboot-then-later-logon case. Proposal only: one serial recovery with predecessor checks. Not applied.
- **dev-05**: 2026-10-13 and 2026-10-14 `show running-config` idle timeouts are kept (about 11.9 KB buffered, 300s). 2026-10-15 succeeded in about 11s. That pass did not assign a cause. The later same-day entry does.
- **Verdict**: CONDITIONAL PASS. Report: `docs/archive/LAN-121-phase4-followup-2026-10-16.md`.

### LAN-121 follow-up: isolated cockpit, missed catch-up, dev-05 record (2026-10-15)

- **No code or production change**: Did not collect, did not start the four scheduled tasks, and did not rebuild production `data/cockpit.sqlite`. LAN-121 stays open.
- **Cockpit on an isolated copy of 2026-10-14**: `run_cockpit_api.ps1` was not used because it rebuilds the production index. The copy was served with `AION_DATA_ROOT` on `127.0.0.1:8766`. Overview, day, history, device detail, the 13 risk rows, and html/xlsx export match `analysis.json`. dev-05 is `collect_failed` / P0 `collect_fail` plus P1 `backup_missing`. dev-14/dev-15 stay `env_fan_fault`. `/raw/` and `/backups/` return 404. Production sqlite hash unchanged.
- **2026-10-15 miss**: At 16:46, Standard, report, and registration still had `NumberOfMissedRuns=1` after the 08:59 interactive logon. The machine was up at 03:30/04:00/04:15 with no interactive session. Daily triggers have no end boundary and no repetition, so `StartWhenAvailable` did not release them. The 2026-09-25, 2026-09-26, and 2026-10-08 same-second starts remain the overlap case (report exit 2, registration rebuilds before data exists). Proposal only: one serial recovery, predecessor guards, no four-task catch-up. Not applied.
- **dev-05**: 2026-10-13 and 2026-10-14 `show running-config` idle timeouts are kept. 2026-10-15 succeeded in 11s. The other six basic commands match across the three days. No separate session log. Root cause not assigned.
- **Report**: `docs/archive/LAN-121-phase3-followup-2026-10-15.md`.

### LAN-121 Phase 3 natural-schedule validation (2026-10-15)

- **Read-only, no code change**: Checked the 2026-10-14 unattended chain on main `8897656`. Basic 02:30 exit 1 (21/22; dev-05 required `show running-config` idle timeout), Standard 03:30 exit 0 (22/22), report 04:00 exit 0, registration 04:15 exit 0. No overlap. Health 18, 13 risk rows, `risk_total` 10 devices. dev-05 is P0 `collect_fail` / display `collect_failed`. dev-14/dev-15 `env_fan_fault` and Huawei Eth-Trunk exclusion still match the raw files. Registration, `day_index`, and the in-process read model match `analysis.json`.
- **2026-10-15 gap**: Basic finished 22/22 at 02:34 before the Windows Update reboots at 02:59 and 03:01. Standard, report, and registration have no log. `StartWhenAvailable` did not catch them up. Not backfilled.
- **Verdict**: CONDITIONAL PASS. Cockpit HTTP was not verified. Missed-window recovery is still not claimed fixed. LAN-121 was not closed. Report: `docs/archive/LAN-121-phase3-2026-10-14.md`.

### LAN-127: Guard Collection CLI Against Historical/Future Dates (2026-10-12)

- **Today-only collection CLI**: `aion.cli.main` accepts `--date` only when it equals local `date.today()`.
  Omitting `--date` keeps the previous default (`day=None`; collect stores local today).
  A past or future date prints an actionable `[error]` and exits 2 before settings, license, inventory, SSH,
  or any `raw/` `data/` `backups/` write.
  Invalid date text stays an argparse usage error. No `--force-date` and no environment-variable bypass.
- **Lower layer unchanged**: `collect_one` / `collect_batch` still take an explicit `day` for tests and temp roots.
  Rebuilding a historical report remains `generate_daily_report.py --date` against data already on disk.
  That path does not open SSH.
- **Docs**: CLI help, `docs/conventions.md`, `docs/reporting.md`, and the basic/standard Windows schedule docs
  state that collection is today-only. Historical report generation is not historical device collection.
- **Tests**: 13 tests in `tests/test_lan127_regression.py`.
  Past and future dates are rejected on both `--device-id` and `--all` (exit 2; collect and SSH are not called).
  An isolated temp root keeps `raw/` `data/` `backups/` byte-identical, including existing meta and summary files.
  Explicit local today and an omitted `--date` still reach collect. 532 tests pass, pyright 0 errors.

### LAN-125: Close Remaining False-Healthy / Fail-Open Paths (2026-10-11)

- **Incomplete-Batch Status Backfill (B1)**: `load_day` now resolves a device's profile status from a readable `meta_<profile>.json` when that profile has no summary (`success is True` → `ok`, otherwise `fail`), so the existing `collect_fail` rule applies. Previously a core device whose standard meta failed during an interrupted batch rendered `outcome=ok` in the report and `healthy` in the cockpit. `inspected[]` gains `basic_status_source` / `standard_status_source` (`summary` / `meta`); the HTML roster marks meta-sourced cells `批次未完成 · meta`. Summary rows still win when the summary exists. `docs/reporting.md` "批次缺 summary" rule updated (replaces the LAN-108 no-backfill rule).
- **`command_failed` Parse Warning (B2)**: Huawei/H3C/DPtech standard parsers write `inputs` (logical command names per section) into `environment.json`, `alarms.json`, and `clock.json`. `load_day` cross-checks `meta_standard.json.commands[]` and emits a visibility-only `command_failed` warning when every attempted input of a section (alarms, logs, power, fans, temperature, NTP) failed. A timed-out or rejected optional command no longer reads as "no alarms" / "no fan info". No deduction.
- **Full Recent-Log Risk Input (B3)**: `filter_recent_lines` returns `RecentLogs` ordered newest first by parsed time. `alarms.json` gains `recent_log_events` (all last-24h lines, cap 200), which `load_day` feeds to the risk engine; `recent_log_sample` stays the first 8 for display. Old JSON falls back to `recent_log_sample`. Fixes H3C (oldest-first logbuffer) keeping only the oldest 8 recent lines and events beyond line 8 being ignored.
- **Huawei Fan State (B4)**: S5720 `display fan` Status column is stored as `fans.items[].state`, so `env_fan_fault` can fire for Huawei. S12700E rows have no status column and keep `state: null`.
- **`inputs` Match Real Reads (review)**: H3C fan `inputs` stay `fan` only. `_parse_environment` does not fall back to `environment` when `fan` is empty (`environment` is the temperature table). Declaring `environment` there would suppress `command_failed` for a failed `display fan` whenever temperature collection succeeded. H3C power (`power` then `power_supply`), Huawei temperature (`temperature` then `health`), and DPtech power/fans (`environment` fallback) already match their parsers. `docs/reporting.md` states that `inputs` may list only commands the section actually reads.
- **Empty Success Does Not Cover a Failed Fallback (review round 2)**: `command_failed` suppression follows the command the parser reads, not any candidate `ok=true`. An ok command with `bytes == 0` falls through; if the fallback then failed, the section was not evaluated and the warning is emitted. A recorded environment `source` still suppresses it (`environment_unparsed` covers sourced-but-unparsed text). Successful empty output stays silent: empty logs, a "There is no … information" notice, and an empty command the parser actually selected. Old meta without `bytes` still treats `ok` as usable. No deduction, no command-table change.
- **Whitespace-Only Success Does Not Cover a Failed Fallback (review round 3)**: Command meta gains `nonblank` (`bool(text.strip())`). `bytes` stays the raw UTF-8 length, so `"  \\r\\n"` is `ok` with `bytes > 0` and `nonblank` false. `load_day` treats that like an empty success: the parser falls through, and a failed fallback emits `command_failed`. Missing `nonblank` keeps the round-2 `bytes` rule and does not reclassify historical meta. Empty logs, whitespace-only output on the command the parser actually reads, and a "There is no … information" notice stay silent. No deduction, no command-table change. `docs/reporting.md` updated.
- **Tests**: 32 tests in `tests/test_lan125_regression.py` (13 on the first commit, 7 in review round 1, 5 in review round 2, 7 in review round 3). Round 1 drives collect → `load_day` and asserts `command_failed`: H3C fan failure still warns when `environment` contains a parseable fan line; H3C power and DPtech fan fallbacks suppress the warning only when the fallback command succeeded and was parsed; both inputs failed still warns. Round 2 covers H3C `power` empty plus failed `power_supply`, the Huawei temperature and DPtech power/fan equivalents, and the silent cases (both commands empty, a no-info notice, a failed primary whose fallback succeeded empty, an empty log buffer). Round 3 covers H3C whitespace `power` plus failed `power_supply` (asserts `command_failed`, `bytes` unchanged, `nonblank` false), the same failure on Huawei temperature and DPtech power/fans, a whitespace primary whose fallback succeeded, whitespace-only selected output staying silent, and legacy meta without `nonblank`. 515 tests pass, pyright 0 errors.
- **Offline replay (2026-10-11)**: Re-parsed ok standard raw into a temp root and regenerated the report on `main` (`5563d8b`) and this branch, including review round 3. No SSH. Production `raw/` `data/` `reports/` `backups/` hashes unchanged. `main` replay matches the on-disk report (health 53, 8 risk rows, 14 `environment_unparsed`). This branch: health 41, 12 risk rows (extra or widened `alarm_port_down` on dev-08/12/20 and one `alarm_optical_rx_low` on dev-07; same severity and deduction per row), plus 5 visibility-only `command_failed` warnings for H3C `display alarm` (dev-14, dev-15, dev-17, dev-18, dev-19). Round 3 adds no further report delta: that day's meta has no `nonblank`, and none of the 229 ok standard commands was whitespace-only (7 were empty). No fan `command_failed`. Basic/standard statuses stay `ok` / source `summary`.
- **Huawei `trapbuffer` Is Its Own Input (review round 4)**: `_parse_alarms` already counts `trapbuffer` lines into `trap_count`, but `_ALARM_INPUTS` omitted that command, so `load_day` could not see a failure when `alarm_active` and `logbuffer` succeeded. `alarms.json` now declares `inputs.traps = ["trapbuffer"]`. It is not appended to `logs` or `alarms`. The warning label is `Trap 缓冲`. An ok empty or whitespace-only `trapbuffer` stays silent. Missing `nonblank` still uses the `bytes` rule. No deduction, no command-table change, no P0–P3 change. H3C has no `trapbuffer` command and does not declare one. `docs/reporting.md` updated.
- **Tests (review round 4)**: 36 tests in `tests/test_lan125_regression.py` (4 new, plus a completeness check on the existing declaration test). The declaration test still requires every declared name to exist in the vendor command table, and now also requires every `_text(outputs, ...)` name that is in that table — except stack, HA, and clock display — to be declared. New cases: `trapbuffer` failed while `alarm_active` and `logbuffer` succeeded; empty and whitespace-only `trapbuffer` success stays silent and does not hide a failed sibling; failed combinations do not mask each other; legacy meta without `nonblank` keeps the `bytes` rule. 519 tests pass, pyright 0 errors.
- **Offline replay (review round 4, 2026-10-11 and 2026-10-12)**: Re-parsed ok standard raw into a temp root and regenerated both reports with and without `inputs.traps`. No SSH. Production `raw/` `data/` `reports/` `backups/` SHA-256 unchanged (30805 files). Report diff is empty on both days. 2026-10-11 stays health 41, 12 risk rows, 14 `environment_unparsed`, 5 H3C `alarm` `command_failed`. 2026-10-12 is health 53, 8 risk rows, the same 14 + 5 warnings. All 11 Huawei `trapbuffer` commands on each day are `ok` with payload. Stored meta has no Huawei `trapbuffer` failure. A temp-only edit of dev-02 (`alarm_active` and `logbuffer` left `ok`, `trapbuffer` set `ok=false`) emits one `Trap 缓冲` `command_failed` for both the 2026-10-12 meta and the 2026-10-11 meta that has no `nonblank`.

### LAN-121 Phase 2 supplementary live-chain validation (2026-10-10)

- **Ops rerun, no code change**: After `27c8f92` (LAN-124 merged), one serial production pass used `scripts/run_basic_all.ps1`, `run_standard_all.ps1`, `run_report_daily.ps1`, and `run_registration_daily.ps1`. Basic and standard were 22/22, exit 0. Report, registration, `day_index`, cockpit API, and the dev-14 page agree. dev-14/dev-15 now emit `env_fan_fault` (P1/8). Huawei `error_in_sum` excludes Eth-Trunk rows (dev-02 morning 2847 = members 2397 + trunk 450; stored value is now 2397).
- **Verdict**: CONDITIONAL PASS. Missed-window Task Scheduler catch-up was not exercised and is not claimed fixed. LAN-121 was not closed. Report: `docs/archive/LAN-121-phase2-supplementary-2026-10-10.md`.

### LAN-124: Environment False-Healthy Fix & LAN-121 Phase 2 Follow-ups (2026-10-10)

- **H3C Multi-Line Fan/Power Parsing (F-0)**: `h3c_standard._parse_power`/`_parse_fans` keep the single-line regex path and fall back to a `Slot n` / `FAN|Power n` / `State : X` state machine covering S5120-EI and S5130S outputs. Previously `fans.count=0` on dev-14/dev-15 while `State : Fault` was real — and `environment.fans` had no consumer, so both devices reported `healthy` for 42 days. New fixtures copied verbatim from 2026-10-10 raw (`tests/fixtures/h3c_s5120ei_standard`, `tests/fixtures/h3c_s5130s_standard`).
- **Environment Fault Risks**: `load_day` now extracts `env_power_faults`/`env_fan_faults` from environment items whose `state` contains Fault/Fail/Abnormal/Error (Absent excluded). `risk_engine` emits `env_power_fault`/`env_fan_fault` rows at P1 with deduction 8; `env_power_fault` is deduplicated when the device already has `alarm_power_fault`. Risk table documented in `docs/reporting.md`.
- **`environment_unparsed` Parse Warnings (F-2)**: Standard parsers now set `environment.<power|fans|temperature>.source` to the outputs key actually used (`power`/`power_supply`/`fan`/`temperature`/`health`/`environment`), or `None` for empty output or a "There is no `<x>` information" notice. `load_day` emits a visibility-only `environment_unparsed` warning (no deduction) when a section has a source but `count == 0`.
- **CLI Reject Phrase (F-3)**: `too many parameters` added to `CLI_REJECT_PHRASES`; Huawei `Error:Too many parameters found at '^' position.` now marks the command not-ok instead of a false success.
- **Huawei Eth-Trunk Error Sums (F-1)**: `_parse_interface_brief` excludes `Eth-Trunk*` logical rows from `error_in_sum`/`error_out_sum` (previously double-counted trunk + member ports); trunk rows still count toward up/down totals and the sample.
- **Boundary Tests**: Exact-`TEMP_ABNORMAL_C` sensor counts as Abnormal in the DPtech parser; registration `temp_flag` boundary verified at `max_c == 70` / `69` under the shared default threshold; `temperature.abnormal > 0` produces the `temperature_abnormal` P2 risk row with deduction 5.
- **Parse-Pending Outcome (review fix A)**: `inspected[].outcome` is now `risk` when the device has risk rows, else `parse_warning` when it has device-level parse warnings, else `ok` (mutually exclusive). `counts` gains `parse_warning_devices`/`risk_devices`; `charts.outcome` gains a trailing `parse_warning` (解析待确认) slice; `ok_devices` no longer counts warning-only devices. The HTML roster shows 解析待确认 with the warning count and notes extra warnings on risk rows. Still no deduction; risks, health score, and risk level unchanged.
- **Scoped No-Info Notices (review fix B)**: `env_source` now takes a required `kind` (`power`/`fan`/`temperature`). A "There is no `<x>` information" notice suppresses the source only when its kind matches the section, or when every non-blank line is a notice; a notice for a different section no longer hides the section's real source — fixing suppressed DPtech `environment` fallback sources and the resulting lost `environment_unparsed` warnings.
- **Regression Coverage**: 26 new tests (`tests/test_lan124_regression.py` plus additions to vendor/parser/threshold suites) covering warning emission, risk dedup, Absent/state-less items, the `temperature_abnormal` risk row, the cockpit `parse_warning` display status, report outcome/counts/charts/HTML for warning-only devices, and per-section no-info notice scoping. Isolated 2026-10-10 replay verified dev-14/dev-15 gain `env_fan_fault` (day health 54 -> 38) with production `raw/`/`data/`/`reports/`/`backups/` untouched (pre/post SHA-256 identical).

### Agent Tooling Config Migration to Devin (2026-10-10)

- **`.devin/config.json`**: Ported the AI visibility boundary from `.cursorignore` into Devin permission `deny` rules — read/write blocked on `.env*`, `*.pem`, `*.key`, `id_*`, `readonly_*`, `config/settings.yaml`, `config/license.json`; allow-listed project Python/pytest invocations, `schtasks /query`, and workspace writes.
- **`.vscode/settings.json`**: Removed dead extension keys (`grok.*`, `cursor.*`, `cursorpyright.*`, `jules-extension.*`); switched default terminal profile to Git Bash for agent shell consistency; kept proxy, venv interpreter, and watcher/search excludes.
- **`.vscode/extensions.json`**: Dropped `anysphere.cursorpyright` recommendation (Cursor-marketplace only); kept pylance suppression since Devin ships a built-in Pyright.
- **Cleanup**: Deleted `.cursorignore` / `.cursorindexingignore` (semantics absorbed by `.devin/config.json` deny rules and `.vscode` excludes); removed untracked `.agents/mcp_config.json` which duplicated user-level MCP config with plaintext credentials (all servers now provided via OAuth at user scope).

### LAN-123: Cockpit SQLite Concurrency Hardening & Read Model Memory Optimization (2026-10-08)

- **Transient Lock Protection & Confirmed Corruption Isolation (P0)**: Differentiated transient lock contention (`database is locked`, `database is busy`, `SQLITE_BUSY`, `SQLITE_LOCKED`) and non-corruption operational errors (disk I/O, disk full) from confirmed SQLite corruption (`_is_confirmed_corruption`) in `connect_index()`. Destructive recovery (`_remove_db_files()`) is strictly reserved for confirmed corruption; all other errors propagate safely without deleting the database.
- **Strict Risk Severity & Parse Warnings Validation (P1)**: Enforced strict contract for `risks[].severity` in `is_valid_analysis()`, requiring a non-empty string in `{"P0", "P1", "P2", "P3"}`; missing keys, None, whitespace, numbers, containers, or unknown strings fail closed to prevent silent bypass during rollup. Aligned `parse_warnings` validation with producer contract: profile-level warnings (`device_id=""`) strictly require `profile` in actual producer profiles (`"basic"`, `"standard"`), rejecting bogus profiles and malformed empty-device warnings.
- **Fail-Closed Malformed Analysis Status (P1)**: Fixed false-positive `healthy` status in `read_model.py` (`display_status` and `assemble_day`) when collection succeeds (`summary_basic.json` / `summary_standard.json` succeeded) but `analysis.json` is malformed or invalid. When analysis is corrupted/untrusted, devices and day summary fail closed to `not_run` (preventing false `healthy`), matching `/api/day` and `/api/overview` fail-closed semantics while preserving original behavior for collection-only days without analysis files.
- **Non-Destructive V1->V2 Migration (P1)**: Replaced table drops in `_ensure_schema()` with non-destructive `ALTER TABLE ... ADD COLUMN` statements, ensuring regular `--date` rebuilds preserve all historical indexed days.
- **Projection Validation & Fallback (P1/P2)**: Rigorously validated JSON projection integrity in `assemble_day()` (handling non-list and non-dict risks). Fallback to filesystem Source of Truth (`analysis.json`) strips unverified index risk levels only when filesystem analysis is present, while preserving recorded index risk levels when filesystem analysis is absent, preventing P0/P1 degradation to healthy.
- **SQLite Concurrency & WAL Hardening**: Configured `PRAGMA journal_mode=WAL;` and `PRAGMA busy_timeout=5000;` on writable connections in `connect_index()`. Strictly prohibited modifying `journal_mode` on read-only connections in `open_index_readonly()` while setting `busy_timeout=5000` to prevent `attempt to write a readonly database` failures.
- **Connection Lifecycle & Leak Prevention**: Enforced explicit connection cleanup (`conn.close()`) across all SQLite error handling paths in `open_index_readonly()` and `connect_index()`, including schema creation failure on retry, eliminating file handle leaks under Windows.
- **Schema V2 & Compact Projection**: Bumped `SCHEMA_VERSION` to 2. Projected lightweight read-model fields (`inspected`, `risks`, `parse_warnings`) and precomputed summary counts (`high_risk_count`, `info_risk_count`, `risk_total`, `analysis_health_score`, `analysis_risk_level`) into SQLite index during `rebuild_day()`, avoiding raw CLI dumps in index.
- **Lazy Loading & API Contract Preservation**: Optimized `/api/day`, `/api/overview`, and `/api/history` (`assemble_day`) with `load_details=False` to serve completely from SQLite index without loading large `analysis.json` into memory. Retained full `risks` events in `/api/day` devices via index projection to preserve API contracts. Enabled on-demand full loading for device details (`/api/device/{id}`, `load_details=True`). Reused shared read-only connections across date spans in `assemble_history` and `assemble_device_history`.
- **Regression Suite**: Expanded to 39 comprehensive regression tests in `tests/test_lan123_regression.py` and API tests in `tests/test_cockpit_api.py` covering risk severity validation contract, fail-closed handling for malformed analysis with successful collection, strict parse warnings profile discriminator (basic/standard only), readonly mode, connection cleanup, transient locking, confirmed corruption recovery, non-corruption error propagation, v1->v2 migration preservation, malformed projection fallback, lazy loading, and risk semantics (all 457 tests pass, pyright 0 errors).

### Documentation Refactoring & Agent Protocol Hardening (2026-10-07)

- **Hot/Cold Decoupling**: Archived Phase 0-5 historical decisions and completed checklist into `docs/archive/progress-phase0-5.md`. Slashed `PROGRESS.md` overhead by ~80% while migrating it to concise technical English.
- **Deduplication**: Eliminated repetitive ticket lists across `AGENTS.md`, `PROJECT.md`, and `PROGRESS.md`.
- **Agent Lifecycle Protocol**: Enforced mandatory concise English documentation sync (`PROGRESS.md` & `CHANGELOG.md`) and testing verification in `AGENTS.md` before PR submission or task completion.
- **LAN-123 Guardrails**: Documented pitfalls and non-negotiable contract constraints for SQLite WAL mode and memory optimization in `PROGRESS.md`.

### LAN-121: Parser Fields, Dead Code & Doc Calibration (2026-09-28)

- **Huawei Alarm Severity**: Extract `max_severity` from structured alarm rows; keep null for DPtech (no standalone alarm command). Scoring continues based on raw alarm text without changing P0-P3 classifications.
- **Huawei Interface Brief**: Sum `inErrors` and `outErrors` only when columns exist in header; null otherwise.
- **DPtech Power Status**: Preserved `Abnormal` power status as faulty in registration sheet rather than empty slot.
- **Risk Engine Cleanup**: Score deductions strictly decrement `deduction`; removed unreachable score fallbacks and unused CPU/memory percentage aliases.
- **DPtech Temperature Unification**: Shared default threshold with `thresholds.temp_abnormal_c` (70°C). Parsers do not read `settings.yaml`.
- **Environment & Ignores**: Added `config/license.json` to `.cursorignore`. Retained `资料库/**/*.md` indexing. Documented sequential catch-up procedure for office network reconnections.

---

## [Phase 6: Hardening & Packaging] - 2026-09-18 to 2026-09-22

### LAN-109: Idle Timeout Partial Buffer Capture (2026-09-22)

- Saved partial buffer received before idle timeout to raw file alongside `[collect error]`.
- Enforced a hard truncation cap of 65536 UTF-8 bytes to prevent unbounded disk writes.
- Recorded truncated buffer length in `bytes` metadata. Failed commands never write to `backups/`.

### LAN-108: Daily Report Incomplete Batch Handling (2026-09-22)

- Marked profile batch as "incomplete" if `summary_<profile>.json` is missing but `meta_<profile>.json` files exist.
- Kept uncollected devices in the `data` column without fabricating successful collection stats.

### LAN-107: SSH Read Loop Pagination Echo Handling (2026-09-22)

- Prevented pagination echoes (CSI/ESC, C0 controls, padding spaces, backspaced bytes) from resetting the idle timer in `_read_until_prompt`.
- Guaranteed continuous configuration streams reset timeout on actual payload bytes without an arbitrary wall-clock ceiling.

### LAN-112: PowerShell Batch Wrapper Robustness (2026-09-22)

- Replaced `$ErrorActionPreference = Stop` combined with stderr redirection in `scripts/run_*.ps1` with Continue and `python -u`.
- Prevented benign Python stderr messages from aborting batch execution early. Preserved Python exit codes.
- Ensured index rebuild continues on registration exit code 1.

### LAN-74: Offline Licensing Hook (2026-09-18)

- Added offline licensing verification via `config/license.json` (gitignored) and `config/license.example.json`.
- Defaulted to `license.required=false`. Checked local expiration date without network calls or hardware lock-in.

### LAN-72: Program Root & Data Root Separation (2026-09-18)

- Introduced `aion.config.resolve_data_root()` to decouple runtime data (`raw/`, `data/`, `reports/`, `backups/`, `logs/`, `cockpit.sqlite`) from repository code.
- Supported `AION_DATA_ROOT` environment variable and `paths.data_root` in settings, falling back to repository root.

### LAN-73: Windows Machine Migration Documentation (2026-09-18)

- Added step-by-step procedures in `docs/ops-windows-migrate.md` for migrating to a new Windows machine.
- Emphasized git clone, Python venv setup, copying runtime data, and `--all-days` SQLite index rebuild without installing Node.js.

---

## [Phase 5: Cockpit V2 Local Workbench] - 2026-09-15 to 2026-09-18

### LAN-67: Full Cockpit Verification & Acceptance (2026-09-18)

- Verified all 6 acceptance criteria via `verify-cockpit` on `http://127.0.0.1:8766/`: overview counts, 14-day matrix, attention list, device detail trends with clock fallback, 6-level daily inspection filtering, and scheduled non-daemon services. All PASS.

### LAN-79: Track Pre-built Frontend in Git (2026-09-18)

- Bundled `frontend/dist/` into repository tracking, enabling target collection machines to run the cockpit without Node.js or npm dependencies.

### LAN-69 & LAN-71: Cockpit Behavior & Data Quality Contracts (2026-09-18)

- Added `tests/test_cockpit_behavior.py` to freeze API error handling, missing-day fallbacks, and export restrictions.
- Added data quality attributes (`clock_unreliable`, NTP details) to `DeviceDay` read models.

### LAN-70: Scheduled Index Rebuild (2026-09-18)

- Integrated `rebuild_cockpit_index.py` into the end of `scripts/run_registration_daily.ps1` at 04:15.

### LAN-48 to LAN-54: Cockpit V2 Read Model & UI Implementation (2026-09-17)

- Implemented read models (`DaySummary`, `DeviceDay`, `RiskEvent`) and stdlib HTTP server on `127.0.0.1:8766`.
- Built modern offline UI in `frontend/` (React + TypeScript + Vite + ECharts) covering Dashboard overview, Device detail drill-down, and Daily inspection views.
- Revoked obsolete LAN-45/LAN-46 prototype via LAN-47.

### LAN-40 & LAN-44: Architecture Lock & SQLite Derived Index (2026-09-15)

- Locked deployment to single Windows machine architecture.
- Added read-only SQLite derived index in `data/cockpit.sqlite` via `sqlite3`.

---

## [Phase 0 — Phase 4] - 2026-08-14 to 2026-09-15

- Initialized project scaffolding, device inventory (`docs/device-inventory.json`), and SSH engine.
- Implemented and froze `basic` profile; added `standard` profile for Huawei, H3C, and DPtech devices.
- Built analysis engine, risk evaluation, and automated daily reporting (HTML/JSON) and asset registration (Excel).
- Automated daily batch execution via Windows Task Scheduler.
- Complete historical details archived in [`docs/archive/progress-phase0-5.md`](docs/archive/progress-phase0-5.md).

[Unreleased]: https://github.com/Lan-io/Yexun/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/Lan-io/Yexun/releases/tag/v0.6.0
