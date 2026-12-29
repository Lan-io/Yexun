"""First use case: briefing summary (LAN-192). Summary level, no configuration.

Input: the figures ``analysis.json`` already holds for one day (risk level, counts,
health rate, the top risks with their trend, the busiest devices, the backup
summary). Nothing is recomputed and nothing is added: the model only puts the
day into words. Management addresses are left out; hostnames stay (they are
pseudonymized at send time for hosts that do not take real names).

Answer (v2, LAN-254): which device to handle first and why. The fault itself, its age and
its figures are on the page already, so the prompt asks the model not to repeat them.
A sentence with the order, up to five devices with a reason each, and up to five
read-only commands to check them. The checks in ``aion.assist.check`` hold every
number, device and command to the input and the read-only rule.

Change the prompt or the schema only together with ``PROMPT_VERSION``.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from aion.assist.queue import Registered
from aion.assist.run import UseCase
from aion.assist.settings import DataLevel
from aion.cockpit.holds import STATE_ACTIVE, assemble_holds
from aion.cockpit.risk_nights import RiskReports
from aion.config import PROJECT_ROOT

NAME = "briefing"
KEY = "day"
PROMPT_VERSION = "briefing-v4"
MAX_RISKS = 12
MAX_TOP = 3
_RISK_KEYS = (
    "device_id",
    "hostname",
    "vendor",
    "role",
    "severity",
    "problem",
    "impact",
    "trend_label",
    "consecutive_days",
)
_SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
#: The rule engine's word for the worst risk (``risk_engine._risk_level``; a test compares them).
_LEVEL_WORD = {"P0": "CRITICAL", "P1": "HIGH", "P2": "MEDIUM"}
#: Counts of the report that no risk goes into. The others count risks on hold too.
_PLAIN_COUNTS = ("inspected", "backup_changed")

SYSTEM_PROMPT = """你是网络运维值班助手。输入是一份 JSON：某一天全网设备只读巡检后，由规则引擎算好的结果（风险等级、计数、健康设备率、风险条目及其趋势、资源占用最高的设备、配置备份摘要）。

值班人员在同一页的设备表里已经看得到每台设备的故障名称、持续天数和数值。你只回答两件事：先处理谁，为什么。用简体中文，按 JSON Schema 输出：
- summary：一到两句，不超过 60 个字（若需附未确认提示可多一句）。第一句写处理顺序，用设备的角色或 hostname 指明是哪台，例如「先确认失联的核心设备，再处理出口防火墙」。只有一台时只写这一台。没有 P0、P1、P2 风险时写「没有需要优先处理的设备。」，有 P3 时可以加一句「其余提示项可在例行维护时处理。」。当输入的 trend.unconfirmed 或 unconfirmed_risks 大于 0 时，必须在 summary 末尾明确写明未确认数量，并注明不代表风险已恢复（例如「另有 N 项昨日风险未确认，不代表已恢复。」）；不得将未确认项混入已恢复数量。
- focus：需要处理的设备，按处理顺序排，最多 5 台，每台只出现一次。device_id 必须照抄输入里的 device_id。note 不超过 40 个字，写它为什么排在这个位置：影响范围（看 role）、后果（看 impact）、状态是否不明、是否新出现（看 trend_label），再写第一步核实什么。单独读这一句也要看得懂。没有 P0、P1、P2 风险时给空数组。不要将未确认的历史风险当成当前活跃风险放进 focus。
- commands：最多 5 条帮助核实问题的只读查看命令。Huawei、H3C 设备只用 display 开头的命令，DPtech 设备只用 show 开头的命令，单行，不带管道、分号或重定向。device_id 必须照抄输入。没有把握就给空数组。

怎么排：
- 只写 risks 里的设备。值班人员已挂起的风险不在 risks 里，on_hold 只是它们的条数，不要提，也不要猜是哪台。risks 为空就按没有风险写，资源占用再高也不要点名。未确认项只作状态提示，不参与当前处理优先级排序。
- 级别高的在前。同级里，影响范围大的在前，采集失败的在前（当前状态不明）。
- 采集失败的设备先确认是否在线，再谈其它问题，不要推测它坏在哪里。

写法：
- 不复述输入里的 problem，不写故障名称、端口号、级别代号、持续天数和百分比。
- summary 和 note 里不写数字，hostname 里的数字和未确认项数（trend.unconfirmed / unconfirmed_risks）除外。
- 不写「建议关注」「请及时处理」「总体平稳」这类对谁都成立的话。
- 思考简明，确定排序与理由后立即输出 JSON，不要反复推演措辞。

对照：
- 不好：「风扇故障，已持续多天，建议尽快处理。」
- 好：「散热少了一份冗余，设备仍在运行，先备好备件再更换。」

硬性要求：
- 只陈述输入里有的事实。温度是否正常、有没有备用链路、影响哪些业务，输入里没有就不要写。
- 不要编造设备、端口、地址或告警。
- 不要给任何配置命令或修改建议（不要 system-view、undo、save、reset、reboot、configure 等）。
- 风险等级以输入为准，不要改判。"""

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

def _positive_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _unconfirmed_from_input(model_input: Any) -> int:
    if not isinstance(model_input, dict):
        return 0
    trend = model_input.get("trend")
    if isinstance(trend, dict):
        n = _positive_int(trend.get("unconfirmed"))
        if n:
            return n
    return _positive_int(model_input.get("unconfirmed_risks"))


def _summary_states_unconfirmed(summary: str, count: int) -> bool:
    """True when ``summary`` already names ``count`` unconfirmed items and says not recovered."""
    if "未确认" not in summary:
        return False
    if not re.search(rf"(?<![\d.]){count}(?![\d.])", summary):
        return False
    return bool(re.search(r"(?:不代表|不能当作|不等于|并非|不算)[^。！？\n]*恢复", summary))


def _annotate_unconfirmed(answer: dict[str, Any], model_input: Any) -> dict[str, Any]:
    """Ensure final user-visible summary reports unconfirmed count and non-recovery semantics (LAN-279)."""
    count = _unconfirmed_from_input(model_input)
    if count <= 0:
        return answer
    summary = str(answer.get("summary") or "").strip()
    if _summary_states_unconfirmed(summary, count):
        return answer
    note = f"另有 {count} 项昨日风险未确认，不代表已恢复。"
    limit = int(ANSWER_SCHEMA["properties"]["summary"]["maxLength"])
    if not summary:
        updated = note[:limit]
    else:
        sep = "" if summary.endswith(("。", "！", "？", ".", "!", "?")) else "。"
        combined = f"{summary}{sep}{note}"
        if len(combined) <= limit:
            updated = combined
        else:
            keep = max(0, limit - len(note) - 1)
            updated = f"{summary[:keep]}…{note}" if keep else note[:limit]
    return {**answer, "summary": updated}


USE_CASE = UseCase(
    name=NAME,
    level=DataLevel.SUMMARY,
    prompt_version=PROMPT_VERSION,
    system_prompt=SYSTEM_PROMPT,
    answer_schema=ANSWER_SCHEMA,
    max_tokens=24000,  # thinking models exceeded 6000 on multi-risk production nights (LAN-289); matches logs-v3 under 32k context
    temperature=0.2,
    annotate=_annotate_unconfirmed,
)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: row[k] for k in keys if row.get(k) not in (None, "")}


def _split_held(
    risks: list[dict[str, Any]], trend: dict[str, Any], holds: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Risks still to handle, and risks on hold. Same rule as the overview (``dayChanges``):
    a port that went bad that night brings an older held risk back for the night."""
    held = {(h.get("device_id"), h.get("code")) for h in holds if h.get("state") == STATE_ACTIVE}
    more_ports = {
        (r.get("device_id"), r.get("code"))
        for r in (trend.get("new") or [] if trend.get("available") else [])
        if isinstance(r, dict) and r.get("port")
    }

    def on_hold(row: dict[str, Any]) -> bool:
        key = (row.get("device_id"), row.get("code"))
        return key in held and not (row.get("trend") == "continuing" and key in more_ports)

    return [r for r in risks if not on_hold(r)], [r for r in risks if on_hold(r)]


def _visible_unconfirmed_count(
    trend: dict[str, Any], active_holds: set[tuple[Any, Any]]
) -> int:
    """Count unconfirmed items excluding any device+code currently on active hold."""
    if not trend.get("available"):
        return 0
    rows = trend.get("unconfirmed")
    if isinstance(rows, list):
        if active_holds:
            return sum(
                1
                for r in rows
                if isinstance(r, dict) and (r.get("device_id"), r.get("code")) not in active_holds
            )
        return sum(1 for r in rows if isinstance(r, dict))
    # Without per-row detail, never expose a raw count when active holds exist (prevents leaking held items).
    if active_holds:
        return 0
    counts = _dict(trend.get("counts"))
    return _positive_int(counts.get("unconfirmed"))


def briefing_input(analysis: dict[str, Any], holds: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The minimal summary-level view of one ``analysis.json``.

    ``holds``: the hold list with states (``assemble_holds``). A risk on hold is left out and
    only counted, so the model cannot put it first (LAN-254). Reason and note are not sent.
    Nor is anything else that tells of it: its device in the busiest devices, and the level and
    the figures of the night, which the report works out with every risk.
    """
    counts = _dict(analysis.get("counts"))
    trend = _dict(analysis.get("trend"))
    profiles = _dict(analysis.get("profiles"))

    risks_raw = [r for r in analysis.get("risks") or [] if isinstance(r, dict)]
    risks_raw.sort(key=lambda r: (_SEVERITY_ORDER.get(str(r.get("severity")), 9), str(r.get("device_id"))))
    active_holds = {(h.get("device_id"), h.get("code")) for h in (holds or []) if h.get("state") == STATE_ACTIVE}
    open_risks, held = _split_held(risks_raw, trend, holds or [])
    held_devices = {r.get("device_id") for r in held}
    held_codes = {r.get("code") for r in held}
    risks = [
        # ``impact`` (LAN-254) is the rule engine's own sentence: the ground for a reason.
        _pick(r, _RISK_KEYS)
        for r in open_risks[:MAX_RISKS]
    ]

    def top(rows: Any) -> list[dict[str, Any]]:
        kept = [r for r in rows or [] if isinstance(r, dict) and r.get("device_id") not in held_devices]
        return [_pick(r, ("device_id", "hostname", "value")) for r in kept[:MAX_TOP]]

    collection = {
        name: _pick(p, ("eligible", "succeeded", "failed", "skipped", "incomplete"))
        for name, p in profiles.items()
        if isinstance(p, dict) and p.get("present")
    }
    visible_unconfirmed = _visible_unconfirmed_count(trend, active_holds)
    trend_counts: dict[str, Any] | None = None
    if trend.get("available") and not held:
        raw_counts = trend.get("counts")
        if isinstance(raw_counts, dict):
            trend_counts = dict(raw_counts)
            if active_holds and "unconfirmed" in trend_counts:
                trend_counts["unconfirmed"] = visible_unconfirmed
            elif isinstance(trend.get("unconfirmed"), list) and "unconfirmed" not in trend_counts:
                trend_counts["unconfirmed"] = visible_unconfirmed
        elif visible_unconfirmed > 0:
            trend_counts = {"unconfirmed": visible_unconfirmed}
    out: dict[str, Any] = {
        "date": analysis.get("date"),
        "risk_level": _LEVEL_WORD.get(str(open_risks[0].get("severity")) if open_risks else "", "LOW")
        if held
        else analysis.get("risk_level"),
        "inventory_total": analysis.get("inventory_total"),
        "inspected_count": analysis.get("inspected_count"),
        "healthy_devices": None if held else analysis.get("healthy_devices"),
        "healthy_rate_percent": None if held else analysis.get("healthy_rate"),
        "collection": None if "collect_fail" in held_codes else collection,
        "counts": {k: v for k, v in counts.items() if isinstance(v, int) and (not held or k in _PLAIN_COUNTS)},
        "risk_total": len(open_risks),
        "risks": risks,
        "on_hold": len(held),
        "trend": trend_counts,
        "unconfirmed_risks": visible_unconfirmed if held and visible_unconfirmed > 0 else None,
        "top_cpu_percent": top(analysis.get("top_cpu")),
        "top_memory_percent": top(analysis.get("top_memory")),
        "backup_summary": None if "backup_missing" in held_codes else analysis.get("backup_summary") or "",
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
    day_obj = date.fromisoformat(day)
    if isinstance(analysis.get("trend"), dict):
        analysis["trend"] = RiskReports(Path(root)).normalize_trend(day_obj, analysis["trend"])
    # Reads the hold list, never writes it. A list that cannot be read holds nothing back.
    holds = assemble_holds(Path(root), day_obj, program_root=PROJECT_ROOT)["items"]
    return [(KEY, briefing_input(analysis, holds))]


def repeats(answer: dict[str, Any], model_input: dict[str, Any]) -> list[str]:
    """Risks the answer says again, as ``"<device_id>: <words>"``. For the evaluation only.

    A repeated sentence is a style fault, not a wrong fact: it never drops an answer. A
    hostname may be written anywhere, so it does not count.
    """
    risks = [r for r in model_input.get("risks") or [] if isinstance(r, dict)]
    names = sorted({str(r["hostname"]) for r in risks if r.get("hostname")}, key=len, reverse=True)
    notes = [row for row in answer.get("focus") or [] if isinstance(row, dict)]

    def plain(text: Any) -> str:
        out = str(text or "")
        for name in names:
            out = out.replace(name, " ")
        return out

    found: list[str] = []
    for risk in risks:
        device = str(risk.get("device_id"))
        said = [plain(answer.get("summary"))]
        said += [plain(row.get("note")) for row in notes if row.get("device_id") == device]
        words = next((w for w in _phrases(plain(risk.get("problem"))) if any(w in text for text in said)), None)
        if words:
            found.append(f"{device}: {words}")
    return found


def strangers(answer: dict[str, Any], model_input: dict[str, Any], inventory: list[dict[str, Any]]) -> list[str]:
    """Devices the answer names although no risk to handle was sent for them, one on hold included.
    For the evaluation only."""
    asked = {str(r.get("device_id")) for r in model_input.get("risks") or [] if isinstance(r, dict)}
    rows = [r for key in ("focus", "commands") for r in answer.get(key) or [] if isinstance(r, dict)]
    ids = {str(r.get("device_id")) for r in rows}
    text = " ".join([str(answer.get("summary") or ""), *(str(r.get("note") or "") for r in rows)])
    ids |= {str(r["id"]) for r in inventory if str(r["hostname"]) in text or str(r["id"]) in text}
    return sorted(ids - asked)


def _phrases(problem: str) -> list[str]:
    """Pieces of a risk sentence that count as saying it again: 4 characters in a row, a part or a figure."""
    parts = re.findall(r"[A-Za-z]*\d+(?:[/_:.-]\w+)+|\d{2,}", problem)
    runs = re.findall(r"[\u4e00-\u9fff]{4,}|[A-Za-z]{2,} ?[\u4e00-\u9fff]{2,}", problem)
    return parts + [run[i : i + 4] for run in runs for i in range(len(run) - 3)]


REGISTERED = Registered(USE_CASE, build)
