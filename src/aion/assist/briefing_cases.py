"""Made-up nights for trying the briefing prompt (LAN-254): no data root, no real device.

``scripts/eval_assist.py --briefing-cases`` runs them against a model host. The sentences are
the rule engine's (``aion.analysis.risk_engine``); names are ``SITE-*``. The sample data root of
LAN-178 has one P3 device and nothing else, too calm to judge an order.
"""

from __future__ import annotations

from typing import Any

CASE_INVENTORY: list[dict[str, Any]] = [
    {"id": "dev-01", "hostname": "SITE-A-Core-S12700", "vendor": "Huawei", "role": "core", "management_ip": "192.0.2.1"},
    {"id": "dev-02", "hostname": "SITE-B-Border-USG6650", "vendor": "Huawei", "role": "firewall", "management_ip": "192.0.2.2"},
    {"id": "dev-03", "hostname": "SITE-A-3F-Access-S5720", "vendor": "Huawei", "role": "access", "management_ip": "192.0.2.3"},
    {"id": "dev-04", "hostname": "SITE-A-7F-Access-LSW6600", "vendor": "DPtech", "role": "access", "management_ip": "192.0.2.4"},
    {"id": "dev-05", "hostname": "SITE-B-Agg-S7506", "vendor": "H3C", "role": "aggregation", "management_ip": "192.0.2.5"},
    {"id": "dev-06", "hostname": "SITE-A-ADX3000", "vendor": "DPtech", "role": "adc", "management_ip": "192.0.2.6"},
]
_BY_ID = {row["id"]: row for row in CASE_INVENTORY}


def _risk(device: str, severity: str, code: str, problem: str, impact: str, days: int) -> dict[str, Any]:
    row = _BY_ID[device]
    return {
        **{k: row[k] for k in ("hostname", "vendor", "role")},
        "device_id": device,
        "severity": severity,
        "code": code,
        "problem": problem,
        "impact": impact,
        "consecutive_days": days,
        "trend_label": "新增" if days == 1 else "历史未恢复",
    }


_LOST = "SSH connect timed out"
_CORE_LOST = _risk(
    "dev-01", "P0", "collect_fail", f"采集失败（basic：{_LOST}；standard：{_LOST}）",
    "核心或关键设备当日未完成巡检，状态不可见，可能掩盖故障。", 1,
)
_ACCESS_LOST = _risk(
    "dev-03", "P1", "collect_fail", f"采集失败（basic：{_LOST}；standard：{_LOST}）", "该设备当日巡检未成功，相关指标缺失。", 1,
)
_FAN = _risk(
    "dev-04", "P1", "env_fan_fault", "风扇故障（环境表）：0/FAN0", "散热能力下降，可能导致温度升高、降频或硬件损坏。", 30,
)
_POWER = _risk(
    "dev-05", "P1", "env_power_fault", "电源模块故障（环境表）：1/PWR2", "电源冗余下降或单电源运行，再有故障可能导致设备掉电。", 1,
)
_CPU = _risk("dev-02", "P2", "cpu_critical", "CPU 使用率 91%（≥90%）", "控制面或转发面可能已接近过载。", 3)
_NTP = _risk("dev-06", "P3", "ntp_unsync", "NTP 未同步（unsynchronized; stratum=16）", "日志与告警时间不准，排障无法与其它设备对齐。", 30)


_LEVEL = {"P0": "CRITICAL", "P1": "HIGH", "P2": "MEDIUM"}


def _busiest(values: dict[str, float], down: set[str]) -> list[dict[str, Any]]:
    rows = [{"device_id": d, "hostname": _BY_ID[d]["hostname"], "value": v} for d, v in values.items() if d not in down]
    return sorted(rows, key=lambda row: -row["value"])[:5]


def _night(*risks: dict[str, Any], failed: int = 0, cpu: dict[str, float] | None = None) -> dict[str, Any]:
    total = len(CASE_INVENTORY)
    serious = {r["device_id"] for r in risks if r["severity"] != "P3"}
    codes = [r["code"] for r in risks]
    down = {r["device_id"] for r in risks if r["code"] == "collect_fail"}
    busy = {"dev-01": 21.0, "dev-02": 91.0 if "cpu_critical" in codes else 38.0, "dev-03": 9.0, "dev-04": 12.0, "dev-05": 26.0, "dev-06": 5.0}
    return {
        "date": "2026-12-23",
        "risk_level": _LEVEL.get(min((r["severity"] for r in risks), default=""), "LOW"),
        "inventory_total": total,
        "inspected_count": total - failed,
        "healthy_devices": total - len(serious),
        "healthy_rate": (total - len(serious)) * 100 // total,
        "profiles": {
            name: {"present": True, "eligible": total, "succeeded": total - failed, "failed": failed}
            for name in ("basic", "standard")
        },
        "counts": {
            "fail_devices": failed,
            "alarm_devices": 0,
            "resource_high": codes.count("cpu_critical"),
            "ntp_unsync": codes.count("ntp_unsync"),
            "backup_missing": 0,
            "backup_changed": 0,
            "inspected": total - failed,
            "risk_devices": len({r["device_id"] for r in risks}),
        },
        "risks": list(risks),
        "trend": {"available": True, "counts": {"new": sum(1 for r in risks if r["consecutive_days"] == 1)}},
        "top_cpu": _busiest({**busy, **(cpu or {})}, down),
        "top_memory": _busiest({"dev-01": 44.0, "dev-02": 52.0, "dev-03": 31.0, "dev-04": 49.0, "dev-05": 40.0, "dev-06": 12.0}, down),
        "backup_summary": f"配置备份 {total - failed}/{total}",
    }


#: Case name to one ``analysis.json``, cut to what the briefing reads.
CASES: dict[str, dict[str, Any]] = {
    "one-fault": _night(_FAN),
    "no-fault": _night(),
    "hints-only": _night(_NTP),
    "several-faults": _night(_FAN, _POWER, _CPU, _NTP),
    "one-held": _night(_FAN, _CPU),
    "all-held": _night(_FAN, _CPU),
    "held-busy": _night(_FAN, _POWER, cpu={"dev-04": 88.0}),
    "collect-failed": _night(_CORE_LOST, _ACCESS_LOST, _FAN, failed=2),
}

_FAN_HELD = {"device_id": "dev-04", "code": "env_fan_fault", "state": "active"}
#: Holds of a case. The fan waits for a spare part. 「one-held」: only the firewall is left.
#: 「all-held」: nothing is left. 「held-busy」: the device on hold also has the highest CPU.
CASE_HOLDS: dict[str, list[dict[str, Any]]] = {
    "one-held": [_FAN_HELD],
    "all-held": [_FAN_HELD, {"device_id": "dev-02", "code": "cpu_critical", "state": "active"}],
    "held-busy": [_FAN_HELD],
}
