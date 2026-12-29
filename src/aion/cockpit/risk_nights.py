"""The nights of one risk (LAN-253 / LAN-279): on the report, gone, or not known. Read only.

A device's band shows its worst level per night; it cannot show that one of its problems
was away for a few nights in between. This reads the same ``analysis.json`` files, by
device and risk code. The hold list and legacy-report trend normalization use the same
reader, backed by ``aion.analysis.evaluation`` as the single source of truth.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NamedTuple

from aion.analysis.day_trends import (
    STATUS_LABELS,
    STATUS_UNCONFIRMED,
    risk_keys,
)
from aion.analysis.evaluation import (
    NIGHT_ABSENT,
    NIGHT_NO_REPORT,
    NIGHT_NOT_COLLECTED,
    NIGHT_NOT_EVALUATED,
    NIGHT_PRESENT,
    REASON_LABELS,
    REASON_NOT_COLLECTED,
    REASON_NOT_EVALUATED,
    DayEvaluation,
    disappearance_reason as evaluate_disappearance_reason,
    extract_day_evaluation,
)
from aion.cockpit.read_model import load_analysis, load_inventory_meta

RISK_NIGHTS_DEFAULT_DAYS = 30
RISK_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SEEN_BEFORE_DAYS = 30


class _OnReport(NamedTuple):
    severity: str
    ports: tuple[str, ...]


class _Night(NamedTuple):
    evaluation: DayEvaluation
    risks: dict[tuple[str, str], _OnReport]


class RiskReports:
    """What each night's report says about a risk. Each report is read at most once per instance.

    Shared by the hold list, the nights of one risk (LAN-253), and legacy report trend
    compatibility (LAN-279), so every consumer tells the same story.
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
        reason = self.disappearance_reason(day, device_id, code)
        if reason is None:
            return NIGHT_ABSENT, None
        return reason, None

    def disappearance_reason(self, day: date, device_id: str, code: str) -> str | None:
        """Why a disappeared risk on ``day`` is unconfirmed, or ``None`` if confirmed absent.

        Unlike ``night()``, does not short-circuit when another port of the same ``code`` is
        still present on ``day``, so port-level partial disappearances go through the same gate.
        """
        found = self._load(day)
        if found is None:
            return REASON_NOT_COLLECTED
        reason = evaluate_disappearance_reason(found.evaluation, device_id, code)
        if reason != REASON_NOT_EVALUATED:
            return reason
        prior_unread = self._prior_unread(day, device_id, code)
        if prior_unread is None:
            return reason
        return evaluate_disappearance_reason(
            found.evaluation,
            device_id,
            code,
            prior_unread=prior_unread,
        )

    def normalize_trend(self, day: date, trend: dict[str, Any]) -> dict[str, Any]:
        """Return a trend view with unified ``resolved`` / ``unconfirmed`` semantics.

        New reports (``analysis.json`` written after LAN-279) already carry ``unconfirmed`` and
        are passed through without recomputation. Historical reports lacking ``unconfirmed`` are
        classified at read time via the same ``aion.analysis.evaluation`` rules so missing fields
        are never inferred as confirmed recovery, without modifying files on disk.
        """
        out = dict(trend)
        counts_raw = out.get("counts")
        counts = dict(counts_raw) if isinstance(counts_raw, dict) else {}

        if out.get("available") is not True:
            out.setdefault("unconfirmed", [])
            counts.setdefault("unconfirmed", 0)
            out["counts"] = counts
            return out

        if isinstance(out.get("unconfirmed"), list):
            unconfirmed_list: list[dict[str, Any]] = []
            for row in out["unconfirmed"]:
                if not isinstance(row, dict):
                    continue
                item = dict(row)
                reason = str(item.get("reason") or "").strip()
                if reason and not item.get("reason_label"):
                    item["reason_label"] = REASON_LABELS.get(reason, reason)
                if not item.get("status"):
                    item["status"] = STATUS_UNCONFIRMED
                if not item.get("status_label"):
                    item["status_label"] = STATUS_LABELS[STATUS_UNCONFIRMED]
                unconfirmed_list.append(item)
            out["unconfirmed"] = unconfirmed_list
            counts.setdefault("unconfirmed", len(unconfirmed_list))
            out["counts"] = counts
            return out

        raw_resolved = out.get("resolved")
        if not isinstance(raw_resolved, list):
            out["unconfirmed"] = []
            counts["unconfirmed"] = 0
            out["counts"] = counts
            return out

        resolved: list[dict[str, Any]] = []
        unconfirmed: list[dict[str, Any]] = []
        for row in raw_resolved:
            if not isinstance(row, dict):
                continue
            device_id = str(row.get("device_id") or "")
            code = str(row.get("code") or "")
            reason = self.disappearance_reason(day, device_id, code)
            if reason is None:
                resolved.append(dict(row))
            else:
                unconfirmed.append(
                    {
                        **row,
                        "status": STATUS_UNCONFIRMED,
                        "status_label": STATUS_LABELS[STATUS_UNCONFIRMED],
                        "reason": reason,
                        "reason_label": REASON_LABELS.get(reason, reason),
                    }
                )
        out["resolved"] = resolved
        out["unconfirmed"] = unconfirmed
        counts["resolved"] = len(resolved)
        counts["unconfirmed"] = len(unconfirmed)
        out["counts"] = counts
        return out

    def _prior_unread(self, day: date, device_id: str, code: str) -> set[str] | None:
        for back in range(1, _SEEN_BEFORE_DAYS + 1):
            before = self._load(day - timedelta(days=back))
            if before is not None and (device_id, code) in before.risks:
                return before.evaluation.unread.get(device_id, set())
        return None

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

        raw_risks = analysis.get("risks")
        rows = [r for r in raw_risks if isinstance(r, dict)] if isinstance(raw_risks, list) else []
        risks: dict[tuple[str, str], _OnReport] = {}
        for row in rows:
            key = (str(row.get("device_id")), str(row.get("code")))
            level = str(row.get("severity"))  # P0..P3: load_analysis refuses a report with any other
            before = risks.get(key, _OnReport(level, ()))
            ports = (port for _, _, port in risk_keys(row) if port)
            # Several rows of one code: the worst level, all ports.
            risks[key] = _OnReport(min(level, before.severity), tuple(sorted({*before.ports, *ports})))
        return _Night(extract_day_evaluation(analysis), risks)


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


__all__ = [
    "NIGHT_ABSENT",
    "NIGHT_NO_REPORT",
    "NIGHT_NOT_COLLECTED",
    "NIGHT_NOT_EVALUATED",
    "NIGHT_PRESENT",
    "RISK_CODE_RE",
    "RISK_NIGHTS_DEFAULT_DAYS",
    "RiskReports",
    "assemble_risk_nights",
]
