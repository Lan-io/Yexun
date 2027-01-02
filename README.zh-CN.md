# Yexun 夜巡

[![CI](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml/badge.svg)](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)
![Vendors](https://img.shields.io/badge/vendors-Huawei%20%7C%20H3C%20%7C%20DPtech-2ea44f)
![Read-only](https://img.shields.io/badge/device%20access-read--only-orange)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

面向多厂商园区网络的只读离线巡检系统：夜间 SSH 采集、确定性风险分析、每日巡检报告与本地 Web 驾驶舱。

[English](README.md) · 简体中文

![夜巡驾驶舱总览](docs/images/cockpit-overview.webp)

## 概述

夜巡每晚通过只读 SSH 采集设备状态，完整留存设备原始回显，经厂商专用解析器结构化后，按确定性规则评估风险，
并输出可打印的每日巡检报告、Excel 设备登记表和只读 Web 驾驶舱。采集、风险评估与报告不调用任何大模型，相同的输入文件始终生成相同的报告。Phase 7 另有一个可选的任务（默认关闭，每天 13:00 跑一轮，管理员也可在驾驶舱手动执行），请求内网自建模型给出只读解读，单独显示在驾驶舱，从不回写风险或报告。

系统自 2026 年 9 月起在生产环境中每晚运行。

| 项目 | 说明 |
| --- | --- |
| 覆盖范围 | 某公共事业单位信息中心的园区网与城域网，共 22 台设备、3 个厂商 |
| 部署主机 | 单台 Windows Server 2022 虚拟机，承载采集、文件存储、索引与驾驶舱，无需访问外网 |
| 调度 | Windows 任务计划程序，每晚一个顺序日批入口按顺序跑四个阶段 |
| 访问方式 | 仅限办公网，经 nginx（TLS）与个人账号登录 |
| 公开演示 | 独立云主机以脱敏数据运行同一套驾驶舱，同样受门禁码保护 |

> 项目原名 **AI-OM-Platform**。Python 包名仍为 `aion`，较早的文档与变更记录沿用旧名。

## 功能特性

- **只读采集。** 基于 Paramiko 自研 SSH 客户端，采用公钥认证并严格校验主机密钥，只允许发送 `display` / `show`
  命令；同时由 CI 静态守卫 [`tests/test_readonly_commands.py`](tests/test_readonly_commands.py) 与
  `SSHClient.run()` 内置的 fail-closed 运行时守卫 [`src/aion/readonly.py`](src/aion/readonly.py)
  （拦截非只读动词、`?` 及控制字符）双重强制。
- **原始证据留存。** 设备回显原样存入 `raw/`，解析结果存入 `data/`，运行配置存入 `backups/`，均按日期与设备 ID
  组织。所有下游结果都由这些文件计算得出。
- **厂商插件化。** 各厂商在插件注册表中登记 `supports`、`commands`、`parse`，采集流程不含厂商分支。
  解析器按厂商、按命令自研实现。
- **确定性风险引擎与恢复语义。** 规则将告警、电源、风扇、温度、端口抖动、OSPF 状态、CPU 与内存、NTP 及备份缺失
  映射为 P0–P3 风险，并过滤计划内 shutdown、空光模块槽位等噪声。解析失败或采集缺失统一标记为「待确认 / 未确认」
  （`not_collected` / `not_evaluated`），不计入正常，也不误判为已恢复。规则详见
  [`docs/reporting.md`](docs/reporting.md)。
- **质量可观测性与历史辅助洞察。** 采集阶段输出元数据归因与受控 `SectionDiag` 解析诊断旁路
  （[`docs/parse-diagnostics.md`](docs/parse-diagnostics.md)），日报阶段生成离线 7 维 `quality.json`
  （[`docs/quality-assessment.md`](docs/quality-assessment.md)）。SQLite v4 派生索引在不改动 P0–P3 风险等级的前提下提供
  30/90 天健康趋势、风险复发/抖动、全量端口变迁与华为单端口错包增长追踪
  （[`docs/intelligence-ports.md`](docs/intelligence-ports.md)），以及配置变更域与 3 日风险时间关联
  （[`docs/intelligence-trends.md`](docs/intelligence-trends.md)，带明确非因果声明）。
- **平台状态加密备份。** [`scripts/backup_platform_state.py`](scripts/backup_platform_state.py) 提供
  AES-256-GCM 加密归档（scrypt v2、SQLite 热备、离线密钥轮换与不依赖 DPAPI 的跨机恢复），详见
  [`docs/ops-platform-backup.md`](docs/ops-platform-backup.md)。
- **跨日对比。** 识别新增、持续（含持续天数）与已恢复的风险；对比 CPU 与内存变化；将配置与上一份非空备份比对，
  忽略时间戳与密文重新加密带来的差异。
- **每日交付物。** `analysis.json`、可打印的 A4 HTML 日报「拂晓简报」，以及 Excel 设备登记表。
- **只读驾驶舱。** 默认深色的 React + TypeScript 单页应用，构建为静态文件，由 Python 标准库 HTTP 服务提供；
  服务仅绑定 `127.0.0.1`，输出离线 CSP 与安全响应头，支持弱 `ETag` / `304` 与历史日智能轮询，通过请求合并与排队支持多人并发访问
  （`304` 绕过排队），仅响应 `GET`。数据来自由文件存储重建的 SQLite v4 索引。页面包括总览（含基于全量端口采集的交互式机箱面板）、
  设备（含历史辅助洞察与排查闭环跳转）、风险（含单条风险 30 夜历史与解析提示）、历史（支持键盘导航的趋势图）、
  采集（含 7 维质量与新鲜度面板）、备份（30 夜一眼看完，仅管理员可下载）、问答、架构（立体 3D 视图，无显卡或不支持 WebGL 2 时自动降级为静态图），
  管理员另有挂起和账号（含审计）。界面适配笔记本、4K / 超宽屏（最高 5120px）与手机（矩阵触控控件 `>= 44px`）。
  可选的本地模型旁路解读（`briefing-v4` 优先排序、跳过已挂起风险并提示未确认项数量、日志归类、配置差异与基线解释、
  故障指导卡片、实时队列进度及管理员手动执行）独立展示并标注「仅供参考」。访问使用个人账号（角色、可选的 TOTP 双因素与默认关闭的 RADIUS 登录），
  门禁码保留用于公开演示与退回，并在 POST 处理器上强制同站 CSRF 校验。字体与图表代码均随包分发，不从外网加载任何资源。
- **脱敏演示数据。** [`scripts/build_demo_dataset.py`](scripts/build_demo_dataset.py) 替换主机名、站点、地址、
  MAC 地址、序列号与账号，随后扫描全部输出文件，发现残留标识即拒绝发布。

## 系统架构

![夜巡系统架构](docs/images/architecture.zh-CN.svg)

文件存储是唯一真源。分析结果、报告与驾驶舱索引均由其派生，任一历史日期都可在不连接设备的情况下重新生成。

| 步骤 | 任务 | 产物 |
| --- | --- | --- |
| 1（02:30） | `basic` 采集：设备标识、版本、CPU / 内存、接口、配置备份 | `raw/`、`backups/`、`data/` |
| 2 | `standard` 采集：堆叠 / 主备、电源、风扇、温度、活跃告警、日志采样、时钟 / NTP | `data/` |
| 3 | 分析与日报 | `reports/<日期>/analysis.json`、`daily_inspection.html` |
| 4 | 设备登记表、重建驾驶舱索引 | `registration.xlsx`、`cockpit.sqlite` |

一个入口脚本按顺序跑这四步，前一步结束才开始下一步；跨进程文件锁保证同一时间只有一个任务运行。

## 设计原则

- **只读由设计保证。** 不下发配置，不执行 `save`，不做自动修复。系统只负责报告与建议，决策由运维人员作出。
- **文件为唯一真源。** SQLite 索引是派生缓存，删除后不丢失任何数据。
- **最小运行时依赖。** 仅依赖 `paramiko`、`PyYAML`、`Jinja2`、`openpyxl` 与 `cryptography`（平台状态加密备份）。不使用 Netmiko、ntc-templates 与 pandas；
  ntc-templates 没有迪普模板，也未覆盖本项目用到的多条命令。生产主机无需安装 Node.js，也无需访问外网。
- **严格校验主机密钥。** 需要旧版 SSH 算法的老设备按设备单独启用，不修改全局设置，也从不跳过主机密钥校验。

## 支持的平台

| 厂商 | 型号 | 设备角色 |
| --- | --- | --- |
| 华为 | S12700E、S5720 / S5735 系列、USG9560、AC6005 | 交换机、防火墙、无线控制器 |
| 华三 | S10506、S9810、S5130S、S5120 EI / SI、SecPath M9006 | 交换机、防火墙 |
| 迪普 | LSW6600、ADX3000 | 交换机、应用交付 |

上表所列型号均在生产环境每晚实际巡检，其中绝大多数系列配有基于真实设备回显的解析回归测试。同厂商其他型号可能可用，但未经验证。

## 快速开始

测试、类型检查与前端构建均无需连接网络设备。

### 环境要求

- Python 3.11 及以上
- Node.js 22.18 及以上，仅在修改 `frontend/` 时需要（前端测试直接导入 TypeScript）

### 安装与测试

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest pyright pymarkdownlnt
.venv/bin/python -m pytest tests
.venv/bin/python -m pyright src scripts tests
.venv/bin/python scripts/lint_markdown.py
```

测试集目前包含 2,272 个通过的 pytest 用例（Windows CI 共收集 2,293 项），覆盖只读命令守卫（静态 + 运行时）、
模块导入边界、三厂商解析器、风险引擎、日报、7 维质量评估、历史辅助洞察、加密备份、驾驶舱 API / ETag、鉴权 / 问答以及
fixtures 与演示脱敏门禁，另有 312 个前端单元测试、POSIX SQLite FIFO 检查（`posix-fifo`）、nginx 双登录模式 `web-stack`
全栈测试，以及四浏览器 Playwright E2E 测试（`browsers`）。Windows 上使用 `.venv\Scripts\python.exe`，与
[CI](.github/workflows/ci.yml) 一致。Windows 专属测试（文件锁、PowerShell 包装脚本）在 macOS 与 Linux 上自动跳过。

### 前端

```bash
cd frontend
npm ci
npm test         # 单元测试（node --test）
npm run build    # 类型检查后构建到 frontend/dist/
npm run dev      # 在 127.0.0.1 启动开发服务器
```

### 命令行工具

| 命令 | 用途 |
| --- | --- |
| `scripts/collect.py` | 按 profile 采集设备清单中的设备 |
| `scripts/generate_daily_report.py` | 生成指定日期的 `analysis.json` 与 HTML 日报 |
| `scripts/generate_registration.py` | 生成指定日期的 Excel 设备登记表 |
| `scripts/rebuild_cockpit_index.py` | 由文件存储重建驾驶舱 SQLite 索引 |
| `scripts/serve_cockpit_api.py` | 在 `127.0.0.1` 提供驾驶舱与只读 API |
| `scripts/backup_platform_state.py` | 平台状态 AES-256-GCM 加密备份、校验、恢复与密钥轮换 |
| `scripts/build_demo_dataset.py` | 生成公开演示用的脱敏数据集 |
| `scripts/build_sample_dataset.py` | 用测试 fixtures 生成示例数据根，无需设备 |

所有命令均支持 `--help`。

### 配置

将 `config/settings.example.yaml` 复制为 `config/settings.yaml`（已加入 gitignore），其中包括 SSH 超时、数据路径、
保留期限、风险阈值及报告署名。对真实设备采集还需要设备清单、只读账号与 SSH 密钥：把
[`docs/device-inventory.example.json`](docs/device-inventory.example.json) 复制为 `config/device-inventory.json`
（已加入 gitignore）后填入自己的设备，参见
[`docs/conventions.md`](docs/conventions.md) 与 [`docs/ops-ssh-hostkeys.md`](docs/ops-ssh-hostkeys.md)。

### 无设备体验驾驶舱

新 clone 的仓库里没有采集数据。`scripts/build_sample_dataset.py` 用 [`tests/fixtures/`](tests/fixtures/) 中采集到的设备输出
生成一个小的示例数据根：把这些输出回放给真实的采集流程，再照常生成日报、登记表和驾驶舱索引。不需要网络设备、SSH 密钥或
Node.js（构建好的前端已随仓库提交）。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/build_sample_dataset.py --out sample-data
AION_DATA_ROOT=sample-data .venv/bin/python scripts/serve_cockpit_api.py
```

然后打开 <http://127.0.0.1:8766/>。Windows PowerShell 下用
`$env:AION_DATA_ROOT = "sample-data"; .venv\Scripts\python.exe scripts\serve_cockpit_api.py` 启动。
请用 `AION_DATA_ROOT` 而不是 `--root`，后者会到数据根里去找前端文件。

示例包含 5 台设备（华为 3 台、迪普 2 台），覆盖最近 7 天。主机名与地址为示例值，配置备份为占位文本；每天回放的是同一份输出，
所以趋势是平的。没有对应 fixture 的命令显示为采集失败，而不是正常。`tests/fixtures/` 中已包含合成的 H3C basic fixtures，
但示例生成脚本目前仍只回放上述 5 台华为与迪普设备。驾驶舱会把这份数据标为 `SAMPLE`。

## 界面截图

图里是 22 台设备的虚构数据，带几处故障，各种状态都看得到。主机名与地址为示例值。
新 clone 用[示例数据根](#无设备体验驾驶舱)跑出来是同样的页面，只有 5 台设备。

| 风险 | 设备 |
| --- | --- |
| ![一条风险和它在设备上的位置](docs/images/cockpit-risks.webp) | ![设备页](docs/images/cockpit-device.webp) |

| 一夜的采集 | 架构 |
| --- | --- |
| ![一夜的采集会话](docs/images/cockpit-collection.webp) | ![立体架构图](docs/images/cockpit-architecture.webp) |

## 目录结构

```text
src/aion/
  readonly.py    标准库运行时只读命令守卫
  security_headers.py  与 nginx 对齐的离线 CSP 与安全响应头
  ssh/           只读 SSH 会话层（Paramiko）
  vendors/       厂商插件注册表
  profiles/      采集 profile 与命令表
  parsers/       华为 / 华三 / 迪普解析器与 SectionDiag 诊断
  analysis/      风险引擎、评估语义、跨日趋势、备份连续性
  quality/       离线 7 维采集与解析质量评估器
  intelligence/  健康趋势、风险复发、端口变迁与配置变更关联
  report/        日报渲染（Jinja2）
  registration/  Excel 设备登记表
  cockpit/       SQLite v4 索引、Read Model、ETag / 请求合并 HTTP 服务
  auth/          驾驶舱个人账号：密码、TOTP、RADIUS、会话、审计
  assist/        本地模型旁路解读与问答（检查、队列、路由）
  recovery/      文件锁、阶段状态
  backup/        平台状态 AES-256-GCM 加密备份、校验、恢复与密钥轮换
  demo/          演示数据脱敏、泄漏扫描、门禁
frontend/        驾驶舱源码（React + TypeScript + Vite）与构建产物 dist/
scripts/         命令行工具与任务计划包装脚本
deploy/          nginx / systemd / fail2ban / Windows 部署模板（不含密钥）
docs/            规范、profile、风险规则、运维手册
tests/           pytest 测试集；fixtures 来自真实设备回显
```

## 开发方式

需求定义、代码评审与生产验证由一名网络工程师负责。大部分代码由 AI 编程 Agent（Claude Code、Grok 等）编写，
遵循 [`AGENTS.md`](AGENTS.md) 的约束：仅允许只读命令，不得编造设备数据，每个 PR 提交前测试与类型检查必须全部通过，
每张票同步更新状态看板与变更记录。完整变更历史见 [`CHANGELOG.md`](CHANGELOG.md)。

测试 fixtures 基于真实设备回显脱敏，并受 [`tests/test_lan184_host_config.py`](tests/test_lan184_host_config.py)
永久隐私门禁守护：内网与公网 IPv4 已替换为 RFC 5737 文档保留地址，MAC 替换为本地管理单播地址，序列号 / ESN 替换为合成占位符，
真实账号、SSH 密钥名、物理楼层主机名与运营商标签均已替换为通用占位符（仅对合成测试令牌保留窄范围白名单）。开发过程中参考的厂商手册不随仓库分发。

## 局限性

- 仅支持三个厂商，且只验证过上表所列型号。
- 部署方案面向 Windows（任务计划程序、PowerShell 包装脚本）。代码可在 macOS 与 Linux 上运行，但未提供 Linux 调度方案。
- 每晚巡检一次，不是实时监控系统，不能替代 Zabbix 或网管系统。
- 暂无拓扑视图。规划中的 `deep` profile（路由表、BGP、NAT 会话、光功率）尚未实现。
- 驾驶舱与报告仅提供中文界面。
- 规则与阈值针对单一网络调校，其他环境需要自行维护设备清单，并可能需要调整阈值。

## 路线图

- **Phase 6（已完成，2026 年 12 月）：硬化与交付。** 生产主机迁移、程序根与数据根分离、离线许可校验、日批容错、SSH 健壮性。
- **Phase 7（核心已完成，2026 年 12 月）：配置分析、故障指导与本地模型辅助。** 备份日之间的配置差异与确定性基线检查；可选的旁路解读任务（默认关闭，每天 13:00 一轮，管理员可手动执行）按数据分级、化名后把数据发给内网 OpenAI 兼容模型，回答经程序检查后在驾驶舱以「仅供参考」显示（`briefing-v4` 与故障指导卡片）；另有「问答」页、个人账号登录与新版深色驾驶舱。只接入非联网本地部署模型，夜间日批、风险等级与报告保持不调用模型。仅余 `LAN-198`（专用 Windows 算力机）挂起待硬件到位。
- **Phase 8（已完成，2027 年 1 月）：数据可观测性、运维历史智能与生产稳态深化。** SQLite v3→v4 可靠性加固、跨进程写锁与复合索引；Web 升级预检回滚与 gzip；平台状态 AES-256-GCM 加密备份；`tests/fixtures/` 全量隐私清理与永久门禁；风险恢复 `resolved` / `unconfirmed` 语义统一；采集元数据归因、6 解析器 `SectionDiag` 与 7 维 `quality.json`；确定性健康趋势、风险复发、全量端口变迁与华为单端口错包追踪（142 个采集日生产只读回放验收通过），以及配置变更域 3 日风险时间关联；超宽屏与移动端交互、排查闭环、弱 ETag / `304` 智能轮询、运行时 fail-closed 只读 SSH 守卫、独立服务离线 CSP 头与门禁 CSRF 防护。

## 文档

| 文档 | 内容 |
| --- | --- |
| [`PROJECT.md`](PROJECT.md) | 目标、架构、阶段 |
| [`PROGRESS.md`](PROGRESS.md) | 当前状态看板 |
| [`CHANGELOG.md`](CHANGELOG.md) | 按票记录的变更历史 |
| [`docs/profiles.md`](docs/profiles.md) | 各采集 profile 的命令与成功标准 |
| [`docs/reporting.md`](docs/reporting.md) | 风险规则、计分、趋势、备份比对 |
| [`docs/conventions.md`](docs/conventions.md) | 目录结构、CLI、编码规范 |
| [`docs/assist.md`](docs/assist.md) | Phase 7 模型旁路解读与问答：模型机、数据分级、队列、显示 |
| [`docs/accounts.md`](docs/accounts.md) | 驾驶舱个人账号：角色、锁定、TOTP、RADIUS、审计 |
| [`DESIGN.md`](DESIGN.md) | 驾驶舱视觉设计规范与布局约定 |
| [`docs/cockpit-guide.md`](docs/cockpit-guide.md) | 驾驶舱页面使用与导航说明 |
| [`docs/ops-platform-backup.md`](docs/ops-platform-backup.md) | 平台状态加密备份、校验、密钥轮换与跨机恢复 |
| [`docs/parse-diagnostics.md`](docs/parse-diagnostics.md) | `SectionDiag` 解析分节诊断协议与上游归因 |
| [`docs/quality-assessment.md`](docs/quality-assessment.md) | 7 维质量评估器与 SQLite v3→v4 迁移 |
| [`docs/intelligence-trends.md`](docs/intelligence-trends.md) | 健康趋势、风险复发与配置变更 3 日时间关联 |
| [`docs/intelligence-ports.md`](docs/intelligence-ports.md) | 全量端口历史、状态变迁、抖动与错包增长追踪 |
| [`docs/ops-m83-observation.md`](docs/ops-m83-observation.md) | Phase 8 M8.3 生产 24 小时稳定性观察记录 |
| [`docs/ops-lan284-production-replay-2027-01-02.md`](docs/ops-lan284-production-replay-2027-01-02.md) | `LAN-284` 142 个采集日生产只读回放验收报告 |
| [`docs/ops-cloud-demo.md`](docs/ops-cloud-demo.md) | 脱敏演示的构建、发布与门禁 |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | 开发环境、基本规则、PR 流程（英文） |
| [`SECURITY.md`](SECURITY.md) | 漏洞报告方式；只读与 SSH 安全设计（英文） |
| [`AGENTS.md`](AGENTS.md) | 在本仓库工作的编程 Agent 须遵守的规则 |

## 许可证

本项目以 [MIT 许可证](LICENSE) 发布。`frontend/src/` 下随附的第三方资源如下：

- **字体**（`frontend/src/assets/fonts/`）：由 IBM Plex Mono 子集更名而来的 Yexun Mono、Noto Sans SC
  （按 `unicode-range` 切片打包，含界面高频子集 `NotoSansSC-Interface.woff2`）、Host Grotesk 与
  Hedvig Letters Serif，均采用 SIL Open Font License 1.1，许可文件位于同一目录。
- **3D 架构图引擎**（`Three.js` 0.187.0）：采用 MIT 许可证，见
  [`frontend/src/next/assets/LICENSE-three.txt`](frontend/src/next/assets/LICENSE-three.txt)。
