# Progress — Yexun（夜巡）

**Last Updated**: 2026-12-29
**Current Phase**: Phase 7 — Configuration analysis, fault guidance & local model assistance (started 2026-12-14). Phase 6 closed 2026-12-13.
**Archives** (not loaded by default; read only for a specific ticket's history):
[Phase 0–5](docs/archive/progress-phase0-5.md) ·
[Phase 6](docs/archive/progress-phase6.md) ·
[Phase 7 (first batch)](docs/archive/progress-phase7.md) ·
per-ticket detail is in `CHANGELOG.md` and the PR description.

This file is a status board, not a log. Update rules: `AGENTS.md` → 文档同步与写入预算.

---

## 1. Active

- **Platform-state backup** (LAN-277, in progress, PR #306): AES-256-GCM format v2, scrypt N=2^17, r=8, p=1. Inventory SSH keys, separate data root, interactive passphrase, Copy A and Copy B. No DPAPI and no scheduled task.
  No production backup or restore. Plaintext cap 512 MiB. Runbook: `docs/ops-platform-backup.md`.
- **Web upgrade pre-check** (LAN-276, in progress): `setup_aion_web.ps1` stops on errors, checks `nginx -t`, reloads, and probes. On failure it restores the files and re-registers all four `AION-web-*` tasks with the current password. Rollback counts only when that recovery and the probe both pass. Both aiom nginx templates gzip JS, CSS, JSON, and SVG. Download audit separates authorization from the bytes written onto the response. Not deployed.
- **Cockpit redesign** (LAN-240): live on `aiom` (`4cc437e`, rollback `21080ee`) and `cloud` demo (`20261225-132832`) since 2026-12-25; full-port data (LAN-242) starts from the 2026-12-26 nightly. Legacy `/old` and `/wall` removed in LAN-266 (`4cc437e`). AI briefing prompt v2 (LAN-254, PR #265) verified on the dev Mac (8/8 passed, 0 out-of-scope devices) and merged. Remaining: observe one nightly batch on `aiom` (LAN-252).
- **AI-OM-assist daily 13:00 + run button** (LAN-237, on aiom since 2026-12-21, `1a1a532`, rollback `98da247`; grant check fixed 2026-12-23, `98906ab`): runs once daily at 13:00 (`2026-12-25` run drained: briefing done, 5 items queued by guardrails/`max_tokens`), admin can trigger manually from overview (`立即执行`). Review follow-ups LAN-233–LAN-236 are all merged and deployed on `aiom` (`4e06e6c`).
- **Hold from the cockpit** (LAN-230, on aiom since 2026-12-21 with `1a1a532`): an administrator suspends a P0–P2 risk on the overview and manages it on 挂起清单. Writes go to `config/holds/risk-holds.yaml` (`aionweb` may write that directory only). Display only; nightly and scores do not read it.
- **Personal cockpit accounts** (LAN-213): closed 2026-12-25 (`Done`); live on aiom since 2026-12-18 (LAN-219), all six child issues (LAN-214–LAN-219) Done. Removing the gate code and Q&A passcode, and switching RADIUS on, each need the owner's OK. Rules: `docs/accounts.md`.
- **Cockpit Q&A** (LAN-205–LAN-210): live on aiom since 2026-12-18; LAN-233 operation-verb fix deployed 2026-12-25. Scope and limits: `docs/assist.md`「问答」.
- Next: LAN-198 Windows model host for config-level use cases (production config stays off the Mac). `AI-OM-assist` live on aiom since 2026-12-18 against the dev Mac (summary + log levels only); rollback in §3.
- LAN-75 / 76 / 77 / 78 cancelled. Model-assist rules: `AGENTS.md` Hard Rules, `docs/assist.md`.

## 2. Recently Done (one line each; detail in `CHANGELOG.md`)

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-290 | `this PR` | — | Raise `log_triage` retry `temperature` (`0.2 → 0.5 → 0.7`, cap `0.8`) after `max_tokens` cutoffs to break thinking loops without touching guardrails, `briefing-v3`, or `fault-guide-v2` |
| LAN-289 | `9978d3c` | #303 | Raise `briefing-v3` `max_tokens` from 6000 to 24000 (fixing multi-risk thinking cutoffs) and show live queue progress in `run-state.json`, overview AI box, and collection stage |
| LAN-275 | `b318eda` | #302 | Harden SQLite v3 index reliability: cross-process/thread write mutex (`index_write_lock`) across rebuild/prune/cleanup, temp-DB atomic rebuild with full-history corruption recovery, WAL checkpoint/DELETE settle retries, `meta_*.json` fallback, registration state guards, cleanup index/assist/orphan-tmp sync, fingerprint-cached direct state reads, and WAL `auth.db` concurrency (schema stays v3) |
| LAN-269 | `this PR` | — | Public repo audit: update README/SVGs, scrub privacy residuals (fixture username, co-hosted service, local paths), fix issue template label, align GitHub ruleset and Linear project `Yexun` |
| LAN-268 | `eb62a14` | #300 | Fix cockpit review consistency issues (D1–D7, O1, §7 nav risk count): management port counts, interface filter scope, unparsed count wording, parse link, truncated sample notices, unified duration clock/precision, 90-night nav persistence, guide motion line |
| LAN-267 | `ded7d67` | #299 | Fix `log_triage` `max_tokens` cutoffs (`logs-v3`: 7500/240/24000) and `fault_guide` false positives (`fault-guide-v2`, embedded identifier numbers) |
| LAN-254 | `48ff892` | #265 | Briefing prompt `briefing-v2` orders whom to handle first and why, skips held risks; real-model eval 8/8 passed (0 out-of-scope devices) |
| LAN-266 | `4cc437e` | #298 | Remove legacy cockpit `/old`, presentation mode `/wall`, `NotoSerifSC` fonts, and dead legacy libs/tests; tighten `page_of` allowlist; on aiom & cloud (2026-12-25) |
| LAN-265 | `4e06e6c` | #297 | Overview device-state card fills the side column when AI box is absent; on aiom & cloud (2026-12-25) |
| LAN-251 | `cc39e29` | #295 | New cockpit opens at `/deck`, old bookmarks redirect; on aiom & cloud (2026-12-25); `/old` & `/wall` removed in LAN-266 |
| LAN-233 | `0dd31a9` | #294 | Q&A answers queries starting like an order; default-deny operation verbs cover review cases; on aiom (2026-12-25) |
| LAN-264 | `35b41bc` | #296 | Motion switch removed; motion always on unless OS requests reduced motion; on aiom & cloud (2026-12-25) |
| LAN-263 | `6659e1d` | #293 | No 3D loaded where no graphics card can draw it; still picture clickable; backup missed count fixed; on aiom & cloud (2026-12-25) |
| LAN-262 | `0686a54` | #292 | Read-only API turn queue & single shared/font chunks; nginx 100/160 limits; on aiom & cloud (2026-12-25) |
| LAN-261 | `f9a8ef8` | #291 | Six wrong figures and missing words of the first full test; refused refreshes are said; on aiom & cloud (2026-12-25) |
| LAN-260 | `053a109` | #289 | Every page of the new cockpit in Chromium, Firefox, WebKit and Edge with each change; not a required check yet |
| LAN-235 | `8c613b5` | #290 | A viewer's open page stays signed in, an administrator's ends after two idle hours; on aiom (2026-12-25) |
| LAN-234, LAN-236 | `5ed636b` | #288 | The audit keeps the day of a download; the architecture page names the sign-in service with its limits; on aiom & cloud (2026-12-25) |
| LAN-258 | `be7a666` | #287 | Collection and backups say what they could not read; manual re-collection does not change the night; on aiom & cloud (2026-12-25) |
| LAN-248 | `7f950e0` | #269 | Questions, accounts and audit on the board; on aiom & cloud (2026-12-25) |
| LAN-250 | `6bc3d38` | #270 | Sign-in, gate and outage pages and the report header in the new look; on aiom & cloud (2026-12-25) |
| LAN-258 | `086e33c` | #286 | Backups on the board; on aiom & cloud (2026-12-25) |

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
- The cockpit resolves its data root once at start-up: after switching `current`, restart `aion-cockpit`.
- ZeroTier to aiom down: jump via gw to aiom's office IP with `HostKeyAlias=<aiom ZeroTier IP>` (strict check); `publish_demo.py --aiom-host` takes the alias.

## 5. Open Follow-ups (not tickets yet)

- LAN-125: devices an interrupted batch never reached have no row status (needs
  inventory-based eligibility); single-device rerun vs summary (B7); trend `resolved`
  when today's source failed (B6); `alarm_text` power/fan "failed" keywords (B5);
  S12700E fan and Huawei `NotSupply` semantics (need live raw / ops decision).
- Cockpit acceptance skill: `verify-cockpit` (LAN-67 contract) was removed with the old
  workbench in LAN-155; open a ticket if a skill for the new pages is wanted.
- Demo: `registration.xlsx` is withheld (binary, not sanitized); a sanitized workbook needs openpyxl
  rewriting and its own ticket. Tile board on very wide screens still groups by role row.
- Security review 2026-11-20 (open): per-device `legacy_algorithms: false` needs one approved single-device real check before any inventory flip.
