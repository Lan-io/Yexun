"""The nights of one risk (LAN-253): on the report, gone, or not known. Read only.

A device's band shows its worst level per night; it cannot show that one of its problems
was away for a few nights in between. This reads the same ``analysis.json`` files, by
device and risk code. The hold list uses the same reader. It works out no level and
changes none.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NamedTuple

from aion.analysis.day_trends import risk_keys
from aion.analysis.load_day import SECTION_LABELS
from aion.cockpit.read_model import load_analysis, load_inventory_meta

RISK_NIGHTS_DEFAULT_DAYS = 30
RISK_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# One night of one risk. Only ``absent`` says the problem was gone that night.
NIGHT_PRESENT = "present"
NIGHT_ABSENT = "absent"
NIGHT_NO_REPORT = "no_report"
NIGHT_NOT_COLLECTED = "not_collected"
# The device answered, but the one thing this risk is judged by could not be read that night.
NIGHT_NOT_EVALUATED = "not_evaluated"

# What each risk is judged by (``risk_engine.collect_risks``). ``collect_fail`` and
# ``backup_missing`` need nothing more: both are on the report whenever they are not known to be fine.
_NEEDS = {
    "env_fan_fault": {"fans"},
    "env_power_fault": {"power"},
    "temperature_abnormal": {"temperature"},
    "ntp_unsync": {"ntp"},
    "cpu_critical": {"cpu"},
    "cpu_high": {"cpu"},
    "mem_critical": {"memory"},
    "mem_high": {"memory"},
}
_ALARM_NEEDS = {"alarms", "logs"}
# A file that is broken or missing takes everything in it along.
_FILE_SECTIONS = {
    "environment.json": {"fans", "power", "temperature"},
    "alarms.json": _ALARM_NEEDS,
    "clock.json": {"ntp"},
    "resources.json": {"cpu", "memory"},
}
_FILE_CODES = {"json_invalid", "json_unexpected_type", "missing_file"}
_VALUES = {"cpu": "cpu_percent", "memory": "memory_percent", "ntp": "ntp_synchronized"}
_SEEN_BEFORE_DAYS = 30


class _OnReport(NamedTuple):
    severity: str
    ports: tuple[str, ...]


class _Night(NamedTuple):
    collected: set[str]
    risks: dict[tuple[str, str], _OnReport]
    # Device: the sections nobody could read that night.
    unread: dict[str, set[str]]


def _unread(warning: dict[str, Any]) -> set[str]:
    """The sections one 解析提示 is about. The report says 「状态未评估，不得当作正常」 for them."""
    code, file = warning.get("code"), str(warning.get("file"))
    if code in _FILE_CODES:
        return _FILE_SECTIONS.get(file, set())
    if code == "log_timestamps_unparsed":
        return {"logs"}
    # The warning names its section only in its text, which always starts with the label.
    text = str(warning.get("message"))
    return {key for key, label in SECTION_LABELS.items() if text.startswith(label)}


def _collected(row: dict[str, Any]) -> bool:
    """Both passes count: CPU and memory come from basic, so without it they are not known."""
    # "inspected" also lists devices whose collection failed. Without a record of the basic pass
    # the report writes "data" or "—" (``risk_engine._status_label``): nobody knows, so not collected.
    return row.get("standard_status") == "ok" and row.get("basic_status", "ok") == "ok"


class RiskReports:
    """What each night's report says about a risk. Each report is read at most once per instance.

    Shared by the hold list and the nights of one risk (LAN-253), so both tell the same story.
    """

    def __init__(self, root: Path) -> None:
        self._root = root
        self._days: dict[date, _Night | None] = {}

    def night(self, day: date, device_id: str, code: str) -> tuple[str, str | None]:
        """State of one risk on one night, with its level when it was on the report."""
        found = self._load(day)
        if found is None:
            return NIGHT_NO_REPORT, None
        if (device_id, code) in found.risks:
            return NIGHT_PRESENT, found.risks[(device_id, code)].severity
        # A device that was not collected cannot show that the problem is gone, and neither can
        # one whose fans were not read say that the fan is fine.
        if device_id not in found.collected:
            return NIGHT_NOT_COLLECTED, None
        return (NIGHT_ABSENT if self._evaluated(day, device_id, code) else NIGHT_NOT_EVALUATED), None

    def _evaluated(self, day: date, device_id: str, code: str) -> bool:
        found = self._load(day)
        if found is None:
            return False
        # The report drops the environment row while a power alarm says the same (``collect_risks``).
        if code == "env_power_fault" and (device_id, "alarm_power_fault") in found.risks:
            return False
        needs = _ALARM_NEEDS if code.startswith("alarm_") else _NEEDS.get(code, set())
        missing = needs & found.unread.get(device_id, set())
        if not missing:
            return True
        # Some models never answer one of the two alarm sources. A risk that was seen without that
        # source came from the other one, which was read tonight. Else no hold there would ever end.
        for back in range(1, _SEEN_BEFORE_DAYS + 1):
            before = self._load(day - timedelta(days=back))
            if before is not None and (device_id, code) in before.risks:
                return missing <= before.unread.get(device_id, set())
        return False

    def ports(self, day: date, device_id: str, code: str) -> list[str]:
        """The ports a port problem was about that night, spelled one way. Empty for any other risk."""
        found = self._load(day)
        row = found.risks.get((device_id, code)) if found else None
        return list(row.ports) if row else []

    def codes(self, day: date, device_id: str) -> set[str]:
        found = self._load(day)
        return {code for device, code in found.risks if device == device_id} if found else set()

    def _load(self, day: date) -> _Night | None:
        if day not in self._days:
            self._days[day] = self._read(day)
        return self._days[day]

    def _read(self, day: date) -> _Night | None:
        analysis = load_analysis(self._root, day)
        if analysis is None:
            return None

        def rows(key: str) -> list[dict[str, Any]]:
            value = analysis.get(key)
            return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []

        risks: dict[tuple[str, str], _OnReport] = {}
        for row in rows("risks"):
            key = (str(row.get("device_id")), str(row.get("code")))
            level = str(row.get("severity"))  # P0..P3: load_analysis refuses a report with any other
            before = risks.get(key, _OnReport(level, ()))
            ports = (port for _, _, port in risk_keys(row) if port)
            # Several rows of one code: the worst level, all ports.
            risks[key] = _OnReport(min(level, before.severity), tuple(sorted({*before.ports, *ports})))
        unread: dict[str, set[str]] = {}
        for row in rows("parse_warnings"):
            unread.setdefault(str(row.get("device_id")), set()).update(_unread(row))
        for row in rows("inspected"):
            # An empty value is a pass that did not bring it. A report without the field says nothing.
            gone = {key for key, name in _VALUES.items() if row.get(name, 0) is None}
            unread.setdefault(str(row.get("device_id")), set()).update(gone)
        return _Night({str(r.get("device_id")) for r in rows("inspected") if _collected(r)}, risks, unread)


def assemble_risk_nights(
    root: Path,
    day: date,
    device_id: str,
    days: int,
    *,
    code: str | None = None,
    program_root: Path | None = None,
) -> dict[str, Any] | None:
    """``days`` nights up to ``day``, oldest first, for one code or for every code seen in them.

    None: the device is neither in the inventory nor on any of these reports. A code that
    was never seen is not an error: its nights say ``absent`` where the device was collected.

    The report keeps one row per device and code, so 端口 Down on one port last week and on
    another tonight are one risk here, while the report calls tonight's 新增. ``ports`` tells
    such nights apart.
    """
    window = [day - timedelta(days=back) for back in range(days - 1, -1, -1)]
    reports = RiskReports(root)
    seen = {found for night in window for found in reports.codes(night, device_id)}
    if not seen and device_id not in {str(row["id"]) for row in load_inventory_meta(root, program_root=program_root)}:
        return None

    risks = []
    for name in [code] if code else sorted(seen):
        nights = []
        for night in window:
            state, severity = reports.night(night, device_id, name)
            ports = reports.ports(night, device_id, name)
            nights.append({"date": night.isoformat(), "state": state, "severity": severity, "ports": ports})
        risks.append({"code": name, "nights": nights})
    # What is on the newest report first, the worst first.
    risks.sort(key=lambda risk: (risk["nights"][-1]["state"] != NIGHT_PRESENT, risk["nights"][-1]["severity"] or "P9"))
    return {"end": day.isoformat(), "device_id": device_id, "risks": risks}
