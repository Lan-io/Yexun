# LAN-284 生产真实数据只读回放验收报告（2027-01-02）

本文记录 Phase 8 M8.2 `LAN-284`（PR #315，合并提交 `769e9bf`，核心实现 `src/aion/intelligence/ports.py`，SQLite v4 `port_transitions`）在生产采集机 `aiom` 积累连续 7 天全量端口数据后的只读预检、SQLite v4 状态核验、独立临时副本全量与增量回放、专项边界检查与只读 API 一致性核验结果。遵循 `AGENTS.md` 安全边界，本文不含内网 IP、主机名、凭据、原始配置、原始 `line` 字段或端口描述。

## 1. 基线与只读边界

| 项 | 核验值 |
| --- | --- |
| `aiom` 生产部署版本 | `62ab28f78c010f026fb2fbe1586b9ac9953a0fd2`（PR #339，已包含 `769e9bf` / PR #315） |
| 本地审计/回放工作树 | `96aa3f9be8082334d00a2e3c9244c7f7bb50b1ff`（已包含 `769e9bf` / PR #315） |
| 版本差异说明 | `62ab28f` 与 `96aa3f9` 之间仅有 1 个纯文档提交（`LAN-316` / #344，仅改 `CHANGELOG.md`、`PROGRESS.md`、`PROJECT.md`、`docs/archive/progress-phase8.md`），无可执行代码差异，回放代码与生产部署代码一致 |
| `SCHEMA_VERSION` | `"4"`（未修改） |
| 目标验收窗口 | `2026-12-26` 至 `2027-01-01`（连续 7 天，含前序边界日 `2026-12-25`） |
| 生产 `data/` 跨度 | 142 个有效索引/采集日期（`2026-08-10` 至 `2027-01-02`，非连续 142 个自然日） |
| 设备规模与厂商分布 | 22 台：Huawei 11、H3C 8、DPtech 3 |
| 生产 `cockpit.sqlite` 校验 | `17,854,464 B`，`journal_mode = delete`，无 `-wal`/`-shm`/`-journal` 旁路文件 |
| 生产 `cockpit.sqlite` SHA-256（核验前后） | `9f2e1b7d2570bce7b3025d247c6ec092ffe4bad469c09a8d0f4e19400e2d4e47`（一致） |

本次操作未修改 `aiom` 上的任何采集文件或数据库，未执行 `rebuild_index`、`--all-days`、`run_*.ps1`，未修改计划任务或重启服务，未连接真实网络设备。全量回放与 API 对比均在开发机独立临时副本中完成。

## 2. 数据窗口完整性预检

直接读取生产 `data/<day>/<device-id>/interfaces.json`、`meta_basic.json` 与 `summary_basic.json` 逐日核对：

| 日期 | 完整设备 | 截断设备（`50/total`） | `cmd_truncated=True` | `error_in_sum`/`error_out_sum` 可用 |
| --- | --- | --- | --- | --- |
| `2026-12-23`–`2026-12-25` | 4/22 | 18/22 | 0 | 11/22（Huawei） |
| `2026-12-26`–`2026-12-31` | 22/22 | 0/22 | 0 | 11/22（Huawei） |
| `2027-01-01`–`2027-01-02` | 22/22 | 0/22 | 0 | 11/22（Huawei） |

- `2026-12-25` 未截断的 4 台设备为总接口数小于 50 的 `dev-03`（37）、`dev-04`（37）、`dev-14`（30）、`dev-16`（12）；其余 18 台均为 `50/total`。
- 自 `2026-12-26` 起至 `2027-01-02` 实际已连续 **8 天** `22/22` 全量采集（`len(interfaces_sample) == total`），全部 `interfaces_sample` 行键均为 `["line", "name", "state"]`，无重复规范化别名（`dedup_diff = 0`）。
- 全历史 142 个采集日期 `meta_basic.json` 中接口命令 `truncated` 统计：`truncated_key=True` 为 0，`truncated_key=False` 为 62（`2027-01-01` 与 `2027-01-02` 每日 31 条接口命令记录），`truncated_key_absent` 为 2,755，`no_meta` 为 34，`meta_success_false` 为 68。
- 窗口内前序有效采集日核查：`2026-12-25` 至 `2027-01-02` 全部 22 台设备的实际前序有效 `basic` 日均等于日历前一日（无缺失跳日）。

## 3. 生产 SQLite v4 状态核验

以 `file:...?mode=ro` 且 `PRAGMA query_only = ON` 打开生产 `cockpit.sqlite`：

- `schema_meta.version = "4"`，`PRAGMA quick_check = ok`，`PRAGMA query_only = 1`，`journal_mode = delete`。
- `day_index` 142 行（`2026-08-10`–`2027-01-02`），`device_index` 2,840，`quality_day` 284，`quality_device` 6,248，`device_metrics` 2,861，`risk_facts` 2,888，`port_transitions` 743，`schema_meta` 1。
- 索引完整：`port_transitions` 含主键自动索引、`idx_port_transitions_dev_day`、`idx_port_transitions_dev_port_day`；`LAN-308` 三个复合索引（`idx_device_index_dev_day`、`idx_device_metrics_dev_day`、`idx_risk_facts_dev_day`）均存在。
- `port_transitions` 表结构为 16 列，主键 `(day, device_id, port, transition_type)`，覆盖 `day` `2026-08-11`–`2027-01-02`（120 个去重日）、`prev_day` `2026-08-10`–`2027-01-01`（120 个去重日）、13 台设备；无状态变化端口未产生冗余记录。
- 厂商分布（全历史 743 条）：Huawei 576（441 条含单端口计数，172 条 `error_growth`，1 条 `counter_reset`），H3C 167（0 条含计数），DPtech 0（0 条含计数）。
- 数据质量检查（重复主键、非法日期、`prev_day >= day`、空设备/端口、非法 `transition_type`/`state`、不应为 NULL 的状态、负增量、异常重置、`partial=1` 配 `new_port`/`missing_port`、虚假 `counter_reset`）命中 **0 项异常**。

| 统计范围 | 总行数 | `up_to_down` | `down_to_up` | `error_growth` | `state_change` | `counter_reset` | `new_port` | `missing_port` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 全历史（`2026-08-11`–`2027-01-02`） | 743 | 293 | 275 | 172 | 2 | 1 | 0（未观察到） | 0（未观察到） |
| 目标 7 天（`2026-12-26`–`2027-01-01`） | 55 | 29（物理 27 / 逻辑 2） | 12（物理 11 / 逻辑 1） | 14（物理 14） | 0（未观察到） | 0（未观察到） | 0（未观察到） | 0（未观察到） |
| 边界次日（`2027-01-02`） | 1 | 0 | 0 | 1（物理 1） | 0 | 0 | 0 | 0 |

目标 7 天 55 条记录覆盖全部 7 个日期与 9 台设备（`dev-02`、`dev-07`、`dev-08`、`dev-09`、`dev-11`、`dev-12`、`dev-13`、`dev-15`、`dev-20`）。

## 4. 独立临时副本离线回放与逐项比对

将生产 `data/cockpit.sqlite` 与全部 142 个采集日期的 `summary_basic.json`、`meta_basic.json`、`interfaces.json`（不含 `raw/`、`config/`、`backups/`、`logs/`、`reports/`）以只读流式导出至本地临时目录（校验副本 SHA-256 与生产一致），直接调用现有 `aion.cockpit.index._write_day_port_transitions` 生成预期记录，并对全部 16 列执行集合与逐列比对：

| 回放模式 | 范围 | 回放行数 | 生产行数 | 仅回放 | 仅生产 | 列差异 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 全量顺序回放（滚动快照，`0.4076 s`） | 全历史 142 个采集日期 | 743 | 743 | 0 | 0 | 0 | 一致 |
| 全量顺序回放 | `2026-12-26`–`2027-01-01` | 55 | 55 | 0 | 0 | 0 | 一致 |
| 全量顺序回放 | `2026-12-25`–`2027-01-02` | 62 | 62 | 0 | 0 | 0 | 一致 |
| 单日增量回放（`prev_port_snapshots=None`，磁盘回溯 `0.0066`–`0.0081 s/日`） | `2026-12-26`–`2027-01-01` | 55 | 55 | 0 | 0 | 0 | 一致 |
| 单日增量回放 | `2026-12-25`–`2027-01-02` | 62 | 62 | 0 | 0 | 0 | 一致 |

回放与生产在 `day`、`prev_day`、`device_id`、`port`、`transition_type`、`is_physical`、`prev_state`、`curr_state`、`prev_in_errors`、`curr_in_errors`、`delta_in_errors`、`prev_out_errors`、`curr_out_errors`、`delta_out_errors`、`counter_reset`、`partial_port_capture` 全部 16 列上 **100% 精确一致**。单日增量模式与全量顺序模式在 `2026-12-25`–`2027-01-02` 亦 62/62 一致。

## 5. 专项边界核验

### A. 50 行截断到全量采集切换（`2026-12-25` → `2026-12-26`）

- `2026-12-26` 共产生 9 条记录（6 台此前截断设备：`dev-07`、`dev-08`、`dev-11`、`dev-13`、`dev-15`、`dev-20`），含 7 条 `up_to_down` 与 2 条 `error_growth`。
- 全部 9 条均标记 `partial_port_capture = 1`、`is_physical = 1`，且均落在两日端口交集内；与原始 `2026-12-25` / `2026-12-26` 快照逐条核对状态与计数完全一致。
- `2026-12-26` 虚假 `new_port` = 0、虚假 `missing_port` = 0、非交集端口比较 = 0。
- 全历史所有 `partial_port_capture = 1` 记录中，`new_port` / `missing_port` 均为 0。

### B. 端口状态变化与跳日回溯

- 全历史观察到 `up_to_down`（293）、`down_to_up`（275）、`state_change`（2）、`error_growth`（172）、`counter_reset`（1）；`new_port` 与 `missing_port` 在全历史与 7 天窗口内均为 **未观察到**。
- 2 条 `state_change` 均为 `admin_down` 相关变化（`2026-08-19` `dev-09` `admin_down → down`、`2026-11-17` `dev-19` `admin_down → up`，均 `is_physical = 1`、`partial_port_capture = 1`），未误判为 `up_to_down`。
- 全历史存在 6 组非连续日跨度（20 个设备日记录：`2026-08-13`、`2026-08-17`、`2026-09-23`、`2026-10-08`、`2026-11-14`），逐一核对中间被跳过日期均缺失 `interfaces.json` 或 `basic` 非成功，未把采集缺失误判为 `down` 或 `missing_port`。

### C. 各厂商真实错误计数能力

| 厂商 | 设备数 | 全历史有效快照 | 计数核验结果 | `error_growing_ports` 状态（`2027-01-01`） |
| --- | --- | --- | --- | --- |
| Huawei | 11 | 1,384 | `2026-09-25`–`2027-01-02` 共 946/946 全部通过 7 列 `line` 与 `error_in_sum`/`error_out_sum` 交叉核验；早期 `2026-08-10`–`2026-09-24` 共 438 份缺汇总字段，未写入任何计数 | 11 台全部 `evaluated`（5 台检出 10 个增长端口） |
| H3C | 8 | 1,006 | 无 `error_in_sum`/`error_out_sum`，0 条单端口计数或 `error_growth` | 8 台全部 `counter_unavailable`（`per_port_counters_unavailable`） |
| DPtech | 3 | 375 | 无 `error_in_sum`/`error_out_sum`，0 条单端口计数或 `error_growth` | 3 台全部 `counter_unavailable`（`per_port_counters_unavailable`） |

- **全量日汇总对账**：`2026-12-27`–`2027-01-02` 全部 11 台 Huawei（77 个设备日），`error_in_sum` / `error_out_sum` 日增量与 `port_transitions` 非 `Eth-Trunk` 端口 `SUM(delta)` **77/77 精确相等，0 不一致**。
- **计数下降与 `counter_reset`**：全历史设备级 `error_in_sum` 下降共 3 次：
  - `dev-22`（`2026-12-14` → `2026-12-15`，`2,724 → 0`）：记录 1 条 `counter_reset`（`is_physical = 1`、`partial_port_capture = 1`、`delta_in_errors = NULL`、`counter_reset = 1`），无负数或虚假大增量。
  - `dev-02`（`2026-10-09` → `2026-10-10`，`2,847 → 2,397`）与 `dev-21`（`2026-10-09` → `2026-10-10`，`214 → 128`）：两日均为 `50/total` 截断采集，50 个共有端口的 `in_errors` 汇总均未变化（`906 → 906` 与 `172 → 172`，下降端口数 = 0），未把设备级总量变化虚构为共有端口重置。

### D. 物理端口分类与风险语义

- `2027-01-01` 原始端口前缀核对：Huawei `GigabitEthernet`/`XGigabitEthernet`/`40GE`/`Ethernet`/`MEth`、H3C `GE`/`XGE`/`FGE`/`HGE`/`MGE`/`M-GE`、DPtech `gige`/`tengige`/`hundredgige`/`meth` 均判 `is_physical = True`；`Vlanif`/`Vlan`/`vlan-if`、`Eth-Trunk`/`BAGG`/`BLAGG`/`RAGG`/`bond`、`LoopBack`/`Loop`/`InLoop`、`NULL`、`Aux`、`Virtual-if`、`Blade`、`REG`、`Tun`、`ppp` 均判 `is_physical = False`。
- `2026-12-26`–`2027-01-01` 每日存在 20 个 `admin_down` 端口（累计 140 端口日），全历史无任何 `admin_down` 被判为 `up_to_down`。
- 目标 7 天含 3 条逻辑接口变化（`2026-12-27` `dev-02` 2 条、`2027-01-01` `dev-07` 1 条），均 `is_physical = 0` 且已从 `newly_down_ports` / `flapping_ports` / `error_growing_ports` 排除（`2027-01-01` `newly_down_ports` 计 12，对应当日 12 条物理 `up_to_down`，排除 1 条逻辑 `up_to_down`）。
- 窗口内 `risk_facts` 仅含既有 `P1`（`active` 63）/ `P2`（`active` 153、`resolved` 57）风险码（`alarm_chassis_fail`、`alarm_optical_invalid`、`alarm_optical_rx_low`、`alarm_other`、`alarm_port_down`、`alarm_power_fault`、`env_fan_fault`）；`device_index.risk_level` 仅含 `NULL`（122）/ `P1`（36）/ `P2`（40）。未改变既有 P0–P3 语义。

## 6. API 与索引一致性验证

在本地两份独立临时数据根（一份含 `cockpit.sqlite` 走 `sqlite_v4`，一份移除 `cockpit.sqlite` 走 `disk_fallback`）上调用 `assemble_device_trend(..., days=30)`，对比全部 22 台设备的 `insights.ports`（忽略 `source` 引擎元数据）：

- `2026-12-26`：**22/22 精确一致**（0 差异）
- `2027-01-01`：**22/22 精确一致**（0 差异）
- `2027-01-02`：**22/22 精确一致**（0 差异）
- 全部输出 `signal_strength` 严格属于 `{"attention", "info"}`；`newly_down_ports`、`flapping_ports`、`error_growing_ports` 条目均满足 `is_physical = True`（0 违规项）。

`2027-01-01`（30 天窗口 `2026-12-03`–`2027-01-01`）真实汇总结果：

- `newly_down_ports`：12 个物理端口（7 台设备：`dev-07` 1、`dev-08` 3、`dev-09` 1、`dev-11` 2、`dev-12` 2、`dev-15` 2、`dev-20` 1）。
- `flapping_ports`（规则 `up_down_transitions_30d>=3`）：16 个物理端口（7 台设备：`dev-08` 3、`dev-11` 5、`dev-12` 1、`dev-13` 2、`dev-14` 1、`dev-15` 2、`dev-20` 2）。其中 15 个端口的 30 天窗口跨过 `2026-12-26` 前的截断日（`has_partial_capture = True`，仍为已确认交集端口 `up`/`down` 变化），1 个端口（`dev-14`）完全落在全量采集日。
- `error_growing_ports`：10 个物理端口（5 台 Huawei：`dev-02` 2、`dev-07` 2、`dev-11` 2、`dev-20` 1、`dev-21` 3）；其余 11 台（8 H3C + 3 DPtech）返回 `counter_unavailable`；`insufficient_data` 在 `2027-01-01` 为 0 台。
- `counter_reset_events`（30 天窗口）：1（`dev-22`）。
- `timeline`：176 条事件。

查询计划、存储与本地临时副本耗时（方向性参考，非生产 Windows/NTFS HTTP 端到端耗时）：

- `load_port_transitions_range(..., port=None)` 命中 `idx_port_transitions_dev_day`；带 `port=` 命中 `idx_port_transitions_dev_port_day`；`load_latest_valid_basic_day_before` 命中 `idx_device_metrics_dev_day`。
- `dbstat`（142 个索引日期 / 743 行）：表 `61,440 B` + 三个索引合计 `102,400 B` = **`163,840 B`（0.156 MiB）**。
- `load_port_transitions_range` 20 次中位 `0.097 ms`（最大 `0.179 ms`）；`assemble_device_trend`（22 台 `sqlite_v4`）中位 `5.855 ms`（最小 `2.946 ms`，最大 `8.594 ms`）。

## 7. 未覆盖事项与已知限制

- **未在真实生产数据中观察到的事件**：`new_port`、`missing_port` 在全历史 142 个采集日期内均未出现（0 行）；`state_change` 与 `counter_reset` 在全历史已观察并验证，但在 `2026-12-26`–`2027-01-01` 目标 7 天内未出现；`insufficient_data` 因全部 22 台设备在 30 天窗口均满 30 个有效采集日而未触发（均已有单元测试覆盖）。
- **临时副本范围**：本地副本未复制 `reports/`、`resources.json` 与 `environment.json`，仅验证 `insights.ports` 路径一致性与方向性耗时；未在生产 `aiom` 本机测 HTTP 端到端延迟。
- **`flapping_ports` 窗口说明**：当前 30 天窗口内 `dev-08`–`dev-20` 等设备仍含 `2026-12-25` 及之前的截断日；按设计交集内已确认的 `up`/`down` 变化计入统计并标记 `has_partial_capture = True`。
- **既有后续边界（不在 LAN-284 范围）**：`huawei_basic.py` 尚未输出显式结构化 `in_errors`/`out_errors` 字段（目前依赖 7 列 `line` 严格校验）；H3C / DPtech 单端口错误计数采集需另行评估。`docs/intelligence-ports.md` §7 已同步更新为 `PASS — 2027-01-02`。

## 8. 结论

- **最终结论：`PASS`**。生产 `cockpit.sqlite` v4 核验通过（前后 SHA-256 一致、0 异常），独立临时副本全量 142 个采集日期（743/743，`2026-08-10`–`2027-01-02`）与单日增量（62/62、`2026-12-26`–`2027-01-01` 55/55）逐列回放 **100% 精确一致**，50 行截断到全量边界、各厂商计数器能力、物理端口与 P0–P3 语义及 `sqlite_v4` / `disk_fallback` API 一致性（三日各 22/22）全部通过。
- **关闭状态**：未发现阻断性问题，PR #345（`852b3c6`）已合入 `main`，`LAN-284` 与父票 `LAN-272` 均已于 `2027-01-02` 在 Linear 关闭为 `Done`。
