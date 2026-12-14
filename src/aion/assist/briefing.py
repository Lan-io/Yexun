"""First use case: briefing summary (LAN-192). Summary level, no configuration.

Input: the figures ``analysis.json`` already holds for one day (risk level, counts,
health rate, the top risks with their trend, the busiest devices, the backup
summary). Nothing is recomputed and nothing is added: the model only puts the
day into words. Management addresses are left out; hostnames stay (they are
pseudonymized at send time for hosts that do not take real names).

Answer: a short Chinese summary, up to five devices worth a look, and up to five
read-only commands to check them. The checks in ``aion.assist.check`` hold every
number, device and command to the input and the read-only rule.

Change the prompt or the schema only together with ``PROMPT_VERSION``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aion.assist.queue import Registered
from aion.assist.run import UseCase
from aion.assist.settings import DataLevel

NAME = "briefing"
KEY = "day"
PROMPT_VERSION = "briefing-v1"
MAX_RISKS = 12
MAX_TOP = 3
_SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

SYSTEM_PROMPT = """你是网络运维值班助手。输入是一份 JSON：某一天全网设备只读巡检后，由规则引擎算好的结果（风险等级、计数、健康设备率、风险条目及其趋势、资源占用最高的设备、配置备份摘要）。

请写一段给值班人员看的晨间摘要，用简体中文，按 JSON Schema 输出：
- summary：2 到 4 句话，先说整体情况，再说最值得关注的问题。只陈述输入里有的事实。
- focus：最多 5 台值得看一眼的设备。device_id 必须照抄输入里的 device_id，note 用一句话说明原因。没有就给空数组。
- commands：最多 5 条帮助核实问题的只读查看命令。Huawei、H3C 设备只用 display 开头的命令，DPtech 设备只用 show 开头的命令，单行，不带管道、分号或重定向。device_id 必须照抄输入。没有把握就给空数组。

硬性要求：
- 只用输入里出现过的数字，不要自己计算新数字（不要相减、求和、算百分比）。
- 不要编造设备、端口、地址或告警。
- 不要给任何配置命令或修改建议（不要 system-view、undo、save、reset、reboot、configure 等）。
- 风险等级以输入为准，不要改判。
- 设备用输入里的 hostname 称呼。"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "focus", "commands"],
    "properties": {
        "summary": {"type": "string", "maxLength": 400},
        "focus": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["device_id", "note"],
                "properties": {
                    "device_id": {"type": "string", "maxLength": 64},
                    "note": {"type": "string", "maxLength": 120},
                },
            },
        },
        "commands": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["device_id", "command"],
                "properties": {
                    "device_id": {"type": "string", "maxLength": 64},
                    "command": {"type": "string", "maxLength": 120},
                },
            },
        },
    },
}

USE_CASE = UseCase(
    name=NAME,
    level=DataLevel.SUMMARY,
    prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT,
    answer_schema=ANSWER_SCHEMA,
    max_tokens=6000,  # thinking models spend ~2k tokens before the answer (LAN-192 eval)
    temperature=0.2,
)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: row[k] for k in keys if row.get(k) not in (None, "")}


def briefing_input(analysis: dict[str, Any]) -> dict[str, Any]:
    """The minimal summary-level view of one ``analysis.json``."""
    counts = _dict(analysis.get("counts"))
    trend = _dict(analysis.get("trend"))
    profiles = _dict(analysis.get("profiles"))

    risks_raw = [r for r in analysis.get("risks") or [] if isinstance(r, dict)]
    risks_raw.sort(key=lambda r: (_SEVERITY_ORDER.get(str(r.get("severity")), 9), str(r.get("device_id"))))
    risks = [
        _pick(r, ("device_id", "hostname", "vendor", "role", "severity", "problem", "trend_label", "consecutive_days"))
        for r in risks_raw[:MAX_RISKS]
    ]

    def top(rows: Any) -> list[dict[str, Any]]:
        return [_pick(r, ("device_id", "hostname", "value")) for r in (rows or [])[:MAX_TOP] if isinstance(r, dict)]

    collection = {
        name: _pick(p, ("eligible", "succeeded", "failed", "skipped", "incomplete"))
        for name, p in profiles.items()
        if isinstance(p, dict) and p.get("present")
    }
    out: dict[str, Any] = {
        "date": analysis.get("date"),
        "risk_level": analysis.get("risk_level"),
        "inventory_total": analysis.get("inventory_total"),
        "inspected_count": analysis.get("inspected_count"),
        "healthy_devices": analysis.get("healthy_devices"),
        "healthy_rate_percent": analysis.get("healthy_rate"),
        "collection": collection,
        "counts": {k: v for k, v in counts.items() if isinstance(v, int)},
        "risk_total": len(risks_raw),
        "risks": risks,
        "trend": trend.get("counts") if trend.get("available") else None,
        "top_cpu_percent": top(analysis.get("top_cpu")),
        "top_memory_percent": top(analysis.get("top_memory")),
        "backup_summary": analysis.get("backup_summary") or "",
    }
    return {k: v for k, v in out.items() if v is not None}


def build(root: Path, day: str, _inventory: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """Queue builder: one input per day, once ``reports/<day>/analysis.json`` exists."""
    path = Path(root) / "reports" / day / "analysis.json"
    if not path.is_file():
        return []
    analysis = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(analysis, dict) or analysis.get("date") != day:
        return []
    return [(KEY, briefing_input(analysis))]


REGISTERED = Registered(USE_CASE, build)
