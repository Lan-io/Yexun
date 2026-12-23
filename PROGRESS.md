# Progress — Yexun（夜巡）

**Last Updated**: 2026-12-24
**Current Phase**: Phase 7 — Configuration analysis, fault guidance & local model assistance (started 2026-12-14). Phase 6 closed 2026-12-13.
**Archives** (not loaded by default; read only for a specific ticket's history):
[Phase 0–5](docs/archive/progress-phase0-5.md) ·
[Phase 6](docs/archive/progress-phase6.md) ·
per-ticket detail is in `CHANGELOG.md` and the PR description.

This file is a status board, not a log. Update rules: `AGENTS.md` → 文档同步与写入预算.

---

## 1. Active

- **Cockpit redesign** (LAN-240, tickets LAN-241–LAN-252): night-coloured frame, white content sheet, one column per night. The owner approved the first draft on 2026-12-23; the merged version (`DESIGN.md`, `docs/designs/mockups/yexun-final.html`, 75 pictures covering every page and state) passed an independent review and is the design to build. On 2026-12-24 the owner left quality checks and merges of this line to Claude. The live cockpit still follows `frontend/src/styles/tokens.css`. The page frame is at `/next` beside `/deck` (LAN-243, `frontend/src/next/`, not deployed): every entry but a plain 30-night device list still opens the current page, and `/deck` holds no link to it. Each page is reviewed independently in a browser before it merges, then one switch at the end. Next: LAN-242 (keep every port in the parsed data) and LAN-244 (overview).
- **AI-OM-assist daily 13:00 + run button** (LAN-237, on aiom since 2026-12-21, `1a1a532`, rollback `98da247`; the grant check that falsely failed is fixed there since 2026-12-23, `98906ab`): the model pass runs once a day at 13:00 (was 03:00; LAN-228 is on aiom) and an administrator can start it from the overview (`立即执行` → `schtasks /run`, `aionweb` holds the run right on that one task only). Offline = 「跳过」, nothing retried that day, queue kept. Deploy and rollback: `docs/ops-migrate-gw-to-vm.md`「LAN-237」; redeploy re-registers tasks (one `aiomsvc` password rotation). Review follow-ups LAN-233–LAN-236 wait on the owner.
- **Overview redesign** (LAN-220–LAN-227): live on aiom since 2026-12-19 (`258e7f1`; rollback `d85a34c`, before the redesign `884cfb1`). Rules: `docs/reporting.md`「风险挂起清单」.
- **Hold from the cockpit** (LAN-230, on aiom since 2026-12-21 with `1a1a532`): an administrator suspends a P0–P2 risk on the overview and manages it on 09 挂起清单. Writes go to `config/holds/risk-holds.yaml` (`aionweb` may write that directory only). A `#` inside a note is kept; comments in the old file do not block the first save. Display only; nightly and scores do not read it.
- **Personal cockpit accounts** (LAN-213): live on aiom since 2026-12-18 (LAN-219); the owner checked an administrator and a viewer sign-in and the 2026-12-19 nightly was fine, LAN-219 closed. Removing the gate code and the Q&A passcode, and switching RADIUS on, each need the owner's OK. Rules: `docs/accounts.md`.
- **Cockpit Q&A** (owner decisions 2026-12-18): LAN-205 rules (`2727367`, #220) → LAN-206 core (`d754d5e`, #221) → LAN-207 embedding router (`c1de2ef`, #222) → LAN-208 service + passphrase (`7058654`, #223) → LAN-209 page (`bdd8d6a`, #224) → LAN-210 on aiom since 2026-12-18 (the owner set the passcode and tested it the same day); the 2026-12-19 nightly was fine, LAN-210 closed. Scope and limits: `docs/assist.md`「问答」.
- First Phase 7 batch (LAN-188–LAN-204) is done. LAN-196 sequential nightly on aiom since 2026-12-14 (`-Sequential`; rollback `-Fixed`).
- Next: LAN-198 Windows model host for config-level use cases (production config stays off the Mac). `AI-OM-assist` live on aiom since 2026-12-18 against the dev Mac (summary + log levels only); rollback in §3.
- LAN-76 / 77 / 78 cancelled; LAN-75 (MarkItDown) optional. Model-assist rules: `AGENTS.md` Hard Rules, `docs/assist.md`.

## 2. Recently Done (one line each; detail in `CHANGELOG.md`)

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-239 | `21080ee` | #258 | Cockpit v2 reverted: pages, styles and documents back to `98906ab`; on aiom since 2026-12-23 (rollback `d6226e1`) |
| LAN-238 | `d6226e1` | #256 | Cockpit v2: 总览 and 风险台账 become 今日, five pages plus a menu, light and dark themes, wall and sign-in pages redrawn; on aiom on 2026-12-23 only. Reverted by LAN-239 |
| LAN-231 | `70f7da5` | #251 | Tests for sign-in hashes, the second-factor switch, lost download rights and every way files are handed out, plus a real nginx + cockpit download test for read-only accounts |
| LAN-229 | `8fc7a5d` | #252 | Q&A no longer reads 「一周一共」 as Monday; redaction covers 「密码改成 X」 and `community read X`; a damaged password hash is refused instead of dropping the connection |
| LAN-228 | `8fc7a5d` | #252 | `AI-OM-assist` once a day, one pass (was every 30 minutes 08:00–22:00); on aiom; LAN-237 moves it from 03:00 to 13:00 |
| LAN-227 | `258e7f1` | #247 | The overview's risk grid is small grouped cards with device and days |
| LAN-226 | `d85a34c` | #245 | AI text shows hostnames instead of device ids; long hostnames in the overview's risk rows wrap |
| LAN-225 | `3b0fc93` | #244 | A tab left open over an upgrade reloads itself once; a page that fails shows a note, not a blank window |
| LAN-224 | `164b458` | #242 | Overview AI commentary open by default; device names jump to their risk row, copyable commands |
| LAN-223 | `4d8497e` | #240 | Hold list `config/risk-holds.yaml` folds known risks until a review date; display only, states worked out from the daily reports |
| LAN-222 | `d46f569` | #239 | Glass only on top bar, tooltip and drawer, plain background, per-browser switch; rules in `DESIGN.md` |
| LAN-221 | `51e937c` | #238 | Overview right column: one cell per device and a 30-day health calendar instead of the sparkline |
| LAN-220 | `3e25a87` | #237 | Overview groups P0–P2 rows by new / continuing / long-running / resolved, one grid cell per risk row; counts are risk rows, not ports |
| LAN-218 | `884cfb1` | #233 | `/export/` for administrators only, Q&A by account, nginx template for accounts, `switch_login.ps1`, CI job `web-stack` |
| LAN-217 | `178e8e4` | #232 | Page 08 账号与审计 (administrators only) on `/api/auth/*`; viewers see no download links; shows only once accounts are in use |
| LAN-216 | `25835ff` | #231 | RADIUS PAP sign-in (stdlib, off by default, local backup password when no server replies); five CodeQL MD5 alerts dismissed with the owner's OK, the protocol prescribes MD5 |
| LAN-215 | `1b798fb` | #230 | Sign-in service `serve_auth.py` on 8770 (same `/_gate/` addresses as the gate): password, forced change, TOTP, role checks for nginx |
| LAN-214 | `88fc8b7` | #229 | Account core `src/aion/auth/` (accounts, scrypt, lockout, sessions, audit in one SQLite file) and `manage_accounts.py` |
| LAN-212 | `6500560` | #227 | Nightly times shown as recorded or 「随后」, small layout bugs, outdated docs; on aiom with LAN-211 since 2026-12-18 (rollback `b68a7ae`) |
| LAN-211 | `2eee37e` | #226 | Architecture page laid out across the full deck, left to right; stage cards on narrow windows |
| LAN-204 | `655e732` | #219 | Log triage answer budget 16000 (thinking ran out at 8000); dev Mac model host reloaded at 32K context, aiom `timeout_s` 600 |
| LAN-203 | `1f2c3ce` | #218 | Log triage input capped at `INPUT_CHARS` (round-robin across devices, `omitted` count, `logs-v2`) so it fits a 16k-context model; 12-18 run was cut off at max_tokens |
| LAN-202 | `3b4baaa` | #217 | Delete the never-registered recovery coordinator (coordinator / run / probe, `recovery_check`, example config, their tests); keep `aion.recovery.state` / `lock`; ignore `/assist/` and `config/settings.yaml.bak*` |
| LAN-201 | `7cb09b7` | #216 | Brief source line says 「规则研判 + 本地模型解读」 when a commentary shows; `display_name` replaces the model file name in the cockpit; architecture map gets the daytime AI band; recovery coordinator dropped from map and docs (code removal LAN-202); deployed to aiom 2026-12-18 |
| LAN-199 | `b043d9e` | #215 | Deploy: `AI-OM-assist` on aiom against the dev Mac (LM Studio bound to its ZeroTier address, token auth); `setup_aiomsvc.ps1` grants aiomsvc write on `assist/`; first run 11/12 done, 10 fault cards |
| LAN-199 | `d970230` | #214 | Review fix: fault card shown only when its kept risk level + problem match the day's row (no other content's card after a change or A→B→A); real-model eval 28/28 on ornith |
| LAN-199 | `67b1882` | #213 | Fault guidance cards: one summary-level model item per risk row (no hostname / address / raw text / date, so an unchanged risk is explained once), causes + steps + read-only commands, extra checks (risk's device only, no restart / config-change advice); 风险台账 card under the expanded row; eval runs 3 worst risks per day; not deployed |
| LAN-200 | `66487ab` | #212 | Docs: `docs/conventions.md` Linear rule names `Phase 7 — 配置分析、故障指导与本地模型辅助` as the current milestone (was Phase 6) |
| LAN-197 | `1955e43` | #211 | Cleanup: 12 CodeQL `py/path-injection` alerts reviewed (not exploitable: routes allow only `[A-Za-z0-9_-]` ids, static files resolve inside `frontend/dist`, backups re-check the resolved path) and dismissed with reasons; deck assemblers refuse unsafe ids for direct callers; traversal tests; PROGRESS rows archived |
| LAN-196 | `141e950` | #210 | Fix: `register_aiom_tasks.ps1` counts only real triggers (`@($null)` was 1); on aiom since 2026-12-15 (`1955e43`) |
| LAN-195 | `37ef9a8` | #209 | Phase 7 review fixes: queue keeps items the host may not take, `max_tokens` cut-off not offline, dropped response = transport error, CJK-adjacent numbers checked; cert hook name in `ops-cloud-demo.md` |
| LAN-195 | `1682c00` | #208 | Config-level explanations: config change (masked diff fragments + section headers) and baseline hits (rules decide, model explains); no blame / commands; queue skips levels the host may not receive; `eval_only` Mac eval on fictional configs; off in production until the Windows host |
| LAN-194 | `e7a0adb` | #207 | Config baseline check: 11 owner-chosen rules in `config/baseline-rules.yaml` (Huawei / H3C; DPtech later) on the newest stored backup per device; 配置备份 section 03 with hostname + management IP; display only, not in P0–P3 |
| LAN-193 | `3043970` | #206 | Log triage suggestions: unrecognised log lines (masked, one per pattern) → model groups + candidate keywords, checked against the lines; risk-ledger panel; adoption by PR to `alarm_text`; eval 7/7 on ornith |
| LAN-192 | `fbcf3a9`, `0f4283f` | #204, #205 | Briefing summary use case (summary level, pseudonymized, `briefing-v1`), cockpit 「AI 解读 · 仅供参考」 block via `/api/assist` (plain text, queue state when none), `eval_assist.py` on sample roots |
| LAN-191 | `ae2bf21` | #203 | Offline queue + daytime `run_assist` (window, nightly-lock probe, dedupe, 3 attempts, 7-day expiry, `assist/status.json`); `AI-OM-assist` registered disabled |
| LAN-196 | `e9c7f73` | #202 | Sequential nightly entry `run_nightly.ps1` + `AI-OM-nightly` (created disabled; `-Sequential` / `-Fixed` switch), cockpit shows queued stages; aiom switched 2026-12-14 with the owner |
| LAN-190 | `33c9db9` | #201 | `aion.assist` base (off by default): settings with data levels, stdlib OpenAI-compatible client, pseudonymize + leak scan, answer checks, provenance; no caller yet |
| LAN-189 | `c36356c` | #200 | Config diff view: click a change day in 05 配置备份 → redacted line diff vs the previous backup (`/api/backups/diff`, stdlib `difflib`); demo roots get fictional configs |
| LAN-188 | `b4bf8ad` | #199 | Phase 7 renamed; `AGENTS.md` Hard Rules 「模型旁路解读」 (daytime job, off by default, data tiers, cockpit-only display) + `docs/assist.md` |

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
- Branch `wip/lan-162-tactical` is an archive of the superseded LAN-162 tactical draft: salvage from it, never merge it.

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
- Cloud host (shared with `aqunta-demo`): 108 pending Ubuntu security updates on 2026-12-04, 47 days uptime; patch + reboot needs an owner window.
- Open again since LAN-239: a collected night without a report shows devices as 正常, not 未评估. The redesign covers it (LAN-244); the live cockpit keeps the fault until then.
- Security review 2026-11-20 (open): per-device `legacy_algorithms: false` needs one approved single-device real check before any inventory flip.
