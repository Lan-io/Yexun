# Parse Diagnostics — SectionDiag（LAN-281）

**单一事实源**：三厂商（Huawei / H3C / DPtech）`basic` 与 `standard` 共六个解析器的分节诊断旁路协议。实现见 `src/aion/parsers/diagnostics.py`。

## 文件位置与写入边界

- 输出路径：`data/YYYY-MM-DD/<device-id>/parse_diagnostics_<profile>.json`（`basic` 与 `standard` 互不覆盖）。
- 写入方式：复用 `aion.storage.write_json` 同目录临时文件 + `os.replace` 原子写入。
- 错误隔离：旁路写入失败（`OSError` / `UnicodeError`）不影响已成功写入的业务 JSON、配置备份或 `CollectResult.success`。
- 业务兼容：诊断通过可选关键字参数 `diagnostics: list[SectionDiag] | None = None` 收集，不向现有业务 JSON 注入任何字段，也不改变解析返回值。

## 顶层文档结构

```json
{
  "schema_version": 1,
  "device_id": "dev-01",
  "vendor": "DPtech",
  "profile": "basic",
  "collection_date": "2026-12-30",
  "sections": [
    {
      "section": "interfaces",
      "status": "parse_partial",
      "inputs": ["interface_status", "interface_brief"],
      "candidate_lines": 54,
      "parsed_lines": 52,
      "unknown_lines": 1,
      "unknown_tokens": ["backspace_residual", "declared_count_mismatch"],
      "declared_count": 54,
      "parsed_count": 52,
      "fallback_fields": [],
      "notes": ["backspace_residual_dropped", "declared_count_mismatch"]
    }
  ]
}
```

## SectionDiag 字段契约

| 字段 | 类型 | 可空 | 含义 |
| --- | --- | --- | --- |
| `section` | `str` | 否 | 分节标识（`^[a-z][a-z0-9_]{0,63}$`） |
| `status` | `DiagStatus` | 否 | 仅允许 5 个枚举值（见下节） |
| `inputs` | `list[str]` | 否 | 该分节对应的逻辑命令名列表 |
| `candidate_lines` | `int` | 否 | 参与解析或归类的候选行数（非负） |
| `parsed_lines` | `int` | 否 | 成功解析的行数（`<= candidate_lines`） |
| `unknown_lines` | `int` | 否 | 未识别行、退格残余或无效时间戳行数（`<= candidate_lines`） |
| `unknown_tokens` | `list[str]` | 否 | 受控枚举标签（去重，最多 16 项） |
| `declared_count` | `int \| null` | 是 | 设备原文显式声明且与当前输出条数同口径的总数（如 DPtech `The number of ports: N`） |
| `parsed_count` | `int \| null` | 是 | 实际产出的结构化条目或字段计数 |
| `fallback_fields` | `list[str]` | 否 | 发生回退的字段名或分节名（严禁记录实际值） |
| `notes` | `list[str]` | 否 | 受控诊断说明标签（去重，最多 16 项） |

`declared_count` 不跨口径填数：不会拿 `logbuffer` 的总缓冲条数（`Current messages`）与 `size 50` 采样条数比较，也不会拿 H3C S9810 单个风扇框的 `Fan number` 与混合 `TRAY`/`FAN` 列表比较。

## 分节状态与归因规则

| 状态 | 判定条件 |
| --- | --- |
| `ok` | 必要结构解析成功，无未识别行，无声明数不一致，无上游截断 |
| `field_missing` | 明确可选字段缺失或设备返回合法空信息提示（如 `There is no power information`） |
| `parse_partial` | 部分解析成功但存在未识别行、局部时间戳失败、退格残余、声明数不一致或上游 `truncated: true` |
| `parse_failed` | 命令层确实返回了有效输出，但必需结构失配或非目标表导致无法解析（绝不降级为 `field_missing`） |
| `not_evaluated` | 上游未采集、命令失败、`confirmed_unsupported`、`rejected_unconfirmed`、厂商无对应命令或原文本为空/拒绝 |

命令层与解析层严格分离：`reconcile_section_diagnostics()` 对照 LAN-280 的 `meta_<profile>.json` 归因，保证任何上游未采集、SSH 失败或 CLI 拒绝都不会被标记为 `parse_failed`。

## 受控枚举与隐私边界

构造 `SectionDiag` 时强制校验，从结构上杜绝原始日志行、CLI 正文、IP、主机名、MAC、序列号、端口描述、凭据和异常原文落盘：

- `unknown_tokens`（上限 16）：`unrecognized_interface_row`、`unknown_interface_state`、`backspace_residual`、`unrecognized_cpu_line`、`unrecognized_memory_line`、`unrecognized_identity_line`、`unrecognized_stack_line`、`unrecognized_power_line`、`unrecognized_fan_line`、`unrecognized_temp_line`、`unrecognized_alarm_line`、`unrecognized_alarm_severity`、`unrecognized_log_line`、`unrecognized_trap_line`、`invalid_log_timestamp`、`invalid_trap_timestamp`、`unrecognized_clock_line`、`unrecognized_ntp_state`、`non_table_output`、`unparsed_table_rows`、`declared_count_mismatch`、`truncated_block`。
- `notes`（上限 16）：`upstream_not_collected`、`upstream_command_failed`、`upstream_confirmed_unsupported`、`upstream_rejected_unconfirmed`、`upstream_truncated`、`upstream_blank_output`、`upstream_partial_inputs`、`valid_empty_response`、`explicit_no_alarm`、`explicit_no_info`、`no_alarm_command_for_vendor`、`optional_field_missing`、`required_structure_missing`、`declared_count_mismatch`、`backspace_residual_dropped`、`partial_timestamp_parse`、`timestamps_unparseable`、`unrecognized_lines_present`、`fallback_source_used`、`inventory_fallback`、`non_table_output`、`unparsed_table_rows`、`cli_reject_in_raw`、`standalone_no_stack`。
- Demo 脱敏（`src/aion/demo/sanitize.py`）：仅对符合 `SectionDiag` 结构的对象按上述白名单过滤并保留 `notes` / `unknown_tokens` / `fallback_fields`，非白名单字符串一律剥离；清单等其他对象的 `notes` 仍照常整键删除。

## 六个解析器覆盖矩阵

| 厂商 | profile | 分节 | 重点埋点 |
| --- | --- | --- | --- |
| Huawei | `basic` | `identity`, `cpu`, `memory`, `interfaces` | `SoftWare Version` / `uptime` / `version` ESN 回退、inventory `hostname` 回退、接口异常状态行 |
| H3C | `basic` | `identity`, `cpu`, `memory`, `interfaces` | `brief_interface` 回退、`memory_using_percent` 推算回退、接口异常状态行 |
| DPtech | `basic` | `identity`, `cpu`, `memory`, `interfaces` | `The number of ports` 声明数核对、`\x08` 退格残余、`interface_brief` 回退 |
| Huawei | `standard` | `stack`, `power`, `fans`, `temperature`, `alarms`, `traps`, `logs`, `clock`, `ntp` | `health` 温度回退、`ntp_service` 回退、活跃告警级别校验、trap/log 局部时间戳 |
| H3C | `standard` | `stack`, `power`, `fans`, `temperature`, `alarms`, `logs`, `clock`, `ntp` | `irf` / `power_supply` / `ntp_service` 回退、多行块截断、告警非表/未解析行、log 局部时间戳 |
| DPtech | `standard` | `stack`, `power`, `fans`, `temperature`, `alarms`, `logs`, `clock`, `ntp` | `environment` 按子节切分回退、`\x08` 退格残余、无独立告警标记、syslog 局部时间戳 |
