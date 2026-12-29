"""Summary-level facts about the fleet for device questions (LAN-206).

Reads the same files as the cockpit through its read models. No configuration text, no
alarm or log lines, no management addresses. Rankings and counts are computed here, so the
model only restates numbers.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from aion.assist.qa.material import Material
from aion.cockpit.deck import assemble_device_trend, assemble_fleet, assemble_timeline, list_available_days

TREND_DAYS = 7
TOP = 5
MAX_RISKS = 25

_VENDORS = {"Huawei": ("华为", "huawei"), "H3C": ("华三", "新华三", "h3c"), "DPtech": ("迪普", "dptech")}
_ROLES = {"core": ("核心",), "aggregation": ("汇聚",), "access": ("接入",), "border": ("边界", "出口")}
_TYPES = {
    "switch": ("交换机",),
    "firewall": ("防火墙",),
    "loadbalancer": ("负载均衡",),
    "wlc": ("无线控制器", "AC控制器", "wlc"),
}
_STATUS = {
    "healthy": "正常",
    "info": "仅提示（P3）",
    "warning": "有风险",
    "critical": "严重风险",
    "parse_warning": "解析待确认",
    "collect_failed": "采集失败",
    "not_run": "未采集",
    "no_data": "无数据",
}
_TREND_WORDS = re.compile(r"最近|趋势|这几天|几天|一周|历史|连续|变化|稳定|过去|走势|trend|history", re.I)
# A name that looks like a device but is not in the inventory ("dev-99", "SW-CORE-01").
_DEVICE_LIKE = re.compile(r"(?<![A-Za-z0-9])(?!LAN-)(?:dev-\d+|[A-Z][A-Za-z]*(?:-[A-Za-z0-9]+)*-[A-Za-z0-9]*\d+)(?![A-Za-z0-9-])", re.I)


@dataclass(frozen=True)
class DeviceFacts:
    materials: list[Material]
    day: str | None = None
    device_ids: list[str] = field(default_factory=list)
    missing: str | None = None  # why there is nothing to answer from


def _word_in(needle: str, text: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9-])" + re.escape(needle) + r"(?![A-Za-z0-9-])", text, re.I) is not None


def mentioned_devices(question: str, inventory: list[dict[str, Any]]) -> list[str]:
    return [
        str(row["id"])
        for row in inventory
        if any(isinstance(row.get(k), str) and row[k] and _word_in(row[k], question) for k in ("id", "hostname"))
    ]


def unknown_device(question: str) -> str | None:
    m = _DEVICE_LIKE.search(question)
    return m.group(0) if m else None


def asked_day(question: str, today: date) -> date | None:
    """The day a question names; None when it names none or only 「今天」."""
    m = re.search(r"(20\d\d)[-/年.](\d{1,2})[-/月.](\d{1,2})", question)
    try:
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?", question)
        if m:
            day = date(today.year, int(m.group(1)), int(m.group(2)))
            return day if day <= today else day.replace(year=today.year - 1)
    except ValueError:
        return None
    for word, back in (("大前天", 3), ("前天", 2), ("昨天", 1), ("昨日", 1), ("昨晚", 0), ("yesterday", 1)):
        if word in question.lower():
            return today - timedelta(days=back)
    # 「一周一共」「这一周三台」「两周」「每周」: a count of weeks, not a weekday (LAN-229).
    m = re.search(r"(上上|上|本|这)?(?:个)?(?<![一两二三四五六七八九十几每半\d])(?:周|星期)([一二三四五六日天])", question)
    if m:
        target = "一二三四五六日".index(m.group(2).replace("天", "日"))
        monday = today - timedelta(days=today.weekday())
        weeks = {"上上": 2, "上": 1}.get(m.group(1) or "", 0)
        return monday - timedelta(weeks=weeks) + timedelta(days=target)
    return None


def _group(question: str, cards: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]] | None:
    """Devices narrowed by a vendor, role or type word in the question."""
    low = question.lower()
    names: list[str] = []
    rows = cards
    for key, table in (("vendor", _VENDORS), ("role", _ROLES), ("device_type", _TYPES)):
        hits = [value for value, words in table.items() if any(w.lower() in low for w in words)]
        if hits:
            names += [table[h][0] for h in hits]
            rows = [c for c in rows if c.get(key) in hits]
    return ("、".join(names), rows) if names else None


def _label(card: dict[str, Any]) -> str:
    return f"{card.get('hostname') or card['device_id']}（{card['device_id']}）"


def _pct(value: Any) -> str:
    return f"{value:g}%" if isinstance(value, (int, float)) else "无数据"


def _val(value: Any) -> str:
    return "无数据" if value is None else f"{value:g}" if isinstance(value, float) else str(value)


def _sub(card: dict[str, Any], key: str, item: str) -> Any:
    part = card.get(key)
    return part.get(item) if isinstance(part, dict) else None


def _row(card: dict[str, Any]) -> str:
    ntp = {True: "已同步", False: "未同步"}.get(card.get("ntp_synchronized"), "无数据")  # type: ignore[arg-type]
    return "；".join(
        [
            _label(card),
            f"厂商 {card.get('vendor') or '无数据'}",
            f"状态 {_STATUS.get(str(card.get('status')), str(card.get('status')))}",
            f"最高风险 {card.get('risk_level') or '无'}",
            f"CPU {_pct(card.get('cpu'))}",
            f"内存 {_pct(card.get('memory'))}",
            f"最高温度 {_val(_sub(card, 'temperature', 'max_c'))}℃",
            f"端口 up {_val(_sub(card, 'interfaces', 'up'))} / down {_val(_sub(card, 'interfaces', 'down'))}",
            f"活跃告警 {_val(_sub(card, 'alarms', 'active_count'))}",
            f"NTP {ntp}",
            f"备份 {_sub(card, 'backup', 'label') or '无数据'}",
        ]
    )


def _detail(card: dict[str, Any]) -> str:
    """One device in full; summary-level fields only."""
    states = lambda key: "、".join(f"{k} {v}" for k, v in (_sub(card, key, "states") or {}).items()) or "无数据"  # noqa: E731
    lines = [
        _row(card),
        f"型号 {card.get('model') or '无数据'}；软件版本 {card.get('software_version') or '无数据'}；运行时长 {card.get('uptime') or '无数据'}",
        f"角色 {_ROLES.get(str(card.get('role')), (str(card.get('role')),))[0]}；设备分 {_val(card.get('device_score'))}",
        f"CPU 较前一日变化 {_val(card.get('cpu_delta'))}；内存较前一日变化 {_val(card.get('memory_delta'))}（百分点）",
        f"电源状态：{states('power')}；风扇状态：{states('fans')}",
        f"端口总数 {_val(_sub(card, 'interfaces', 'total'))}；手工关闭 {_val(_sub(card, 'interfaces', 'admin_down'))}；"
        f"入方向错包 {_val(_sub(card, 'interfaces', 'error_in_sum'))}；出方向错包 {_val(_sub(card, 'interfaces', 'error_out_sum'))}",
        f"近 24 小时日志 {_val(_sub(card, 'alarms', 'log_24h'))} 条",
        f"基础巡检 {card.get('basic_status') or '未采集'}；标准巡检 {card.get('standard_status') or '未采集'}",
    ]
    return "\n".join(lines)


def _risk_lines(risks: list[dict[str, Any]], names: dict[str, str]) -> str:
    lines = []
    for r in risks[:MAX_RISKS]:
        extra = [str(r[k]) for k in ("trend_label",) if r.get(k)]
        days = r.get("consecutive_days")
        if isinstance(days, int) and days > 1:
            extra.append(f"连续 {days} 天")
        tail = f"（{'，'.join(extra)}）" if extra else ""
        device = str(r.get("device_id"))
        lines.append(f"{r.get('severity')} {names.get(device, device)}：{r.get('problem')}{tail}")
    if len(risks) > MAX_RISKS:
        lines.append(f"其余 {len(risks) - MAX_RISKS} 条未列出")
    return "\n".join(lines) or "没有风险条目"


def _ranking(title: str, cards: list[dict[str, Any]], value: Callable[[dict[str, Any]], Any], unit: str = "") -> str:
    rows = [(value(c), c) for c in cards]
    rows = [(v, c) for v, c in rows if isinstance(v, (int, float)) and not isinstance(v, bool)]
    rows.sort(key=lambda row: (-row[0], row[1]["device_id"]))
    body = "；".join(f"{_label(c)} {_val(v)}{unit}" for v, c in rows[:TOP])
    return f"{title}（从高到低）：{body or '无数据'}"


def _summary(fleet: dict[str, Any], cards: list[dict[str, Any]]) -> str:
    analysis = fleet.get("analysis") or {}
    severities = Counter(str(r.get("severity")) for r in analysis.get("risks") or [])
    trend = (analysis.get("trend") or {}).get("counts") or {}
    vendors = Counter(str(c.get("vendor")) for c in cards)
    statuses = Counter(_STATUS.get(str(c.get("status")), str(c.get("status"))) for c in cards)
    backups = Counter(str(_sub(c, "backup", "label") or "无数据") for c in cards)
    runs = []
    for name, label in (("basic", "基础巡检"), ("standard", "标准巡检")):
        run = (fleet.get("runs") or {}).get(name)
        runs.append(
            f"{label}：应采 {_val(run.get('eligible_count'))}，成功 {_val(run.get('succeeded_count'))}，失败 {_val(run.get('failed_count'))}"
            if run
            else f"{label}：无数据"
        )
    failed = [_label(c) for c in cards if c.get("status") == "collect_failed"]

    def spread(counter: Counter[str]) -> str:
        return "、".join(f"{k} {v} 台" for k, v in counter.most_common())

    at_risk = {str(r.get("device_id")) for r in analysis.get("risks") or []}
    lines = [
        f"巡检日期 {fleet['date']}，清单共 {len(cards)} 台设备（{spread(vendors)}）",
        f"已巡检 {_val(analysis.get('inspected_count'))} 台；健康设备 {_val(analysis.get('healthy_devices'))} 台；"
        f"健康设备率 {_pct(analysis.get('healthy_rate'))}；全网风险等级 {analysis.get('risk_level') or '无数据'}",
        f"风险条目共 {sum(severities.values())} 条：" + "、".join(f"{k} {severities.get(k, 0)} 条" for k in ("P0", "P1", "P2", "P3")),
        f"有风险条目的设备共 {len(at_risk)} 台",
        f"设备状态：{spread(statuses)}",
        *runs,
        f"采集失败设备：{'、'.join(failed) or '无'}",
        f"配置备份：{spread(backups)}",
        f"配置有变更的设备：{'、'.join(_label(c) for c in cards if _sub(c, 'backup', 'status') == 'changed') or '无'}",
        f"缺当日备份的设备：{'、'.join(_label(c) for c in cards if _sub(c, 'backup', 'status') == 'missing_today') or '无'}",
        f"NTP 未同步的设备：{'、'.join(_label(c) for c in cards if c.get('ntp_synchronized') is False) or '无'}",
    ]
    if trend:
        words = {
            "new": "新增",
            "continuing": "历史未恢复",
            "resolved": "今日消失",
            "unconfirmed": "未确认",
        }
        line = "与前一日相比：" + "、".join(f"{words.get(k, k)} {v} 条" for k, v in trend.items() if isinstance(v, int))
        if isinstance(trend.get("unconfirmed"), int) and trend["unconfirmed"] > 0:
            line += "（未确认项因当日未完整采集或对应分节未评估，不得当作已恢复）"
        lines.append(line)
    return "\n".join(lines)


def _rankings(cards: list[dict[str, Any]]) -> str:
    return "\n".join(
        [
            _ranking("CPU", cards, lambda c: c.get("cpu"), "%"),
            _ranking("内存", cards, lambda c: c.get("memory"), "%"),
            _ranking("最高温度", cards, lambda c: _sub(c, "temperature", "max_c"), "℃"),
            _ranking("入方向错包", cards, lambda c: _sub(c, "interfaces", "error_in_sum")),
            _ranking("down 端口数", cards, lambda c: _sub(c, "interfaces", "down")),
            _ranking("活跃告警数", cards, lambda c: _sub(c, "alarms", "active_count")),
        ]
    )


def _device_trend(root: Path, device_id: str, end: date, program_root: Path | None) -> str | None:
    trend = assemble_device_trend(root, device_id, end, TREND_DAYS, program_root=program_root)
    if trend is None:
        return None
    return "\n".join(
        f"{p['date']}：CPU {_pct(p['cpu'])}；内存 {_pct(p['memory'])}；最高温度 {_val(p['temp_max'])}℃；down 端口 {_val(p['if_down'])}；"
        f"最高风险 {p.get('risk_level') or '无'}"
        if p["present"]
        else f"{p['date']}：无数据"
        for p in trend["points"]
    )


def _fleet_trend(root: Path, end: date, program_root: Path | None) -> str:
    lines = []
    for p in assemble_timeline(root, end, TREND_DAYS, program_root=program_root)["series"]:
        if not p["has_analysis"]:
            lines.append(f"{p['date']}：无数据")
            continue
        flow = p.get("trend_counts") or {}
        unconfirmed = flow.get("unconfirmed")
        unconfirmed_text = f"；未确认 {unconfirmed}" if isinstance(unconfirmed, int) and unconfirmed > 0 else ""
        lines.append(
            f"{p['date']}：健康设备率 {_pct(p.get('healthy_rate'))}；风险条目 {p['risk_rows']} 条；全网风险等级 {p.get('risk_level') or '无数据'}；"
            f"新增 {_val(flow.get('new'))}；今日消失 {_val(flow.get('resolved'))}{unconfirmed_text}"
        )
    return "\n".join(lines)


def lookup(
    question: str,
    *,
    root: Path,
    inventory: list[dict[str, Any]],
    today: date,
    program_root: Path | None = None,
) -> DeviceFacts:
    ids = mentioned_devices(question, inventory)
    if not ids:
        name = unknown_device(question)
        if name is not None:
            return DeviceFacts([], missing=f"设备清单里没有「{name}」")
    days = [row for row in list_available_days(root)["days"] if row["data_present"]]
    if not days:
        return DeviceFacts([], missing="还没有任何巡检数据")
    latest = max(str(row["date"]) for row in days)
    wanted = asked_day(question, today)
    if wanted is not None and wanted.isoformat() not in {row["date"] for row in days}:
        return DeviceFacts([], missing=f"{wanted.isoformat()} 没有巡检数据，最近一次是 {latest}")
    day = wanted or date.fromisoformat(latest)
    key = day.isoformat()
    fleet = assemble_fleet(root, day, program_root=program_root)
    cards: list[dict[str, Any]] = fleet["devices"]
    names = {c["device_id"]: _label(c) for c in cards}
    risks = [r for r in (fleet.get("analysis") or {}).get("risks") or [] if isinstance(r, dict)]
    trend_obj = (fleet.get("analysis") or {}).get("trend") or {}
    unconfirmed = [
        r for r in (trend_obj.get("unconfirmed") or [] if trend_obj.get("available") else []) if isinstance(r, dict)
    ]
    trend_asked = _TREND_WORDS.search(question) is not None

    # Asked about now, but tonight's batch has not run yet: say which day this is.
    stale = wanted is None and day < today
    note = f"（{today.isoformat()} 还没有巡检数据，这是最近一次 {key} 的结果）\n" if stale else ""

    def data(title: str, text: str) -> Material:
        return Material(f"巡检数据 {key} › {title}", note + text, "data", key)

    out: list[Material] = []
    if ids:
        for device_id in ids[:3]:
            card = next((c for c in cards if c["device_id"] == device_id), None)
            if card is None:
                continue
            out.append(data(f"{_label(card)} 状态", _detail(card)))
            out.append(data(f"{_label(card)} 风险", _risk_lines([r for r in risks if r.get("device_id") == device_id], names)))
            dev_unconfirmed = [r for r in unconfirmed if r.get("device_id") == device_id]
            if dev_unconfirmed:
                unconfirmed_text = "\n".join(
                    f"{r.get('severity')} {r.get('problem')}（未确认：{r.get('reason_label') or r.get('reason') or '未评估'}，不得当作已恢复）"
                    for r in dev_unconfirmed[:MAX_RISKS]
                )
                out.append(data(f"{_label(card)} 未确认是否恢复的昨日风险", unconfirmed_text))
            history = _device_trend(root, device_id, day, program_root)
            if history:
                out.append(data(f"{_label(card)} 近 {TREND_DAYS} 天", history))
        if not out:
            return DeviceFacts([], missing=f"{key} 没有这台设备的数据")
        return DeviceFacts(out, key, ids[:3])

    out.append(data("全网汇总", _summary(fleet, cards)))
    out.append(data("风险条目", _risk_lines(risks, names)))
    group = _group(question, cards)
    if group is not None and len(group[1]) < len(cards):
        out.append(data(f"{group[0]}设备（{len(group[1])} 台）", "\n".join(_row(c) for c in group[1]) or "清单里没有这类设备"))
        out.append(data(f"{group[0]}设备排行", _rankings(group[1])))
    else:
        out.append(data("资源与端口排行", _rankings(cards)))
    if trend_asked:
        out.append(data(f"全网近 {TREND_DAYS} 天", _fleet_trend(root, day, program_root)))
    return DeviceFacts(out, key, [c["device_id"] for c in cards])
