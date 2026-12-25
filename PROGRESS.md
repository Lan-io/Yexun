# Progress — Yexun（夜巡）

**Last Updated**: 2026-12-25
**Current Phase**: Phase 7 — Configuration analysis, fault guidance & local model assistance (started 2026-12-14). Phase 6 closed 2026-12-13.
**Archives** (not loaded by default; read only for a specific ticket's history):
[Phase 0–5](docs/archive/progress-phase0-5.md) ·
[Phase 6](docs/archive/progress-phase6.md) ·
[Phase 7 (first batch)](docs/archive/progress-phase7.md) ·
per-ticket detail is in `CHANGELOG.md` and the PR description.

This file is a status board, not a log. Update rules: `AGENTS.md` → 文档同步与写入预算.

---

## 1. Active

- **All ports kept** (LAN-242, merged, not on aiom): `interfaces_sample` holds every parsed port, new `physical_total` / `physical_up`; port data is complete only from the night after it is deployed, which needs the owner's OK. The demo sanitizer now also drops port descriptions inside recorded rows: republish the online demo after merge.
- **Cockpit redesign** (LAN-240): every page is built and merged (`frontend/src/next/`, not deployed). On 2026-12-24 the owner fixed the dark look (`DESIGN.md`, reference pictures in `docs/designs/baseline/`; what pages say: `docs/cockpit-content.md`) and left quality checks and merges to Claude. LAN-251 puts it at `/deck`, sends the old addresses to their new pages and keeps the old cockpit at `/old` and `/wall`; it merges only after the owner has seen the whole, together with LAN-254 (AI prompt, #265, waits for one run against the real model on the Mac). After it: compare one night of real data between `/deck` and `/old` on aiom, then, once it has been quiet for a while, one PR that removes the old cockpit. Steps and three ways back: `docs/ops-migrate-gw-to-vm.md`「切换到新界面」.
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
| LAN-251 | `cc39e29` | #295 | New cockpit opens at `/deck` (old at `/old` as hidden fallback, `/wall` unchanged); old bookmarks redirect; not deployed |
| LAN-233 | `0dd31a9` | #294 | Q&A answers queries starting like an order; default-deny operation verbs cover review cases; not deployed |
| LAN-264 | `35b41bc` | #296 | Motion switch removed from `/next`; motion always on unless OS requests reduced motion; not deployed |
| LAN-263 | `6659e1d` | #293 | No 3D loaded where no graphics card can draw it; still picture clickable; backup missed count fixed; not deployed |
| LAN-262 | `0686a54` | #292 | Six overviews opened at once take 0.3 s instead of 6.1 s; first come, first served; nginx lets five people open the cockpit at the same moment; not deployed |
| LAN-261 | `f9a8ef8` | #291 | Six wrong figures and missing words of the first full test; refused refreshes are said; not deployed |
| LAN-260 | `053a109` | #289 | Every page of `/next` in Chromium, Firefox, WebKit and Edge with each change; not a required check yet |
| LAN-235 | `8c613b5` | #290 | A viewer's open page stays signed in, an administrator's ends after two idle hours; not deployed |
| LAN-234, LAN-236 | `5ed636b` | #288 | The audit keeps the day of a download; the architecture page names the sign-in service with its limits; not deployed |
| LAN-258 | `be7a666` | #287 | Collection and backups of `/next` say what they could not read; a device collected again by hand does not change the night; not deployed |
| LAN-248 | `7f950e0` | #269 | Questions, accounts and audit of `/next` on the board; not deployed |
| LAN-250 | `6bc3d38` | #270 | Sign-in, gate and outage pages and the report header in the new look; goes live with the next deploy, there is no `/next` for it |
| LAN-258 | `086e33c` | #286 | Backups of `/next` on the board; not deployed |
| LAN-258 | `375cb58` | #284 | A night's collection of `/next` as a staircase of sessions; not deployed |
| LAN-258 | `0683c34` | #283 | History of `/next` on the board; not deployed |
| LAN-183 | `59fa298` | #285 | `pr-lint` runs no longer cancel each other |
| LAN-258 | `101d181` | #281 | A risk of `/next` opens on its device; the hold list counts the days to the review; not deployed |
| LAN-257 | `31d447b` | #282 | The night on the architecture page of `/next` as seven small bodies with their names; not deployed |
| LAN-258 | `0f6332a` | #280 | Device page of `/next` on the board, led by the device itself; not deployed |
| LAN-257 | `17079ec` | #279 | The architecture of `/next` in space (three.js, only on that page), with a list and still pictures where it cannot be drawn; not deployed |
| LAN-256 | `485746c` | #276 | Overview of `/next` as a board of panels with the device drawn; says what is missing as missing; not deployed |
| LAN-250 | `ed08fe2` | #278 | A refused sign-in form is taken in before the connection closes (WinError 10053 in CI); not deployed |
| LAN-255 | `f5a6ea2` | #277 | The browser keeps fonts and scripts between visits; not deployed |
| LAN-259 | `31ab1ca` | #275 | The dot-matrix moon as the mark of `/next`; not deployed |
| LAN-255 | `7c062c3` | #274 | Dark look, fonts and icon rail of the new cockpit under `/next`; `DESIGN.md` fixes the look; not deployed |
| LAN-247 | `3e6cbcc` | #268 | History, collection and backups of the new cockpit under `/next`; not deployed |
| LAN-246 | `620cf7a` | #267 | Risks and hold list of the new cockpit under `/next`; a problem that could not be read no longer counts as a recovery and keeps its hold; not deployed |
| LAN-245 | `6f6c616` | #266 | Device page of the new cockpit under `/next`: problems with their own nights, port panel, trends, six sections; not deployed |
| LAN-253 | `23c700f` | #264 | Nights of one risk as a read-only query `/api/device/{id}/risks`, shared with the hold list; not deployed |
| LAN-244 | `f69eecd` | #263 | Overview of the new cockpit under `/next`; not deployed |
| LAN-243 | `fbf73dd` | #262 | Page frame of the new cockpit under `/next`: menu, date picker, device finder, 30-night bands, phone layout; links start at the top and back and another night keep the place (follow-up fixes); not deployed |
| LAN-242 | `6c6bf50` | #261 | Every parsed port is kept, physical ports are counted on their own, demo rows drop port descriptions; not deployed |
| LAN-241 | `c228ba6` | #260 | Cockpit redesign rules (`DESIGN.md`), merged clickable mockup, 75 pictures of every page and state, refined mark; documents only |
| LAN-239 | `21080ee` | #258 | Cockpit v2 reverted: pages, styles and documents back to `98906ab`; on aiom since 2026-12-23 (rollback `d6226e1`) |
| LAN-238 | `d6226e1` | #256 | Cockpit v2: 总览 and 风险台账 become 今日, five pages plus a menu, light and dark themes, wall and sign-in pages redrawn; on aiom on 2026-12-23 only. Reverted by LAN-239 |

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
- Open again since LAN-239: a collected night without a report shows devices as 正常, not 未评估. `/next` shows it as 简报未生成 (LAN-244); the live cockpit keeps the fault until the switch.
- Security review 2026-11-20 (open): per-device `legacy_algorithms: false` needs one approved single-device real check before any inventory flip.
