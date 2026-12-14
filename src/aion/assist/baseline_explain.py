"""Baseline non-compliance explanation (LAN-195). Config level: only hosts that declare it.

Whether a device is compliant is decided by the deterministic rules of LAN-194
(``config/baseline-rules.yaml``, ``aion.analysis.config_baseline``); the model only
explains, in plain words, why a rule matters for the devices that hit it. Input, one
per day: per rule that hit, the rule's title and note, the device ids and up to three
redacted example lines (or none, for "missing" rules). Never a whole config.

Answer: a summary and, per rule, a short explanation. No severity, no remediation
config, no commands, no judgement of whose responsibility it is. Checks on top of the
common ones: every rule id was in the input, once; the wording checks shared with
``config_change``. Kept answers get each rule's title and device ids copied in from the
input (program data).

Until a host that accepts the config level is current, the queue does not even build
this input. Change the prompt or schema only together with ``PROMPT_VERSION``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from aion.analysis.backup_continuity import SENSITIVE_SNIPPET_PLACEHOLDER
from aion.analysis.config_baseline import Rule, check_config, covered_vendors, load_rules
from aion.assist.config_change import wording_errors
from aion.assist.configs import latest_backup
from aion.assist.queue import Registered
from aion.assist.run import UseCase
from aion.assist.settings import DataLevel
from aion.config import PROJECT_ROOT, ConfigError

NAME = "baseline_explain"
KEY = "day"
PROMPT_VERSION = "baseline-explain-v1"
MAX_EXAMPLES = 3
MAX_DEVICES_PER_RULE = 40

SYSTEM_PROMPT = """你是网络运维值班助手。输入是一份 JSON：按确定性基线规则检查各台网络设备已备份的运行配置后，命中（不合规）的规则清单。每条有 id、rule_id、规则标题 title、规则说明 why、命中的设备 device_ids，以及最多 3 行命中的配置样例 examples（已遮挡；「缺少某项配置」类规则没有样例）。合不合规已经由规则判定，你不需要也不能改变判定。

请用简体中文，按 JSON Schema 输出：
- summary：1 到 3 句话，概括这批不合规项主要集中在哪些方面。
- explanations：每条命中的规则一条：
  - rule_id：照抄输入里的 rule_id。
  - explanation：2 到 3 句话，向值班人员解释这条为什么值得关注、可能带来什么风险。

硬性要求：
- 只根据输入解释，不要编造设备、地址、数字或配置内容。
- 不要给出任何整改命令、配置片段或操作步骤，不要判断严重级别。
- 不要判断是谁配置的、是谁的责任或过错，不要评价集成商、厂商或任何人。"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "explanations"],
    "properties": {
        "summary": {"type": "string", "maxLength": 300},
        "explanations": {
            "type": "array",
            "maxItems": 16,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["rule_id", "explanation"],
                "properties": {
                    "rule_id": {"type": "string", "maxLength": 48},
                    "explanation": {"type": "string", "maxLength": 240},
                },
            },
        },
    },
}


def baseline_input(
    root: Path, day: str, inventory: list[dict[str, Any]], *, rules: list[Rule] | None = None
) -> dict[str, Any] | None:
    """Hits of the day grouped by rule, or None when nothing hit (or no rules)."""
    try:
        active = rules if rules is not None else load_rules(PROJECT_ROOT)
    except ConfigError:
        return None
    covered = covered_vendors(active)
    when = date.fromisoformat(day)
    by_rule: dict[str, dict[str, Any]] = {}
    for device in inventory:
        if not isinstance(device, dict) or not device.get("id"):
            continue
        vendor = str(device.get("vendor") or "")
        if vendor not in covered:
            continue
        found = latest_backup(root, when, str(device["id"]))
        if found is None:
            continue
        for hit in check_config(found[1], vendor, active):
            entry = by_rule.setdefault(hit.rule_id, {"device_ids": [], "examples": []})
            if len(entry["device_ids"]) < MAX_DEVICES_PER_RULE:
                entry["device_ids"].append(str(device["id"]))
            for line in hit.lines:
                if line == SENSITIVE_SNIPPET_PLACEHOLDER:  # nothing to explain from
                    continue
                if len(entry["examples"]) < MAX_EXAMPLES and line not in entry["examples"]:
                    entry["examples"].append(line)
    if not by_rule:
        return None
    items = []
    for i, rule in enumerate((r for r in active if r.id in by_rule), start=1):
        entry = by_rule[rule.id]
        items.append(
            {
                "id": f"B{i}",
                "rule_id": rule.id,
                "title": rule.title,
                "why": rule.why,
                "device_ids": entry["device_ids"],
                "examples": entry["examples"],
            }
        )
    return {"date": day, "rules": items}


def check_answer(answer: dict[str, Any], model_input: Any) -> list[str]:
    known = {r["rule_id"] for r in model_input.get("rules") or []}
    errors: list[str] = []
    seen: set[str] = set()
    for i, item in enumerate(answer.get("explanations") or []):
        rid = str(item.get("rule_id") or "")
        if rid not in known:
            errors.append(f"$.explanations[{i}]: rule not in the input: {rid[:40]!r}")
        elif rid in seen:
            errors.append(f"$.explanations[{i}]: rule explained twice: {rid}")
        seen.add(rid)
    texts = [("$.summary", str(answer.get("summary") or ""))]
    texts += [
        (f"$.explanations[{i}].explanation", str(e.get("explanation") or ""))
        for i, e in enumerate(answer.get("explanations") or [])
    ]
    return errors + wording_errors(texts, model_input)


def annotate(answer: dict[str, Any], model_input: Any) -> dict[str, Any]:
    """Copy each rule's title and device ids (from the input) into the kept answer."""
    rules = {r["rule_id"]: r for r in model_input.get("rules") or []}
    out = dict(answer)
    out["explanations"] = [
        {**e, "title": rules[e["rule_id"]]["title"], "device_ids": list(rules[e["rule_id"]]["device_ids"])}
        for e in answer.get("explanations") or []
        if e.get("rule_id") in rules
    ]
    out["rule_total"] = len(rules)
    return out


USE_CASE = UseCase(
    name=NAME,
    level=DataLevel.CONFIG,
    prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT,
    answer_schema=ANSWER_SCHEMA,
    max_tokens=6000,
    temperature=0.2,
    extra_check=check_answer,
    annotate=annotate,
)


def build(root: Path, day: str, inventory: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """Queue builder: one input per day when any baseline rule hit."""
    data = baseline_input(root, day, inventory)
    return [(KEY, data)] if data is not None else []


REGISTERED = Registered(USE_CASE, build)
