"""Cockpit read model (LAN-155): full-fidelity, read-only views of on-disk data.

Consumer side only. Reads data/<day>/<device>/*.json, data/<day>/summary_*.json,
reports/<day>/analysis.json and the inventory. Display status and risk level come
from ``read_model.assemble_day`` (the same rules the sqlite index records).

Never returns raw/ text, config backup bodies, SSH credential fields, or local
absolute paths. Does not collect, does not call a model, does not write files.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from aion.analysis.backup_continuity import list_backup_dates_before
from aion.analysis.config_diff import (
    compute_day_config_change_domains,
    serialize_change_domains,
)
from aion.analysis.day_trends import risk_keys
from aion.analysis.evaluation import (
    NIGHT_NO_REPORT,
    REASON_NOT_EVALUATED,
    DayEvaluation,
    disappearance_reason,
    extract_day_evaluation,
    warning_unread_sections,
)
from aion.cockpit.holds import HOLDS_REL, LEGACY_HOLDS_REL, assemble_holds
from aion.cockpit.index import (
    basic_statuses_for_day,
    find_previous_port_snapshot,
    load_device_port_snapshot,
    uptime_minutes,
)
from aion.cockpit.queries import (
    device_known_in_index,
    get_schema_version,
    load_day_index_range,
    load_device_index_range,
    load_device_metrics_range,
    load_latest_valid_basic_day_before,
    load_port_transitions_range,
    load_quality_day,
    load_quality_devices,
    load_risk_facts_range,
    open_index_readonly,
)
from aion.cockpit.read_model import (
    assemble_day,
    assemble_history,
    clamp_history_days,
    display_status,
    load_analysis,
)
from aion.cockpit.risk_nights import RiskReports
from aion.health import analysis_fleet_health, device_score as calc_device_score
from aion.intelligence import (
    CONFIG_CORRELATION_WINDOW_DAYS,
    DEFAULT_PORT_WINDOW_DAYS,
    DEFAULT_RECURRENCE_WINDOW_DAYS,
    DEFAULT_WINDOWS,
    PortDaySnapshot,
    analyze_config_risk_correlations,
    analyze_device_port_history,
    analyze_device_recurrence,
    classify_counter_availability,
    compute_device_health_trends,
    compute_port_transitions,
    snapshot_has_physical_counters,
    snapshots_have_comparable_counters,
)
from aion.intelligence.ports import CounterAvailability
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.paths import (
    cockpit_index_file,
    daily_analysis_file,
    daily_inspection_html_file,
    data_day_dir,
    data_device_dir,
    is_demo_root,
    read_demo_manifest,
    registration_xlsx_file,
    reports_day_dir,
    safe_is_dir,
    safe_is_file,
)
from aion.quality import load_day_quality
from aion.quality.contracts import (
    PROFILES as QUALITY_PROFILES,
    QUALITY_SCHEMA_VERSION,
    STATUS_EVALUATED as QUALITY_EVALUATED,
    STATUS_NOT_EVALUATED as QUALITY_NOT_EVALUATED,
)

_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEVICE_DIR_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# Inventory keys safe to show. username / auth_method / ssh_key / ssh_port stay out.
_INVENTORY_KEYS = (
    "id",
    "hostname",
    "management_ip",
    "vendor",
    "model",
    "device_type",
    "role",
    "site",
    "enabled",
    "tags",
    "last_verified",
    "notes",
)
_DEVICE_FILES = (
    "identity",
    "clock",
    "resources",
    "stack",
    "environment",
    "interfaces",
    "alarms",
    "config_backup",
)
_COMMAND_KEYS = ("name", "command", "ok", "required", "bytes", "nonblank", "error")
_META_KEYS = (
    "profile",
    "collection_date",
    "started_at",
    "finished_at",
    "success",
    "error",
)
_SUMMARY_KEYS = (
    "profile",
    "mode",
    "order",
    "collection_date",
    "started_at",
    "finished_at",
    "fail_fast",
    "eligible_count",
    "attempted_count",
    "succeeded_count",
    "failed_count",
    "skipped_count",
    "not_attempted_count",
    "success",
)
_SUMMARY_DEVICE_KEYS = (
    "device_id",
    "hostname",
    "vendor",
    "management_ip",
    "status",
    "message",
)
_ANALYSIS_KEYS = (
    "date",
    "generated_at",
    "inventory_total",
    "inspected_count",
    "profiles",
    "healthy_devices",
    "healthy_rate",
    "risk_level",
    "counts",
    "charts",
    "backup_summary",
    "recommendations",
    "top_cpu",
    "top_memory",
    "trend",
    "clock_unreliable_note",
    "parse_warnings",
    "risks",
    "alarm_lines",
)
_TIME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2}):(\d{2})")
# Same rule as inventory ids and the /api/device/<id> route. The public assemblers check it
# again so a direct caller cannot put "..", a slash or a backslash into a data path (LAN-197).
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
DEVICE_TREND_DEFAULT_DAYS = 30
_INSIGHTS_DISCLAIMER = (
    "辅助历史洞察（Auxiliary Insights），仅供趋势、复发、端口历史与配置变更时间关联参考，"
    "时间关联不代表因果关系，不改变正式 P0-P3 风险等级、健康设备率或设备分。"
)
_METRICS_DATA_DIR_COLUMNS = (
    "cpu_percent",
    "memory_percent",
    "temp_max_c",
    "temp_abnormal",
    "uptime_minutes",
    "if_total",
    "if_up",
    "if_down",
    "if_admin_down",
    "physical_total",
    "physical_up",
    "error_in_sum",
    "error_out_sum",
    "alarms_active",
    "logs_24h",
    "ntp_synchronized",
    "backup_bytes",
)
_SEV_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def _load_json(path: Path) -> Any:
    if not safe_is_file(path):
        return None
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _pick(source: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    data = _obj(source)
    return {key: data[key] for key in keys if key in data}


def _strip_paths(value: Any) -> Any:
    """Drop keys that carry local absolute paths or credential hints."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            text = str(key)
            if text.endswith("_path") or text.endswith("_dir") or text == "ssh_key":
                continue
            out[text] = _strip_paths(item)
        return out
    if isinstance(value, list):
        return [_strip_paths(item) for item in value]
    return value


def _seconds_between(start: Any, end: Any) -> int | None:
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    a = _TIME_RE.search(start)
    b = _TIME_RE.search(end)
    if a is None or b is None:
        return None

    def _abs(m: re.Match[str]) -> int:
        y, mo, d = (int(x) for x in m.group(1).split("-"))
        days = date(y, mo, d).toordinal()
        return days * 86400 + int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4))

    try:
        delta = _abs(b) - _abs(a)
    except ValueError:
        return None
    return delta if delta >= 0 else None


def load_inventory_full(
    root: Path, program_root: Path | None = None
) -> list[dict[str, Any]]:
    path = inventory_file(root)
    # A sanitized demo root never falls back to the program root's real inventory.
    if not safe_is_file(path) and program_root is not None and not is_demo_root(root):
        alt = inventory_file(Path(program_root))
        if safe_is_file(alt):
            path = alt
    try:
        rows = load_inventory(path)
    except InventoryError:
        return []
    return [_pick(row, _INVENTORY_KEYS) for row in rows if row.get("id")]


# ---------------------------------------------------------------- day listing


@dataclass(frozen=True)
class DayScanRow:
    """Single-pass filesystem summary for one YYYY-MM-DD directory."""

    date: str
    data_present: bool
    reports_present: bool
    device_count: int
    has_analysis: bool
    has_daily_inspection_html: bool
    has_registration_xlsx: bool


@dataclass(frozen=True)
class DaysScan:
    """Immutable per-request scan shared between ``/api/days`` ETag and assembly."""

    rows: tuple[DayScanRow, ...]


def _date_dirs(base: Path) -> set[str]:
    if not safe_is_dir(base):
        return set()
    out: set[str] = set()
    try:
        with os.scandir(base) as it:
            for entry in it:
                try:
                    if _DAY_RE.fullmatch(entry.name) and entry.is_dir():
                        out.add(entry.name)
                except OSError:
                    continue
    except OSError:
        return set()
    return out


def _scan_report_flags(folder: Path) -> tuple[bool, bool, bool]:
    has_analysis = False
    has_html = False
    has_xlsx = False
    try:
        with os.scandir(folder) as it:
            for entry in it:
                name = entry.name
                try:
                    if name == "analysis.json":
                        has_analysis = entry.is_file()
                    elif name == "daily_inspection.html":
                        has_html = entry.is_file()
                    elif name == "registration.xlsx":
                        has_xlsx = entry.is_file()
                except OSError:
                    continue
                if has_analysis and has_html and has_xlsx:
                    break
    except OSError:
        return False, False, False
    return has_analysis, has_html, has_xlsx


def _count_device_dirs(folder: Path) -> int:
    count = 0
    try:
        with os.scandir(folder) as it:
            for entry in it:
                try:
                    if _DEVICE_DIR_RE.fullmatch(entry.name) and entry.is_dir():
                        count += 1
                except OSError:
                    continue
    except OSError:
        return 0
    return count


def scan_available_days(root: Path) -> DaysScan:
    """Scan ``data/`` and ``reports/`` once via ``os.scandir`` (newest first)."""
    data_days = _date_dirs(root / "data")
    report_days = _date_dirs(root / "reports")
    rows: list[DayScanRow] = []
    for key in sorted(data_days | report_days, reverse=True):
        try:
            day = date.fromisoformat(key)
        except ValueError:
            continue
        has_data = key in data_days
        has_rep = key in report_days
        device_count = _count_device_dirs(data_day_dir(day, root)) if has_data else 0
        if has_rep:
            has_analysis, has_html, has_xlsx = _scan_report_flags(reports_day_dir(day, root))
        else:
            has_analysis = has_html = has_xlsx = False
        rows.append(
            DayScanRow(
                date=key,
                data_present=has_data,
                reports_present=has_rep,
                device_count=device_count,
                has_analysis=has_analysis,
                has_daily_inspection_html=has_html,
                has_registration_xlsx=has_xlsx,
            )
        )
    return DaysScan(rows=tuple(rows))


def list_available_days(
    root: Path, *, days_scan: DaysScan | None = None
) -> dict[str, Any]:
    """Every date that has data/ or reports/, newest first. Cheap: no JSON parse."""
    scan = days_scan if days_scan is not None else scan_available_days(root)
    manifest = read_demo_manifest(root) or {}
    raw_withheld = manifest.get("withheld_exports")
    withheld_map: dict[str, Any] = raw_withheld if isinstance(raw_withheld, dict) else {}
    rows: list[dict[str, Any]] = [
        {
            "date": item.date,
            "data_present": item.data_present,
            "reports_present": item.reports_present,
            "device_count": item.device_count,
            "has_analysis": item.has_analysis,
            "has_daily_inspection_html": item.has_daily_inspection_html,
            "has_registration_xlsx": item.has_registration_xlsx,
            "withheld_exports": sorted(
                name
                for name, listed in withheld_map.items()
                if isinstance(listed, list) and item.date in listed
            ),
        }
        for item in scan.rows
    ]
    latest = next((row["date"] for row in rows if row["has_analysis"]), None)
    if latest is None:
        latest = next((row["date"] for row in rows if row["data_present"]), None)
    return {"days": rows, "latest": latest, "dataset": dataset_info(root)}


def dataset_info(root: Path) -> dict[str, Any]:
    """Where the data comes from: the local collector, a sanitized demo root, or the fixture sample."""
    manifest = read_demo_manifest(root)
    if manifest is None:
        return {"mode": "local", "sanitized": False}
    kind = manifest.get("dataset")
    return {
        "mode": "demo",
        # "demo" = sanitized field data (aion.demo.sanitize); "sample" = test fixtures (aion.demo.sample).
        "kind": kind if kind in ("demo", "sample") else "demo",
        "sanitized": bool(manifest.get("sanitized", True)),
        "generated_at": manifest.get("generated_at"),
        "first_day": manifest.get("first_day"),
        "last_day": manifest.get("last_day"),
        "device_count": manifest.get("device_count"),
    }


# --------------------------------------------------------------- device files


def _device_files(root: Path, day: date, device_id: str) -> dict[str, Any]:
    base = data_device_dir(device_id, day, root)
    files: dict[str, Any] = {}
    for name in _DEVICE_FILES:
        files[name] = _load_json(base / f"{name}.json")
    files["meta_basic"] = _load_json(base / "meta_basic.json")
    standard = _load_json(base / "meta_standard.json")
    if standard is None:
        legacy = _obj(_load_json(base / "meta.json"))
        if legacy.get("profile") == "standard":
            standard = legacy
    files["meta_standard"] = standard
    files["present"] = safe_is_dir(base)
    return files


def _state_histogram(items: list[Any], key: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        value = _obj(item).get(key)
        label = str(value).strip() if value not in (None, "") else "—"
        out[label] = out.get(label, 0) + 1
    return out


def _temperature_summary(temp: dict[str, Any]) -> dict[str, Any]:
    items = _list(temp.get("items"))
    hottest: dict[str, Any] | None = None
    best_ratio = -1.0
    for item in items:
        row = _obj(item)
        current = _num(row.get("current_c"))
        upper = _num(row.get("upper_c"))
        if current is None or upper is None or upper <= 0:
            continue
        ratio = current / upper
        if ratio > best_ratio:
            best_ratio = ratio
            hottest = row
    return {
        "count": _int(temp.get("count")),
        "abnormal": _int(temp.get("abnormal")),
        "max_c": _num(temp.get("max_c")),
        "headroom_ratio": round(best_ratio, 3) if hottest is not None else None,
        "hottest": _pick(hottest, ("chassis", "slot", "sensor", "current_c", "upper_c"))
        if hottest is not None
        else None,
    }


def _command_stats(meta: Any) -> dict[str, Any] | None:
    data = _obj(meta)
    if not data:
        return None
    commands = [_obj(c) for c in _list(data.get("commands"))]
    ok = sum(1 for c in commands if c.get("ok") is True)
    total_bytes = sum(_int(c.get("bytes")) or 0 for c in commands)
    return {
        "success": data.get("success"),
        "error": data.get("error"),
        "started_at": data.get("started_at"),
        "finished_at": data.get("finished_at"),
        "duration_s": _seconds_between(data.get("started_at"), data.get("finished_at")),
        "commands_ok": ok,
        "commands_total": len(commands),
        "bytes": total_bytes,
    }


def _meta_detail(meta: Any) -> dict[str, Any] | None:
    data = _obj(meta)
    if not data:
        return None
    out = _pick(data, _META_KEYS)
    out["duration_s"] = _seconds_between(data.get("started_at"), data.get("finished_at"))
    out["commands"] = [_pick(c, _COMMAND_KEYS) for c in _list(data.get("commands"))]
    return out


def _card(
    device_id: str,
    files: dict[str, Any],
    inventory_row: dict[str, Any] | None,
    day_item: dict[str, Any] | None,
) -> dict[str, Any]:
    inv = inventory_row or {}
    item = day_item or {}
    identity = _obj(files.get("identity"))
    resources = _obj(files.get("resources"))
    cpu = _obj(resources.get("cpu"))
    memory = _obj(resources.get("memory"))
    env = _obj(files.get("environment"))
    power = _obj(env.get("power"))
    fans = _obj(env.get("fans"))
    temp = _obj(env.get("temperature"))
    iface = _obj(files.get("interfaces"))
    alarms = _obj(files.get("alarms"))
    clock = _obj(files.get("clock"))
    backup = _obj(files.get("config_backup"))
    stack = _obj(files.get("stack"))
    risks = [_obj(r) for r in _list(item.get("risks"))]
    cpu_value = _num(item.get("cpu_percent"))
    if cpu_value is None:
        cpu_value = _num(cpu.get("system_cpu_usage_percent"))
    mem_value = _num(item.get("memory_percent"))
    if mem_value is None:
        mem_value = _num(memory.get("memory_using_percent"))
    return {
        "device_id": device_id,
        "hostname": item.get("hostname") or inv.get("hostname") or identity.get("hostname"),
        "management_ip": item.get("management_ip") or inv.get("management_ip"),
        "vendor": item.get("vendor") or inv.get("vendor"),
        "model": inv.get("model"),
        "model_full": identity.get("model"),
        "device_type": inv.get("device_type"),
        "role": item.get("role") or inv.get("role"),
        "site": inv.get("site"),
        "tags": _list(inv.get("tags")),
        "enabled": inv.get("enabled"),
        "data_present": bool(files.get("present")),
        "status": item.get("status") or "no_data",
        "risk_level": item.get("risk_level"),
        "device_score": _int(item.get("device_score")),
        "basic_status": item.get("basic_status"),
        "standard_status": item.get("standard_status"),
        "parse_warning": bool(item.get("parse_warning")),
        "risk_count": len(risks),
        "risk_codes": sorted({str(r.get("code")) for r in risks if r.get("code")}),
        "software_version": identity.get("software_version"),
        "uptime": identity.get("uptime"),
        "uptime_minutes": uptime_minutes(identity.get("uptime")),
        "cpu": cpu_value,
        "memory": mem_value,
        "cpu_delta": _num(item.get("cpu_delta")),
        "memory_delta": _num(item.get("memory_delta")),
        "temperature": _temperature_summary(temp) if temp else None,
        "power": {
            "count": _int(power.get("count")),
            "present": _int(power.get("present")),
            "supplying": _int(power.get("supplying")),
            "states": _state_histogram(_list(power.get("items")), "state"),
        }
        if power
        else None,
        "fans": {
            "count": _int(fans.get("count")),
            "present": _int(fans.get("present")),
            "states": _state_histogram(_list(fans.get("items")), "state"),
        }
        if fans
        else None,
        "interfaces": _pick(
            iface,
            (
                "total",
                "up",
                "down",
                "admin_down",
                "other",
                "error_in_sum",
                "error_out_sum",
                "physical_total",
                "physical_up",
            ),
        )
        if iface
        else None,
        "alarms": {
            "active_count": _int(alarms.get("active_count")),
            "max_severity": alarms.get("max_severity"),
            "trap_count": _int(alarms.get("trap_count")),
            "log_count": _int(alarms.get("log_count")),
            "log_24h": _int(alarms.get("recent_log_last_24h_count")),
            "outcome": alarms.get("alarm_outcome"),
        }
        if alarms
        else None,
        "ntp_synchronized": clock.get("ntp_synchronized") if clock else None,
        "ntp_status": item.get("ntp_status"),
        "clock_unreliable": item.get("clock_unreliable"),
        "backup": {
            "collected": backup.get("collected"),
            "bytes": _int(backup.get("bytes")),
            "status": item.get("backup_status"),
            "label": item.get("backup_status_label"),
            "change_summary": item.get("backup_change_summary"),
            "previous_date": item.get("backup_previous_date"),
        },
        "stack": {
            "type": stack.get("stack_type"),
            "members": len(_list(stack.get("members"))),
        }
        if stack
        else None,
        "collect": {
            "basic": _command_stats(files.get("meta_basic")),
            "standard": _command_stats(files.get("meta_standard")),
        },
    }


def _summary_detail(root: Path, day: date, profile: str) -> dict[str, Any] | None:
    data = _obj(_load_json(data_day_dir(day, root) / f"summary_{profile}.json"))
    if not data:
        return None
    out = _pick(data, _SUMMARY_KEYS)
    out["duration_s"] = _seconds_between(data.get("started_at"), data.get("finished_at"))
    out["devices"] = [_pick(d, _SUMMARY_DEVICE_KEYS) for d in _list(data.get("devices"))]
    return out


def _with_fleet_health(analysis: dict[str, Any]) -> dict[str, Any]:
    """Healthy-device fields; derived for analysis.json written before LAN-159."""
    healthy, rate = analysis_fleet_health(analysis)
    return {"healthy_devices": healthy, "healthy_rate": rate}


def _analysis_view(analysis: dict[str, Any] | None) -> dict[str, Any] | None:
    if analysis is None:
        return None
    view = _pick(analysis, _ANALYSIS_KEYS)
    view.update(_with_fleet_health(analysis))
    return _strip_paths(view)


def holds_dependency_paths(root: Path, program_root: Path) -> tuple[Path, ...]:
    """Candidate hold-list paths consulted by ``assemble_fleet`` (for ETag fingerprinting)."""
    roots = [root]
    if not is_demo_root(root) and program_root != root:
        roots.append(program_root)
    return tuple(base / rel for base in roots for rel in (HOLDS_REL, LEGACY_HOLDS_REL))


def assemble_fleet(
    root: Path, day: date, *, program_root: Path | None = None
) -> dict[str, Any]:
    """Whole-fleet snapshot for one day: summary, analysis, batch runs, device cards."""
    summary = assemble_day(root, day, program_root=program_root, load_details=True)
    inventory = load_inventory_full(root, program_root=program_root)
    inv_by_id = {str(row["id"]): row for row in inventory}
    analysis = load_analysis(root, day)
    cards: list[dict[str, Any]] = []
    for device in summary.devices:
        item = device.to_dict()
        files = _device_files(root, day, device.device_id)
        cards.append(_card(device.device_id, files, inv_by_id.get(device.device_id), item))
    view = _analysis_view(analysis)
    if view is not None and isinstance(view.get("trend"), dict):
        # LAN-279: pass through analysis.json's unified resolved/unconfirmed, or normalize
        # historical reports lacking ``unconfirmed`` at the read boundary via RiskReports.
        view["trend"] = RiskReports(root).normalize_trend(day, view["trend"])
    return {
        "date": day.isoformat(),
        "day": summary.to_dict(include_devices=False),
        "analysis": view,
        "runs": {
            "basic": _summary_detail(root, day, "basic"),
            "standard": _summary_detail(root, day, "standard"),
        },
        "devices": cards,
        # LAN-223: display only; nothing above reads it.
        "holds": assemble_holds(
            root, day, program_root=program_root, known_devices=set(inv_by_id) or None
        ),
    }


def _device_analysis(
    analysis: dict[str, Any] | None,
    device_id: str,
    *,
    root: Path | None = None,
    day: date | None = None,
) -> dict[str, Any]:
    if analysis is None:
        return {"present": False}

    def _rows(value: Any) -> list[dict[str, Any]]:
        return [
            _obj(r) for r in _list(value) if _obj(r).get("device_id") == device_id
        ]

    inspected = next(iter(_rows(analysis.get("inspected"))), None)
    trend = _obj(analysis.get("trend"))
    if trend and root is not None and day is not None:
        trend = RiskReports(root).normalize_trend(day, trend)
    hostname = (inspected or {}).get("hostname")
    # Recommendations read "<hostname>（<ip>）：…". Match the full name, so
    # "SW-1" does not pick up the rows of "SW-10".
    prefix = f"{hostname}（" if hostname else None
    recs = [
        str(r)
        for r in _list(analysis.get("recommendations"))
        if prefix and isinstance(r, str) and r.startswith(prefix)
    ]
    top_cpu = [_obj(r) for r in _list(analysis.get("top_cpu"))]
    top_mem = [_obj(r) for r in _list(analysis.get("top_memory"))]
    cpu_rank = next(
        (i + 1 for i, r in enumerate(top_cpu) if r.get("device_id") == device_id), None
    )
    mem_rank = next(
        (i + 1 for i, r in enumerate(top_mem) if r.get("device_id") == device_id), None
    )
    resources = next(iter(_rows(trend.get("resources"))), None)
    return {
        "present": True,
        "generated_at": analysis.get("generated_at"),
        "inspected": inspected,
        "risks": _rows(analysis.get("risks")),
        "alarm_lines": _rows(analysis.get("alarm_lines")),
        "parse_warnings": _rows(analysis.get("parse_warnings")),
        "trend": {
            "available": trend.get("available"),
            "previous_date": trend.get("previous_date"),
            "new": _rows(trend.get("new")),
            "continuing": _rows(trend.get("continuing")),
            "resolved": _rows(trend.get("resolved")),
            "unconfirmed": _rows(trend.get("unconfirmed")),
            "resources": resources,
        },
        "recommendations": recs,
        "cpu_rank": cpu_rank,
        "memory_rank": mem_rank,
    }


def assemble_device_dossier(
    root: Path, day: date, device_id: str, *, program_root: Path | None = None
) -> dict[str, Any] | None:
    """Everything known about one device on one day. Unknown device → None."""
    if not DEVICE_ID_RE.fullmatch(device_id):
        return None
    summary = assemble_day(root, day, program_root=program_root, load_details=True)
    found = next((d for d in summary.devices if d.device_id == device_id), None)
    if found is None:
        return None
    inventory = load_inventory_full(root, program_root=program_root)
    inv_row = next((row for row in inventory if row.get("id") == device_id), None)
    files = _device_files(root, day, device_id)
    item = found.to_dict()
    card = _card(device_id, files, inv_row, item)
    env = _obj(files.get("environment"))
    alarms = _obj(files.get("alarms"))
    events = _list(alarms.get("recent_log_events")) or _list(alarms.get("recent_log_sample"))
    iface = _obj(files.get("interfaces"))
    return {
        "date": day.isoformat(),
        "card": card,
        "inventory": inv_row,
        "day_item": item,
        "identity": _strip_paths(files.get("identity")),
        "clock": _strip_paths(files.get("clock")),
        "resources": _strip_paths(files.get("resources")),
        "stack": _strip_paths(files.get("stack")),
        "environment": {
            "power": _strip_paths(env.get("power")),
            "fans": _strip_paths(env.get("fans")),
            "temperature": _strip_paths(env.get("temperature")),
            "inputs": env.get("inputs"),
        }
        if env
        else None,
        "interfaces": {
            "totals": card.get("interfaces"),
            "sample": [
                _pick(row, ("name", "state", "line"))
                for row in _list(iface.get("interfaces_sample"))
            ],
        }
        if iface
        else None,
        "alarms": {
            "active_count": _int(alarms.get("active_count")),
            "max_severity": alarms.get("max_severity"),
            "active_sample": [str(x) for x in _list(alarms.get("active_sample"))],
            "trap_count": _int(alarms.get("trap_count")),
            "log_count": _int(alarms.get("log_count")),
            "recent_log_count": _int(alarms.get("recent_log_count")),
            "recent_log_last_24h_count": _int(alarms.get("recent_log_last_24h_count")),
            "time_filter": alarms.get("time_filter"),
            "outcome": alarms.get("alarm_outcome"),
            "events": [str(x) for x in events],
            "inputs": alarms.get("inputs"),
        }
        if alarms
        else None,
        "config_backup": {
            "collected": _obj(files.get("config_backup")).get("collected"),
            "bytes": _int(_obj(files.get("config_backup")).get("bytes")),
        }
        if files.get("config_backup") is not None
        else None,
        "commands": {
            "basic": _meta_detail(files.get("meta_basic")),
            "standard": _meta_detail(files.get("meta_standard")),
        },
        "analysis": _device_analysis(load_analysis(root, day), device_id, root=root, day=day),
    }


# -------------------------------------------------------------------- history


def _span(end: date, days: int) -> list[date]:
    count = clamp_history_days(days)
    return [end - timedelta(days=count - 1 - i) for i in range(count)]


def _worst_sev(*values: Any) -> str | None:
    best: str | None = None
    best_rank = 99
    for val in values:
        if val is None:
            continue
        text = str(val).strip().upper()
        rank = _SEV_RANK.get(text)
        if rank is not None and rank < best_rank:
            best = text
            best_rank = rank
    return best


def _parse_json_field(raw: Any, expected_type: type) -> Any:
    if not isinstance(raw, str):
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    return parsed if isinstance(parsed, expected_type) else None


def _disk_device_day_metrics(
    root: Path,
    device_id: str,
    day: date,
    analysis: dict[str, Any] | None,
    *,
    compute_config_domains: bool = False,
    backup_dates: list[date] | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any]]:
    """Read one day's point fields and metric row for ``device_id`` directly from disk."""
    base = data_device_dir(device_id, day, root)
    present = safe_is_dir(base)
    resources = _obj(_load_json(base / "resources.json")) if present else {}
    env = _obj(_load_json(base / "environment.json")) if present else {}
    iface = _obj(_load_json(base / "interfaces.json")) if present else {}
    alarms = _obj(_load_json(base / "alarms.json")) if present else {}
    backup = _obj(_load_json(base / "config_backup.json")) if present else {}
    temp = _obj(env.get("temperature"))

    cpu_data = _num(_obj(resources.get("cpu")).get("system_cpu_usage_percent"))
    mem_data = _num(_obj(resources.get("memory")).get("memory_using_percent"))
    temp_max = _num(temp.get("max_c"))

    insp_row: dict[str, Any] | None = None
    dev_risks: list[dict[str, Any]] = []
    if analysis is not None:
        for row in _list(analysis.get("inspected")):
            if isinstance(row, dict) and row.get("device_id") == device_id:
                insp_row = row
                break
        dev_risks = [
            row
            for row in _list(analysis.get("risks"))
            if isinstance(row, dict) and row.get("device_id") == device_id
        ]

    in_analysis = analysis is not None and (insp_row is not None or bool(dev_risks))
    score: int | None = None
    if in_analysis:
        stored = _int((insp_row or {}).get("device_score"))
        score = stored if stored is not None else calc_device_score(dev_risks)

    cpu_metric = _num((insp_row or {}).get("cpu_percent"))
    if cpu_metric is None:
        cpu_metric = cpu_data
    mem_metric = _num((insp_row or {}).get("memory_percent"))
    if mem_metric is None:
        mem_metric = mem_data

    point = {
        "date": day.isoformat(),
        "present": present,
        "cpu": cpu_data,
        "memory": mem_data,
        "temp_max": temp_max,
        "if_up": _int(iface.get("up")),
        "if_down": _int(iface.get("down")),
        "if_total": _int(iface.get("total")),
        "alarms_active": _int(alarms.get("active_count")),
        "logs_24h": _int(alarms.get("recent_log_last_24h_count")),
        "backup_bytes": _int(backup.get("bytes")),
    }
    domains_json: str | None = None
    if compute_config_domains and DEVICE_ID_RE.fullmatch(device_id):
        domains_json = serialize_change_domains(
            compute_day_config_change_domains(
                root, day, device_id, backup_dates=backup_dates
            )
        )

    metric_row = {
        "day": day.isoformat(),
        "cpu_percent": cpu_metric,
        "memory_percent": mem_metric,
        "temp_max_c": temp_max,
        "device_score": score,
        "config_change_domains": domains_json,
    }
    return present, point, metric_row


def _advance_disk_risk_facts(
    day: date,
    device_id: str,
    analysis: dict[str, Any] | None,
    open_risks: dict[tuple[str, str], tuple[str | None, set[str] | None]],
) -> list[dict[str, Any]]:
    """Advance single-device risk facts chronologically on disk fallback.

    Mirrors ``cockpit.index._write_day_risk_facts`` (including ``prior_unread``
    and dual-source checks) so disk fallback matches SQLite v4 ``risk_facts``
    for ``config_correlations`` new-onset checks.
    """
    day_iso = day.isoformat()
    out: list[dict[str, Any]] = []
    if analysis is None:
        for (code, port_key), (prev_sev, _prev_unread) in sorted(open_risks.items()):
            out.append(
                {
                    "day": day_iso,
                    "device_id": device_id,
                    "code": code,
                    "port": port_key,
                    "state": "unconfirmed",
                    "severity": prev_sev,
                    "unconfirmed_reason": NIGHT_NO_REPORT,
                }
            )
        return out

    today_eval = extract_day_evaluation(analysis)
    trend_obj = _obj(analysis.get("trend"))
    trend_avail = trend_obj.get("available") is True
    trend_has_unconfirmed = trend_avail and isinstance(trend_obj.get("unconfirmed"), list)
    trend_resolved: dict[tuple[str, str], dict[str, Any]] = {}
    trend_unconfirmed: dict[tuple[str, str], dict[str, Any]] = {}
    if trend_avail:
        for row in _list(trend_obj.get("resolved")):
            if isinstance(row, dict) and row.get("device_id") == device_id:
                for dev_id, code, port_key in risk_keys(row):
                    if dev_id == device_id:
                        trend_resolved[(code, port_key)] = row
        if trend_has_unconfirmed:
            for row in _list(trend_obj.get("unconfirmed")):
                if isinstance(row, dict) and row.get("device_id") == device_id:
                    for dev_id, code, port_key in risk_keys(row):
                        if dev_id == device_id:
                            trend_unconfirmed[(code, port_key)] = row

    active_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for row in _list(analysis.get("risks")):
        if not isinstance(row, dict) or row.get("device_id") != device_id:
            continue
        sev = row.get("severity")
        sev_str = str(sev) if isinstance(sev, str) and sev.strip() else None
        rep = _int(row.get("repeat_count"))
        for dev_id, code, port_key in risk_keys(row):
            if dev_id != device_id:
                continue
            key = (code, port_key)
            existing = active_by_key.get(key)
            if existing is None:
                active_by_key[key] = {"severity": sev_str, "repeat_count": rep}
            else:
                existing["severity"] = _worst_sev(existing["severity"], sev_str)
                if rep is not None and (
                    existing["repeat_count"] is None or rep > existing["repeat_count"]
                ):
                    existing["repeat_count"] = rep

    unread_today = set(today_eval.unread.get(device_id, set()))
    for (code, port_key), info in sorted(active_by_key.items()):
        out.append(
            {
                "day": day_iso,
                "device_id": device_id,
                "code": code,
                "port": port_key,
                "state": "active",
                "severity": info["severity"],
                "repeat_count": info["repeat_count"],
            }
        )
        open_risks[(code, port_key)] = (info["severity"], set(unread_today))

    disappeared = (
        set(open_risks) | set(trend_resolved) | set(trend_unconfirmed)
    ) - set(active_by_key)
    for code, port_key in sorted(disappeared):
        prev_open = open_risks.get((code, port_key))
        prior_unread = (
            set(prev_open[1]) if prev_open is not None and prev_open[1] is not None else None
        )
        if trend_has_unconfirmed and (code, port_key) in trend_unconfirmed:
            t_row = trend_unconfirmed[(code, port_key)]
            raw_reason = t_row.get("reason")
            reason = (
                str(raw_reason).strip()
                if isinstance(raw_reason, str) and raw_reason.strip()
                else (
                    disappearance_reason(
                        today_eval, device_id, code, prior_unread=prior_unread
                    )
                    or REASON_NOT_EVALUATED
                )
            )
            state = "unconfirmed"
            unconfirmed_reason: str | None = reason
        elif trend_has_unconfirmed and (code, port_key) in trend_resolved:
            state = "resolved"
            unconfirmed_reason = None
        else:
            reason_opt = disappearance_reason(
                today_eval, device_id, code, prior_unread=prior_unread
            )
            if reason_opt is None:
                state = "resolved"
                unconfirmed_reason = None
            else:
                state = "unconfirmed"
                unconfirmed_reason = reason_opt
        sev = (
            (prev_open[0] if prev_open is not None else None)
            or (
                str(trend_unconfirmed[(code, port_key)]["severity"])
                if (code, port_key) in trend_unconfirmed
                and isinstance(trend_unconfirmed[(code, port_key)].get("severity"), str)
                else None
            )
            or (
                str(trend_resolved[(code, port_key)]["severity"])
                if (code, port_key) in trend_resolved
                and isinstance(trend_resolved[(code, port_key)].get("severity"), str)
                else None
            )
        )
        out.append(
            {
                "day": day_iso,
                "device_id": device_id,
                "code": code,
                "port": port_key,
                "state": state,
                "severity": sev,
                "unconfirmed_reason": unconfirmed_reason,
            }
        )
        if state == "resolved":
            open_risks.pop((code, port_key), None)
        elif (code, port_key) not in open_risks:
            open_risks[(code, port_key)] = (sev, None)
    return out


def _eval_from_sqlite_day(
    device_id: str,
    day_row: dict[str, Any] | None,
    dev_row: dict[str, Any] | None,
    metric_row: dict[str, Any] | None,
) -> DayEvaluation | None:
    """Reconstruct single-device ``DayEvaluation`` from indexed v4 rows."""
    if day_row is None:
        return None
    has_analysis = bool(
        day_row.get("has_analysis_json") and day_row.get("high_risk_count") is not None
    )
    if not has_analysis:
        return None

    insp_obj = _parse_json_field((dev_row or {}).get("inspected"), dict)
    risks_list = _parse_json_field((dev_row or {}).get("risks"), list) or []
    warns_list = _parse_json_field((dev_row or {}).get("parse_warnings"), list) or []

    basic_st = (
        (metric_row or {}).get("basic_status")
        or (dev_row or {}).get("basic_status")
        or (insp_obj or {}).get("basic_status")
    )
    standard_st = (
        (metric_row or {}).get("standard_status")
        or (dev_row or {}).get("standard_status")
        or (insp_obj or {}).get("standard_status")
    )
    collected = (
        frozenset({device_id})
        if (basic_st == "ok" and standard_st == "ok")
        else frozenset()
    )

    risk_codes: dict[str, set[str]] = {}
    for row in risks_list:
        if isinstance(row, dict):
            code = str(row.get("code") or "").strip()
            if code:
                risk_codes.setdefault(device_id, set()).add(code)

    unread: dict[str, set[str]] = {}
    for row in warns_list:
        if isinstance(row, dict):
            secs = warning_unread_sections(row)
            if secs:
                unread.setdefault(device_id, set()).update(secs)

    if metric_row is not None and insp_obj is not None:
        if metric_row.get("cpu_percent") is None:
            unread.setdefault(device_id, set()).add("cpu")
        if metric_row.get("memory_percent") is None:
            unread.setdefault(device_id, set()).add("memory")
        if metric_row.get("ntp_synchronized") is None:
            unread.setdefault(device_id, set()).add("ntp")

    return DayEvaluation(
        collected=collected,
        risk_codes=risk_codes,
        unread=unread,
    )


def _sqlite_device_point(
    *,
    root: Path,
    device_id: str,
    day: date,
    in_inventory: bool,
    day_row: dict[str, Any] | None,
    dev_row: dict[str, Any] | None,
    metric_row: dict[str, Any] | None,
) -> dict[str, Any]:
    """Assemble one trend point from SQLite v4 rows with full read_model parity."""
    day_iso = day.isoformat()
    data_present = bool(day_row and day_row.get("data_present"))
    reports_present = bool(day_row and day_row.get("reports_present"))
    has_analysis = bool(
        day_row
        and day_row.get("has_analysis_json")
        and day_row.get("high_risk_count") is not None
    )
    analysis_corrupted = bool(day_row and day_row.get("has_analysis_json")) and not has_analysis

    insp_obj = _parse_json_field((dev_row or {}).get("inspected"), dict)
    risks_list = [
        r
        for r in (_parse_json_field((dev_row or {}).get("risks"), list) or [])
        if isinstance(r, dict)
    ]
    warn_count = _int((dev_row or {}).get("parse_warning_count")) or 0

    in_analysis = has_analysis and (insp_obj is not None or bool(risks_list))
    basic_st = (dev_row or {}).get("basic_status") or (insp_obj or {}).get("basic_status")
    standard_st = (dev_row or {}).get("standard_status") or (insp_obj or {}).get(
        "standard_status"
    )
    risk_level = (dev_row or {}).get("risk_level") or (insp_obj or {}).get("worst_severity")
    if risks_list:
        risk_level = _worst_sev(risk_level, *(r.get("severity") for r in risks_list))

    status = display_status(
        data_present=data_present,
        reports_present=reports_present,
        in_inventory=in_inventory,
        has_index_row=dev_row is not None,
        in_analysis=in_analysis,
        basic_status=str(basic_st) if basic_st is not None else None,
        standard_status=str(standard_st) if standard_st is not None else None,
        risk_level=str(risk_level) if risk_level is not None else None,
        has_parse_warnings=warn_count > 0,
        analysis_corrupted=analysis_corrupted,
    )

    score: int | None = None
    if in_analysis:
        if metric_row is not None and metric_row.get("device_score") is not None:
            score = _int(metric_row.get("device_score"))
        else:
            stored = _int((insp_obj or {}).get("device_score"))
            score = stored if stored is not None else calc_device_score(risks_list)

    if not data_present:
        present = False
    elif metric_row is not None and any(
        metric_row.get(col) is not None for col in _METRICS_DATA_DIR_COLUMNS
    ):
        present = True
    else:
        present = safe_is_dir(data_device_dir(device_id, day, root))

    m = metric_row if (present and metric_row is not None) else {}
    return {
        "date": day_iso,
        "present": present,
        "cpu": _num(m.get("cpu_percent")),
        "memory": _num(m.get("memory_percent")),
        "temp_max": _num(m.get("temp_max_c")),
        "if_up": _int(m.get("if_up")),
        "if_down": _int(m.get("if_down")),
        "if_total": _int(m.get("if_total")),
        "alarms_active": _int(m.get("alarms_active")),
        "logs_24h": _int(m.get("logs_24h")),
        "backup_bytes": _int(m.get("backup_bytes")),
        "status": status,
        "risk_level": str(risk_level) if risk_level is not None else None,
        "device_score": score,
    }


def _is_valid_basic_metric_row(row: dict[str, Any] | None) -> bool:
    if not isinstance(row, dict):
        return False
    if_total = _int(row.get("if_total"))
    if if_total is None or if_total <= 0:
        return False
    basic_st = row.get("basic_status")
    if basic_st is not None and str(basic_st).strip().lower() not in ("", "ok"):
        return False
    return True


def _has_comparable_port_counters(rows: list[dict[str, Any]]) -> bool:
    for row in rows:
        if not row.get("is_physical"):
            continue
        if (
            row.get("prev_in_errors") is not None
            and row.get("curr_in_errors") is not None
        ) or (
            row.get("prev_out_errors") is not None
            and row.get("curr_out_errors") is not None
        ):
            return True
    return False


def _load_cached_port_snapshot(
    *,
    root: Path,
    device_id: str,
    day_iso: str,
    snapshot_cache: dict[str, PortDaySnapshot | None],
    basic_status_cache: dict[date, dict[str, str | None]],
) -> PortDaySnapshot | None:
    if day_iso in snapshot_cache:
        return snapshot_cache[day_iso]
    try:
        day_obj = date.fromisoformat(day_iso)
    except ValueError:
        snapshot_cache[day_iso] = None
        return None
    if day_obj not in basic_status_cache:
        basic_status_cache[day_obj] = basic_statuses_for_day(root, day_obj)
    snap = load_device_port_snapshot(
        root,
        day_obj,
        device_id,
        basic_status=basic_status_cache[day_obj].get(device_id),
    )
    snapshot_cache[day_iso] = snap
    return snap


def _resolve_sqlite_port_counter_availability(
    *,
    root: Path,
    device_id: str,
    port_rows: list[dict[str, Any]],
    comparable_days: list[str],
    snapshot_cache: dict[str, PortDaySnapshot | None],
    basic_status_cache: dict[date, dict[str, str | None]],
) -> tuple[CounterAvailability, str | None]:
    """Determine per-port counter availability on the SQLite v4 fast path.

    Reuses the exact same per-port, same-direction overlap semantics as disk
    fallback:
    1. Fast path (0 disk reads): any physical row in ``port_transitions`` with
       non-NULL ``prev_*`` and ``curr_*`` in the same direction -> ``available``.
    2. Fewer than 2 comparable valid days -> ``insufficient_data``.
    3. Otherwise inspects consecutive snapshots newest-first (stopping on the
       first pair satisfying ``snapshots_have_comparable_counters``), matching
       disk fallback even when some structured port fields are NULL or disjoint.
    """
    if _has_comparable_port_counters(port_rows):
        return "available", None
    if len(comparable_days) < 2:
        return classify_counter_availability(
            valid_snapshot_count=len(comparable_days),
            has_comparable_counter_pair=False,
            any_physical_counter=False,
        )

    any_physical_counter = False
    next_valid_snap: PortDaySnapshot | None = None
    for day_iso in reversed(comparable_days):
        snap = _load_cached_port_snapshot(
            root=root,
            device_id=device_id,
            day_iso=day_iso,
            snapshot_cache=snapshot_cache,
            basic_status_cache=basic_status_cache,
        )
        if snap is None:
            # If the day directory expired from disk, stop bridging across the gap;
            # if it exists on disk with an unusable interfaces.json, skip it like disk fallback.
            try:
                day_obj = date.fromisoformat(day_iso)
                exists_on_disk = data_device_dir(device_id, day_obj, root).is_dir()
            except ValueError:
                exists_on_disk = False
            if not exists_on_disk:
                next_valid_snap = None
            continue
        if snapshot_has_physical_counters(snap):
            any_physical_counter = True
        if next_valid_snap is not None and snapshots_have_comparable_counters(
            snap, next_valid_snap
        ):
            return "available", None
        next_valid_snap = snap

    return classify_counter_availability(
        valid_snapshot_count=len(comparable_days),
        has_comparable_counter_pair=False,
        any_physical_counter=any_physical_counter,
    )


def _build_insights_payload(
    *,
    device_id: str,
    end: date,
    metric_rows: list[dict[str, Any]],
    fact_rows: list[dict[str, Any]],
    day_evaluations: dict[date, DayEvaluation | None],
    port_rows: list[dict[str, Any]],
    valid_basic_days_30: int,
    has_prior_port_baseline: bool,
    latest_valid_port_day: str | None,
    port_counter_availability: CounterAvailability,
    port_counter_reason: str | None,
    engine: str,
    metrics_source: dict[str, Any],
    recurrence_source: dict[str, Any],
    ports_source: dict[str, Any],
    correlations_source: dict[str, Any],
) -> dict[str, Any]:
    windows_meta = {
        f"{w}d": {
            "days": w,
            "start": (end - timedelta(days=w - 1)).isoformat(),
            "end": end.isoformat(),
        }
        for w in DEFAULT_WINDOWS
    }
    health_trends = compute_device_health_trends(
        metric_rows,
        end_day=end,
        windows=DEFAULT_WINDOWS,
        source=metrics_source,
    )
    risk_recurrence = analyze_device_recurrence(
        device_id,
        end_day=end,
        window_days=DEFAULT_RECURRENCE_WINDOW_DAYS,
        facts_rows=fact_rows,
        day_evaluations=day_evaluations,
        source=recurrence_source,
    )
    port_insights = analyze_device_port_history(
        device_id,
        end_day=end,
        transition_rows=port_rows,
        window_days=DEFAULT_PORT_WINDOW_DAYS,
        valid_basic_days=valid_basic_days_30,
        has_prior_baseline=has_prior_port_baseline,
        latest_valid_day=latest_valid_port_day,
        counter_availability=port_counter_availability,
        counter_unavailable_reason=port_counter_reason,
        source=ports_source,
    )
    config_correlations = analyze_config_risk_correlations(
        device_id,
        end_day=end,
        window_days=DEFAULT_RECURRENCE_WINDOW_DAYS,
        observation_window_days=CONFIG_CORRELATION_WINDOW_DAYS,
        metric_rows=metric_rows,
        facts_rows=fact_rows,
        day_evaluations=day_evaluations,
        recurrence_result=risk_recurrence,
        source=correlations_source,
    )
    return {
        "kind": "auxiliary_insights",
        "disclaimer": _INSIGHTS_DISCLAIMER,
        "source": {
            "engine": engine,
            "metrics": metrics_source,
            "recurrence": recurrence_source,
            "ports": ports_source,
            "correlations": correlations_source,
        },
        "windows": windows_meta,
        "health_trends": health_trends,
        "risk_recurrence": risk_recurrence,
        "ports": port_insights,
        "config_correlations": config_correlations,
    }


def _assemble_device_trend_from_disk(
    root: Path,
    device_id: str,
    end: date,
    days: int,
    *,
    inventory: list[dict[str, Any]],
    program_root: Path | None = None,
) -> dict[str, Any] | None:
    """Disk fallback path when SQLite v4 index is unavailable."""
    known = any(row.get("id") == device_id for row in inventory)
    span = _span(end, days)
    span_set = set(span)
    start_90 = end - timedelta(days=max(DEFAULT_WINDOWS) - 1)
    start_30 = end - timedelta(days=DEFAULT_RECURRENCE_WINDOW_DAYS - 1)
    corr_eval_start = start_30 - timedelta(days=1)
    query_start = min(span[0], start_90)

    disk_days = _date_dirs(root / "data") | _date_dirs(root / "reports")
    data_days = _date_dirs(root / "data")
    backup_dates_all = list_backup_dates_before(root, end + timedelta(days=1))
    analysis_cache: dict[date, dict[str, Any] | None] = {}
    basic_status_cache: dict[date, dict[str, str | None]] = {}

    def _get_analysis(day: date) -> dict[str, Any] | None:
        if day not in analysis_cache:
            analysis_cache[day] = (
                load_analysis(root, day) if day.isoformat() in disk_days else None
            )
        return analysis_cache[day]

    points_by_day: dict[date, dict[str, Any]] = {}
    metric_rows: list[dict[str, Any]] = []
    fact_rows: list[dict[str, Any]] = []
    open_risks_disk: dict[tuple[str, str], tuple[str | None, set[str] | None]] = {}
    day_evaluations: dict[date, DayEvaluation | None] = {}

    # Seed previous valid basic port snapshot strictly before start_30 for full parity with SQLite.
    prev_port_snap = find_previous_port_snapshot(
        root, start_30, device_id, basic_status_cache=basic_status_cache
    )
    has_prior_port_baseline = prev_port_snap is not None
    port_rows: list[dict[str, Any]] = []
    valid_port_days_30: list[str] = []
    any_physical_counter = (
        snapshot_has_physical_counters(prev_port_snap)
        if prev_port_snap is not None
        else False
    )
    has_comparable_counter_pair = False

    total_days = (end - query_start).days + 1
    for offset in range(total_days):
        day = query_start + timedelta(days=offset)
        day_iso = day.isoformat()
        exists_on_disk = day_iso in disk_days
        analysis = _get_analysis(day) if exists_on_disk else None

        if exists_on_disk:
            present, point, m_row = _disk_device_day_metrics(
                root,
                device_id,
                day,
                analysis,
                compute_config_domains=(day >= start_30),
                backup_dates=backup_dates_all,
            )
            if present or m_row["device_score"] is not None:
                known = True
            if any(
                m_row[k] is not None
                for k in (
                    "cpu_percent",
                    "memory_percent",
                    "temp_max_c",
                    "device_score",
                    "config_change_domains",
                )
            ):
                metric_rows.append(m_row)
            if day in span_set:
                points_by_day[day] = point
        elif day in span_set:
            points_by_day[day] = {
                "date": day_iso,
                "present": False,
                "cpu": None,
                "memory": None,
                "temp_max": None,
                "if_up": None,
                "if_down": None,
                "if_total": None,
                "alarms_active": None,
                "logs_24h": None,
                "backup_bytes": None,
            }

        step_facts = _advance_disk_risk_facts(day, device_id, analysis, open_risks_disk)
        if day >= corr_eval_start:
            day_evaluations[day] = (
                extract_day_evaluation(analysis) if analysis is not None else None
            )
            fact_rows.extend(step_facts)
        if day >= start_30 and day_iso in data_days:
            if day not in basic_status_cache:
                basic_status_cache[day] = basic_statuses_for_day(root, day)
            curr_snap = load_device_port_snapshot(
                root,
                day,
                device_id,
                basic_status=basic_status_cache[day].get(device_id),
            )
            if curr_snap is not None:
                known = True
                valid_port_days_30.append(day_iso)
                if snapshot_has_physical_counters(curr_snap):
                    any_physical_counter = True
                if prev_port_snap is not None:
                    port_rows.extend(
                        rec.as_dict()
                        for rec in compute_port_transitions(
                            prev_port_snap, curr_snap
                        )
                    )
                    if snapshots_have_comparable_counters(
                        prev_port_snap, curr_snap
                    ):
                        has_comparable_counter_pair = True
                prev_port_snap = curr_snap

    if not known:
        return None

    total_valid_snaps = len(valid_port_days_30) + (1 if has_prior_port_baseline else 0)
    port_counter_avail, port_counter_reason = classify_counter_availability(
        valid_snapshot_count=total_valid_snaps,
        has_comparable_counter_pair=(
            has_comparable_counter_pair or _has_comparable_port_counters(port_rows)
        ),
        any_physical_counter=any_physical_counter,
    )

    points = [points_by_day[day] for day in span]
    history = assemble_history(root, end, days, program_root=program_root)
    cells = next(
        (row.get("cells", []) for row in history["devices"] if row["device_id"] == device_id),
        [],
    )
    by_date = {cell.get("date"): cell for cell in cells}
    for point in points:
        cell = by_date.get(point["date"], {})
        point["status"] = cell.get("status")
        point["risk_level"] = cell.get("risk_level")
        point["device_score"] = cell.get("device_score")

    metrics_source = {
        "engine": "disk_fallback",
        "files": [
            "data/<day>/<device_id>/resources.json",
            "data/<day>/<device_id>/environment.json",
            "reports/<day>/analysis.json",
        ],
    }
    recurrence_source = {
        "engine": "disk_fallback",
        "files": ["reports/<day>/analysis.json"],
    }
    ports_source = {
        "engine": "disk_fallback",
        "files": ["data/<day>/<device_id>/interfaces.json"],
    }
    correlations_source = {
        "engine": "disk_fallback",
        "files": ["backups/<day>/<device_id>.cfg", "reports/<day>/analysis.json"],
    }
    return {
        "device_id": device_id,
        "end": end.isoformat(),
        "points": points,
        "insights": _build_insights_payload(
            device_id=device_id,
            end=end,
            metric_rows=metric_rows,
            fact_rows=fact_rows,
            day_evaluations=day_evaluations,
            port_rows=port_rows,
            valid_basic_days_30=len(valid_port_days_30),
            has_prior_port_baseline=has_prior_port_baseline,
            latest_valid_port_day=(
                valid_port_days_30[-1] if valid_port_days_30 else None
            ),
            port_counter_availability=port_counter_avail,
            port_counter_reason=port_counter_reason,
            engine="disk_fallback",
            metrics_source=metrics_source,
            recurrence_source=recurrence_source,
            ports_source=ports_source,
            correlations_source=correlations_source,
        ),
    }


def assemble_device_trend(
    root: Path,
    device_id: str,
    end: date,
    days: int,
    *,
    program_root: Path | None = None,
) -> dict[str, Any] | None:
    """Per-day measurements + 30/90d health trend, risk recurrence & port insights.

    Uses SQLite v4 (``device_metrics``, ``risk_facts``, ``port_transitions``,
    ``day_index``, ``device_index``) for millisecond read-only queries, falling
    back to on-disk JSON when the SQLite index is absent, unreadable, or older
    than v4.
    """
    if not DEVICE_ID_RE.fullmatch(device_id):
        return None
    inventory = load_inventory_full(root, program_root=program_root)
    in_inventory = any(row.get("id") == device_id for row in inventory)

    conn = open_index_readonly(cockpit_index_file(root))
    if conn is None or get_schema_version(conn) < 4:
        if conn is not None:
            conn.close()
        return _assemble_device_trend_from_disk(
            root,
            device_id,
            end,
            days,
            inventory=inventory,
            program_root=program_root,
        )

    span = _span(end, days)
    start_90 = end - timedelta(days=max(DEFAULT_WINDOWS) - 1)
    start_30 = end - timedelta(days=DEFAULT_RECURRENCE_WINDOW_DAYS - 1)
    corr_eval_start = start_30 - timedelta(days=1)
    query_start = min(span[0], start_90)
    query_start_iso = query_start.isoformat()
    end_iso = end.isoformat()
    start_30_iso = start_30.isoformat()
    corr_eval_start_iso = corr_eval_start.isoformat()

    try:
        day_rows = load_day_index_range(conn, query_start_iso, end_iso)
        dev_rows = load_device_index_range(conn, device_id, query_start_iso, end_iso)
        metric_rows_db = load_device_metrics_range(
            conn, device_id, query_start_iso, end_iso
        )
        fact_rows_db = load_risk_facts_range(
            conn, device_id, corr_eval_start_iso, end_iso
        )
        port_rows_db = load_port_transitions_range(
            conn, device_id, start_30_iso, end_iso
        )
        prior_basic_day_db = load_latest_valid_basic_day_before(
            conn, device_id, start_30_iso
        )
        known_in_db = in_inventory or bool(metric_rows_db) or bool(dev_rows)
        if not known_in_db:
            known_in_db = device_known_in_index(conn, device_id)
    finally:
        conn.close()

    if (
        day_rows is None
        or dev_rows is None
        or metric_rows_db is None
        or fact_rows_db is None
        or port_rows_db is None
        or prior_basic_day_db is None
    ):
        return _assemble_device_trend_from_disk(
            root,
            device_id,
            end,
            days,
            inventory=inventory,
            program_root=program_root,
        )

    # Detect any on-disk days within [query_start, end] not yet present in day_index.
    disk_days = _date_dirs(root / "data") | _date_dirs(root / "reports")
    data_days = _date_dirs(root / "data")
    unindexed_isos = {
        d_iso
        for d_iso in disk_days
        if query_start_iso <= d_iso <= end_iso and d_iso not in day_rows
    }

    metrics_by_day: dict[str, dict[str, Any]] = {
        str(row["day"]): row for row in metric_rows_db
    }
    fact_rows: list[dict[str, Any]] = list(fact_rows_db)
    port_rows: list[dict[str, Any]] = list(port_rows_db)
    unindexed_points: dict[str, dict[str, Any]] = {}
    unindexed_evals: dict[date, DayEvaluation | None] = {}
    unindexed_analyses: dict[date, dict[str, Any] | None] = {}
    unindexed_valid_port_days: set[str] = set()
    snapshot_cache: dict[str, PortDaySnapshot | None] = {}
    basic_status_cache: dict[date, dict[str, str | None]] = {}
    known = known_in_db

    if unindexed_isos:
        backup_dates_all = (
            list_backup_dates_before(root, end + timedelta(days=1))
            if any(d >= start_30_iso for d in unindexed_isos)
            else None
        )
        for d_iso in sorted(unindexed_isos):
            try:
                u_day = date.fromisoformat(d_iso)
            except ValueError:
                continue
            analysis = load_analysis(root, u_day)
            present, pt, m_row = _disk_device_day_metrics(
                root,
                device_id,
                u_day,
                analysis,
                compute_config_domains=(u_day >= start_30),
                backup_dates=backup_dates_all,
            )
            if present or m_row["device_score"] is not None:
                known = True
            summary = assemble_day(
                root, u_day, program_root=program_root, load_details=False
            )
            found = next((d for d in summary.devices if d.device_id == device_id), None)
            if found is not None:
                known = True
                pt["status"] = found.status
                pt["risk_level"] = found.risk_level
                pt["device_score"] = found.device_score
                if m_row["device_score"] is None:
                    m_row["device_score"] = found.device_score
            else:
                pt["status"] = (
                    summary.day_status
                    if not summary.data_present and not summary.reports_present
                    else "not_run"
                )
                pt["risk_level"] = None
                pt["device_score"] = None
            unindexed_points[d_iso] = pt
            if any(
                m_row[k] is not None
                for k in (
                    "cpu_percent",
                    "memory_percent",
                    "temp_max_c",
                    "device_score",
                    "config_change_domains",
                )
            ):
                metrics_by_day[d_iso] = m_row
            if u_day >= corr_eval_start:
                unindexed_analyses[u_day] = analysis
                unindexed_evals[u_day] = (
                    extract_day_evaluation(analysis) if analysis is not None else None
                )
            if u_day >= start_30 and d_iso in data_days:
                if u_day not in basic_status_cache:
                    basic_status_cache[u_day] = basic_statuses_for_day(root, u_day)
                curr_snap = load_device_port_snapshot(
                    root,
                    u_day,
                    device_id,
                    basic_status=basic_status_cache[u_day].get(device_id),
                )
                snapshot_cache[d_iso] = curr_snap
                if curr_snap is not None:
                    known = True
                    unindexed_valid_port_days.add(d_iso)
                    prev_snap = find_previous_port_snapshot(
                        root,
                        u_day,
                        device_id,
                        basic_status_cache=basic_status_cache,
                    )
                    if prev_snap is not None:
                        snapshot_cache[prev_snap.day.isoformat()] = prev_snap
                        port_rows.extend(
                            rec.as_dict()
                            for rec in compute_port_transitions(
                                prev_snap, curr_snap
                            )
                        )

    if not known:
        return None

    points: list[dict[str, Any]] = []
    for day in span:
        day_iso = day.isoformat()
        if day_iso in unindexed_points:
            points.append(unindexed_points[day_iso])
        else:
            points.append(
                _sqlite_device_point(
                    root=root,
                    device_id=device_id,
                    day=day,
                    in_inventory=in_inventory,
                    day_row=day_rows.get(day_iso),
                    dev_row=dev_rows.get(day_iso),
                    metric_row=metrics_by_day.get(day_iso),
                )
            )

    day_evaluations: dict[date, DayEvaluation | None] = {}
    for offset in range(DEFAULT_RECURRENCE_WINDOW_DAYS + 1):
        day = corr_eval_start + timedelta(days=offset)
        day_iso = day.isoformat()
        if day in unindexed_evals:
            day_evaluations[day] = unindexed_evals[day]
        else:
            day_evaluations[day] = _eval_from_sqlite_day(
                device_id,
                day_rows.get(day_iso),
                dev_rows.get(day_iso),
                metrics_by_day.get(day_iso),
            )

    if unindexed_analyses:
        db_facts_by_day: dict[str, list[dict[str, Any]]] = {}
        for row in fact_rows_db:
            db_facts_by_day.setdefault(str(row.get("day") or ""), []).append(row)
        open_risks_hybrid: dict[tuple[str, str], tuple[str | None, set[str] | None]] = {}
        for offset in range(DEFAULT_RECURRENCE_WINDOW_DAYS + 1):
            day = corr_eval_start + timedelta(days=offset)
            day_iso = day.isoformat()
            if day in unindexed_analyses:
                fact_rows.extend(
                    _advance_disk_risk_facts(
                        day, device_id, unindexed_analyses[day], open_risks_hybrid
                    )
                )
                continue
            ev_day = day_evaluations.get(day)
            unread_day = set(ev_day.unread.get(device_id, set())) if ev_day is not None else None
            for row in db_facts_by_day.get(day_iso, ()):
                code = str(row.get("code") or "").strip()
                if not code:
                    continue
                port_key = str(row.get("port") or "").strip()
                state = str(row.get("state") or "").strip().lower()
                sev_raw = row.get("severity")
                sev_val = str(sev_raw).strip() if isinstance(sev_raw, str) and sev_raw.strip() else None
                key = (code, port_key)
                if state == "active":
                    open_risks_hybrid[key] = (
                        sev_val,
                        set(unread_day) if unread_day is not None else None,
                    )
                elif state == "resolved":
                    open_risks_hybrid.pop(key, None)
                elif key not in open_risks_hybrid:
                    open_risks_hybrid[key] = (sev_val, None)

    valid_basic_days_30 = sorted(
        {
            d_iso
            for d_iso, row in metrics_by_day.items()
            if start_30_iso <= d_iso <= end_iso and _is_valid_basic_metric_row(row)
        }
        | unindexed_valid_port_days
    )

    # Locate the latest valid basic baseline strictly before start_30 without
    # truncating at the 90-day health-trend query window (matching disk fallback).
    prior_candidates: list[str] = []
    if prior_basic_day_db:
        prior_candidates.append(prior_basic_day_db)
    for row in port_rows:
        prev_d = row.get("prev_day")
        if isinstance(prev_d, str) and prev_d < start_30_iso:
            prior_candidates.append(prev_d)
    for d_iso, snap in snapshot_cache.items():
        if snap is not None and d_iso < start_30_iso:
            prior_candidates.append(d_iso)
    # Check any unindexed disk days inside [query_start, start_30) or earlier
    # if SQLite had no prior valid basic row yet.
    unindexed_prior_isos = sorted(
        (d for d in unindexed_isos if d < start_30_iso and d in data_days),
        reverse=True,
    )
    for d_iso in unindexed_prior_isos:
        snap = _load_cached_port_snapshot(
            root=root,
            device_id=device_id,
            day_iso=d_iso,
            snapshot_cache=snapshot_cache,
            basic_status_cache=basic_status_cache,
        )
        if snap is not None:
            prior_candidates.append(d_iso)
            break
    if not prior_candidates and any(d < start_30_iso for d in data_days):
        prior_snap_disk = find_previous_port_snapshot(
            root, start_30, device_id, basic_status_cache=basic_status_cache
        )
        if prior_snap_disk is not None:
            prior_iso_disk = prior_snap_disk.day.isoformat()
            snapshot_cache[prior_iso_disk] = prior_snap_disk
            prior_candidates.append(prior_iso_disk)

    prior_baseline_day: str | None = max(prior_candidates) if prior_candidates else None
    has_prior_port_baseline = prior_baseline_day is not None
    comparable_days = (
        [prior_baseline_day, *valid_basic_days_30]
        if prior_baseline_day is not None
        else list(valid_basic_days_30)
    )

    port_counter_avail, port_counter_reason = _resolve_sqlite_port_counter_availability(
        root=root,
        device_id=device_id,
        port_rows=port_rows,
        comparable_days=comparable_days,
        snapshot_cache=snapshot_cache,
        basic_status_cache=basic_status_cache,
    )

    engine = "sqlite_v4_with_disk_fallback" if unindexed_isos else "sqlite_v4"
    metrics_source: dict[str, Any] = {
        "engine": engine,
        "tables": ["device_metrics"],
    }
    recurrence_source: dict[str, Any] = {
        "engine": engine,
        "tables": ["risk_facts", "day_index", "device_index", "device_metrics"],
    }
    ports_source: dict[str, Any] = {
        "engine": engine,
        "tables": ["port_transitions", "device_metrics"],
    }
    correlations_source: dict[str, Any] = {
        "engine": engine,
        "tables": ["device_metrics", "risk_facts", "day_index", "device_index"],
    }
    if unindexed_isos:
        metrics_source["fallback_days"] = sorted(unindexed_isos)
        recurrence_source["fallback_days"] = sorted(
            d for d in unindexed_isos if d >= start_30_iso
        )
        ports_source["fallback_days"] = sorted(
            d for d in unindexed_isos if d >= start_30_iso
        )
        correlations_source["fallback_days"] = sorted(
            d for d in unindexed_isos if d >= corr_eval_start_iso
        )

    all_metric_rows = [metrics_by_day[k] for k in sorted(metrics_by_day)]
    return {
        "device_id": device_id,
        "end": end_iso,
        "points": points,
        "insights": _build_insights_payload(
            device_id=device_id,
            end=end,
            metric_rows=all_metric_rows,
            fact_rows=fact_rows,
            day_evaluations=day_evaluations,
            port_rows=port_rows,
            valid_basic_days_30=len(valid_basic_days_30),
            has_prior_port_baseline=has_prior_port_baseline,
            latest_valid_port_day=(
                valid_basic_days_30[-1] if valid_basic_days_30 else None
            ),
            port_counter_availability=port_counter_avail,
            port_counter_reason=port_counter_reason,
            engine=engine,
            metrics_source=metrics_source,
            recurrence_source=recurrence_source,
            ports_source=ports_source,
            correlations_source=correlations_source,
        ),
    }


def assemble_timeline(
    root: Path, end: date, days: int, *, program_root: Path | None = None
) -> dict[str, Any]:
    """Fleet per-day series from analysis.json + v1 status matrix."""
    series: list[dict[str, Any]] = []
    reports = RiskReports(root)
    for day in _span(end, days):
        analysis = load_analysis(root, day)
        point: dict[str, Any] = {
            "date": day.isoformat(),
            "data_present": safe_is_dir(data_day_dir(day, root)),
            "reports_present": safe_is_dir(reports_day_dir(day, root)),
            "has_analysis": analysis is not None,
        }
        if analysis is not None:
            charts = _obj(analysis.get("charts"))
            severity = {
                str(_obj(r).get("key")): _int(_obj(r).get("value"))
                for r in _list(charts.get("severity"))
            }
            trend = _obj(analysis.get("trend"))
            if (
                trend.get("available") is True
                and "unconfirmed" not in trend
                and isinstance(trend.get("resolved"), list)
                and trend["resolved"]
            ):
                trend = reports.normalize_trend(day, trend)
            profiles = _obj(analysis.get("profiles"))
            point.update(
                {
                    **_with_fleet_health(analysis),
                    "risk_level": analysis.get("risk_level"),
                    "inspected": _int(analysis.get("inspected_count")),
                    "counts": _obj(analysis.get("counts")),
                    "severity": severity,
                    "risk_rows": len(_list(analysis.get("risks"))),
                    "alarm_lines": len(_list(analysis.get("alarm_lines"))),
                    "trend_counts": _obj(trend.get("counts")),
                    # One per device and problem, as the pages list them; the count above has one per port.
                    "new_risks": sum(_obj(row).get("trend") == "new" for row in _list(analysis.get("risks")))
                    if trend.get("available") is True
                    else None,
                    "runs": {
                        name: {
                            "succeeded": _int(_obj(profiles.get(name)).get("succeeded")),
                            "failed": _int(_obj(profiles.get(name)).get("failed")),
                            "duration_s": _seconds_between(
                                _obj(profiles.get(name)).get("started_at"),
                                _obj(profiles.get(name)).get("finished_at"),
                            ),
                        }
                        for name in ("basic", "standard")
                    },
                }
            )
        series.append(point)
    matrix = assemble_history(root, end, days, program_root=program_root)
    return {"end": end.isoformat(), "series": series, "matrix": matrix}


# -------------------------------------------------------------------- quality


def _safe_raw_present(root: Path, day: date) -> bool | None:
    """Return whether ``raw/<day>`` exists, or ``None`` if ACL-isolated (e.g. ``aionweb`` on Windows)."""
    try:
        return (root / "raw" / day.isoformat()).is_dir()
    except OSError:
        return None


def _quality_freshness(
    root: Path, day: date, *, quality_generated_at: str | None
) -> dict[str, Any]:
    analysis = load_analysis(root, day)
    basic = _obj(_load_json(data_day_dir(day, root) / "summary_basic.json"))
    standard = _obj(_load_json(data_day_dir(day, root) / "summary_standard.json"))
    return {
        "quality_generated_at": quality_generated_at,
        "analysis_generated_at": analysis.get("generated_at") if isinstance(analysis, dict) else None,
        "basic_finished_at": basic.get("finished_at") if isinstance(basic.get("finished_at"), str) else None,
        "standard_finished_at": standard.get("finished_at") if isinstance(standard.get("finished_at"), str) else None,
        "raw_present": _safe_raw_present(root, day),
    }


def _sqlite_quality_dim(
    *,
    numerator: int,
    denominator: int,
    rate: float | None,
    status: str | None = None,
    excluded_count: int = 0,
    excluded_reasons: dict[str, int] | None = None,
    not_evaluated_reason: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_status = (
        status
        if status in (QUALITY_EVALUATED, QUALITY_NOT_EVALUATED)
        else (QUALITY_EVALUATED if denominator > 0 else QUALITY_NOT_EVALUATED)
    )
    out: dict[str, Any] = {
        "status": resolved_status,
        "numerator": numerator,
        "denominator": denominator,
        "rate": rate if resolved_status == QUALITY_EVALUATED else None,
        "excluded_count": excluded_count,
        "excluded_reasons": dict(excluded_reasons) if excluded_reasons else {},
        "not_evaluated_reason": not_evaluated_reason if resolved_status == QUALITY_NOT_EVALUATED else None,
    }
    if extra:
        out.update(extra)
    return out


def _quality_from_sqlite(root: Path, day: date) -> dict[str, Any] | None:
    """Reconstruct the LAN-282 day quality payload from SQLite v4 ``quality_day`` / ``quality_device``."""
    conn = open_index_readonly(cockpit_index_file(root))
    if conn is None:
        return None
    try:
        if get_schema_version(conn) < 4:
            return None
        day_iso = day.isoformat()
        day_rows = load_quality_day(conn, day_iso)
        dev_rows = load_quality_devices(conn, day_iso)
    finally:
        conn.close()

    if not day_rows:
        return None

    device_records: list[dict[str, Any]] = []
    reasons_by_profile_dim: dict[tuple[str, str], dict[str, int]] = {}
    excl_by_profile_dim: dict[tuple[str, str], dict[str, int]] = {}
    for row in dev_rows or ():
        profile = str(row.get("profile") or "")
        if profile not in QUALITY_PROFILES:
            continue
        details = _parse_json_field(row.get("details_json"), dict) or {}
        excl_map = _obj(details.get("excluded_reasons"))
        not_eval_map = _obj(details.get("not_evaluated_reasons"))
        tokens = _parse_json_field(row.get("unknown_tokens"), list) or []
        tokens_clean = [str(t) for t in tokens if isinstance(t, str)]

        for dim_key, raw_excl in excl_map.items():
            if isinstance(raw_excl, dict):
                bucket = excl_by_profile_dim.setdefault((profile, str(dim_key)), {})
                for r_key, r_cnt in raw_excl.items():
                    if isinstance(r_cnt, int) and not isinstance(r_cnt, bool):
                        bucket[str(r_key)] = bucket.get(str(r_key), 0) + r_cnt
        for dim_key, raw_reason in not_eval_map.items():
            if isinstance(raw_reason, str) and raw_reason:
                bucket = reasons_by_profile_dim.setdefault((profile, str(dim_key)), {})
                bucket[raw_reason] = bucket.get(raw_reason, 0) + 1

        def _dim_excl(key: str) -> dict[str, int]:
            raw = excl_map.get(key)
            if not isinstance(raw, dict):
                return {}
            return {
                str(k): int(v)
                for k, v in raw.items()
                if isinstance(v, int) and not isinstance(v, bool)
            }

        def _dim_reason(key: str) -> str | None:
            raw = not_eval_map.get(key)
            return str(raw) if isinstance(raw, str) and raw else None

        dims = {
            "collection_success": _sqlite_quality_dim(
                numerator=int(row.get("collection_ok") or 0),
                denominator=int(row.get("collection_attempted") or 0),
                rate=_num(row.get("collection_rate")),
                status=str(row.get("collection_status") or ""),
                excluded_reasons=_dim_excl("collection_success"),
                not_evaluated_reason=_dim_reason("collection_success"),
            ),
            "command_success": _sqlite_quality_dim(
                numerator=int(row.get("command_ok") or 0),
                denominator=int(row.get("command_applicable") or 0),
                rate=_num(row.get("command_rate")),
                status=str(row.get("command_status") or ""),
                excluded_count=int(row.get("command_excluded") or 0),
                excluded_reasons=_dim_excl("command_success"),
                not_evaluated_reason=_dim_reason("command_success"),
            ),
            "output_completeness": _sqlite_quality_dim(
                numerator=int(row.get("output_complete") or 0),
                denominator=int(row.get("output_verifiable") or 0),
                rate=_num(row.get("output_rate")),
                status=str(row.get("output_status") or ""),
                excluded_reasons=_dim_excl("output_completeness"),
                not_evaluated_reason=_dim_reason("output_completeness"),
                extra={"raw_expired_count": int(row.get("output_raw_expired") or 0)},
            ),
            "parse_success": _sqlite_quality_dim(
                numerator=int(row.get("parse_accepted") or 0),
                denominator=int(row.get("parse_evaluated") or 0),
                rate=_num(row.get("parse_rate")),
                status=str(row.get("parse_status") or ""),
                excluded_reasons=_dim_excl("parse_success"),
                not_evaluated_reason=_dim_reason("parse_success"),
                extra={
                    "ok_count": int(row.get("parse_ok") or 0),
                    "field_missing_count": int(row.get("parse_field_missing") or 0),
                    "parse_partial_count": int(row.get("parse_partial") or 0),
                    "parse_failed_count": int(row.get("parse_failed") or 0),
                    "not_evaluated_count": int(row.get("parse_not_evaluated") or 0),
                    "partial_sections": list(_list(details.get("partial_sections"))),
                    "failed_sections": list(_list(details.get("failed_sections"))),
                },
            ),
            "field_coverage": _sqlite_quality_dim(
                numerator=int(row.get("field_present") or 0),
                denominator=int(row.get("field_applicable") or 0),
                rate=_num(row.get("field_rate")),
                status=str(row.get("field_status") or ""),
                excluded_reasons=_dim_excl("field_coverage"),
                not_evaluated_reason=_dim_reason("field_coverage"),
                extra={
                    "missing_fields": list(_list(details.get("missing_fields"))),
                    "inventory_fallback_fields": list(_list(details.get("inventory_fallback_fields"))),
                    "command_fallback_fields": list(_list(details.get("command_fallback_fields"))),
                },
            ),
            "unknown_content": _sqlite_quality_dim(
                numerator=int(row.get("unknown_lines") or 0),
                denominator=int(row.get("candidate_lines") or 0),
                rate=_num(row.get("unknown_rate")),
                status=str(row.get("unknown_status") or ""),
                excluded_reasons=_dim_excl("unknown_content"),
                not_evaluated_reason=_dim_reason("unknown_content"),
                extra={
                    "candidate_line_count": int(row.get("candidate_lines") or 0),
                    "unknown_line_count": int(row.get("unknown_lines") or 0),
                    "unknown_line_rate": _num(row.get("unknown_rate")),
                    "unknown_tokens": tokens_clean,
                    "unknown_tokens_by_section": _obj(details.get("unknown_tokens_by_section")),
                },
            ),
            "capability_coverage": _sqlite_quality_dim(
                numerator=int(row.get("capability_evaluated") or 0),
                denominator=int(row.get("capability_applicable") or 0),
                rate=_num(row.get("capability_rate")),
                status=str(row.get("capability_status") or ""),
                excluded_count=int(row.get("capability_excluded") or 0),
                excluded_reasons=_dim_excl("capability_coverage"),
                not_evaluated_reason=_dim_reason("capability_coverage"),
                extra={"uncovered_sections": list(_list(details.get("uncovered_sections")))},
            ),
        }
        device_records.append(
            {
                "device_id": str(row["device_id"]),
                "profile": profile,
                "vendor": str(row.get("vendor") or "unknown"),
                "model": str(row.get("model") or "unknown"),
                "software_version": str(row.get("software_version") or "unknown"),
                "device_type": str(row.get("device_type") or "unknown"),
                "dimensions": dims,
            }
        )

    def _pooled_reason(profile: str, dim_key: str, *, denominator: int, raw_expired: int = 0) -> str | None:
        if denominator > 0:
            return None
        if dim_key == "output_completeness" and raw_expired > 0:
            return "raw_expired"
        counts = reasons_by_profile_dim.get((profile, dim_key))
        if not counts:
            return None
        return max(sorted(counts), key=lambda k: counts[k])

    profiles_out: dict[str, Any] = {}
    groups_out: list[dict[str, Any]] = []
    generated_at: str | None = None
    schema_version = QUALITY_SCHEMA_VERSION

    for row in day_rows:
        profile = str(row.get("profile") or "")
        if profile not in QUALITY_PROFILES:
            continue
        if generated_at is None and isinstance(row.get("evaluated_at"), str):
            generated_at = str(row["evaluated_at"])
        if isinstance(row.get("schema_version"), int):
            schema_version = int(row["schema_version"])
        tokens = _parse_json_field(row.get("unknown_tokens"), list) or []
        tokens_clean = [str(t) for t in tokens if isinstance(t, str)]
        raw_exp = int(row.get("output_raw_expired") or 0)
        profiles_out[profile] = {
            "device_count": int(row.get("device_count") or 0),
            "dimensions": {
                "collection_success": _sqlite_quality_dim(
                    numerator=int(row.get("collection_ok") or 0),
                    denominator=int(row.get("collection_attempted") or 0),
                    rate=_num(row.get("collection_rate")),
                    excluded_reasons=excl_by_profile_dim.get((profile, "collection_success")),
                    not_evaluated_reason=_pooled_reason(
                        profile, "collection_success", denominator=int(row.get("collection_attempted") or 0)
                    ),
                ),
                "command_success": _sqlite_quality_dim(
                    numerator=int(row.get("command_ok") or 0),
                    denominator=int(row.get("command_applicable") or 0),
                    rate=_num(row.get("command_rate")),
                    excluded_count=int(row.get("command_excluded") or 0),
                    excluded_reasons=excl_by_profile_dim.get((profile, "command_success")),
                    not_evaluated_reason=_pooled_reason(
                        profile, "command_success", denominator=int(row.get("command_applicable") or 0)
                    ),
                ),
                "output_completeness": _sqlite_quality_dim(
                    numerator=int(row.get("output_complete") or 0),
                    denominator=int(row.get("output_verifiable") or 0),
                    rate=_num(row.get("output_rate")),
                    status=str(row.get("output_status") or ""),
                    excluded_reasons=excl_by_profile_dim.get((profile, "output_completeness")),
                    not_evaluated_reason=_pooled_reason(
                        profile,
                        "output_completeness",
                        denominator=int(row.get("output_verifiable") or 0),
                        raw_expired=raw_exp,
                    ),
                    extra={"raw_expired_count": raw_exp},
                ),
                "parse_success": _sqlite_quality_dim(
                    numerator=int(row.get("parse_accepted") or 0),
                    denominator=int(row.get("parse_evaluated") or 0),
                    rate=_num(row.get("parse_rate")),
                    excluded_reasons=excl_by_profile_dim.get((profile, "parse_success")),
                    not_evaluated_reason=_pooled_reason(
                        profile, "parse_success", denominator=int(row.get("parse_evaluated") or 0)
                    ),
                    extra={
                        "ok_count": int(row.get("parse_ok") or 0),
                        "field_missing_count": int(row.get("parse_field_missing") or 0),
                        "parse_partial_count": int(row.get("parse_partial") or 0),
                        "parse_failed_count": int(row.get("parse_failed") or 0),
                        "not_evaluated_count": int(row.get("parse_not_evaluated") or 0),
                    },
                ),
                "field_coverage": _sqlite_quality_dim(
                    numerator=int(row.get("field_present") or 0),
                    denominator=int(row.get("field_applicable") or 0),
                    rate=_num(row.get("field_rate")),
                    excluded_reasons=excl_by_profile_dim.get((profile, "field_coverage")),
                    not_evaluated_reason=_pooled_reason(
                        profile, "field_coverage", denominator=int(row.get("field_applicable") or 0)
                    ),
                ),
                "unknown_content": _sqlite_quality_dim(
                    numerator=int(row.get("unknown_lines") or 0),
                    denominator=int(row.get("candidate_lines") or 0),
                    rate=_num(row.get("unknown_rate")),
                    excluded_reasons=excl_by_profile_dim.get((profile, "unknown_content")),
                    not_evaluated_reason=_pooled_reason(
                        profile, "unknown_content", denominator=int(row.get("candidate_lines") or 0)
                    ),
                    extra={
                        "candidate_line_count": int(row.get("candidate_lines") or 0),
                        "unknown_line_count": int(row.get("unknown_lines") or 0),
                        "unknown_line_rate": _num(row.get("unknown_rate")),
                        "unknown_tokens": tokens_clean,
                    },
                ),
                "capability_coverage": _sqlite_quality_dim(
                    numerator=int(row.get("capability_evaluated") or 0),
                    denominator=int(row.get("capability_applicable") or 0),
                    rate=_num(row.get("capability_rate")),
                    excluded_count=int(row.get("capability_excluded") or 0),
                    excluded_reasons=excl_by_profile_dim.get((profile, "capability_coverage")),
                    not_evaluated_reason=_pooled_reason(
                        profile, "capability_coverage", denominator=int(row.get("capability_applicable") or 0)
                    ),
                ),
            },
        }
        parsed_groups = _parse_json_field(row.get("groups_json"), list) or []
        for grp in parsed_groups:
            if isinstance(grp, dict):
                groups_out.append(grp)

    if not profiles_out:
        return None
    return {
        "schema_version": schema_version,
        "date": day.isoformat(),
        "generated_at": generated_at,
        "profiles": profiles_out,
        "groups": groups_out,
        "devices": device_records,
    }


def assemble_quality(
    root: Path, day: date, *, program_root: Path | None = None
) -> dict[str, Any]:
    """Read-only 7-dimension quality payload for one day (LAN-282 / LAN-288).

    Prefers ``reports/<day>/quality.json``; falls back to SQLite v4
    ``quality_day`` + ``quality_device``. Never recomputes formulas or alters
    denominators, exclusions, or risk grades. Missing data returns an explicit
    ``available=False`` empty state.
    """
    del program_root  # quality files & sqlite live strictly under the data root
    payload = load_day_quality(day, root=root)
    engine = "quality_json"
    if payload is None:
        payload = _quality_from_sqlite(root, day)
        engine = "sqlite_v4" if payload is not None else "none"

    if payload is None:
        return {
            "schema_version": QUALITY_SCHEMA_VERSION,
            "date": day.isoformat(),
            "available": False,
            "reason": "quality_missing",
            "generated_at": None,
            "source": {"engine": "none"},
            "freshness": _quality_freshness(root, day, quality_generated_at=None),
            "profiles": None,
            "groups": [],
            "devices": [],
        }

    gen = payload.get("generated_at")
    gen_str = str(gen) if isinstance(gen, str) and gen.strip() else None
    return {
        "schema_version": int(payload.get("schema_version") or QUALITY_SCHEMA_VERSION),
        "date": str(payload.get("date") or day.isoformat()),
        "available": True,
        "reason": None,
        "generated_at": gen_str,
        "source": {"engine": engine},
        "freshness": _quality_freshness(root, day, quality_generated_at=gen_str),
        "profiles": payload.get("profiles"),
        "groups": payload.get("groups") or [],
        "devices": payload.get("devices") or [],
    }
