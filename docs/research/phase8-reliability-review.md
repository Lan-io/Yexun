# Phase 8 方向 B 研究：生产可靠性与安全评审报告

- **研究范围**：夜间日批中断与部分失败、数据/日报/索引/API 一致性、备份与容灾恢复、SQLite 重建与校验、账号权限与只读隔离、下载审计、公开仓库隐私与历史暴露、部署/升级与回滚流程
- **审计基线**：`Lan-io/Yexun` `main`（`b0c9b1d`）及 Linear `P-LAN-1` 最新记录
- **核心原则**：明确区分**已解决（Resolved）**、**仍存在（Unresolved）**与**仅缺验证（Unverified）**，不把推测写成既成事实；不执行任何生产脚本或修改生产数据

---

## 1. 当前实现状态与三态分类总览

经过 Phase 6 硬化与 Phase 7 账号/顺序日批改造，Yexun 已在单台 Windows Server 2022（`aiom`）上建立了相当扎实的基础可靠性与纵深防御体系；但对照生产长期稳定运行（365 天以上）的工程要求，仍存在若干高优先级的结构性漏洞与验证空白。

### 1.1 生产可靠性与安全三态核查矩阵

| 领域 | 事项 | 当前分类 | 实证依据（代码 / 测试 / Linear） |
| --- | --- | --- | --- |
| 夜间日批 | 固定时刻四阶段撞车与锁饥饿 | **已解决** | `LAN-186` + `LAN-196`：`scripts/run_nightly.ps1` 顺序串联四阶段 + `nightly.lock` + `pipeline.lock`；`tests/test_lan186_lock_wait.py`、`tests/test_lan196_nightly.py` |
| 夜间日批 | `basic` 单段卡死拖垮整夜流水线 | **已解决** | `scripts/run_basic_all.ps1` 3000s 硬时限（exit 5）+ `run_nightly.ps1` 外层进程树 `taskkill /T /F` 兜底 |
| 夜间日批 | `basic`/`standard` 中途中断后，后续 `report`/`registration` 仍按默认运行产生不完整产物并覆盖索引（含 `LAN-125` B5/B7） | **仍存在** | `scripts/run_nightly.ps1` L89–123 明确「某段失败后面照跑」；`src/aion/recovery/state.py` L155–161 将 `report` 标为 `blocked`，但此时 `analysis.json` 与 `cockpit.sqlite` 已被写入 |
| 夜间日批 | `standard` 阶段超时口径与 `2026-12-26` 顺序日批含 `LAN-242` 实跑表现 | **仅缺验证** | Linear `LAN-252` 2026-12-24 / 2026-12-25 评论；项目更新 `72a0aa76` 未附 2026-12-26 执行日志 |
| 数据一致性 | 采集落盘防半写 JSON | **已解决** | `collect.py`、`assist/queue.py`、`cockpit/holds.py` 普遍采用临时文件 + `os.replace` 原子写 |
| 数据一致性 | 断批场景下 `load_day.py` 与 `cockpit/index.py` 数据源不一致 | **仍存在** | `src/aion/analysis/load_day.py` L857 在缺 `summary_*.json` 时回退读 `meta_*.json`；`src/aion/cockpit/index.py` L441、L507 只读 `summary_*.json` |
| 数据一致性 | 日报 `day_trends.py` 与驾驶舱 `deck.py` 的「已恢复」语义分裂（`LAN-125` B6） | **仍存在** | `src/aion/analysis/day_trends.py` L388–395 缺采或未评估仍把昨日风险判为 `STATUS_RESOLVED`；`src/aion/cockpit/deck.py` L562–569 在读侧用 `RiskReports` 二次覆写 |
| 数据一致性 | `cleanup.py` 清理过期目录后 `cockpit.sqlite` 残留幽灵行，且未清理 `assist/` 与孤儿 `.tmp` | **仍存在** | `src/aion/cleanup.py` L24–46 仅清理 `raw`/`data`/`backups`/`logs`/`reports`，不触及 `cockpit.sqlite` 与 `assist/` |
| 备份与容灾 | 网络设备配置每日自动备份（`.cfg`）与 180 天保留 | **已解决** | `standard` profile 配置备份 + `src/aion/analysis/backup_continuity.py` + `tests/test_security_review_20261125.py` |
| 备份与容灾 | **平台自身状态备份与恢复**（`auth.db`、`gate.json`、私有 CA、`config/`、`known_hosts`、历史 `data/`/`reports/`/`backups/`） | **仍存在** | 仓库 `deploy/aiom/` 与 `scripts/` 中完全没有平台数据/凭据/SQLite 的定时异机或快照备份及恢复验证脚本 |
| SQLite 索引 | `cockpit.sqlite` 损坏自愈时仅重建当日导致全历史索引静默清零 | **仍存在** | `src/aion/cockpit/index.py` L379–386 删库重建空表，04:15 日批调用 `rebuild_index(day=today)`（L694–716）仅回写当日 |
| SQLite 索引 | WAL 切回 DELETE 模式吞错，导致只读 `aionweb` 打开失败降级慢速 JSON | **仍存在** | `src/aion/cockpit/index.py` L723–736 `_settle_journal_for_readers()` 捕获并静默忽略 `OperationalError` |
| SQLite 索引 | `/api/pipeline` 每次请求整库复制 `cockpit.sqlite` 到临时目录 | **仍存在** | `src/aion/recovery/state.py` L378–411 `_read_day_index()` 每次调用 `shutil.copy2` 复制整个 SQLite 文件，未按 `mtime` 缓存 |
| 账号与权限 | 最小权限双账号隔离（`aiomsvc` 采集 vs `aionweb` 只读 Web，仅对 `config/holds/` 可写，仅可启动 `AI-OM-assist`） | **已解决** | `deploy/aiom/setup_aiomsvc.ps1`、`setup_aion_web.ps1` L68–84、`assist_run_acl.ps1`；`aionweb` 禁止交互/RDP/网络登录 |
| 账号与权限 | 个人账号 PBKDF2/TOTP/RADIUS、防并行爆破、同源 CSRF 校验、最后管理员保护 | **已解决** | `src/aion/auth/{store,service,api,passwords,totp,radius}.py`、`tests/test_lan218_web_stack.py` |
| 账号与权限 | `auth.db` 在高并发 `auth_request` 下使用默认 DELETE 日志模式写 `seen_at` 的锁竞争风险 | **仍存在** | `src/aion/auth/store.py` L238 未开启 WAL 模式，L655–656 每 60s 更新 `sessions.seen_at` |
| 账号与权限 | 22 台生产设备逐台核查 `legacy_algorithms: false`（2026-11-20 安全复核遗留） | **仅缺验证** | 代码已支持每设备开关（`tests/test_security_review_20261125.py` L187–226），但 `PROGRESS.md` §5 记为待生产逐台核实 |
| 下载审计 | 管理员限定 `/export/*` + 导出动作记入 `auth.db` 审计表 + 敏感配置片段脱敏 | **已解决（有局部偏差）** | `deploy/aiom/nginx-aion-aiom-accounts.conf` L87–96、L159–166；`src/aion/auth/service.py` L285–288 |
| 下载审计 | `auth-export` 发生在代理之前，导致 404/500/取消下载仍被记为成功 `export`，且与 `cockpit/api.py` `backup_access_line` 割裂 | **仍存在** | `src/aion/auth/service.py` L285–288 在 `auth_request` 阶段写审计；`src/aion/cockpit/api.py` L241–250 仅向 stdout 打印字节数且无用户名 |
| 公开仓库隐私 | 根目录文档、`docs/`、`deploy/`、`src/` 无真实内网 IP/主机名；云端 Demo 脱敏 + 泄漏扫描（含 `LAN-242` 端口描述剥离） | **已解决** | `LAN-184`、`LAN-269`、`tests/test_lan184_host_config.py`、`src/aion/demo/sanitize.py` L409–426 |
| 公开仓库隐私 | `tests/fixtures/` 存在 17 文件 220 处 RFC 1918 IP、5 文件 12 处 MAC、2 处日志用户名形态；公开 Git 历史残留早于 `LAN-184`/`LAN-269` 的记录 | **仍存在** | `tests/test_lan184_host_config.py` L3 主动跳过 `tests/fixtures/`；实测扫描确认残余模式（具体是否涉敏需负责人确认）；历史提交尚未决策治理策略 |
| 部署升级回滚 | 云端 Demo 发布原子软链切换、双端泄漏复检、自检失败自动回滚 | **已解决** | `scripts/publish_demo.py`、`src/aion/demo/publish.py`、`docs/ops-cloud-demo.md` |
| 部署升级回滚 | `aiom` 登录模式切换（`switch_login.ps1`）含 `nginx -t` 预检、活检与自动回退 | **已解决** | `deploy/aiom/switch_login.ps1` L50–80 |
| 部署升级回滚 | `aiom` 日常升级脚本 `setup_aion_web.ps1` 缺少 `nginx -t` 预检、回退与错误中止（`$ErrorActionPreference = 'Continue'`）；nginx 未启 `gzip` | **仍存在** | `deploy/aiom/setup_aion_web.ps1` L18、L65、L144–148；`deploy/aiom/nginx-aion-aiom-accounts.conf` 全文无 `gzip` |
| 部署升级回滚 | `register_aiom_tasks.ps1` 密码轮换非原子性（部分任务失败会停留在旧密码） | **已缓解（需运维注意）** | `deploy/aiom/register_aiom_tasks.ps1` L75–129 已做失败汇总并 exit 1 提示重跑 |
| 部署升级回滚 | 云端健康检查（`aion-healthcheck.timer`）仅写 `journald` 无外部告警通道；`browsers` CI 未设为必选检查 | **仅缺验证/待决** | `docs/ops-cloud-demo.md` L199；`PROGRESS.md` §5 |

---

## 2. 重点问题详解与实证证据

### 2.1 SQLite 索引损坏清零历史与 WAL 锁竞争

1. **历史静默清零**：`src/aion/cockpit/index.py` L379–386 中 `connect_index()` 检测到 `sqlite3.DatabaseError` 时会直接删除损坏的 `cockpit.sqlite` 并创建空库。若该事件发生在 04:15 `run_registration_daily.ps1` 执行 `scripts/rebuild_cockpit_index.py`（默认仅重建当日 `--date today`）时，函数返回成功（exit 0），但 `day_index` 仅剩下今天 1 天，过去 90–365 天的索引全部静默消失，直到人工察觉并执行 `--all-days`。
2. **WAL 模式滞留**：`index.py` L723–736 `_settle_journal_for_readers()` 尝试将日志模式从 `WAL` 切回 `DELETE` 以便无写权限的 `aionweb` 打开只读数据库，但发生 `sqlite3.OperationalError`（例如 04:15 恰好有值守大屏或用户刷新触发了 `serve_cockpit_api.py` 的读事务）时被 `except sqlite3.OperationalError: pass` 静默吞掉。数据库遗留 `-wal`/`-shm` 处于 WAL 模式，导致后续只读打开失败并频繁回退至慢速磁盘 JSON 扫描。
3. **每轮巡检状态全库拷贝**：`src/aion/recovery/state.py` L378–411 `_read_day_index()` 为避免触发 live DB 的 sidecar 文件，每次 `/api/pipeline` 请求都将整个 `cockpit.sqlite`（含 `-wal`/`-shm`）复制到临时目录再查询一行。随着历史数据增长，每 5 分钟全客户端轮询将制造持续的磁盘复制放大。

### 2.2 跨层数据口径不一致（采集 / 日报 / 索引 / 驾驶舱）

1. **断批回退不一致**：`src/aion/analysis/load_day.py` L857 在采集被中断未写出 `summary_<profile>.json` 时，能回退汇总单设备 `meta_<profile>.json` 并将 `incomplete=True`；但 `src/aion/cockpit/index.py` L441、L507 只读取 `summary_<profile>.json`，导致同一天的 `analysis.json` 与 `cockpit.sqlite` 中的 `basic_attempted`/`standard_attempted` 计数相互矛盾。
2. **「今日消失 / 已恢复」语义分裂（`LAN-125` B6）**：`src/aion/analysis/day_trends.py` L388–395 直接用 `prev_keys - curr_keys` 计算 `STATUS_RESOLVED`，当某台设备今天采集失败或某项因解析异常未评估时，正式日报 `daily_inspection.html` 和 `analysis.json` 仍误报该风险「今日消失」；而 `src/aion/cockpit/deck.py` L562–569 在驾驶舱读侧用 `RiskReports.night()` 过滤掉 `not_collected`/`not_evaluated`，形成「日报说恢复、驾驶舱说未确认」的双重真相。
3. **清理后索引失步**：`src/aion/cleanup.py` 每周删除超过 90 天的 `data/<day>/` 和超过 365 天的 `reports/<day>/`，但不通知或裁剪 `cockpit.sqlite`，同时不清理 `assist/queue/` 之外的残留文件或异常中断残留的 `*.tmp` 文件。

### 2.3 平台自身无容灾备份机制

Yexun 很好地解决了「网络设备配置备份」，但作为单台 Windows VM（`aiom`）一体机，其自身存在 5 类不可再生或高恢复成本状态文件：

- `C:\ProgramData\aion-auth\auth.db`（所有个人账号、TOTP 密钥、180 天审计记录）
- `C:\ProgramData\aion-gate\gate.json` 与 `C:\ProgramData\aiom-setup\ca\ca.key`（门禁哈希与已下发到员工电脑信任的私有根 CA）
- `config/device-inventory.json`、`config/settings.yaml`、`config/holds/risk-holds.yaml`、`config/baseline-rules.yaml`
- `C:\Users\aiomsvc\.ssh\`（只读私钥与 `known_hosts`）
- 历史 `reports/`、`backups/`、`data/`

目前仓库无任何针对上述平台资产的加密归档、脱机备份或恢复演练脚本；一旦 VM 磁盘或 `auth.db` 损坏，审计历史与私有 CA 信任链将直接中断。

### 2.4 `setup_aion_web.ps1` 升级脆弱性与下载审计偏差

1. **升级无预检无回退**：`deploy/aiom/setup_aion_web.ps1` L18 设置 `$ErrorActionPreference = 'Continue'`，L65 无条件覆盖 `nginx.conf` 且不执行 `nginx -t`，L144 直接 `Stop-Process -Force` 强杀 nginx。相比之下 `switch_login.ps1` 已有完整的 `nginx -t` + 20 次健康探测 + 自动回滚，但日常升级文档指示运行的是 `setup_aion_web.ps1`。
2. **导出审计前置偏差**：`deploy/aiom/nginx-aion-aiom-accounts.conf` L159–166 通过 `auth_request /_gate/auth-export` 鉴权，鉴权通过时 `auth/service.py` L288 立即写入 `kind="export"` 审计行；若随后 `serve_cockpit_api.py` 返回 `404 export_missing` 或传输中断，审计日志仍记录为已完成下载，无法与 `cockpit/api.py` L241 实际下发的字节数关联。
3. **公开仓库隐私深度评估**：`LAN-269` 完成了公开文档和模板清理，但 `tests/fixtures/` 中的 220 处 RFC 1918 地址、12 处 MAC、2 处日志账号形态仍未被自动化门禁检查；同时，Git 历史提交中的早期内容需由负责人明确评估风险（是否属于已轮换/脱敏数据或仅需对未来强制门禁）。

---

## 3. 根本原因分析

1. **派生存储生命周期与真源解耦不足**：`cockpit.sqlite` 定位为可重建的只读派生缓存，但既未实现「原子构建临时库再替换（`build-to-temp + os.replace`）」，也未与 `cleanup.py` 形成同步裁剪，导致损坏清零、WAL 锁冲突和幽灵行三类问题同源爆发。
2. **「写侧未修正、读侧打补丁」的历史折中**：`LAN-246`/`LAN-253` 为了在驾驶舱快速消除 B6 误报，在 `deck.py` 读侧叠加了 `RiskReports` 修正，但未同步回 `day_trends.py` 源头，导致日报与驾驶舱口径分裂。
3. **单机渐进式运维缺少统一的发布/备份闭环**：`switch_login.ps1` 与 `publish_demo.py` 均出自后期高标准迭代，而早期 `setup_aion_web.ps1` 与平台自备份尚未按同等原子性与回滚标准补齐。
4. **门禁覆盖存在刻意豁免区**：`test_lan184_host_config.py` 为避免破坏历史样本断言而排除了 `tests/fixtures/`，使早期未彻底 RFC-5737 化的样本滞留在公开仓库。

---

## 4. 可能的技术方案

针对方向 B 的高优先级问题，评估三套不同深度的加固方案：

- **方案 1：最小修补（仅修 Bug，不改构建与发布模式）**
  - 在 `index.py` 加几行重试 WAL 切换，手工补文档提醒负责人定期手动备份 VM，其余不动。
- **方案 2：原子索引构建 + 统一口径 + 升级安全化 + 轻量平台自备份（推荐）**
  1. **SQLite 原子重建与一致性**：`cockpit/index.py` 改为「检测损坏或 schema 变更时自动触发全历史 `--all-days` 重建」+「在同目录临时文件构建并 `PRAGMA journal_mode=DELETE` + `PRAGMA integrity_check` 通过后原子切换（或在带重试短窗口内先 checkpoint 再切换）」，同时让 `index.py` 复用 `load_day.py` 的 `meta` 回退统计；`state.py` 改为 `sqlite3.connect("file:...?mode=ro&immutable=1", uri=True)`（或基于 `(mtime, size)` 缓存避免每请求全库拷贝）。
  2. **修复 B6 双重真相**：将 `RiskReports` 的 `not_collected`/`not_evaluated` 判定统一沉淀至 `src/aion/analysis/day_trends.py`（新增 `STATUS_UNCONFIRMED` 状态），让 `analysis.json`、`daily_inspection.html` 与驾驶舱保持完全一致（不改变 P0–P3 风险等级和健康设备率）。
  3. **清理联动**：`cleanup.py` 清理完成后自动裁剪 `cockpit.sqlite` 过期天并清理超期 `assist/` 与超过 24 小时的孤儿 `*.tmp`。
  4. **升级安全化 + Gzip**：`setup_aion_web.ps1` 改用 `$ErrorActionPreference = 'Stop'`，复用 `switch_login.ps1` 同款 `nginx -t` 预检、旧配置备份、健康探测与自动回滚；在 `nginx-aion-aiom*.conf` 开启 `gzip on`（针对 `js`/`css`/`json`/`svg`）。
  5. **轻量平台自备份脚本**：提供 `scripts/backup_platform_state.ps1`（使用 `sqlite3 .backup` 安全热备 `auth.db`，打包 `config/`、`holds/`、`known_hosts`、私有 CA 公钥/元信息到负责人指定的异地/NAS 目标目录，明确分离敏感私钥加密策略与校验脚本）。
  6. **公开仓库 `tests/fixtures/` 脱敏核查与守护**：将 `tests/fixtures/` 中任何真实内网 IP/MAC/账号替换为 RFC 5737 / 本地管理 MAC / `operator`，同步更新基线 JSON，并将 `tests/fixtures/` 纳入隐私扫描守护（保留对模拟值的白名单）；同步为 `auth.db` 启用 `PRAGMA journal_mode=WAL` + `synchronous=NORMAL` 消除并发写入锁争用。
- **方案 3：引入外部监控栈与集中数据库（PostgreSQL + Prometheus + Alertmanager）**
  - 用独立数据库和监控代理替代 SQLite 与文件真源。

---

## 5. 不同方案的优缺点对比

| 评估项 | 方案 1（最小修补） | 方案 2（原子索引 + 统一口径 + 升级/备份加固，推荐） | 方案 3（外部 DB/监控栈） |
| --- | --- | --- | --- |
| 解决核心可靠性隐患 | 仅缓解症状；损坏丢历史、B6 裂口、无自备份、升级断服风险仍在 | **根治全部 P0/P1 隐患**，消除损坏清零、WAL 降级与跨层不一致 | 过度设计，引入大量运维故障点 |
| 符合单机架构与零新依赖原则 | 符合 | **100% 符合**（纯 Python stdlib + PowerShell 5.1，零新增第三方依赖） | 严重违背 `AGENTS.md` 单机一体与离线轻量定位 |
| 兼容性与回滚能力 | 高 | **高**：文件真源格式兼容，SQLite 自动重建，nginx 升级自动回滚 | 极低，需全面迁移数据与部署脚本 |
| 实施与维护成本 | 极低 | **中低**：可拆成 4–5 个完全独立的单 Agent 任务 | 极高 |

---

## 6. 对现有架构的影响

- **不改变既有单机一体部署形态**：继续以 Windows Server 2022 + Task Scheduler + 127.0.0.1 三服务 + nginx:443 运行。
- **不改变 P0–P3 风险等级与健康设备率**：B6 修复仅影响趋势栏「今日消失 vs 采集失败未确认」的展示分类，且驾驶舱早已按此逻辑展示；需经负责人确认后同步到 `daily_inspection.html`（对应 `LAN-252` 评论遗留项）。
- **下载审计增强边界**：在 `nginx-aion-aiom-accounts.conf` 仅靠 `auth_request` 无法获知上游 HTTP 状态码；最小侵入改进方案是让 `cockpit/api.py` 在 `/export/*` 响应日志中读取 nginx 透传的 `X-Aion-User`（通过 `auth_request_set $aion_user $upstream_http_x_aion_user; proxy_set_header X-Aion-User $aion_user;`），使服务端实际传输日志同时具备「操作人 + 文件 + 日期 + 实际字节数 + 200/404 结果」，与 `auth.db` 前置授权审计形成闭环，无需让 `cockpit` 服务获得 `auth.db` 写权限（严格维持最小权限隔离）。

---

## 7. 实施复杂度

| 子任务 | 复杂度 | 预计改动面 |
| --- | --- | --- |
| SQLite 损坏自动全量重建 + 原子切换/WAL 修复 + `index.py` meta 回退 + `state.py` 缓存优化 | 中 | `src/aion/cockpit/index.py`、`src/aion/recovery/state.py`、`src/aion/cleanup.py` |
| `setup_aion_web.ps1` 原子预检回滚 + nginx `gzip` + `auth.db` WAL + 导出日志 `X-Aion-User` 贯通 | 低 | `deploy/aiom/setup_aion_web.ps1`、`deploy/aiom/nginx-aion-aiom*.conf`、`src/aion/auth/store.py`、`src/aion/cockpit/api.py` |
| B6 日报与驾驶舱「未确认」语义统一（需负责人先确认） | 低 | `src/aion/analysis/day_trends.py`、`src/aion/report/renderer.py` |
| `tests/fixtures/` 深度脱敏检查与隐私门禁扩展 | 中低 | `tests/fixtures/**`、`tests/test_lan184_host_config.py` |
| 平台状态自备份脚本与恢复演练 runbook | 低 | `scripts/backup_platform_state.ps1`、`docs/ops-migrate-gw-to-vm.md` |

---

## 8. 回归风险与缓解措施

| 回归风险 | 等级 | 缓解措施 |
| --- | --- | --- |
| Windows 下 `os.replace` 替换被 `aionweb` 打开的 `cockpit.sqlite` 触发 `PermissionError` | **高** | 在 Windows（`windows-latest` CI）专门编写并发只读读者 + 写入重建的压力测试；采用短连接关闭 + 有限重试 + checkpoint 切 DELETE 模式，失败时保底保留旧库并退出非 0 告警，绝不静默删库 |
| 修改 `tests/fixtures/` 中的 IP/MAC 破坏既有 parser 单元测试断言 | 中 | 逐目录脱敏并同步更新对应 `standard_parse_baseline.json` 与测试预期，保证 `pytest tests` 100% 绿色 |
| `nginx-aion-aiom-accounts.conf` 开启 `gzip` 或新增 `auth_request_set` 影响 `test_lan218_web_stack.py` 模板一致性校验 | 低 | 同步更新 `nginx-aion-aiom.conf`、`nginx-aion-aiom-accounts.conf` 与 `tests/test_lan218_web_stack.py`（该测试明确守护两套模板的公共段等价） |
| 修改 `day_trends.py` 的 `resolved` 语义影响依赖 `analysis.json` 的既有日报测试 | 中 | 保持 `resolved` 仅包含经确认已恢复的条目，新增 `unconfirmed` 列表；全量回归 `tests/test_lan172_regression.py`、`tests/test_daily_report.py` 与 `tests/test_lan253_risk_nights.py` |

---

## 9. 测试与验收方式

1. **自动化测试要求**：
   - 新增 SQLite 故障注入测试：人为截断/损坏 `cockpit.sqlite` 后运行单日重建，断言自动触发全历史重建且所有历史天完整恢复；模拟并发只读连接占用时验证 WAL→DELETE 不再静默失败。
   - 新增断批一致性测试：构造缺失 `summary_standard.json` 但含部分 `meta_standard.json` 的目录，断言 `load_day.py` 与 `cockpit/index.py` 返回的设备计数完全一致。
   - 新增清理联动测试：`cleanup.py` 删除过期天后再查 `cockpit.sqlite`，断言无幽灵日期行。
   - Windows CI 验证 `setup_aion_web.ps1` 配置损坏时的 `nginx -t` 拦截与零断服回滚，以及 `gzip` 响应头验证。
   - 新增下载审计全链路测试（扩展 `test_lan218_web_stack.py`）：验证管理员下载成功/404 与只读账号被拒（403）在 `auth.db` 与 cockpit 访问日志中精确可对账。
2. **真实生产验证要求**：
   - `LAN-252` 验收补证（P0 首要项）必须在 `aiom` 真实夜间日批与浏览器中完成。
   - 平台自备份脚本须在 `aiom` 上执行一次向临时目录的恢复演练并校验 `auth.db` 完整性（`PRAGMA integrity_check`）。
   - `legacy_algorithms: false` 逐台核查须由负责人批准后按单台非日批窗口验证。

---

## 10. 推荐实施方案

**推荐按方案 2 分 3 个高内聚阶段落地，优先纳入 Phase 8 P0（生产验收、隐私与可靠性收尾）**：

1. **立即可做（P0-1）**：补齐 `LAN-252` 缺失的 6 项生产证据，完成 `LAN-252` / `LAN-240` 正式验收关单与 `v0.7.0` 归档，顺手修正 `PROGRESS.md` 与 `docs/ops-cloud-demo.md` 的 3 处文档漂移。
2. **紧随其后（P0-2）**：落地 SQLite 索引可靠性加固（损坏全量重建、WAL 切换修复、断批 `meta` 回退、`cleanup` 联动、`state.py` 免全库拷贝、`auth.db` WAL）与 `setup_aion_web.ps1` 升级预检回滚 + nginx `gzip` + 导出审计 `X-Aion-User` 贯通。
3. **负责人确认后推进（P0-3）**：完成 `tests/fixtures/` 深度脱敏与隐私门禁扩展、平台自身状态定时备份脚本、B6 日报「未确认」口径对齐，并就公开仓库早期 Git 历史风险给出明确处置结论（维持现状并轮换/确认无敏，或另行决策清理）。
