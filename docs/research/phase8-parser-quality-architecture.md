# Phase 8 方向 A 研究：Parser Quality & Data Observability 架构设计

- **研究定位**：Phase 8 核心技术方向（P1 优先级架构基石）
- **核心目标**：让 Yexun 不仅知道「SSH 采集是否成功」，更能够确定性地回答「采集到的数据是否完整、被正确解析、覆盖了哪些字段、哪些字段未识别、哪些能力因机型不支持而无法评估」
- **硬约束**：不改变既有 P0–P3 风险判定规则；不额外执行设备命令；不修改已冻结的 `basic` 命令表；不在每日生成日报时调用 AI；不引入 `ntc-templates` 等外部解析框架；严格遵守 `tests/test_import_boundaries.py` 与 `tests/test_readonly_commands.py`

---

## 1. 当前实现状态

当前系统已在 `standard` profile 和 H3C 告警解析中形成了局部可观测性雏形，但尚未形成跨 profile、跨厂商的统一质量模型：

1. **命令采集元数据（`src/aion/collect.py`）**：
   - `CommandResult`（L131–138）记录了 `name`、`command`、`ok`、`error`、`raw_file`、`bytes`、`rejected`。
   - 采集完成后写入 `data/<day>/<id>/meta_<profile>.json` 与 `data/<day>/summary_<profile>.json`。
2. **机型能力注册表（`src/aion/profiles/capabilities.py`）**：
   - 已有 `SeriesProfile`（1 条：Huawei USG9560 `V500R001C60SPC500` 温度命令覆写）与 `ConfirmedUnsupported`（3 条：H3C S5120 `2202P06`/`1513P62` 与 S5130S `6113` 的 `alarm` 命令不支持，`LAN-157`）。
   - `collect.py`（L638–647）在命令被 CLI 拒绝时写入 `meta.unsupported` 列表，避免对已确认不支持的命令重复误报。
3. **局部解析告警（`src/aion/analysis/load_day.py` 与 `src/aion/parsers/h3c_standard.py`）**：
   - `load_day.py` 的 `SECTION_LABELS`（L198–206）定义了 7 个标准分节（`power`、`fans`、`temperature`、`alarms`、`traps`、`logs`、`ntp`），并输出 `parse_warnings`（如 `environment_unparsed`、`command_failed`、`log_timestamps_unparsed`）。
   - `h3c_standard.py` 率先实现了 `_AlarmCandidate` 六态分类（`blank`/`reject`/`empty`/`rows`/`foreign`/`unparsed`）→ `alarm_outcome`（`rows`/`empty`/`unevaluated`）及 `foreign_commands` 记录。
   - `src/aion/cockpit/risk_nights.py`（L67–77）已能消费 `parse_warnings` 将「未评估」与「正常无风险」区分开。

---

## 2. 存在的问题及代码证据

对照 7 项核心质量维度检查 `main`（`b0c9b1d`）源码，已证实以下 5 类系统性盲区：

### 2.1 `basic` profile 解析可观测性近乎为零

- **零 `meta_basic` 告警检查**：`src/aion/analysis/load_day.py` L990 仅对 `meta_std`（`meta_standard.json`）调用 `_command_failure_warnings()`，从未检查 `meta_basic.json` 的命令失败。
- **静默 `None` 与 `0` 吞没解析失败**：`huawei_basic.py`、`h3c_basic.py`、`dptech_basic.py` 均不输出 `inputs` 映射和解析诊断字段。若 `display cpu-usage`、`display memory-usage`、`display interface brief` 或 `display version` 命令返回成功且非空，但厂商版本输出格式变化导致正则全部未命中，系统仅写出 `cpu_percent: null`、`memory_percent: null` 或 `interfaces.total: 0`，产出 **0 条 `parse_warnings`**，设备状态甚至可能保持 `ok`。
- **身份字段库存回退抹除解析真相**：`src/aion/collect.py` L539–542 在解析不到 `hostname` 或 `model` 时直接用 `device-inventory.json` 静默回填到 `identity.json`，下游无法分辨该字段是来自设备真实输出还是清单回填。
- **CLI 拒绝判断逻辑分叉**：`h3c_basic.py` L41–54 与 `dptech_basic.py` L41–54 各自复制了一套 `_looks_like_cli_error`，与公共模块 `src/aion/cli_reject.py` 的关键字集合不一致；`huawei_basic.py` 则完全缺失该检查。

### 2.2 输出完整性（Output Integrity）缺乏交叉校验与静默丢行

- **声明总数未与解析行数核对**：`src/aion/parsers/dptech_basic.py` L360、L380 直接忽略 DPtech 输出中的 `The number of ports: N` 摘要行，未能与实际解析出的端口数 `total` 交叉比对；若发生中途截断或行格式漂移，系统毫不知情。
- **静默跳过退格残余行**：`dptech_basic.py` L387、L462 遇到含 `\x08`（分页退格残余）的行直接丢弃，既不清理也不计入警告。
- **未识别行静默归类为 `other` / `generic`**：
  - `huawei_basic.py` L267 将表头之后的所有非空行无差别纳入 `data_lines`，尾注、分页残留或新状态列会静默落入 `interfaces.other`，而 `other > 0` 从不触发任何提示。
  - `huawei_standard.py` L578–601（`_active_alarm_lines`）将无法匹配结构化正则的告警文本归入 `generic` 桶，缺乏未识别占比度量。
  - `h3c_basic.py` L226、L335 在旧表布局匹配到首个槽位后即 `break`，多槽位设备可能漏采后续槽位数据。

### 2.3 `standard` profile 存在「非零即掩盖」与分节覆盖缺口

- **全有或全无的 `count == 0` 陷阱**：`load_day.py` L970–984 的 `environment_unparsed` 仅在解析出 `0` 条传感器/电源/风扇记录时触发。若某型号有 20 个温度传感器，但 19 个因类型名不在 `h3c_standard.py` L142 的 `hotspot|inflow|outflow` 集合、或状态不在 `huawei_standard.py` L116 的 `Normal|Abnormal|Minor|Major|Fatal` 集合、或值如 `dptech_standard.py` L64 为 `NA` 而被跳过，只要命中 1 条（`count == 1`），剩余 95% 丢失完全静默。
- **日志时间戳部分解析失败无告警**：`load_day.py` L600 的 `log_timestamps_unparsed` 仅在 100% 日志行时间戳均未识别（`time_filter == "none"` 且 `log_count > 0`）时触发；`parsers/_common.py` L173（`filter_recent_lines`）中的局部漏解析完全不可见。
- **NTP 与堆叠/时钟无未解析诊断**：`huawei_standard.py` L645 与 `dptech_standard.py` L464 对非空 NTP 文本既不匹配 `unsynchron` 也不匹配 `\bsynchron` 时静默输出 `ntp_synchronized: null`；`stack.json` 与 `clock.device_time` 不在 `SECTION_LABELS` 中，命令失败或格式变化完全无提示。
- **三厂商告警可观测性不对等**：仅 H3C 有 `alarm_outcome` + `foreign_commands`；DPtech 硬编码 `active_count = 0` 且 `inputs.alarms = []`，未通过能力表声明「设备不支持该命令」。

### 2.4 采集元数据落盘信息丢失

- **`CommandResult.rejected` 落盘丢弃**：`src/aion/collect.py` L844 计算了 `rejected`（区分设备 CLI 拒绝命令 vs SSH 传输/超时失败），但 `_build_meta()`（L904–917）只写出 `ok`/`error`/`bytes`/`raw_file`，导致离线分析阶段只能靠字符串猜 `error`。
- **缺失关键完整性字段**：`meta_*.json` 未记录命令所属 `section`、是否命中 `[collect truncated]` 截断、实际原始行数及单命令耗时 `duration_ms`。
- **解析异常与 SSH 失败混为一谈**：`collect.py` L649 `_parse_outputs()` 抛出的异常被 L707 的宽泛 `except Exception` 捕获，与 SSH 连接失败共同写入 `meta.success = False`，离线统计无法区分「网络/SSH 故障」与「解析器 Bug」。

### 2.5 存在「每晚采集但零解析」的死采集命令

经 `rg` 全库核实 `src/aion/profiles/standard.py` 与 `src/aion/parsers/`：

1. `name="device"`（`display device` / `show device`，`standard.py` L15、L73、L126、L159）在全部 4 套标准命令表中每晚执行，但 **0 个解析器读取 `outputs["device"]`**。
2. Huawei `name="environment"`（`display environment`，`standard.py` L20）每晚执行，但 `huawei_standard.py` 仅读取 `temperature` 与 `health`，从未读取 `environment`。
3. 相反方向，`h3c_standard.py` L638 读取 `outputs["trapbuffer"]`，而 `_H3C_STANDARD` 命令表并未采集 `trapbuffer`。

---

## 3. 根本原因分析

1. **缺少一等公民的「观测契约」**：早期演进以「先出日报、遇问题补一条 `parse_warnings`」为主，`parse_warnings` 是面向人工阅读的非结构化中文提示列表（甚至 `risk_nights.py` L76 需要靠前缀字符串 `text.startswith(label)` 反推分节名），而非机器可聚合的结构化质量事实。
2. **「解析结果」与「解析过程元数据」耦合**：解析器只返回业务 JSON，不返回「输入了多少候选行、识别了多少行、跳过了多少未知行/未知枚举、哪些字段来自回退」，导致一旦落盘，解析过程上下文即永久丢失。
3. **能力缺失与解析失败没有统一语义状态机**：除了 H3C 告警的 3 条 `ConfirmedUnsupported` 规则外，缺少跨厂商/跨命令的五态分类标准，致使「设备不支持」「命令超时」「输出截断」「正则失配」全部坍缩为 `null` 或 `0`。
4. **统计维度缺失**：当前没有任何按 `(vendor, model, software_version)` 聚合的质量报表或历史基线，新增机型或升级设备软件版本后，解析退化只能靠人工肉眼翻看日报或原始输出发现。

---

## 4. 统一质量评价模型设计（7 项指标 + 5 态语义）

### 4.1 统一五态语义分类（杜绝混淆）

每个「设备 × 命令」与「设备 × 业务分节/字段」必须落入以下 5 个互斥状态之一，**任何未识别字段绝不得自动归为 `ok`**：

| 状态码 | 含义 | 是否计入命令失败 | 是否计入解析失败 | 典型判据 |
| --- | --- | --- | --- | --- |
| `ok` | 采集成功、输出完整且字段已正确解析（或明确返回无数据态如 `empty`） | 否 | 否 | `cmd.ok=True` 且完整性通过且解析产出完整 |
| `device_unsupported` | 已知或经 CLI 拒绝判定的设备/版本不支持 | 否 | 否（计入能力覆盖分母） | 命中 `capabilities.py` `ConfirmedUnsupported`，或 `rejected=True`（区分 `confirmed` 与 `unconfirmed_rejected`） |
| `command_failed` | SSH 连接/超时/通道异常导致未获得有效命令输出 | **是** | 否（上游无输入） | `cmd.ok=False` 且 `rejected=False`（含设备不可达、idle timeout、阶段超时） |
| `field_missing` | 命令成功执行且格式已识别，但设备确实未返回该可选字段（如单电源无冗余、无堆叠、无配置变更） | 否 | 否（计入字段覆盖率） | 命中已知合法表格/结构，但该可选字段未出现或为设备明确声明的空值 |
| `parse_failed` / `parse_partial` | 命令成功且非空白、非不支持，但输出完整度异常或正则完全/部分未命中、存在未知枚举/未知行 | 否 | **是** | 截断、解析异常、`count=0` 且原始非空、未识别行占比 `>0`、未知状态词、声明行数与解析行数不符 |

### 4.2 七大质量指标精确定义与计算方式

所有指标均可按 **单日全网**、**单设备**、**按 `(vendor, model, software_version)`** 三个粒度确定性聚合：

| # | 指标名称 | 精确公式 | 计算口径与数据来源 |
| --- | --- | --- | --- |
| 1 | **Collection Success Rate**（采集成功率） | `devices_both_profiles_ok / eligible_devices`（同时分列 `basic` 与 `standard` 各自成功率） | 复用 `summary_<profile>.json`（缺失时回退 `meta_<profile>.json`，与 `load_day.py` 对齐）；仅统计 `enabled=True` 且 `eligible` 设备 |
| 2 | **Command Success Rate**（命令成功率） | `cmd_ok_count / (cmd_planned_count - cmd_confirmed_unsupported_count)` | 复用 `meta_<profile>.json` 的 `commands[]` 与 `capabilities.py`；将「已确认不支持」移出失败分母，并单独统计 `unconfirmed_rejected_count` 提示补充能力表 |
| 3 | **Output Integrity**（输出完整性） | `integrity_clean_commands / cmd_ok_count`（同时记录逐项缺陷计数） | 离线扫描 `raw/<day>/<id>/*.txt` 与 `data/` 结构化结果，确定性检查 5 项不变量：(a) 无 `[collect truncated]` 截断标记；(b) 无残留分页/退格控制符（`--More--` / `\x08`）；(c) 无 UTF-8 替换符 `\uFFFD`；(d) 非空必需命令非仅含回显/空白；(e) **声明数交叉校验**（如 DPtech `The number of ports: N` vs `interfaces.total`，Huawei/H3C 槽位表头 vs 有效行） |
| 4 | **Parser Success Rate**（解析成功率） | `parsed_clean_sections / evaluable_sections`（其中 `evaluable = total_sections - unsupported - command_failed`） | 基于分节契约表（`basic`: `identity`, `resources`, `interfaces`; `standard`: `power`, `fans`, `temperature`, `alarms`, `traps`, `logs`, `ntp`, `stack`, `clock`, `config_backup`）；仅当该分节无解析异常、非全空失配且 `unknown_ratio == 0` 记为 `clean`（部分解析记为 `partial`，单独曝光） |
| 5 | **Field Coverage**（字段覆盖率） | `populated_from_device_fields / expected_applicable_fields` | 按 `basic`/`standard` 字段契约检查必填与可选字段；显式区分 `source="device"`（设备实测解析）与 `source="inventory_fallback"`（清单回填，**不计入分子**）；对已确认不支持的分节字段移出分母 |
| 6 | **Unknown Field Detection**（未知字段/未识别检测） | 记录 `unknown_line_count`、`unknown_token_count`、`unrecognized_ratio = unknown_lines / candidate_data_lines` 及样本指纹（脱敏结构模板） | 不改业务字段语义，由解析器轻量返回 `diagnostics`：未命中行计数、未知状态枚举（如非常规风扇/电源/接口状态词）、归入 `other`/`generic` 的条目数、时间戳未解析日志行占比；任何 `unknown > 0` 强制标为 `needs_review`，绝不静默归为正常 |
| 7 | **Device Capability Coverage**（设备能力覆盖度） | `supported_and_evaluated_capabilities / total_platform_capabilities`（按 `(vendor, model, software_version)` 矩阵展示） | 对标平台标准能力清单（13 项：`version/identity`, `cpu`, `memory`, `interfaces`, `power`, `fans`, `temperature`, `alarms`, `traps`, `logs`, `ntp`, `stack`, `config_backup`），区分 `supported_ok`、`supported_failed`、`confirmed_unsupported`、`unconfirmed_rejected`、`not_configured`（如死采集或命令未规划） |

### 4.3 数据模型、存储方式与零硬编码扩展接口

#### 1. 元数据与解析诊断增量扩展（向后兼容）

- **采集元数据 `meta_<profile>.json`（增量字段，旧文件缺省安全降级）**：
  - `commands[]` 新增：`section: str | None`、`rejected: bool`、`truncated: bool`、`duration_ms: int | None`、`raw_lines: int`。
  - 顶层新增：`stage_error_kind: "ssh" | "parse" | "io" | None`，彻底拆解 SSH 采集失败与解析器异常。
- **`identity.json` 增补来源标记**：新增 `field_sources: {"hostname": "device" | "inventory", "model": "device" | "inventory", "software_version": "device" | "missing"}`，保持原字段值 100% 兼容。
- **解析诊断旁路块 `_diagnostics`（或独立单文件 `data/<day>/<id>/parse_diagnostics_<profile>.json`）**：
  - **推荐独立写入 `data/<day>/<id>/parse_diagnostics_<profile>.json`**，优点是不污染既有 `resources.json`/`environment.json`/`interfaces.json` 的任何字段结构，也不影响 `analysis.json` 与现有测试断言。
  - 每个解析器仅需用公共轻量工具（`src/aion/parsers/_diagnostics.py`，零外部依赖、符合 `test_import_boundaries.py`）收集结构化计数：

```python
@dataclass(frozen=True)
class SectionDiag:
    section: str              # e.g. "interfaces", "temperature", "logs"
    status: str               # "ok" | "partial" | "unparsed" | "empty" | "unsupported"
    inputs: tuple[str, ...]   # command names consulted
    candidate_lines: int = 0
    parsed_lines: int = 0
    unknown_lines: int = 0
    unknown_tokens: tuple[str, ...] = ()   # capped, e.g. max 10 distinct tokens
    declared_count: int | None = None      # e.g. DPtech "The number of ports: N"
    parsed_count: int | None = None
    fallback_fields: tuple[str, ...] = ()  # e.g. ("hostname",)
    notes: tuple[str, ...] = ()            # structured machine codes, not free prose
```

#### 2. 集中式离线评估引擎（`src/aion/quality/`）

避免为每种设备型号写独立统计代码，采用**数据驱动契约 + 统一评估器**：

- `src/aion/quality/contracts.py`：以纯声明式表格定义 `basic` / `standard` 的 13 项平台能力、每项能力对应的 JSON 文件与必填/可选字段清单、完整性校验规则。新增厂商或型号时**只需维护 `profiles/capabilities.py` 与对应 parser 的 `SectionDiag`，统计引擎零改动**。
- `src/aion/quality/evaluate.py`：离线纯函数 `evaluate_day(day, root)`，直接读取已有 `raw/<day>/`（可选，存在则做完整性检查；超过 30 天被 `cleanup.py` 清理后优雅降级为 `raw_expired` 不报错）、`data/<day>/`、`meta_*.json`、`parse_diagnostics_*.json` 与 `profiles/capabilities.py`，输出结构化质量报告。
- **独立存储位置**：
  - 日级文件：`reports/<day>/quality.json`（与 `analysis.json` 并列，不改 `analysis.json` 主体结构，向后兼容旧日期）。
  - SQLite 索引投影：在 `data/cockpit.sqlite` 升级 `SCHEMA_VERSION`（当前为 2 → 3），增加 `quality_day` 与 `quality_device` 汇总表（含 `vendor`、`model`、`software_version` 维度索引），供驾驶舱和历史质量趋势毫秒级查询。
  - **云端脱敏兼容**：`quality.json` 中 `unknown_tokens` 只记录受控状态枚举词或脱敏模式标签（不含 IP/主机名/原始日志行），并纳入 `build_demo_dataset.py` 脱敏与泄漏扫描流水线。

---

## 5. 候选技术方案对比

| 维度 | 方案 1：仅扩展 `load_day.py` 的 `parse_warnings` | 方案 2：轻量 `SectionDiag` + 独立 `aion.quality` 引擎 + `quality.json` + SQLite 投影（推荐） | 方案 3：引入 `ntc-templates` / TextFSM 或外部 Schema 验证框架重写解析层 |
| --- | --- | --- | --- |
| 覆盖 7 项指标能力 | 仅覆盖局部解析失败，无法度量 Output Integrity、Field Coverage、Unknown Field、机型能力矩阵 | 完整覆盖全部 7 项指标及 `(vendor, model, software_version)` 聚合 | 仅覆盖部分标准命令，DPtech 与大量 `standard` 命令无模板 |
| 架构侵入性 | 低，但会让 `load_day.py`（已超千行）继续膨胀并与风险加载紧耦合 | **极低**：不改风险引擎、不改既有 JSON 字段、不破坏 `test_import_boundaries.py` | 极高，且直接违反 `AGENTS.md` 硬规则「不引入 ntc-templates」 |
| 历史数据回放兼容 | 仅能对新旧数据做弱推断 | **强**：对历史无 `parse_diagnostics_*.json` 的日期，评估器仍可基于 `raw/` + `data/` 计算 6/7 项指标（仅部分未知行细分降级标为 `unavailable`） | 无法兼容既有解析器输出契约 |
| 运维与性能成本 | 低 | 低：纯 Python 离线计算，单日 22 台耗时 `< 200ms`，挂在 `report`/`registration` 旁路，不加 SSH 命令、不调 AI | 高：需维护双套解析与新依赖安全评审 |
| 可扩展性（新厂商/型号） | 差：每加一个字段就要在 `load_day.py` 硬编码特判 | **优**：新厂商实现 `VendorPlugin` + 输出 `SectionDiag` 即可自动进入 7 维质量大盘 | 差：受外部社区模板覆盖度制约 |

---

## 6. 对现有架构的影响评估

1. **采集阶段（`collect.py`）**：仅扩展 `meta_<profile>.json` 的 4 个标量字段及落盘 `parse_diagnostics_<profile>.json`，**不增加任何 SSH 命令、不改变命令执行顺序、不延长 SSH 会话时间**。
2. **解析层（`parsers/`）**：新增纯数据模块 `src/aion/parsers/_diagnostics.py`（仅依赖 Python 标准库），不违反 `tests/test_import_boundaries.py`；既有 `parse_*` 函数签名保持默认兼容（可通过可选返回或 `parse_*_with_diagnostics` 渐进接入）。
3. **分析与日报层（`analysis/`、`report/`）**：`risk_engine.py`、`day_trends.py`、`daily_inspection.html` 的 P0–P3 与健康设备率逻辑**零改动**。`reports/<day>/quality.json` 为独立旁路产物，失败不阻断正式日报交付。
4. **登记表与索引（`cockpit/index.py`）**：SQLite `SCHEMA_VERSION` 平滑升级并在重建时自动索引 `quality.json`，旧日期无 `quality.json` 时对应列为空，保持 100% 向前兼容。
5. **死采集治理**：质量报告的「能力覆盖矩阵」会直接将 `device` 和 Huawei `environment` 标为 `collected_unparsed`（已采未解析），由负责人在数据事实支持下决定是「补解析」还是「从 `standard` 移出以缩短采集耗时」，而非盲目删除。

---

## 7. 实施复杂度

总体复杂度为**中等**，无需重构现有采集与风险引擎，可清晰拆分为 4 个低耦合、单 Agent 可独立交付的子任务：

| 阶段 | 工作包 | 复杂度 | 关键改动范围 |
| --- | --- | --- | --- |
| Step A | 采集元数据增强 + CLI 拒绝统一 | 低 | `collect.py`、`cli_reject.py`、`*_basic.py`（统一拒绝判定、分离 parse 异常、落盘 `rejected`/`truncated`/`section`/`duration_ms`） |
| Step B | `SectionDiag` 轻量诊断协议 + 三厂商 parser 埋点 | 中 | `parsers/_diagnostics.py` + 6 个 parser 渐进埋点（先补 `basic` 与高风险 `standard` 传感器/日志/端口） |
| Step C | 离线质量评估引擎 + `quality.json` + SQLite 投影 | 中 | `src/aion/quality/`、`cockpit/index.py`、CLI 入口 `scripts/evaluate_quality.py` |
| Step D | 质量回归样本补全（含 H3C `basic` 脱敏样本与异常变异测试） + 驾驶舱只读质量视图 | 中低 | `tests/fixtures/`、`cockpit/api.py`、驾驶舱 `Collect` / `Risks -> parse` 页轻量展示 |

---

## 8. 回归风险与缓解措施

| 潜在风险 | 风险等级 | 缓解措施 |
| --- | --- | --- |
| `meta_*.json` 新增字段影响 `recovery/state.py` 完成度判定 | 低 | `state.py` 仅校验 `summary_*.json` 与既有键；新增 `tests/test_quality_meta_compat.py` 覆盖新旧两版 `meta` |
| parser 埋点误改现有解析正则导致业务数据变化 | 中 | **严禁在埋点阶段顺手改解析规则**；使用现有全部 92 个测试套件 + 全部 `standard_parse_baseline.json` 快照零差异校验 |
| `parse_diagnostics` 漏泄敏感文本（如含 IP/账号的原始日志行）到 `quality.json` 或云端 Demo | 中 | `SectionDiag` 禁止存原始日志整行，只存脱敏结构指纹/状态词（限长 32 字符），且 `demo/sanitize.py` 对 `quality.json` 执行全量扫描 |
| 历史日期（>30 天 `raw/` 已清理）重跑质量评估报错 | 低 | `Output Integrity` 区分 `raw_present` 与 `raw_expired`，缺失 `raw/` 时标记 `null` 而非失败 |
| `basic` 解析诊断产生过多误报噪音 | 中 | 严格区分 `field_missing`（可选字段本就不存在，如接入交换机无堆叠）与 `parse_failed`（命令成功且非空但核心字段失配），并在生产前用全部脱敏样本离线校准 |

---

## 9. 测试与验收方式

1. **契约与边界守护**：
   - 保持 `tests/test_import_boundaries.py` 与 `tests/test_readonly_commands.py` 全绿；新增断言确保 `src/aion/quality/` 不导入 `ssh`、`collect`、`assist`。
2. **变异注入测试（Mutation Fixture Tests）**：
   - 构造针对 7 项指标的确定性合成用例：截断输出（`[collect truncated]`）、退格残余（`\x08`）、未知风扇/电源状态词、DPtech 声明端口数 `N != parsed`、95% 传感器漏解析（`count = 1/20`）、`basic` CPU 正则失配、`identity` 回退清单、已确认不支持 vs 未确认 CLI 拒绝、解析器抛异常 vs SSH 超时。
   - 断言：每一种退化都能被准确归类到五态之一且**不被标为正常**，同时断言 `risk_engine.py` 输出的 P0–P3 风险列表与健康设备率 **100% 不变**。
3. **全量历史离线回放验证（无生产写风险）**：
   - 在 `aiom` 仅使用只读副本或指定 `--out <temp>` 对现有最近 30 天已落盘的 `raw/` + `data/` 执行离线质量评估，产出首份按 `(vendor, model, software_version)` 分组的基线质量报告，验证 22 台真实设备的覆盖度、未知字段分布与死采集实情，由负责人审核后决定是否并入日批。

---

## 10. 推荐实施方案

**推荐采用方案 2（轻量 `SectionDiag` + 独立离线 `src/aion/quality/` 引擎 + `reports/<day>/quality.json` + SQLite 投影）**：

- 坚持**「采集侧只增元数据、解析侧只增结构化诊断、评估侧完全离线数据驱动」**三原则。
- 第一步即可在不改动任何生产采集命令的前提下，补齐 `basic` 解析盲区、消除 `count > 0` 掩盖、统一五态语义，并首次给出覆盖全部厂商/型号/软件版本的 7 维数据可信度画像。
- 整个体系完全复用现有 `raw/`、`data/` 与 `profiles/capabilities.py`，零新增第三方依赖，零 AI 调用，与现有 `VendorPlugin` 架构无缝契合。
