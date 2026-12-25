"""Fault guidance cards (LAN-199). Summary level, pseudonymized on send.

Input, one queue item per risk row of the day's ``analysis.json`` (worst first, at
most ``MAX_RISKS``): what the rule engine already wrote about that one risk, plus the
device model from the inventory. No hostname, no management address, no alarm raw
text, no configuration. Nothing is recomputed.

Answer: possible causes, troubleshooting steps and up to five read-only commands for
that device. The model does not change the risk level, does not run anything and does
not suggest changes: every command passes the read-only rule (``aion.assist.check``),
and the steps must not ask to restart, reset, delete or change configuration.

The queue key is ``<device_id>_<code>`` (sanitized); the risk input carries no date,
so an unchanged risk is explained once and the cockpit shows that answer on later days
too (``aion.cockpit.assist_view`` repeats the key rule; a test keeps them equal).

Change the prompt or the schema only together with ``PROMPT_VERSION``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from aion.assist.queue import Registered
from aion.assist.run import UseCase
from aion.assist.settings import DataLevel

NAME = "fault_guide"
PROMPT_VERSION = "fault-guide-v2"
MAX_RISKS = 10
MAX_PORTS = 8
_SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")  # same as the queue's item id rule

# Steps are advice for a person; they may say "check on site", never change the device.
ACTION_WORDS = ("重启", "复位", "重置", "下发", "删除", "格式化", "修改配置", "更改配置", "回退配置", "清除配置")
# Causes may state factual root causes (e.g. peer rebooted), never advise changing the device.
_CAUSE_ADVICE = re.compile(
    r"(?:建议|可以|尝试|需要|请|应|手动|执行|进行|通过)[^，。；！？\n]{0,6}("
    + "|".join(re.escape(w) for w in ACTION_WORDS)
    + r")"
)

SYSTEM_PROMPT = """你是网络运维值班助手。输入是一份 JSON：某台网络设备当天只读巡检后，规则引擎给出的一条风险项（风险级别 severity、风险代码 code、问题 problem、影响 impact、规则建议 recommendation，以及设备厂商 vendor、型号 model、角色 role，可能还有相关端口 ports）。

请给值班人员写一张「故障指导」卡片，用简体中文，按 JSON Schema 输出：
- causes：1 到 4 条可能原因，每条一句话，从最常见的写起；只描述客观故障成因，不要写处置建议。
- steps：1 到 5 条排查步骤，按先后顺序，每条一句话。只写查看、核对、现场检查之类的动作。
- commands：最多 5 条帮助排查的只读查看命令，device_id 必须照抄输入里的 device_id。Huawei、H3C 设备只用 display 开头的命令，DPtech 设备只用 show 开头的命令；单行，不带管道、分号或重定向。没有把握就给空数组。

硬性要求：
- 只用输入里出现过的数字（包括端口号、槽位号、阈值），不要自己算新数字，不要编造端口、槽位、地址或告警。
- 不要给任何配置命令或会改变设备状态的建议：不要 system-view、undo、save、reset、reboot，不要建议重启、复位、删除、下发或修改配置。
- 风险级别以输入为准，不要改判，也不要建议忽略或压制这条风险。"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["causes", "steps", "commands"],
    "properties": {
        "causes": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 120}},
        "steps": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 160}},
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


def risk_key(device_id: str, code: str) -> str:
    """Queue key of one risk row (``aion.cockpit.assist_view`` repeats this rule)."""
    return _SAFE.sub("_", f"{device_id}_{code}")[:100]


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def risk_input(row: dict[str, Any], device: dict[str, Any]) -> dict[str, Any]:
    """Summary-level view of one risk row; no hostname, address or raw alarm text."""
    out: dict[str, Any] = {
        "device_id": row.get("device_id"),
        "vendor": _text(row.get("vendor")) or _text(device.get("vendor")),
        "model": _text(device.get("model")),
        "role": _text(row.get("role")) or _text(device.get("role")),
        "severity": row.get("severity"),
        "code": row.get("code"),
        "problem": _text(row.get("problem")),
        "impact": _text(row.get("impact")),
        "recommendation": _text(row.get("recommendation")),
        "alarm_kind": _text(row.get("alarm_kind")),
        "native_level": _text(row.get("native_level")),
    }
    ports = row.get("ports")
    if isinstance(ports, list):
        names = [p.strip() for p in ports if isinstance(p, str) and p.strip()][:MAX_PORTS]
        if names:
            out["ports"] = names
    return {k: v for k, v in out.items() if v is not None}


def fault_inputs(analysis: dict[str, Any], inventory: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """``(key, input)`` per risk row, worst first, one per ``device_id`` + ``code``, capped."""
    devices = {str(d["id"]): d for d in inventory if isinstance(d, dict) and isinstance(d.get("id"), str)}
    rows = [
        r
        for r in analysis.get("risks") or []
        if isinstance(r, dict)
        and str(r.get("device_id")) in devices
        and isinstance(r.get("code"), str)
        and r.get("severity") in _SEVERITY_ORDER
    ]
    rows.sort(key=lambda r: (_SEVERITY_ORDER[str(r["severity"])], str(r["device_id"]), str(r["code"])))
    out: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    for row in rows:
        key = risk_key(str(row["device_id"]), str(row["code"]))
        if key in seen:
            continue
        seen.add(key)
        out.append((key, risk_input(row, devices[str(row["device_id"])])))
        if len(out) >= MAX_RISKS:
            break
    return out


def check_answer(answer: dict[str, Any], model_input: Any) -> list[str]:
    errors: list[str] = []
    if not answer.get("causes"):
        errors.append("$.causes: empty")
    if not answer.get("steps"):
        errors.append("$.steps: empty")
    device_id = model_input.get("device_id")
    for i, cmd in enumerate(answer.get("commands") or []):
        if isinstance(cmd, dict) and cmd.get("device_id") != device_id:
            errors.append(f"$.commands[{i}]: not the risk's device")
    for i, text in enumerate(answer.get("causes") or []):
        if not isinstance(text, str):
            continue
        found = _CAUSE_ADVICE.search(text)
        if found:
            errors.append(f"$.causes[{i}]: suggests a change ({found.group(1)})")
    for i, text in enumerate(answer.get("steps") or []):
        if not isinstance(text, str):
            continue
        for word in ACTION_WORDS:
            if word in text:
                errors.append(f"$.steps[{i}]: suggests a change ({word})")
                break
    return errors


def annotate(answer: dict[str, Any], model_input: Any) -> dict[str, Any]:
    """Copy the risk identity (program data) into the kept answer."""
    out = dict(answer)
    out["risk"] = {k: model_input.get(k) for k in ("device_id", "code", "severity", "problem") if k in model_input}
    return out


USE_CASE = UseCase(
    name=NAME,
    level=DataLevel.SUMMARY,
    prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT,
    answer_schema=ANSWER_SCHEMA,
    max_tokens=6000,  # thinking models, as for the briefing (LAN-192)
    temperature=0.2,
    extra_check=check_answer,
    annotate=annotate,
)


def build(root: Path, day: str, inventory: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """Queue builder: one input per risk row once ``reports/<day>/analysis.json`` exists."""
    path = Path(root) / "reports" / day / "analysis.json"
    if not path.is_file():
        return []
    analysis = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(analysis, dict) or analysis.get("date") != day:
        return []
    return list(fault_inputs(analysis, inventory))


# The evaluation set runs the three worst risks of each day (aion.assist.evaluate).
REGISTERED = Registered(USE_CASE, build, eval_entries=3)
