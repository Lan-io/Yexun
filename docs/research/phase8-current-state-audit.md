# Yexun Phase 8 项目现状接管与技术审计报告

- **审计基线**：GitHub `Lan-io/Yexun` `main` 分支 `b0c9b1d`（2026-12-26，PR #301）
- **任务真源**：Linear 项目 `P-LAN-1`（`Yexun`，团队 `Lan-io`）
- **审计日期**：2026-12-27
- **研究边界**：严格只读离线审计；未连接现场网络设备、未运行 SSH 采集、未修改生产配置或 Windows 任务计划、未触发生产日批、未修改生产数据库或 Git 历史、未在 Linear 创建或关闭任何票据

---

## 1. GitHub `main` 真实状态与近期架构演进

### 1.1 仓库基线与代码规模

截至 `b0c9b1d`，主分支工作区干净，CI 全绿（`tests`、`frontend`、`pr-lint`、`CodeQL` 通过）。项目最新正式版本标签为 `v0.6.0`（2026-12-13 Phase 6 收口），Phase 7 尚未打 `v0.7.0` 标签，所有 Phase 7 改动当前位于 `CHANGELOG.md` 的 `[Unreleased]` 区块。

实测代码与资产规模如下：

| 维度 | 统计范围 | 数量 | 说明 |
| --- | --- | --- | --- |
| 后端业务源码 | `src/aion/**/*.py` | 119 个模块 | 纯 Python 标准库 + 少量核心依赖（`paramiko`、`PyYAML`、`Jinja2`、`openpyxl`） |
| 自动化测试 | `tests/test_*.py` | 92 个测试文件 | 含只读护栏、导入边界、隐私门禁、安全回归、全栈 Playwright 浏览器测试 |
| CLI 与运维脚本 | `scripts/*` | 38 个文件 | 含 Python 入口、Windows PowerShell 5.1 日批包装与锁/超时工具 |
| 新版驾驶舱前端 | `frontend/src/next/**/*.{ts,tsx,css}` | 97 个 TS/TSX + 13 个 CSS | React + TypeScript + Vite，构建产物 `frontend/dist` 随仓库提交 |
| 生产部署模板 | `deploy/aiom/*` | 10 个文件 | Windows Server 2022 任务注册、服务账号权限、nginx TLS 与登录模式切换 |
| 云端演示模板 | `deploy/cloud-demo/*` | 9 个文件 | systemd 单元、nginx 门禁配置、fail2ban 与证书续期健康检查 |
| 厂商测试样本 | `tests/fixtures/*` | 17 个目录（含 10 个 standard、6 个 basic） | 覆盖 Huawei、H3C、DPtech（缺 H3C `basic` 样本） |

### 1.2 近期关键合并 PR 对架构的影响（PR #290–#301）

近期已合入 `main` 的改动完成了两项重大结构演进：**全量端口采集**与**新版深色驾驶舱全面切换**。

| PR / 提交 | Linear 票 | 核心改动与架构影响 |
| --- | --- | --- |
| PR #296 (`a32a1ec`) | `LAN-242` | 取消 `interfaces.json` 的 50 行截断限制，保留全部端口行（`interfaces_sample`）并新增 `physical_total` / `physical_up`；`src/aion/demo/sanitize.py` 同步新增 `_without_port_description()` 剥离端口描述列 |
| PR #295 (`e6ef619`) | `LAN-251` | 新版深色驾驶舱正式切换至 `/deck` 主路由，旧路由重定向保留兼容性 |
| PR #297 (`4cc437e`) | `LAN-266` | 彻底删除旧版驾驶舱 `/old` 与电视墙 `/wall` 代码、路由和样式，消除双前端维护成本 |
| PR #265 (`c326e65`) | `LAN-254` | 生产 AI 旁路解读提示词与解析升级（`briefing-v2` / `logs-v3` / `fault-guide-v2`） |
| PR #298 (`2c2a3a0`) / PR #299 (`ded7d67`) | `LAN-263` / `LAN-267` | 3D 架构页按需懒加载与软件渲染回退静态图；前端/后端细节修补 |
| PR #300 (`eb62a14`) | `LAN-268` | 修复新版驾驶舱与 `frontend/dist` 一致性细节（注：合入晚于最近一次 `aiom` 部署记录 `ded7d67`） |
| PR #301 (`b0c9b1d`) | `LAN-269` | 公开仓库 README、架构 SVG、模板与隐私卫生清理（仅作用于 HEAD，未改写 Git 历史） |

---

## 2. 目录结构、模块职责与核心调用链

### 2.1 后端模块职责边界

| 模块路径 | 职责 | 关键文件 |
| --- | --- | --- |
| `src/aion/ssh/` | 自研 Paramiko 交互式 SSH 会话层（两步公钥、TOFU 主机密钥、分页处理、空闲超时与重同步） | `client.py` |
| `src/aion/vendors/` | 厂商插件注册表，提供 `supports` / `commands` / `parse` 统一查找入口 | `plugin.py`、`huawei.py`、`h3c.py`、`dptech.py` |
| `src/aion/profiles/` | 采集 Profile 命令表与机型能力/不支持注册表（`basic` 已冻结） | `basic.py`、`standard.py`、`capabilities.py` |
| `src/aion/parsers/` | 三厂商 `basic` / `standard` 纯文本解析器与公共端口/时间辅助模块 | `_common.py`、`_ports.py`、`*_basic.py`、`*_standard.py` |
| `src/aion/collect.py` | 采集执行编排器（连接设备、执行命令、落盘 `raw/` 与 `data/`、原子写 `meta_*.json` 与 `summary_*.json`） | `collect.py`、`cli_reject.py` |
| `src/aion/analysis/` | 离线数据分析引擎（读盘、风险引擎 P0–P3、单日趋势、备份连续性、配置差异与基线检查） | `load_day.py`、`risk_engine.py`、`day_trends.py`、`backup_continuity.py`、`config_diff.py`、`config_baseline.py` |
| `src/aion/report/` | 拂晓简报 HTML（正式交付）与 Markdown（调试副本）渲染 | `renderer.py` |
| `src/aion/registration/` | 巡检登记表 `registration.xlsx` 生成 | `builder.py` |
| `src/aion/cockpit/` | 只读索引 SQLite 构建/查询、驾驶舱 Read Model、多夜风险状态、挂起清单、备份视图与 HTTP API | `index.py`、`read_model.py`、`deck.py`、`risk_nights.py`、`pipeline.py`、`holds.py`、`backups.py`、`baseline.py`、`turns.py`、`api.py` |
| `src/aion/auth/` | 驾驶舱个人账号系统（本地 + RADIUS、TOTP、会话、锁定、审计、挂起写入及管理员手动触发 `AI-OM-assist`） | `store.py`、`service.py`、`api.py`、`assist_run.py`、`radius.py`、`totp.py` |
| `src/aion/assist/` | 本地模型旁路解读队列（`summary`/`log`/`config` 分级、化名、泄漏扫描、程序事实校验）与驾驶舱问答服务 | `settings.py`、`run.py`、`queue.py`、`check.py`、`qa/service.py`、`qa/router.py` |
| `src/aion/demo/` | 云端脱敏数据集构建、虚构配置生成、泄漏扫描、门禁服务与一键发布 | `sanitize.py`、`publish.py`、`gate.py`、`configs.py`、`sample.py` |
| `src/aion/recovery/` | Windows `CreateFileW` 独占文件锁与日批四阶段完成度状态机 | `lock.py`、`state.py` |
| `src/aion/cleanup.py` | 按保留天数清理 `raw/`、`data/`、`backups/`、`logs/`、`reports/` | `cleanup.py` |

### 2.2 核心业务调用链

```mermaid
flowchart LR
    subgraph Nightly["夜间顺序日批 (AI-OM-nightly 02:30, aiomsvc)"]
        N0["scripts/run_nightly.ps1<br/>(nightly.lock)"] --> N1["run_basic_all.ps1<br/>collect.py --profile basic --all"]
        N1 --> N2["run_standard_all.ps1<br/>collect.py --profile standard --all"]
        N2 --> N3["run_report_daily.ps1<br/>generate_daily_report.py"]
        N3 --> N4["run_registration_daily.ps1<br/>generate_registration.py + rebuild_cockpit_index.py"]
    end

    subgraph Storage["本地文件真源 + 派生索引"]
        Raw["raw/YYYY-MM-DD/<id>/*.txt"]
        Data["data/YYYY-MM-DD/<id>/*.json<br/>summary_*.json"]
        Backups["backups/YYYY-MM-DD/<id>.cfg"]
        Reports["reports/YYYY-MM-DD/<br/>analysis.json / daily_inspection.html / registration.xlsx"]
        SQLite["data/cockpit.sqlite"]
    end

    N1 --> Raw
    N1 --> Data
    N2 --> Raw
    N2 --> Data
    N2 --> Backups
    N3 --> Reports
    N4 --> Reports
    N4 --> SQLite

    subgraph Web["驾驶舱 443 服务栈 (aionweb, 只绑 127.0.0.1)"]
        Nginx["nginx :443 TLS<br/>auth_request"] --> Auth["serve_auth.py :8770<br/>(auth.db, config/holds/)"]
        Nginx --> Cockpit["serve_cockpit_api.py :8766<br/>(只读 API + frontend/dist)"]
        Nginx --> QA["serve_qa.py :8769<br/>(驾驶舱问答)"]
    end

    SQLite --> Cockpit
    Data --> Cockpit
    Reports --> Cockpit
    Backups --> Cockpit

    subgraph Assist["独立模型任务 (AI-OM-assist 13:00 或管理员触发)"]
        AR["scripts/run_assist.ps1<br/>run_assist.py (assist/run.lock)"] --> AR_Out["reports/YYYY-MM-DD/assist/*.json<br/>assist/status.json"]
    end

    Reports --> AR
    AR_Out --> Cockpit
```

### 2.3 Vendor Plugin、Profile 与 Parser 依赖关系

`LAN-152`（及落地票 `LAN-153`、`LAN-154`）确立了清晰的解耦边界，并由 `tests/test_import_boundaries.py` 在 CI 中持续守护：

1. **单向依赖规则**：`collect.py` 查询 `vendors/` 插件表；插件委托 `profiles/` 获取命令计划（含 `profiles/capabilities.py` 的 `SeriesProfile` 与 `ConfirmedUnsupported`），采集完成后将 `commands` 与原始输出传入 `parsers/`。
2. **解析层隔离**：`src/aion/parsers/` **严格禁止导入** `aion.profiles`、`aion.vendors`、`aion.collect`、`aion.ssh`，保证解析器可离线纯函数调用和回放测试。
3. **只读命令护栏**：`tests/test_readonly_commands.py` 静态校验所有 `profiles/`、`capabilities.py`、`probe_*.py` 及 `ssh/client.py` 中允许下发的命令，只允许 Huawei/H3C `display`、DPtech `show` 单行只读命令及两条会话分页命令。

---

## 3. 测试体系、CI 与发布机制审计

### 3.1 CI 流水线现状（`.github/workflows/ci.yml`）

| Job | 运行环境 | 检查内容 | 现状评估 |
| --- | --- | --- | --- |
| `tests` | `windows-latest` + Python 3.11 | `pytest tests` + `pyright src scripts tests` + `lint_markdown.py` | 覆盖 Windows 独占锁与 PowerShell 5.1 包装脚本；为必过门禁 |
| `frontend` | `ubuntu-latest` + Node 22 | `npm ci` + `tsc --noEmit` + `vitest` + `npm run build` + `git diff --exit-code frontend/dist` | 强约束提交代码与 `frontend/dist` 完全同步 |
| `browsers` | `ubuntu-latest` + Playwright | `tests/test_lan260_browsers.py`（Chromium / Firefox / WebKit / Edge，经真实 nginx + auth 栈） | 覆盖 12 页渲染、WCAG AA 对比度、溢出检测与 3D 回退；但按 `PROGRESS.md` §5 仍未设为 GitHub 必选分支保护检查，且最高视口仅测到 `1920x1080` |
| `pr-lint` | `ubuntu-latest` | `scripts/check_pr.py` | 强制 PR 标题、关联 Linear 票号与模板完整 |
| `CodeQL` | GitHub Action | Python + JS/TS 静态安全扫描 | 持续绿色 |

### 3.2 厂商 Fixtures 覆盖矩阵

统计 `tests/fixtures/` 发现存在明显的结构性覆盖不均：

| 厂商 | `basic` 样本目录 | `standard` 样本目录 | 覆盖缺口 |
| --- | --- | --- | --- |
| Huawei | `huawei_ac6005`、`huawei_s12700e`、`huawei_s5720`（仅 `display_version.txt`）、`huawei_usg9560` | `huawei_ac6005_standard`、`huawei_s12700e_standard`、`huawei_s5720_standard`、`huawei_usg9560_standard` | `huawei_s5720` 缺少完整 `basic` 样本；无高端口数/异常截断样本 |
| H3C | **无任何目录（0 个）** | `h3c_s10506_standard`、`h3c_s5120ei_standard`、`h3c_s5120si_standard`、`h3c_s5130s_standard`、`h3c_s9810_standard` | **`h3c_basic.py` 完全依赖单元测试内联字符串，无真实多型号 `basic` 脱敏固件样本** |
| DPtech | `dptech_adx3000`、`dptech_lsw6600` | `dptech_adx3000_standard`、`dptech_lsw6600_standard` | `dptech_standard` 告警能力空白，缺少异常/退格符残余边界样本 |

### 3.3 发布与部署机制

- **生产机 `aiom`（Windows Server 2022）**：手工 `git pull` 同步 `main`（含 `frontend/dist`），按需执行 `deploy/aiom/setup_aion_web.ps1`、`register_aiom_tasks.ps1`、`switch_login.ps1`。详见 `docs/ops-migrate-gw-to-vm.md`。
- **云端演示机（Ubuntu 24.04）**：由开发机执行 `scripts/publish_demo.py [--with-app]`，自动在 `aiom` 构建脱敏数据集、拉回本地二次泄漏复检、原子切换云端软链并做健康自检，失败自动回滚（详见 `docs/ops-cloud-demo.md`）。

---

## 4. Linear `P-LAN-1` 现状与重点票据核查

### 4.1 项目里程碑与未完成票据全景

Linear 项目 `P-LAN-1` 当前包含 8 个里程碑：Phase 0–6 全部 100% 完成；**Phase 7「配置分析、故障指导与本地模型辅助」完成率 97%**。

经检索整个 `P-LAN-1` 项目及 `Lan-io` 团队全部非完成态票据，**目前仅存 3 张未关闭票据**：

| 票号 | 状态 | 优先级 | 关系 | 标题与现状 |
| --- | --- | --- | --- | --- |
| `LAN-252` | In Progress | Medium | `LAN-240` 子票 | 新驾驶舱上线 aiom 与云端演示，观察一夜（**缺少 2026-12-26 夜间验收证据，不能关闭**） |
| `LAN-240` | In Review | High | 父票（26 子票：24 Done / 1 Canceled `LAN-249` / 1 In Progress `LAN-252`） | 驾驶舱重做父票（等待 `LAN-252` 验收完成后收口） |
| `LAN-198` | Backlog | Low | 独立票 | Windows 算力机到位后接生产：配置级解读改用专用模型机（硬件门控） |

### 4.2 重点指定票据逐项核查

#### 1. `LAN-252`（新驾驶舱上线及生产观察）——关键验收证据审计

**结论：尚未满足结项条件，明确建议暂不关闭 `LAN-252`、`LAN-240`，也不应打 `v0.7.0` 标签。**

事实时间线（全部来自 Linear 票据评论与项目更新记录）：

1. **2026-12-25 15:07 UTC+8**（`LAN-252` 最新评论）：记录 `aiom` 升级至 `ded7d67`（含 PR #265 `LAN-254` 与 PR #299 `LAN-267`），明确注明保持 `In Progress`，等待 **2026-12-26 02:30 夜间日批**以及 **`LAN-242` 全量端口采集首次实跑**。
2. **2026-12-26 11:22 UTC+8**（项目更新 `72a0aa76`）：在 2026-12-26 夜间日批理论上已结束近 7 小时后，该更新仍将「确认 2026-12-26 02:30 夜间日批」列为下一步待办，**未附任何实际执行结果**。
3. **后续合入未同步部署**：`ded7d67` 之后 `main` 又合入了 PR #300（`eb62a14`，`LAN-268` 前端/构建一致性修补）与 PR #301（`b0c9b1d`，`LAN-269` README 与隐私清理），Linear 中没有两笔提交部署至 `aiom` 或云端演示站的记录（云端演示站最后记录批次为 `20261225-132832`，源自 `4cc437e`）。

**关闭 `LAN-252` 必须补齐的 6 项缺失证据**：

| 序号 | 缺失证据项 | 具体核验指标（需由负责人在 `aiom` 采集并记入 `LAN-252`） |
| --- | --- | --- |
| 1 | 2026-12-26（或最新完整夜）夜间日批全绿日志 | `logs/nightly-<day>.log` 四阶段退出码为 `0`，`basic` / `standard` 计数 `22/22` 且驾驶舱「今晚流水线」为 `4/4` |
| 2 | `LAN-242` 全量端口首次实机落地验证 | 多端口核心/汇聚设备（如 S12700E、S10506）的 `data/<day>/<id>/interfaces.json` 满足 `len(interfaces_sample) == total > 50` 且 `physical_total`/`physical_up` 非空，驾驶舱前面板完整渲染无截断提示 |
| 3 | `AI-OM-assist`（13:00）新版提示词跑通证据 | 2026-12-25 在 v1 下曾有 5 条卡在重试队列；需确认 `briefing-v2`/`logs-v3`/`fault-guide-v2` 在 `assist/status.json` 中落盘 `done` 且无残留失败队列 |
| 4 | `eb62a14`（`LAN-268`）与 `b0c9b1d`（`LAN-269`）同步记录 | 确认 `aiom` 与云端演示站已更新到最新 `main`（或明确说明为何暂不升级云端） |
| 5 | 切换后全页面真实账号验收与回退就绪确认 | 管理员与只读账号在真实浏览器登录后逐页核查无 4xx/5xx，确认回退基线提交 `21080ee` 可用 |
| 6 | 2026-12-24 评论遗留决策项收口 | nginx gzip 压缩开关（针对 578 KB `three.js`）、Safari/Windows 实机观感、日报与驾驶舱「恢复/未确认」口径对齐及 standard 超时口径是否转入 Phase 8 票 |

#### 2. `LAN-240`（驾驶舱重做父票）

26 张子票中 24 张已完成、1 张取消（`LAN-249`）、仅剩 `LAN-252` 进行中。代码侧已彻底删除 `/old` 与 `/wall`，新版 `/deck` 成为唯一入口。待 `LAN-252` 验收关闭后，即可同步结项 `LAN-240` 并完成 Phase 7 收尾。

#### 3. `LAN-269`（公开仓库隐私清理）

状态 `Done`（PR #301，`b0c9b1d`）。已核实根目录 Markdown、`docs/**/*.md`、`deploy/`、`src/`、`scripts/`、`frontend/src/` 无真实内网 IP、用户名或内部主机名（仅 `docs/designs/mockups/` 保留有意虚构的示例数据）。但审计发现两项超出 `LAN-269` 范围的残余暴露点：

- `tests/fixtures/` 中仍有 17 个文件包含 220 处 RFC 1918 私网地址、5 个文件包含 12 处 MAC 地址及 2 处日志登录名形态（`tests/test_lan184_host_config.py` 第 3 行曾主动排除 `tests/fixtures/`）。
- GitHub 公开仓库的 **历史提交记录**（早于 `LAN-184` 与 `LAN-269` 的 commit）仍公开可读；本阶段按规定不改写历史，已在可靠性评审中列出治理选项供负责人决策。

#### 4. `LAN-152`（解析器和 Profile 架构研究）

状态 `Done`。已通过 `LAN-153`（架构边界与 `tests/test_import_boundaries.py`）、`LAN-154`（`collect.py` 向 `plugin.parse` 传递 `commands` 计划）和 `LAN-157`（`profiles/capabilities.py` 中 3 条 H3C `ConfirmedUnsupported` 规则）落地了基础框架。这为 Phase 8 方向 A（解析质量与可观测性）奠定了零破坏扩展的底座，但 `LAN-152` ADR 中提到的**离线重放元数据字段（如 `section` / `rejected`）和统一解析质量评分**尚未实施。

#### 5. `LAN-198`（专用 Windows 算力机与生产配置级 AI 解读）

状态 `Backlog`（Low）。代码层隔离已经完备：`src/aion/assist/settings.py` 第 184–192 行硬拒绝 `personal: true` 主机接收 `DataLevel.CONFIG`（除非 `eval_only: true` 仅用于 sample/demo 评测），`cloud: true` 主机仅限化名 `DataLevel.SUMMARY`。当前阻塞在硬件未到位；Phase 8 运维智能方向必须严格延续该数据分级隔离，绝不将生产 `.cfg` 发送至开发机或云端模型。

#### 6. `LAN-242`（全量端口采集）

状态 `Done`（PR #296，`a32a1ec`）。`src/aion/parsers/_ports.py` 与三厂商 `*_basic.py` 已输出全量 `interfaces_sample` 和 `physical_total`/`physical_up` 统计；`src/aion/demo/sanitize.py` 第 409–426 行已按列格式剥离端口描述防止客户/电路名称泄漏。缺口在于尚未有 2026-12-26 生产夜间实跑验证数据（挂在 `LAN-252`），且全量端口历史趋势/抖动分析尚未利用这份新数据（归入 Phase 8 方向 C）。

### 4.3 文档与代码不一致清单（已核实）

按「代码是实现真相、文档冲突先识别报告」原则，发现以下 3 处文档漂移：

1. `PROGRESS.md` 第 17 行仍写 `aiom (4cc437e)`，与 `LAN-252` 2026-12-25 评论记录的实际部署提交 `ded7d67` 不一致。
2. `PROGRESS.md` 第 29 行 `LAN-269` 条目在 PR #301 合入后仍保留占位符 `this PR | —`。
3. `docs/ops-cloud-demo.md` 第 227 行仍引用旧版前端已删除路径 `frontend/src/styles/responsive.css`（新版样式已迁移至 `frontend/src/next/styles/*.css`）。

---

## 5. 技术债务清单与「不应重构」的稳定边界

### 5.1 已证实的技术债务（按严重度分级）

| 优先级 | 债务项 | 实证代码路径 | 核心影响 |
| --- | --- | --- | --- |
| P0 | `LAN-252` 缺少 2026-12-26 生产验收闭环 | Linear `LAN-252`、项目更新 `72a0aa76` | Phase 7 无法可靠结项，新版驾驶舱与 `LAN-242` 生产行为未闭环 |
| P0 | SQLite 损坏恢复只重建当日导致历史丢失 | `src/aion/cockpit/index.py` L379–386、L694–716 | 若 `cockpit.sqlite` 损坏，04:15 日常 `rebuild_index(day=today)` 会静默丢失全部历史天索引 |
| P0 | WAL→DELETE 切换吞错导致 `aionweb` 只读降级 | `src/aion/cockpit/index.py` L723–736 | 04:15 重建遇并发读锁时静默留在 WAL 模式，无写权限的 `aionweb` 无法建 `-shm` 被迫回退慢速 JSON 读取 |
| P0 | `setup_aion_web.ps1` 升级无 `nginx -t` 预检与回滚，且无 `gzip` | `deploy/aiom/setup_aion_web.ps1` L18、L65、L144；`deploy/aiom/nginx-aion-aiom-accounts.conf` | 升级配置失误会直接打断 443 服务；578 KB `three.js` 等资源明文未压缩传输 |
| P0 | 平台自身关键状态无自动化备份与恢复方案 | `src/aion/cleanup.py`、`deploy/aiom/` | `auth.db`、`gate.json`、私有 CA、`config/`、`known_hosts`、历史 `data/`/`reports/` 缺乏脱机备份机制 |
| P1 | `basic` profile 解析可观测性近乎为零 | `src/aion/analysis/load_day.py` L990；`src/aion/parsers/*_basic.py`；`src/aion/collect.py` L539–542 | 命令成功但正则失效时静默产出 `None` / `0`，无 `parse_warnings`，`identity` 回退库存掩盖解析失败 |
| P1 | `standard` 部分解析失败被 `count > 0` 掩盖 & 死采集 | `src/aion/analysis/load_day.py` L600、L970–984；`src/aion/profiles/standard.py` L15、L20、L73、L126、L159 | 传感器/日志部分漏解析零告警；`device` 与 Huawei `environment` 每晚采集却零解析 |
| P1 | `collect.py` 落盘丢弃 `rejected` / `section` / `truncated` / 耗时元数据 | `src/aion/collect.py` L137、L649、L707、L904–917 | 事后无法区分命令拒绝 vs SSH 超时、采集失败 vs 解析异常 |
| P1 | 日报 `day_trends.py` 与驾驶舱 `deck.py` 的「已恢复」语义分裂（B6） | `src/aion/analysis/day_trends.py` L388–395；`src/aion/cockpit/deck.py` L562–569 | 采集失败或未评估时，日报仍将昨日风险标为「今日消失」，驾驶舱在读侧二次修正 |
| P1 | 断批场景下 `load_day.py` 与 `cockpit/index.py` 口径不一致 | `src/aion/analysis/load_day.py` L857；`src/aion/cockpit/index.py` L441、L507 | `load_day` 回退读 `meta_*.json`，`cockpit/index` 只读 `summary_*.json` |
| P1 | `tests/fixtures/` 存在 RFC 1918 / MAC / 账号残余且缺 H3C `basic` 样本 | `tests/fixtures/`；`tests/test_lan184_host_config.py` L3 | 公开仓库隐私治理不彻底；H3C 基础解析缺真实样本回归 |
| P2 | 历史趋势受限于单日对比与磁盘直读，无端口/复发/同类对比能力 | `src/aion/analysis/day_trends.py`；`src/aion/cockpit/deck.py` L718–771 | 缺采一天即重置连续天数；单设备趋势每次请求直读约 150 个 JSON 文件；`LAN-242` 全量端口未形成历史能力 |
| P2 | `cleanup.py` 不清理过期 SQLite 索引行、`assist/` 与孤儿 `.tmp` | `src/aion/cleanup.py` L24–46 | 长期运行后 `cockpit.sqlite` 保留已清理日期的幽灵行 |
| P3 | 新版驾驶舱无 `>1640px` 宽屏上限与 4K 适配，跨页跳转与键盘操作不完整 | `frontend/src/next/styles/{base,overview,device,risks,history}.css`；`pages/device/Problems.tsx`；`pages/History.tsx` | 4K 屏幕卡片横向拉扁、矩阵格畸变；设备页风险无法直跳详情/挂起；每 5 分钟全量无条件轮询 |

### 5.2 明确不应再重构的稳定子系统

项目已历时七个阶段验证，以下模块设计清晰、护栏完备，**Phase 8 严禁推倒重来**：

1. **SSH 会话层（`src/aion/ssh/client.py`）**：已深度适配 Huawei HUAWEI-1.5 两步公钥、遗留 KEX 单连接策略、增量 UTF-8 解码、TOFU 主机密钥与超时重同步，且 `AGENTS.md` 明确不引入 Netmiko。
2. **只读护栏与冻结的 `basic` 命令表（`src/aion/profiles/basic.py`、`tests/test_readonly_commands.py`、`tests/test_import_boundaries.py`）**：安全边界与厂商解耦架构正确，只需在元数据与诊断层增量增强。
3. **风险引擎 P0–P3 核心语义（`src/aion/analysis/risk_engine.py`）**：业务口径已稳定对齐 `docs/reporting.md`，Phase 8 新增质量模型与运维智能**不得修改既有 P0–P3 判定与健康设备率**。
4. **个人账号与零依赖认证体系（`src/aion/auth/`）**：纯标准库实现的 PBKDF2/TOTP/RADIUS、防并行爆破计数、最小权限 ACL 与审计模型设计扎实，仅需小幅补强 SQLite 并发与导出审计精度。
5. **AI 旁路数据分级与程序校验门禁（`src/aion/assist/{settings,run,check,pseudonym}.py`）**：默认拒绝、化名、泄漏扫描和事实校验链路严密，继续作为 Phase 8 唯一 AI 安全边界。
6. **新版深色驾驶舱视觉体系与 3D 架构页（`DESIGN.md`、`frontend/src/next/`、`pages/arch/scene.ts`）**：视觉语言统一，3D 场景已做到懒加载、资源完整 `dispose()` 与软件渲染回退，Phase 8 仅做演进式体验与效率增强，严禁再次视觉重做。
