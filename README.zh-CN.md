# Yexun 夜巡

[![CI](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml/badge.svg)](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)
![Vendors](https://img.shields.io/badge/vendors-Huawei%20%7C%20H3C%20%7C%20DPtech-2ea44f)
![Read-only](https://img.shields.io/badge/device%20access-read--only-orange)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

面向小规模多厂商园区网的只读、离线网络巡检：
夜间 SSH 采集、确定性风险分析、每日简报与本地驾驶舱。

[English](README.md) · 简体中文

---

夜巡在没人值守的时候巡检网络。每天夜里，它用只读账号登录每一台交换机、防火墙、负载均衡和无线控制器，
原样保存设备回显，解析、评估风险，在早上上班前备好日报和登记表。团队可以在本地驾驶舱里查看设备、风险、
历史和配置备份。

它是为一张真实网络做的工具，不是框架，也不是商业产品。作者是这张网络的网络工程师，从 2026 年秋天起每天在用。

> 项目最初叫 **AI-OM-Platform**，驾驶舱重做后改名夜巡。Python 包名仍是 `aion`，较早的文档和变更记录里用的是旧名。

## 截图

公开演示站上的驾驶舱（脱敏数据：主机名、站点、地址均已替换）。

![驾驶舱总览](docs/images/cockpit-overview.png)

| 风险台账 | 设备群 |
| --- | --- |
| ![风险台账](docs/images/cockpit-risks.png) | ![设备群](docs/images/cockpit-fleet.png) |
| **单设备档案** | **汇报模式（`/wall`）** |
| ![单设备档案](docs/images/cockpit-device.png) | ![汇报模式](docs/images/cockpit-wall.png) |

## 现在在哪里运行

| | |
| --- | --- |
| 网络 | 一家公共事业单位信息中心的园区 / 城域网 |
| 设备 | 22 台，3 个厂商（华为、华三、迪普） |
| 生产机 | 一台 Windows Server 2022 虚拟机，采集、文件、索引和驾驶舱都在这一台上 |
| 调度 | Windows 任务计划程序 4 个任务，自 2026 年 9 月下旬起每晚运行 |
| 驾驶舱访问 | 仅办公网，nginx（TLS）+ 门禁码 |
| 公开演示 | 另一台云主机用同一套驾驶舱读取脱敏数据，同样有门禁码 |

有采集和解析测试覆盖的型号：华为 S12700E、S5720 / S5735 系列、USG9560、AC6005；华三 S10506、S9810、
S5130S、S5120 EI / SI、SecPath M9006；迪普 LSW6600、ADX3000。

## 能做什么

- **只读采集。** 基于 Paramiko 的自研 SSH 客户端，公钥登录、严格校验主机密钥，只发 `display` / `show`。
  CI 中的 [`tests/test_readonly_commands.py`](tests/test_readonly_commands.py) 会检查代码可能发出的每一条命令，
  出现其它动词就让构建失败。
- **保留原始回显。** 设备回显存 `raw/`，解析结果存 `data/`，运行配置存 `backups/`，按日期和设备 id 落盘。
  之后所有结果都从这些文件算出来。
- **解析三家厂商。** 每个厂商、每组命令的解析器都是自己写的。厂商以插件形式注册（`supports` / `commands` /
  `parse`），采集流程里不按厂商分支。
- **确定性风险评级。** 纯 Python 规则把告警、电源、风扇、温度、端口抖动、OSPF 状态、CPU / 内存、NTP、
  备份缺失转成 P0–P3 风险，并过滤计划内 shutdown、空光模块等噪声。解析失败会标成「待确认」，不会当作正常。
  规则见 [`docs/reporting.md`](docs/reporting.md)。
- **跨日对比。** 新增、连续 N 天未恢复、今日消失的风险；CPU / 内存变化；和上一份非空备份比较配置，
  去掉时间戳和密文重编码等噪声。
- **生成早报。** `analysis.json`、可打印的 A4 HTML 日报「拂晓简报」，以及 Excel 巡检登记表。
- **本地驾驶舱。** React + TypeScript 单页应用，构建成静态文件，由 Python 标准库 HTTP 服务提供；
  只响应 `GET`，只绑 `127.0.0.1`。数据来自可随时丢弃重建的 SQLite 索引。页面有总览、设备群、风险台账、
  历史时间线、采集作业、配置备份（月历 + 受控下载）、系统架构、单设备档案，以及 1920×1080 汇报模式（`/wall`）。
  字体和图表都打包在本地，不从外网加载任何东西。
- **脱敏演示数据。** [`scripts/build_demo_dataset.py`](scripts/build_demo_dataset.py) 替换主机名、站点、
  地址、MAC、序列号和账号，再逐字节扫描输出，发现残留就拒绝发布。

运行时不调用任何大模型。采集、解析、评分和报告都是纯 Python，同样的文件总是得到同样的报告。

## 架构

```mermaid
flowchart LR
    DEV["网络设备<br/>华为 / 华三 / 迪普"] -->|"只读 SSH<br/>公钥 + 严格主机密钥"| COL["采集<br/>profile: basic、standard"]
    COL --> RAW["raw/ 与 backups/<br/>设备原样回显"]
    COL --> DATA["data/YYYY-MM-DD/<br/>结构化 JSON"]
    DATA --> ANA["分析<br/>P0-P3 风险、趋势、备份比对"]
    ANA --> REP["reports/YYYY-MM-DD/<br/>analysis.json、HTML 日报、xlsx"]
    DATA --> IDX["cockpit.sqlite<br/>可重建的只读索引"]
    REP --> IDX
    IDX --> API["Python 标准库 HTTP<br/>127.0.0.1，仅 GET"]
    API --> UI["驾驶舱单页应用<br/>React + TypeScript"]
    DATA -.->|"脱敏 + 泄漏扫描"| DEMO["云端演示<br/>nginx 443 + 门禁码"]
```

生产机上的夜间日批：

| 时间 | 任务 | 产物 |
| --- | --- | --- |
| 02:30 | `basic` 采集：身份、版本、CPU / 内存、接口、配置备份 | `raw/`、`backups/`、`data/` |
| 03:30 | `standard` 采集：堆叠 / 主备、电源、风扇、温度、活跃告警、日志采样、时钟 / NTP | `data/` |
| 04:00 | 分析与日报 | `reports/<日期>/analysis.json`、`daily_inspection.html` |
| 04:15 | 登记表、重建驾驶舱索引 | `registration.xlsx`、`cockpit.sqlite` |

跨进程文件锁保证各任务不重叠。

## 设计取舍

- **只读，由代码保证。** 不下发配置，不 `save`，不自动修复。夜巡只报告和建议，由人决定。
- **文件是真源。** SQLite 索引只是缓存，删掉不丢任何东西。
- **依赖很少。** 运行时只需要 `paramiko`、`PyYAML`、`jinja2`、`openpyxl`。不用 Netmiko，不用 ntc-templates
  （没有迪普模板，这里用到的好几条命令也没有），不用 pandas。生产机不装 Node.js，也不需要访问外网。
- **不跳过主机密钥校验。** 需要旧 SSH 算法的老设备按设备单独开启，不改全局。

## 快速开始（开发）

没有网络设备也能跑测试、类型检查和前端构建。

环境：Python 3.11+。只有改 `frontend/` 时才需要 Node.js 20+。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest pyright
.venv/bin/python -m pytest tests
.venv/bin/python -m pyright src scripts tests
```

Windows 上用 `.venv\Scripts\python.exe`（与 [CI](.github/workflows/ci.yml) 一致）。少数 Windows 专属测试
（文件锁、PowerShell 包装脚本）在 macOS / Linux 上会跳过。

前端：

```bash
cd frontend
npm ci
npm run build    # 类型检查后构建到 frontend/dist/
npm run dev      # 在 127.0.0.1 本地预览
```

命令行入口（都有 `--help`）：`scripts/collect.py`、`scripts/generate_daily_report.py`、
`scripts/generate_registration.py`、`scripts/rebuild_cockpit_index.py`、`scripts/serve_cockpit_api.py`、
`scripts/build_demo_dataset.py`。

对真实设备采集需要设备清单、只读账号和 SSH 密钥，见 [`docs/conventions.md`](docs/conventions.md) 与
[`docs/ops-ssh-hostkeys.md`](docs/ops-ssh-hostkeys.md)。

## 目录结构

```text
src/aion/
  ssh/           只读 SSH 会话层（Paramiko）
  vendors/       厂商插件注册表
  profiles/      采集 profile 与命令表
  parsers/       华为 / 华三 / 迪普解析器
  analysis/      风险引擎、跨日趋势、备份连续性
  report/        日报渲染（Jinja2）
  registration/  Excel 登记表
  cockpit/       SQLite 索引、Read Model、HTTP 服务
  recovery/      文件锁、阶段状态
  demo/          演示数据脱敏、泄漏扫描、门禁
frontend/        驾驶舱源码（React + TypeScript + Vite）与构建产物 dist/
scripts/         命令行入口与任务计划包装脚本
deploy/          nginx / systemd / fail2ban / Windows 部署模板（不含密钥）
docs/            规范、profile、风险规则、运维手册
tests/           865 个 pytest 用例；fixtures 来自真实设备回显
```

## 怎么做出来的

一名网络工程师写需求、审每一处改动、在真实网络上验证。大部分代码由 AI 编程 Agent（Claude Code、Grok 等）
编写，按 [`AGENTS.md`](AGENTS.md) 的规则工作：只允许只读命令、不猜设备数据、每个 PR 之前测试和类型检查全绿、
每张票同步状态看板和变更记录。自 2026 年 8 月以来约 320 次提交、168 个 PR，完整历史见
[`CHANGELOG.md`](CHANGELOG.md)。

测试 fixtures 是真实设备回显，其中的公网 IP 已替换为文档保留地址（RFC 5737）；开发时参考的厂商手册不放在仓库里。

## 局限

- 只支持三家厂商，只有上面列出的型号测试过。
- 部署以 Windows 为主（任务计划程序、PowerShell 包装脚本）。代码本身能在 macOS / Linux 上运行，但没有
  Linux 下的调度方案。
- 每晚巡检一次，不是实时监控，不能替代 Zabbix 或网管系统。
- 没有拓扑视图。规划中的 `deep` profile（路由表、BGP、NAT 会话、光功率）还没实现。
- 驾驶舱和日报只有中文。
- 规则和阈值是按这一张网络调的，换一张网络需要自己的设备清单，很可能还要调参数。

## 路线图

- **Phase 6（当前）：** 硬化与交付：生产机迁移、程序与数据根分离、离线许可校验、日批容错、SSH 健壮性。
- **Phase 7（规划）：** 用厂商手册建本地知识库，用离线私有模型辅助分析疑难故障。夜间日批仍然不用模型。

## 文档

| 文档 | 内容 |
| --- | --- |
| [`PROJECT.md`](PROJECT.md) | 目标、架构、阶段 |
| [`PROGRESS.md`](PROGRESS.md) | 当前状态看板 |
| [`CHANGELOG.md`](CHANGELOG.md) | 按票记录的变更历史 |
| [`docs/profiles.md`](docs/profiles.md) | 各采集 profile 的命令与成功标准 |
| [`docs/reporting.md`](docs/reporting.md) | 风险规则、计分、趋势、备份比对 |
| [`docs/conventions.md`](docs/conventions.md) | 目录、CLI、编码规范 |
| [`docs/ops-cloud-demo.md`](docs/ops-cloud-demo.md) | 脱敏演示的构建与门禁 |
| [`AGENTS.md`](AGENTS.md) | 在本仓库工作的编程 Agent 须遵守的规则 |

## 许可证

[MIT](LICENSE)。`frontend/src/assets/fonts/` 里打包的字体（Noto Serif SC 子集，以及由 IBM Plex Mono 子集改名的
Yexun Mono）采用 SIL Open Font License 1.1，见同目录下的许可文件。
