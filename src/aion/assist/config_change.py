"""Config change explanation (LAN-195). Config level: only hosts that declare it.

Input, one per device and change day: the masked, redacted line diff against the
previous stored backup (``aion.analysis.config_diff``, the same lines the cockpit diff
shows), each hunk tagged with the section header it sits under. Never the whole file:
at most ``MAX_LINES`` diff lines with one line of context.

Answer: a short summary and, per change, the hunk ids it covers, what changed and what
it may affect. The model states what changed; it does not judge whose fault or
responsibility it was (integrator, vendor or anyone else), gives no commands and no
config. Checks on top of the common ones: hunk ids exist; no blame wording; no
config-command shapes. Kept answers get each change's sections copied in from the
input (program data).

Until a host that accepts the config level is current, the queue does not even build
these inputs (``queue.run_once``). Change the prompt or schema only together with
``PROMPT_VERSION``.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from aion.analysis.backup_continuity import normalize_backup_text
from aion.analysis.config_diff import diff_config_text
from aion.assist.configs import GLOBAL_SECTION, backup_text, previous_backup, section_headers
from aion.assist.queue import Registered
from aion.assist.run import UseCase
from aion.assist.settings import DataLevel

NAME = "config_change"
PROMPT_VERSION = "config-change-v2"
MAX_LINES = 120
MAX_DEVICES = 30
_CHANGE_MAX = 8

# Wording that would assign fault or responsibility; the model only says what changed.
BLAME_WORDS = ("责任", "集成商", "过错", "过失", "失误", "甩锅", "背锅", "违规操作", "追责")
# Shapes of device commands or config to paste; explanations never carry them. A marker
# that also occurs in the input (e.g. a diff line "undo telnet server enable") may be quoted.
COMMAND_MARKERS = ("undo ", "system-view", "\n", "`")

SYSTEM_PROMPT = """你是网络运维值班助手。输入是一份 JSON：某台网络设备当天的配置备份与上一份备份之间的逐行差异（不是整份配置；密文已遮挡，可能含凭据的行已整行隐藏为「敏感配置行已隐藏」）。hunks 里每一段有 id、所在段落标题 section，lines 里 op 为 "+" 是新增行、"-" 是删除行、" " 是上下文。

请用简体中文，按 JSON Schema 输出，帮值班人员看懂这次改了什么：
- summary：1 到 3 句话，概括这次配置变化。
- changes：最多 8 条。每条：
  - hunk_ids：这条说明覆盖的差异段 id，照抄输入里的 id。
  - what：一句话说清改了什么（新增 / 删除 / 修改了哪一项）。
  - impact：一句话说明可能影响什么（例如哪些地址段的访问、哪个端口、哪条路由）；看不出来就写「从差异本身看不出影响范围」。

硬性要求：
- 只陈述差异里能看到的事实，不要编造设备、端口、地址、数字或配置内容。
- 地址、掩码、编号等数字只照抄差异里原样出现的写法，不要换算（例如不要把 255.255.255.0 写成 /24），也不要自己数行数。
- 不要判断是谁改的、是否合规、是谁的责任或过错，不要评价集成商、厂商或任何人。
- 不要给出任何命令或配置片段，不要建议回退或修改。"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "changes"],
    "properties": {
        "summary": {"type": "string", "maxLength": 300},
        "changes": {
            "type": "array",
            "maxItems": _CHANGE_MAX,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["hunk_ids", "what", "impact"],
                "properties": {
                    "hunk_ids": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 8}},
                    "what": {"type": "string", "maxLength": 200},
                    "impact": {"type": "string", "maxLength": 200},
                },
            },
        },
    },
}


def device_input(root: Path, day: str, device: dict[str, Any]) -> dict[str, Any] | None:
    """Diff input for one device on ``day``, or None (no backup, first backup, no change)."""
    device_id = str(device.get("id") or "")
    when = date.fromisoformat(day)
    current = backup_text(root, when, device_id)
    if current is None:
        return None
    found = previous_backup(root, when, device_id)
    if found is None:
        return None
    prev_day, previous = found
    if normalize_backup_text(previous) == normalize_backup_text(current):
        return None
    diff = diff_config_text(previous, current, context=1, max_lines=MAX_LINES)
    if not diff["hunks"]:
        return None
    new_headers = section_headers(current)
    old_headers = section_headers(previous)
    hunks: list[dict[str, Any]] = []
    for i, hunk in enumerate(diff["hunks"], start=1):
        first = next((ln for ln in hunk["lines"] if ln["op"] != " "), hunk["lines"][0])
        if first.get("new_no"):
            section = new_headers.get(int(first["new_no"]), GLOBAL_SECTION)
        else:
            section = old_headers.get(int(first.get("old_no") or 0), GLOBAL_SECTION)
        hunks.append(
            {
                "id": f"H{i}",
                "section": section,
                "lines": [{"op": ln["op"], "text": ln["text"]} for ln in hunk["lines"]],
            }
        )
    return {
        "date": day,
        "previous_date": prev_day.isoformat(),
        "device_id": device_id,
        "hostname": str(device.get("hostname") or device_id),
        "vendor": str(device.get("vendor") or ""),
        "added": diff["added"],
        "removed": diff["removed"],
        "truncated": diff["truncated"],
        "hunks": hunks,
    }


def _texts(answer: dict[str, Any]) -> list[tuple[str, str]]:
    out = [("$.summary", str(answer.get("summary") or ""))]
    for i, change in enumerate(answer.get("changes") or []):
        for key in ("what", "impact"):
            out.append((f"$.changes[{i}].{key}", str(change.get(key) or "")))
    return out


def wording_errors(texts: list[tuple[str, str]], model_input: Any) -> list[str]:
    """No blame wording and no command / config shapes in any ``(path, text)`` pair."""
    source = json.dumps(model_input, ensure_ascii=False).lower()
    errors: list[str] = []
    for where, text in texts:
        for word in BLAME_WORDS:
            if word in text:
                errors.append(f"{where}: judges responsibility ({word})")
                break
        lowered = text.lower()
        for marker in COMMAND_MARKERS:
            if marker in lowered and (marker.strip() in ("", "`") or marker not in source):
                errors.append(f"{where}: carries a command or config ({marker.strip() or 'newline'})")
                break
    return errors


def check_answer(answer: dict[str, Any], model_input: Any) -> list[str]:
    hunk_ids = {h["id"] for h in model_input.get("hunks") or []}
    errors: list[str] = []
    for i, change in enumerate(answer.get("changes") or []):
        ids = change.get("hunk_ids") or []
        if not ids:
            errors.append(f"$.changes[{i}]: no hunk ids")
        unknown = [h for h in ids if h not in hunk_ids]
        if unknown:
            errors.append(f"$.changes[{i}]: unknown hunk ids {unknown[:3]}")
    return errors + wording_errors(_texts(answer), model_input)


def annotate(answer: dict[str, Any], model_input: Any) -> dict[str, Any]:
    """Copy device, dates and each change's sections (from the input) into the answer."""
    sections = {h["id"]: h["section"] for h in model_input.get("hunks") or []}
    out = dict(answer)
    changes = []
    for change in answer.get("changes") or []:
        c = dict(change)
        c["sections"] = sorted({sections[h] for h in change.get("hunk_ids") or [] if h in sections})
        changes.append(c)
    out["changes"] = changes
    for key in ("device_id", "date", "previous_date", "added", "removed"):
        out[key] = model_input.get(key)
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
    """Queue builder: one input per device whose stored config changed on ``day``."""
    entries: list[tuple[str, Any]] = []
    for device in inventory:
        if not isinstance(device, dict) or not device.get("id"):
            continue
        data = device_input(root, day, device)
        if data is not None:
            entries.append((str(device["id"]), data))
        if len(entries) >= MAX_DEVICES:
            break
    return entries


REGISTERED = Registered(USE_CASE, build)
