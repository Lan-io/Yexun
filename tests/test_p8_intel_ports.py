"""Comprehensive tests and 90d x 25 benchmark for LAN-284 (port history & insights)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.deck import assemble_device_trend  # noqa: E402
from aion.cockpit.index import (  # noqa: E402
    SCHEMA_VERSION,
    prune_index_days,
    rebuild_index,
)
from aion.cockpit.queries import (  # noqa: E402
    load_latest_valid_basic_day_before,
    load_port_transitions_range,
    open_index_readonly,
)
from aion.demo.sanitize import build_demo_dataset  # noqa: E402
from aion.intelligence.ports import (  # noqa: E402
    COUNTER_SOURCE_HUAWEI_BRIEF,
    COUNTER_SOURCE_STRUCTURED,
    PORT_FLAPPING_MIN_TRANSITIONS,
    PORT_STATUS_COUNTER_UNAVAILABLE,
    PORT_STATUS_EVALUATED,
    PORT_STATUS_INSUFFICIENT_DATA,
    TRANSITION_COUNTER_RESET,
    TRANSITION_DOWN_TO_UP,
    TRANSITION_ERROR_GROWTH,
    TRANSITION_MISSING_PORT,
    TRANSITION_NEW_PORT,
    TRANSITION_STATE_CHANGE,
    TRANSITION_UP_TO_DOWN,
    analyze_device_port_history,
    classify_counter_availability,
    compute_port_transitions,
    extract_port_snapshot,
    snapshots_have_comparable_counters,
)
from aion.intelligence.trends import SIGNAL_ATTENTION, SIGNAL_INFO  # noqa: E402
from aion.parsers.dptech_basic import parse_dptech_basic  # noqa: E402
from aion.parsers.h3c_basic import parse_h3c_basic  # noqa: E402
from aion.parsers.huawei_basic import parse_huawei_basic  # noqa: E402
from aion.paths import cockpit_index_file, summary_profile_file  # noqa: E402

_FIXTURES = _ROOT / "tests" / "fixtures"
_FORBIDDEN_RISK_TOKENS = frozenset(
    {"P0", "P1", "P2", "P3", "Critical", "CRITICAL", "High", "HIGH"}
)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(folder: str, name: str) -> str:
    return (_FIXTURES / folder / name).read_text(encoding="utf-8")


def _huawei_line(
    name: str,
    phy: str,
    proto: str,
    in_uti: str = "0.10%",
    out_uti: str = "0.20%",
    in_err: int = 0,
    out_err: int = 0,
) -> dict[str, Any]:
    state = (
        "admin_down"
        if phy.startswith("*")
        else ("up" if phy == "up" and proto.startswith("up") else "down")
    )
    return {
        "name": name,
        "state": state,
        "line": f"{name} {phy} {proto} {in_uti} {out_uti} {in_err} {out_err}",
    }


def _huawei_interfaces_json(
    rows: list[dict[str, Any]],
    *,
    total: int | None = None,
    include_error_sums: bool = True,
    override_error_in_sum: int | None = None,
    override_error_out_sum: int | None = None,
) -> dict[str, Any]:
    up = sum(1 for r in rows if r["state"] == "up")
    down = sum(1 for r in rows if r["state"] == "down")
    admin_down = sum(1 for r in rows if r["state"] == "admin_down")
    other = sum(1 for r in rows if r["state"] not in ("up", "down", "admin_down"))
    err_in_sum: int | None = None
    err_out_sum: int | None = None
    if include_error_sums:
        err_in_sum = 0
        err_out_sum = 0
        for r in rows:
            parts = str(r.get("line", "")).split()
            if len(parts) == 7 and not str(r["name"]).lower().startswith("eth-trunk"):
                if parts[5].isdigit():
                    err_in_sum += int(parts[5])
                if parts[6].isdigit():
                    err_out_sum += int(parts[6])
    if override_error_in_sum is not None:
        err_in_sum = override_error_in_sum
    if override_error_out_sum is not None:
        err_out_sum = override_error_out_sum
    return {
        "total": total if total is not None else len(rows),
        "up": up,
        "down": down,
        "admin_down": admin_down,
        "other": other,
        "error_in_sum": err_in_sum,
        "error_out_sum": err_out_sum,
        "interfaces_sample": rows,
    }


def _write_basic_day(
    root: Path,
    day: date,
    device: dict[str, Any],
    interfaces: dict[str, Any] | None,
    *,
    basic_status: str = "ok",
    meta_success: bool | None = True,
    cmd_truncated: bool = False,
) -> None:
    dev_id = str(device["id"])
    base = root / "data" / day.isoformat() / dev_id
    if interfaces is not None:
        _write_json(base / "interfaces.json", interfaces)
    _write_json(
        base / "identity.json",
        {
            "hostname": device["hostname"],
            "model": device["model"],
            "software_version": "V200R019",
            "uptime": "10 weeks, 1 day, 2 hours, 5 minutes",
        },
    )
    if meta_success is not None:
        _write_json(
            base / "meta_basic.json",
            {
                "device_id": dev_id,
                "vendor": device["vendor"],
                "profile": "basic",
                "success": meta_success,
                "commands": [
                    {
                        "name": "interface_brief",
                        "section": "interfaces",
                        "ok": meta_success,
                        "truncated": cmd_truncated,
                    }
                ],
            },
        )
    summary_path = summary_profile_file("basic", day, root)
    existing: dict[str, Any] = (
        json.loads(summary_path.read_text(encoding="utf-8"))
        if summary_path.is_file()
        else {"profile": "basic", "devices": []}
    )
    devices_list: list[dict[str, Any]] = [
        d for d in existing.get("devices", []) if d.get("device_id") != dev_id
    ]
    devices_list.append(
        {
            "device_id": dev_id,
            "hostname": device["hostname"],
            "vendor": device["vendor"],
            "management_ip": device["management_ip"],
            "status": basic_status,
        }
    )
    existing["devices"] = devices_list
    existing["eligible_count"] = len(devices_list)
    existing["attempted_count"] = len(devices_list)
    existing["succeeded_count"] = sum(
        1 for d in devices_list if d.get("status") == "ok"
    )
    existing["failed_count"] = sum(
        1 for d in devices_list if d.get("status") == "fail"
    )
    _write_json(summary_path, existing)


def _dump_port_transitions(db_path: Path) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(str(db_path))
    try:
        return list(
            conn.execute(
                """
                SELECT day, prev_day, device_id, port, transition_type, is_physical,
                       prev_state, curr_state,
                       prev_in_errors, curr_in_errors, delta_in_errors,
                       prev_out_errors, curr_out_errors, delta_out_errors,
                       counter_reset, partial_port_capture
                FROM port_transitions
                ORDER BY day, device_id, port, transition_type
                """
            ).fetchall()
        )
    finally:
        conn.close()


def _assert_no_forbidden_risk_levels(obj: Any, tc: unittest.TestCase) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "signal_strength":
                tc.assertIn(v, (SIGNAL_INFO, SIGNAL_ATTENTION))
            if k in ("insight_type", "signal_strength", "status"):
                tc.assertNotIn(str(v), _FORBIDDEN_RISK_TOKENS)
            _assert_no_forbidden_risk_levels(v, tc)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_forbidden_risk_levels(item, tc)


# =====================================================================
# 1. Normalization, physical classification & deduplication (Cases 1-3, 15)
# =====================================================================


class TestPortNormalizationAndVendors(unittest.TestCase):
    def test_huawei_long_and_short_names_normalize_consistently(self) -> None:
        d1 = date(2026, 12, 1)
        d2 = date(2026, 12, 2)
        p1 = _huawei_interfaces_json(
            [
                _huawei_line("GigabitEthernet1/0/1", "up", "up"),
                _huawei_line("XGigabitEthernet1/7/0/41", "up", "up"),
                _huawei_line("FortyGigE1/6/0/7", "up", "up"),
                _huawei_line("HundredGigE1/0/1", "up", "up"),
                _huawei_line("GigabitEthernet4/0/0(10G)", "up", "up"),
            ]
        )
        p2 = _huawei_interfaces_json(
            [
                _huawei_line("GE1/0/1", "down", "down"),
                _huawei_line("XGE1/7/0/41", "up", "up"),
                _huawei_line("40GE1/6/0/7", "up", "up"),
                _huawei_line("100GE1/0/1", "up", "up"),
                _huawei_line("GE4/0/0(10G)", "up", "up"),
            ]
        )
        s1 = extract_port_snapshot(d1, "dev-hw", p1)
        s2 = extract_port_snapshot(d2, "dev-hw", p2)
        assert s1 is not None and s2 is not None
        self.assertEqual(set(s1.ports), set(s2.ports))
        self.assertEqual(
            set(s1.ports),
            {"ge1/0/1", "xge1/7/0/41", "40ge1/6/0/7", "100ge1/0/1", "ge4/0/0(10g)"},
        )
        self.assertTrue(all(obs.is_physical for obs in s1.ports.values()))

        # Only GE1/0/1 changed state; renamed aliases must NOT trigger new_port/missing_port
        recs = compute_port_transitions(s1, s2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].port, "ge1/0/1")
        self.assertEqual(recs[0].transition_type, TRANSITION_UP_TO_DOWN)
        self.assertEqual(recs[0].is_physical, 1)

    def test_h3c_names_normalize_and_keep_physical_flag_on_ten_gigabit(self) -> None:
        d1 = date(2026, 12, 1)
        d2 = date(2026, 12, 2)
        # Ten-GigabitEthernet1/0/1 normalizes to te1/0/1; physical flag MUST stay True
        p1 = {
            "total": 4,
            "error_in_sum": None,
            "error_out_sum": None,
            "interfaces_sample": [
                {"name": "Ten-GigabitEthernet1/0/1", "state": "up", "line": "Ten-GigabitEthernet1/0/1 UP 10G F A 1"},
                {"name": "M-GigabitEthernet0/0/0", "state": "up", "line": "M-GigabitEthernet0/0/0 UP UP 192.0.2.1 Mgmt"},
                {"name": "GigabitEthernet1/0/2", "state": "up", "line": "GigabitEthernet1/0/2 UP 1G F A 10 Room-A"},
                {"name": "BAGG1", "state": "up", "line": "BAGG1 UP 20G F T 1 Core"},
            ],
        }
        p2 = {
            "total": 4,
            "error_in_sum": None,
            "error_out_sum": None,
            "interfaces_sample": [
                {"name": "TenGigabitEthernet1/0/1", "state": "down", "line": "TenGigabitEthernet1/0/1 DOWN auto auto A 1"},
                {"name": "M-GE0/0/0", "state": "up", "line": "M-GE0/0/0 UP UP 192.0.2.1 Mgmt"},
                {"name": "GE1/0/2", "state": "up", "line": "GE1/0/2 UP 1G F A 10 Room-A"},
                {"name": "BAGG1", "state": "down", "line": "BAGG1 DOWN auto auto T 1 Core"},
            ],
        }
        s1 = extract_port_snapshot(d1, "dev-h3c", p1)
        s2 = extract_port_snapshot(d2, "dev-h3c", p2)
        assert s1 is not None and s2 is not None
        self.assertIn("te1/0/1", s1.ports)
        self.assertTrue(s1.ports["te1/0/1"].is_physical)
        self.assertTrue(s1.ports["mge0/0/0"].is_physical)
        self.assertFalse(s1.ports["bagg1"].is_physical)
        self.assertFalse(s1.counters_available)

        recs = compute_port_transitions(s1, s2)
        by_port = {r.port: r for r in recs}
        self.assertEqual(set(by_port), {"te1/0/1", "bagg1"})
        self.assertEqual(by_port["te1/0/1"].transition_type, TRANSITION_UP_TO_DOWN)
        self.assertEqual(by_port["te1/0/1"].is_physical, 1)
        self.assertEqual(by_port["bagg1"].is_physical, 0)

        # Real H3C fixtures parse cleanly with zero counter fabrication
        h3c_parsed = parse_h3c_basic(
            {"interface_brief": _fixture("h3c_s10506", "display_interface_brief.txt")}
        )["interfaces"]
        h3c_snap = extract_port_snapshot(d1, "dev-h3c", h3c_parsed)
        assert h3c_snap is not None
        self.assertFalse(h3c_snap.partial_port_capture)
        self.assertFalse(h3c_snap.counters_available)

    def test_dptech_names_normalize_and_fixtures_stay_counter_unavailable(self) -> None:
        d1 = date(2026, 12, 1)
        d2 = date(2026, 12, 2)
        lsw_parsed = parse_dptech_basic(
            {"interface_status": _fixture("dptech_lsw6600", "show_interface_status.txt")}
        )["interfaces"]
        adx_parsed = parse_dptech_basic(
            {"interface_brief": _fixture("dptech_adx3000", "show_ip_interface_brief.txt")}
        )["interfaces"]

        lsw_snap = extract_port_snapshot(d1, "dev-lsw", lsw_parsed)
        adx_snap = extract_port_snapshot(d1, "dev-adx", adx_parsed)
        assert lsw_snap is not None and adx_snap is not None
        self.assertFalse(lsw_snap.partial_port_capture)
        self.assertFalse(lsw_snap.counters_available)
        self.assertFalse(adx_snap.counters_available)
        self.assertIn("tengige0_0_0", lsw_snap.ports)
        self.assertIn("100ge0_0_24", lsw_snap.ports)
        self.assertTrue(lsw_snap.ports["tengige0_0_0"].is_physical)
        self.assertFalse(lsw_snap.ports["bond1"].is_physical)
        self.assertTrue(adx_snap.ports["gige0_12"].is_physical)
        self.assertTrue(adx_snap.ports["meth0_20"].is_physical)
        self.assertFalse(adx_snap.ports["vlanif1"].is_physical)

        # Case-insensitive DPtech alias normalization
        p1 = {
            "total": 2,
            "interfaces_sample": [
                {"name": "tengige0_0_0", "state": "up", "line": "tengige0_0_0 1000M 1% 1% full disable up 10"},
                {"name": "hundredgige0_0_24", "state": "up", "line": "hundredgige0_0_24 100000M 0% 0% full disable up 1"},
            ],
        }
        p2 = {
            "total": 2,
            "interfaces_sample": [
                {"name": "TenGigE0_0_0", "state": "down", "line": "TenGigE0_0_0 auto 0% 0% unknown unknown down 10"},
                {"name": "100GE0_0_24", "state": "up", "line": "100GE0_0_24 100000M 0% 0% full disable up 1"},
            ],
        }
        s1 = extract_port_snapshot(d1, "dev-dp", p1)
        s2 = extract_port_snapshot(d2, "dev-dp", p2)
        assert s1 is not None and s2 is not None
        recs = compute_port_transitions(s1, s2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].port, "tengige0_0_0")
        self.assertEqual(recs[0].transition_type, TRANSITION_UP_TO_DOWN)

    def test_duplicate_ports_after_normalization_deduplicate_cleanly(self) -> None:
        d1 = date(2026, 12, 1)
        payload = {
            "total": 2,
            "interfaces_sample": [
                {"name": "GigabitEthernet1/0/1", "state": "up", "line": "GigabitEthernet1/0/1 up up"},
                {"name": "GE1/0/1", "state": "up", "line": "GE1/0/1 up up"},
            ],
        }
        snap = extract_port_snapshot(d1, "dev-dup", payload)
        assert snap is not None
        self.assertEqual(list(snap.ports.keys()), ["ge1/0/1"])
        self.assertTrue(snap.ports["ge1/0/1"].is_physical)


# =====================================================================
# 2. Transitions, flapping, admin_down, missing/added ports (Cases 4-11)
# =====================================================================


class TestTransitionsFlappingAndBoundaries(unittest.TestCase):
    def test_up_down_down_up_new_missing_and_admin_down(self) -> None:
        d1 = date(2026, 12, 1)
        d2 = date(2026, 12, 2)
        d3 = date(2026, 12, 3)

        s1 = extract_port_snapshot(
            d1,
            "dev-01",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up"),
                    _huawei_line("GE1/0/2", "down", "down"),
                    _huawei_line("GE1/0/3", "up", "up"),
                    _huawei_line("GE1/0/4", "up", "up"),
                    _huawei_line("Vlanif10", "up", "up"),
                ]
            ),
        )
        s2 = extract_port_snapshot(
            d2,
            "dev-01",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "down", "down"),  # up -> down
                    _huawei_line("GE1/0/2", "up", "up"),  # down -> up
                    _huawei_line("GE1/0/3", "*down", "down"),  # up -> admin_down (NOT fault)
                    # GE1/0/4 disappeared (missing_port, NOT down)
                    _huawei_line("GE1/0/5", "up", "up"),  # new_port
                    _huawei_line("Vlanif10", "down", "down"),  # logical up -> down (NOT newly_down)
                ]
            ),
        )
        assert s1 is not None and s2 is not None
        recs_12 = compute_port_transitions(s1, s2)
        by_port = {r.port: r for r in recs_12}
        self.assertEqual(by_port["ge1/0/1"].transition_type, TRANSITION_UP_TO_DOWN)
        self.assertEqual(by_port["ge1/0/2"].transition_type, TRANSITION_DOWN_TO_UP)
        self.assertEqual(by_port["ge1/0/3"].transition_type, TRANSITION_STATE_CHANGE)
        self.assertEqual(by_port["ge1/0/3"].curr_state, "admin_down")
        self.assertEqual(by_port["ge1/0/4"].transition_type, TRANSITION_MISSING_PORT)
        self.assertIsNone(by_port["ge1/0/4"].curr_state)
        self.assertEqual(by_port["ge1/0/5"].transition_type, TRANSITION_NEW_PORT)
        self.assertIsNone(by_port["ge1/0/5"].prev_state)
        self.assertEqual(by_port["vlanif10"].is_physical, 0)

        insights_d2 = analyze_device_port_history(
            "dev-01",
            end_day=d2,
            transition_rows=[r.as_dict() for r in recs_12],
            valid_basic_days=2,
            latest_valid_day=d2,
            counter_availability="available",
        )
        _assert_no_forbidden_risk_levels(insights_d2, self)

        # Only physical GE1/0/1 is in newly_down_ports; admin_down, missing_port, logical Vlanif excluded
        nd_ports = [item["port"] for item in insights_d2["newly_down_ports"]["items"]]
        self.assertEqual(nd_ports, ["ge1/0/1"])
        self.assertEqual(insights_d2["newly_down_ports"]["signal_strength"], SIGNAL_ATTENTION)

        # Timeline checks: admin_down & missing_port are info, not attention
        tl_by_port = {ev["port"]: ev for ev in insights_d2["timeline"]}
        self.assertEqual(tl_by_port["ge1/0/3"]["signal_strength"], SIGNAL_INFO)
        self.assertEqual(tl_by_port["ge1/0/4"]["signal_strength"], SIGNAL_INFO)
        self.assertEqual(tl_by_port["vlanif10"]["signal_strength"], SIGNAL_INFO)

        # On D3, GE1/0/1 recovers -> newly_down_ports becomes empty
        s3 = extract_port_snapshot(
            d3,
            "dev-01",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up"),
                    _huawei_line("GE1/0/2", "up", "up"),
                    _huawei_line("GE1/0/3", "*down", "down"),
                    _huawei_line("GE1/0/5", "up", "up"),
                    _huawei_line("Vlanif10", "down", "down"),
                ]
            ),
        )
        assert s3 is not None
        recs_23 = compute_port_transitions(s2, s3)
        insights_d3 = analyze_device_port_history(
            "dev-01",
            end_day=d3,
            transition_rows=[r.as_dict() for r in recs_12 + recs_23],
            valid_basic_days=3,
            latest_valid_day=d3,
            counter_availability="available",
        )
        self.assertEqual(insights_d3["newly_down_ports"]["count"], 0)
        self.assertEqual(insights_d3["newly_down_ports"]["items"], [])

    def test_flapping_threshold_boundary_and_exclusions(self) -> None:
        end = date(2026, 12, 30)
        # Build transitions inside 30d window:
        # - ge1/0/1: 3 up/down transitions -> FLAPPING (exact threshold = 3)
        # - ge1/0/2: 2 up/down transitions -> NOT flapping (below boundary)
        # - ge1/0/3: 4 admin_down state_change transitions -> NOT flapping
        # - ge1/0/4: new_port / missing_port transitions -> NOT flapping
        # - vlanif10: 4 up/down transitions on logical port -> NOT flapping
        # - ge1/0/5: 2 inside 30d + 2 outside 30d -> NOT flapping
        rows: list[dict[str, Any]] = [
            # ge1/0/1: 3 transitions
            {"day": "2026-12-10", "prev_day": "2026-12-09", "device_id": "dev-01", "port": "ge1/0/1", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 1, "prev_state": "up", "curr_state": "down"},
            {"day": "2026-12-12", "prev_day": "2026-12-11", "device_id": "dev-01", "port": "ge1/0/1", "transition_type": TRANSITION_DOWN_TO_UP, "is_physical": 1, "prev_state": "down", "curr_state": "up"},
            {"day": "2026-12-15", "prev_day": "2026-12-14", "device_id": "dev-01", "port": "ge1/0/1", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 1, "prev_state": "up", "curr_state": "down"},
            # ge1/0/2: 2 transitions (boundary - 1)
            {"day": "2026-12-10", "prev_day": "2026-12-09", "device_id": "dev-01", "port": "ge1/0/2", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 1, "prev_state": "up", "curr_state": "down"},
            {"day": "2026-12-11", "prev_day": "2026-12-10", "device_id": "dev-01", "port": "ge1/0/2", "transition_type": TRANSITION_DOWN_TO_UP, "is_physical": 1, "prev_state": "down", "curr_state": "up"},
            # ge1/0/3: 4 admin_down toggles
            {"day": "2026-12-05", "prev_day": "2026-12-04", "device_id": "dev-01", "port": "ge1/0/3", "transition_type": TRANSITION_STATE_CHANGE, "is_physical": 1, "prev_state": "up", "curr_state": "admin_down"},
            {"day": "2026-12-06", "prev_day": "2026-12-05", "device_id": "dev-01", "port": "ge1/0/3", "transition_type": TRANSITION_STATE_CHANGE, "is_physical": 1, "prev_state": "admin_down", "curr_state": "up"},
            {"day": "2026-12-07", "prev_day": "2026-12-06", "device_id": "dev-01", "port": "ge1/0/3", "transition_type": TRANSITION_STATE_CHANGE, "is_physical": 1, "prev_state": "up", "curr_state": "admin_down"},
            {"day": "2026-12-08", "prev_day": "2026-12-07", "device_id": "dev-01", "port": "ge1/0/3", "transition_type": TRANSITION_STATE_CHANGE, "is_physical": 1, "prev_state": "admin_down", "curr_state": "up"},
            # ge1/0/4: new_port / missing_port
            {"day": "2026-12-05", "prev_day": "2026-12-04", "device_id": "dev-01", "port": "ge1/0/4", "transition_type": TRANSITION_MISSING_PORT, "is_physical": 1, "prev_state": "up", "curr_state": None},
            {"day": "2026-12-06", "prev_day": "2026-12-05", "device_id": "dev-01", "port": "ge1/0/4", "transition_type": TRANSITION_NEW_PORT, "is_physical": 1, "prev_state": None, "curr_state": "up"},
            {"day": "2026-12-07", "prev_day": "2026-12-06", "device_id": "dev-01", "port": "ge1/0/4", "transition_type": TRANSITION_MISSING_PORT, "is_physical": 1, "prev_state": "up", "curr_state": None},
            # vlanif10: logical flapping excluded
            {"day": "2026-12-10", "prev_day": "2026-12-09", "device_id": "dev-01", "port": "vlanif10", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 0, "prev_state": "up", "curr_state": "down"},
            {"day": "2026-12-11", "prev_day": "2026-12-10", "device_id": "dev-01", "port": "vlanif10", "transition_type": TRANSITION_DOWN_TO_UP, "is_physical": 0, "prev_state": "down", "curr_state": "up"},
            {"day": "2026-12-12", "prev_day": "2026-12-11", "device_id": "dev-01", "port": "vlanif10", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 0, "prev_state": "up", "curr_state": "down"},
            # ge1/0/5: 2 outside 30d window + 2 inside
            {"day": "2026-11-25", "prev_day": "2026-11-24", "device_id": "dev-01", "port": "ge1/0/5", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 1, "prev_state": "up", "curr_state": "down"},
            {"day": "2026-11-26", "prev_day": "2026-11-25", "device_id": "dev-01", "port": "ge1/0/5", "transition_type": TRANSITION_DOWN_TO_UP, "is_physical": 1, "prev_state": "down", "curr_state": "up"},
            {"day": "2026-12-20", "prev_day": "2026-12-19", "device_id": "dev-01", "port": "ge1/0/5", "transition_type": TRANSITION_UP_TO_DOWN, "is_physical": 1, "prev_state": "up", "curr_state": "down"},
            {"day": "2026-12-21", "prev_day": "2026-12-20", "device_id": "dev-01", "port": "ge1/0/5", "transition_type": TRANSITION_DOWN_TO_UP, "is_physical": 1, "prev_state": "down", "curr_state": "up"},
        ]

        res = analyze_device_port_history(
            "dev-01",
            end_day=end,
            transition_rows=rows,
            valid_basic_days=30,
            latest_valid_day=end,
        )
        _assert_no_forbidden_risk_levels(res, self)
        flap = res["flapping_ports"]
        self.assertEqual(flap["count"], 1)
        self.assertEqual(flap["signal_strength"], SIGNAL_ATTENTION)
        self.assertEqual(flap["items"][0]["port"], "ge1/0/1")
        self.assertEqual(flap["items"][0]["transition_count"], PORT_FLAPPING_MIN_TRANSITIONS)
        self.assertEqual(flap["items"][0]["up_to_down_count"], 2)
        self.assertEqual(flap["items"][0]["down_to_up_count"], 1)


# =====================================================================
# 3. LAN-242 truncated-history boundary guards (Cases 12-14)
# =====================================================================


class TestTruncatedHistoryLan242Boundary(unittest.TestCase):
    def test_pre_lan242_50_row_to_full_232_row_has_zero_false_positives(self) -> None:
        raw = _fixture("huawei_s12700e", "display_interface_brief.txt")
        full_if = parse_huawei_basic({"interface_brief": raw})["interfaces"]
        self.assertEqual(full_if["total"], 232)
        self.assertEqual(len(full_if["interfaces_sample"]), 232)

        # Simulate pre-LAN-242 day: same total=232, only first 50 rows saved
        partial_if = dict(full_if)
        partial_if["interfaces_sample"] = list(full_if["interfaces_sample"][:50])

        # Also toggle one port inside the first 50 rows on the full day to confirm intersection still works
        full_day2 = json.loads(json.dumps(full_if))
        target_row = next(
            r for r in full_day2["interfaces_sample"][:50]
            if r["name"] == "XGigabitEthernet1/7/0/1"
        )
        target_row["state"] = "down"
        target_row["line"] = "XGigabitEthernet1/7/0/1 down down 0% 0% 0 0"

        d1 = date(2026, 12, 10)
        d2 = date(2026, 12, 11)
        d3 = date(2026, 12, 12)

        snap_partial = extract_port_snapshot(d1, "dev-core", partial_if)
        snap_full_d2 = extract_port_snapshot(d2, "dev-core", full_day2)
        assert snap_partial is not None and snap_full_d2 is not None
        self.assertTrue(snap_partial.partial_port_capture)
        self.assertFalse(snap_full_d2.partial_port_capture)

        # Boundary transition: partial -> full
        recs = compute_port_transitions(snap_partial, snap_full_d2)
        # MUST NOT emit new_port for ports #51..#232!
        self.assertFalse(any(r.transition_type == TRANSITION_NEW_PORT for r in recs))
        self.assertFalse(any(r.transition_type == TRANSITION_MISSING_PORT for r in recs))
        # Intersection port change IS detected with partial_port_capture=1
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].port, "xge1/7/0/1")
        self.assertEqual(recs[0].transition_type, TRANSITION_UP_TO_DOWN)
        self.assertEqual(recs[0].partial_port_capture, 1)

        # Next day (d2 full -> d3 full with 1 genuinely added port & 1 genuinely removed port)
        full_day3 = json.loads(json.dumps(full_day2))
        full_day3["interfaces_sample"] = [
            r for r in full_day3["interfaces_sample"] if r["name"] != "XGigabitEthernet1/7/0/2"
        ]
        full_day3["interfaces_sample"].append(
            _huawei_line("XGigabitEthernet1/7/0/99", "up", "up")
        )
        full_day3["total"] = len(full_day3["interfaces_sample"])
        snap_full_d3 = extract_port_snapshot(d3, "dev-core", full_day3)
        assert snap_full_d3 is not None
        self.assertFalse(snap_full_d3.partial_port_capture)

        recs_full = compute_port_transitions(snap_full_d2, snap_full_d3)
        by_port = {r.port: r for r in recs_full}
        self.assertEqual(set(by_port), {"xge1/7/0/2", "xge1/7/0/99"})
        self.assertEqual(by_port["xge1/7/0/2"].transition_type, TRANSITION_MISSING_PORT)
        self.assertEqual(by_port["xge1/7/0/2"].partial_port_capture, 0)
        self.assertEqual(by_port["xge1/7/0/99"].transition_type, TRANSITION_NEW_PORT)
        self.assertEqual(by_port["xge1/7/0/99"].partial_port_capture, 0)

    def test_either_side_truncated_or_cmd_truncated_compares_intersection_only(self) -> None:
        d1 = date(2026, 12, 1)
        d2 = date(2026, 12, 2)
        full = _huawei_interfaces_json(
            [
                _huawei_line("GE1/0/1", "up", "up"),
                _huawei_line("GE1/0/2", "up", "up"),
                _huawei_line("GE1/0/3", "up", "up"),
            ]
        )
        truncated_curr = _huawei_interfaces_json(
            [
                _huawei_line("GE1/0/1", "up", "up"),
                _huawei_line("GE1/0/2", "down", "down"),
            ],
            total=3,
        )
        # Case A: full -> partial (len < total): GE1/0/3 MUST NOT be marked missing_port or down
        s1 = extract_port_snapshot(d1, "dev-01", full)
        s2 = extract_port_snapshot(d2, "dev-01", truncated_curr)
        assert s1 is not None and s2 is not None
        recs = compute_port_transitions(s1, s2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].port, "ge1/0/2")
        self.assertEqual(recs[0].transition_type, TRANSITION_UP_TO_DOWN)
        self.assertEqual(recs[0].partial_port_capture, 1)

        # Case B: meta_basic command_truncated=True forces partial_port_capture even if len==total
        s_cmd_trunc = extract_port_snapshot(
            d2,
            "dev-01",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up"),
                    _huawei_line("GE1/0/2", "up", "up"),
                ]
            ),
            command_truncated=True,
        )
        assert s_cmd_trunc is not None
        self.assertTrue(s_cmd_trunc.partial_port_capture)
        self.assertEqual(compute_port_transitions(s1, s_cmd_trunc), [])


# =====================================================================
# 4. Per-port error counters, wraparound & non-fabrication (Cases 16-19)
# =====================================================================


class TestErrorCounterGrowthAndReset(unittest.TestCase):
    def test_in_and_out_error_growth_and_counter_wraparound(self) -> None:
        d1, d2, d3, d4 = (
            date(2026, 12, 1),
            date(2026, 12, 2),
            date(2026, 12, 3),
            date(2026, 12, 4),
        )
        s1 = extract_port_snapshot(
            d1,
            "dev-hw",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up", in_err=100, out_err=10),
                    _huawei_line("GE1/0/2", "up", "up", in_err=500, out_err=20),
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),
                ]
            ),
        )
        s2 = extract_port_snapshot(
            d2,
            "dev-hw",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up", in_err=145, out_err=10),  # +45 in
                    _huawei_line("GE1/0/2", "up", "up", in_err=500, out_err=35),  # +15 out
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),  # unchanged -> omitted
                ]
            ),
        )
        s3 = extract_port_snapshot(
            d3,
            "dev-hw",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up", in_err=12, out_err=0),  # counter wrap/reboot
                    _huawei_line("GE1/0/2", "up", "up", in_err=500, out_err=35),
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),
                ]
            ),
        )
        s4 = extract_port_snapshot(
            d4,
            "dev-hw",
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up", in_err=32, out_err=4),  # +20 in, +4 out after reset
                    _huawei_line("GE1/0/2", "up", "up", in_err=500, out_err=35),
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),
                ]
            ),
        )
        assert s1 and s2 and s3 and s4
        self.assertEqual(s1.counter_source, COUNTER_SOURCE_HUAWEI_BRIEF)

        r12 = compute_port_transitions(s1, s2)
        r23 = compute_port_transitions(s2, s3)
        r34 = compute_port_transitions(s3, s4)

        by_p12 = {r.port: r for r in r12}
        self.assertEqual(set(by_p12), {"ge1/0/1", "ge1/0/2"})
        self.assertEqual(by_p12["ge1/0/1"].transition_type, TRANSITION_ERROR_GROWTH)
        self.assertEqual(by_p12["ge1/0/1"].delta_in_errors, 45)
        self.assertEqual(by_p12["ge1/0/1"].delta_out_errors, 0)
        self.assertEqual(by_p12["ge1/0/2"].delta_in_errors, 0)
        self.assertEqual(by_p12["ge1/0/2"].delta_out_errors, 15)

        # Wraparound day: counter_reset=1, deltas are None (NEVER negative, NEVER 2^32 wrap!)
        self.assertEqual(len(r23), 1)
        self.assertEqual(r23[0].port, "ge1/0/1")
        self.assertEqual(r23[0].transition_type, TRANSITION_COUNTER_RESET)
        self.assertEqual(r23[0].counter_reset, 1)
        self.assertIsNone(r23[0].delta_in_errors)
        self.assertIsNone(r23[0].delta_out_errors)

        insights = analyze_device_port_history(
            "dev-hw",
            end_day=d4,
            transition_rows=[r.as_dict() for r in r12 + r23 + r34],
            valid_basic_days=4,
            latest_valid_day=d4,
            counter_availability="available",
        )
        _assert_no_forbidden_risk_levels(insights, self)
        err_block = insights["error_growing_ports"]
        self.assertEqual(err_block["status"], PORT_STATUS_EVALUATED)
        self.assertEqual(err_block["counter_reset_events"], 1)
        items = {item["port"]: item for item in err_block["items"]}
        self.assertEqual(set(items), {"ge1/0/1", "ge1/0/2"})
        self.assertEqual(items["ge1/0/1"]["total_delta_in_errors"], 65)  # 45 + 20
        self.assertEqual(items["ge1/0/1"]["total_delta_out_errors"], 4)
        self.assertEqual(items["ge1/0/1"]["counter_reset_count"], 1)
        self.assertEqual(items["ge1/0/2"]["total_delta_out_errors"], 15)

    def test_structured_per_port_counters_supported_and_missing_never_fabricated(self) -> None:
        d1 = date(2026, 12, 1)
        d2 = date(2026, 12, 2)

        # Structured per-port fields work even without Huawei brief line
        p1 = {
            "total": 2,
            "error_in_sum": None,
            "error_out_sum": None,
            "interfaces_sample": [
                {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": 5, "line": "GE1/0/1 UP"},
                {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
            ],
        }
        p2 = {
            "total": 2,
            "error_in_sum": None,
            "error_out_sum": None,
            "interfaces_sample": [
                {"name": "GE1/0/1", "state": "up", "in_errors": 22, "out_errors": 5, "line": "GE1/0/1 UP"},
                {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
            ],
        }
        s1 = extract_port_snapshot(d1, "dev-s", p1)
        s2 = extract_port_snapshot(d2, "dev-s", p2)
        assert s1 and s2
        self.assertEqual(s1.counter_source, COUNTER_SOURCE_STRUCTURED)
        self.assertIsNone(s1.ports["ge1/0/2"].in_errors)
        recs = compute_port_transitions(s1, s2)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].delta_in_errors, 12)

        # Device-level error_in_sum / error_out_sum MUST NEVER be distributed to ports
        # when line does not match verified Huawei 7-column format or sum fails verification!
        bad_free_text = {
            "total": 2,
            "error_in_sum": 999,
            "error_out_sum": 888,
            "interfaces_sample": [
                {"name": "GE1/0/1", "state": "up", "line": "GE1/0/1 UP 1G(a) F(a) A 10 Room-101"},
                {"name": "GE1/0/2", "state": "up", "line": "GE1/0/2 UP 1G(a) F(a) A 20 Room-202"},
            ],
        }
        snap_bad = extract_port_snapshot(d1, "dev-h3c-fake", bad_free_text)
        assert snap_bad is not None
        self.assertFalse(snap_bad.counters_available)
        self.assertIsNone(snap_bad.ports["ge1/0/1"].in_errors)
        self.assertIsNone(snap_bad.ports["ge1/0/1"].out_errors)

        # Mismatched Huawei sum fails verification -> stays unavailable
        mismatched_sum = _huawei_interfaces_json(
            [_huawei_line("GE1/0/1", "up", "up", in_err=10, out_err=2)],
            override_error_in_sum=500,
        )
        snap_mis = extract_port_snapshot(d1, "dev-hw-mis", mismatched_sum)
        assert snap_mis is not None
        self.assertFalse(snap_mis.counters_available)
        self.assertIsNone(snap_mis.ports["ge1/0/1"].in_errors)

        # Missing error header (error_in_sum=None) -> stays unavailable
        no_header = _huawei_interfaces_json(
            [_huawei_line("GE1/0/1", "up", "up", in_err=10, out_err=2)],
            include_error_sums=False,
        )
        snap_nohdr = extract_port_snapshot(d1, "dev-hw-nohdr", no_header)
        assert snap_nohdr is not None
        self.assertFalse(snap_nohdr.counters_available)


# =====================================================================
# 5. SQLite v4 rebuild, idempotency, v3->v4 backfill, API & privacy
#    (Cases 11, 20-25)
# =====================================================================


class TestSqliteV4RebuildApiAndPrivacy(unittest.TestCase):
    def _build_scenario(self, root: Path) -> tuple[list[dict[str, Any]], date]:
        devices = [
            {
                "id": "dev-hw",
                "hostname": "CORP-CORE-01",
                "management_ip": "192.0.2.10",
                "vendor": "Huawei",
                "model": "S12700E",
                "device_type": "switch",
                "role": "core",
                "site": "Campus-North",
                "enabled": True,
            },
            {
                "id": "dev-h3c",
                "hostname": "CORP-AGG-01",
                "management_ip": "192.0.2.11",
                "vendor": "H3C",
                "model": "S10506",
                "device_type": "switch",
                "role": "aggregation",
                "site": "Campus-North",
                "enabled": True,
            },
            {
                "id": "dev-dp",
                "hostname": "CORP-SW-01",
                "management_ip": "192.0.2.12",
                "vendor": "DPtech",
                "model": "LSW6600",
                "device_type": "switch",
                "role": "border",
                "site": "Campus-North",
                "enabled": True,
            },
        ]
        _write_json(root / "config" / "device-inventory.json", devices)

        start = date(2026, 12, 20)
        # Day 0: initial valid basic (Huawei partial 2/3, H3C & DPtech complete with sensitive descriptions in line)
        _write_basic_day(
            root,
            start,
            devices[0],
            _huawei_interfaces_json(
                [
                    _huawei_line("GigabitEthernet1/0/1", "up", "up", in_err=10, out_err=0),
                    _huawei_line("GE1/0/2", "up", "up", in_err=5, out_err=1),
                ],
                total=3,
            ),
        )
        _write_basic_day(
            root,
            start,
            devices[1],
            {
                "total": 2,
                "up": 2,
                "down": 0,
                "admin_down": 0,
                "other": 0,
                "error_in_sum": None,
                "error_out_sum": None,
                "interfaces_sample": [
                    {"name": "Ten-GigabitEthernet1/0/1", "state": "up", "line": "Ten-GigabitEthernet1/0/1 UP 10G F A 1 SecretRoom-404"},
                    {"name": "GE1/0/2", "state": "up", "line": "GE1/0/2 UP 1G F A 10 FinanceDept"},
                ],
            },
        )
        _write_basic_day(
            root,
            start,
            devices[2],
            {
                "total": 2,
                "up": 2,
                "down": 0,
                "admin_down": 0,
                "other": 0,
                "error_in_sum": None,
                "error_out_sum": None,
                "interfaces_sample": [
                    {"name": "tengige0_0_0", "state": "up", "line": "tengige0_0_0 1000M 1% 1% full disable up 10 CMCC-SecretCarrier"},
                    {"name": "bond1", "state": "up", "line": "bond1 20000M 1% 1% full disable up 10 下联负载"},
                ],
            },
        )

        # Day 1: dev-hw basic FAILED (must NOT count as down or break prev_day lookup!)
        _write_basic_day(
            root,
            start + timedelta(days=1),
            devices[0],
            _huawei_interfaces_json([]),
            basic_status="fail",
            meta_success=False,
        )

        # Day 2: dev-hw switches to full capture (3/3) + GE1/0/1 goes down + GE1/0/2 in_err grows (5->30)
        #        prev_day MUST resolve to Day 0 (skipping failed Day 1) with partial_port_capture=1
        _write_basic_day(
            root,
            start + timedelta(days=2),
            devices[0],
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "down", "down", in_err=10, out_err=0),
                    _huawei_line("GE1/0/2", "up", "up", in_err=30, out_err=1),
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),  # 3rd port from LAN-242 switch -> NOT new_port!
                ]
            ),
        )
        # Day 2 H3C: TenGigabitEthernet1/0/1 goes down
        _write_basic_day(
            root,
            start + timedelta(days=2),
            devices[1],
            {
                "total": 2,
                "up": 1,
                "down": 1,
                "admin_down": 0,
                "other": 0,
                "error_in_sum": None,
                "error_out_sum": None,
                "interfaces_sample": [
                    {"name": "TenGigabitEthernet1/0/1", "state": "down", "line": "TenGigabitEthernet1/0/1 DOWN auto auto A 1 SecretRoom-404"},
                    {"name": "GE1/0/2", "state": "up", "line": "GE1/0/2 UP 1G F A 10 FinanceDept"},
                ],
            },
        )
        # Day 2 DPtech: unchanged
        _write_basic_day(
            root,
            start + timedelta(days=2),
            devices[2],
            {
                "total": 2,
                "up": 2,
                "down": 0,
                "admin_down": 0,
                "other": 0,
                "error_in_sum": None,
                "error_out_sum": None,
                "interfaces_sample": [
                    {"name": "tengige0_0_0", "state": "up", "line": "tengige0_0_0 1000M 1% 1% full disable up 10 CMCC-SecretCarrier"},
                    {"name": "bond1", "state": "up", "line": "bond1 20000M 1% 1% full disable up 10 下联负载"},
                ],
            },
        )

        # Day 3: dev-hw GE1/0/1 back up (transition #2)
        _write_basic_day(
            root,
            start + timedelta(days=3),
            devices[0],
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up", in_err=10, out_err=0),
                    _huawei_line("GE1/0/2", "up", "up", in_err=30, out_err=1),
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),
                ]
            ),
        )

        # Day 4: dev-hw GE1/0/1 down again (transition #3 -> FLAPPING + newly_down), GE1/0/2 counter reset
        end = start + timedelta(days=4)
        _write_basic_day(
            root,
            end,
            devices[0],
            _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "down", "down", in_err=10, out_err=0),
                    _huawei_line("GE1/0/2", "up", "up", in_err=2, out_err=0),
                    _huawei_line("GE1/0/3", "up", "up", in_err=0, out_err=0),
                    _huawei_line("GE1/0/4", "up", "up", in_err=0, out_err=0),  # genuine new_port (both full)
                ]
            ),
        )
        return devices, end

    def test_full_vs_incremental_idempotency_corrupt_recovery_and_v3_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root_all = Path(tmp) / "all"
            root_inc = Path(tmp) / "inc"
            _, end = self._build_scenario(root_all)
            _, _ = self._build_scenario(root_inc)
            start = end - timedelta(days=4)

            # 1) Full history rebuild (--all-days)
            rebuild_index(root_all, all_days=True)
            db_all = cockpit_index_file(root_all)
            rows_all = _dump_port_transitions(db_all)
            self.assertGreater(len(rows_all), 0)

            # 2) Idempotency on repeat --all-days
            rebuild_index(root_all, all_days=True)
            self.assertEqual(_dump_port_transitions(db_all), rows_all)

            # 3) Single-day incremental rebuild in chronological order
            for offset in range(5):
                rebuild_index(root_inc, day=start + timedelta(days=offset))
            db_inc = cockpit_index_file(root_inc)
            self.assertEqual(_dump_port_transitions(db_inc), rows_all)

            # Repeat single-day rebuild on latest day stays idempotent
            rebuild_index(root_inc, day=end)
            self.assertEqual(_dump_port_transitions(db_inc), rows_all)

            # 4) Verify specific rows: Day 2 skipped failed Day 1 and compared to Day 0
            day0_iso = start.isoformat()
            day2_iso = (start + timedelta(days=2)).isoformat()
            day4_iso = end.isoformat()
            d2_hw = [r for r in rows_all if r[0] == day2_iso and r[2] == "dev-hw"]
            self.assertEqual({r[3] for r in d2_hw}, {"ge1/0/1", "ge1/0/2"})
            for r in d2_hw:
                self.assertEqual(r[1], day0_iso)  # prev_day skipped failed Day 1
                self.assertEqual(r[15], 1)  # partial_port_capture=1 across LAN-242 boundary

            # Day 4 has genuine new_port ge1/0/4 with partial_port_capture=0
            d4_hw = {r[3]: r for r in rows_all if r[0] == day4_iso and r[2] == "dev-hw"}
            self.assertEqual(d4_hw["ge1/0/4"][4], TRANSITION_NEW_PORT)
            self.assertEqual(d4_hw["ge1/0/4"][15], 0)
            self.assertEqual(d4_hw["ge1/0/2"][4], TRANSITION_COUNTER_RESET)
            self.assertEqual(d4_hw["ge1/0/2"][14], 1)
            self.assertIsNone(d4_hw["ge1/0/2"][10])  # delta_in_errors IS NULL on reset

            # 5) Corruption recovery restores full port_transitions history
            db_inc.write_bytes(b"corrupt sqlite header bytes")
            res_rec = rebuild_index(root_inc, day=end)
            self.assertTrue(res_rec.recovered_all_days)
            self.assertEqual(_dump_port_transitions(db_inc), rows_all)

            # 6) v3 -> v4 single-day upgrade backfills port_transitions without schema bump
            root_v3 = Path(tmp) / "v3"
            self._build_scenario(root_v3)
            db_v3 = cockpit_index_file(root_v3)
            db_v3.parent.mkdir(parents=True, exist_ok=True)
            v3_conn = sqlite3.connect(str(db_v3))
            try:
                v3_conn.executescript(
                    "CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                    "CREATE TABLE day_index (day TEXT PRIMARY KEY, data_present INTEGER, reports_present INTEGER, "
                    "basic_eligible INTEGER, basic_attempted INTEGER, basic_succeeded INTEGER, basic_failed INTEGER, "
                    "standard_eligible INTEGER, standard_attempted INTEGER, standard_succeeded INTEGER, standard_failed INTEGER, "
                    "has_analysis_json INTEGER, has_daily_inspection_html INTEGER, has_registration_xlsx INTEGER, "
                    "rebuilt_at TEXT, inspected_count INTEGER, high_risk_count INTEGER, info_risk_count INTEGER, risk_total INTEGER, "
                    "healthy_devices INTEGER, healthy_rate INTEGER, analysis_risk_level TEXT);"
                    "CREATE TABLE device_index (day TEXT, device_id TEXT, basic_status TEXT, standard_status TEXT, "
                    "risk_level TEXT, inspected TEXT, risks TEXT, parse_warnings TEXT, parse_warning_count INTEGER, "
                    "PRIMARY KEY (day, device_id));"
                    "INSERT INTO schema_meta VALUES ('version', '3');"
                    f"INSERT INTO day_index (day, data_present, reports_present, has_analysis_json, has_daily_inspection_html, has_registration_xlsx, rebuilt_at) VALUES ('{day0_iso}', 1, 0, 0, 0, 0, '2026-12-20 06:00:00');"
                )
                v3_conn.commit()
            finally:
                v3_conn.close()
            rebuild_index(root_v3, day=end)
            self.assertEqual(_dump_port_transitions(db_v3), rows_all)

            # 7) Schema v4 DDL & index usage: port=None uses idx_port_transitions_dev_day,
            #    filtered port=... uses idx_port_transitions_dev_port_day
            ro = open_index_readonly(db_all)
            assert ro is not None
            try:
                ver = ro.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0]
                self.assertEqual(str(ver), SCHEMA_VERSION)
                cols = [str(r[1]) for r in ro.execute("PRAGMA table_info(port_transitions)").fetchall()]
                self.assertEqual(
                    cols,
                    [
                        "day", "prev_day", "device_id", "port", "transition_type", "is_physical",
                        "prev_state", "curr_state",
                        "prev_in_errors", "curr_in_errors", "delta_in_errors",
                        "prev_out_errors", "curr_out_errors", "delta_out_errors",
                        "counter_reset", "partial_port_capture",
                    ],
                )
                plan_lines = [
                    str(r[3])
                    for r in ro.execute(
                        "EXPLAIN QUERY PLAN SELECT * FROM port_transitions "
                        "WHERE device_id = ? AND day >= ? AND day <= ? "
                        "ORDER BY day, port, transition_type",
                        ("dev-hw", day0_iso, day4_iso),
                    ).fetchall()
                ]
                self.assertTrue(
                    any("idx_port_transitions_dev_day" in line for line in plan_lines),
                    f"expected idx_port_transitions_dev_day search, got: {plan_lines}",
                )
                port_plan_lines = [
                    str(r[3])
                    for r in ro.execute(
                        "EXPLAIN QUERY PLAN SELECT * FROM port_transitions "
                        "WHERE device_id = ? AND port = ? AND day >= ? AND day <= ? "
                        "ORDER BY day, port, transition_type",
                        ("dev-hw", "ge1/0/1", day0_iso, day4_iso),
                    ).fetchall()
                ]
                self.assertTrue(
                    any("idx_port_transitions_dev_port_day" in line for line in port_plan_lines),
                    f"expected idx_port_transitions_dev_port_day search, got: {port_plan_lines}",
                )
                # Filtered per-port query helper works too
                only_ge1 = load_port_transitions_range(
                    ro, "dev-hw", day0_iso, day4_iso, port="ge1/0/1"
                )
                assert only_ge1 is not None
                self.assertEqual(len(only_ge1), 3)
            finally:
                ro.close()

            # 8) Prune cleans port_transitions via existing _DAY_KEYED_V4_TABLES
            (root_all / "data" / day4_iso / "dev-hw" / "interfaces.json").unlink()
            for child in (root_all / "data" / day4_iso).rglob("*"):
                if child.is_file():
                    child.unlink()
            for child in sorted((root_all / "data" / day4_iso).rglob("*"), reverse=True):
                if child.is_dir():
                    child.rmdir()
            (root_all / "data" / day4_iso).rmdir()
            pruned = prune_index_days(root_all, date_ref=end + timedelta(days=1))
            self.assertIn(day4_iso, pruned)
            after_prune = _dump_port_transitions(db_all)
            self.assertFalse(any(r[0] == day4_iso for r in after_prune))

    def test_api_compatibility_sqlite_vs_disk_fallback_readonly_and_zero_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, end = self._build_scenario(root)

            # 1) Disk fallback (before SQLite exists)
            resp_disk_hw = dispatch(
                root, "GET", f"/api/device/dev-hw/trend?date={end.isoformat()}&days=10", today=end
            )
            self.assertEqual(resp_disk_hw.status, 200)
            body_disk_hw = json.loads(resp_disk_hw.body)
            self.assertEqual(body_disk_hw["insights"]["source"]["engine"], "disk_fallback")

            resp_disk_h3c = dispatch(
                root, "GET", f"/api/device/dev-h3c/trend?date={end.isoformat()}&days=10", today=end
            )
            body_disk_h3c = json.loads(resp_disk_h3c.body)

            resp_disk_dp = dispatch(
                root, "GET", f"/api/device/dev-dp/trend?date={end.isoformat()}&days=10", today=end
            )
            body_disk_dp = json.loads(resp_disk_dp.body)

            # 2) Build SQLite v4 and query via fast path; DB must stay byte-identical (read-only)
            rebuild_index(root, all_days=True)
            db_path = cockpit_index_file(root)
            db_hash_before = _sha256(db_path)

            resp_sql_hw = dispatch(
                root, "GET", f"/api/device/dev-hw/trend?date={end.isoformat()}&days=10", today=end
            )
            self.assertEqual(resp_sql_hw.status, 200)
            body_sql_hw = json.loads(resp_sql_hw.body)
            self.assertEqual(body_sql_hw["insights"]["source"]["engine"], "sqlite_v4")

            resp_sql_h3c = dispatch(
                root, "GET", f"/api/device/dev-h3c/trend?date={end.isoformat()}&days=10", today=end
            )
            body_sql_h3c = json.loads(resp_sql_h3c.body)

            resp_sql_dp = dispatch(
                root, "GET", f"/api/device/dev-dp/trend?date={end.isoformat()}&days=10", today=end
            )
            body_sql_dp = json.loads(resp_sql_dp.body)

            # Read-only guarantee
            self.assertEqual(_sha256(db_path), db_hash_before)

            # Old API fields intact
            self.assertEqual(body_sql_hw["device_id"], "dev-hw")
            self.assertEqual(body_sql_hw["end"], end.isoformat())
            self.assertEqual(len(body_sql_hw["points"]), 10)
            self.assertIn("health_trends", body_sql_hw["insights"])
            self.assertIn("risk_recurrence", body_sql_hw["insights"])
            self.assertIn("ports", body_sql_hw["insights"])

            # Parity between SQLite v4 and disk fallback (ignoring provenance source engine)
            for sql_b, disk_b in (
                (body_sql_hw, body_disk_hw),
                (body_sql_h3c, body_disk_h3c),
                (body_sql_dp, body_disk_dp),
            ):
                p_sql = sql_b["insights"]["ports"]
                p_disk = disk_b["insights"]["ports"]
                _assert_no_forbidden_risk_levels(p_sql, self)
                _assert_no_forbidden_risk_levels(p_disk, self)
                self.assertEqual(
                    [i["port"] for i in p_sql["newly_down_ports"]["items"]],
                    [i["port"] for i in p_disk["newly_down_ports"]["items"]],
                )
                self.assertEqual(
                    [i["port"] for i in p_sql["flapping_ports"]["items"]],
                    [i["port"] for i in p_disk["flapping_ports"]["items"]],
                )
                self.assertEqual(
                    p_sql["error_growing_ports"]["status"],
                    p_disk["error_growing_ports"]["status"],
                )
                self.assertEqual(
                    [
                        (i["port"], i["total_delta_in_errors"], i["total_delta_out_errors"])
                        for i in p_sql["error_growing_ports"]["items"]
                    ],
                    [
                        (i["port"], i["total_delta_in_errors"], i["total_delta_out_errors"])
                        for i in p_disk["error_growing_ports"]["items"]
                    ],
                )
                self.assertEqual(
                    [(e["date"], e["prev_day"], e["port"], e["transition_type"]) for e in p_sql["timeline"]],
                    [(e["date"], e["prev_day"], e["port"], e["transition_type"]) for e in p_disk["timeline"]],
                )

            # Verify concrete Huawei insights
            hw_ports = body_sql_hw["insights"]["ports"]
            self.assertEqual([i["port"] for i in hw_ports["newly_down_ports"]["items"]], ["ge1/0/1"])
            self.assertEqual([i["port"] for i in hw_ports["flapping_ports"]["items"]], ["ge1/0/1"])
            self.assertEqual(hw_ports["error_growing_ports"]["status"], PORT_STATUS_EVALUATED)
            self.assertEqual(hw_ports["error_growing_ports"]["items"][0]["port"], "ge1/0/2")
            self.assertEqual(hw_ports["error_growing_ports"]["items"][0]["total_delta_in_errors"], 25)

            # Verify H3C & DPtech report counter_unavailable cleanly (never fabricated)
            self.assertEqual(
                body_sql_h3c["insights"]["ports"]["error_growing_ports"]["status"],
                PORT_STATUS_COUNTER_UNAVAILABLE,
            )
            self.assertEqual(
                body_sql_dp["insights"]["ports"]["error_growing_ports"]["status"],
                PORT_STATUS_COUNTER_UNAVAILABLE,
            )

            # Verify timeline required fields present on every event
            required_tl_fields = {
                "device_id",
                "port",
                "date",
                "prev_day",
                "transition_type",
                "prev_state",
                "curr_state",
                "partial_port_capture",
                "prev_in_errors",
                "curr_in_errors",
                "delta_in_errors",
                "prev_out_errors",
                "curr_out_errors",
                "delta_out_errors",
                "counter_reset",
                "insight_type",
                "signal_strength",
                "source",
            }
            for ev in hw_ports["timeline"]:
                self.assertTrue(required_tl_fields.issubset(ev.keys()))

            # 3) Privacy check: NO raw line, NO port descriptions, NO absolute paths, NO creds
            for payload_str in (
                resp_sql_hw.body.decode("utf-8"),
                resp_sql_h3c.body.decode("utf-8"),
                resp_sql_dp.body.decode("utf-8"),
            ):
                for forbidden in (
                    "SecretRoom-404",
                    "FinanceDept",
                    "CMCC-SecretCarrier",
                    "下联负载",
                    str(root),
                    "ssh_key",
                    "nmclaw",
                ):
                    self.assertNotIn(forbidden, payload_str)
            # Also confirm port_transitions SQLite rows contain zero raw descriptions
            db_blob = json.dumps(_dump_port_transitions(db_path), ensure_ascii=False)
            for forbidden in ("SecretRoom-404", "FinanceDept", "CMCC-SecretCarrier", "下联负载", str(root)):
                self.assertNotIn(forbidden, db_blob)

            # 4) Single valid day -> insufficient_data
            single_day_root = Path(tmp) / "single"
            dev_one = {
                "id": "dev-one",
                "hostname": "SITE-A-ONE",
                "management_ip": "192.0.2.50",
                "vendor": "Huawei",
                "model": "S5720",
                "device_type": "switch",
                "enabled": True,
            }
            _write_json(single_day_root / "config" / "device-inventory.json", [dev_one])
            _write_basic_day(
                single_day_root,
                end,
                dev_one,
                _huawei_interfaces_json([_huawei_line("GE1/0/1", "up", "up")]),
            )
            rebuild_index(single_day_root, all_days=True)
            one_trend = assemble_device_trend(single_day_root, "dev-one", end, 10)
            assert one_trend is not None
            self.assertEqual(
                one_trend["insights"]["ports"]["error_growing_ports"]["status"],
                PORT_STATUS_INSUFFICIENT_DATA,
            )

            # 5) Demo sanitization end-to-end passes scan_for_leaks with populated port_transitions
            demo_out = Path(tmp) / "demo"
            report = build_demo_dataset(
                root, demo_out, salt=b"0123456789abcdef", rebuild_index=True
            )
            self.assertEqual(report.leaks, [])
            demo_rows = _dump_port_transitions(cockpit_index_file(demo_out))
            self.assertGreater(len(demo_rows), 0)

            # 6) Missing/failed collection day (Day 1) NEVER marks ports as down
            day1 = end - timedelta(days=3)
            resp_fail_day = dispatch(
                root, "GET", f"/api/device/dev-hw/trend?date={day1.isoformat()}&days=5", today=day1
            )
            self.assertEqual(resp_fail_day.status, 200)
            body_fail_day = json.loads(resp_fail_day.body)
            self.assertEqual(body_fail_day["insights"]["ports"]["newly_down_ports"]["items"], [])
            self.assertEqual(body_fail_day["insights"]["ports"]["timeline"], [])

            # 7) Hybrid path (unindexed newer day on disk) merges smoothly with SQLite v4
            next_day = end + timedelta(days=1)
            devices = json.loads(
                (root / "config" / "device-inventory.json").read_text(encoding="utf-8")
            )
            _write_basic_day(
                root,
                next_day,
                devices[0],
                _huawei_interfaces_json(
                    [
                        _huawei_line("GE1/0/1", "up", "up", in_err=10, out_err=0),
                        _huawei_line("GE1/0/2", "up", "up", in_err=2, out_err=0),
                        _huawei_line("GE1/0/3", "down", "down", in_err=0, out_err=0),
                        _huawei_line("GE1/0/4", "up", "up", in_err=0, out_err=0),
                    ]
                ),
            )
            hybrid = assemble_device_trend(root, "dev-hw", next_day, 10)
            assert hybrid is not None
            self.assertEqual(
                hybrid["insights"]["source"]["engine"], "sqlite_v4_with_disk_fallback"
            )
            self.assertEqual(
                [i["port"] for i in hybrid["insights"]["ports"]["newly_down_ports"]["items"]],
                ["ge1/0/3"],
            )

            # 8) Corrupt SQLite falls back cleanly to disk without mutating or crashing
            db_path.write_bytes(b"not a sqlite file")
            corrupt_hash = _sha256(db_path)
            resp_corrupt = dispatch(
                root, "GET", f"/api/device/dev-hw/trend?date={end.isoformat()}&days=10", today=end
            )
            self.assertEqual(resp_corrupt.status, 200)
            body_corrupt = json.loads(resp_corrupt.body)
            self.assertEqual(body_corrupt["insights"]["source"]["engine"], "disk_fallback")
            self.assertEqual(_sha256(db_path), corrupt_hash)

    def test_disjoint_per_port_and_direction_counters_never_mark_evaluated(self) -> None:
        """PR #315 review finding 1: per-port counter availability requires same-port,
        same-direction non-NULL overlap across days on BOTH SQLite and disk fallback.
        """
        d1 = date(2026, 12, 20)
        d2 = date(2026, 12, 21)

        # Direct unit checks on snapshots_have_comparable_counters
        s_port_a = extract_port_snapshot(
            d1,
            "dev-disjoint-ports",
            {
                "total": 2,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                    {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
                ],
            },
        )
        s_port_b = extract_port_snapshot(
            d2,
            "dev-disjoint-ports",
            {
                "total": 2,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/1 UP"},
                    {"name": "GE1/0/2", "state": "up", "in_errors": 20, "out_errors": None, "line": "GE1/0/2 UP"},
                ],
            },
        )
        assert s_port_a is not None and s_port_b is not None
        self.assertTrue(s_port_a.counters_available)
        self.assertTrue(s_port_b.counters_available)
        # Snapshot booleans are both True, yet NO port has cross-day overlap -> MUST be False
        self.assertFalse(snapshots_have_comparable_counters(s_port_a, s_port_b))
        self.assertEqual(
            classify_counter_availability(
                valid_snapshot_count=2,
                has_comparable_counter_pair=False,
                any_physical_counter=True,
            ),
            ("insufficient_data", "no_comparable_per_port_counter_pair"),
        )

        # Same port, disjoint directions (in_errors on D1 vs out_errors on D2) -> MUST be False
        s_dir_in = extract_port_snapshot(
            d1,
            "dev-disjoint-dir",
            {
                "total": 1,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                ],
            },
        )
        s_dir_out = extract_port_snapshot(
            d2,
            "dev-disjoint-dir",
            {
                "total": 1,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "in_errors": None, "out_errors": 5, "line": "GE1/0/1 UP"},
                ],
            },
        )
        assert s_dir_in is not None and s_dir_out is not None
        self.assertFalse(snapshots_have_comparable_counters(s_dir_in, s_dir_out))

        # Logical-only overlap (no physical counters) -> MUST be False
        s_log1 = extract_port_snapshot(
            d1,
            "dev-log",
            {
                "total": 2,
                "interfaces_sample": [
                    {"name": "Vlanif10", "state": "up", "in_errors": 10, "out_errors": 0, "line": "Vlanif10 UP"},
                    {"name": "GE1/0/1", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/1 UP"},
                ],
            },
        )
        s_log2 = extract_port_snapshot(
            d2,
            "dev-log",
            {
                "total": 2,
                "interfaces_sample": [
                    {"name": "Vlanif10", "state": "up", "in_errors": 10, "out_errors": 0, "line": "Vlanif10 UP"},
                    {"name": "GE1/0/1", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/1 UP"},
                ],
            },
        )
        assert s_log1 is not None and s_log2 is not None
        self.assertFalse(snapshots_have_comparable_counters(s_log1, s_log2))

        # Partial NULLs WITH same-port, same-direction overlap -> True
        s_partial_ok1 = extract_port_snapshot(
            d1,
            "dev-partial-ok",
            {
                "total": 2,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                    {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
                ],
            },
        )
        s_partial_ok2 = extract_port_snapshot(
            d2,
            "dev-partial-ok",
            {
                "total": 2,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                    {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
                ],
            },
        )
        assert s_partial_ok1 is not None and s_partial_ok2 is not None
        self.assertTrue(snapshots_have_comparable_counters(s_partial_ok1, s_partial_ok2))

        # End-to-end API parity between disk fallback and SQLite v4
        devices = [
            {"id": "dev-disjoint-ports", "hostname": "SW-DP", "management_ip": "192.0.2.31", "vendor": "H3C", "model": "S10506", "device_type": "switch", "enabled": True},
            {"id": "dev-disjoint-dir", "hostname": "SW-DD", "management_ip": "192.0.2.32", "vendor": "H3C", "model": "S10506", "device_type": "switch", "enabled": True},
            {"id": "dev-partial-ok", "hostname": "SW-PO", "management_ip": "192.0.2.33", "vendor": "H3C", "model": "S10506", "device_type": "switch", "enabled": True},
            {"id": "dev-no-counters", "hostname": "SW-NC", "management_ip": "192.0.2.34", "vendor": "H3C", "model": "S10506", "device_type": "switch", "enabled": True},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "config" / "device-inventory.json", devices)

            # dev-disjoint-ports: GE1/0/1 has in_errors on D1 (plus state change on D2 with NULL),
            # GE1/0/2 has in_errors only on D2 -> NO cross-day overlap!
            _write_basic_day(
                root, d1, devices[0],
                {
                    "total": 2, "up": 2, "down": 0, "admin_down": 0, "other": 0,
                    "error_in_sum": None, "error_out_sum": None,
                    "interfaces_sample": [
                        {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                        {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
                    ],
                },
            )
            _write_basic_day(
                root, d2, devices[0],
                {
                    "total": 2, "up": 1, "down": 1, "admin_down": 0, "other": 0,
                    "error_in_sum": None, "error_out_sum": None,
                    "interfaces_sample": [
                        {"name": "GE1/0/1", "state": "down", "in_errors": None, "out_errors": None, "line": "GE1/0/1 DOWN"},
                        {"name": "GE1/0/2", "state": "up", "in_errors": 20, "out_errors": None, "line": "GE1/0/2 UP"},
                    ],
                },
            )

            # dev-disjoint-dir: same port GE1/0/1, in_errors on D1, out_errors on D2
            _write_basic_day(
                root, d1, devices[1],
                {
                    "total": 1, "up": 1, "down": 0, "admin_down": 0, "other": 0,
                    "error_in_sum": None, "error_out_sum": None,
                    "interfaces_sample": [
                        {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                    ],
                },
            )
            _write_basic_day(
                root, d2, devices[1],
                {
                    "total": 1, "up": 1, "down": 0, "admin_down": 0, "other": 0,
                    "error_in_sum": None, "error_out_sum": None,
                    "interfaces_sample": [
                        {"name": "GE1/0/1", "state": "up", "in_errors": None, "out_errors": 5, "line": "GE1/0/1 UP"},
                    ],
                },
            )

            # dev-partial-ok: GE1/0/1 in_errors overlaps across D1 & D2 (unchanged -> 0 transitions),
            # GE1/0/2 stays NULL -> evaluated!
            for d in (d1, d2):
                _write_basic_day(
                    root, d, devices[2],
                    {
                        "total": 2, "up": 2, "down": 0, "admin_down": 0, "other": 0,
                        "error_in_sum": None, "error_out_sum": None,
                        "interfaces_sample": [
                            {"name": "GE1/0/1", "state": "up", "in_errors": 10, "out_errors": None, "line": "GE1/0/1 UP"},
                            {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
                        ],
                    },
                )

            # dev-no-counters: all NULL on both days -> counter_unavailable
            for d in (d1, d2):
                _write_basic_day(
                    root, d, devices[3],
                    {
                        "total": 1, "up": 1, "down": 0, "admin_down": 0, "other": 0,
                        "error_in_sum": None, "error_out_sum": None,
                        "interfaces_sample": [
                            {"name": "GE1/0/1", "state": "up", "line": "GE1/0/1 UP 1G(a) F(a) A 10"},
                        ],
                    },
                )

            expected = {
                "dev-disjoint-ports": (PORT_STATUS_INSUFFICIENT_DATA, "no_comparable_per_port_counter_pair"),
                "dev-disjoint-dir": (PORT_STATUS_INSUFFICIENT_DATA, "no_comparable_per_port_counter_pair"),
                "dev-partial-ok": (PORT_STATUS_EVALUATED, None),
                "dev-no-counters": (PORT_STATUS_COUNTER_UNAVAILABLE, "per_port_counters_unavailable"),
            }

            disk_results: dict[str, dict[str, Any]] = {}
            for dev_id, (exp_status, exp_reason) in expected.items():
                resp = dispatch(root, "GET", f"/api/device/{dev_id}/trend?date={d2.isoformat()}&days=5", today=d2)
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.body)
                self.assertEqual(body["insights"]["source"]["engine"], "disk_fallback")
                err_b = body["insights"]["ports"]["error_growing_ports"]
                self.assertEqual((err_b["status"], err_b["reason"]), (exp_status, exp_reason), dev_id)
                disk_results[dev_id] = body["insights"]["ports"]

            rebuild_index(root, all_days=True)
            for dev_id, (exp_status, exp_reason) in expected.items():
                resp = dispatch(root, "GET", f"/api/device/{dev_id}/trend?date={d2.isoformat()}&days=5", today=d2)
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.body)
                self.assertEqual(body["insights"]["source"]["engine"], "sqlite_v4")
                sql_ports = body["insights"]["ports"]
                err_b = sql_ports["error_growing_ports"]
                self.assertEqual((err_b["status"], err_b["reason"]), (exp_status, exp_reason), dev_id)
                # Full status parity with disk fallback across all insight blocks
                for key in ("newly_down_ports", "flapping_ports", "error_growing_ports"):
                    self.assertEqual(sql_ports[key]["status"], disk_results[dev_id][key]["status"], (dev_id, key))
                    self.assertEqual(sql_ports[key]["reason"], disk_results[dev_id][key]["reason"], (dev_id, key))

    def test_over_90_day_baseline_unchanged_ports_sqlite_and_disk_parity(self) -> None:
        """PR #315 review finding 2: prior valid basic baseline > 90 days ago with zero
        transitions must be discovered identically by SQLite v4 and disk fallback.
        """
        old_baseline = date(2026, 8, 1)  # 151 days before end (outside 90d health-trend window)
        recent_day = date(2026, 12, 29)  # single valid day inside 30d window
        end = date(2026, 12, 30)

        devices = [
            {"id": "dev-hw-gap", "hostname": "HW-GAP", "management_ip": "192.0.2.41", "vendor": "Huawei", "model": "S12700E", "device_type": "switch", "enabled": True},
            {"id": "dev-h3c-gap", "hostname": "H3C-GAP", "management_ip": "192.0.2.42", "vendor": "H3C", "model": "S10506", "device_type": "switch", "enabled": True},
            {"id": "dev-disjoint-gap", "hostname": "DJ-GAP", "management_ip": "192.0.2.43", "vendor": "H3C", "model": "S10506", "device_type": "switch", "enabled": True},
            {"id": "dev-only-old", "hostname": "OLD-ONLY", "management_ip": "192.0.2.44", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
        ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "config" / "device-inventory.json", devices)

            # 1) Huawei: identical ports and counters on old_baseline (Aug 1) and recent_day (Dec 29) -> 0 transition rows
            hw_if = _huawei_interfaces_json(
                [
                    _huawei_line("GE1/0/1", "up", "up", in_err=12, out_err=0),
                    _huawei_line("GE1/0/2", "down", "down", in_err=0, out_err=0),
                ]
            )
            _write_basic_day(root, old_baseline, devices[0], hw_if)
            _write_basic_day(root, recent_day, devices[0], hw_if)

            # 2) H3C: identical ports without counters across > 90-day gap -> 0 transition rows
            h3c_if = {
                "total": 2, "up": 2, "down": 0, "admin_down": 0, "other": 0,
                "error_in_sum": None, "error_out_sum": None,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "line": "GE1/0/1 UP 1G(a) F(a) A 10"},
                    {"name": "GE1/0/2", "state": "up", "line": "GE1/0/2 UP 1G(a) F(a) A 10"},
                ],
            }
            _write_basic_day(root, old_baseline, devices[1], h3c_if)
            _write_basic_day(root, recent_day, devices[1], h3c_if)

            # 3) Disjoint structured counters across > 90-day gap -> newly_down/flapping evaluated, error_growing insufficient_data
            _write_basic_day(
                root, old_baseline, devices[2],
                {
                    "total": 2, "up": 2, "down": 0, "admin_down": 0, "other": 0,
                    "error_in_sum": None, "error_out_sum": None,
                    "interfaces_sample": [
                        {"name": "GE1/0/1", "state": "up", "in_errors": 5, "out_errors": None, "line": "GE1/0/1 UP"},
                        {"name": "GE1/0/2", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/2 UP"},
                    ],
                },
            )
            _write_basic_day(
                root, recent_day, devices[2],
                {
                    "total": 2, "up": 2, "down": 0, "admin_down": 0, "other": 0,
                    "error_in_sum": None, "error_out_sum": None,
                    "interfaces_sample": [
                        {"name": "GE1/0/1", "state": "up", "in_errors": None, "out_errors": None, "line": "GE1/0/1 UP"},
                        {"name": "GE1/0/2", "state": "up", "in_errors": 8, "out_errors": None, "line": "GE1/0/2 UP"},
                    ],
                },
            )

            # 4) Only old_baseline exists (0 valid days inside 30d window) -> all insufficient_data
            _write_basic_day(root, old_baseline, devices[3], hw_if)

            expected = {
                "dev-hw-gap": (PORT_STATUS_EVALUATED, PORT_STATUS_EVALUATED, PORT_STATUS_EVALUATED, None),
                "dev-h3c-gap": (PORT_STATUS_EVALUATED, PORT_STATUS_EVALUATED, PORT_STATUS_COUNTER_UNAVAILABLE, "per_port_counters_unavailable"),
                "dev-disjoint-gap": (PORT_STATUS_EVALUATED, PORT_STATUS_EVALUATED, PORT_STATUS_INSUFFICIENT_DATA, "no_comparable_per_port_counter_pair"),
                "dev-only-old": (PORT_STATUS_INSUFFICIENT_DATA, PORT_STATUS_INSUFFICIENT_DATA, PORT_STATUS_INSUFFICIENT_DATA, "fewer_than_two_valid_basic_days"),
            }

            # Query disk fallback BEFORE building SQLite
            disk_by_dev: dict[str, dict[str, Any]] = {}
            for dev_id, (nd_st, fl_st, er_st, er_reason) in expected.items():
                resp = dispatch(root, "GET", f"/api/device/{dev_id}/trend?date={end.isoformat()}&days=30", today=end)
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.body)
                self.assertEqual(body["insights"]["source"]["engine"], "disk_fallback")
                ports = body["insights"]["ports"]
                self.assertEqual(ports["newly_down_ports"]["status"], nd_st, dev_id)
                self.assertEqual(ports["flapping_ports"]["status"], fl_st, dev_id)
                self.assertEqual(ports["error_growing_ports"]["status"], er_st, dev_id)
                self.assertEqual(ports["error_growing_ports"]["reason"], er_reason, dev_id)
                self.assertEqual(ports["timeline"], [], dev_id)
                disk_by_dev[dev_id] = ports

            # Build SQLite v4 and verify 0 transition rows + exact baseline discovery + index use + parity
            rebuild_index(root, all_days=True)
            db_path = cockpit_index_file(root)
            self.assertEqual(_dump_port_transitions(db_path), [])

            ro = open_index_readonly(db_path)
            assert ro is not None
            try:
                start_30_iso = (end - timedelta(days=29)).isoformat()
                self.assertEqual(
                    load_latest_valid_basic_day_before(ro, "dev-hw-gap", start_30_iso),
                    old_baseline.isoformat(),
                )
                plan_lines = [
                    str(r[3])
                    for r in ro.execute(
                        "EXPLAIN QUERY PLAN SELECT day FROM device_metrics "
                        "WHERE device_id = ? AND day < ? AND if_total IS NOT NULL AND if_total > 0 "
                        "ORDER BY day DESC LIMIT 1",
                        ("dev-hw-gap", start_30_iso),
                    ).fetchall()
                ]
                self.assertTrue(
                    any("idx_device_metrics_dev_day" in line for line in plan_lines),
                    f"expected idx_device_metrics_dev_day scan, got: {plan_lines}",
                )
            finally:
                ro.close()

            for dev_id, (nd_st, fl_st, er_st, er_reason) in expected.items():
                resp = dispatch(root, "GET", f"/api/device/{dev_id}/trend?date={end.isoformat()}&days=30", today=end)
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.body)
                self.assertEqual(body["insights"]["source"]["engine"], "sqlite_v4")
                sql_ports = body["insights"]["ports"]
                self.assertEqual(sql_ports["newly_down_ports"]["status"], nd_st, dev_id)
                self.assertEqual(sql_ports["flapping_ports"]["status"], fl_st, dev_id)
                self.assertEqual(sql_ports["error_growing_ports"]["status"], er_st, dev_id)
                self.assertEqual(sql_ports["error_growing_ports"]["reason"], er_reason, dev_id)
                self.assertEqual(sql_ports["valid_basic_days"], disk_by_dev[dev_id]["valid_basic_days"], dev_id)
                self.assertEqual(sql_ports["latest_valid_day"], disk_by_dev[dev_id]["latest_valid_day"], dev_id)
                self.assertEqual(sql_ports["timeline"], disk_by_dev[dev_id]["timeline"], dev_id)


# =====================================================================
# 6. Reproducible 90d x 25 performance & storage benchmark
# =====================================================================


def _measure_port_transitions_bytes(db_path: Path) -> tuple[int, str]:
    """Measure SQLite storage used by ``port_transitions`` + its index.

    Uses SQLite ``dbstat`` virtual table when compiled in; otherwise falls back
    to exact serialized row payload estimate + total DB file size.
    """
    conn = sqlite3.connect(str(db_path))
    try:
        try:
            row = conn.execute(
                "SELECT COALESCE(SUM(pgsize), 0) FROM dbstat "
                "WHERE name IN ('port_transitions', 'idx_port_transitions_dev_port_day', "
                "'sqlite_autoindex_port_transitions_1')"
            ).fetchone()
            if row is not None and row[0] is not None:
                return int(row[0]), "sqlite_dbstat"
        except sqlite3.OperationalError:
            pass
        # Fallback: copy DB, drop port_transitions + VACUUM, compare file sizes
        with tempfile.TemporaryDirectory() as tmp:
            copy_path = Path(tmp) / "without_pt.sqlite"
            dst = sqlite3.connect(str(copy_path))
            try:
                conn.backup(dst)
                dst.execute("DROP TABLE port_transitions;")
                dst.commit()
                dst.execute("VACUUM;")
                dst.commit()
            finally:
                dst.close()
            delta = max(0, db_path.stat().st_size - copy_path.stat().st_size)
            return delta, "vacuum_delta"
    finally:
        conn.close()


def run_benchmark(
    *,
    num_days: int = 90,
    num_devices: int = 25,
    ports_per_device: int = 56,
    query_runs: int = 20,
) -> dict[str, Any]:
    """Reproducible multi-vendor 90d x 25 devices benchmark for LAN-284."""
    end = date(2026, 12, 30)
    start = end - timedelta(days=num_days - 1)
    vendors = ("Huawei", "H3C", "DPtech")
    inventory: list[dict[str, Any]] = []
    for idx in range(num_devices):
        vendor = vendors[idx % len(vendors)]
        model = (
            "S12700E"
            if vendor == "Huawei"
            else ("S10506" if vendor == "H3C" else "LSW6600")
        )
        inventory.append(
            {
                "id": f"dev-{idx + 1:02d}",
                "hostname": f"SITE-A-{vendor.upper()}-{idx + 1:02d}",
                "management_ip": f"192.0.2.{idx + 10}",
                "vendor": vendor,
                "model": model,
                "device_type": "switch",
                "role": "core" if idx < 4 else "access",
                "site": "SITE-A",
                "enabled": True,
            }
        )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_json(root / "config" / "device-inventory.json", inventory)

        for offset in range(num_days):
            day = start + timedelta(days=offset)
            summary_devs: list[dict[str, Any]] = []
            for idx, dev in enumerate(inventory):
                dev_id = dev["id"]
                vendor = dev["vendor"]
                rows: list[dict[str, Any]] = []
                err_in_sum: int | None = 0 if vendor == "Huawei" else None
                err_out_sum: int | None = 0 if vendor == "Huawei" else None

                for p_idx in range(1, ports_per_device + 1):
                    # Representative fleet churn: ~1 flapping port + ~1 intermittent port +
                    # ~2 error-growing ports on Huawei devices; remaining ports stay steady.
                    if p_idx == 1 and offset % 7 in (0, 1):
                        state = "down"
                    elif p_idx == 2 and offset in (20, 45, 70):
                        state = "down"
                    elif p_idx == 3:
                        state = "admin_down"
                    else:
                        state = "up"

                    if vendor == "Huawei":
                        name = f"GE1/0/{p_idx}"
                        in_err = (offset * 5) if p_idx in (4, 5) else 0
                        out_err = (offset * 2) if p_idx == 4 else 0
                        if p_idx == 4 and offset >= 60:
                            in_err = (offset - 60) * 5  # 1 counter reset on day 60
                        phy = "*down" if state == "admin_down" else state
                        proto = "up" if state == "up" else "down"
                        rows.append(
                            {
                                "name": name,
                                "state": state,
                                "line": f"{name} {phy} {proto} 0.1% 0.2% {in_err} {out_err}",
                            }
                        )
                        assert err_in_sum is not None and err_out_sum is not None
                        err_in_sum += in_err
                        err_out_sum += out_err
                    elif vendor == "H3C":
                        name = f"GE1/0/{p_idx}"
                        lnk = "ADM" if state == "admin_down" else state.upper()
                        rows.append(
                            {
                                "name": name,
                                "state": state,
                                "line": f"{name} {lnk} 1G(a) F(a) A 10",
                            }
                        )
                    else:
                        name = f"tengige0_0_{p_idx - 1}"
                        st = "adm" if state == "admin_down" else state
                        rows.append(
                            {
                                "name": name,
                                "state": state,
                                "line": f"{name} 1000M 0% 0% full disable {st} 10",
                            }
                        )

                iface_payload = {
                    "total": len(rows),
                    "up": sum(1 for r in rows if r["state"] == "up"),
                    "down": sum(1 for r in rows if r["state"] == "down"),
                    "admin_down": sum(1 for r in rows if r["state"] == "admin_down"),
                    "other": 0,
                    "physical_total": len(rows),
                    "physical_up": sum(1 for r in rows if r["state"] == "up"),
                    "error_in_sum": err_in_sum,
                    "error_out_sum": err_out_sum,
                    "interfaces_sample": rows,
                }
                base = root / "data" / day.isoformat() / dev_id
                _write_json(base / "interfaces.json", iface_payload)
                summary_devs.append(
                    {
                        "device_id": dev_id,
                        "hostname": dev["hostname"],
                        "vendor": vendor,
                        "management_ip": dev["management_ip"],
                        "status": "ok",
                    }
                )
            _write_json(
                summary_profile_file("basic", day, root),
                {
                    "profile": "basic",
                    "eligible_count": len(summary_devs),
                    "attempted_count": len(summary_devs),
                    "succeeded_count": len(summary_devs),
                    "failed_count": 0,
                    "devices": summary_devs,
                },
            )

        t0 = time.perf_counter()
        rebuild_index(root, all_days=True)
        full_rebuild_s = time.perf_counter() - t0

        t1 = time.perf_counter()
        rebuild_index(root, day=end)
        inc_rebuild_s = time.perf_counter() - t1

        db_path = cockpit_index_file(root)
        ro = open_index_readonly(db_path)
        assert ro is not None
        try:
            row_count = int(
                ro.execute("SELECT COUNT(*) FROM port_transitions").fetchone()[0]
            )
            start_30_iso = (end - timedelta(days=29)).isoformat()
            end_iso = end.isoformat()
            # Warm-up
            _ = load_port_transitions_range(ro, "dev-01", start_30_iso, end_iso)
            sql_query_ms: list[float] = []
            for _ in range(query_runs):
                tq = time.perf_counter()
                _ = load_port_transitions_range(ro, "dev-01", start_30_iso, end_iso)
                sql_query_ms.append((time.perf_counter() - tq) * 1000.0)
        finally:
            ro.close()

        # Full API query timing (warm-up 1 call)
        _ = assemble_device_trend(root, "dev-01", end, 30)
        api_query_ms: list[float] = []
        for _ in range(query_runs):
            ta = time.perf_counter()
            res = assemble_device_trend(root, "dev-01", end, 30)
            api_query_ms.append((time.perf_counter() - ta) * 1000.0)
            assert res is not None

        pt_bytes, size_method = _measure_port_transitions_bytes(db_path)
        total_db_bytes = db_path.stat().st_size

        return {
            "num_days": num_days,
            "num_devices": num_devices,
            "ports_per_device": ports_per_device,
            "port_transition_rows": row_count,
            "full_rebuild_s": round(full_rebuild_s, 4),
            "incremental_rebuild_s": round(inc_rebuild_s, 4),
            "sqlite_port_query_median_ms": round(statistics.median(sql_query_ms), 3),
            "sqlite_port_query_max_ms": round(max(sql_query_ms), 3),
            "api_trend_query_median_ms": round(statistics.median(api_query_ms), 3),
            "api_trend_query_max_ms": round(max(api_query_ms), 3),
            "port_transitions_bytes": pt_bytes,
            "port_transitions_mb": round(pt_bytes / (1024 * 1024), 4),
            "port_transitions_size_method": size_method,
            "total_sqlite_mb": round(total_db_bytes / (1024 * 1024), 4),
        }


class TestPerformanceSmoke(unittest.TestCase):
    def test_benchmark_smoke_small_matrix(self) -> None:
        stats = run_benchmark(
            num_days=15, num_devices=6, ports_per_device=24, query_runs=5
        )
        self.assertGreater(stats["port_transition_rows"], 0)
        self.assertLess(stats["port_transitions_mb"], 5.0)
        self.assertGreater(stats["full_rebuild_s"], 0.0)


if __name__ == "__main__":
    if "--benchmark" in sys.argv:
        sys.argv.remove("--benchmark")
        bench = run_benchmark(
            num_days=90, num_devices=25, ports_per_device=56, query_runs=20
        )
        print(json.dumps(bench, indent=2))
    else:
        unittest.main()
