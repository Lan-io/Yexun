# Progress — Yexun（夜巡）

**Last Updated**: 2026-12-14
**Current Phase**: Phase 7 — Configuration analysis, fault guidance & local model assistance (started 2026-12-14; milestone LAN-188–LAN-196). Phase 6 closed 2026-12-13.
**Archives** (not loaded by default; read only for a specific ticket's history):
[Phase 0–5](docs/archive/progress-phase0-5.md) ·
[Phase 6 to 2026-10-29](docs/archive/progress-phase6.md) ·
per-ticket detail is in `CHANGELOG.md` and the PR description.

This file is a status board, not a log. Update rules: `AGENTS.md` → 文档同步与写入预算.

---

## 1. Active

- **Phase 7 order**: LAN-188 rules → LAN-189 config diff view + LAN-190 `aion.assist` base → LAN-191 queue / `run_assist` → LAN-192 briefing summary → LAN-193 / 194 / 195. LAN-196 (sequential nightly batch) switched on aiom 2026-12-14 (`-Sequential`; rollback `-Fixed`).
- LAN-76 / 77 / 78 cancelled; LAN-75 (MarkItDown) optional. Model-assist rules: `AGENTS.md` Hard Rules, `docs/assist.md`.

## 2. Recently Done (one line each; detail in `CHANGELOG.md`)

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-195 | `1682c00` | #208 | Config-level explanations: config change (masked diff fragments + section headers) and baseline hits (rules decide, model explains); no blame / commands; queue skips levels the host may not receive; `eval_only` Mac eval on fictional configs; off in production until the Windows host |
| LAN-194 | `e7a0adb` | #207 | Config baseline check: 11 owner-chosen rules in `config/baseline-rules.yaml` (Huawei / H3C; DPtech later) on the newest stored backup per device; 配置备份 section 03 with hostname + management IP; display only, not in P0–P3 |
| LAN-193 | `3043970` | #206 | Log triage suggestions: unrecognised log lines (masked, one per pattern) → model groups + candidate keywords, checked against the lines; risk-ledger panel; adoption by PR to `alarm_text`; eval 7/7 on ornith |
| LAN-192 | `fbcf3a9`, `0f4283f` | #204, #205 | Briefing summary use case (summary level, pseudonymized, `briefing-v1`), cockpit 「AI 解读 · 仅供参考」 block via `/api/assist` (plain text, queue state when none), `eval_assist.py` on sample roots |
| LAN-191 | `ae2bf21` | #203 | Offline queue + daytime `run_assist` (window, nightly-lock probe, dedupe, 3 attempts, 7-day expiry, `assist/status.json`); `AI-OM-assist` registered disabled |
| LAN-196 | `e9c7f73` | #202 | Sequential nightly entry `run_nightly.ps1` + `AI-OM-nightly` (created disabled; `-Sequential` / `-Fixed` switch), cockpit shows queued stages; aiom switched 2026-12-14 with the owner |
| LAN-190 | `33c9db9` | #201 | `aion.assist` base (off by default): settings with data levels, stdlib OpenAI-compatible client, pseudonymize + leak scan, answer checks, provenance; no caller yet |
| LAN-189 | `c36356c` | #200 | Config diff view: click a change day in 05 配置备份 → redacted line diff vs the previous backup (`/api/backups/diff`, stdlib `difflib`); demo roots get fictional configs |
| LAN-188 | `b4bf8ad` | #199 | Phase 7 renamed; `AGENTS.md` Hard Rules 「模型旁路解读」 (daytime job, off by default, data tiers, cockpit-only display) + `docs/assist.md` |
| LAN-187 | — | #198 | gw retired (move phase D): AI-OM tasks, keys and folders removed from gw; no archive kept (aiom holds all data); gw is only the ZeroTier-down jump to aiom; GitHub account key not rotated (owner) |
| LAN-186 | `d30e999` | #196 | Bounded lock wait (standard 1500 s / report 600 s / registration 1200 s, then exit 3 `wait_timeout`) + basic 3000 s hard limit (exit 5); on aiom 2026-12-12, first night 12-13 4/4 with no wait or timeout |
| LAN-110 | `71cb075` | #195 | Cockpit 「今晚流水线 n/4」 (`/api/pipeline`) + 手动恢复 runbook; coordinator stays undeployed; residual risk accepted by the owner. Closes Phase 6 |
| LAN-185 | `292ae54` | #193 | `.github/CODEOWNERS`, `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1); squash-only merging written into 开发流程 |
| LAN-184 | `6cde732` | #192 | aiom addresses and host name out of Git: `setup_aion_web.ps1` reads aiom's local host config (`deploy/aiom/aiom-host.example.psd1`); docs use placeholders; test guards docs and `deploy/` |
| LAN-183 | `5cb8ea1` | #191 | Dev workflow in `docs/conventions.md` 开发流程; `pr-lint` CI check (`scripts/check_pr.py`): PR title, Linear link, template |
| LAN-182 | `8e1abfd` | #189 | `ci.yml` Actions pinned to commit SHAs; `dependabot.yml`: monthly grouped Actions, pip/npm security only |
| LAN-181 | `013eeb4` | #188 | Linear ticket and PR conventions in `docs/conventions.md`; PR template uses `Fixes` / `Refs LAN-xxx` |
| LAN-180 | `d75f41e` | #187 | v0.6.0: `[Unreleased]` cut to `[0.6.0]`, tag `v0.6.0` and the first GitHub Release |
| LAN-179 | `74c9365` | #186 | CI registered again after the history rewrite; `workflow_dispatch`, read-only token, job timeouts, pip cache |
| sec | `54077b6` | #183 | Real inventory to gitignored `config/`; history rewritten (2026-12-10); GitHub Support purged old PR refs; repo public again 2026-12-12 |
| docs | — | — | README screenshots retaken from the LAN-178 sample data root (no production data); test count 894 |
| LAN-178 | `443de87` | #180 | `build_sample_dataset.py`: `tests/fixtures/` replayed through the real collector into a `SAMPLE` root (5 devices, RFC 5737); README no-device quick start (`AION_DATA_ROOT`, not `--root`) |
| LAN-177 | `82c6d0e` | #179 | Surface rename to Yexun: doc titles, frontend package `yexun-cockpit`, CLI help. `aion`, `AI-OM-*` tasks, systemd units unchanged |
| LAN-176 | `9566443` | #178 | CI `frontend` job (ubuntu, Node 24): tests, build, committed `dist/` must equal a fresh build; README Node 22.18+ |
| LAN-175 | `bdeafda` | #177 | CONTRIBUTING, SECURITY, issue forms + PR template; README says a fresh clone has no data. Sample dataset: LAN-178 |
| docs | — | — | README rewrite (formal tone, platform + CLI tables) and SVG architecture diagram (EN + zh-CN) replacing Mermaid |
| docs + config | — | — | Report footer / registration owner name + phone moved to gitignored `settings.report`; repo keeps a neutral default. aiom needs the `report` section before deploy |
| docs | — | — | MIT `LICENSE` added (owner decision 2026-12-09); READMEs updated; bundled fonts stay SIL OFL 1.1 |
| docs | — | — | Public README (EN + zh-CN) under the new name Yexun; vendor manuals (`资料库/`) untracked; public uplink IPs in ADX fixtures → RFC 5737 |
| LAN-174 | `8d3e208` | #166 | Cockpit `react-router` 7.18.7; `npm audit` 0; `frontend/dist` rebuilt; live on aiom + cloud (2026-12-05) |
| LAN-111 | — | — | Closed 2026-12-05: aiom tasks use Password logon (no console window); 12 days, 48 stages, one `start` each. gw Interactive snippets unchanged |
| LAN-173 | `8f442fc` | #163 | `raw/` and `backups/` keep rendered column spaces; `_clean_output` only `rstrip`s each line. On aiom since 2026-12-05 (`8d3e208`); 2026-12-06 nightly batch checked OK (owner choice A) |
| LAN-172 | `c1ca6c8` | #159, #160 | Post-rebuild review fixes (cockpit index, /wall, gate, publish, date picker, SSH, report, CLI) + 5-min silent refresh, OSPF up-state = recovery; live on aiom + cloud (2026-12-05) |
| docs + test | — | #158 | AGENTS.md rule fixes from the 2026-12-05 audit: aiom deployment text, ntc-templates reason, read-only command whitelist test, cloud demo red lines in Hard Rules |
| LAN-168 | `1e486ee` | — | 夜巡 round 2 closed: LAN-169 + LAN-170 + LAN-171 live on aiom + cloud; owner logged in on both (2026-12-04) |
| LAN-171 | `1e486ee` | #154, #155 | 夜巡 login page rebuild (direction A 巡轨): self-contained zero-script gate page, clock-only time phases, aiom 503 page |
| LAN-170 | `9f8fa18` | #151, #152, #153 | `05 配置备份` month calendar + gated as-stored `.cfg` download (`aionweb` read-only on `backups/`); 系统架构 → 06 |
| LAN-169 | `cc4d738` | #148, #149 | Calendar date picker (day/month modes) + gate-conditional logout (`X-Aion-Gate`); rail layout fix (lock under KEYS, compact logout in foot bar, `ac1fb28`) |
| LAN-158 | `0caa7c9` | #140, #141, #146 | Latest-only: aiom at main; cloud `:443` via `publish_demo.py`, `:8443` v3 retired, daily health check (`aion-hc`) |
| LAN-167 | `18c33b9` | #138 | Daily report display title 「拂晓简报」 (title, header, sub-mark, footer sign-off); filenames unchanged |
| LAN-163 | `1e25a38` | #139 | 夜巡 gate page `--mode prod/demo` (dark inline SVG, zero script), aiom 503 page + `--mode prod` task, sanitized footer `© 夜巡` |
| LAN-165 | `f8946c7` | #137 | 夜巡 presentation mode `/wall`: fixed 1920×1080 5-scene stage, presenter/URL lock sync, runtime overflow guards |
| LAN-166 | `4835a69` | #133–#136 | 夜巡 workbench hardening: 56px rail & zero-waterfall shell, overview redesign & unified risk counts, 9-col Fleet/Risks/DeviceDrawer, Device reorder & secondary page closeout |
| LAN-164 | `97bffd3` | #131 | 夜巡 brand foundation: mark + SVG wordmarks, Noto Serif SC / Yexun Mono offline subsets, dark-only palette, 拂晓简报 copy |
| fix (audit) | `75a16ec` | #123 | Cockpit `CODE_LABEL` sync + regression test, nginx `proxy_hide_header` dedup, Device/Gantt/Chart fixes, `test_data_root` macOS fix |
| security | — | #121 | 2026-11-20 review fixes: backup-summary secret redaction, `bar_svg` escaping, per-device `legacy_algorithms` |
| ops + chore | `4315a82` | #120 | Collector move gw → aiom (runbook, `deploy/aiom/`); Droid (Factory.ai) dropped: `droid-wiki/`, `droid.yml` and all references removed |
| LAN-160 | `bef52e2` | #118 | Cockpit v3 polish + `05 系统架构` module; `:8443` v3 preview behind the same gate |
| LAN-157 | `d1a21e2` | #115 | H3C S5120 / S5130S alarm registered as confirmed unsupported; post-merge review fixes |
| LAN-159 | `4bc57fb` | #114 | Healthy-device rate + per-device score replace the summed health score |
| chore | — | — | Markdown lint: one config + ignore list, no line-length rule, maintained docs at 0, CI gate |
| chore | `26583ec` | #106 | Dev env: `.gitattributes`, ASCII `.ps1` guard, pyright covers `scripts/`, encoding rules |

Keep at most ~20 rows. Move older rows to the archive.

## 3. Production State & Standing Prohibitions

These hold until an explicit owner decision changes them.

- Daily chain: basic 02:30 → standard 03:30 → report 04:00 → registration 04:15
  (Windows Task Scheduler). `StartWhenAvailable` is set; it is **not** ordered
  catch-up. Do not add `EndBoundary`.
- The four wrappers take `temp/recovery/pipeline.lock`; on a conflict standard / report / registration wait a bounded time
  (LAN-186), then exit 3 and **skip**; basic skips at once and has a 3000 s hard limit (exit 5).
- Recovery coordinator (LAN-130) is on main but **not registered**; 暂不部署 (2026-12-05, LAN-110). Missed or skipped
  stages are handled by hand: `docs/ops-windows-recovery.md` 手动恢复.
  `config/recovery.yaml` does not exist; the example is `approved: false`.
  LAN-142 found no safe office-network anchor.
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
- Security review 2026-11-20 (open): per-device `legacy_algorithms: false` needs one approved single-device real check before any inventory flip.
