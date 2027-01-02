# AGENTS.md — Yexun（夜巡）

## Project

多厂商网络设备 AI 自动化运维平台。
覆盖设备只读巡检、配置分析、故障检测与指导、配置备份、自动报告及本地驾驶舱工作台。Phase 6（系统硬化、稳定性与交付）已于 2026-12-13 收口；Phase 7「配置分析、故障指导与本地模型辅助」核心能力已完成（仅 `LAN-198` 专用模型机挂起待硬件到位）；Phase 8（数据可信度、运维历史智能与生产稳态深化，M8.0–M8.3 及观察期优化批次）已于 2027-01-02 全部完成并关闭（`LAN-270`–`LAN-273` 全部 `Done`）；历史阶段决议已归档，详见 `PROGRESS.md`。拓扑已移出当前范围。

当前厂商：Huawei、H3C、DPtech（保持可扩展）。

## Architecture

- **职责边界**：
  - `src/aion/ssh/`：SSH 会话层
  - `src/aion/vendors/`：厂商插件注册表（`supports` / `commands` / `parse`）；collect 只查表
  - `src/aion/profiles/`：采集 Profile 定义（命令表仍在此，不按 hostname/IP 分叉）
  - `src/aion/parsers/`：厂商输出解析
  - `src/aion/analysis/`：数据分析与风险计算
  - `src/aion/report/`：报告渲染
  - `src/aion/registration/`：设备登记表
  - `src/aion/cockpit/`：驾驶舱只读索引、Read Model 与查询
  - `src/aion/auth/`：驾驶舱个人账号（账号、密码、会话、审计，只用标准库；LAN-213 起，2026-12-18 在 aiom 启用；切换与退回门禁码用 `deploy/aiom/switch_login.ps1`，切换须负责人同意）。挂起清单的读写也在这里（`/api/auth/hold-*`），文件在 `config/holds/risk-holds.yaml`，`aionweb` 只对该目录可写。管理员「立即执行 AI 解读」的接口（`/api/auth/assist-run*`，LAN-237）也在这里：只读状态文件，只能启动计划任务 `AI-OM-assist` 这一个，权限在该任务自己的安全描述符上（`deploy/aiom/assist_run_acl.ps1`）
  - `src/aion/assist/`：本地模型旁路解读（简报、日志归类、配置与基线解释、故障指导）与驾驶舱问答服务
  - `src/aion/readonly.py`：标准库运行时只读命令守卫（供 `SSHClient.run()`、问答检查与静态护栏共用）
  - `src/aion/security_headers.py`：独立 HTTP 服务离线 CSP 与安全响应头常量（与 nginx 模板对齐）
  - `src/aion/quality/`：离线 7 维采集与解析质量评估器（输出 `reports/<day>/quality.json`）
  - `src/aion/intelligence/`：纯标准库历史辅助洞察（健康趋势、风险复发、端口状态变迁、配置变更域时间关联）
  - `src/aion/recovery/`：日批文件锁与阶段运行状态读取
  - `src/aion/backup/`：平台状态 AES-256-GCM 加密备份、校验、恢复与密钥轮换（LAN-277；无默认生产路径，不启用 DPAPI）
  - `src/aion/demo/`：云端演示用的脱敏数据集生成（只读源数据，输出新数据根）与演示门禁服务
  - `deploy/cloud-demo/`：云端演示的 nginx / systemd / fail2ban 模板（不含任何密钥或门禁码）
  - `deploy/aiom/`：采集 VM（aiom）的日批注册与驾驶舱 443（nginx + 门禁）模板（不含任何密钥或门禁码）
  - `scripts/`：CLI 入口、调度包装、独立工具
  - `tests/`：测试与设备输出 fixtures
- **默认部署**：单台 Windows 采集机一体运行（采集 + 文件真源 + 驾驶舱只读索引 + 驾驶舱 Web）。
  现行生产机是 aiom（Windows Server 2022 虚拟机，唯一采集机；旧机 gw 已于 2026-12-13 退役，只作 ZeroTier 断开时到 aiom 的跳板），见 `docs/ops-migrate-gw-to-vm.md`。
  不另设独立平台服务器，不以麒麟 VM 为现行方案。
  驾驶舱 Web 为离线只读工作台（Python stdlib HTTP + `frontend/dist`，无 Node / 无外网 / 无采集）。
  驾驶舱不调用外部模型，只接入非联网本地部署模型：只读 API 自己不调用模型、只读模型旁路结果文件；「问答」由另一个只绑 `127.0.0.1` 的服务处理（LAN-205 起，见 `docs/assist.md`）。
  aiom 上以开机任务常驻：对外只有 nginx 443（TLS + 个人账号登录，LAN-219；门禁码保留作退回），登录、门禁与只读 API 三个 Python 服务只绑 `127.0.0.1`。
  其它 Windows 本机手动启动只开 `127.0.0.1`，见 `docs/ops-windows-cockpit.md`。
  云端演示机只做脱敏演示（同一前端与服务，数据根换成 `build_demo_dataset.py` 的输出，同样 nginx 443 + 门禁，
  由开发机 `publish_demo.py` 发布），不是生产部署，见 `docs/ops-cloud-demo.md`。
- **数据流**：本机采集 → 本地 `raw/` + `data/` → 日报 / 登记表 → 驾驶舱只读索引。无「向平台推送 API」。
- **运行时原则**：日常定时巡检、日报、登记表由纯 Python 脚本执行（不调用模型）。模型用于开发、迭代脚本和复杂故障分析；
  日批之外有两处可调用本地部署模型，默认关闭：每天 13:00 跑一轮的独立任务「模型旁路解读」（LAN-237，管理员也可在驾驶舱手动启动同一个任务），和驾驶舱「问答」（按需）。边界见 Hard Rules「模型旁路解读」「驾驶舱问答」与 `docs/assist.md`。
- **离线与断网约束**：采集机不在办公网时不要采集。补采与异常恢复顺序以 `PROGRESS.md` 及对应日程说明为准。工作约定以本文件为准，不要再建已删除的规则目录。

## Source of Truth

代码是实现真相。文档冲突时先识别并报告，不要自行选边改代码。任务规格以 Linear 为准，不以 Notion 为准。

| 问题 | 读哪里 |
| --- | --- |
| 项目目标与阶段摘要 | `PROJECT.md` |
| 当前阶段、活跃票、生产禁区、踩坑 | `PROGRESS.md`（状态看板，短） |
| 某张已完成票的完整历史 | `CHANGELOG.md` 对应条目、PR 描述、`docs/archive/progress-*.md` |
| 目录、CLI、依赖、类型、ignore | `docs/conventions.md` |
| Profile 命令边界与成功标准 | `docs/profiles.md` |
| 日报与风险规则 | `docs/reporting.md` |
| 设备清单 | 本机 `config/device-inventory.json`（gitignore，不入库）；结构样例 `docs/device-inventory.example.json` |
| SSH 主机密钥 / legacy | `docs/ops-ssh-hostkeys.md` |
| 生产机 aiom（采集 + 驾驶舱 443） | `docs/ops-migrate-gw-to-vm.md` |
| 驾驶舱本机启动 / 云端脱敏演示 | `docs/ops-windows-cockpit.md` / `docs/ops-cloud-demo.md` |
| 模型旁路解读与驾驶舱问答（模型机、数据分级、队列、范围、结果文件） | `docs/assist.md` |
| 驾驶舱个人账号、角色、锁定、会话与审计 | `docs/accounts.md` |
| 平台状态加密备份、恢复与密钥轮换 | `docs/ops-platform-backup.md` |
| 当前活跃任务 | `PROGRESS.md` §1；票据状态以 Linear 为准 |
| Linear 票据写法、标签、优先级、PR 关联 | `docs/conventions.md`「Linear 票据与 PR」 |
| 分支、PR 标题与正文、开 PR 前自查（CI `pr-lint` 检查） | `docs/conventions.md`「开发流程」 |

不要把上述文档中的摘要扩展成新规则，也不要把命令表、进度、阈值数字复制进本文件。

## Hard Rules

- 只使用只读账号，禁止任何写操作（配置修改、save 等）；不得为测试向设备下发配置命令。
  代码侧护栏是 `tests/test_readonly_commands.py`：采集表、series 命令、探测脚本和 SSH 会话会发出的每条命令，
  只能是厂商只读动词（Huawei / H3C `display`、DPtech `show`）开头的单行，外加两条会话级分页命令。
  新增厂商、动词或分页命令，必须先有意识地改这个测试，不得为了让命令通过而放宽它。
- 设备列表必须从 `config/device-inventory.json` 读取（`paths.inventory`），禁止猜测或硬编码。该文件只在每台机器本地（gitignore），不得再提交；
  仓库只放脱敏样例 `docs/device-inventory.example.json`（RFC 5737 地址、`SITE-*` 主机名）。测试读样例，不读真实清单。
- aiom 的地址、放行网段与主机名只放 aiom 本机主机配置（`docs/ops-migrate-gw-to-vm.md`「主机配置」，LAN-184）；根目录 Markdown、`docs/**/*.md` 与 `deploy/` 不得写内网地址，`tests/fixtures/` 须经脱敏与窄范围白名单准入（LAN-278），由 `tests/test_lan184_host_config.py` 守护。
- 厂商差异通过 vendor 字段 + 解析策略处理，禁止写死单一厂商逻辑。
- 所有采集结果必须同时保存：原始输出（raw/）+ 结构化 JSON（data/）。
- 目录结构必须严格遵循 docs/conventions.md（日期优先 + 设备 id），禁止自行发明其他组织方式。
- **任务交接与文档同步**：每个改动仓库的任务在提交 PR 前，必须按下文「文档同步与写入预算」更新 `PROGRESS.md` 与 `CHANGELOG.md`（技术英文，写明票号与改动边界）。未登记不得结项。
- 不提交 raw/、data/、logs/、temp/、backups/、reports/ 下的运行时数据。
- 脚本必须模块化，可独立命令行运行，返回明确成功/失败状态。
- `资料库/`（厂商手册）只放本机、不入库（`.gitignore`，版权原因不再分发），默认不参与索引；编写采集与解析时可 `@` 打开对应手册或 `资料库/**/*.md` 链接页，优先以官方文档为准。
- 访问 paramiko 等第三方库内部属性/方法（存根未导出、Pylance 报 `reportAttributeAccessIssue`）时，必须用 `cast(Any, ...)` 或 `#
  type: ignore[attr-defined]` 并注释原因；禁止留红线，禁止全局关类型检查。细则见 `docs/conventions.md`「访问第三方库内部属性」。
- **basic profile 已冻结**（见 `docs/profiles.md`），禁止再向 basic 命令表增加告警/堆叠/环境等项。
- **禁止绕过主机密钥校验**。
- **云端演示安全红线**（原在 `PROGRESS.md` §3，2026-12-05 移入）：
  - 云端演示只发布 `build_demo_dataset.py` 的输出（泄漏扫描通过）；绝不发布仓库设备清单、`config/`、SSH 密钥或原始数据。服务仍只绑 `127.0.0.1`，由反向代理对外。
  - 云端演示始终在 LAN-156 门禁之后；不得直接暴露 `:8766` / `:8767`，不得把门禁码写进文件。
- **模型旁路解读**（LAN-188，2026-12-14 负责人同意；细则 `docs/assist.md`）：
  - 夜间日批、日报、登记表仍不调用模型。只有每天 13:00 一轮的独立任务（LAN-228，2026-12-20 负责人要求：其余时间不调用；LAN-237 起时间改为 13:00，管理员可在驾驶舱手动启动这同一个任务，不新增调用点）和驾驶舱问答服务可以调用 `config/settings.yaml` `assist` 段声明的模型机（OpenAI 兼容接口），`enabled: false` 为默认；令牌只放单独文件，不入库。
  - 模型不连设备、不执行命令、不写配置；不改风险等级、健康设备率、设备分与日报正文，这些程序从不读取模型结果。
  - 结果只写旁路文件，驾驶舱标注「AI 解读 · 仅供参考」并按纯文本显示；不外发通知，状态只在驾驶舱看。
  - 数据分级（摘要 / 日志 / 配置）：每台模型机声明可收级别，对不上就不发，默认拒绝。配置级只发给声明允许的机器，个人设备（如开发 Mac）不收生产配置；发给不收真名的机器前先化名并过泄漏扫描。
  - 模型回答须过程序检查（设备在清单内、数字与原数据一致、命令过只读白名单）才落盘；云端模型机能力保留但默认关闭。
- **驾驶舱问答**（LAN-205，2026-12-18 负责人同意；细则 `docs/assist.md`「问答」）：
  - 驾驶舱不调用外部模型，只接入非联网本地部署模型。「非联网」指模型服务只在本机或内网 / ZeroTier 上提供，回答时不访问外网；云端模型机不用于问答。
  - 只答平台、系统设计、设备运行三类问题，其余拒答；先判范围、再取平台数据，取不到就回「无数据」，不让模型凭记忆答。回答必须带出处。
  - 沿用「模型旁路解读」的数据分级、化名、泄漏扫描与回答检查；不连设备、不执行命令、不给配置命令。
  - 谁能用由负责人决定。门禁码模式：另有问答口令，只存哈希，由负责人自己设，未设口令即拒绝。个人账号模式（LAN-218）：不用口令，由管理员按账号开通，默认关闭，提问记到人。
- **未经用户明确要求不要跑 `--all` 或扩大并发**。
- **新增依赖先评估**（LAN-205）：许可证、维护情况、已知漏洞、在 `requirements.txt` 固定版本、aiom 能离线安装，五项都过才可以加，评估结果写进 PR。标准库或现有依赖够用时不加。细则 `docs/conventions.md`「依赖与兼容范围」。
- **不引入 Netmiko**；会话层保持自研 Paramiko 客户端。
- **不引入 ntc-templates**；basic / standard / deep 解析均自研。该库有一部分 Huawei VRP / H3C Comware 模板（如 `display interface brief`），
  但没有 DPtech 模板，standard 用到的电源、风扇、告警、日志缓冲等命令也没有模板；只用一部分就得维护两套解析，本机机型输出仍要自己核对。

## Tech Preferences

- 本机脚本优先 Python 3.11+；SSH 使用 **paramiko**（当前 pin `>=3.5,<4`）。
- `socket` / `paramiko.Channel` I/O 用 bytes；发送前对 `str` 显式 encode，避免 bytes/str 混用。
- 定时任务使用 Windows 任务计划程序。
- 配置与规则尽量外置，避免硬编码。

## Development Approach

- 阶段 1 采用「最小可验证单元」：先选一台设备打通完整公共框架（连接、采集、落盘、基础解析），验证通过后再扩展同厂商，最后引入新厂商。
- 禁止一上来就写全量多厂商大脚本。
- basic 冻结后：standard 先实机点名验证命令，再写 `profiles/standard.py` 与对应 parser。
- **任务交接闭环**（提交 PR 前）：(1) 相关/全量测试 100% 通过，pyright 0 errors；(2) 写清楚的 Git Commit；
  (3) 按「文档同步与写入预算」更新文档；(4) 必要时同步 Linear 票据状态；
  (5) PR 标题、正文按 `docs/conventions.md`「开发流程」写，用 `gh pr create --body-file` 带上填好的模板，CI 的 `pr-lint` 不过不能合并。

## Commands

在仓库根目录、使用仓库 `.venv`（与 CI 一致，见 `.github/workflows/ci.yml`）：

- 测试：`.venv/Scripts/python.exe -m pytest tests`（改单模块时可先跑对应测试文件）
- 类型检查：`.venv/Scripts/python.exe -m pyright src scripts tests`
- Markdown：`.venv/Scripts/python.exe scripts/lint_markdown.py`（CI 阻断；不限行长，标题和列表前后留空行）
- 只用 `.venv/Scripts/python.exe`，不用裸 `python` / `pip`（本机系统 Python 版本不是 3.11）。
- macOS / Linux 开发机的解释器是 `.venv/bin/python`；Windows 专属测试（kernel32 锁、PowerShell 包装脚本）在那里自动跳过，全量由 CI（windows-latest）覆盖。
- 独立 worktree 没有 `.venv`：用主目录的解释器，pyright 加
  `--pythonpath <主目录>/.venv/Scripts/python.exe`；不要在 worktree 里另建 venv 或链接。
- `scripts/*.ps1` 按任务计划程序的方式验证：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File ...`（5.1）。
- 文本编码规则见 `docs/conventions.md`「文本 I/O 与 Windows 编码」。

## 文档同步与写入预算

目的：让每个会话读得少、又不丢关键记忆。各工具（Claude / Grok 等）共用此规则。

- **`PROGRESS.md` 是状态看板，不是日志**，总长 ≤ 150 行。只写：活跃票、近期完成索引、生产禁区、踩坑、待办。
  - 进行中的票：§1 写 ≤ 5 行（目标、边界、下一步）。
  - 合并后：从 §1 移除，在 §2 表格加**一行**（票号、main commit、PR、一句话）。
  - 新的长期踩坑：§4 加**一行**；新的生产禁区或待决事项：§3 / §5 各一行。
  - 测试数、哈希、回放细节、评审轮次**不写进 PROGRESS.md**，写进 CHANGELOG 条目或 PR 描述。
  - 超出预算时：把 §2 最旧的行与过时内容原文移入 `docs/archive/progress-phase<N>.md`。
- **`CHANGELOG.md`**：每张票一条，放在 `[Unreleased]` 顶部，≤ 15 行（Added / Changed / Fixed 要点、边界、验证结果一行）。
  - 编辑时**只读文件开头约 80 行**找插入点，不要整文件读取。
- 默认不读：`docs/archive/`、`temp/`、`资料库/`、`CHANGELOG.md` 全文。需要某票历史时再按票号搜索。

## 多 Agent 协作

本仓库同时被多个 Agent 使用。动手前先 `git status` 与 `git worktree list`：

- 主目录有其它 Agent 的未提交改动或其它票正在进行时，在**独立 git worktree / 分支**里工作，不要切换主目录分支、不要改动别人正在改的文件。
- 文档整理类改动（`PROGRESS.md` / `CHANGELOG.md` 重排）应避开正在进行的票，在其合并后再 rebase 落地。
- PR 门禁是 CI 的 `tests`、`frontend`、`pr-lint` 与 CodeQL，没有自动审查机器人。

## Testing & QA

- 改已有行为时先看相关测试是否已覆盖。修 bug 优先补能复现问题的测试。新 parser 走现有 fixtures 模式。
- 不要改测试去迎合错误实现。不要删测试来消除失败。不要伪造设备输出。改厂商 parser 时检查对应 vendor fixture 与回归测试。
- 回归范围按模块，不另造测试框架：`src/aion/ssh/` → SSH client tests；
  `src/aion/profiles/` → profile / collection tests；`src/aion/parsers/` → 对应 vendor fixtures/tests；
  `src/aion/analysis/` → analysis / report tests；`src/aion/report/` → daily report tests；
  `src/aion/registration/` → registration tests。

## Reporting & Outputs

- 日报与登记表运行时不得调用模型，不得执行设备采集；只分析已经落盘的数据。
- 正式日报交付：`reports/YYYY-MM-DD/analysis.json` 与 `daily_inspection.html`。`daily_inspection.md` 只是调试副本。
- 登记表正式产物：`reports/YYYY-MM-DD/registration.xlsx`。
- 风险等级、健康设备率与设备分以 `docs/reporting.md` 为准。不得擅自改变 P0–P3 语义。不得恢复 `active_count > 0 → P1`。
  计划内 shutdown、空光模块、接入半双工等过滤保持现有定义。建议须带主机名与管理地址。

## Session Start

默认以本文件为准，**不要每个会话都读齐全部领域文档和 22 台 inventory**。

按任务再读：

| 任务 | 再读 |
| --- | --- |
| **审计 / 架构设计 / 后续规划**（可不改代码） | `PROGRESS.md` + 话题相关 `docs/*.md`；遵守下文 `Planning & Audit` 章节 |
| 判断当前阶段 / 下一步 | `PROGRESS.md` |
| 改 parser / profile / 命令边界 | `docs/profiles.md`、`docs/conventions.md`、对应 fixtures |
| 改日报 / 风险 / 登记表 | `docs/reporting.md`、`docs/conventions.md` |
| 改 SSH / 主机密钥 / 算法 | `docs/conventions.md`、`docs/ops-ssh-hostkeys.md` |
| 新增或修改设备 | 本机 `config/device-inventory.json`（结构变了同步改 `.example.json`）、`docs/conventions.md` |
| 改架构或阶段目标 | `PROJECT.md`、`PROGRESS.md` |

## Planning & Audit

讨论方案、审计、架构、排期、路线图时，即使不改代码，也须遵守：

1. **先读再答**：`PROGRESS.md` + 本话题对应领域文档
   （`profiles` / `reporting` / `conventions` / `ops-ssh-hostkeys` / `PROJECT.md`）。
   未读不得假设命令表、阈值、进度。
2. **只出方案**：代码是实现真相；文档冲突先报告，不自行选边改代码或编造未实现能力。
3. **规划禁令**：上文 Hard Rules 同样约束建议本身（不建议在日批 / 日报 / 登记表里调用模型、不建议越出「模型旁路解读」「驾驶舱问答」边界、未经要求的 `--all` / 批量真机 / 扩大并发、未经评估的新依赖）。
4. **领域对齐**：采集/parser/profile → `docs/profiles.md`；日报/登记/风险 → `docs/reporting.md`；目录/CLI/ignore → `docs/conventions.md`。
5. **可落地性**：规划代码变更时，说明 fixtures/回归测试范围（见本文件 `Testing & QA`）；涉及 SSH/采集时再对齐相关规范。
6. **不复制事实源**：不要把 docs 摘要扩写成新规则；细节留在 `docs/`。
