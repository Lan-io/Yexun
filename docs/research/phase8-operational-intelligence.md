# Phase 8 方向 C 研究：Operational Intelligence（运维历史与关联智能）架构设计

- **研究目标**：在已有每日巡检数据（`data/`、`reports/`、`backups/`、`cockpit.sqlite`）之上，以**确定性算法与可解释规则**建立跨天、跨端口、跨配置、跨同型号设备的运维洞察能力
- **铁律边界**：
  - 全部事实、趋势、复发计数、端口变迁、关联匹配与横向基线**必须由纯 Python 确定性算法计算**，可溯源至具体日期与原始文件
  - **严格限定为辅助洞察（Auxiliary Insights），严禁创建第二套 P0–P3 风险体系**：不生成 `P0–P3` / `Critical` / `High` 风险等级，不写入 `analysis.json.risks[]`，不修改健康设备率、设备分、挂起清单或正式日报风险表，也不占用驾驶舱唯一橙灯（`--lamp`）语义
  - **AI 只能解释既有确定性事实**，绝不创造事实、绝不修改 P0–P3 风险等级、健康设备率或设备分，绝不替代规则引擎
  - 严格遵守 `LAN-198` 生产配置隔离边界：配置正文/敏感差异只允许在具备 `DataLevel.CONFIG` 且 `personal: false` 的专用模型机上做 AI 深度解读；在专用机到位前，运维智能只向现有模型机提供 `DataLevel.SUMMARY` 级的脱敏/结构化统计摘要

---

## 1. 当前实现状态

截至 `main`（`b0c9b1d`），Yexun 已具备良好的「单日截面 + 30/90 夜浅层时间轴」基础，但尚未进入「历史关联与运维智能」阶段：

1. **全网日级时间轴（`src/aion/cockpit/deck.py` `assemble_timeline`）**：
   - 基于 `cockpit.sqlite` `day_index` + `device_index` 输出 30/90 天的健康设备率、风险设备数、采集成功率与每设备每日最重等级色带。
2. **单风险多夜存在矩阵（`src/aion/cockpit/risk_nights.py` `RiskReports`）**：
   - 已实现单设备 × 单风险码 30 夜五态追踪（`present`/`absent`/`no_report`/`not_collected`/`not_evaluated`），并共享给挂起清单自动解除逻辑。
3. **单日同比趋势（`src/aion/analysis/day_trends.py`）**：
   - 仅比较 `day` 与 `day - 1`，计算 `new` / `persisting` / `resolved` 与 `consecutive_days`。
4. **单设备趋势读侧组装（`src/aion/cockpit/deck.py` `assemble_device_trend` L718–771）**：
   - 每次 HTTP 请求现读单设备 30 天磁盘上的 `resources.json`、`environment.json`、`interfaces.json`、`alarms.json`、`clock.json`（约 150 个文件），返回原始时间序列（CPU、内存、最高温、端口 Up/Total、日志数、配置变更标记）。
5. **配置变更与基线检查（`src/aion/analysis/backup_continuity.py`、`config_diff.py`、`config_baseline.py`）**：
   - 已能检测 `changed` / `unchanged` / `missing_today`、输出脱敏行差异与基线规则命中，但与风险事件之间完全孤立。
6. **全量端口落盘（`LAN-242`，PR #261，`6c6bf50`）**：
   - `interfaces.json` 已开始保存全量端口列表与 `physical_total`/`physical_up`，为端口级历史分析提供了关键原料，但目前尚未建立跨天端口状态追踪。

---

## 2. 存在的问题及代码证据

对照 6 项运维智能目标核查现有实现，存在以下明确断层：

1. **健康趋势仅有原始折线，无漂移与异常基线判定**：`deck.py` L718–771 只吐出每天的标量点，既无设备自身 30 天基线（中位数/MAD 或移动均值），也无法自动标出「内存连续 14 天单调缓涨（潜在内存泄漏）」或「温度较自身基线突升 +8℃ 但尚未触发 P1 阈值」等早期劣化信号；同时每次请求直读 ~150 个 JSON 文件，不支持 90 天窗口或全网扫描。
2. **风险持续天数在缺采 1 天时直接归零，无复发与抖动度量**：`day_trends.py` L306–378 仅读取前一天 `analysis.json` 的 `consecutive_days + 1`，只要中间漏采或无简报 1 天，连续天数即重置为 1；且系统完全不统计「近 30/90 天内反复出现/消失（flapping）的风险次数、总活跃天数与平均恢复时长」。
3. **端口状态只有聚合计数，缺少端口级历史（浪费了 `LAN-242` 红利）**：`assemble_device_trend` 仅展示 `interfaces_up / interfaces_total` 总数。若某核心交换机昨夜 `GE1/0/12` Down、同时 `GE1/0/15` Up，总数不变但业务链路已切换；频繁震荡端口（30 天内多次 Up↔Down）和错包计数器（`in_errors`/`out_errors`）持续攀升端口目前完全不可见。
4. **配置变更与风险事件完全割裂**：`backups.py` 与 `config_diff.py` 只在「备份页」独立展示哪天改了配置；当某设备在配置变更后 0–3 天内出现 `ntp_unsync`、`port_down`、`cpu_high` 或告警激增时，系统不会在风险页或设备页提示「该事件前 N 天存在配置变更（涉及哪些配置段落）」。
5. **缺少同型号/同角色设备横向对比**：22 台设备中包含多组同厂商同型号设备（如多台 H3C S5120 / S5130S、Huawei S5720 等），但系统无法回答「同型号 6 台交换机中，为什么唯独这一台 CPU/温度长期高出同侪中位数 2 倍、或基线违规数多出 3 条」。
6. **缺少故障发生前后的结构化状态对比**：排障时运维人员必须在顶部日期选择器里反复按 `[` / `]` 手工切换多天，肉眼对比故障发生前最后一个健康夜（`T_pre`）、故障发生夜（`T_fault`）与恢复夜（`T_post`）之间的 CPU、内存、温度、电源/风扇、端口状态、配置哈希与日志增量差异。

---

## 3. 根本原因分析

1. **缺少面向分析的跨天指标与事件索引层**：经核实 `src/aion/cockpit/index.py` L29，当前 `cockpit.sqlite` 已处于 **`SCHEMA_VERSION = "3"`**，但仅包含日级汇总（`day_index`）和设备级 JSON 摘要（`device_index.inspected`），没有按 `(day, device_id)` 归一化的数值指标表、风险生命周期事件表和端口变迁摘要表。任何跨天统计若直接扫描原始磁盘 JSON，既慢又难以组合查询。
2. **时间序列算法停留在 `T vs T-1` 一阶差分**：`day_trends.py` 为日报单日对比设计，天然无法看到多日窗口内的复发、缓慢漂移与跨天关联。
3. **数据资产孤岛化**：配置变更（`backups/`）、端口全量表（`interfaces.json`）、风险记录（`analysis.json`）与设备元数据（`device-inventory.json`）分散在不同模块组装，缺少统一的关联键 `(device_id, day, domain)`。

---

## 4. 确定性运维智能架构与算法设计

核心思路：**在 `cockpit.sqlite`（统一 `v3 → v4` 增量表）+ 独立确定性分析包 `src/aion/intelligence/` 上构建 6 项完全确定、零黑箱、可解释的历史辅助洞察引擎**；只在 04:15 索引重建阶段增量写入紧凑事实投影，查询全部走只读 SQLite。

### 4.1 底层数据投影（统一 SQLite `v3 → v4` 迁移，`SCHEMA_VERSION = "4"`）

为避免跨阶段反复迁移数据库：**P0 严格保持 `SCHEMA_VERSION = "3"` 不变**；P1（`T8-13`）与 P2（`T8-21`/`T8-22`）**统筹规划唯一一次 `v3 → v4` 迁移**，在 `_SCHEMA_SQL` 中一次性声明全部 5 张派生表（方向 A 负责写入 `quality_day`、`quality_device`；本方向负责写入以下 3 张事实表，均由既有文件真源派生，支持缺省空表与 `--all-days` 完整重建）：

```sql
-- 1. 设备每日归一化指标（替代每次请求读 150 个 JSON）
CREATE TABLE device_metrics (
    day TEXT NOT NULL,
    device_id TEXT NOT NULL,
    vendor TEXT, model TEXT, software_version TEXT, role TEXT,
    score REAL,
    cpu_percent REAL, memory_percent REAL, max_temp_c REAL,
    ports_total INTEGER, ports_up INTEGER, physical_total INTEGER, physical_up INTEGER,
    alarm_count INTEGER, log_count INTEGER,
    backup_status TEXT,          -- changed | unchanged | present | missing_today
    backup_diff_tags TEXT,       -- JSON array of deterministic section tags, e.g. ["interface","ntp"]
    basic_ok INTEGER, standard_ok INTEGER,
    PRIMARY KEY (day, device_id)
);

-- 2. 风险日级事实表（支持快速多日连续/复发/抖动与关联查询）
CREATE TABLE risk_facts (
    day TEXT NOT NULL,
    device_id TEXT NOT NULL,
    code TEXT NOT NULL,
    severity TEXT NOT NULL,
    ports_json TEXT NOT NULL,    -- sorted canonical port list
    PRIMARY KEY (day, device_id, code)
);

-- 3. 端口状态变迁表（仅存变化边，不存全量每日快照，体积极小）
CREATE TABLE port_transitions (
    day TEXT NOT NULL,
    device_id TEXT NOT NULL,
    port_name TEXT NOT NULL,
    prev_day TEXT,
    prev_state TEXT,             -- up | down | adm_down | other | absent
    curr_state TEXT NOT NULL,
    in_errors_delta INTEGER,     -- >= 0 when monotonically increasing; NULL on counter reset
    out_errors_delta INTEGER,
    PRIMARY KEY (day, device_id, port_name)
);
```

> **存储体积估算**：22 台设备 × 365 天，`device_metrics` 约 8,030 行（< 1.5 MB）；`risk_facts` 约 1–3 万行（< 2 MB）；`port_transitions` 仅记录每日发生状态变化或错包增长的端口边，年体积 `< 5 MB`。彻底避免将全量端口每日快照塞入 SQLite 造成膨胀。

### 4.2 六大运维智能能力的确定性算法

| 能力 | 确定性算法与规则 | 可解释输出字段 | 边界与降级处理 |
| --- | --- | --- | --- |
| **1. 设备健康趋势** | 在有效采集日窗口（30d / 90d）上计算每项指标（`score`、`cpu_percent`、`memory_percent`、`max_temp_c`）的滚动中位数 `median` 与稳健离散度 `MAD`；同时用 **Theil-Sen 稳健斜率**（或分段首尾 7 日均值差）识别持续漂移：如内存斜率 `>= +0.5%/天` 且连续 14 个有效日非降、温度较自身 30 日中位数持续偏高 `>= +6℃` 且至少 3 天 | `baseline_median`、`current`、`delta_vs_baseline`、`slope_per_week`、`trend_label`（`stable`/`drifting_up`/`drifting_down`/`spike`）、`valid_days`、`signal_strength` | 有效采集日 `< 7` 天返回 `insufficient_history`，不强行给趋势结论；不修改 P0–P3 阈值 |
| **2. 风险持续与复发** | 基于 `risk_facts` + `RiskReports` 五态语义扫描 30d/90d 窗口：**忽略缺采/未评估间隙**计算真实连续活跃天数 `streak_days`（注明中间跳过几个 `unverified_gaps`）；统计窗口内总出现天数 `active_days`、发作段数 `episodes`（由 `absent -> present` 转换计数）、平均单次持续 `avg_episode_days`；满足 `episodes >= 3`（30 天内）自动打标 `flapping`（反复复发） | `streak_days`、`unverified_gap_days`、`episodes_30d`、`active_days_30d`、`is_flapping`、`first_seen`、`last_recovered` | 严格保留 `day_trends.py` 原字段；复发统计作为独立辅助洞察返回，不改变既有风险等级 |
| **3. 端口状态历史** | 每日重建索引时，将当日 `interfaces.json` 与前一个有效 `basic` 采集日的 `interfaces.json` 做逐端口比对，将状态变化（`up↔down`、`new_port`、`missing_port`）与错包净增（`curr_errors - prev_errors > 0`，遇到重启回绕则标 `counter_reset`）写入 `port_transitions`；查询时统计 30 天内每端口的切换次数 `flip_count` 与累计新增错包 `error_delta_30d` | `flapping_ports[]`（按 `flip_count` 降序）、`newly_down_ports[]`、`error_growing_ports[]`、`port_timeline(port)` | 对 `LAN-242` 之前的历史旧日期（仅前 50 行截断样本），标记 `partial_port_capture=True`，只对两天均存在的端口做错包比较，防止截断误判 `down`/`missing` |
| **4. 配置变化与风险关联** | 对每个 `backup_status == "changed"` 日，复用 `config_diff.py` 脱敏差异提取**确定性配置域标签**（正则匹配块头：`interface`、`vlan`、`ntp`、`snmp`、`acl`、`routing/ospf/bgp`、`aaa/user`、`qos/stp`；仅存标签名，绝不存明文配置或密码）；当风险在 `[T_change, T_change + 3d]` 窗口内首次发作或恢复时建立确定性关联候选，按「时间距离 + 配置域与风险码映射表（如 `interface`↔`port_down`/`optical`，`ntp`↔`ntp_unsync`）」分级为 `domain_and_time` / `time_only` | `change_day`、`lag_days`（0–3）、`matched_domains[]`、`confidence`（`domain_and_time` / `time_only`）、`explanation`（明确标注「时间与配置域相关，请人工核查变更差异」） | **绝不宣称因果关系**；无配置差异文件时（如 Demo 虚构配置或无备份）仅按时间窗标注并说明依据；完全不暴露敏感配置正文 |
| **5. 同型号设备横向比较** | 按 `(vendor, model, role)`（若组内设备 `< 3` 台可回退至 `(vendor, model)`）构造同侪组；计算组内 `cpu_percent`、`memory_percent`、`max_temp_c`、`score`、`physical_up_ratio`、`baseline_hits` 的中位数与四分位距 `IQR`；使用 Tukey 围栏（`> Q3 + 1.5*IQR` 且绝对差超过最小工程阈值，如温度 `>= 5℃`、CPU `>= 15%`）标记同侪离群项 | `peer_group_key`、`peer_count`、`metric_comparisons[]`（本机值、组中位数、组区间 `[min, max]`、排名、`is_outlier`） | 同型号设备不足 3 台时返回 `peer_count` 与原始值对比表，**不打 `outlier` 标签**，防止小样本误报 |
| **6. 故障前后状态对比** | 给定 `(device_id, fault_day, code)`，自动向前搜索最近一个该风险为 `absent` 且双 profile 成功的日期作为 `pre_day`（最多回溯 30 天），向后搜索首次确认 `absent` 日作为 `post_day`（若未恢复则为 `null`）；确定性比对三时点的资源指标、传感器状态清单、端口状态变更、期间发生的配置变更日期与新增告警/日志摘要 | `anchor_day`、`pre_day`、`post_day`、`resource_deltas`、`hardware_deltas`、`port_changes_between`、`config_changes_between`、`new_alarm_count` | 若 30 天内无健康前态（长期遗留风险），明确返回 `pre_day: null, reason: "persisted_beyond_window"`，不伪造基线 |

### 4.3 与 AI 辅助及 `LAN-198` 的严格协同边界

| 数据级别 | 允许消费的新增运维智能事实 | 允许发送的模型机 | 禁止行为 |
| --- | --- | --- | --- |
| `DataLevel.SUMMARY` | 趋势标签、复发次数 `episodes_30d`、抖动端口名、同侪中位数偏差、故障前后数值差、**脱敏后的配置变更域标签**（如 `["interface", "ntp"]`） | 现有非联网本地模型机（含 `dev-mac`，经化名 + 泄漏扫描）与未来专用机 | 禁止在 `summary` 载荷中夹带任何 `.cfg` 差异正文或端口描述 |
| `DataLevel.CONFIG` | 配置变更具体行差异 + 关联风险的深度根因排查建议 | **仅限 `LAN-198` 专用 Windows 算力机**（`personal: false`、`levels` 显式含 `config`） | 专用机未到位前保持 `assist/queue.py` 自动跳过，绝不绕过 `settings.py` L184 护栏 |

### 4.4 非风险治理契约（严禁创建第二套 P0–P3 风险体系）

为确保全平台有且仅有 `src/aion/analysis/risk_engine.py` 一套风险裁决真源，所有运维智能能力在数据契约、后端写入与前端呈现三层必须遵守以下硬约束：

1. **中性信号字段，严禁风险分级词**：`src/aion/intelligence/` 输出对象统一使用 `insight_type`（`health_drift` / `risk_flapping` / `port_instability` / `config_correlation` / `peer_outlier` / `fault_diff`）+ `signal_strength: "info" | "attention"`，**严禁**出现 `P0`/`P1`/`P2`/`P3`、`Critical`/`High`/`Medium`/`Low` 等会与规则风险混淆的等级字段。
2. **零写入既有风险真源**：`src/aion/intelligence/` 不向 `reports/<day>/analysis.json` 的 `risks[]`、健康设备率、设备分、挂起清单（`config/holds/risk-holds.yaml`）或正式日报 `daily_inspection.html` 的风险判定表写入任何记录，不触发新增/解除挂起。
3. **不占用驾驶舱唯一橙灯语义**：在 `/deck` 中，运维智能仅以设备页/风险页辅助洞察卡片、标签或对比抽屉呈现，**严禁使用 `DESIGN.md` 定义的唯一橙灯（`--lamp`，专属于昨夜待处理 P0–P2）**，也不改变总览 `Todo` 待办队列排序。
4. **全溯源与小样本克制**：每条洞察必须附带可复算依据（日期窗口、基线值、样本天数/同侪台数、源文件名），样本不足时必须显式返回 `insufficient_history` 或仅展示对比原始值，绝不伪造结论。

---

## 5. 候选技术方案对比

| 维度 | 方案 1：API 读侧实时扫描磁盘 JSON 计算 | 方案 2：统一 SQLite `v3 → v4` 增量投影表 + `src/aion/intelligence/` 确定性分析包（推荐） | 方案 3：引入时序数据库（InfluxDB/DuckDB）或 ML 异常检测库（scikit-learn/Prophet） |
| --- | --- | --- | --- |
| 查询性能（30/90 天） | 差：单设备 30 天已需读 150 文件；90 天全网同型号对比/端口抖动需读上万文件，必然触发 nginx/Turns 超时 | **优**：毫秒级 SQLite 查询（< 20ms），同时彻底解决现有 `assemble_device_trend` 读盘瓶颈 | 优，但引入极重运行时依赖与维护成本 |
| 依赖与离线部署 | 零新依赖 | **零新依赖**（纯 Python stdlib + 内置 `sqlite3`） | 需过 `AGENTS.md` 5 项依赖评审，增加 `aiom` 离线打包与安全维护负担 |
| 可解释性与确定性 | 强 | **极强**：全部中位数/IQR/Theil-Sen/时间窗公式可审计、可单元测试断言 | ML 模型在 22 台 × 30–90 天小样本下极易过拟合、不可解释且误报高 |
| 存储空间与维护 | 零额外空间 | 极小（年增 `< 10 MB` 于已有 `cockpit.sqlite` 内，随时可从文件真源全量重建） | 需维护第二套持久化服务进程与备份 |

---

## 6. 对现有架构的影响

1. **文件真源地位不变**：`raw/`、`data/`、`backups/`、`reports/` 仍是唯一真源；新增 SQLite 表（`device_metrics`、`risk_facts`、`port_transitions`）与方向 A 质量表共处单次 `v3 → v4` 迁移，全部为派生索引，随 `rebuild_cockpit_index.py` 生成。
2. **端口历史向后兼容**：`port_transitions` 识别 `LAN-242` 前后的 `interfaces.json` 差异（对比 `len(interfaces_sample) < total` 即标为截断样本），保证历史日期升级后无误报。
3. **API 增量演进**：
   - 优化既有 `GET /api/device/<id>/trend` 优先走 `device_metrics` 索引（无索引时保留原磁盘回退，零破坏）。
   - 新增只读端点：`GET /api/device/<id>/intelligence?date=&days=`（健康趋势、复发、端口历史、同侪对比）与 `GET /api/risks/compare?device=&code=&date=`（故障前后对比 + 配置变更关联）。
   - 保持 `serve_cockpit_api.py` 100% 只读、无采集、无模型调用。
4. **云端演示兼容**：`build_demo_dataset.py` 会在脱敏后的演示目录重跑 `rebuild_cockpit_index.py --all-days`，自动生成完全脱敏的运维智能索引表（端口描述已在 `LAN-242` 剥离，配置域标签不含任何真实标识）。

---

## 7. 实施复杂度

| 子模块 | 复杂度 | 关键实现要点 |
| --- | --- | --- |
| SQLite `device_metrics` + `risk_facts` + `port_transitions` 投影（复用 `v3 → v4` 表结构）与 `assemble_device_trend` 加速 | 中 | 需保证 `rebuild_cockpit_index.py` 单日增量耗时 `< 2s`、`--all-days`（90 天）耗时 `< 15s`，并正确处理 `LAN-242` 前截断样本 |
| 健康趋势（中位数/MAD/斜率）+ 风险复发/抖动引擎 | 中低 | 纯函数确定性数学计算（无需 numpy/scipy，30–90 点用 stdlib `statistics` + 简单排序即可） |
| 端口状态历史 + 错包增长检测 | 中 | 准确处理接口名规范化（复用 `src/aion/parsers/_ports.py`）、设备重启导致的计数器清零与截断保护 |
| 配置变更域标签 + 时间窗风险关联 + 故障前后对比 | 中 | 复用 `config_diff.py` 脱敏行（不读取未脱敏敏感口令），三厂商配置块头映射保持配置化、少硬编码 |
| 同型号横向对比（Peer Comparison） | 低 | 按 `(vendor, model, role)` 分组统计与 `< 3` 小样本保护 |

---

## 8. 回归风险与缓解措施

| 回归风险 | 等级 | 缓解措施 |
| --- | --- | --- |
| `LAN-242` 上线前后端口行数跳变（50 → 全量）在首日被误判为「批量新增端口」 | 中 | `port_transitions` 比较相邻两日时，若任一日 `len(interfaces_sample) < total`（存在旧截断），则仅比较两端均出现的端口集合，禁止生成 `new_port`/`missing_port` 假变迁 |
| 配置变更域正则误匹配注释或含敏感词行导致信息泄漏 | 中 | 仅输入经 `config_diff.py` 脱敏后的差异块头/关键字，索引表仅持久化枚举域标签（固定白名单如 `interface`/`vlan`/`ntp`/`snmp`/`acl`/`routing`/`aaa`/`stp`/`other`），物理杜绝原始配置文本进入 SQLite |
| 统计告警产生「第二套风险系统」令值班人员困惑 | 中 | 强制执行 §4.4 非风险治理契约：统一使用 `insight_type` + `signal_strength: info \| attention`，严禁使用 P0–P3/Critical 等风险词，严禁写入 `analysis.json.risks[]`，严禁占用驾驶舱 `--lamp` 橙灯 |
| 90 天历史重建耗时过长拖慢 04:15 `registration` 阶段（30 分钟上限） | 低 | 04:15 日常仅做单日增量索引（对比当日与上一有效日），经基准测试确认控制在 3 秒内 |

---

## 9. 测试与验收方式

1. **纯算法确定性单测**：
   - 构造合成时间序列验证：稳健斜率漂移检测、单日尖峰 vs 持续缓涨、缺采 2 天不重置 `streak_days`、3 次发作触发 `flapping`、同型号 `n=2` 不打离群标而 `n=5` 准确命中离群设备。
   - 新增契约断言：验证全部洞察 API 返回体不含 `P0–P3` 风险覆写字段，且 `analysis.json`、健康设备率与设备分 100% 不变。
2. **端口变迁边界测试**：
   - 覆盖 `up↔down` 抖动、计数器重启回绕（`curr < prev` 记为 `counter_reset` 不产生负增量）、`LAN-242` 前后 50 行截断过渡零误报。
3. **配置关联与安全隔离测试**：
   - 验证在含明文 SNMP community / password 的配置变更中，SQLite `backup_diff_tags` 仅含受控标签词且全库泄漏扫描为 0；验证 `[T-1d, T+3d]` 关联命中与跨设备不串扰。
4. **离线性能基准测试**：
   - 基于 `build_sample_dataset.py` 生成 90 天 × 25 台设备（每台 96 端口）数据集，验证单日增量重建 `< 2s`、`--all-days` 重建 `< 15s`、所有新增只读 API 响应 `< 50ms`。
5. **生产验证方式**：
   - 无需额外设备采集；在 `aiom` 对已有落盘数据执行只读 `--all-days` 重建到临时目录，抽查真实多端口设备（S12700E、S10506）与已知变更日的关联准确度，经负责人复核后上线。

---

## 10. 推荐实施方案

**推荐采用方案 2（统一 SQLite `v3 → v4` 增量指标/事件/端口边投影 + 独立 `src/aion/intelligence/` 纯确定性辅助洞察引擎）**，与方向 A 共享唯一一次 `SCHEMA_VERSION = "4"` 迁移并严守 §4.4 非风险治理契约，按 3 个递进阶段交付：

1. **底座先行（P2-1，`T8-21`）**：向 `v4` 预声明的 `device_metrics` + `risk_facts` 投影表写入数据并加速 `assemble_device_trend`，同步交付**设备健康趋势**与**风险持续/复发/抖动**辅助洞察。
2. **端口与变更关联（P2-2，`T8-22`）**：利用 `LAN-242` 全量端口数据落地 `port_transitions` 端口历史与错包增长追踪。
3. **变更关联、故障对比与同侪对比（P2-3，`T8-23`）**：落地**配置变更域标签 ↔ 风险时间窗关联**、**故障前后三态对比**与**同型号横向对比**；仅在 `DataLevel.SUMMARY` 层向既有 AI 简报补充确定性辅助事实（配置正文深度解读继续严格等待 `LAN-198` 专用算力机）。

---

## 11. 修订记录（2026-12-27 定向审阅修订）

依据独立审阅意见及对 `src/aion/cockpit/index.py` 与 `git log main` 的复核，对本文作出如下定向修正：

1. **修正 SQLite Schema 版本与迁移规划（§3、§4.1、§5、§6、§7、§10）**：修正原稿将当前 `SCHEMA_VERSION` 误述为 `2` 并计划升至 `3` 的错误；核实 `index.py` L29 当前已为 `"3"`，统一与方向 A 规划单次 `v3 → v4` 迁移（P0 保持 v3 不变，P1 `T8-13` 一次性声明全部 5 张增量表，P2 直接写入 `device_metrics`/`risk_facts`/`port_transitions`），同步修正 §4.1 表数量表述笔误。
2. **新增 §4.4 非风险治理契约（顶栏、§4.2、§4.4、§8、§9、§10）**：明确运维智能严格属于辅助洞察，严禁创建第二套 P0–P3 风险体系、严禁写入 `analysis.json.risks[]` 与挂起清单、严禁占用驾驶舱 `--lamp` 橙灯，并统一采用 `insight_type` + `signal_strength: info | attention` 中性结构。
3. **修正 `LAN-242` PR 引用与阶段编号对齐（§1、§10）**：依据 `git log main` 将 `LAN-242` 修正为 `PR #261`（`6c6bf50`），并将 §10 的 3 阶段拆分与路线图 `T8-21` / `T8-22` / `T8-23` 保持完全一致。
