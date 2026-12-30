"""Comprehensive tests & reproducible benchmark for LAN-283 (T8-21).

Covers:
1. Monotonically rising CPU trend.
2. Single-spike robustness of median & MAD vs spike_only classification.
3. Sustained slow drift detection across 30d and 90d windows (incl. device_score drop).
4. Exact 30d vs 90d calendar window boundaries.
5. Insufficient history (< 7 valid days) and invalid/NaN/None filtering without zero-coercion.
6. Continuous risk activity (active_days, streak_days, persistent signal).
7. Confirmed recovery followed by recurrence (multi-episode split & evidence).
8. Single-day and multi-day missing-collection gaps.
9. Unverified gaps (no_report / not_collected / not_evaluated / power dedup / partial port / legacy analysis)
   never misclassified as resolved; dual-source exemption preserved.
10. streak_days bridging across mid-episode and tail unverified gaps without resetting to 0.
11. is_flapping deterministic boundaries (1 vs 2 vs 3 episodes, gaps do not trigger flapping,
    per-(device_id, code, port) identity boundary).
12. Single-day incremental rebuild matches --all-days full-history rebuild byte-for-row.
13. Repeated single-day and full rebuild idempotence.
14. Disk fallback parity when SQLite index is absent, v3, or partially unindexed.
15. Read-only API compatibility, zero mutation of formal risk semantics / analysis.json,
    zero absolute-path or credential leakage, schema v4 stability, and demo leak scan clean.
16. Reproducible performance benchmark (90d x 25 devices full rebuild, single-day incremental,
    and SQLite v4 device trend + recurrence query).
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import statistics
import sys
import tempfile
import time
import unittest
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis.evaluation import (  # noqa: E402
    NIGHT_NO_REPORT,
    REASON_NOT_COLLECTED,
    REASON_NOT_EVALUATED,
)
from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.deck import assemble_device_trend  # noqa: E402
from aion.cockpit.index import SCHEMA_VERSION, rebuild_index  # noqa: E402
from aion.demo.sanitize import build_demo_dataset  # noqa: E402
from aion.intelligence import (  # noqa: E402
    FLAPPING_MIN_EPISODES,
    MIN_VALID_DAYS,
    SIGNAL_ATTENTION,
    SIGNAL_INFO,
    STATE_ACTIVE,
    STATE_RESOLVED,
    STATE_UNCONFIRMED,
    RiskDayObservation,
    analyze_risk_series,
    compute_device_health_trends,
    compute_metric_window_trend,
)
from aion.paths import cockpit_index_file, daily_analysis_file  # noqa: E402


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inventory(n: int = 2) -> list[dict[str, Any]]:
    vendors = ("Huawei", "H3C", "DPtech")
    models = ("S12700E-4", "S10506", "LSW6600")
    roles = ("core", "aggregation", "access")
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        idx = (i - 1) % 3
        rows.append(
            {
                "id": f"dev-{i:02d}",
                "hostname": f"SITE-A-{roles[idx].upper()}-{i:02d}",
                "management_ip": f"192.0.2.{10 + i}",
                "vendor": vendors[idx],
                "model": models[idx],
                "device_type": "switch",
                "role": roles[idx],
                "site": "SITE-A",
                "enabled": True,
                "tags": ["critical"] if idx == 0 else [],
                "username": "readonly_ops",
                "auth_method": "publickey",
                "ssh_key": "readonly_rsa",
                "ssh_port": 22,
            }
        )
    return rows


def _write_device_day(
    root: Path,
    day: date,
    device: dict[str, Any],
    *,
    cpu: float | None = 25.0,
    memory: float | None = 45.0,
    temp_max: float | None = 40.0,
    temp_abnormal: int | None = 0,
    if_total: int = 24,
    if_up: int = 18,
    if_down: int = 4,
    if_admin_down: int = 2,
    physical_total: int | None = 24,
    physical_up: int | None = 18,
    error_in_sum: int = 0,
    error_out_sum: int = 0,
    alarms_active: int = 0,
    logs_24h: int = 2,
    ntp_synchronized: bool | None = True,
    backup_bytes: int | None = 12345,
    uptime: str = "10 weeks, 2 days, 3 hours, 15 minutes",
    write_data: bool = True,
) -> None:
    if not write_data:
        return
    dev_id = str(device["id"])
    base = root / "data" / day.isoformat() / dev_id
    _write_json(
        base / "identity.json",
        {
            "hostname": device["hostname"],
            "model": device["model"],
            "software_version": "V200R021",
            "uptime": uptime,
        },
    )
    _write_json(
        base / "resources.json",
        {
            "cpu": {"system_cpu_usage_percent": cpu},
            "memory": {"memory_using_percent": memory},
        },
    )
    _write_json(
        base / "environment.json",
        {
            "temperature": {
                "count": 2 if temp_max is not None else 0,
                "abnormal": temp_abnormal,
                "max_c": temp_max,
                "items": [],
            }
        },
    )
    iface_payload: dict[str, Any] = {
        "total": if_total,
        "up": if_up,
        "down": if_down,
        "admin_down": if_admin_down,
        "other": 0,
        "error_in_sum": error_in_sum,
        "error_out_sum": error_out_sum,
    }
    if physical_total is not None:
        iface_payload["physical_total"] = physical_total
    if physical_up is not None:
        iface_payload["physical_up"] = physical_up
    _write_json(base / "interfaces.json", iface_payload)
    _write_json(
        base / "alarms.json",
        {
            "active_count": alarms_active,
            "recent_log_last_24h_count": logs_24h,
            "time_filter": "parsed",
        },
    )
    _write_json(
        base / "clock.json",
        {"ntp_synchronized": ntp_synchronized},
    )
    _write_json(
        base / "config_backup.json",
        {"collected": backup_bytes is not None, "bytes": backup_bytes},
    )


def _write_summaries(
    root: Path,
    day: date,
    devices: list[dict[str, Any]],
    *,
    basic_statuses: dict[str, str] | None = None,
    standard_statuses: dict[str, str] | None = None,
) -> None:
    day_iso = day.isoformat()
    b_map = basic_statuses or {str(d["id"]): "ok" for d in devices}
    s_map = standard_statuses or {str(d["id"]): "ok" for d in devices}
    for prof, st_map in (("basic", b_map), ("standard", s_map)):
        dev_rows = [
            {
                "device_id": d["id"],
                "hostname": d["hostname"],
                "vendor": d["vendor"],
                "status": st_map[str(d["id"])],
            }
            for d in devices
            if str(d["id"]) in st_map
        ]
        ok_cnt = sum(1 for r in dev_rows if r["status"] == "ok")
        fail_cnt = sum(1 for r in dev_rows if r["status"] == "fail")
        _write_json(
            root / "data" / day_iso / f"summary_{prof}.json",
            {
                "profile": prof,
                "collection_date": day_iso,
                "eligible_count": len(dev_rows),
                "attempted_count": ok_cnt + fail_cnt,
                "succeeded_count": ok_cnt,
                "failed_count": fail_cnt,
                "success": fail_cnt == 0,
                "devices": dev_rows,
            },
        )


def _write_analysis(
    root: Path,
    day: date,
    *,
    inspected: list[dict[str, Any]],
    risks: list[dict[str, Any]] | None = None,
    parse_warnings: list[dict[str, Any]] | None = None,
    trend: dict[str, Any] | None = None,
) -> Path:
    day_iso = day.isoformat()
    risk_list = list(risks or [])
    unhealthy = {
        str(r["device_id"])
        for r in risk_list
        if str(r.get("severity")) in {"P0", "P1", "P2"}
    }
    insp_ids = {str(r["device_id"]) for r in inspected}
    healthy_n = len(insp_ids - unhealthy)
    healthy_rate = (healthy_n * 100 // len(insp_ids)) if insp_ids else None
    sevs = [str(r.get("severity")) for r in risk_list]
    if "P0" in sevs:
        risk_level = "CRITICAL"
    elif "P1" in sevs:
        risk_level = "HIGH"
    elif "P2" in sevs:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    payload: dict[str, Any] = {
        "date": day_iso,
        "generated_at": f"{day_iso} 04:00:05",
        "inventory_total": len(inspected),
        "inspected_count": len(inspected),
        "healthy_devices": healthy_n,
        "healthy_rate": healthy_rate,
        "risk_level": risk_level,
        "inspected": inspected,
        "risks": risk_list,
        "parse_warnings": list(parse_warnings or []),
        "trend": trend
        if trend is not None
        else {
            "available": False,
            "previous_date": (day - timedelta(days=1)).isoformat(),
            "new": [],
            "continuing": [],
            "resolved": [],
            "unconfirmed": [],
            "counts": {"new": 0, "continuing": 0, "resolved": 0, "unconfirmed": 0},
            "resources": [],
        },
    }
    path = daily_analysis_file(day, root)
    _write_json(path, payload)
    return path


def _insp_row(
    device: dict[str, Any],
    *,
    basic_status: str = "ok",
    standard_status: str = "ok",
    cpu: float | None = 25.0,
    memory: float | None = 45.0,
    ntp_synchronized: bool | None = True,
    device_score: int | None = 100,
    worst_severity: str | None = None,
    backup_status: str = "unchanged",
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "device_id": device["id"],
        "hostname": device["hostname"],
        "management_ip": device["management_ip"],
        "vendor": device["vendor"],
        "role": device["role"],
        "basic_status": basic_status,
        "standard_status": standard_status,
        "cpu_percent": cpu,
        "memory_percent": memory,
        "ntp_synchronized": ntp_synchronized,
        "backup_status": backup_status,
        "worst_severity": worst_severity,
    }
    if device_score is not None:
        row["device_score"] = device_score
    return row


def _risk_row(
    device: dict[str, Any],
    *,
    code: str,
    severity: str = "P1",
    deduction: int = 8,
    port: str | None = None,
    ports: list[str] | None = None,
    repeat_count: int = 1,
    port_repeats: list[dict[str, Any]] | None = None,
    consecutive_days: int | None = None,
    trend: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "device_id": device["id"],
        "hostname": device["hostname"],
        "management_ip": device["management_ip"],
        "vendor": device["vendor"],
        "role": device["role"],
        "severity": severity,
        "code": code,
        "problem": f"{code} fault",
        "deduction": deduction,
        "repeat_count": repeat_count,
    }
    if port is not None:
        row["port"] = port
    if ports is not None:
        row["ports"] = ports
    if port_repeats is not None:
        row["port_repeats"] = port_repeats
    if consecutive_days is not None:
        row["consecutive_days"] = consecutive_days
    if trend is not None:
        row["trend"] = trend
    return row


def _dump_table(db_path: Path, table: str, order_by: str) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(str(db_path))
    try:
        return [
            tuple(row)
            for row in conn.execute(f"SELECT * FROM {table} ORDER BY {order_by}").fetchall()
        ]
    finally:
        conn.close()


class TestHealthTrendsEngine(unittest.TestCase):
    """Tests 1-5: robust trend math, spike vs drift, windows, and insufficient history."""

    def test_01_monotonic_rising_cpu_trend(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=29)
        samples = [(start + timedelta(days=i), 20.0 + 1.0 * i) for i in range(30)]
        res = compute_metric_window_trend(
            "cpu_percent", samples, end_day=end, window_days=30
        )
        self.assertEqual(res["status"], "evaluated")
        self.assertEqual(res["valid_days"], 30)
        self.assertEqual(res["missing_days"], 0)
        self.assertEqual(res["window_start"], start.isoformat())
        self.assertEqual(res["window_end"], end.isoformat())
        self.assertEqual(res["unit"], "%")
        self.assertEqual(res["slope_unit"], "%/day")
        self.assertAlmostEqual(res["median"], 34.5, places=4)
        self.assertAlmostEqual(res["mad"], 7.5, places=4)
        self.assertAlmostEqual(res["theil_sen_slope"], 1.0, places=6)
        self.assertAlmostEqual(res["estimated_change"], 29.0, places=4)
        self.assertAlmostEqual(res["kendall_tau"], 1.0, places=4)
        self.assertEqual(res["spike_days"], 0)
        self.assertEqual(res["insight_type"], "sustained_drift_up")
        self.assertEqual(res["signal_strength"], SIGNAL_ATTENTION)

    def test_02_single_spike_resilience_of_median_mad_and_slope(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=29)
        # 29 calm days around 20% + one massive 95% spike on day 15
        values = [20.0 + ((i % 3) - 1) * 0.5 for i in range(30)]
        spike_idx = 14
        values[spike_idx] = 95.0
        samples = [(start + timedelta(days=i), v) for i, v in enumerate(values)]

        res = compute_metric_window_trend(
            "cpu_percent", samples, end_day=end, window_days=30
        )
        self.assertEqual(res["status"], "evaluated")
        self.assertAlmostEqual(res["median"], 20.0, places=4)
        self.assertAlmostEqual(res["mad"], 0.5, places=4)
        self.assertAlmostEqual(res["theil_sen_slope"], 0.0, places=3)
        self.assertEqual(res["spike_days"], 1)
        self.assertEqual(res["spike_dates"], [(start + timedelta(days=spike_idx)).isoformat()])
        self.assertEqual(res["insight_type"], "spike_only")
        self.assertEqual(res["signal_strength"], SIGNAL_INFO)

        # Flat baseline (MAD == 0) with a single spike on the very last day must NOT
        # be misclassified as sustained drift (tau-a stays low, median slope == 0).
        flat = [(start + timedelta(days=i), 20.0) for i in range(29)] + [(end, 92.0)]
        res_tail = compute_metric_window_trend(
            "cpu_percent", flat, end_day=end, window_days=30
        )
        self.assertAlmostEqual(res_tail["median"], 20.0, places=4)
        self.assertAlmostEqual(res_tail["mad"], 0.0, places=4)
        self.assertAlmostEqual(res_tail["theil_sen_slope"], 0.0, places=6)
        self.assertEqual(res_tail["spike_days"], 1)
        self.assertEqual(res_tail["spike_dates"], [end.isoformat()])
        self.assertEqual(res_tail["insight_type"], "spike_only")
        self.assertEqual(res_tail["signal_strength"], SIGNAL_INFO)

    def test_03_sustained_slow_drift_and_metric_direction_semantics(self) -> None:
        end = date(2026, 12, 30)
        start_90 = end - timedelta(days=89)
        # Slow memory creep: +0.08%/day over 90 days (+7.1% over 90d, only +2.3% over 30d)
        rows = []
        for i in range(90):
            day = start_90 + timedelta(days=i)
            jitter = ((i % 2) * 0.2) - 0.1
            rows.append(
                {
                    "day": day.isoformat(),
                    "cpu_percent": 60.0 - 0.3 * i,  # improving downward drift -> info
                    "memory_percent": 40.0 + 0.08 * i + jitter,
                    "temp_max_c": 38.0 + 0.06 * i,  # +5.34 C over 90d -> attention
                    "device_score": 98.0 - 0.15 * i,  # degrading downward drift -> attention
                }
            )
        trends = compute_device_health_trends(rows, end_day=end)

        # Memory: stable in 30d, sustained_drift_up + attention in 90d
        mem_30 = trends["memory_percent"]["windows"]["30d"]
        mem_90 = trends["memory_percent"]["windows"]["90d"]
        self.assertEqual(mem_30["insight_type"], "stable")
        self.assertEqual(mem_30["signal_strength"], SIGNAL_INFO)
        self.assertEqual(mem_90["insight_type"], "sustained_drift_up")
        self.assertEqual(mem_90["signal_strength"], SIGNAL_ATTENTION)
        self.assertGreater(mem_90["theil_sen_slope"], 0.07)

        # Temperature: sustained_drift_up + attention in 90d
        temp_90 = trends["temp_max_c"]["windows"]["90d"]
        self.assertEqual(temp_90["insight_type"], "sustained_drift_up")
        self.assertEqual(temp_90["signal_strength"], SIGNAL_ATTENTION)
        self.assertEqual(temp_90["unit"], "°C")

        # CPU falling is improving -> info, never attention
        cpu_30 = trends["cpu_percent"]["windows"]["30d"]
        self.assertEqual(cpu_30["insight_type"], "sustained_drift_down")
        self.assertEqual(cpu_30["signal_strength"], SIGNAL_INFO)

        # device_score falling is degrading -> attention (lower is worse)
        score_90 = trends["device_score"]["windows"]["90d"]
        self.assertEqual(score_90["insight_type"], "sustained_drift_down")
        self.assertEqual(score_90["signal_strength"], SIGNAL_ATTENTION)
        self.assertEqual(score_90["unit"], "score")

    def test_04_window_boundaries_30d_vs_90d(self) -> None:
        end = date(2026, 12, 30)
        # 100 days of data:
        # - days [end-99 .. end-90] (outside 90d window): 99.0 (must be ignored!)
        # - days [end-89 .. end-30] (in 90d only): 30.0
        # - days [end-29 .. end]    (in both 30d & 90d): 50.0
        samples: list[tuple[date, float]] = []
        for back in range(99, -1, -1):
            day = end - timedelta(days=back)
            if back >= 90:
                val = 99.0
            elif back >= 30:
                val = 30.0
            else:
                val = 50.0
            samples.append((day, val))

        w30 = compute_metric_window_trend("cpu_percent", samples, end_day=end, window_days=30)
        w90 = compute_metric_window_trend("cpu_percent", samples, end_day=end, window_days=90)
        self.assertEqual(w30["window_start"], (end - timedelta(days=29)).isoformat())
        self.assertEqual(w30["window_end"], end.isoformat())
        self.assertEqual(w30["valid_days"], 30)
        self.assertAlmostEqual(w30["median"], 50.0, places=4)

        self.assertEqual(w90["window_start"], (end - timedelta(days=89)).isoformat())
        self.assertEqual(w90["window_end"], end.isoformat())
        self.assertEqual(w90["valid_days"], 90)
        # 60 values of 30.0 and 30 values of 50.0 -> median is 30.0 (99.0 excluded)
        self.assertAlmostEqual(w90["median"], 30.0, places=4)

    def test_05_insufficient_history_and_missing_not_coerced_to_zero(self) -> None:
        end = date(2026, 12, 30)
        # 6 valid days + None + NaN + Inf + bool (must all be filtered out -> valid_days == 6 < 7)
        samples: list[tuple[date, Any]] = [
            (end - timedelta(days=10), None),
            (end - timedelta(days=9), math.nan),
            (end - timedelta(days=8), math.inf),
            (end - timedelta(days=7), True),
            (end - timedelta(days=6), 40.0),
            (end - timedelta(days=5), 41.0),
            (end - timedelta(days=4), 42.0),
            (end - timedelta(days=3), 43.0),
            (end - timedelta(days=2), 44.0),
            (end - timedelta(days=1), 45.0),
        ]
        res6 = compute_metric_window_trend("cpu_percent", samples, end_day=end, window_days=30)
        self.assertEqual(res6["valid_days"], 6)
        self.assertEqual(res6["missing_days"], 24)
        self.assertEqual(res6["min_required_days"], MIN_VALID_DAYS)
        self.assertEqual(res6["status"], "insufficient_history")
        self.assertEqual(res6["insight_type"], "insufficient_history")
        self.assertEqual(res6["signal_strength"], SIGNAL_INFO)
        self.assertIsNone(res6["median"])
        self.assertIsNone(res6["mad"])
        self.assertIsNone(res6["theil_sen_slope"])

        # Add 7th valid sample -> evaluated, and none of the invalid samples became 0
        samples.append((end, 46.0))
        res7 = compute_metric_window_trend("cpu_percent", samples, end_day=end, window_days=30)
        self.assertEqual(res7["valid_days"], 7)
        self.assertEqual(res7["status"], "evaluated")
        self.assertAlmostEqual(res7["median"], 43.0, places=4)
        self.assertAlmostEqual(res7["theil_sen_slope"], 1.0, places=6)


class TestRiskRecurrenceEngine(unittest.TestCase):
    """Tests 6-11: persistence, recovery/recurrence, gaps, streak bridging, flapping."""

    def _obs_map(
        self, start: date, states: Sequence[tuple[str, str | None]]
    ) -> dict[date, RiskDayObservation]:
        out: dict[date, RiskDayObservation] = {}
        for i, (st, reason) in enumerate(states):
            day = start + timedelta(days=i)
            if st == "omit":
                continue
            out[day] = RiskDayObservation(
                day=day,
                state=st,  # type: ignore[arg-type]
                severity="P1" if st == STATE_ACTIVE else None,
                reason=reason,
            )
        return out

    def test_06_continuous_active_risk(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=29)
        states = [(STATE_RESOLVED, None)] * 20 + [(STATE_ACTIVE, None)] * 10
        res = analyze_risk_series(
            "dev-01", "env_fan_fault", "", self._obs_map(start, states), end_day=end
        )
        self.assertEqual(res["active_days"], 10)
        self.assertEqual(res["streak_days"], 10)
        self.assertEqual(res["streak_span_days"], 10)
        self.assertEqual(res["episodes_30d"], 1)
        self.assertEqual(res["unverified_gap_days"], 0)
        self.assertFalse(res["is_flapping"])
        self.assertEqual(res["current_state"], STATE_ACTIVE)
        self.assertEqual(res["insight_type"], "risk_persistent")
        self.assertEqual(res["signal_strength"], SIGNAL_ATTENTION)

    def test_07_confirmed_recovery_then_recurrence(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=29)
        states = (
            [(STATE_RESOLVED, None)] * 20
            + [(STATE_ACTIVE, None)] * 3  # days 20,21,22
            + [(STATE_RESOLVED, None)] * 4  # confirmed resolved on day 23
            + [(STATE_ACTIVE, None)] * 3  # days 27,28,29
        )
        res = analyze_risk_series(
            "dev-01", "env_fan_fault", "", self._obs_map(start, states), end_day=end
        )
        self.assertEqual(res["active_days"], 6)
        self.assertEqual(res["streak_days"], 3)  # distinct from total active_days!
        self.assertEqual(res["episodes_30d"], 2)
        self.assertEqual(res["unverified_gap_days"], 0)
        self.assertFalse(res["is_flapping"])
        self.assertEqual(res["insight_type"], "risk_recurrent")
        self.assertEqual(res["signal_strength"], SIGNAL_ATTENTION)
        self.assertEqual(len(res["episodes"]), 2)
        ep1, ep2 = res["episodes"]
        self.assertEqual(ep1["status"], "resolved")
        self.assertEqual(ep1["start_date"], (start + timedelta(days=20)).isoformat())
        self.assertEqual(ep1["last_active_date"], (start + timedelta(days=22)).isoformat())
        self.assertEqual(ep1["resolved_date"], (start + timedelta(days=23)).isoformat())
        self.assertEqual(ep1["end_evidence"], "confirmed_resolved")
        self.assertEqual(ep2["status"], "ongoing")
        self.assertEqual(ep2["start_date"], (start + timedelta(days=27)).isoformat())
        self.assertIsNone(ep2["resolved_date"])

    def test_08_09_10_gaps_never_resolve_and_streak_bridges_gaps(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=29)
        # Active 2 days -> 1 omitted day (no_report) -> active 1 day -> 3 unconfirmed days
        # (not_collected, no_report, not_evaluated) -> active 1 day -> 1 tail gap (not_collected)
        states = (
            [(STATE_RESOLVED, None)] * 21
            + [(STATE_ACTIVE, None)] * 2  # 21, 22
            + [("omit", None)]  # 23: single missing day (no_report)
            + [(STATE_ACTIVE, None)]  # 24
            + [
                (STATE_UNCONFIRMED, REASON_NOT_COLLECTED),  # 25
                ("omit", None),  # 26
                (STATE_UNCONFIRMED, REASON_NOT_EVALUATED),  # 27
            ]
            + [(STATE_ACTIVE, None)]  # 28
            + [(STATE_UNCONFIRMED, REASON_NOT_COLLECTED)]  # 29 (tail gap at end_day!)
        )
        res = analyze_risk_series(
            "dev-01", "env_fan_fault", "", self._obs_map(start, states), end_day=end
        )
        # Confirmed active days ONLY (21,22,24,28) = 4
        self.assertEqual(res["active_days"], 4)
        # Unverified gaps inside & trailing (23,25,26,27,29) = 5
        self.assertEqual(res["unverified_gap_days"], 5)
        # Never split by unverified gaps -> still 1 episode!
        self.assertEqual(res["episodes_30d"], 1)
        # Streak MUST NOT reset to 0 on tail gap and MUST bridge across mid gaps
        self.assertEqual(res["streak_days"], 4)
        self.assertEqual(res["streak_span_days"], 8)  # day 21 .. day 28 inclusive
        self.assertEqual(res["current_state"], STATE_UNCONFIRMED)
        self.assertFalse(res["is_flapping"])
        ep = res["episodes"][0]
        self.assertEqual(ep["status"], "unconfirmed")
        self.assertIsNone(ep["resolved_date"])
        self.assertEqual(
            ep["gap_reasons"],
            {
                NIGHT_NO_REPORT: 2,
                REASON_NOT_COLLECTED: 2,
                REASON_NOT_EVALUATED: 1,
            },
        )

    def test_11_flapping_boundary_conditions(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=29)
        self.assertEqual(FLAPPING_MIN_EPISODES, 3)

        # 2 confirmed-separated episodes -> NOT flapping
        s2 = (
            [(STATE_RESOLVED, None)] * 20
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_RESOLVED, None)] * 2
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_RESOLVED, None)] * 4
        )
        r2 = analyze_risk_series(
            "dev-01", "alarm_port_down", "GE1/0/1", self._obs_map(start, s2), end_day=end
        )
        self.assertEqual(r2["episodes_30d"], 2)
        self.assertFalse(r2["is_flapping"])

        # 3 confirmed-separated episodes -> IS flapping
        s3 = (
            [(STATE_RESOLVED, None)] * 16
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_RESOLVED, None)] * 2
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_RESOLVED, None)] * 2
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_RESOLVED, None)] * 4
        )
        r3 = analyze_risk_series(
            "dev-01", "alarm_port_down", "GE1/0/1", self._obs_map(start, s3), end_day=end
        )
        self.assertEqual(r3["episodes_30d"], 3)
        self.assertTrue(r3["is_flapping"])
        self.assertEqual(r3["insight_type"], "risk_flapping")
        self.assertEqual(r3["signal_strength"], SIGNAL_ATTENTION)

        # 3 active bursts separated ONLY by unverified gaps -> 1 episode, NOT flapping
        s_gaps = (
            [(STATE_RESOLVED, None)] * 16
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_UNCONFIRMED, REASON_NOT_COLLECTED)] * 2
            + [(STATE_ACTIVE, None)] * 2
            + [("omit", None)] * 2
            + [(STATE_ACTIVE, None)] * 2
            + [(STATE_RESOLVED, None)] * 4
        )
        rg = analyze_risk_series(
            "dev-01", "alarm_port_down", "GE1/0/1", self._obs_map(start, s_gaps), end_day=end
        )
        self.assertEqual(rg["episodes_30d"], 1)
        self.assertFalse(rg["is_flapping"])
        self.assertEqual(rg["active_days"], 6)
        self.assertEqual(rg["unverified_gap_days"], 4)


class TestSqliteV4RebuildAndApiIntegration(unittest.TestCase):
    """Tests 9b, 11b, 12-15: SQLite v4 write consistency, idempotence, disk fallback & API."""

    def _build_rich_history_root(self, root: Path, end: date) -> list[dict[str, Any]]:
        """Build 12-day multi-device synthetic history exercising all risk/metric edge cases."""
        inv = _inventory(2)
        _write_json(root / "config" / "device-inventory.json", inv)
        d1, d2 = inv[0], inv[1]
        start = end - timedelta(days=11)

        # Day-by-day timeline for dev-01:
        # Day 0: env_fan_fault active, alarm_port_down GE1/0/1 & GE1/0/2 active, env_power_fault active
        # Day 1: env_fan_fault active, GE1/0/1 disappears while logs unevaluated (unconfirmed!),
        #        GE1/0/2 still active, env_power_fault suppressed by alarm_power_fault (unconfirmed!)
        # Day 2: ENTIRE DAY MISSING ON DISK (no_report gap)
        # Day 3: data/ exists, analysis.json missing (no_report gap)
        # Day 4: dev-01 standard_status=fail -> not_collected gap for all open risks
        # Day 5: dev-01 full ok & evaluated -> env_fan_fault & GE1/0/1 & GE1/0/2 & power all resolved!
        # Day 6: dev-01 healthy (no risks)
        # Day 7: env_fan_fault recurs (episode 2), GE1/0/1 recurs (episode 2, via GigabitEthernet1/0/1)
        # Day 8: dev-01 full ok -> env_fan_fault & GE1/0/1 confirmed resolved
        # Day 9: env_fan_fault recurs (episode 3 -> FLAPPING!), GE1/0/1 stays resolved
        # Day 10: dev-01 fans unevaluated (parse_warning section=fans) -> env_fan_fault unconfirmed!
        # Day 11 (end): env_fan_fault active again (still episode 3, bridged across Day 10!)
        for offset in range(12):
            day = start + timedelta(days=offset)
            cpu1 = 30.0 + offset * 2.0
            mem1 = 50.0 + offset * 1.0
            temp1 = 42.0 + offset * 0.5
            if offset == 2:
                # Entire day missing on disk
                continue
            if offset == 3:
                # Data only, no analysis.json (and missing temp to verify NULL handling)
                _write_device_day(
                    root, day, d1, cpu=cpu1, memory=mem1, temp_max=None, temp_abnormal=None
                )
                _write_device_day(root, day, d2, cpu=15.0, memory=30.0, temp_max=35.0)
                _write_summaries(root, day, inv)
                continue

            _write_device_day(root, day, d1, cpu=cpu1, memory=mem1, temp_max=temp1)
            _write_device_day(root, day, d2, cpu=15.0, memory=30.0, temp_max=35.0)

            b_st = {"dev-01": "ok", "dev-02": "ok"}
            s_st = {"dev-01": "fail" if offset == 4 else "ok", "dev-02": "ok"}
            _write_summaries(root, day, inv, basic_statuses=b_st, standard_statuses=s_st)

            risks: list[dict[str, Any]] = []
            warns: list[dict[str, Any]] = []
            if offset == 0:
                risks = [
                    _risk_row(d1, code="env_fan_fault", severity="P1", deduction=8),
                    _risk_row(d1, code="env_power_fault", severity="P1", deduction=8),
                    _risk_row(
                        d1,
                        code="alarm_port_down",
                        severity="P2",
                        deduction=3,
                        port="GE1/0/1",
                        ports=["GE1/0/1", "GE1/0/2"],
                        repeat_count=4,
                        port_repeats=[
                            {"port": "GE1/0/1", "repeat_count": 4},
                            {"port": "GE1/0/2", "repeat_count": 2},
                        ],
                    ),
                ]
            elif offset == 1:
                risks = [
                    _risk_row(d1, code="env_fan_fault", severity="P1", deduction=8),
                    _risk_row(d1, code="alarm_power_fault", severity="P1", deduction=8),
                    _risk_row(
                        d1,
                        code="alarm_port_down",
                        severity="P2",
                        deduction=3,
                        port="GE1/0/2",
                        ports=["GE1/0/2"],
                        repeat_count=2,
                    ),
                ]
                warns = [
                    {
                        "device_id": "dev-01",
                        "code": "log_timestamps_unparsed",
                        "file": "alarms.json",
                        "section": "logs",
                        "message": "近期日志时间戳无法解析",
                    }
                ]
            elif offset == 4:
                risks = [
                    _risk_row(d1, code="collect_fail", severity="P0", deduction=20),
                ]
            elif offset == 7:
                risks = [
                    _risk_row(d1, code="env_fan_fault", severity="P1", deduction=8),
                    _risk_row(
                        d1,
                        code="alarm_port_down",
                        severity="P2",
                        deduction=3,
                        port="GigabitEthernet1/0/1",
                        ports=["GigabitEthernet1/0/1"],
                        repeat_count=3,
                    ),
                ]
            elif offset == 9:
                risks = [
                    _risk_row(d1, code="env_fan_fault", severity="P1", deduction=8),
                ]
            elif offset == 10:
                warns = [
                    {
                        "device_id": "dev-01",
                        "code": "command_failed",
                        "file": "meta_standard.json",
                        "section": "fans",
                        "message": "风扇采集命令全部失败",
                    }
                ]
            elif offset == 11:
                risks = [
                    _risk_row(d1, code="env_fan_fault", severity="P1", deduction=8),
                ]

            d1_ded = sum(int(r["deduction"]) for r in risks if r["device_id"] == "dev-01")
            d1_worst = min(
                (str(r["severity"]) for r in risks if r["device_id"] == "dev-01"),
                default=None,
            )
            insp = [
                _insp_row(
                    d1,
                    basic_status=b_st["dev-01"],
                    standard_status=s_st["dev-01"],
                    cpu=cpu1,
                    memory=mem1,
                    device_score=max(0, 100 - d1_ded),
                    worst_severity=d1_worst,
                ),
                _insp_row(d2, cpu=15.0, memory=30.0, device_score=100),
            ]
            _write_analysis(root, day, inspected=insp, risks=risks, parse_warnings=warns)
        return inv

    def test_12_13_incremental_matches_all_days_and_idempotent(self) -> None:
        end = date(2026, 12, 30)
        start = end - timedelta(days=11)
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            root_all = Path(tmp1)
            root_inc = Path(tmp2)
            self._build_rich_history_root(root_all, end)
            self._build_rich_history_root(root_inc, end)

            # Full-history rebuild
            rebuild_index(root_all, all_days=True)
            db_all = cockpit_index_file(root_all)

            # Day-by-day incremental rebuild in chronological order (skipping absent day 2)
            for offset in range(12):
                if offset == 2:
                    continue
                rebuild_index(root_inc, day=start + timedelta(days=offset))
            db_inc = cockpit_index_file(root_inc)

            self.assertEqual(
                _dump_table(db_all, "device_metrics", "day, device_id"),
                _dump_table(db_inc, "device_metrics", "day, device_id"),
            )
            self.assertEqual(
                _dump_table(db_all, "risk_facts", "day, device_id, code, port"),
                _dump_table(db_inc, "risk_facts", "day, device_id, code, port"),
            )

            # Verify missing values stay NULL (day 3 has no analysis -> device_score IS NULL,
            # temp_max_c IS NULL, config_change_domains IS NULL; port_transitions stays empty)
            day3_iso = (start + timedelta(days=3)).isoformat()
            conn = sqlite3.connect(str(db_all))
            try:
                self.assertEqual(
                    conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()[0],
                    SCHEMA_VERSION,
                )
                row3 = conn.execute(
                    "SELECT device_score, temp_max_c, temp_abnormal, config_change_domains "
                    "FROM device_metrics WHERE day = ? AND device_id = 'dev-01'",
                    (day3_iso,),
                ).fetchone()
                self.assertEqual(row3, (None, None, None, None))
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM port_transitions").fetchone()[0], 0
                )

                # Verify unverified gap reasons in risk_facts:
                # Day 1: GE1/0/1 -> unconfirmed/not_evaluated (logs unparsed); env_power_fault -> unconfirmed/not_evaluated (dedup)
                # Day 3: no analysis -> unconfirmed/no_report
                # Day 4: standard fail -> unconfirmed/not_collected
                # Day 10: fans warning -> unconfirmed/not_evaluated
                rf_d1_port = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'alarm_port_down' AND port = 'ge1/0/1'",
                    ((start + timedelta(days=1)).isoformat(),),
                ).fetchone()
                self.assertEqual(rf_d1_port, (STATE_UNCONFIRMED, REASON_NOT_EVALUATED))

                rf_d1_pwr = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'env_power_fault' AND port = ''",
                    ((start + timedelta(days=1)).isoformat(),),
                ).fetchone()
                self.assertEqual(rf_d1_pwr, (STATE_UNCONFIRMED, REASON_NOT_EVALUATED))

                rf_d3_fan = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'env_fan_fault'",
                    (day3_iso,),
                ).fetchone()
                self.assertEqual(rf_d3_fan, (STATE_UNCONFIRMED, NIGHT_NO_REPORT))

                rf_d4_fan = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'env_fan_fault'",
                    ((start + timedelta(days=4)).isoformat(),),
                ).fetchone()
                self.assertEqual(rf_d4_fan, (STATE_UNCONFIRMED, REASON_NOT_COLLECTED))

                rf_d10_fan = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'env_fan_fault'",
                    ((start + timedelta(days=10)).isoformat(),),
                ).fetchone()
                self.assertEqual(rf_d10_fan, (STATE_UNCONFIRMED, REASON_NOT_EVALUATED))
            finally:
                conn.close()

            # Repeated rebuild idempotence (single day + all-days)
            before_dm = _dump_table(db_inc, "device_metrics", "day, device_id")
            before_rf = _dump_table(db_inc, "risk_facts", "day, device_id, code, port")
            rebuild_index(root_inc, day=end)
            self.assertEqual(
                before_dm, _dump_table(db_inc, "device_metrics", "day, device_id")
            )
            self.assertEqual(
                before_rf, _dump_table(db_inc, "risk_facts", "day, device_id, code, port")
            )
            rebuild_index(root_all, all_days=True)
            self.assertEqual(
                before_dm, _dump_table(db_all, "device_metrics", "day, device_id")
            )
            self.assertEqual(
                before_rf, _dump_table(db_all, "risk_facts", "day, device_id, code, port")
            )

    def test_14_15_sqlite_vs_disk_fallback_parity_and_api_boundaries(self) -> None:
        end = date(2026, 12, 30)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_rich_history_root(root, end)

            # Snapshot analysis.json hashes before any index/API work
            analysis_files = sorted((root / "reports").glob("*/analysis.json"))
            hashes_before = {p: _sha256(p) for p in analysis_files}

            # 1) Disk fallback (no cockpit.sqlite at all)
            resp_disk = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=12", today=end
            )
            self.assertEqual(resp_disk.status, 200)
            body_disk = json.loads(resp_disk.body)
            self.assertEqual(body_disk["insights"]["source"]["engine"], "disk_fallback")

            # 2) Build SQLite v4 index and query via API
            rebuild_index(root, all_days=True)
            db_path = cockpit_index_file(root)
            db_hash_before = _sha256(db_path)

            resp_sql = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=12", today=end
            )
            self.assertEqual(resp_sql.status, 200)
            body_sql = json.loads(resp_sql.body)
            self.assertEqual(body_sql["insights"]["source"]["engine"], "sqlite_v4")

            # Read-only guarantee: DB & analysis.json untouched, POST rejected
            self.assertEqual(_sha256(db_path), db_hash_before)
            for p, h in hashes_before.items():
                self.assertEqual(_sha256(p), h)
            self.assertEqual(
                dispatch(root, "POST", f"/api/device/dev-01/trend?date={end.isoformat()}").status,
                405,
            )

            # Backwards-compatible points[] parity between SQLite v4 and disk fallback
            self.assertEqual(body_sql["device_id"], "dev-01")
            self.assertEqual(body_sql["end"], end.isoformat())
            self.assertEqual(body_sql["points"], body_disk["points"])

            # Health trends parity between SQLite v4 and disk fallback
            for metric in ("cpu_percent", "memory_percent", "temp_max_c", "device_score"):
                for wkey in ("30d", "90d"):
                    s_w = dict(body_sql["insights"]["health_trends"][metric]["windows"][wkey])
                    d_w = dict(body_disk["insights"]["health_trends"][metric]["windows"][wkey])
                    s_w.pop("source", None)
                    d_w.pop("source", None)
                    self.assertEqual(s_w, d_w, f"mismatch for {metric}/{wkey}")
                    self.assertIn(s_w["signal_strength"], {SIGNAL_INFO, SIGNAL_ATTENTION})

            # Risk recurrence parity & semantics checks
            rec_sql = body_sql["insights"]["risk_recurrence"]
            rec_disk = body_disk["insights"]["risk_recurrence"]
            by_key_sql = {(r["code"], r["port"]): r for r in rec_sql["items"]}
            by_key_disk = {(r["code"], r["port"]): r for r in rec_disk["items"]}
            self.assertEqual(set(by_key_sql), set(by_key_disk))

            for key in by_key_sql:
                s_item = dict(by_key_sql[key])
                d_item = dict(by_key_disk[key])
                s_item.pop("source", None)
                d_item.pop("source", None)
                self.assertEqual(s_item, d_item, f"recurrence mismatch for {key}")
                self.assertIn(s_item["signal_strength"], {SIGNAL_INFO, SIGNAL_ATTENTION})

            # Verify exact multi-episode flapping & gap bridging for env_fan_fault:
            # Ep1: Day 0,1 active + Day 2,3,4 gaps -> Day 5 resolved
            # Ep2: Day 7 active -> Day 8 resolved
            # Ep3: Day 9 active + Day 10 gap -> Day 11 active (ongoing)
            fan = by_key_sql[("env_fan_fault", "")]
            self.assertEqual(fan["active_days"], 5)
            self.assertEqual(fan["episodes_30d"], 3)
            self.assertEqual(fan["streak_days"], 2)  # Ep3: Day 9 + Day 11 (bridged Day 10!)
            self.assertEqual(fan["streak_span_days"], 3)  # Day 9..Day 11
            self.assertEqual(fan["unverified_gap_days"], 4)  # Days 2, 3, 4, 10
            self.assertTrue(fan["is_flapping"])
            self.assertEqual(fan["insight_type"], "risk_flapping")
            self.assertEqual(fan["signal_strength"], SIGNAL_ATTENTION)

            # Port identity boundary: ge1/0/1 (normalized from GE1/0/1 & GigabitEthernet1/0/1) vs ge1/0/2
            p1 = by_key_sql[("alarm_port_down", "ge1/0/1")]
            p2 = by_key_sql[("alarm_port_down", "ge1/0/2")]
            self.assertEqual(p1["episodes_30d"], 2)  # Day 0 (+gaps 1..4 -> Day 5 res) & Day 7 -> Day 8 res
            self.assertEqual(p1["active_days"], 2)
            self.assertEqual(p1["unverified_gap_days"], 4)  # Days 1, 2, 3, 4
            self.assertEqual(p1["streak_days"], 0)
            self.assertFalse(p1["is_flapping"])

            self.assertEqual(p2["episodes_30d"], 1)  # Day 0,1 (+gaps 2,3,4 -> Day 5 res)
            self.assertEqual(p2["active_days"], 2)
            self.assertEqual(p2["unverified_gap_days"], 3)  # Days 2, 3, 4

            # Privacy & no-absolute-path guarantee
            raw_text = resp_sql.body.decode("utf-8")
            self.assertNotIn(str(root), raw_text)
            self.assertNotIn(str(root.resolve()), raw_text)
            for secret in ("readonly_rsa", "readonly_ops", "raw_path", "ssh_key"):
                self.assertNotIn(secret, raw_text)

            # Partial unindexed day fallback (simulate next day written on disk before rebuild)
            next_day = end + timedelta(days=1)
            inv = _inventory(2)
            _write_device_day(root, next_day, inv[0], cpu=70.0, memory=65.0, temp_max=50.0)
            _write_summaries(root, next_day, inv)
            _write_analysis(
                root,
                next_day,
                inspected=[_insp_row(inv[0], cpu=70.0, memory=65.0, device_score=100)],
                risks=[],
            )
            hybrid = assemble_device_trend(root, "dev-01", next_day, 5)
            assert hybrid is not None
            self.assertEqual(
                hybrid["insights"]["source"]["engine"], "sqlite_v4_with_disk_fallback"
            )
            self.assertEqual(hybrid["points"][-1]["date"], next_day.isoformat())
            self.assertEqual(hybrid["points"][-1]["cpu"], 70.0)

    def test_legacy_pre_lan279_report_and_dual_source_exemption(self) -> None:
        """Legacy analysis.json lacking trend.unconfirmed still enforces evaluation rules."""
        end = date(2026, 12, 30)
        d0 = end - timedelta(days=2)
        d1 = end - timedelta(days=1)
        inv = _inventory(1)
        dev = inv[0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "config" / "device-inventory.json", inv)
            for day in (d0, d1, end):
                _write_device_day(root, day, dev)
                _write_summaries(root, day, inv)

            # Day 0: alarm_port_down on GE1/0/1 while alarms section was unread (came from logs)
            _write_analysis(
                root,
                d0,
                inspected=[_insp_row(dev, device_score=97, worst_severity="P2")],
                risks=[_risk_row(dev, code="alarm_port_down", severity="P2", deduction=3, port="GE1/0/1", ports=["GE1/0/1"])],
                parse_warnings=[
                    {
                        "device_id": "dev-01",
                        "code": "command_failed",
                        "file": "meta_standard.json",
                        "section": "alarms",
                        "message": "活跃告警采集命令全部失败",
                    }
                ],
            )
            # Day 1: legacy report (NO trend.unconfirmed key!) lists GE1/0/1 in trend.resolved
            # while alarms is STILL unread (dual-source exemption -> legitimately resolved!)
            # and ALSO lists env_fan_fault in trend.resolved while fans is unread (-> MUST become unconfirmed!).
            _write_analysis(
                root,
                d1,
                inspected=[_insp_row(dev, device_score=100)],
                risks=[],
                parse_warnings=[
                    {
                        "device_id": "dev-01",
                        "code": "command_failed",
                        "file": "meta_standard.json",
                        "section": "alarms",
                        "message": "活跃告警采集命令全部失败",
                    },
                    {
                        "device_id": "dev-01",
                        "code": "command_failed",
                        "file": "meta_standard.json",
                        "section": "fans",
                        "message": "风扇采集命令全部失败",
                    },
                ],
                trend={
                    "available": True,
                    "previous_date": d0.isoformat(),
                    "new": [],
                    "continuing": [],
                    "resolved": [
                        {"device_id": "dev-01", "code": "alarm_port_down", "port": "GE1/0/1", "severity": "P2"},
                        {"device_id": "dev-01", "code": "env_fan_fault", "severity": "P1"},
                    ],
                    "counts": {"new": 0, "continuing": 0, "resolved": 2},
                    "resources": [],
                },
            )
            rebuild_index(root, all_days=True)
            conn = sqlite3.connect(str(cockpit_index_file(root)))
            try:
                port_row = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'alarm_port_down' AND port = 'ge1/0/1'",
                    (d1.isoformat(),),
                ).fetchone()
                fan_row = conn.execute(
                    "SELECT state, unconfirmed_reason FROM risk_facts "
                    "WHERE day = ? AND device_id = 'dev-01' AND code = 'env_fan_fault'",
                    (d1.isoformat(),),
                ).fetchone()
                self.assertEqual(port_row, (STATE_RESOLVED, None))
                self.assertEqual(fan_row, (STATE_UNCONFIRMED, REASON_NOT_EVALUATED))
            finally:
                conn.close()

    def test_demo_sanitizer_zero_leaks_with_v4_metrics_and_risk_facts(self) -> None:
        end = date(2026, 12, 30)
        with tempfile.TemporaryDirectory() as src_tmp, tempfile.TemporaryDirectory() as out_tmp:
            src = Path(src_tmp)
            out = Path(out_tmp)
            inv = _inventory(2)
            inv[0]["hostname"] = "HQ-SECRET-CORE-01"
            inv[0]["management_ip"] = "172.16.88.10"
            inv[0]["site"] = "SECRETBLDG"
            inv[1]["hostname"] = "BR-SECRET-ACC-02"
            inv[1]["management_ip"] = "172.16.88.11"
            inv[1]["site"] = "BRANCHBLDG"
            _write_json(src / "config" / "device-inventory.json", inv)
            _write_device_day(src, end, inv[0], cpu=42.0, memory=55.0, temp_max=45.0)
            _write_device_day(src, end, inv[1], cpu=20.0, memory=35.0, temp_max=38.0)
            _write_summaries(src, end, inv)
            _write_analysis(
                src,
                end,
                inspected=[
                    _insp_row(inv[0], cpu=42.0, memory=55.0, device_score=92, worst_severity="P1"),
                    _insp_row(inv[1], cpu=20.0, memory=35.0, device_score=100),
                ],
                risks=[_risk_row(inv[0], code="env_fan_fault", severity="P1", deduction=8)],
            )

            report = build_demo_dataset(
                src, out, days=1, salt=bytes.fromhex("0123456789abcdef0123456789abcdef")
            )
            self.assertEqual(report.leaks, [])
            conn = sqlite3.connect(str(cockpit_index_file(out)))
            try:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM device_metrics").fetchone()[0], 2
                )
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM risk_facts").fetchone()[0], 1
                )
            finally:
                conn.close()

    def test_v3_and_corrupt_sqlite_fallback_readonly_and_legacy_score(self) -> None:
        """v3 / corrupt SQLite falls back cleanly to disk without mutating DB; legacy analysis derives device_score."""
        end = date(2026, 12, 30)
        inv = _inventory(1)
        dev = inv[0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "config" / "device-inventory.json", inv)
            for back in range(9, -1, -1):
                day = end - timedelta(days=back)
                _write_device_day(root, day, dev, cpu=30.0 + (9 - back) * 2.0, memory=50.0, temp_max=42.0)
                _write_summaries(root, day, inv)
                # Legacy analysis.json without explicit inspected[].device_score (pre-LAN-159)
                _write_analysis(
                    root,
                    day,
                    inspected=[_insp_row(dev, cpu=30.0 + (9 - back) * 2.0, memory=50.0, device_score=None, worst_severity="P1")],
                    risks=[_risk_row(dev, code="env_fan_fault", severity="P1", deduction=8)],
                )

            # 1) v3 SQLite index: read-only API must fall back to disk and NEVER mutate v3 DB
            db_path = cockpit_index_file(root)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path))
            try:
                conn.executescript(
                    "CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                    "CREATE TABLE day_index (day TEXT PRIMARY KEY, data_present INTEGER, reports_present INTEGER, "
                    "has_analysis_json INTEGER, rebuilt_at TEXT, high_risk_count INTEGER, healthy_devices INTEGER);"
                    "CREATE TABLE device_index (day TEXT, device_id TEXT, basic_status TEXT, standard_status TEXT, "
                    "risk_level TEXT, inspected TEXT, risks TEXT, parse_warnings TEXT, parse_warning_count INTEGER, "
                    "PRIMARY KEY (day, device_id));"
                    "INSERT INTO schema_meta VALUES ('version', '3');"
                )
                conn.commit()
            finally:
                conn.close()
            v3_hash = _sha256(db_path)

            resp_v3 = dispatch(root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=10", today=end)
            self.assertEqual(resp_v3.status, 200)
            body_v3 = json.loads(resp_v3.body)
            self.assertEqual(body_v3["insights"]["source"]["engine"], "disk_fallback")
            self.assertEqual(body_v3["points"][-1]["device_score"], 92)
            self.assertEqual(_sha256(db_path), v3_hash)

            # 2) Corrupt SQLite file: falls back to disk without 500
            db_path.write_bytes(b"not a sqlite database")
            resp_bad = dispatch(root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=10", today=end)
            self.assertEqual(resp_bad.status, 200)
            body_bad = json.loads(resp_bad.body)
            self.assertEqual(body_bad["insights"]["source"]["engine"], "disk_fallback")

            # 3) Rebuild v4 index -> derives formal device_score (92) from deduction on legacy analysis
            rebuild_index(root, all_days=True)
            resp_v4 = dispatch(root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=10", today=end)
            self.assertEqual(resp_v4.status, 200)
            body_v4 = json.loads(resp_v4.body)
            self.assertEqual(body_v4["insights"]["source"]["engine"], "sqlite_v4")
            self.assertEqual(body_v4["points"][-1]["device_score"], 92)
            self.assertEqual(
                body_v4["insights"]["health_trends"]["device_score"]["windows"]["30d"]["median"],
                92.0,
            )


def run_benchmark(*, num_days: int = 90, num_devices: int = 25, query_runs: int = 15) -> dict[str, float]:
    """Reproducible performance benchmark for LAN-283 (90d x 25 devices)."""
    end = date(2026, 12, 30)
    start = end - timedelta(days=num_days - 1)
    inv = _inventory(num_devices)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_json(root / "config" / "device-inventory.json", inv)

        for offset in range(num_days):
            day = start + timedelta(days=offset)
            inspected: list[dict[str, Any]] = []
            risks: list[dict[str, Any]] = []
            for idx, dev in enumerate(inv):
                cpu = 25.0 + (idx % 10) + offset * 0.25
                mem = 40.0 + (idx % 15) + offset * 0.1
                temp = 36.0 + (idx % 8) + offset * 0.05
                _write_device_day(root, day, dev, cpu=cpu, memory=mem, temp_max=temp)
                has_fan = idx == 0 and (offset % 9) in (0, 1, 2)
                ded = 8 if has_fan else 0
                if has_fan:
                    risks.append(_risk_row(dev, code="env_fan_fault", severity="P1", deduction=8))
                inspected.append(
                    _insp_row(
                        dev,
                        cpu=cpu,
                        memory=mem,
                        device_score=100 - ded,
                        worst_severity="P1" if has_fan else None,
                    )
                )
            _write_summaries(root, day, inv)
            _write_analysis(root, day, inspected=inspected, risks=risks)

        t0 = time.perf_counter()
        rebuild_index(root, all_days=True)
        full_rebuild_s = time.perf_counter() - t0

        t1 = time.perf_counter()
        rebuild_index(root, day=end)
        inc_rebuild_s = time.perf_counter() - t1

        # Warm-up 1 call, then time query_runs calls
        first = assemble_device_trend(root, "dev-01", end, 30)
        assert first is not None and first["insights"]["source"]["engine"] == "sqlite_v4"

        query_ms_list: list[float] = []
        for _ in range(query_runs):
            tq = time.perf_counter()
            res = assemble_device_trend(root, "dev-01", end, 30)
            query_ms_list.append((time.perf_counter() - tq) * 1000.0)
            assert res is not None

        return {
            "num_days": float(num_days),
            "num_devices": float(num_devices),
            "full_rebuild_s": round(full_rebuild_s, 4),
            "incremental_rebuild_s": round(inc_rebuild_s, 4),
            "query_median_ms": round(statistics.median(query_ms_list), 3),
            "query_max_ms": round(max(query_ms_list), 3),
        }


class TestPerformanceSmoke(unittest.TestCase):
    """Non-flaky smoke check ensuring the benchmark helper runs cleanly end-to-end."""

    def test_benchmark_smoke_small_matrix(self) -> None:
        # Small matrix in regular CI tests to stay fast and avoid CI timing flakes;
        # full 90d x 25 benchmark is runnable directly via --benchmark.
        stats = run_benchmark(num_days=14, num_devices=5, query_runs=5)
        self.assertGreater(stats["full_rebuild_s"], 0.0)
        self.assertGreater(stats["incremental_rebuild_s"], 0.0)
        self.assertGreater(stats["query_median_ms"], 0.0)


if __name__ == "__main__":
    if "--benchmark" in sys.argv:
        sys.argv.remove("--benchmark")
        bench = run_benchmark(num_days=90, num_devices=25, query_runs=20)
        print(json.dumps(bench, indent=2))
    else:
        unittest.main()
