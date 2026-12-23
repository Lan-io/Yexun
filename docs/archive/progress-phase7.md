# Progress Archive — Phase 7

Oldest rows of `PROGRESS.md` §2, moved here verbatim on 2026-12-24 to keep the board short.
Not loaded by default. The same tickets are also recorded in `CHANGELOG.md`.
Active work continues in [`PROGRESS.md`](../../PROGRESS.md).
Earlier phases: [`progress-phase6.md`](progress-phase6.md).

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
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
