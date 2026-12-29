"""LAN-279 (T8-06 / B6): unified risk recovery vs unconfirmed semantics.

Covers the full producer-to-consumer chain on isolated temp directories:
- analysis.json (day_trends + evaluation)
- daily_inspection.html & daily_inspection.md (report renderer)
- RiskReports, holds, /api/fleet, /api/device/<id>, /api/timeline
- AI briefing input and Q&A device_source
- historical report backward compatibility (without modifying legacy files on disk)
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis import analyze_day, load_day  # noqa: E402
from aion.assist import briefing  # noqa: E402
from aion.assist.briefing import build as build_briefing  # noqa: E402
from aion.assist.qa.device_source import lookup as qa_lookup  # noqa: E402
from aion.assist.queue import run_once  # noqa: E402
from aion.assist.settings import parse_assist  # noqa: E402
from aion.assist.usecases import REGISTRY  # noqa: E402
from aion.cockpit.assist_view import assemble_assist  # noqa: E402
from aion.cockpit.deck import (  # noqa: E402
    assemble_device_dossier,
    assemble_fleet,
    assemble_timeline,
)
from aion.cockpit.holds import HOLDS_REL, assemble_holds  # noqa: E402
from aion.cockpit.risk_nights import RiskReports, assemble_risk_nights  # noqa: E402
from aion.report.cli import generate_daily_report  # noqa: E402
from aion.report.renderer import render_html, render_markdown  # noqa: E402

DAY = date(2026, 12, 20)
YESTERDAY = DAY - timedelta(days=1)

PORT_1 = "GigabitEthernet0/0/1"
PORT_2 = "GigabitEthernet0/0/2"
DOWN_P1 = f"2026-12-19 02:00:00 SW-01 Interface {PORT_1} has turned into DOWN state."
DOWN_P2 = f"2026-12-19 02:01:00 SW-01 Interface {PORT_2} has turned into DOWN state."
OTHER_ALARM = "0x81  Major  2026-12-19 02:00:00  BGP peer session flap detected"
OPTICAL_LOG = (
    "2026-12-19 01:00:00 SW-01 %%01SRM/4/OPTPWRLOW(l)[1]:"
    "Optical module RX power is too low. (InterfaceName=XGigabitEthernet0/0/3)"
)
POWER_ALARM = (
    "1/Independent/2026-12-20 02:00:00+08:00/-/0xffdc2001/"
    'hwPowerFault/Critical/Start/ Power 1 faulty. (EntPhysicalName="POWER 1")'
)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_inventory(root: Path, *device_ids: str) -> list[dict[str, Any]]:
    rows = [
        {
            "id": dev_id,
            "hostname": f"SITE-A-{dev_id.upper()}",
            "management_ip": f"192.0.2.{idx}",
            "vendor": "Huawei",
            "role": "access",
            "device_type": "switch",
            "enabled": True,
            "tags": [],
        }
        for idx, dev_id in enumerate(device_ids, start=10)
    ]
    _write_json(root / "config" / "device-inventory.json", rows)
    return rows


def _plant_day(
    root: Path,
    day: date,
    devices: dict[str, dict[str, Any]],
    *,
    write_basic_summary: bool = True,
    write_standard_summary: bool = True,
) -> None:
    """Write synthetic data/<day>/ files for each device spec."""
    day_dir = root / "data" / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    for profile, enabled in (("basic", write_basic_summary), ("standard", write_standard_summary)):
        if not enabled:
            continue
        summary_rows: list[dict[str, Any]] = []
        ok_n = 0
        fail_n = 0
        skip_n = 0
        for dev_id, spec in devices.items():
            status = spec.get(f"{profile}_status", "ok")
            if status is None:
                continue
            if status == "ok":
                ok_n += 1
            elif status == "fail":
                fail_n += 1
            elif status == "skipped":
                skip_n += 1
            summary_rows.append(
                {
                    "device_id": dev_id,
                    "hostname": f"SITE-A-{dev_id.upper()}",
                    "vendor": "Huawei",
                    "management_ip": spec.get("ip", "192.0.2.10"),
                    "status": status,
                    "message": "OK" if status == "ok" else spec.get(f"{profile}_error", "SSH timeout"),
                }
            )
        _write_json(
            day_dir / f"summary_{profile}.json",
            {
                "profile": profile,
                "eligible_count": len(summary_rows),
                "succeeded_count": ok_n,
                "failed_count": fail_n,
                "skipped_count": skip_n,
                "started_at": f"{day.isoformat()} 02:30:00",
                "finished_at": f"{day.isoformat()} 02:35:00",
                "devices": summary_rows,
            },
        )

    for dev_id, spec in devices.items():
        if spec.get("no_dir"):
            continue
        dev_dir = day_dir / dev_id
        _write_json(dev_dir / "identity.json", {"hostname": f"SITE-A-{dev_id.upper()}"})
        _write_json(dev_dir / "config_backup.json", {"collected": spec.get("backup_collected", True)})

        if spec.get("basic_status", "ok") == "ok" and not spec.get("drop_resources"):
            _write_json(
                dev_dir / "resources.json",
                {
                    "cpu": {"system_cpu_usage_percent": spec.get("cpu", 20.0)},
                    "memory": {"memory_using_percent": spec.get("memory", 30.0)},
                },
            )

        if spec.get("standard_status", "ok") == "ok":
            commands = spec.get(
                "standard_commands",
                [
                    {"name": "power", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "fan", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "temperature", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "alarm_active", "ok": True, "bytes": 80, "nonblank": True},
                    {"name": "logbuffer", "ok": True, "bytes": 80, "nonblank": True},
                    {"name": "clock", "ok": True, "bytes": 80, "nonblank": True},
                ],
            )
            _write_json(
                dev_dir / "meta_standard.json",
                {"profile": "standard", "success": True, "commands": commands},
            )
            if not spec.get("drop_environment"):
                env_payload = spec.get(
                    "environment",
                    {
                        "power": {
                            "count": 1,
                            "items": [{"id": "PWR1", "state": "Fault" if spec.get("power_fault") else "Normal"}],
                        },
                        "fans": {
                            "count": 1,
                            "items": [{"id": "FAN1", "state": "Fault" if spec.get("fan_fault") else "Normal"}],
                        },
                        "temperature": {
                            "count": 1,
                            "abnormal": 1 if spec.get("temp_abnormal") else 0,
                            "max_c": 75.0 if spec.get("temp_abnormal") else 38.0,
                            "items": [],
                        },
                        "inputs": {"power": ["power"], "fans": ["fan"], "temperature": ["temperature"]},
                    },
                )
                _write_json(dev_dir / "environment.json", env_payload)
            if not spec.get("drop_alarms"):
                alarms_payload = spec.get(
                    "alarms",
                    {
                        "active_count": len(spec.get("active_sample", [])),
                        "active_sample": list(spec.get("active_sample", [])),
                        "recent_log_events": list(spec.get("recent_logs", [])),
                        "recent_log_sample": list(spec.get("recent_logs", []))[:8],
                        "inputs": {"alarms": ["alarm_active"], "logs": ["logbuffer"]},
                    },
                )
                _write_json(dev_dir / "alarms.json", alarms_payload)
            if not spec.get("drop_clock"):
                _write_json(
                    dev_dir / "clock.json",
                    {
                        "ntp_synchronized": spec.get("ntp_synchronized", True),
                        "inputs": {"ntp": ["clock"]},
                    },
                )


def _generate(root: Path, day: date) -> tuple[dict[str, Any], str, str]:
    outputs = generate_daily_report(
        day,
        root=root,
        generated_at=datetime(day.year, day.month, day.day, 4, 0, 0),
        write_markdown=True,
        settings={"thresholds": {}},
    )
    analysis = json.loads(outputs.analysis.read_text(encoding="utf-8"))
    html = outputs.html.read_text(encoding="utf-8")
    md = outputs.markdown.read_text(encoding="utf-8") if outputs.markdown else ""
    return analysis, html, md


def _keys(rows: list[dict[str, Any]]) -> list[tuple[str, str, str | None]]:
    return [(r["device_id"], r["code"], r.get("port")) for r in rows]


# ------------------------------------------------------------------ 1..5 collection completeness


def test_both_profiles_ok_and_risk_gone_marks_resolved_everywhere(tmp_path: Path) -> None:
    """Scenario 1: basic & standard ok, evaluated cleanly, risk genuinely gone -> resolved."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"fan_fault": True}})
    _generate(tmp_path, YESTERDAY)

    _plant_day(tmp_path, DAY, {"dev-01": {"fan_fault": False}})
    analysis, html, md = _generate(tmp_path, DAY)

    assert _keys(analysis["trend"]["resolved"]) == [("dev-01", "env_fan_fault", None)]
    assert analysis["trend"]["unconfirmed"] == []
    assert analysis["trend"]["counts"] == {"new": 0, "continuing": 0, "resolved": 1, "unconfirmed": 0}
    # Daily report uses 「今日消失」 rather than calling it 「已恢复」
    assert "今日消失 1" in html
    assert "未确认 0" in html
    assert "badge-trend-resolved" in html
    assert "今日消失" in md

    # Cockpit APIs and RiskReports agree
    fleet = assemble_fleet(tmp_path, DAY)
    dossier = assemble_device_dossier(tmp_path, DAY, "dev-01")
    assert dossier is not None
    assert _keys(fleet["analysis"]["trend"]["resolved"]) == [("dev-01", "env_fan_fault", None)]
    assert fleet["analysis"]["trend"]["unconfirmed"] == []
    assert _keys(dossier["analysis"]["trend"]["resolved"]) == [("dev-01", "env_fan_fault", None)]
    assert dossier["analysis"]["trend"]["unconfirmed"] == []
    assert RiskReports(tmp_path).night(DAY, "dev-01", "env_fan_fault") == ("absent", None)


@pytest.mark.parametrize(
    ("scenario", "today_spec", "write_basic", "write_standard"),
    [
        ("basic_failed", {"basic_status": "fail", "standard_status": "ok"}, True, True),
        ("standard_failed", {"basic_status": "ok", "standard_status": "fail"}, True, True),
        ("basic_not_run", {"basic_status": None, "standard_status": "ok"}, False, True),
        ("standard_not_run", {"basic_status": "ok", "standard_status": None}, True, False),
        ("basic_skipped", {"basic_status": "skipped", "standard_status": "ok"}, True, True),
        ("standard_skipped", {"basic_status": "ok", "standard_status": "skipped"}, True, True),
        ("device_not_collected", {"basic_status": None, "standard_status": None, "no_dir": True}, True, True),
    ],
)
def test_incomplete_or_failed_collection_never_resolves(
    tmp_path: Path,
    scenario: str,
    today_spec: dict[str, Any],
    write_basic: bool,
    write_standard: bool,
) -> None:
    """Scenarios 2, 3, 4: basic fail, standard fail, or any profile not run -> unconfirmed(not_collected)."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"fan_fault": True, "cpu": 95.0}})
    _generate(tmp_path, YESTERDAY)

    _plant_day(
        tmp_path,
        DAY,
        {"dev-01": today_spec},
        write_basic_summary=write_basic,
        write_standard_summary=write_standard,
    )
    analysis, html, md = _generate(tmp_path, DAY)

    assert analysis["trend"]["resolved"] == [], scenario
    unconfirmed = analysis["trend"]["unconfirmed"]
    assert {r["code"] for r in unconfirmed} == {"env_fan_fault", "cpu_critical"}, scenario
    for row in unconfirmed:
        assert row["status"] == "unconfirmed"
        assert row["status_label"] == "未确认"
        assert row["reason"] == "not_collected"
        assert row["reason_label"] == "未采集"
    assert analysis["trend"]["counts"]["resolved"] == 0
    assert analysis["trend"]["counts"]["unconfirmed"] == 2
    assert "未确认 · 未采集" in html
    assert "未确认（未采集）" in md

    fleet = assemble_fleet(tmp_path, DAY)
    assert fleet["analysis"]["trend"]["resolved"] == []
    assert len(fleet["analysis"]["trend"]["unconfirmed"]) == 2
    assert RiskReports(tmp_path).night(DAY, "dev-01", "env_fan_fault") == ("not_collected", None)
    assert RiskReports(tmp_path).night(DAY, "dev-01", "cpu_critical") == ("not_collected", None)


def test_collect_fail_resolves_only_when_both_basic_and_standard_succeed(tmp_path: Path) -> None:
    """Scenario 5: collect_fail requires both basic=ok and standard=ok to resolve."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"basic_status": "fail", "standard_status": "ok"}})
    _generate(tmp_path, YESTERDAY)

    # Day 1 attempt: basic ok, standard skipped -> collect_fail is gone from risks, but NOT resolved
    _plant_day(tmp_path, DAY, {"dev-01": {"basic_status": "ok", "standard_status": "skipped"}})
    analysis_partial, _, _ = _generate(tmp_path, DAY)
    assert analysis_partial["trend"]["resolved"] == []
    assert _keys(analysis_partial["trend"]["unconfirmed"]) == [("dev-01", "collect_fail", None)]
    assert analysis_partial["trend"]["unconfirmed"][0]["reason"] == "not_collected"

    # Re-generate with both profiles ok -> collect_fail genuinely resolved
    _plant_day(tmp_path, DAY, {"dev-01": {"basic_status": "ok", "standard_status": "ok"}})
    analysis_ok, _, _ = _generate(tmp_path, DAY)
    assert _keys(analysis_ok["trend"]["resolved"]) == [("dev-01", "collect_fail", None)]
    assert analysis_ok["trend"]["unconfirmed"] == []


# ------------------------------------------------------------------ 6..11 evaluation, ports, alarms, env missing


def test_unevaluated_section_blocks_only_dependent_risk_not_unrelated_sections(tmp_path: Path) -> None:
    """Scenario 6: fans environment_unparsed blocks env_fan_fault, while env_power_fault & cpu_critical still resolve."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(
        tmp_path,
        YESTERDAY,
        {"dev-01": {"fan_fault": True, "power_fault": True, "cpu": 95.0}},
    )
    _generate(tmp_path, YESTERDAY)

    _plant_day(
        tmp_path,
        DAY,
        {
            "dev-01": {
                "cpu": 25.0,
                "environment": {
                    "power": {"count": 1, "items": [{"id": "PWR1", "state": "Normal"}]},
                    "fans": {"count": 0, "items": [], "source": "display fan"},
                    "temperature": {"count": 1, "abnormal": 0, "max_c": 38.0, "items": []},
                    "inputs": {"power": ["power"], "fans": ["fan"], "temperature": ["temperature"]},
                },
            }
        },
    )
    analysis, html, _ = _generate(tmp_path, DAY)

    # parse_warnings should carry structured section="fans"
    env_warns = [w for w in analysis["parse_warnings"] if w["code"] == "environment_unparsed"]
    assert len(env_warns) == 1
    assert env_warns[0]["section"] == "fans"

    # Unrelated power & CPU resolved; fans is unconfirmed(not_evaluated)
    assert set(_keys(analysis["trend"]["resolved"])) == {
        ("dev-01", "env_power_fault", None),
        ("dev-01", "cpu_critical", None),
    }
    assert _keys(analysis["trend"]["unconfirmed"]) == [("dev-01", "env_fan_fault", None)]
    assert analysis["trend"]["unconfirmed"][0]["reason"] == "not_evaluated"
    assert "未确认 · 未评估" in html

    # Deductions & health rate are untouched (no risks today -> 100%)
    assert analysis["risks"] == []
    assert analysis["healthy_rate"] == 100


def test_env_power_fault_suppressed_by_alarm_power_fault_is_unconfirmed(tmp_path: Path) -> None:
    """Dedup suppression by alarm_power_fault must not turn yesterday's env_power_fault into resolved."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"power_fault": True}})
    _generate(tmp_path, YESTERDAY)

    _plant_day(tmp_path, DAY, {"dev-01": {"power_fault": True, "active_sample": [POWER_ALARM]}})
    analysis, _, _ = _generate(tmp_path, DAY)

    assert [r["code"] for r in analysis["risks"]] == ["alarm_power_fault"]
    assert analysis["trend"]["resolved"] == []
    assert _keys(analysis["trend"]["unconfirmed"]) == [("dev-01", "env_power_fault", None)]
    assert analysis["trend"]["unconfirmed"][0]["reason"] == "not_evaluated"


def test_partial_port_disappearance_gated_by_evaluation(tmp_path: Path) -> None:
    """Scenarios 7 & 8: partial port disappearance is unconfirmed when logs failed, resolved when evaluated."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"active_sample": [DOWN_P1, DOWN_P2]}})
    _generate(tmp_path, YESTERDAY)

    # Scenario 7: PORT_2 remains in active alarms, PORT_1 disappeared, but logbuffer failed today.
    _plant_day(
        tmp_path,
        DAY,
        {
            "dev-01": {
                "active_sample": [DOWN_P2],
                "standard_commands": [
                    {"name": "power", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "fan", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "temperature", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "alarm_active", "ok": True, "bytes": 80, "nonblank": True},
                    {"name": "logbuffer", "ok": False, "error": "timed out", "bytes": 0, "nonblank": False},
                    {"name": "clock", "ok": True, "bytes": 80, "nonblank": True},
                ],
            }
        },
    )
    analysis_unconf, _, _ = _generate(tmp_path, DAY)
    assert _keys(analysis_unconf["trend"]["continuing"]) == [("dev-01", "alarm_port_down", PORT_2)]
    assert analysis_unconf["trend"]["resolved"] == []
    assert _keys(analysis_unconf["trend"]["unconfirmed"]) == [("dev-01", "alarm_port_down", PORT_1)]
    assert analysis_unconf["trend"]["unconfirmed"][0]["reason"] == "not_evaluated"

    # Scenario 8: both alarms & logs succeed, PORT_1 genuinely gone while PORT_2 continues.
    _plant_day(tmp_path, DAY, {"dev-01": {"active_sample": [DOWN_P2]}})
    analysis_ok, _, _ = _generate(tmp_path, DAY)
    assert _keys(analysis_ok["trend"]["continuing"]) == [("dev-01", "alarm_port_down", PORT_2)]
    assert _keys(analysis_ok["trend"]["resolved"]) == [("dev-01", "alarm_port_down", PORT_1)]
    assert analysis_ok["trend"]["unconfirmed"] == []


def test_alarm_other_depends_only_on_alarms_not_logs(tmp_path: Path) -> None:
    """Scenario 9: alarm_other resolves when alarms is evaluated even if logs failed; blocks if alarms failed."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"active_sample": [OTHER_ALARM]}})
    _generate(tmp_path, YESTERDAY)

    # Logs failed, alarms succeeded and cleared -> alarm_other resolves!
    _plant_day(
        tmp_path,
        DAY,
        {
            "dev-01": {
                "active_sample": [],
                "standard_commands": [
                    {"name": "power", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "fan", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "temperature", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "alarm_active", "ok": True, "bytes": 80, "nonblank": True},
                    {"name": "logbuffer", "ok": False, "error": "timed out", "bytes": 0, "nonblank": False},
                    {"name": "clock", "ok": True, "bytes": 80, "nonblank": True},
                ],
            }
        },
    )
    analysis_ok, _, _ = _generate(tmp_path, DAY)
    assert _keys(analysis_ok["trend"]["resolved"]) == [("dev-01", "alarm_other", None)]
    assert analysis_ok["trend"]["unconfirmed"] == []
    assert RiskReports(tmp_path).night(DAY, "dev-01", "alarm_other") == ("absent", None)

    # Hold on alarm_other also ends cleanly
    hold_path = tmp_path / HOLDS_REL
    hold_path.parent.mkdir(parents=True, exist_ok=True)
    hold_path.write_text(
        yaml.safe_dump(
            {
                "holds": [
                    {
                        "device_id": "dev-01",
                        "code": "alarm_other",
                        "reason": "接受风险",
                        "since": YESTERDAY.isoformat(),
                        "until": "2027-01-15",
                        "by": "admin",
                    }
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    assert assemble_holds(tmp_path, DAY)["items"][0]["state"] == "ended"

    # Now fail alarm_active while logs succeed -> alarm_other MUST be unconfirmed
    _plant_day(
        tmp_path,
        DAY,
        {
            "dev-01": {
                "active_sample": [],
                "standard_commands": [
                    {"name": "power", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "fan", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "temperature", "ok": True, "bytes": 120, "nonblank": True},
                    {"name": "alarm_active", "ok": False, "error": "timed out", "bytes": 0, "nonblank": False},
                    {"name": "logbuffer", "ok": True, "bytes": 80, "nonblank": True},
                    {"name": "clock", "ok": True, "bytes": 80, "nonblank": True},
                ],
            }
        },
    )
    analysis_blocked, _, _ = _generate(tmp_path, DAY)
    assert analysis_blocked["trend"]["resolved"] == []
    assert _keys(analysis_blocked["trend"]["unconfirmed"]) == [("dev-01", "alarm_other", None)]
    assert analysis_blocked["trend"]["unconfirmed"][0]["reason"] == "not_evaluated"
    assert RiskReports(tmp_path).night(DAY, "dev-01", "alarm_other") == ("not_evaluated", None)


def test_other_alarm_codes_keep_dual_source_rule_with_prior_unread_exemption(tmp_path: Path) -> None:
    """Scenario 10: non-other alarm_* needs alarms+logs, exempting a source already unread yesterday."""
    _write_inventory(tmp_path, "dev-01")
    alarms_failed_cmds = [
        {"name": "power", "ok": True, "bytes": 120, "nonblank": True},
        {"name": "fan", "ok": True, "bytes": 120, "nonblank": True},
        {"name": "temperature", "ok": True, "bytes": 120, "nonblank": True},
        {"name": "alarm_active", "ok": False, "error": "unsupported", "bytes": 0, "nonblank": False},
        {"name": "logbuffer", "ok": True, "bytes": 80, "nonblank": True},
        {"name": "clock", "ok": True, "bytes": 80, "nonblank": True},
    ]

    # Case A: yesterday alarms was already unread (risk came from logs); today alarms still unread, logs clean -> resolved
    _plant_day(
        tmp_path,
        YESTERDAY,
        {"dev-01": {"recent_logs": [OPTICAL_LOG], "standard_commands": alarms_failed_cmds}},
    )
    _generate(tmp_path, YESTERDAY)
    _plant_day(
        tmp_path,
        DAY,
        {"dev-01": {"recent_logs": [], "standard_commands": alarms_failed_cmds}},
    )
    analysis_exempt, _, _ = _generate(tmp_path, DAY)
    assert _keys(analysis_exempt["trend"]["resolved"]) == [
        ("dev-01", "alarm_optical_rx_low", "XGigabitEthernet0/0/3")
    ]
    assert analysis_exempt["trend"]["unconfirmed"] == []

    # Case B: yesterday both sources were readable; today alarms failed -> unconfirmed
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"recent_logs": [OPTICAL_LOG]}})
    _generate(tmp_path, YESTERDAY)
    _plant_day(
        tmp_path,
        DAY,
        {"dev-01": {"recent_logs": [], "standard_commands": alarms_failed_cmds}},
    )
    analysis_blocked, _, _ = _generate(tmp_path, DAY)
    assert analysis_blocked["trend"]["resolved"] == []
    assert _keys(analysis_blocked["trend"]["unconfirmed"]) == [
        ("dev-01", "alarm_optical_rx_low", "XGigabitEthernet0/0/3")
    ]
    assert analysis_blocked["trend"]["unconfirmed"][0]["reason"] == "not_evaluated"


def test_missing_environment_json_does_not_expand_parse_warnings_scope(tmp_path: Path) -> None:
    """Scenario 11: missing environment.json must not emit a new missing_file parse_warning."""
    _write_inventory(tmp_path, "dev-01")
    _plant_day(tmp_path, DAY, {"dev-01": {"drop_environment": True}})
    analysis = analyze_day(load_day(DAY, root=tmp_path))
    assert analysis["parse_warnings"] == []
    assert analysis["counts"]["parse_warning_devices"] == 0


# ------------------------------------------------------------------ 12..13 legacy compat & AI / QA


def test_legacy_report_compatibility_normalizes_at_read_boundary_without_modifying_disk(
    tmp_path: Path,
) -> None:
    """Scenario 12: legacy analysis.json without trend.unconfirmed is normalized on read, disk untouched."""
    _write_inventory(tmp_path, "dev-01", "dev-02", "dev-03", "dev-04")
    legacy_analysis = {
        "date": DAY.isoformat(),
        "generated_at": f"{DAY.isoformat()} 04:00:00",
        "inventory_total": 4,
        "inspected_count": 3,
        "profiles": {"basic": {"present": True}, "standard": {"present": True}},
        "healthy_devices": 2,
        "healthy_rate": 67,
        "risk_level": "HIGH",
        "counts": {
            "fail_devices": 1,
            "alarm_devices": 1,
            "resource_high": 0,
            "ntp_unsync": 0,
            "backup_missing": 0,
            "backup_changed": 0,
            "inspected": 3,
            "ok_devices": 1,
            "parse_warning_devices": 1,
            "risk_devices": 1,
        },
        "inspected": [
            {
                "device_id": "dev-01",
                "hostname": "SITE-A-DEV-01",
                "basic_status": "ok",
                "standard_status": "ok",
                "cpu_percent": 15.0,
                "memory_percent": 30.0,
                "ntp_synchronized": True,
                "outcome": "ok",
            },
            {
                "device_id": "dev-02",
                "hostname": "SITE-A-DEV-02",
                "basic_status": "ok",
                "standard_status": "fail",
                "cpu_percent": 15.0,
                "memory_percent": 30.0,
                "outcome": "risk",
            },
            {
                "device_id": "dev-03",
                "hostname": "SITE-A-DEV-03",
                "basic_status": "ok",
                "standard_status": "ok",
                "cpu_percent": 15.0,
                "memory_percent": 30.0,
                "ntp_synchronized": True,
                "outcome": "parse_warning",
            },
            # Legacy inspected row missing standard_status altogether: must NOT be inferred as resolved
            {
                "device_id": "dev-04",
                "hostname": "SITE-A-DEV-04",
                "outcome": "ok",
            },
        ],
        "risks": [
            {
                "device_id": "dev-02",
                "hostname": "SITE-A-DEV-02",
                "severity": "P1",
                "code": "collect_fail",
                "problem": "采集失败（standard：SSH timeout）",
            },
            # dev-03 still has PORT_2 active while PORT_1 disappeared and logs failed
            {
                "device_id": "dev-03",
                "hostname": "SITE-A-DEV-03",
                "severity": "P2",
                "code": "alarm_port_down",
                "problem": f"端口近期 Down，{PORT_2}",
                "port": PORT_2,
                "ports": [PORT_2],
            },
        ],
        "parse_warnings": [
            # Legacy warning without ``section`` key (must still match via Chinese label prefix)
            {
                "device_id": "dev-03",
                "code": "environment_unparsed",
                "file": "environment.json",
                "message": "风扇命令有输出（display fan）但未解析出任何条目，风扇状态未评估，不得当作正常。",
            },
            {
                "device_id": "dev-03",
                "code": "log_timestamps_unparsed",
                "file": "alarms.json",
                "message": "日志行非空但时间戳全部解析失败，近 24h 样本已清零；与当日无日志不同。",
            },
        ],
        "trend": {
            "available": True,
            "previous_date": YESTERDAY.isoformat(),
            "new": [],
            "continuing": [],
            # Legacy format: no ``unconfirmed`` key, all disappearances stuffed into ``resolved``
            "resolved": [
                {
                    "device_id": "dev-01",
                    "hostname": "SITE-A-DEV-01",
                    "severity": "P1",
                    "code": "env_fan_fault",
                    "problem": "风扇故障（环境表）：FAN1",
                    "status": "resolved",
                    "status_label": "今日消失",
                },
                {
                    "device_id": "dev-02",
                    "hostname": "SITE-A-DEV-02",
                    "severity": "P1",
                    "code": "env_fan_fault",
                    "problem": "风扇故障（环境表）：FAN1",
                    "status": "resolved",
                    "status_label": "今日消失",
                },
                {
                    "device_id": "dev-03",
                    "hostname": "SITE-A-DEV-03",
                    "severity": "P1",
                    "code": "env_fan_fault",
                    "problem": "风扇故障（环境表）：FAN1",
                    "status": "resolved",
                    "status_label": "今日消失",
                },
                {
                    "device_id": "dev-03",
                    "hostname": "SITE-A-DEV-03",
                    "severity": "P2",
                    "code": "alarm_port_down",
                    "port": PORT_1,
                    "problem": f"端口近期 Down，{PORT_1}",
                    "status": "resolved",
                    "status_label": "今日消失",
                },
                {
                    "device_id": "dev-04",
                    "hostname": "SITE-A-DEV-04",
                    "severity": "P2",
                    "code": "cpu_critical",
                    "problem": "CPU 使用率 95%",
                    "status": "resolved",
                    "status_label": "今日消失",
                },
            ],
            "counts": {"new": 0, "continuing": 0, "resolved": 5},
            "resources": [],
        },
    }
    report_path = tmp_path / "reports" / DAY.isoformat() / "analysis.json"
    _write_json(report_path, legacy_analysis)
    raw_before = report_path.read_text(encoding="utf-8")

    # Renderer still handles legacy analysis dict without crashing
    assert "今日消失 5" in render_html(legacy_analysis)
    assert "今日消失 5" in render_markdown(legacy_analysis)

    # /api/fleet normalizes legacy resolved -> 1 confirmed resolved + 4 unconfirmed
    fleet = assemble_fleet(tmp_path, DAY)
    trend = fleet["analysis"]["trend"]
    assert _keys(trend["resolved"]) == [("dev-01", "env_fan_fault", None)]
    assert {(r["device_id"], r["code"], r.get("port"), r["reason"]) for r in trend["unconfirmed"]} == {
        ("dev-02", "env_fan_fault", None, "not_collected"),
        ("dev-03", "env_fan_fault", None, "not_evaluated"),
        ("dev-03", "alarm_port_down", PORT_1, "not_evaluated"),
        ("dev-04", "cpu_critical", None, "not_collected"),
    }
    assert trend["counts"]["resolved"] == 1
    assert trend["counts"]["unconfirmed"] == 4

    # /api/device/<id> agrees with /api/fleet
    dossier3 = assemble_device_dossier(tmp_path, DAY, "dev-03")
    assert dossier3 is not None
    assert dossier3["analysis"]["trend"]["resolved"] == []
    assert len(dossier3["analysis"]["trend"]["unconfirmed"]) == 2

    # /api/timeline corrects trend_counts on legacy days
    timeline = assemble_timeline(tmp_path, DAY, 1)
    assert timeline["series"][-1]["trend_counts"]["resolved"] == 1
    assert timeline["series"][-1]["trend_counts"]["unconfirmed"] == 4

    # AI briefing normalizes legacy report so unconfirmed is not reported as resolved
    [(_key, briefing_payload)] = build_briefing(tmp_path, DAY.isoformat(), [])
    assert briefing_payload["trend"]["resolved"] == 1
    assert briefing_payload["trend"]["unconfirmed"] == 4

    # Disk file was never modified
    assert report_path.read_text(encoding="utf-8") == raw_before


def test_ai_briefing_and_qa_recognize_unconfirmed_without_reporting_recovery(tmp_path: Path) -> None:
    """Scenario 13: AI briefing & Q&A surface unconfirmed and never miscount it as resolved."""
    inventory = _write_inventory(tmp_path, "dev-01", "dev-02")
    _plant_day(tmp_path, YESTERDAY, {"dev-01": {"fan_fault": True}, "dev-02": {"power_fault": True}})
    _generate(tmp_path, YESTERDAY)

    # dev-01 genuinely recovered; dev-02 standard failed -> unconfirmed
    _plant_day(
        tmp_path,
        DAY,
        {
            "dev-01": {"fan_fault": False},
            "dev-02": {"basic_status": "ok", "standard_status": "fail"},
        },
    )
    _generate(tmp_path, DAY)

    # Briefing input receives exact counts: resolved=1, unconfirmed=1
    [(_key, briefing_payload)] = build_briefing(tmp_path, DAY.isoformat(), inventory)
    assert briefing_payload["trend"]["resolved"] == 1
    assert briefing_payload["trend"]["unconfirmed"] == 1

    # Q&A fleet summary & fleet trend both distinguish 今日消失 vs 未确认
    fleet_facts = qa_lookup("全网今天趋势和变化怎么样", root=tmp_path, inventory=inventory, today=DAY)
    combined = "\n".join(m.text for m in fleet_facts.materials)
    assert "今日消失 1 条" in combined
    assert "未确认 1 条" in combined
    assert "不得当作已恢复" in combined
    assert "未确认 1" in combined

    # Q&A single-device question for dev-02 explicitly reports unconfirmed yesterday risk
    dev_facts = qa_lookup("dev-02 的电源故障恢复了吗", root=tmp_path, inventory=inventory, today=DAY)
    dev_text = "\n".join(m.text for m in dev_facts.materials)
    assert "未确认" in dev_text
    assert "不得当作已恢复" in dev_text
    assert "电源模块故障" in dev_text


def test_legacy_report_missing_basic_status_never_resolves(tmp_path: Path) -> None:
    """PR #310 review #1: legacy inspected row with standard_status='ok' but missing/None basic_status is not_collected."""
    _write_inventory(tmp_path, "dev-01", "dev-02", "dev-03", "dev-04")
    legacy_analysis = {
        "date": DAY.isoformat(),
        "generated_at": f"{DAY.isoformat()} 04:00:00",
        "inventory_total": 4,
        "inspected_count": 4,
        "profiles": {"basic": {"present": True}, "standard": {"present": True}},
        "healthy_devices": 4,
        "healthy_rate": 100,
        "risk_level": "LOW",
        "counts": {"inspected": 4, "ok_devices": 4, "parse_warning_devices": 0, "risk_devices": 0},
        "inspected": [
            # Both profiles explicitly ok -> may resolve
            {"device_id": "dev-01", "hostname": "SITE-A-DEV-01", "basic_status": "ok", "standard_status": "ok", "outcome": "ok"},
            # Missing basic_status key altogether -> must stay unconfirmed(not_collected)
            {"device_id": "dev-02", "hostname": "SITE-A-DEV-02", "standard_status": "ok", "outcome": "ok"},
            # Explicit basic_status=None -> must stay unconfirmed(not_collected)
            {"device_id": "dev-03", "hostname": "SITE-A-DEV-03", "basic_status": None, "standard_status": "ok", "outcome": "ok"},
            # Missing standard_status key -> must stay unconfirmed(not_collected)
            {"device_id": "dev-04", "hostname": "SITE-A-DEV-04", "basic_status": "ok", "outcome": "ok"},
        ],
        "risks": [],
        "parse_warnings": [],
        "trend": {
            "available": True,
            "previous_date": YESTERDAY.isoformat(),
            "new": [],
            "continuing": [],
            "resolved": [
                {
                    "device_id": dev_id,
                    "hostname": f"SITE-A-{dev_id.upper()}",
                    "severity": "P1",
                    "code": "env_fan_fault",
                    "problem": "风扇故障（环境表）：FAN1",
                    "status": "resolved",
                    "status_label": "今日消失",
                }
                for dev_id in ("dev-01", "dev-02", "dev-03", "dev-04")
            ],
            "counts": {"new": 0, "continuing": 0, "resolved": 4},
            "resources": [],
        },
    }
    report_path = tmp_path / "reports" / DAY.isoformat() / "analysis.json"
    _write_json(report_path, legacy_analysis)
    raw_before = report_path.read_text(encoding="utf-8")

    reports = RiskReports(tmp_path)
    assert reports.night(DAY, "dev-01", "env_fan_fault") == ("absent", None)
    for dev_id in ("dev-02", "dev-03", "dev-04"):
        assert reports.night(DAY, dev_id, "env_fan_fault") == ("not_collected", None)

    fleet = assemble_fleet(tmp_path, DAY)
    trend = fleet["analysis"]["trend"]
    assert _keys(trend["resolved"]) == [("dev-01", "env_fan_fault", None)]
    assert {(r["device_id"], r["reason"]) for r in trend["unconfirmed"]} == {
        ("dev-02", "not_collected"),
        ("dev-03", "not_collected"),
        ("dev-04", "not_collected"),
    }
    assert trend["counts"]["resolved"] == 1
    assert trend["counts"]["unconfirmed"] == 3

    dossier2 = assemble_device_dossier(tmp_path, DAY, "dev-02")
    assert dossier2 is not None
    assert dossier2["analysis"]["trend"]["resolved"] == []
    assert _keys(dossier2["analysis"]["trend"]["unconfirmed"]) == [("dev-02", "env_fan_fault", None)]
    assert dossier2["analysis"]["trend"]["unconfirmed"][0]["reason"] == "not_collected"

    timeline = assemble_timeline(tmp_path, DAY, 1)
    assert timeline["series"][-1]["trend_counts"]["resolved"] == 1
    assert timeline["series"][-1]["trend_counts"]["unconfirmed"] == 3

    [(_key, briefing_payload)] = build_briefing(tmp_path, DAY.isoformat(), [])
    assert briefing_payload["trend"]["resolved"] == 1
    assert briefing_payload["trend"]["unconfirmed"] == 3
    assert report_path.read_text(encoding="utf-8") == raw_before


def test_ai_briefing_output_contract_presents_unconfirmed_and_isolates_holds(tmp_path: Path) -> None:
    """PR #310 review #2: final user-visible AI briefing presents unconfirmed count & non-recovery without leaking holds."""
    # Prompt & schema contract
    assert briefing.PROMPT_VERSION == "briefing-v4"
    assert set(briefing.ANSWER_SCHEMA["properties"]) == {"summary", "focus", "commands"}
    assert "未确认" in briefing.SYSTEM_PROMPT
    assert "不代表已恢复" in briefing.SYSTEM_PROMPT
    assert "不要将未确认的历史风险当成当前活跃风险" in briefing.SYSTEM_PROMPT

    inventory = _write_inventory(tmp_path, "dev-01", "dev-02", "dev-03", "dev-04")
    names = {row["id"]: row["hostname"] for row in inventory}
    token = tmp_path / "host.token"
    token.write_text("sk-test\n", encoding="utf-8")
    settings = parse_assist(
        {
            "enabled": True,
            "current": "local",
            "hosts": {
                "local": {
                    "base_url": "http://192.0.2.200:1234/v1",
                    "model": "local-test",
                    "token_file": str(token),
                    "levels": ["summary"],
                    "real_names": True,
                    "personal": True,
                }
            },
        },
        program_root=tmp_path,
    )

    # Yesterday: dev-01 fan fault (active today too), dev-02 power fault (standard fails today -> unconfirmed),
    # dev-03 temp abnormal (standard fails today -> unconfirmed), dev-04 fan fault (will be held in phase 2).
    _plant_day(
        tmp_path,
        YESTERDAY,
        {
            "dev-01": {"fan_fault": True},
            "dev-02": {"power_fault": True},
            "dev-03": {"temp_abnormal": True},
            "dev-04": {"fan_fault": True},
        },
    )
    _generate(tmp_path, YESTERDAY)
    _plant_day(
        tmp_path,
        DAY,
        {
            "dev-01": {"fan_fault": True},
            "dev-02": {"basic_status": "ok", "standard_status": "fail"},
            "dev-03": {"basic_status": "ok", "standard_status": "fail"},
            "dev-04": {"fan_fault": True},
        },
    )
    _generate(tmp_path, DAY)

    def _make_transport(summary_text: str):
        sent: list[dict[str, Any]] = []

        def transport(
            method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
        ) -> tuple[int, bytes]:
            if url.endswith("/models"):
                return 200, b'{"data": []}'
            assert body is not None
            payload = json.loads(body.decode("utf-8"))
            sent.append(json.loads(payload["messages"][1]["content"]))
            answer = {
                "summary": summary_text,
                "focus": [{"device_id": "dev-01", "note": "散热冗余下降，先安排备件核查。"}],
                "commands": [{"device_id": "dev-01", "command": "display fan"}],
            }
            env = {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)},
                    }
                ]
            }
            return 200, json.dumps(env, ensure_ascii=False).encode("utf-8")

        return transport, sent

    only_briefing = {"briefing": REGISTRY["briefing"]}

    # Case 1: Model omits the unconfirmed sentence -> final kept briefing still guarantees unconfirmed count & non-recovery.
    transport_omit, sent_omit = _make_transport("先处理接入交换机散热问题。")
    report = run_once(
        tmp_path,
        settings,
        inventory,
        only_briefing,
        now=datetime(2026, 12, 20, 13, 0),
        lock_busy=lambda: False,
        transport=transport_omit,
    )
    assert report.done == 1, report.line()
    assert sent_omit[0]["trend"]["unconfirmed"] == 2
    assert sent_omit[0]["trend"]["resolved"] == 0
    view = assemble_assist(tmp_path, DAY.isoformat(), names)["briefing"]
    assert view["state"] == "done"
    assert view["prompt_version"] == "briefing-v4"
    assert "另有 2 项昨日风险未确认，不代表已恢复。" in view["summary"]
    assert [row["device_id"] for row in view["focus"]] == ["dev-01"]

    # Case 2: Model explicitly includes unconfirmed count & non-recovery -> kept as-is without duplication.
    shutil.rmtree(tmp_path / "assist", ignore_errors=True)
    shutil.rmtree(tmp_path / "reports" / DAY.isoformat() / "assist", ignore_errors=True)
    explicit_summary = "先处理接入交换机散热问题。另有 2 项昨日风险未确认，不代表已恢复。"
    transport_explicit, _ = _make_transport(explicit_summary)
    report2 = run_once(
        tmp_path,
        settings,
        inventory,
        only_briefing,
        now=datetime(2026, 12, 20, 13, 5),
        lock_busy=lambda: False,
        transport=transport_explicit,
    )
    assert report2.done == 1, report2.line()
    view2 = assemble_assist(tmp_path, DAY.isoformat(), names)["briefing"]
    assert view2["summary"] == explicit_summary

    # Case 3: Active hold on dev-04 (and also an active hold on dev-03/temperature_abnormal which is unconfirmed today):
    # held items remain completely isolated (no trend, no dev-04, and held dev-03 excluded from unconfirmed count -> only 1 visible).
    hold_path = tmp_path / HOLDS_REL
    hold_path.parent.mkdir(parents=True, exist_ok=True)
    hold_path.write_text(
        yaml.safe_dump(
            {
                "holds": [
                    {
                        "device_id": "dev-04",
                        "code": "env_fan_fault",
                        "reason": "等备件",
                        "note": "机柜#9保密备注",
                        "since": YESTERDAY.isoformat(),
                        "until": "2027-01-15",
                        "by": "admin",
                    },
                    {
                        "device_id": "dev-03",
                        "code": "temperature_abnormal",
                        "reason": "等备件",
                        "note": "空调待修",
                        "since": YESTERDAY.isoformat(),
                        "until": "2027-01-15",
                        "by": "admin",
                    },
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    shutil.rmtree(tmp_path / "assist", ignore_errors=True)
    shutil.rmtree(tmp_path / "reports" / DAY.isoformat() / "assist", ignore_errors=True)
    transport_held, sent_held = _make_transport("先处理接入交换机散热问题。")
    report3 = run_once(
        tmp_path,
        settings,
        inventory,
        only_briefing,
        now=datetime(2026, 12, 20, 13, 10),
        lock_busy=lambda: False,
        transport=transport_held,
    )
    assert report3.done == 1, report3.line()
    sent_blob = json.dumps(sent_held[0], ensure_ascii=False)
    assert "dev-04" not in sent_blob
    assert "机柜#9保密备注" not in sent_blob
    assert "空调待修" not in sent_blob
    assert "trend" not in sent_held[0]
    assert sent_held[0]["on_hold"] == 1
    assert sent_held[0]["unconfirmed_risks"] == 1  # only dev-02/env_power_fault; held dev-03 excluded
    view3 = assemble_assist(tmp_path, DAY.isoformat(), names)["briefing"]
    assert "另有 1 项昨日风险未确认，不代表已恢复。" in view3["summary"]
    assert "dev-04" not in view3["summary"]

