"""Comprehensive tests for LAN-282: 7-dimension quality assessment & SQLite v3->v4."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.cli import main as rebuild_cli_main  # noqa: E402
from aion.cockpit.index import (  # noqa: E402
    SCHEMA_VERSION,
    rebuild_index,
)
from aion.cockpit.queries import get_schema_version, load_day, load_devices, open_index_readonly  # noqa: E402
from aion.cockpit.read_model import assemble_day  # noqa: E402
from aion.collect import _enrich_identity_payload  # noqa: E402
from aion.demo.sanitize import build_demo_dataset  # noqa: E402
from aion.parsers.diagnostics import (  # noqa: E402
    CONTROLLED_UNKNOWN_TOKENS,
    DIAG_STATUS_NOT_EVALUATED,
    DIAG_STATUS_OK,
    DIAG_STATUS_PARSE_FAILED,
    DIAG_STATUS_PARSE_PARTIAL,
    build_diagnostics_document,
    build_section_diag,
    reconcile_section_diagnostics,
)
from aion.paths import (  # noqa: E402
    cockpit_index_file,
    command_to_filename,
    daily_analysis_file,
    daily_quality_file,
    data_device_dir,
    meta_profile_file,
    parse_diagnostics_file,
    raw_device_dir,
    summary_profile_file,
)
from aion.profiles.basic import get_basic_commands  # noqa: E402
from aion.profiles.standard import get_standard_commands  # noqa: E402
from aion.quality import (  # noqa: E402
    CONTROLLED_QUALITY_REASONS,
    CONTROLLED_QUALITY_STATUSES,
    QUALITY_SCHEMA_VERSION,
    evaluate_day,
    is_valid_quality,
    load_day_quality,
)
from aion.report.cli import generate_daily_report  # noqa: E402
from aion.storage import write_json, write_raw  # noqa: E402
from aion.vendors import get_plugin  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXAMPLE_INVENTORY = Path(__file__).resolve().parent.parent / "docs" / "device-inventory.example.json"

_V3_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS day_index (
  day TEXT PRIMARY KEY,
  data_present INTEGER NOT NULL DEFAULT 0,
  reports_present INTEGER NOT NULL DEFAULT 0,
  basic_eligible INTEGER,
  basic_attempted INTEGER,
  basic_succeeded INTEGER,
  basic_failed INTEGER,
  standard_eligible INTEGER,
  standard_attempted INTEGER,
  standard_succeeded INTEGER,
  standard_failed INTEGER,
  has_analysis_json INTEGER NOT NULL DEFAULT 0,
  has_daily_inspection_html INTEGER NOT NULL DEFAULT 0,
  has_registration_xlsx INTEGER NOT NULL DEFAULT 0,
  rebuilt_at TEXT NOT NULL,
  inspected_count INTEGER,
  high_risk_count INTEGER,
  info_risk_count INTEGER,
  risk_total INTEGER,
  healthy_count INTEGER,
  health_eligible_count INTEGER,
  healthy_rate REAL,
  unhealthy_count INTEGER,
  parse_warning_count INTEGER,
  parse_warnings_json TEXT
);
CREATE TABLE IF NOT EXISTS device_index (
  day TEXT NOT NULL,
  device_id TEXT NOT NULL,
  basic_status TEXT,
  standard_status TEXT,
  risk_level TEXT,
  inspected TEXT,
  risks TEXT,
  parse_warnings TEXT,
  parse_warning_count INTEGER,
  PRIMARY KEY (day, device_id)
);
CREATE INDEX IF NOT EXISTS idx_device_index_device ON device_index (device_id, day);
INSERT INTO schema_meta (key, value) VALUES ('version', '3');
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _populate_fixture_device(
    root: Path,
    day: date,
    *,
    device: dict[str, Any],
    basic_dir: str,
    basic_map: dict[str, str],
    std_dir: str | None = None,
    std_map: dict[str, str] | None = None,
    write_raw_files: bool = True,
) -> None:
    dev_id = str(device["id"])
    vendor = str(device["vendor"])
    model = device.get("model")
    dtype = device.get("device_type")
    plugin = get_plugin(vendor)
    assert plugin is not None

    profiles_cfg: list[tuple[str, str, dict[str, str]]] = [("basic", basic_dir, basic_map)]
    if std_dir and std_map:
        profiles_cfg.append(("standard", std_dir, std_map))

    rdir = raw_device_dir(dev_id, day, root)
    ddir = data_device_dir(dev_id, day, root)
    for profile, fdir, fmap in profiles_cfg:
        cmds = (
            get_basic_commands(vendor, device_type=dtype)
            if profile == "basic"
            else get_standard_commands(vendor, device_type=dtype, model=model)
        )
        raw_outputs: dict[str, str] = {}
        cmd_meta: list[dict[str, Any]] = []
        for cmd in cmds:
            fname = fmap.get(cmd.name)
            if not fname:
                continue
            fpath = FIXTURES / fdir / fname
            if not fpath.is_file():
                continue
            txt = fpath.read_text(encoding="utf-8")
            raw_outputs[cmd.name] = txt
            if write_raw_files:
                write_raw(rdir / command_to_filename(cmd.command), txt)
            cmd_meta.append(
                {
                    "name": cmd.name,
                    "command": cmd.command,
                    "ok": True,
                    "required": cmd.required,
                    "bytes": len(txt.encode("utf-8")),
                    "nonblank": bool(txt.strip()),
                    "truncated": False,
                    "section": cmd.section,
                    "sections": [cmd.section] if cmd.section else [],
                }
            )
        diags = []
        parsed = plugin.parse(
            profile,
            raw_outputs,
            model=model,
            commands=cmds,
            diagnostics=diags,
        )
        id_sources: dict[str, str] | None = None
        for key, val in parsed.items():
            if key == "identity":
                val = _enrich_identity_payload(val, device)
                raw_sources = val.get("field_sources")
                if isinstance(raw_sources, dict):
                    id_sources = {str(k): str(v) for k, v in raw_sources.items()}
            write_json(ddir / f"{key}.json", val)
        write_json(
            meta_profile_file(dev_id, profile, day, root),
            {
                "device_id": dev_id,
                "vendor": vendor,
                "model": model,
                "profile": profile,
                "success": True,
                "commands": cmd_meta,
            },
        )
        reconciled = reconcile_section_diagnostics(
            diags, cmd_meta, identity_field_sources=id_sources
        )
        write_json(
            parse_diagnostics_file(dev_id, profile, day, root),
            build_diagnostics_document(
                device_id=dev_id,
                vendor=vendor,
                profile=profile,
                collection_date=day.isoformat(),
                sections=reconciled,
            ),
        )


def _rec(quality: dict[str, Any], device_id: str, profile: str) -> dict[str, Any]:
    for row in quality["devices"]:
        if row["device_id"] == device_id and row["profile"] == profile:
            return row
    raise AssertionError(f"missing quality record for ({device_id}, {profile})")


def _create_v3_db(
    path: Path,
    days: list[tuple[str, list[tuple[str, str | None, str | None, str | None]]]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(_V3_SCHEMA_SQL)
        for day_iso, dev_rows in days:
            conn.execute(
                """
                INSERT INTO day_index (
                  day, data_present, reports_present,
                  basic_eligible, basic_attempted, basic_succeeded, basic_failed,
                  standard_eligible, standard_attempted, standard_succeeded, standard_failed,
                  has_analysis_json, has_daily_inspection_html, has_registration_xlsx,
                  rebuilt_at, inspected_count, high_risk_count, info_risk_count, risk_total
                ) VALUES (?, 1, 1, ?, ?, ?, 0, ?, ?, ?, 0, 1, 1, 0, '2026-12-20 06:00:00', ?, 0, 0, 0)
                """,
                (
                    day_iso,
                    len(dev_rows),
                    len(dev_rows),
                    len(dev_rows),
                    len(dev_rows),
                    len(dev_rows),
                    len(dev_rows),
                    len(dev_rows),
                ),
            )
            for dev_id, b_st, s_st, risk_lvl in dev_rows:
                conn.execute(
                    """
                    INSERT INTO device_index (
                      day, device_id, basic_status, standard_status, risk_level
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (day_iso, dev_id, b_st, s_st, risk_lvl),
                )
        conn.commit()
    finally:
        conn.close()


class TestQualityEvaluatorFixturesAndPooling(unittest.TestCase):
    def test_real_vendor_fixtures_basic_and_standard_strictly_separated(self) -> None:
        day = date(2026, 12, 20)
        devices = [
            {
                "id": "hw-01",
                "hostname": "SITE-CORE-01",
                "management_ip": "192.0.2.11",
                "vendor": "Huawei",
                "model": "S12700E-4",
                "device_type": "switch",
                "enabled": True,
            },
            {
                "id": "h3c-01",
                "hostname": "SITE-AGG-01",
                "management_ip": "192.0.2.12",
                "vendor": "H3C",
                "model": "S10506",
                "device_type": "switch",
                "enabled": True,
            },
            {
                "id": "dp-sw-01",
                "hostname": "SITE-ACC-01",
                "management_ip": "192.0.2.13",
                "vendor": "DPtech",
                "model": "LSW6600",
                "device_type": "switch",
                "enabled": True,
            },
            {
                "id": "dp-lb-01",
                "hostname": "SITE-LB-01",
                "management_ip": "192.0.2.14",
                "vendor": "DPtech",
                "model": "ADX3000",
                "device_type": "loadbalancer",
                "enabled": True,
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "config" / "device-inventory.json", devices)
            _populate_fixture_device(
                root,
                day,
                device=devices[0],
                basic_dir="huawei_s12700e",
                basic_map={
                    "version": "display_version.txt",
                    "esn": "display_esn.txt",
                    "cpu": "display_cpu-usage.txt",
                    "memory": "display_memory-usage.txt",
                    "interface_brief": "display_interface_brief.txt",
                },
                std_dir="huawei_s12700e_standard",
                std_map={
                    "stack": "stack.txt",
                    "power": "power.txt",
                    "fan": "fan.txt",
                    "environment": "environment.txt",
                    "device": "device.txt",
                    "health": "health.txt",
                    "alarm_active": "alarm_active.txt",
                    "trapbuffer": "trapbuffer.txt",
                    "logbuffer": "logbuffer.txt",
                    "clock": "clock.txt",
                    "ntp": "ntp.txt",
                },
            )
            _populate_fixture_device(
                root,
                day,
                device=devices[1],
                basic_dir="h3c_s10506",
                basic_map={
                    "version": "display_version.txt",
                    "manuinfo": "display_device_manuinfo.txt",
                    "cpu": "display_cpu-usage.txt",
                    "memory": "display_memory.txt",
                    "interface_brief": "display_interface_brief.txt",
                },
                std_dir="h3c_s10506_standard",
                std_map={
                    "irf": "irf.txt",
                    "power": "power.txt",
                    "fan": "fan.txt",
                    "environment": "environment.txt",
                    "device": "device.txt",
                    "alarm": "alarm.txt",
                    "logbuffer": "logbuffer.txt",
                    "clock": "clock.txt",
                    "ntp": "ntp.txt",
                },
            )
            _populate_fixture_device(
                root,
                day,
                device=devices[2],
                basic_dir="dptech_lsw6600",
                basic_map={
                    "version": "show_version.txt",
                    "manuinfo": "show_device_manuinfo.txt",
                    "cpu": "show_cpu-usage.txt",
                    "memory": "show_memory.txt",
                    "interface_brief": "show_ip_interface_brief.txt",
                    "interface_status": "show_interface_status.txt",
                },
                std_dir="dptech_lsw6600_standard",
                std_map={
                    "stack": "stack.txt",
                    "power": "power.txt",
                    "fan": "fan.txt",
                    "environment": "environment.txt",
                    "device": "device.txt",
                    "log": "log.txt",
                    "clock": "clock.txt",
                    "ntp": "ntp.txt",
                },
            )
            _populate_fixture_device(
                root,
                day,
                device=devices[3],
                basic_dir="dptech_adx3000",
                basic_map={
                    "version": "show_version.txt",
                    "manuinfo": "show_device_manuinfo.txt",
                    "cpu": "show_cpu-usage.txt",
                    "memory": "show_memory.txt",
                    "interface_brief": "show_ip_interface_brief.txt",
                },
                std_dir="dptech_adx3000_standard",
                std_map={
                    "ha": "ha.txt",
                    "ha_config": "ha_config.txt",
                    "power": "power.txt",
                    "fan": "fan.txt",
                    "environment": "environment.txt",
                    "device": "device.txt",
                    "log": "log.txt",
                    "clock": "clock.txt",
                    "ntp": "ntp.txt",
                },
            )
            for prof in ("basic", "standard"):
                write_json(
                    summary_profile_file(prof, day, root),
                    {
                        "profile": prof,
                        "devices": [{"device_id": d["id"], "status": "ok"} for d in devices],
                    },
                )

            q = evaluate_day(day, root=root, generated_at=datetime(2026, 12, 20, 6, 30, 0))
            self.assertTrue(is_valid_quality(q))
            self.assertEqual(q["schema_version"], QUALITY_SCHEMA_VERSION)
            self.assertEqual(len(q["devices"]), 8)  # 4 devices x 2 profiles
            self.assertEqual(set(q["profiles"].keys()), {"basic", "standard"})

            # Huawei basic: full field coverage (hostname tracked in inventory_fallback_fields)
            hw_b = _rec(q, "hw-01", "basic")["dimensions"]
            self.assertEqual(hw_b["collection_success"]["rate"], 1.0)
            self.assertEqual(hw_b["command_success"]["rate"], 1.0)
            self.assertEqual(hw_b["output_completeness"]["rate"], 1.0)
            self.assertEqual(hw_b["parse_success"]["rate"], 1.0)
            self.assertEqual(hw_b["field_coverage"]["numerator"], 11)
            self.assertEqual(hw_b["field_coverage"]["denominator"], 11)
            self.assertIn("identity.hostname", hw_b["field_coverage"]["inventory_fallback_fields"])
            self.assertEqual(hw_b["unknown_content"]["rate"], 0.0)
            self.assertEqual(hw_b["capability_coverage"]["rate"], 1.0)

            # DPtech standard: alarms excluded via no_alarm_command_for_vendor (never parse_failed)
            dp_s = _rec(q, "dp-sw-01", "standard")["dimensions"]
            self.assertEqual(dp_s["parse_success"]["parse_failed_count"], 0)
            self.assertEqual(
                dp_s["parse_success"]["excluded_reasons"].get("no_alarm_command_for_vendor"), 1
            )
            self.assertEqual(
                dp_s["capability_coverage"]["excluded_reasons"].get("no_alarm_command_for_vendor"),
                1,
            )
            self.assertEqual(dp_s["capability_coverage"]["rate"], 1.0)

            # Privacy boundary: no hostnames, IPs, or local paths anywhere in serialized quality.json
            blob = json.dumps(q, ensure_ascii=False)
            for forbidden in ("SITE-CORE-01", "192.0.2.11", str(root)):
                self.assertNotIn(forbidden, blob)

    def test_pooled_group_aggregation_and_unknown_bucket(self) -> None:
        """Group rates must be pooled sum(num)/sum(den), never average of device rates."""
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = [
                {
                    "id": "sw-a",
                    "hostname": "H-A",
                    "management_ip": "192.0.2.1",
                    "vendor": "Huawei",
                    "model": "S5720-28P",
                    "device_type": "switch",
                    "enabled": True,
                },
                {
                    "id": "sw-b",
                    "hostname": "H-B",
                    "management_ip": "192.0.2.2",
                    "vendor": "Huawei",
                    "model": "S5720-28P",
                    "device_type": "switch",
                    "enabled": True,
                },
                {
                    "id": "sw-unk",
                    "hostname": "H-U",
                    "management_ip": "192.0.2.3",
                    "vendor": "Huawei",
                    "model": "S5720-28P",
                    "device_type": "switch",
                    "enabled": True,
                },
            ]
            write_json(root / "config" / "device-inventory.json", inv)
            write_json(
                summary_profile_file("basic", day, root),
                {
                    "profile": "basic",
                    "devices": [
                        {"device_id": "sw-a", "status": "ok"},
                        {"device_id": "sw-b", "status": "fail"},
                        {"device_id": "sw-unk", "status": "ok"},
                    ],
                },
            )
            # sw-a: 1/1 command ok (100%)
            write_json(
                data_device_dir("sw-a", day, root) / "identity.json",
                {
                    "model": "S5720-28P",
                    "software_version": "V200R019",
                    "field_sources": {"hostname": "inventory", "model": "device", "software_version": "device"},
                },
            )
            write_json(
                meta_profile_file("sw-a", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [{"name": "version", "command": "display version", "ok": True, "bytes": 5}],
                },
            )
            # sw-b: 1/9 commands ok (11.11%) in SAME (basic, Huawei, S5720-28P, V200R019) group
            write_json(
                data_device_dir("sw-b", day, root) / "identity.json",
                {
                    "model": "S5720-28P",
                    "software_version": "V200R019",
                    "field_sources": {"hostname": "inventory", "model": "device", "software_version": "device"},
                },
            )
            write_json(
                meta_profile_file("sw-b", "basic", day, root),
                {
                    "profile": "basic",
                    "success": False,
                    "commands": [
                        {"name": "c0", "command": "display version", "ok": True, "bytes": 5},
                        *[
                            {"name": f"c{i}", "command": f"display c{i}", "ok": False, "bytes": 0}
                            for i in range(1, 9)
                        ],
                    ],
                },
            )
            # sw-unk: software_version from inventory -> must go to "unknown" software bucket
            write_json(
                data_device_dir("sw-unk", day, root) / "identity.json",
                {
                    "model": "S5720-28P",
                    "software_version": "INVENTORY-GUESS",
                    "field_sources": {
                        "hostname": "inventory",
                        "model": "device",
                        "software_version": "inventory",
                    },
                },
            )
            write_json(
                meta_profile_file("sw-unk", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [{"name": "version", "command": "display version", "ok": True, "bytes": 5}],
                },
            )

            q = evaluate_day(day, root=root)
            v200_grp = next(
                g
                for g in q["groups"]
                if g["profile"] == "basic" and g["software_version"] == "V200R019"
            )
            self.assertEqual(v200_grp["device_count"], 2)
            # Pooled: (1 + 1) / (1 + 9) = 0.2, NOT simple average (1.0 + 0.1111) / 2 = 0.5556
            cmd_dim = v200_grp["dimensions"]["command_success"]
            self.assertEqual(cmd_dim["numerator"], 2)
            self.assertEqual(cmd_dim["denominator"], 10)
            self.assertAlmostEqual(cmd_dim["rate"], 0.2, places=6)

            unk_rec = _rec(q, "sw-unk", "basic")
            self.assertEqual(unk_rec["software_version"], "unknown")
            unk_grp = next(
                g
                for g in q["groups"]
                if g["profile"] == "basic" and g["software_version"] == "unknown"
            )
            self.assertEqual(unk_grp["device_count"], 1)


class TestQualityEdgeCasesAndAttribution(unittest.TestCase):
    def test_uncollected_disabled_skipped_and_ssh_connect_failure(self) -> None:
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = [
                {"id": "dev-uncollected", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
                {"id": "dev-disabled", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": False},
                {"id": "dev-dp-fw", "vendor": "DPtech", "model": "FW1000", "device_type": "firewall", "enabled": True},
                {"id": "dev-ssh-fail", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
            ]
            write_json(root / "config" / "device-inventory.json", inv)
            write_json(
                summary_profile_file("basic", day, root),
                {
                    "profile": "basic",
                    "devices": [
                        {"device_id": "dev-disabled", "status": "skipped"},
                        {"device_id": "dev-ssh-fail", "status": "fail"},
                    ],
                },
            )
            write_json(
                meta_profile_file("dev-ssh-fail", "basic", day, root),
                {"profile": "basic", "success": False, "error": "SSH timeout", "commands": []},
            )

            q = evaluate_day(day, root=root)

            # Uncollected eligible device: no_collection_evidence, 0/4 capability coverage
            u = _rec(q, "dev-uncollected", "basic")["dimensions"]
            self.assertEqual(u["collection_success"]["status"], "not_evaluated")
            self.assertEqual(u["collection_success"]["not_evaluated_reason"], "no_collection_evidence")
            self.assertEqual(u["parse_success"]["not_evaluated_reason"], "upstream_not_collected")
            self.assertEqual(u["capability_coverage"]["numerator"], 0)
            self.assertEqual(u["capability_coverage"]["denominator"], 4)
            self.assertEqual(u["capability_coverage"]["rate"], 0.0)

            # Disabled/skipped device: excluded cleanly in all dimensions
            dis = _rec(q, "dev-disabled", "basic")["dimensions"]
            self.assertEqual(dis["collection_success"]["not_evaluated_reason"], "skipped")
            self.assertEqual(dis["capability_coverage"]["status"], "not_evaluated")
            self.assertEqual(dis["capability_coverage"]["not_evaluated_reason"], "skipped")

            # DPtech firewall standard: explicitly inapplicable profile
            fw_std = _rec(q, "dev-dp-fw", "standard")["dimensions"]
            self.assertEqual(fw_std["collection_success"]["not_evaluated_reason"], "profile_not_applicable")
            self.assertEqual(fw_std["capability_coverage"]["not_evaluated_reason"], "profile_not_applicable")

            # SSH connect failure (0 commands): collection=0/1, command=not_evaluated, cap=0/4
            sf = _rec(q, "dev-ssh-fail", "basic")["dimensions"]
            self.assertEqual(sf["collection_success"]["numerator"], 0)
            self.assertEqual(sf["collection_success"]["denominator"], 1)
            self.assertEqual(sf["command_success"]["not_evaluated_reason"], "no_command_records")
            self.assertEqual(sf["output_completeness"]["not_evaluated_reason"], "no_successful_commands")
            self.assertEqual(sf["parse_success"]["not_evaluated_reason"], "upstream_not_collected")
            self.assertEqual(sf["capability_coverage"]["numerator"], 0)
            self.assertEqual(sf["capability_coverage"]["denominator"], 4)

    def test_confirmed_unsupported_vs_rejected_unconfirmed_vs_cmd_fail(self) -> None:
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = [
                {
                    "id": "hw-std",
                    "vendor": "Huawei",
                    "model": "S5720-52X",
                    "device_type": "switch",
                    "enabled": True,
                }
            ]
            write_json(root / "config" / "device-inventory.json", inv)
            write_json(
                summary_profile_file("standard", day, root),
                {"profile": "standard", "devices": [{"device_id": "hw-std", "status": "ok"}]},
            )
            rdir = raw_device_dir("hw-std", day, root)
            write_raw(rdir / command_to_filename("display clock"), "2026-12-20 06:00:00+08:00\n")
            write_raw(rdir / command_to_filename("display ntp-service status"), "clock status: synchronized\n")

            cmds = [
                # ok commands
                {"name": "clock", "command": "display clock", "ok": True, "bytes": 26, "section": "clock", "sections": ["clock"]},
                {"name": "ntp", "command": "display ntp-service status", "ok": True, "bytes": 27, "section": "ntp", "sections": ["ntp"]},
                # confirmed_unsupported -> excluded from command & capability denominators
                {
                    "name": "fan",
                    "command": "display fan",
                    "ok": False,
                    "rejected": True,
                    "unsupported": True,
                    "reject_status": "confirmed_unsupported",
                    "bytes": 30,
                    "section": "fans",
                    "sections": ["fans"],
                },
                # rejected_unconfirmed -> fails command_success, stays uncovered in capability, NOT parse_failed
                {
                    "name": "power",
                    "command": "display power",
                    "ok": False,
                    "rejected": True,
                    "unsupported": False,
                    "reject_status": "rejected_unconfirmed",
                    "bytes": 30,
                    "section": "power",
                    "sections": ["power"],
                },
                # ordinary command failure -> fails command_success, NOT parse_failed
                {
                    "name": "stack",
                    "command": "display stack",
                    "ok": False,
                    "rejected": False,
                    "unsupported": False,
                    "bytes": 0,
                    "section": "stack",
                    "sections": ["stack"],
                },
            ]
            write_json(
                meta_profile_file("hw-std", "standard", day, root),
                {"profile": "standard", "success": True, "commands": cmds},
            )
            ddir = data_device_dir("hw-std", day, root)
            write_json(
                ddir / "clock.json",
                {
                    "device_time": "2026-12-20 06:00:00",
                    "timezone": "UTC+08:00",
                    "ntp_synchronized": True,
                    "ntp_detail": "synchronized",
                },
            )
            diags = [
                build_section_diag(section="clock", status=DIAG_STATUS_OK, candidate_lines=1, parsed_lines=1),
                build_section_diag(section="ntp", status=DIAG_STATUS_OK, candidate_lines=1, parsed_lines=1),
                build_section_diag(
                    section="fans",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_confirmed_unsupported",),
                ),
                build_section_diag(
                    section="power",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_rejected_unconfirmed",),
                ),
                build_section_diag(
                    section="stack",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_command_failed",),
                ),
                build_section_diag(
                    section="temperature",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_not_collected",),
                ),
                build_section_diag(
                    section="alarms",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_not_collected",),
                ),
                build_section_diag(
                    section="traps",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_not_collected",),
                ),
                build_section_diag(
                    section="logs",
                    status=DIAG_STATUS_NOT_EVALUATED,
                    notes=("upstream_not_collected",),
                ),
            ]
            write_json(
                parse_diagnostics_file("hw-std", "standard", day, root),
                build_diagnostics_document(
                    device_id="hw-std",
                    vendor="Huawei",
                    profile="standard",
                    collection_date=day.isoformat(),
                    sections=diags,
                ),
            )

            q = evaluate_day(day, root=root)
            d = _rec(q, "hw-std", "standard")["dimensions"]

            # Command success: 2 ok / 4 applicable (fan confirmed_unsupported excluded; power + stack fail)
            self.assertEqual(d["command_success"]["numerator"], 2)
            self.assertEqual(d["command_success"]["denominator"], 4)
            self.assertEqual(d["command_success"]["excluded_reasons"], {"confirmed_unsupported": 1})
            self.assertEqual(d["command_success"]["rejected_unconfirmed_count"], 1)
            self.assertEqual(d["command_success"]["failed_other_count"], 1)

            # Parse success: only clock & ntp evaluated -> 2/2 (0 parse_failed!)
            self.assertEqual(d["parse_success"]["numerator"], 2)
            self.assertEqual(d["parse_success"]["denominator"], 2)
            self.assertEqual(d["parse_success"]["parse_failed_count"], 0)
            self.assertEqual(d["parse_success"]["excluded_reasons"]["confirmed_unsupported"], 1)
            self.assertEqual(d["parse_success"]["excluded_reasons"]["rejected_unconfirmed"], 1)
            self.assertEqual(d["parse_success"]["excluded_reasons"]["command_failed"], 1)

            # Capability coverage: 9 Huawei standard sections minus 1 confirmed_unsupported (fans) = 8 applicable, 2 evaluated
            self.assertEqual(d["capability_coverage"]["numerator"], 2)
            self.assertEqual(d["capability_coverage"]["denominator"], 8)
            self.assertEqual(d["capability_coverage"]["excluded_reasons"], {"confirmed_unsupported": 1})
            self.assertIn("power", d["capability_coverage"]["uncovered_sections"])
            self.assertIn("stack", d["capability_coverage"]["uncovered_sections"])
            self.assertNotIn("fans", d["capability_coverage"]["uncovered_sections"])

    def test_output_completeness_zero_byte_expired_missing_mismatch_and_truncated(self) -> None:
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = [
                {"id": "dev-ok-zero", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
                {"id": "dev-expired", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
                {"id": "dev-issues", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
            ]
            write_json(root / "config" / "device-inventory.json", inv)
            write_json(
                summary_profile_file("basic", day, root),
                {
                    "profile": "basic",
                    "devices": [{"device_id": r["id"], "status": "ok"} for r in inv],
                },
            )

            # 1. Valid 0-byte raw file -> complete!
            write_raw(raw_device_dir("dev-ok-zero", day, root) / command_to_filename("display alarm"), "")
            write_json(
                meta_profile_file("dev-ok-zero", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [
                        {"name": "alarm", "command": "display alarm", "ok": True, "bytes": 0, "truncated": False}
                    ],
                },
            )

            # 2. raw/<day>/dev-expired does NOT exist -> raw_expired (not_evaluated), parse still works!
            write_json(
                meta_profile_file("dev-expired", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [
                        {"name": "version", "command": "display version", "ok": True, "bytes": 100, "truncated": False}
                    ],
                },
            )
            write_json(
                parse_diagnostics_file("dev-expired", "basic", day, root),
                build_diagnostics_document(
                    device_id="dev-expired",
                    vendor="Huawei",
                    profile="basic",
                    collection_date=day.isoformat(),
                    sections=[
                        build_section_diag(section="identity", status=DIAG_STATUS_OK, candidate_lines=4, parsed_lines=4)
                    ],
                ),
            )

            # 3. dev-issues: 1 clean, 1 missing raw file, 1 size mismatch, 1 truncated=True -> 1/4
            rdir = raw_device_dir("dev-issues", day, root)
            write_raw(rdir / command_to_filename("display c1"), "exact")
            write_raw(rdir / command_to_filename("display c3"), "short")
            write_raw(rdir / command_to_filename("display c4"), "1234567890")
            write_json(
                meta_profile_file("dev-issues", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [
                        {"name": "c1", "command": "display c1", "ok": True, "bytes": 5, "truncated": False},
                        {"name": "c2", "command": "display c2", "ok": True, "bytes": 5, "truncated": False},
                        {"name": "c3", "command": "display c3", "ok": True, "bytes": 99, "truncated": False},
                        {"name": "c4", "command": "display c4", "ok": True, "bytes": 10, "truncated": True},
                    ],
                },
            )

            q = evaluate_day(day, root=root)

            z = _rec(q, "dev-ok-zero", "basic")["dimensions"]["output_completeness"]
            self.assertEqual(z["status"], "evaluated")
            self.assertEqual(z["numerator"], 1)
            self.assertEqual(z["denominator"], 1)
            self.assertEqual(z["rate"], 1.0)

            exp = _rec(q, "dev-expired", "basic")["dimensions"]
            self.assertEqual(exp["output_completeness"]["status"], "not_evaluated")
            self.assertIsNone(exp["output_completeness"]["rate"])
            self.assertEqual(exp["output_completeness"]["not_evaluated_reason"], "raw_expired")
            self.assertEqual(exp["output_completeness"]["raw_expired_count"], 1)
            # Parse still evaluates despite raw expiry
            self.assertEqual(exp["parse_success"]["status"], "evaluated")
            self.assertEqual(exp["parse_success"]["rate"], 1.0)

            iss = _rec(q, "dev-issues", "basic")["dimensions"]["output_completeness"]
            self.assertEqual(iss["numerator"], 1)
            self.assertEqual(iss["denominator"], 4)
            self.assertEqual(iss["rate"], 0.25)
            self.assertEqual(iss["raw_file_missing_count"], 1)
            self.assertEqual(iss["size_mismatch_count"], 1)
            self.assertEqual(iss["truncated_count"], 1)

    def test_partial_failed_unknown_content_and_field_coverage_traps(self) -> None:
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = [
                {"id": "dev-mix", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
                {"id": "dev-std-valid-empty", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
            ]
            write_json(root / "config" / "device-inventory.json", inv)
            write_json(
                summary_profile_file("basic", day, root),
                {"profile": "basic", "devices": [{"device_id": "dev-mix", "status": "ok"}]},
            )
            write_json(
                summary_profile_file("standard", day, root),
                {"profile": "standard", "devices": [{"device_id": "dev-std-valid-empty", "status": "ok"}]},
            )

            # dev-mix basic:
            # - identity: model came from inventory -> excluded from coverage & listed in inventory_fallback_fields
            # - cpu: ok with numeric 0.0 and command fallback_fields=["cpu"] -> covered & listed in command_fallback_fields
            # - memory: hand-crafted "ok" WITH unknown_lines=2 & unknown_tokens -> MUST downgrade to parse_partial!
            # - interfaces: parse_failed with default zero payload (total=0, physical_total=0, interfaces_sample=[]) -> NOT covered!
            ddir = data_device_dir("dev-mix", day, root)
            write_json(
                ddir / "identity.json",
                {
                    "hostname": "H1",
                    "model": "S5720",
                    "software_version": "V200R019",
                    "uptime": "10 days",
                    "serial_number": "SN123",
                    "field_sources": {
                        "hostname": "inventory",
                        "model": "inventory",
                        "software_version": "device",
                    },
                },
            )
            write_json(
                ddir / "resources.json",
                {
                    "cpu": {"system_cpu_usage_percent": 0.0},
                    "memory": {"memory_using_percent": 42.0, "total": "1024MB", "used": "430MB"},
                },
            )
            write_json(
                ddir / "interfaces.json",
                {"total": 0, "physical_total": 0, "interfaces_sample": []},
            )
            write_json(
                meta_profile_file("dev-mix", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [{"name": "version", "command": "display version", "ok": True, "bytes": 10}],
                },
            )
            # Raw diagnostics dict deliberately marks memory as "ok" despite unknown_lines=2 & token
            write_json(
                parse_diagnostics_file("dev-mix", "basic", day, root),
                {
                    "schema_version": 1,
                    "device_id": "dev-mix",
                    "vendor": "Huawei",
                    "profile": "basic",
                    "collection_date": day.isoformat(),
                    "sections": [
                        {
                            "section": "identity",
                            "status": DIAG_STATUS_OK,
                            "inputs": ["version"],
                            "candidate_lines": 5,
                            "parsed_lines": 5,
                            "unknown_lines": 0,
                            "unknown_tokens": [],
                            "fallback_fields": ["hostname", "model"],
                            "notes": ["inventory_fallback"],
                        },
                        {
                            "section": "cpu",
                            "status": DIAG_STATUS_OK,
                            "inputs": ["cpu"],
                            "candidate_lines": 3,
                            "parsed_lines": 3,
                            "unknown_lines": 0,
                            "unknown_tokens": [],
                            "fallback_fields": ["cpu"],
                            "notes": ["fallback_source_used"],
                        },
                        {
                            "section": "memory",
                            "status": DIAG_STATUS_OK,  # illegal with unknown_lines > 0!
                            "inputs": ["memory"],
                            "candidate_lines": 10,
                            "parsed_lines": 8,
                            "unknown_lines": 2,
                            "unknown_tokens": ["unrecognized_memory_line", "RAW_FREE_TEXT_MUST_DROP"],
                            "fallback_fields": [],
                            "notes": [],
                        },
                        {
                            "section": "interfaces",
                            "status": DIAG_STATUS_PARSE_FAILED,
                            "inputs": ["interface_brief"],
                            "candidate_lines": 2,
                            "parsed_lines": 0,
                            "unknown_lines": 2,
                            "unknown_tokens": ["unrecognized_interface_row"],
                            "fallback_fields": [],
                            "notes": ["required_structure_missing"],
                        },
                    ],
                },
            )

            # dev-std-valid-empty: valid empty alarms (explicit_no_alarm), valid 0 logs (time_filter=parsed),
            # standalone stack (standalone_no_stack) -> ALL covered!
            sdir = data_device_dir("dev-std-valid-empty", day, root)
            write_json(sdir / "stack.json", {"stack_type": "standalone", "members": []})
            write_json(
                sdir / "alarms.json",
                {"active_count": 0, "active_sample": [], "trap_count": 0, "log_count": 0, "time_filter": "parsed"},
            )
            write_json(
                meta_profile_file("dev-std-valid-empty", "standard", day, root),
                {
                    "profile": "standard",
                    "success": True,
                    "commands": [{"name": "alarm_active", "command": "display alarm active", "ok": True, "bytes": 10}],
                },
            )
            write_json(
                parse_diagnostics_file("dev-std-valid-empty", "standard", day, root),
                build_diagnostics_document(
                    device_id="dev-std-valid-empty",
                    vendor="Huawei",
                    profile="standard",
                    collection_date=day.isoformat(),
                    sections=[
                        build_section_diag(section="stack", status=DIAG_STATUS_OK, notes=("standalone_no_stack",)),
                        build_section_diag(section="alarms", status=DIAG_STATUS_OK, notes=("explicit_no_alarm",)),
                        build_section_diag(section="traps", status=DIAG_STATUS_OK, notes=("valid_empty_response",)),
                        build_section_diag(section="logs", status=DIAG_STATUS_OK, candidate_lines=10, parsed_lines=10),
                    ],
                ),
            )

            q = evaluate_day(day, root=root)
            dm = _rec(q, "dev-mix", "basic")["dimensions"]

            # Parse success: memory downgraded from ok -> parse_partial; interfaces is parse_failed
            self.assertEqual(dm["parse_success"]["ok_count"], 2)  # identity + cpu
            self.assertEqual(dm["parse_success"]["parse_partial_count"], 1)  # memory
            self.assertEqual(dm["parse_success"]["parse_failed_count"], 1)  # interfaces
            self.assertEqual(dm["parse_success"]["partial_sections"], ["memory"])
            self.assertEqual(dm["parse_success"]["failed_sections"], ["interfaces"])
            self.assertEqual(dm["parse_success"]["numerator"], 2)
            self.assertEqual(dm["parse_success"]["denominator"], 4)

            # Field coverage:
            # identity: 3/4 (model rejected due to inventory fallback)
            # cpu: 1/1 (numeric 0.0 IS valid; command_fallback_fields has "cpu")
            # memory: 3/3
            # interfaces: 0/3 (parse_failed default zeros NOT covered!)
            fc = dm["field_coverage"]
            self.assertEqual(fc["numerator"], 7)
            self.assertEqual(fc["denominator"], 11)
            self.assertIn("identity.model", fc["missing_fields"])
            self.assertIn("interfaces.total", fc["missing_fields"])
            self.assertIn("interfaces.physical_total", fc["missing_fields"])
            self.assertIn("interfaces.interfaces_sample", fc["missing_fields"])
            self.assertIn("identity.model", fc["inventory_fallback_fields"])
            self.assertIn("identity.hostname", fc["inventory_fallback_fields"])
            self.assertIn("cpu", fc["command_fallback_fields"])
            self.assertNotIn("identity.model", fc["command_fallback_fields"])

            # Unknown content: (0+0+2+2)/(5+3+10+2) = 4/20 = 0.2, uncontrolled token dropped
            uc = dm["unknown_content"]
            self.assertEqual(uc["numerator"], 4)
            self.assertEqual(uc["denominator"], 20)
            self.assertAlmostEqual(uc["rate"], 0.2, places=6)
            self.assertEqual(
                uc["unknown_tokens"],
                ["unrecognized_interface_row", "unrecognized_memory_line"],
            )
            self.assertNotIn("RAW_FREE_TEXT_MUST_DROP", uc["unknown_tokens"])

            # Valid empty standard sections all covered (stack 2 + alarms 2 + traps 1 + logs 2 = 7/7)
            ve = _rec(q, "dev-std-valid-empty", "standard")["dimensions"]
            self.assertEqual(ve["field_coverage"]["numerator"], 7)
            self.assertEqual(ve["field_coverage"]["denominator"], 7)
            self.assertEqual(ve["field_coverage"]["rate"], 1.0)

    def test_missing_contracts_zero_candidates_and_legacy_pre_lan281_day(self) -> None:
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = [
                {"id": "dev-unknown-vendor", "vendor": "Cisco", "model": "C9300", "device_type": "switch", "enabled": True},
                {"id": "dev-dp-unknown-type", "vendor": "DPtech", "model": "X1", "enabled": True},
                {"id": "dev-legacy", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
                {"id": "dev-zero-cand", "vendor": "Huawei", "model": "S5720", "device_type": "switch", "enabled": True},
            ]
            write_json(root / "config" / "device-inventory.json", inv)
            write_json(
                summary_profile_file("basic", day, root),
                {"profile": "basic", "devices": [{"device_id": r["id"], "status": "ok"} for r in inv]},
            )
            write_json(
                summary_profile_file("standard", day, root),
                {"profile": "standard", "devices": [{"device_id": "dev-dp-unknown-type", "status": "ok"}]},
            )
            # Legacy pre-LAN-281 day: meta ok, no parse_diagnostics_basic.json
            write_json(
                meta_profile_file("dev-legacy", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [{"name": "version", "command": "display version", "ok": True, "bytes": 10}],
                },
            )
            # Zero candidate lines in unknown_content with controlled token preserved
            write_json(
                meta_profile_file("dev-zero-cand", "basic", day, root),
                {
                    "profile": "basic",
                    "success": True,
                    "commands": [{"name": "version", "command": "display version", "ok": True, "bytes": 10}],
                },
            )
            write_json(
                parse_diagnostics_file("dev-zero-cand", "basic", day, root),
                build_diagnostics_document(
                    device_id="dev-zero-cand",
                    vendor="Huawei",
                    profile="basic",
                    collection_date=day.isoformat(),
                    sections=[
                        build_section_diag(
                            section="identity",
                            status=DIAG_STATUS_PARSE_PARTIAL,
                            candidate_lines=0,
                            parsed_lines=0,
                            unknown_lines=0,
                            unknown_tokens=("unrecognized_identity_line",),
                        )
                    ],
                ),
            )

            q = evaluate_day(day, root=root)

            # Unknown vendor: contract unavailable (never 100%, never inferred unsupported)
            uv = _rec(q, "dev-unknown-vendor", "basic")["dimensions"]
            self.assertEqual(uv["field_coverage"]["not_evaluated_reason"], "field_contract_unavailable")
            self.assertEqual(uv["capability_coverage"]["not_evaluated_reason"], "capability_contract_unavailable")

            # DPtech standard without device_type: contract unavailable (NOT profile_not_applicable)
            dp_u = _rec(q, "dev-dp-unknown-type", "standard")["dimensions"]
            self.assertEqual(dp_u["capability_coverage"]["not_evaluated_reason"], "capability_contract_unavailable")

            # Legacy pre-LAN-281: dims 4-7 degrade to diagnostics_missing (never 0.0!)
            leg = _rec(q, "dev-legacy", "basic")["dimensions"]
            self.assertEqual(leg["collection_success"]["rate"], 1.0)
            self.assertEqual(leg["command_success"]["rate"], 1.0)
            for dk in ("parse_success", "field_coverage", "unknown_content", "capability_coverage"):
                self.assertEqual(leg[dk]["status"], "not_evaluated")
                self.assertIsNone(leg[dk]["rate"])
                self.assertEqual(leg[dk]["not_evaluated_reason"], "diagnostics_missing")

            # Zero candidate lines: unknown_content rate is None, token still captured
            zc = _rec(q, "dev-zero-cand", "basic")["dimensions"]["unknown_content"]
            self.assertEqual(zc["status"], "not_evaluated")
            self.assertIsNone(zc["rate"])
            self.assertEqual(zc["not_evaluated_reason"], "no_candidate_lines")
            self.assertEqual(zc["unknown_tokens"], ["unrecognized_identity_line"])


class TestQualitySidecarAndDailyReportIsolation(unittest.TestCase):
    def test_generate_daily_report_writes_quality_sidecar_and_isolates_failure(self) -> None:
        day = date(2026, 12, 20)
        device = {
            "id": "hw-01",
            "hostname": "SITE-CORE-01",
            "management_ip": "192.0.2.11",
            "vendor": "Huawei",
            "model": "S12700E-4",
            "device_type": "switch",
            "role": "core",
            "enabled": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "config" / "device-inventory.json", [device])
            _populate_fixture_device(
                root,
                day,
                device=device,
                basic_dir="huawei_s12700e",
                basic_map={
                    "version": "display_version.txt",
                    "esn": "display_esn.txt",
                    "cpu": "display_cpu-usage.txt",
                    "memory": "display_memory-usage.txt",
                    "interface_brief": "display_interface_brief.txt",
                },
            )
            write_json(
                summary_profile_file("basic", day, root),
                {"profile": "basic", "devices": [{"device_id": "hw-01", "status": "ok"}]},
            )

            out = generate_daily_report(
                day,
                root=root,
                generated_at=datetime(2026, 12, 20, 7, 0, 0),
                write_markdown=False,
                settings={},
            )
            self.assertTrue(out.analysis.is_file())
            self.assertTrue(out.html.is_file())
            self.assertIsNotNone(out.quality)
            assert out.quality is not None
            self.assertEqual(out.quality, daily_quality_file(day, root))
            loaded_q = load_day_quality(day, root=root)
            self.assertIsNotNone(loaded_q)

            baseline_analysis = json.loads(out.analysis.read_text(encoding="utf-8"))

            # Fault injection: quality sidecar failure must NOT abort formal report!
            daily_quality_file(day, root).unlink()
            with patch(
                "aion.report.cli.write_day_quality",
                side_effect=OSError("simulated disk full"),
            ):
                out2 = generate_daily_report(
                    day,
                    root=root,
                    generated_at=datetime(2026, 12, 20, 7, 0, 0),
                    write_markdown=False,
                    settings={},
                )
            self.assertTrue(out2.analysis.is_file())
            self.assertTrue(out2.html.is_file())
            self.assertIsNone(out2.quality)
            self.assertFalse(daily_quality_file(day, root).exists())
            after_analysis = json.loads(out2.analysis.read_text(encoding="utf-8"))
            self.assertEqual(baseline_analysis, after_analysis)


class TestSqliteV3ToV4MigrationAndFaultInjection(unittest.TestCase):
    def _build_multi_day_root(self, root: Path) -> tuple[list[date], Path]:
        d_legacy = date(2026, 12, 18)
        d_expired = date(2026, 12, 19)
        d_full = date(2026, 12, 20)
        device = {
            "id": "hw-01",
            "hostname": "SITE-CORE-01",
            "management_ip": "192.0.2.11",
            "vendor": "Huawei",
            "model": "S12700E-4",
            "device_type": "switch",
            "role": "core",
            "enabled": True,
        }
        write_json(root / "config" / "device-inventory.json", [device])

        # Day 1 (2026-12-18): legacy pre-LAN-281 (no parse_diagnostics, no quality.json)
        write_json(
            summary_profile_file("basic", d_legacy, root),
            {"profile": "basic", "devices": [{"device_id": "hw-01", "status": "ok"}]},
        )
        write_json(
            meta_profile_file("hw-01", "basic", d_legacy, root),
            {
                "profile": "basic",
                "success": True,
                "commands": [{"name": "version", "command": "display version", "ok": True, "bytes": 12}],
            },
        )
        write_json(
            daily_analysis_file(d_legacy, root),
            {
                "inspected": [{"device_id": "hw-01", "hostname": "SITE-CORE-01", "vendor": "Huawei", "basic_status": "ok"}],
                "risks": [],
                "parse_warnings": [],
            },
        )

        # Day 2 (2026-12-19): diagnostics exist, raw expired, no quality.json -> evaluated on-the-fly
        _populate_fixture_device(
            root,
            d_expired,
            device=device,
            basic_dir="huawei_s12700e",
            basic_map={
                "version": "display_version.txt",
                "esn": "display_esn.txt",
                "cpu": "display_cpu-usage.txt",
                "memory": "display_memory-usage.txt",
                "interface_brief": "display_interface_brief.txt",
            },
            write_raw_files=False,
        )
        write_json(
            summary_profile_file("basic", d_expired, root),
            {"profile": "basic", "devices": [{"device_id": "hw-01", "status": "ok"}]},
        )
        write_json(
            daily_analysis_file(d_expired, root),
            {
                "inspected": [{"device_id": "hw-01", "hostname": "SITE-CORE-01", "vendor": "Huawei", "basic_status": "ok"}],
                "risks": [],
                "parse_warnings": [],
            },
        )

        # Day 3 (2026-12-20): full fixtures + raw + reports/<day>/quality.json
        _populate_fixture_device(
            root,
            d_full,
            device=device,
            basic_dir="huawei_s12700e",
            basic_map={
                "version": "display_version.txt",
                "esn": "display_esn.txt",
                "cpu": "display_cpu-usage.txt",
                "memory": "display_memory-usage.txt",
                "interface_brief": "display_interface_brief.txt",
            },
            write_raw_files=True,
        )
        write_json(
            summary_profile_file("basic", d_full, root),
            {"profile": "basic", "devices": [{"device_id": "hw-01", "status": "ok"}]},
        )
        generate_daily_report(d_full, root=root, write_markdown=False, settings={})

        db_path = cockpit_index_file(root)
        _create_v3_db(
            db_path,
            [
                ("2026-12-18", [("hw-01", "ok", None, None)]),
                ("2026-12-19", [("hw-01", "ok", None, None)]),
                ("2026-12-20", [("hw-01", "ok", None, None)]),
            ],
        )
        return [d_legacy, d_expired, d_full], db_path

    def _assert_v4_healthy_and_backfilled(self, db_path: Path, expected_days: list[str]) -> None:
        conn = sqlite3.connect(str(db_path))
        try:
            self.assertEqual(str(conn.execute("PRAGMA integrity_check;").fetchone()[0]).lower(), "ok")
            self.assertEqual(str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower(), "delete")
            ver = str(conn.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0])
            self.assertEqual(ver, "4")
            tables = {
                str(r[0])
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for tbl in ("quality_day", "quality_device", "device_metrics", "risk_facts", "port_transitions"):
                self.assertIn(tbl, tables)

            # LAN-283 now populates device_metrics & risk_facts; port_transitions remains reserved for LAN-284
            pt_cnt = int(conn.execute("SELECT COUNT(*) FROM port_transitions").fetchone()[0])
            self.assertEqual(pt_cnt, 0, "port_transitions must stay empty until LAN-284")
            dm_days = sorted(
                {str(r[0]) for r in conn.execute("SELECT DISTINCT day FROM device_metrics").fetchall()}
            )
            self.assertEqual(dm_days, expected_days)

            # Quality tables populated for all surviving days
            q_days = sorted(
                {str(r[0]) for r in conn.execute("SELECT DISTINCT day FROM quality_day").fetchall()}
            )
            self.assertEqual(q_days, expected_days)

            # 2026-12-19 raw expired -> output_status == 'not_evaluated', output_rate IS NULL
            row_19 = conn.execute(
                "SELECT output_status, output_rate, parse_rate FROM quality_device "
                "WHERE day = '2026-12-19' AND device_id = 'hw-01' AND profile = 'basic'"
            ).fetchone()
            self.assertIsNotNone(row_19)
            self.assertEqual(row_19[0], "not_evaluated")
            self.assertIsNone(row_19[1])
            self.assertEqual(row_19[2], 1.0)

            # 2026-12-20 full -> output_rate == 1.0, field_rate == 1.0
            row_20 = conn.execute(
                "SELECT output_status, output_rate, field_rate FROM quality_device "
                "WHERE day = '2026-12-20' AND device_id = 'hw-01' AND profile = 'basic'"
            ).fetchone()
            self.assertIsNotNone(row_20)
            self.assertEqual(row_20[0], "evaluated")
            self.assertEqual(row_20[1], 1.0)
            self.assertEqual(row_20[2], 1.0)

            # 2026-12-18 legacy -> parse_rate IS NULL (diagnostics_missing, not 0.0)
            row_18 = conn.execute(
                "SELECT parse_status, parse_rate, details_json FROM quality_device "
                "WHERE day = '2026-12-18' AND device_id = 'hw-01' AND profile = 'basic'"
            ).fetchone()
            self.assertIsNotNone(row_18)
            self.assertEqual(row_18[0], "not_evaluated")
            self.assertIsNone(row_18[1])
            details_18 = json.loads(row_18[2])
            self.assertEqual(details_18["not_evaluated_reasons"]["parse_success"], "diagnostics_missing")
        finally:
            conn.close()

        # No sidecars or temp files left behind
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(Path(f"{db_path}{suffix}").exists())
        self.assertEqual([p for p in db_path.parent.iterdir() if ".tmp" in p.name], [])

    def test_readonly_paths_never_mutate_v3_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            days, db_path = self._build_multi_day_root(root)
            before_hash = _sha256(db_path)

            ro = open_index_readonly(db_path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                self.assertEqual(get_schema_version(ro), 3)
                self.assertIsNotNone(load_day(ro, days[2].isoformat()))
                devs = load_devices(ro, days[2].isoformat())
                self.assertIsNotNone(devs)
                assert devs is not None
                self.assertEqual(len(devs), 1)
            finally:
                ro.close()

            summary = assemble_day(root, days[2])
            self.assertEqual(summary.date, "2026-12-20")
            self.assertEqual(_sha256(db_path), before_hash)

    def test_v3_to_v4_upgrade_via_all_days_cli_and_no_query_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            days, db_path = self._build_multi_day_root(root)
            before_summary = assemble_day(root, days[2]).to_dict(include_devices=True)

            rc = rebuild_cli_main(["--all-days", "--root", str(root)])
            self.assertEqual(rc, 0)
            self._assert_v4_healthy_and_backfilled(db_path, ["2026-12-18", "2026-12-19", "2026-12-20"])

            # Existing day_index / device_index / read_model unchanged
            after_summary = assemble_day(root, days[2]).to_dict(include_devices=True)
            self.assertEqual(before_summary["counts"], after_summary["counts"])
            self.assertEqual(
                [d["device_id"] for d in before_summary["devices"]],
                [d["device_id"] for d in after_summary["devices"]],
            )
            self.assertEqual(
                [d["status"] for d in before_summary["devices"]],
                [d["status"] for d in after_summary["devices"]],
            )

            # Idempotent second --all-days run
            self.assertEqual(rebuild_cli_main(["--all-days", "--root", str(root)]), 0)
            self._assert_v4_healthy_and_backfilled(db_path, ["2026-12-18", "2026-12-19", "2026-12-20"])

    def test_v3_to_v4_upgrade_via_single_day_rebuild_backfills_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            days, db_path = self._build_multi_day_root(root)
            rebuild_index(root, day=days[2])
            self._assert_v4_healthy_and_backfilled(db_path, ["2026-12-18", "2026-12-19", "2026-12-20"])

    def test_v3_to_v4_fault_injection_preserves_v3_and_allows_clean_retry(self) -> None:
        injection_points = [
            ("aion.cockpit.index._ensure_schema", sqlite3.OperationalError("injected schema error")),
            ("aion.cockpit.index._write_day_quality_rows", sqlite3.OperationalError("injected quality write error")),
            ("aion.cockpit.index._settle_journal_for_readers", sqlite3.OperationalError("injected settle error")),
            ("aion.cockpit.index._atomic_replace_db", PermissionError("injected replace lock")),
        ]
        for target, exc in injection_points:
            with self.subTest(target=target):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    days, db_path = self._build_multi_day_root(root)
                    before_hash = _sha256(db_path)

                    with patch(target, side_effect=exc):
                        with self.assertRaises(type(exc)):
                            rebuild_index(root, all_days=True)

                    # Original v3 DB untouched, readable, no temp files left
                    self.assertEqual(_sha256(db_path), before_hash)
                    self.assertEqual([p for p in db_path.parent.iterdir() if ".tmp" in p.name], [])
                    ro = open_index_readonly(db_path)
                    self.assertIsNotNone(ro)
                    assert ro is not None
                    try:
                        self.assertEqual(get_schema_version(ro), 3)
                    finally:
                        ro.close()
                    self.assertEqual(assemble_day(root, days[2]).date, "2026-12-20")

                    # Subsequent normal rebuild succeeds cleanly to v4
                    rebuild_index(root, all_days=True)
                    self._assert_v4_healthy_and_backfilled(
                        db_path, ["2026-12-18", "2026-12-19", "2026-12-20"]
                    )

    def test_mismatched_date_quality_sidecar_is_rejected_and_falls_back(self) -> None:
        """A quality.json whose internal date disagrees with its folder day must not enter SQLite."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            days, db_path = self._build_multi_day_root(root)
            target_day = days[2]  # 2026-12-20 (has real data/2026-12-20/ for hw-01)
            orphan_day = date(2026, 12, 21)  # no data/2026-12-21/

            # Build a structurally valid quality payload belonging to 2026-12-19 with a sentinel device
            valid_payload = load_day_quality(target_day, root=root)
            self.assertIsNotNone(valid_payload)
            assert valid_payload is not None

            mismatched = json.loads(json.dumps(valid_payload))
            mismatched["date"] = "2026-12-19"
            for row in mismatched["devices"]:
                row["device_id"] = "wrong-day-dev"

            # Direct validator checks: mismatched date and malformed date string both fail
            self.assertTrue(is_valid_quality(mismatched))
            self.assertFalse(is_valid_quality(mismatched, expected_day=target_day))
            bad_date_payload = json.loads(json.dumps(valid_payload))
            bad_date_payload["date"] = "not-a-date"
            self.assertFalse(is_valid_quality(bad_date_payload))

            # Place mismatched sidecar under both 2026-12-20 (has data) and 2026-12-21 (no data)
            write_json(daily_quality_file(target_day, root), mismatched)
            write_json(daily_quality_file(orphan_day, root), mismatched)

            self.assertIsNone(load_day_quality(target_day, root=root))
            self.assertIsNone(load_day_quality(orphan_day, root=root))

            rebuild_index(root, all_days=True)

            ro = open_index_readonly(db_path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                # 2026-12-20 fell back to evaluate_day() -> contains hw-01, never wrong-day-dev
                devs_20 = {
                    str(r[0])
                    for r in ro.execute(
                        "SELECT device_id FROM quality_device WHERE day = '2026-12-20'"
                    ).fetchall()
                }
                self.assertEqual(devs_20, {"hw-01"})
                self.assertNotIn("wrong-day-dev", devs_20)

                # 2026-12-21 has no data/ -> mismatched sidecar rejected, 0 rows written
                cnt_21_day = int(
                    ro.execute(
                        "SELECT COUNT(*) FROM quality_day WHERE day = '2026-12-21'"
                    ).fetchone()[0]
                )
                cnt_21_dev = int(
                    ro.execute(
                        "SELECT COUNT(*) FROM quality_device WHERE day = '2026-12-21'"
                    ).fetchone()[0]
                )
                self.assertEqual(cnt_21_day, 0)
                self.assertEqual(cnt_21_dev, 0)
            finally:
                ro.close()


class TestDemoSanitizerQualityAndLeakScan(unittest.TestCase):
    def test_demo_build_sanitizes_quality_json_and_passes_leak_scan(self) -> None:
        day = date(2026, 12, 20)
        sensitive_host = "SECRET-CORE-SW01"
        sensitive_ip = "198.51.100.77"
        device = {
            "id": "real-hw-01",
            "hostname": sensitive_host,
            "management_ip": sensitive_ip,
            "vendor": "Huawei",
            "model": "S12700E-4",
            "device_type": "switch",
            "role": "core",
            "site": "SecretSite",
            "enabled": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            src_root = Path(tmp) / "src"
            dst_root = Path(tmp) / "demo"
            write_json(src_root / "config" / "device-inventory.json", [device])
            _populate_fixture_device(
                src_root,
                day,
                device=device,
                basic_dir="huawei_s12700e",
                basic_map={
                    "version": "display_version.txt",
                    "esn": "display_esn.txt",
                    "cpu": "display_cpu-usage.txt",
                    "memory": "display_memory-usage.txt",
                    "interface_brief": "display_interface_brief.txt",
                },
            )
            write_json(
                summary_profile_file("basic", day, src_root),
                {"profile": "basic", "devices": [{"device_id": "real-hw-01", "status": "ok"}]},
            )
            generate_daily_report(day, root=src_root, write_markdown=False, settings={})

            # Inject dirty uncontrolled tokens into quality.json to prove sanitizer strips them
            q_path = daily_quality_file(day, src_root)
            dirty_q = json.loads(q_path.read_text(encoding="utf-8"))
            dirty_q["devices"][0]["dimensions"]["unknown_content"]["unknown_tokens"] = [
                "unrecognized_cpu_line",
                f"LEAK_{sensitive_host}_{sensitive_ip}",
            ]
            dirty_q["devices"][0]["dimensions"]["field_coverage"]["missing_fields"] = [
                "identity.model",
                f"/secret/path/{sensitive_host}",
            ]
            write_json(q_path, dirty_q)

            report = build_demo_dataset(
                src_root,
                dst_root,
                salt=b"0123456789abcdef",
                rebuild_index=True,
            )
            self.assertEqual(report.leaks, [])

            demo_q_path = daily_quality_file(day, dst_root)
            self.assertTrue(demo_q_path.is_file())
            demo_q = json.loads(demo_q_path.read_text(encoding="utf-8"))
            self.assertTrue(is_valid_quality(demo_q))
            # Controlled token kept, dirty leak stripped
            b_rec = next(r for r in demo_q["devices"] if r["profile"] == "basic")
            self.assertEqual(
                b_rec["dimensions"]["unknown_content"]["unknown_tokens"],
                ["unrecognized_cpu_line"],
            )
            self.assertEqual(
                b_rec["dimensions"]["field_coverage"]["missing_fields"],
                ["identity.model"],
            )
            demo_q_text = demo_q_path.read_text(encoding="utf-8")
            self.assertNotIn(sensitive_host, demo_q_text)
            self.assertNotIn(sensitive_ip, demo_q_text)
            self.assertNotIn("SecretSite", demo_q_text)

            # Demo SQLite index is v4 and populated from sanitized quality.json
            demo_db = cockpit_index_file(dst_root)
            ro = open_index_readonly(demo_db)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                self.assertEqual(get_schema_version(ro), int(SCHEMA_VERSION))
                q_rows = ro.execute("SELECT device_id FROM quality_device").fetchall()
                self.assertTrue(len(q_rows) > 0)
            finally:
                ro.close()


class TestQuality22DeviceFleetSmoke(unittest.TestCase):
    def test_22_device_example_fleet_evaluates_cleanly(self) -> None:
        """Smoke check over the 22-device example inventory (no brittle timeout assertion)."""
        inv = json.loads(EXAMPLE_INVENTORY.read_text(encoding="utf-8"))
        self.assertEqual(len(inv), 22)
        day = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "config" / "device-inventory.json", inv)
            for dev in inv:
                vendor = dev["vendor"]
                dtype = dev.get("device_type", "switch")
                if vendor == "Huawei":
                    _populate_fixture_device(
                        root,
                        day,
                        device=dev,
                        basic_dir="huawei_s12700e",
                        basic_map={
                            "version": "display_version.txt",
                            "esn": "display_esn.txt",
                            "cpu": "display_cpu-usage.txt",
                            "memory": "display_memory-usage.txt",
                            "interface_brief": "display_interface_brief.txt",
                        },
                        std_dir="huawei_s12700e_standard",
                        std_map={
                            "stack": "stack.txt",
                            "power": "power.txt",
                            "fan": "fan.txt",
                            "environment": "environment.txt",
                            "device": "device.txt",
                            "health": "health.txt",
                            "alarm_active": "alarm_active.txt",
                            "trapbuffer": "trapbuffer.txt",
                            "logbuffer": "logbuffer.txt",
                            "clock": "clock.txt",
                            "ntp": "ntp.txt",
                        },
                    )
                elif vendor == "H3C":
                    _populate_fixture_device(
                        root,
                        day,
                        device=dev,
                        basic_dir="h3c_s10506",
                        basic_map={
                            "version": "display_version.txt",
                            "manuinfo": "display_device_manuinfo.txt",
                            "cpu": "display_cpu-usage.txt",
                            "memory": "display_memory.txt",
                            "interface_brief": "display_interface_brief.txt",
                        },
                        std_dir="h3c_s10506_standard",
                        std_map={
                            "irf": "irf.txt",
                            "power": "power.txt",
                            "fan": "fan.txt",
                            "environment": "environment.txt",
                            "device": "device.txt",
                            "alarm": "alarm.txt",
                            "logbuffer": "logbuffer.txt",
                            "clock": "clock.txt",
                            "ntp": "ntp.txt",
                        },
                    )
                else:
                    is_lb = str(dtype).lower() == "loadbalancer"
                    _populate_fixture_device(
                        root,
                        day,
                        device=dev,
                        basic_dir="dptech_adx3000" if is_lb else "dptech_lsw6600",
                        basic_map=(
                            {
                                "version": "show_version.txt",
                                "manuinfo": "show_device_manuinfo.txt",
                                "cpu": "show_cpu-usage.txt",
                                "memory": "show_memory.txt",
                                "interface_brief": "show_ip_interface_brief.txt",
                            }
                            if is_lb
                            else {
                                "version": "show_version.txt",
                                "manuinfo": "show_device_manuinfo.txt",
                                "cpu": "show_cpu-usage.txt",
                                "memory": "show_memory.txt",
                                "interface_brief": "show_ip_interface_brief.txt",
                                "interface_status": "show_interface_status.txt",
                            }
                        ),
                        std_dir="dptech_adx3000_standard" if is_lb else "dptech_lsw6600_standard",
                        std_map=(
                            {
                                "ha": "ha.txt",
                                "ha_config": "ha_config.txt",
                                "power": "power.txt",
                                "fan": "fan.txt",
                                "environment": "environment.txt",
                                "device": "device.txt",
                                "log": "log.txt",
                                "clock": "clock.txt",
                                "ntp": "ntp.txt",
                            }
                            if is_lb
                            else {
                                "stack": "stack.txt",
                                "power": "power.txt",
                                "fan": "fan.txt",
                                "environment": "environment.txt",
                                "device": "device.txt",
                                "log": "log.txt",
                                "clock": "clock.txt",
                                "ntp": "ntp.txt",
                            }
                        ),
                    )
            for prof in ("basic", "standard"):
                write_json(
                    summary_profile_file(prof, day, root),
                    {"profile": prof, "devices": [{"device_id": d["id"], "status": "ok"} for d in inv]},
                )

            q = evaluate_day(day, root=root)
            self.assertTrue(is_valid_quality(q))
            self.assertEqual(len(q["devices"]), 44)
            self.assertEqual(q["profiles"]["basic"]["device_count"], 22)
            self.assertEqual(q["profiles"]["standard"]["device_count"], 22)
            # Every emitted status/reason/token must be in controlled allowlists
            for rec in q["devices"]:
                for dim in rec["dimensions"].values():
                    self.assertIn(dim["status"], CONTROLLED_QUALITY_STATUSES)
                    if dim["not_evaluated_reason"] is not None:
                        self.assertIn(dim["not_evaluated_reason"], CONTROLLED_QUALITY_REASONS)
                    for reason_k in dim["excluded_reasons"]:
                        self.assertIn(reason_k, CONTROLLED_QUALITY_REASONS)
                    for tok in dim.get("unknown_tokens") or ():
                        self.assertIn(tok, CONTROLLED_UNKNOWN_TOKENS)


if __name__ == "__main__":
    unittest.main()
