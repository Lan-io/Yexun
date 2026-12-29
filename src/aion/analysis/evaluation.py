"""Single source of truth for whether a disappeared risk was actually evaluated (LAN-279).

Shared by ``day_trends`` (report generation) and ``cockpit.risk_nights`` (30-night risk
timeline, hold auto-end, and legacy report compatibility). Pure read-only logic over an
``analysis.json`` payload; never imports ``cockpit`` or ``collect`` and never calls a model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aion.analysis.load_day import SECTION_LABELS

# One night of one risk. Only ``absent`` says the problem was confirmed gone that night.
NIGHT_PRESENT = "present"
NIGHT_ABSENT = "absent"
NIGHT_NO_REPORT = "no_report"
NIGHT_NOT_COLLECTED = "not_collected"
NIGHT_NOT_EVALUATED = "not_evaluated"

REASON_NOT_COLLECTED = NIGHT_NOT_COLLECTED
REASON_NOT_EVALUATED = NIGHT_NOT_EVALUATED

REASON_LABELS: dict[str, str] = {
    REASON_NOT_COLLECTED: "未采集",
    REASON_NOT_EVALUATED: "未评估",
}

# What each risk is judged by (``risk_engine.collect_risks``).
# ``collect_fail`` and ``backup_missing`` have no extra section dependency beyond whole-device
# collection completeness (basic == "ok" and standard == "ok").
_NEEDS: dict[str, frozenset[str]] = {
    "env_fan_fault": frozenset({"fans"}),
    "env_power_fault": frozenset({"power"}),
    "temperature_abnormal": frozenset({"temperature"}),
    "ntp_unsync": frozenset({"ntp"}),
    "cpu_critical": frozenset({"cpu"}),
    "cpu_high": frozenset({"cpu"}),
    "mem_critical": frozenset({"memory"}),
    "mem_high": frozenset({"memory"}),
    # LAN-279: risk_engine drops kind=="other" from recent_logs, so alarm_other depends only on alarms.
    "alarm_other": frozenset({"alarms"}),
}
_ALARM_NEEDS: frozenset[str] = frozenset({"alarms", "logs"})

# A file that is broken or missing invalidates every section read from it.
_FILE_SECTIONS: dict[str, frozenset[str]] = {
    "environment.json": frozenset({"fans", "power", "temperature"}),
    "alarms.json": _ALARM_NEEDS,
    "clock.json": frozenset({"ntp"}),
    "resources.json": frozenset({"cpu", "memory"}),
}
_FILE_CODES: frozenset[str] = frozenset(
    {"json_invalid", "json_unexpected_type", "missing_file"}
)
_INSPECTED_VALUES: dict[str, str] = {
    "cpu": "cpu_percent",
    "memory": "memory_percent",
    "ntp": "ntp_synchronized",
}


@dataclass(frozen=True)
class DayEvaluation:
    """Per-day collection and section-evaluation facts extracted from an analysis payload."""

    collected: frozenset[str]
    risk_codes: dict[str, set[str]]
    unread: dict[str, set[str]]


def risk_needs(code: str) -> frozenset[str]:
    """Return the section keys whose evaluation is required to confirm ``code`` resolved."""
    if code in _NEEDS:
        return _NEEDS[code]
    if code.startswith("alarm_"):
        return _ALARM_NEEDS
    return frozenset()


def warning_unread_sections(warning: dict[str, Any]) -> set[str]:
    """Return section keys rendered unevaluated by one ``parse_warnings`` entry."""
    code = warning.get("code")
    file = str(warning.get("file") or "")
    if code in _FILE_CODES:
        return set(_FILE_SECTIONS.get(file, ()))
    if code == "log_timestamps_unparsed":
        return {"logs"}
    section = warning.get("section")
    if isinstance(section, str) and section in SECTION_LABELS:
        return {section}
    # Backward compatibility for historical analysis.json without structured ``section``:
    # section warnings always start with their Chinese label from SECTION_LABELS.
    text = str(warning.get("message") or "")
    return {key for key, label in SECTION_LABELS.items() if text.startswith(label)}


def is_device_collected(inspected_row: dict[str, Any]) -> bool:
    """Whole-device conservative completeness: both basic and standard must be ``ok``.

    In every report written by ``risk_engine``, both keys are always present (``ok``, ``fail``,
    ``skipped``, ``data``, or ``—``). Only an older/minimal fixture that omits the ``basic_status``
    key altogether falls back to ``"ok"``; an explicit ``None`` or non-``"ok"`` value is False.
    """
    return (
        inspected_row.get("standard_status") == "ok"
        and inspected_row.get("basic_status", "ok") == "ok"
    )


def _dict_rows(analysis: dict[str, Any], key: str) -> list[dict[str, Any]]:
    raw = analysis.get(key)
    if not isinstance(raw, list):
        return []
    return [row for row in raw if isinstance(row, dict)]


def extract_day_evaluation(analysis: dict[str, Any]) -> DayEvaluation:
    """Extract collection status, present risk codes, and unread sections from an analysis dict."""
    collected: set[str] = set()
    risk_codes: dict[str, set[str]] = {}
    unread: dict[str, set[str]] = {}

    for row in _dict_rows(analysis, "risks"):
        device_id = str(row.get("device_id") or "")
        code = str(row.get("code") or "")
        if device_id and code:
            risk_codes.setdefault(device_id, set()).add(code)

    for row in _dict_rows(analysis, "parse_warnings"):
        device_id = str(row.get("device_id") or "")
        if not device_id:
            continue
        sections = warning_unread_sections(row)
        if sections:
            unread.setdefault(device_id, set()).update(sections)

    for row in _dict_rows(analysis, "inspected"):
        device_id = str(row.get("device_id") or "")
        if not device_id:
            continue
        if is_device_collected(row):
            collected.add(device_id)
        # Explicit None means the pass did not produce the value; an older report lacking the
        # key altogether stays silent so legacy files are not reclassified.
        gone = {
            section
            for section, field_name in _INSPECTED_VALUES.items()
            if row.get(field_name, 0) is None
        }
        if gone:
            unread.setdefault(device_id, set()).update(gone)

    return DayEvaluation(
        collected=frozenset(collected),
        risk_codes=risk_codes,
        unread=unread,
    )


def disappearance_reason(
    today: DayEvaluation,
    device_id: str,
    code: str,
    *,
    prior_unread: set[str] | None = None,
) -> str | None:
    """Why a risk that disappeared today cannot be confirmed resolved, or ``None`` if confirmed.

    Does not short-circuit on ``code in today.risk_codes[device_id]`` so port-level partial
    disappearances (one port gone while another port of the same ``code`` remains) still go
    through the same collection and section-evaluation gate.
    """
    if device_id not in today.collected:
        return REASON_NOT_COLLECTED

    # ``risk_engine.collect_risks`` suppresses ``env_power_fault`` while ``alarm_power_fault`` is
    # active on the same device. Absence of the environment row is dedup suppression, not recovery.
    if code == "env_power_fault" and "alarm_power_fault" in today.risk_codes.get(
        device_id, set()
    ):
        return REASON_NOT_EVALUATED

    needs = risk_needs(code)
    missing = needs & today.unread.get(device_id, set())
    if not missing:
        return None

    # Dual-source exemption: if a multi-source risk (e.g. alarm_* using alarms + logs) is only
    # missing a source that was already unread when the risk was last seen, the risk came from
    # the remaining source which was read today. Never exempt when all required sources are missing.
    if (
        prior_unread is not None
        and len(missing) < len(needs)
        and missing <= prior_unread
    ):
        return None

    return REASON_NOT_EVALUATED
