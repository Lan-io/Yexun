# Progress Archive — Phase 7

Oldest rows of `PROGRESS.md` §2, moved here verbatim on 2026-12-24 to keep the board short.
Not loaded by default. The same tickets are also recorded in `CHANGELOG.md`.
Active work continues in [`PROGRESS.md`](../../PROGRESS.md).
Earlier phases: [`progress-phase6.md`](progress-phase6.md).

| Ticket | Main commit | PR | Summary |
| --- | --- | --- | --- |
| LAN-269 | `b0c9b1d` | #301 | Public repo audit: update README/SVGs, scrub privacy residuals, fix issue template label, align GitHub ruleset and Linear project `Yexun` |
| LAN-268 | `eb62a14` | #300 | Fix cockpit review consistency issues (D1–D7, O1, §7 nav risk count): port counts, interface filter scope, warnings, durations, 90-night nav |
| LAN-266 | `4cc437e` | #298 | Remove legacy cockpit `/old`, presentation mode `/wall`, `NotoSerifSC` fonts, and dead legacy libs/tests; tighten `page_of` allowlist |
| LAN-265 | `4e06e6c` | #297 | Overview device-state card fills the side column when AI box is absent |
| LAN-251 | `cc39e29` | #295 | New cockpit opens at `/deck`, old bookmarks redirect; `/old` & `/wall` removed in LAN-266 |
| LAN-233 | `0dd31a9` | #294 | Q&A answers queries starting like an order; default-deny operation verbs cover review cases |
| LAN-264 | `35b41bc` | #296 | Motion switch removed; motion always on unless OS requests reduced motion |
| LAN-263 | `6659e1d` | #293 | No 3D loaded where no graphics card can draw it; still picture clickable; backup missed count fixed |
| LAN-262 | `0686a54` | #292 | Read-only API turn queue & single shared/font chunks; nginx 100/160 limits |
| LAN-261 | `f9a8ef8` | #291 | Six wrong figures and missing words of the first full test; refused refreshes are said |
| LAN-260 | `053a109` | #289 | Every page of the new cockpit in Chromium, Firefox, WebKit and Edge with each change; not a required check yet |
| LAN-235 | `8c613b5` | #290 | A viewer's open page stays signed in, an administrator's ends after two idle hours; on aiom (2026-12-25) |
| LAN-234, LAN-236 | `5ed636b` | #288 | The audit keeps the day of a download; the architecture page names the sign-in service with its limits; on aiom & cloud (2026-12-25) |
| LAN-258 | `be7a666` | #287 | Collection and backups say what they could not read; manual re-collection does not change the night; on aiom & cloud (2026-12-25) |
| LAN-248 | `7f950e0` | #269 | Questions, accounts and audit on the board; on aiom & cloud (2026-12-25) |
| LAN-250 | `6bc3d38` | #270 | Sign-in, gate and outage pages and the report header in the new look; on aiom & cloud (2026-12-25) |
| LAN-258 | `086e33c` | #286 | Backups on the board; on aiom & cloud (2026-12-25) |
| LAN-258 | `375cb58` | #284 | A night's collection of `/next` as a staircase of sessions; on aiom & cloud (2026-12-25) |
| LAN-258 | `0683c34` | #283 | History of `/next` on the board; on aiom & cloud (2026-12-25) |
| LAN-183 | `59fa298` | #285 | `pr-lint` runs no longer cancel each other |
| LAN-258 | `101d181` | #281 | A risk of `/next` opens on its device; the hold list counts the days to the review; on aiom & cloud (2026-12-25) |
| LAN-257 | `31d447b` | #282 | The night on the architecture page of `/next` as seven small bodies with their names; on aiom & cloud (2026-12-25) |
| LAN-258 | `0f6332a` | #280 | Device page of `/next` on the board, led by the device itself; on aiom & cloud (2026-12-25) |
| LAN-257 | `17079ec` | #279 | The architecture of `/next` in space (three.js, only on that page), with a list and still pictures where it cannot be drawn; on aiom & cloud (2026-12-25) |
| LAN-256 | `485746c` | #276 | Overview of `/next` as a board of panels with the device drawn; says what is missing as missing; on aiom & cloud (2026-12-25) |
| LAN-250 | `ed08fe2` | #278 | A refused sign-in form is taken in before the connection closes (WinError 10053 in CI); on aiom & cloud (2026-12-25) |
| LAN-255 | `f5a6ea2` | #277 | The browser keeps fonts and scripts between visits; on aiom & cloud (2026-12-25) |
| LAN-259 | `31ab1ca` | #275 | The dot-matrix moon as the mark of `/next`; on aiom & cloud (2026-12-25) |
| LAN-255 | `7c062c3` | #274 | Dark look, fonts and icon rail of the new cockpit under `/next`; `DESIGN.md` fixes the look; on aiom & cloud (2026-12-25) |
| LAN-247 | `3e6cbcc` | #268 | History, collection and backups of the new cockpit under `/next`; on aiom & cloud (2026-12-25) |
| LAN-246 | `620cf7a` | #267 | Risks and hold list of the new cockpit under `/next`; a problem that could not be read no longer counts as a recovery and keeps its hold; on aiom & cloud (2026-12-25) |
| LAN-245 | `6f6c616` | #266 | Device page of the new cockpit under `/next`: problems with their own nights, port panel, trends, six sections; on aiom & cloud (2026-12-25) |
| LAN-253 | `23c700f` | #264 | Nights of one risk as a read-only query `/api/device/{id}/risks`, shared with the hold list; on aiom & cloud (2026-12-25) |
| LAN-244 | `f69eecd` | #263 | Overview of the new cockpit under `/next`; on aiom & cloud (2026-12-25) |
| LAN-243 | `fbf73dd` | #262 | Page frame of the new cockpit under `/next`: menu, date picker, device finder, 30-night bands, phone layout; links start at the top and back and another night keep the place (follow-up fixes); on aiom & cloud (2026-12-25) |
| LAN-242 | `6c6bf50` | #261 | Every parsed port is kept, physical ports are counted on their own, demo rows drop port descriptions; on aiom & cloud (2026-12-25) |
| LAN-241 | `c228ba6` | #260 | Cockpit redesign rules (`DESIGN.md`), merged clickable mockup, 75 pictures of every page and state, refined mark; documents only |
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
| LAN-254 | `48ff892` | #265 | Briefing prompt `briefing-v2` orders whom to handle first and why, skips held risks |
