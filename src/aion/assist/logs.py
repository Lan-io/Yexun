"""Second use case: log triage suggestions (LAN-193). Log level, pseudonymized on send.

Input: the last-24-hour log lines the standard profile already wrote
(``data/<day>/<id>/alarms.json`` ``recent_log_events``) that no existing
``aion.analysis.alarm_text`` rule recognises (``classify_kind == "other"``),
secrets masked, collapsed to one example per message pattern, capped. The cap is
a size budget (``INPUT_CHARS`` of serialized JSON, LAN-203): examples are taken
round-robin across devices, most frequent first, so every device keeps a share and
the prompt plus the model's thinking and answer (``ANSWER_TOKENS``) fit a 32k context. ``omitted``
says how many patterns did not fit.

Answer: groups of lines that look like the same kind of event, each with a short
label, the line ids it covers, up to three candidate keywords and a reason. The
model does not set levels and does not suppress or ignore anything: a person
reviews the suggestion and, if useful, turns it into an ``alarm_text`` rule by PR.

Checks on top of the common ones: every line id exists; every keyword occurs in at
least one of the group's own lines; the group's devices are exactly those lines'
devices. Kept answers get the example lines copied in from the input (program data,
not model text), so the reviewer sees what the suggestion is about.

Change the prompt or the schema only together with ``PROMPT_VERSION``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from aion.analysis.alarm_text import classify_kind
from aion.analysis.backup_continuity import mask_ciphers
from aion.assist.queue import Registered
from aion.assist.run import UseCase
from aion.assist.settings import DataLevel

NAME = "log_triage"
KEY = "day"
PROMPT_VERSION = "logs-v3"
MAX_PER_DEVICE = 8
MAX_LINES = 60
LINE_MAX = 240
# ~2 chars per token for log JSON: ~3.75k tokens of input. Staying under 7.5k chars trims per-line
# noise while keeping every device in the round-robin share, leaving room for ``ANSWER_TOKENS`` in 32k.
INPUT_CHARS = 7500
# Grouping is thinking-heavy: 16000 still ran out on 31-line multi-vendor days (LAN-267),
# and 2026-12-26/27 production passes took ~10k-14.7k tokens, so 24000 stays as the ceiling.
# Keep input + schema + ANSWER_TOKENS strictly below 32768 tokens.
ANSWER_TOKENS = 24000
# LAN-290: raise temperature on retries after ``max_tokens`` cutoffs to break deterministic
# thinking loops seen at temperature=0.2 (two identical ~6m52s cutoffs on 2026-12-28).
CUTOFF_RETRY_TEMPERATURES: tuple[float, ...] = (0.5, 0.7)
_GROUP_MAX = 8

SYSTEM_PROMPT = """你是网络运维值班助手。输入是一份 JSON：某一天各台网络设备近 24 小时的日志行里，现有告警规则都没识别出来的那部分（密文已遮挡，同一类消息只留一条样例，count 是这一类在当天出现的次数）。

请把看起来是同一类事件的日志行归成组，帮助人决定要不要为它写新的告警识别规则。用简体中文，按 JSON Schema 输出：
- summary：1 到 3 句话，概括这些未识别日志主要是哪几类。
- groups：最多 8 组。每组：
  - label：这一类事件的简短名称（例如「NTP 时钟源切换」）。
  - line_ids：属于这一组的日志行 id，照抄输入里的 id。
  - device_ids：这些日志行所在设备的 device_id，照抄输入。
  - keywords：最多 3 个候选关键词，必须是这些日志行里原样出现的字符串（区分不出就少给），用来写识别规则。
  - why：一句话说明为什么归成一类、值班人员可以留意什么。

硬性要求：
- 只根据输入里的日志内容归类，不要编造设备、端口、地址、次数或日志内容。
- 不要判断严重级别，不要建议忽略、压制或关闭任何告警，不要给任何配置命令。
- 看不出规律的日志可以不归组。
- omitted 是因篇幅没有发送的样例条数，不要猜测它们的内容。
- 思考时直接按日志模块和事件特征快速归组，不要逐条反复复核或重写草稿，确定分组后直接输出最终 JSON。"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "groups"],
    "properties": {
        "summary": {"type": "string", "maxLength": 300},
        "groups": {
            "type": "array",
            "maxItems": _GROUP_MAX,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label", "line_ids", "device_ids", "keywords", "why"],
                "properties": {
                    "label": {"type": "string", "maxLength": 40},
                    "line_ids": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 8}},
                    "device_ids": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 64}},
                    "keywords": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 60}},
                    "why": {"type": "string", "maxLength": 160},
                },
            },
        },
    },
}

# Leading timestamp variants (Huawei "Aug 14 2026 14:31:23+08:00", H3C "%Aug 14 14:31:23:123 2026",
# DPtech table "| 2026-08-16 00:00:01  |"), then digits, for one pattern per message.
_LEAD_TS = re.compile(r"^[|%\s]*(?:[A-Z][a-z]{2}\s+\d{1,2}\s+(?:\d{4}\s+)?|\d{4}-\d{2}-\d{2}\s+)\d{1,2}:\d{2}:\d{2}\S*\s*(?:\d{4}\s+)?\|?\s*")
_DIGITS = re.compile(r"\d+")


def pattern_of(line: str) -> str:
    """Message pattern for dedupe: no leading timestamp, digits as ``#``."""
    return _DIGITS.sub("#", _LEAD_TS.sub("", line)).strip()


def _read_alarms(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    events = data.get("recent_log_events")
    lines = events if isinstance(events, list) else data.get("recent_log_sample") or []
    return [str(s).strip() for s in lines if isinstance(s, str) and s.strip()] if isinstance(lines, list) else []


def log_input(root: Path, day: str, inventory: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Unrecognised log lines of ``day``, one example per pattern; None when there are none."""
    per_device: list[list[dict[str, Any]]] = []
    for dev in inventory:
        device_id = dev.get("id")
        if not isinstance(device_id, str) or dev.get("enabled", True) is False:
            continue
        lines = _read_alarms(Path(root) / "data" / day / device_id / "alarms.json")
        seen: dict[str, dict[str, Any]] = {}
        for line in lines:
            if classify_kind(line) != "other":
                continue
            masked = mask_ciphers(line)[:LINE_MAX]
            key = pattern_of(masked)
            if key in seen:
                seen[key]["count"] += 1
            elif len(seen) < MAX_PER_DEVICE:
                seen[key] = {
                    "device_id": device_id,
                    "hostname": str(dev.get("hostname") or device_id),
                    "vendor": str(dev.get("vendor") or ""),
                    "count": 1,
                    "text": masked,
                }
        if seen:
            per_device.append(sorted(seen.values(), key=lambda r: -int(r["count"])))
    total = sum(len(group) for group in per_device)
    if not total:
        return None
    rows = _within_budget(per_device)
    for i, row in enumerate(rows, 1):
        row["id"] = f"L{i}"
    return {"date": day, "omitted": total - len(rows), "lines": rows}


def _within_budget(per_device: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Round-robin over devices (most frequent pattern first) until ``INPUT_CHARS`` or ``MAX_LINES``."""
    rows: list[dict[str, Any]] = []
    used = len('{"date": "YYYY-MM-DD", "omitted": 000, "lines": []}')
    for rank in range(MAX_PER_DEVICE):
        for group in per_device:
            if rank >= len(group) or len(rows) >= MAX_LINES:
                continue
            row = group[rank]
            size = len(json.dumps({**row, "id": f"L{len(rows) + 1}"}, ensure_ascii=False)) + 2
            if used + size > INPUT_CHARS:
                return rows
            rows.append(row)
            used += size
    return rows


def check_answer(answer: dict[str, Any], model_input: Any) -> list[str]:
    lines = {row["id"]: row for row in model_input.get("lines") or []}
    errors: list[str] = []
    for gi, group in enumerate(answer.get("groups") or []):
        where = f"$.groups[{gi}]"
        ids = group.get("line_ids") or []
        if not ids:
            errors.append(f"{where}: no line ids")
            continue
        unknown = [i for i in ids if i not in lines]
        if unknown:
            errors.append(f"{where}: unknown line ids {unknown[:3]}")
            continue
        texts = [str(lines[i]["text"]).lower() for i in ids]
        for kw in group.get("keywords") or []:
            if not kw.strip() or not any(kw.strip().lower() in t for t in texts):
                errors.append(f"{where}: keyword not in its lines: {kw[:40]!r}")
        devices = {str(lines[i]["device_id"]) for i in ids}
        if set(group.get("device_ids") or []) != devices:
            errors.append(f"{where}: device_ids do not match its lines")
    return errors


def annotate(answer: dict[str, Any], model_input: Any) -> dict[str, Any]:
    """Copy each group's example lines (from the input) into the kept answer."""
    lines = {row["id"]: row for row in model_input.get("lines") or []}
    out = dict(answer)
    groups = []
    for group in answer.get("groups") or []:
        g = dict(group)
        g["examples"] = [
            {"device_id": lines[i]["device_id"], "count": lines[i].get("count"), "text": lines[i]["text"]}
            for i in group.get("line_ids") or []
            if i in lines
        ][:5]
        groups.append(g)
    out["groups"] = groups
    out["line_total"] = len(lines)
    return out


USE_CASE = UseCase(
    name=NAME,
    level=DataLevel.LOG,
    prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT,
    answer_schema=ANSWER_SCHEMA,
    max_tokens=ANSWER_TOKENS,
    temperature=0.2,
    cutoff_retry_temperatures=CUTOFF_RETRY_TEMPERATURES,
    extra_check=check_answer,
    annotate=annotate,
)


def build(root: Path, day: str, inventory: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """Queue builder: one input per day once the standard profile wrote log lines."""
    data = log_input(root, day, inventory)
    return [(KEY, data)] if data is not None else []


REGISTERED = Registered(USE_CASE, build)
