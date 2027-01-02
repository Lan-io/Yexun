# M8.3 生产部署后 24 小时稳定性观察记录（aiom）

本文记录 Phase 8 M8.3（`LAN-286` PR #317、`LAN-287` PR #318、`LAN-288` PR #319 及热修 PR #320）上线生产采集机 `aiom` 后的只读观察基线、24h+ 核验、`b6c3e38` 观察期修复部署烟测、`2027-01-02` 首个夜批与复合索引只读核验及真实浏览器交叉核对证据。遵循 `AGENTS.md` 与 `docs/ops-migrate-gw-to-vm.md` 安全边界，不写入内网地址、主机名或凭据。

## 1. 基线与观察时间窗

| 项 | 记录值 |
| --- | --- |
| M8.3 观察版本 | `6adc205bcde96eee737f28743907ff5918cc7470`（`6adc205`，PR #320；热修 PR #319 `e542a01`） |
| 升级前回退基线 | `8d46e70` |
| 观察起点（服务实际恢复） | `2026-12-31 21:08:37 +08:00`（`AION-web-*` 四个常驻进程实际启动时间） |
| T+0 检查截点 | `2026-12-31 21:23:00 +08:00`（约 14 分钟） |
| T+24.9h 检查截点 | `2027-01-01 22:01:24 +08:00`（约 24 小时 53 分钟，已覆盖 `2027-01-01 02:30` 日批与 `13:00` AI 解读） |
| 观察期修复上线版本 | `b6c3e388a33205dbd9cf6284f03f4a4da224f4b8`（`b6c3e38`，PR #321–#338 / `LAN-293`–`LAN-310`，`2027-01-01 22:07 +08:00` 部署） |
| CI 与代码检查证据 | PR #319/#320 13/13 全绿；`b6c3e38` CI（`53148258899`）8/8 全绿；最近代码提交 `6267ae8` CI（`53133217311`）与 CodeQL（`53133216533`）均 `success` |
| SQLite 状态（T+24.9h） | `cockpit.sqlite` `schema_meta.version = 4`，`journal_mode = delete`，`quick_check = ok`，`17,510,400 B`（16.70 MiB），141 天（`2026-08-10`–`2027-01-01`：`day_index=141` / `device_index=2818` / `quality_day=282` / `quality_device=6204` / `device_metrics=2839` / `risk_facts=2853` / `port_transitions=742`）；`auth.db` `journal_mode = wal`、`quick_check = ok`、`52.0 KB`；ACL 保持 `aiomsvc:(I)(M)` 与 `Users:(I)(RX)` |
| SQLite 状态（`2027-01-02` 复核） | `schema_meta.version = 4`，`journal_mode = delete`，`quick_check = ok`，142 天（`2026-08-10`–`2027-01-02`：`day_index=142` / `device_index=2840` / `quality_day=284` / `quality_device=6248` / `device_metrics=2861` / `risk_facts=2888` / `port_transitions=743` / 120 个去重日）；`LAN-308` 三个复合索引已自动建齐（`idx_device_index_dev_day`、`idx_device_metrics_dev_day`、`idx_risk_facts_dev_day`） |
| 关联文档与票据 | Linear `LAN-273`（已评估关闭 `Done`）、`LAN-288` 复盘文档（Document ID `6383e96a-c76b-4e8d-bdad-46f4720838c4`） |

## 2. 计划任务、监听端口与 ACL 核对

- **常驻服务任务（6/6 `Running`，`LastResult = 267009`）**：`AION-web-nginx`、`AION-web-auth`、`AION-web-gate`、`AION-web-cockpit` 在 `6adc205` 期间自 `2026-12-31 21:08:37` 无重启运行至 `2027-01-01 22:07`；`b6c3e38` 部署重载后于 `2027-01-01 22:07` 恢复 `Running`，`AION-qa-service` 于 `22:08` 重启 `Running`，`AION-qa-embed` 自 `2026-12-18 17:56:21` 运行至今。`2027-01-02` 复核时 6/6 仍为 `Running`。
- **日批与模型任务（6/6 `Ready`，未修改）**：`AI-OM-nightly`（`2027-01-02 02:30:30` code `0`）；`AI-OM-assist`（`2027-01-02 13:00:00` code `0`）；4 个阶段任务保持无独立触发器。
- **端口与磁盘**：对外仅 `nginx` 监听 `0.0.0.0:80` / `0.0.0.0:443`；`8766`、`8767`（`--mode prod`）、`8768`、`8769`、`8770` 全部仅绑 `127.0.0.1`。`C:` 已用 30.58 GB / 可用 468.63 GB。
- **权限隔离**：`raw/` 仅包含 `SYSTEM`、`Administrators`、`aiomsvc`；`aionweb` 无 `raw/` 访问权且未放宽 ACL；`gate.json` SHA256 在部署前后一致。

## 3. 夜间日批与 AI 旁路解读实测

- **`6adc205` 首个夜间日批（`2027-01-01`）**：`nightly-2027-01-01.log` 记录 `02:30:02`–`02:38:08` 按序完成 `basic`（263s，22/22）→ `standard`（205s，22/22）→ `report`（9s，产出 `analysis.json`、`daily_inspection.html`、`quality.json` `225,979 B`）→ `registration`（8s，产出 `registration.xlsx` 并增量刷新 1 天索引），`failed=none`。当日 `healthy_rate=54`（12/22）、`risk_total=10`（14 条风险行）、`trend.counts={'new': 12, 'continuing': 21, 'resolved': 4, 'unconfirmed': 0}`，7 维质量全部 `evaluated`。
- **`AI-OM-assist`（`2027-01-01`）**：`13:00:03`–`13:04:48`，`outcome=drained`，`enqueued=7 done=7 failed=0 retried=0 expired=0 skipped=baseline_explain,config_change`，`LastResult=0`。
- **`b6c3e38` 首个夜间日批（`2027-01-02`，已只读核验）**：`nightly-2027-01-02.log` 记录 `02:30:02`–`02:38:09`（`mode=sequential`）按序完成 `basic`（263s，`code=0`）→ `standard`（206s，`code=0`）→ `report`（9s，`code=0`）→ `registration`（8s，`code=0`），`failed=none`，`AI-OM-nightly` `LastResult=0`。`reports/2027-01-02/` 已产出 `analysis.json`（`84,234 B`）、`daily_inspection.html`（`91,613 B`）、`registration.xlsx`（`9,679 B`）、`quality.json`（`225,979 B`）；当日 `healthy_rate=72`，`trend.counts={'new': 2, 'continuing': 15, 'resolved': 18, 'unconfirmed': 0}`。`cockpit.sqlite` 只读检查确认 142 天、`quick_check=ok` 且 `LAN-308` 三个复合索引（`idx_device_index_dev_day`、`idx_device_metrics_dev_day`、`idx_risk_facts_dev_day`）均已自动建齐。
- **`AI-OM-assist`（`2027-01-02`，已只读核验）**：`run-state.json` 记录 `13:00:03`–`13:06:43`，`state=finished`，`outcome=drained`，`result=success`，`LastResult=0`。

## 4. `6adc205` 观察期与 `b6c3e38` 部署后 HTTP / 安全烟测

- **nginx 443 未登录校验**：`GET /_gate/` 返回 `200`（`X-Aion-Gate: accounts`，`csp_cnt=1`，`xfo_cnt=1`）；未登录携带 `If-None-Match: W/"dummy"` 访问 `/api/quality`、`/api/days` 均返回 `401`（鉴权先于 `304`）；`/next/history?date=2027-01-01` 返回 `302` 跳转至 `/_gate/?to=...`。
- **CSRF 与独立服务头（`LAN-300` / `LAN-306`）**：`127.0.0.1:8767` 与 `:8770` 的跨站 `POST /_gate/login` 和 `/_gate/logout`（`Sec-Fetch-Site: cross-site`）均返回 `400`；`8766`/`8767`/`8770` 独立服务均返回 `CSP`、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`。
- **本地只读 API（`127.0.0.1:8766`）全量实测**：全部 13 次条件端点探测（`/api/quality` 当日 `quality_json` 主路径与前日 `sqlite_v4` 回退路径、`/api/days`、`/api/fleet`、`/api/timeline`、`/api/device/dev-01`、`/trend`、`/risks`、`/api/backups`、`/baseline`、`/diff`、`/api/assist`）均 `200` + 弱 `ETag` → `304`，`Cache-Control: private, no-store`，`Vary: Cookie, Authorization, X-Aion-User`，`raw_present=null`；`/api/pipeline` 保持 `200` 无 `ETag`；用户维度 `probe-a` vs `probe-b` ETag 隔离正常；4 并发 `/api/fleet` 合并返回一致 ETag。
- **日批后 ETag 失效核对**：`2027-01-01` 日批写库后，`/api/days`、`/api/timeline`、`/api/quality?date=2026-12-31`、`/api/fleet?date=2026-12-31` 的 ETag 均相对 T+0 发生变化（按依赖指纹正常失效）。
- **静态产物与 Q&A**：`http://127.0.0.1:8766/` 返回的 `index.html` 经 LF 规范化后与仓库 blob `1cd81d378cab` 一致（`core.autocrlf=true`）；`AION-qa-embed`（`:8768/health`）与 `AION-qa-service`（`:8769/api/qa/status`）均 `200`。

## 5. 日志与常驻进程内存对比

- **日志**：`nginx error.log` 在 `2026-12-31 21:00`–`2027-01-01 22:07` 为 `0` 行；`b6c3e38` 上线后仅有 2 条无害 `[warn]`（`NotoSansSC-Interface` 字体响应体较大走临时缓冲），截至 `2027-01-02` 复核无新增条目。Windows `Application` 日志在 `6adc205` 观察期内仅 1 条无关系统激活报错（`Microsoft-Windows-Security-SPP Id=8198`），`System` 有 2 条 `TPM-WMI Id=1803`；`b6c3e38` 上线后 `Application` 错误为 `0`。

| 进程 | T+0 WS / PM (MB) | T+24.9h (`6adc205`) WS / PM (MB) | `b6c3e38` 部署后 WS / PM (MB) |
| --- | --- | --- | --- |
| `nginx.exe`（master / worker） | 10.16/2.19 · 11.17/2.79 | 10.38/2.19 · 11.36/2.72 | 10.16/2.19 · 11.64/3.55 |
| `serve_cockpit_api.py`（:8766） | 32.60 / 25.41 | 32.68 / 25.41 | 32.12 / 27.86 |
| `serve_auth.py`（:8770） | 27.71 / 19.01 | 27.79 / 19.01 | 32.58 / 22.58 |
| `demo_gate.py`（:8767） | 23.19 / 15.84 | 23.27 / 15.84 | 23.95 / 16.52 |
| `serve_qa.py`（:8769） | 32.55 / 29.27 | 32.64 / 29.27 | 32.76 / 30.70 |
| `llama-server.exe`（:8768） | 24.57 / 45.38 | 24.57 / 45.38 | 24.57 / 45.38 |

## 6. 真实浏览器验收与服务端交叉核对（`b6c3e38`）

1. **本机 Edge 会话（`2027-01-01 22:07`–`22:28`）**：
   - 登录 `POST /_gate/login → 303` 正常，累计 `200` × 88、`302` × 3、`303` × 1、`304` × 10、`401` × 4（未登录烟测），`0` 条 400/403/404/429/499/5xx。
   - 条件 API 总体 `304` 命中 `19.6%`（10/51），**`22:24:10`–`11` SPA 内切页重验命中 5/5（100%）`304`**（含 `/api/quality`、`/api/fleet`、`/api/assist`、`/api/timeline`、`/api/days`）。
   - F12 控制台 5 条 `Permissions-Policy`（`browsing-topics` 等）警告经核对线上实时响应头（仅含 `camera/microphone/geolocation/payment/usb`），确认为浏览器/扩展因素，非服务端发出。
   - F12 网络面板整页 `1.89 s`（`DOMContentLoaded 62 ms`），同时暴露 `/api/days`（`831 ms`）与 `/api/timeline`（`528 ms`）重复扫盘优化点（已另开 `LAN-313`）。
2. **受控浏览器功能巡检（`2027-01-01 22:33`–`22:37`）**：
   - 同期 `aiom` `nginx access.log` 为 **`47/47` `200`，`0` 条 4xx/5xx/429/499**（补齐了 `/api/quality -> 200`、`/api/qa/status -> 200`、`/api/backups/baseline -> 200`、`/api/backups/diff -> 200` 状态码证据）。
   - 总览、采集（「只读服务不读 raw/」文案正确）、设备详情（辅助洞察与非因果免责声明）、风险/解析提示、历史页键盘导航与输入框快捷键隔离、备份 diff、问答状态、矩阵键盘二次回车均通过。
   - **历史日静置零轮询补证**：`22:36:33` 切换至 `2026-12-31` 后至 `22:39:14`（约 2 分 41 秒），**无任何历史数据 API**（`fleet`/`quality`/`timeline`/`device`/`assist`/`backups`）发起周期轮询（仅 `22:36:50` 有 1 次 `/api/auth/assist-run`）。
   - 发现 3 个 P3 体验/无障碍问题（`Help` `Esc` 不关闭、`Nights.tsx` 空日期文案防御、`Roll.tsx` 计数动画无障碍终值），已另开 `LAN-312` 跟进；报告提及未找到的「复制设备编号」按钮实为 `Sections.tsx` 资产行内纯图标 `CopyButton`（非缺失）。

## 7. `LAN-284` 独立数据窗口现状

- 只读核查 `aiom` 最近 10 天 `data/<day>/dev-*/interfaces.json`：`2026-12-23`–`2026-12-25` 为 `full=4, partial=18`；自 `2026-12-26` 起至 `2027-01-01` 已连续 **7/7 天**达到 `full=22, partial=0, missing=0`（`port_transitions` 逐日写入正常）。
- 窗口门槛已满足，仍须经负责人批准后开展只读回放抽查再关闭 `LAN-284`。

## 8. 最终结论

- **M8.3 最终结论：`PASS`（核心生产验收通过，`LAN-273` 已关闭为 `Done`）**。
- **跟进票据与待办**：`LAN-311`（本文档同步）；后续收尾票据 `LAN-312`（`db3baaf` / PR #340）、`LAN-313`（`92c6437` / PR #341）、`LAN-314`（`bfafc1c` / PR #342）、`LAN-315`（`4884ad7` / PR #343）均已合入 `main`；`b6c3e38` 首个 `2027-01-02` 夜批、`AI-OM-assist` 与 `LAN-308` 三个复合索引均已只读核验通过。独立待办仅剩 `LAN-284` 7/7 天只读回放抽查（须负责人批准）。
- **未在本次生产浏览器人工复测（由 CI 四浏览器矩阵覆盖）**：`390×844` 移动视口与超宽屏、`performance.memory` JS Heap 曲线、≥20 次快速切换竞态与旧路由 `/old`、`/wall` 实点。
