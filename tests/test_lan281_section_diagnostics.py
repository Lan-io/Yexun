"""LAN-281 tests: SectionDiag contract, six-parser instrumentation, upstream
reconciliation, sidecar atomic persistence, privacy guards, and zero business
regression.

Uses isolated temporary directories and existing sanitized fixtures only —
never touches real devices, probe scripts, production paths, or Task Scheduler.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.collect import collect_one  # noqa: E402
from aion.demo.sanitize import build_demo_dataset  # noqa: E402
from aion.parsers import (  # noqa: E402
    SectionDiag,
    parse_dptech_basic,
    parse_dptech_standard,
    parse_h3c_basic,
    parse_h3c_standard,
    parse_huawei_basic,
    parse_huawei_standard,
)
from aion.parsers._common import has_no_info_notice  # noqa: E402
from aion.parsers.diagnostics import (  # noqa: E402
    CONTROLLED_DIAG_NOTES,
    CONTROLLED_UNKNOWN_TOKENS,
    DIAG_SCHEMA_VERSION,
    DIAG_STATUS_FIELD_MISSING,
    DIAG_STATUS_NOT_EVALUATED,
    DIAG_STATUS_OK,
    DIAG_STATUS_PARSE_FAILED,
    DIAG_STATUS_PARSE_PARTIAL,
    MAX_NOTES,
    MAX_UNKNOWN_TOKENS,
    VALID_DIAG_STATUSES,
    build_section_diag,
    reconcile_section_diagnostics,
)
from aion.paths import parse_diagnostics_file  # noqa: E402
from aion.ssh.client import SSHError  # noqa: E402
from aion.storage import write_json as real_write_json  # noqa: E402
from aion.vendors import get_plugin  # noqa: E402

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_DAY = date(2026, 12, 30)
_TZ8 = timezone(timedelta(hours=8))
_NOW = datetime(2026, 8, 16, 23, 0, 0, tzinfo=_TZ8)
_REJECT_ERR = "% Unrecognized command found at '^' position."

_REQUIRED_DIAG_KEYS = {
    "section",
    "status",
    "inputs",
    "candidate_lines",
    "parsed_lines",
    "unknown_lines",
    "unknown_tokens",
    "declared_count",
    "parsed_count",
    "fallback_fields",
    "notes",
}


def _read_dir_txt(folder: Path) -> dict[str, str]:
    return {
        p.stem: p.read_text(encoding="utf-8")
        for p in sorted(folder.glob("*.txt"))
    }


def _read_basic_fixture(folder_name: str, mapping: dict[str, str]) -> dict[str, str]:
    folder = _FIXTURES / folder_name
    return {
        key: (folder / fname).read_text(encoding="utf-8")
        for key, fname in mapping.items()
        if (folder / fname).is_file()
    }


def _by_section(diags: list[SectionDiag]) -> dict[str, SectionDiag]:
    return {d.section: d for d in diags}


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fake_settings() -> dict[str, Any]:
    return {
        "ssh": {
            "connect_timeout": 5,
            "banner_timeout": 5,
            "auth_timeout": 5,
            "command_timeout": 5,
            "config_command_timeout": 5,
            "max_retries": 1,
            "retry_interval": 0,
            "max_more_pages": 100,
            "allow_legacy_algorithms": False,
        }
    }


class _FakeSSHClient:
    """In-memory SSH double returning canned command outputs or raising SSHError."""

    responses: dict[str, str | Exception] = {}

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def __enter__(self) -> _FakeSSHClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def run(self, command: str, *, timeout: float | None = None) -> str:
        _ = timeout
        value = self.responses.get(command, "")
        if isinstance(value, Exception):
            raise value
        return value


def _make_inventory(root: Path, device: dict[str, Any]) -> Path:
    inv_path = root / "config" / "device-inventory.json"
    _write_json(inv_path, [device])
    return inv_path


class TestSectionDiagContract(unittest.TestCase):
    def test_valid_fields_types_and_serialization(self) -> None:
        diag = SectionDiag(
            section="interfaces",
            status=DIAG_STATUS_PARSE_PARTIAL,
            inputs=("interface_status", "interface_brief"),
            candidate_lines=54,
            parsed_lines=52,
            unknown_lines=2,
            unknown_tokens=("backspace_residual", "declared_count_mismatch"),
            declared_count=54,
            parsed_count=52,
            fallback_fields=("interfaces",),
            notes=("backspace_residual_dropped", "declared_count_mismatch"),
        )
        data = diag.to_dict()
        self.assertEqual(set(data.keys()), _REQUIRED_DIAG_KEYS)
        self.assertEqual(data["section"], "interfaces")
        self.assertEqual(data["status"], "parse_partial")
        self.assertEqual(data["inputs"], ["interface_status", "interface_brief"])
        self.assertEqual(data["declared_count"], 54)
        self.assertEqual(data["parsed_count"], 52)
        self.assertEqual(data["unknown_tokens"], ["backspace_residual", "declared_count_mismatch"])
        self.assertEqual(data["fallback_fields"], ["interfaces"])
        self.assertEqual(data["notes"], ["backspace_residual_dropped", "declared_count_mismatch"])
        self.assertEqual(
            VALID_DIAG_STATUSES,
            {"ok", "field_missing", "parse_partial", "parse_failed", "not_evaluated"},
        )

    def test_rejects_invalid_status_bool_negative_and_line_bounds(self) -> None:
        with self.assertRaises(ValueError):
            SectionDiag(section="cpu", status="unknown_status")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SectionDiag(section="cpu", status=DIAG_STATUS_OK, candidate_lines=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SectionDiag(section="cpu", status=DIAG_STATUS_OK, unknown_lines=-1)
        with self.assertRaises(ValueError):
            SectionDiag(section="cpu", status=DIAG_STATUS_OK, parsed_count=False)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SectionDiag(
                section="cpu",
                status=DIAG_STATUS_OK,
                candidate_lines=1,
                parsed_lines=2,
            )
        with self.assertRaises(ValueError):
            SectionDiag(
                section="cpu",
                status=DIAG_STATUS_OK,
                candidate_lines=1,
                unknown_lines=2,
            )

    def test_privacy_rejects_free_text_and_caps_lists(self) -> None:
        for bad in (
            "192.0.2.1",
            "SITE-A-Core-01",
            "02aa-bb01-0002",
            "ESN1234567890",
            "Uplink to Finance Room 302",
            "Traceback (most recent call last): ValueError",
            "password=secret",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    SectionDiag(
                        section="logs",
                        status=DIAG_STATUS_PARSE_PARTIAL,
                        unknown_tokens=(bad,),
                    )
                with self.assertRaises(ValueError):
                    SectionDiag(
                        section="logs",
                        status=DIAG_STATUS_PARSE_PARTIAL,
                        notes=(bad,),
                    )
                with self.assertRaises(ValueError):
                    SectionDiag(
                        section="identity",
                        status=DIAG_STATUS_OK,
                        fallback_fields=(bad,),
                    )

        # Caps enforced on direct construction
        too_many_tokens = tuple(sorted(CONTROLLED_UNKNOWN_TOKENS)[: MAX_UNKNOWN_TOKENS + 1])
        self.assertGreater(len(too_many_tokens), MAX_UNKNOWN_TOKENS)
        with self.assertRaises(ValueError):
            SectionDiag(
                section="logs",
                status=DIAG_STATUS_PARSE_PARTIAL,
                unknown_tokens=too_many_tokens,
            )
        too_many_notes = tuple(sorted(CONTROLLED_DIAG_NOTES)[: MAX_NOTES + 1])
        self.assertGreater(len(too_many_notes), MAX_NOTES)
        with self.assertRaises(ValueError):
            SectionDiag(
                section="logs",
                status=DIAG_STATUS_PARSE_PARTIAL,
                notes=too_many_notes,
            )

        # build_section_diag deduplicates and caps cleanly
        capped = build_section_diag(
            section="logs",
            status=DIAG_STATUS_PARSE_PARTIAL,
            unknown_tokens=(*sorted(CONTROLLED_UNKNOWN_TOKENS), "unrecognized_log_line"),
            notes=(*sorted(CONTROLLED_DIAG_NOTES), "unrecognized_lines_present"),
        )
        self.assertEqual(len(capped.unknown_tokens), MAX_UNKNOWN_TOKENS)
        self.assertEqual(len(capped.notes), MAX_NOTES)


class TestSixParsersOnRealFixtures(unittest.TestCase):
    def test_basic_parsers_match_without_diags_and_have_expected_sections(self) -> None:
        hw_map = {
            "version": "display_version.txt",
            "esn": "display_esn.txt",
            "cpu": "display_cpu-usage.txt",
            "memory": "display_memory-usage.txt",
            "interface_brief": "display_interface_brief.txt",
        }
        h3c_map = {
            "version": "display_version.txt",
            "device_manuinfo": "display_device_manuinfo.txt",
            "cpu": "display_cpu-usage.txt",
            "memory": "display_memory.txt",
            "interface_brief": "display_interface_brief.txt",
            "brief_interface": "display_brief_interface.txt",
        }
        dp_map = {
            "version": "show_version.txt",
            "device_manuinfo": "show_device_manuinfo.txt",
            "cpu": "show_cpu-usage.txt",
            "memory": "show_memory.txt",
            "interface_brief": "show_ip_interface_brief.txt",
            "interface_status": "show_interface_status.txt",
        }
        cases = (
            ("huawei_s12700e", parse_huawei_basic, hw_map, DIAG_STATUS_OK),
            ("huawei_s5720", parse_huawei_basic, hw_map, DIAG_STATUS_FIELD_MISSING),
            ("huawei_usg9560", parse_huawei_basic, hw_map, DIAG_STATUS_OK),
            ("huawei_ac6005", parse_huawei_basic, hw_map, DIAG_STATUS_OK),
            ("h3c_s10506", parse_h3c_basic, h3c_map, DIAG_STATUS_OK),
            ("h3c_s5120ei", parse_h3c_basic, h3c_map, DIAG_STATUS_OK),
            ("dptech_adx3000", parse_dptech_basic, dp_map, DIAG_STATUS_OK),
            ("dptech_lsw6600", parse_dptech_basic, dp_map, DIAG_STATUS_OK),
        )
        for folder_name, fn, mapping, expected_id_status in cases:
            with self.subTest(folder=folder_name):
                raw = _read_basic_fixture(folder_name, mapping)
                diags: list[SectionDiag] = []
                without = fn(raw)
                with_d = fn(raw, diagnostics=diags)
                self.assertEqual(with_d, without)
                by_sec = _by_section(diags)
                self.assertEqual(
                    [d.section for d in diags],
                    ["identity", "cpu", "memory", "interfaces"],
                )
                self.assertEqual(by_sec["identity"].status, expected_id_status)
                for d in diags:
                    self.assertNotEqual(d.status, DIAG_STATUS_PARSE_FAILED)
                if folder_name == "h3c_s5120ei":
                    self.assertIn("interfaces", by_sec["interfaces"].fallback_fields)
                    self.assertIn("fallback_source_used", by_sec["interfaces"].notes)
                if folder_name == "dptech_lsw6600":
                    self.assertEqual(by_sec["interfaces"].declared_count, 54)
                    self.assertEqual(by_sec["interfaces"].parsed_count, 54)
                    self.assertEqual(by_sec["interfaces"].status, DIAG_STATUS_OK)

    def test_standard_parsers_match_without_diags_and_cover_all_fixtures(self) -> None:
        for folder in sorted(_FIXTURES.glob("*_standard")):
            with self.subTest(folder=folder.name):
                raw = _read_dir_txt(folder)
                diags: list[SectionDiag] = []
                if folder.name.startswith("huawei"):
                    if "environment" in raw and "temperature" not in raw:
                        raw["temperature"] = raw.pop("environment")
                    if folder.name == "huawei_s12700e_standard" and "stack" in raw:
                        raw["css_status"] = raw.pop("stack")
                    without = parse_huawei_standard(raw, now=_NOW)
                    with_d = parse_huawei_standard(raw, now=_NOW, diagnostics=diags)
                    expected_sections = [
                        "stack", "power", "fans", "temperature",
                        "alarms", "traps", "logs", "clock", "ntp",
                    ]
                elif folder.name.startswith("h3c"):
                    without = parse_h3c_standard(raw, now=_NOW)
                    with_d = parse_h3c_standard(raw, now=_NOW, diagnostics=diags)
                    expected_sections = [
                        "stack", "power", "fans", "temperature",
                        "alarms", "logs", "clock", "ntp",
                    ]
                else:
                    without = parse_dptech_standard(raw, now=_NOW)
                    with_d = parse_dptech_standard(raw, now=_NOW, diagnostics=diags)
                    expected_sections = [
                        "stack", "power", "fans", "temperature",
                        "alarms", "logs", "clock", "ntp",
                    ]
                self.assertEqual(with_d, without)
                self.assertEqual([d.section for d in diags], expected_sections)
                by_sec = _by_section(diags)
                for d in diags:
                    self.assertNotEqual(d.status, DIAG_STATUS_PARSE_FAILED, f"{folder.name}/{d.section}")
                if folder.name == "huawei_s5720_standard":
                    self.assertEqual(by_sec["power"].status, DIAG_STATUS_FIELD_MISSING)
                    self.assertIn("explicit_no_info", by_sec["power"].notes)
                if folder.name == "huawei_s12700e_standard":
                    self.assertEqual(by_sec["alarms"].status, DIAG_STATUS_OK)
                    self.assertIn("valid_empty_response", by_sec["alarms"].notes)
                if folder.name in ("h3c_s5120ei_standard", "h3c_s5120si_standard", "h3c_s5130s_standard"):
                    self.assertEqual(by_sec["alarms"].status, DIAG_STATUS_NOT_EVALUATED)
                    self.assertIn("cli_reject_in_raw", by_sec["alarms"].notes)
                if folder.name.startswith("dptech"):
                    self.assertEqual(by_sec["alarms"].status, DIAG_STATUS_NOT_EVALUATED)
                    self.assertIn("no_alarm_command_for_vendor", by_sec["alarms"].notes)
                if folder.name == "dptech_adx3000_standard":
                    # The real fixture has 10 corrupted lines mixed into 50 syslog lines.
                    self.assertEqual(by_sec["logs"].status, DIAG_STATUS_PARSE_PARTIAL)
                    self.assertEqual(by_sec["logs"].parsed_lines, 50)
                    self.assertEqual(by_sec["logs"].unknown_lines, 10)
                    self.assertIn("unrecognized_log_line", by_sec["logs"].unknown_tokens)

    def test_plugin_parse_forwards_diagnostics_without_mutating_output(self) -> None:
        raw = _read_basic_fixture(
            "huawei_s12700e",
            {
                "version": "display_version.txt",
                "esn": "display_esn.txt",
                "cpu": "display_cpu-usage.txt",
                "memory": "display_memory-usage.txt",
                "interface_brief": "display_interface_brief.txt",
            },
        )
        plugin = get_plugin("Huawei")
        assert plugin is not None
        diags: list[SectionDiag] = []
        business = plugin.parse("basic", raw, diagnostics=diags)
        self.assertEqual(business, parse_huawei_basic(raw))
        self.assertEqual(len(diags), 4)


class TestSpecificDiagnosticConditions(unittest.TestCase):
    def test_required_structure_mismatch_is_parse_failed_not_field_missing(self) -> None:
        hw_diags: list[SectionDiag] = []
        parse_huawei_basic(
            {
                "version": "unexpected garbage header only",
                "cpu": "no cpu percentage here",
                "memory": "no memory stats here",
                "interface_brief": "Interface PHY Protocol\n",
            },
            diagnostics=hw_diags,
        )
        by_sec = _by_section(hw_diags)
        for sec in ("identity", "cpu", "memory", "interfaces"):
            self.assertEqual(by_sec[sec].status, DIAG_STATUS_PARSE_FAILED, sec)
            self.assertIn("required_structure_missing", by_sec[sec].notes)

        # H3C foreign and unparsed alarm tables -> parse_failed
        foreign_diags: list[SectionDiag] = []
        parse_h3c_standard(
            {"alarm": "random log text without alarm header\nanother line"},
            now=_NOW,
            diagnostics=foreign_diags,
        )
        self.assertEqual(_by_section(foreign_diags)["alarms"].status, DIAG_STATUS_PARSE_FAILED)
        self.assertIn("non_table_output", _by_section(foreign_diags)["alarms"].unknown_tokens)

        unparsed_diags: list[SectionDiag] = []
        parse_h3c_standard(
            {"alarm": "Slot CPU Level Info\nnot-a-valid-alarm-row"},
            now=_NOW,
            diagnostics=unparsed_diags,
        )
        self.assertEqual(_by_section(unparsed_diags)["alarms"].status, DIAG_STATUS_PARSE_FAILED)
        self.assertIn("unparsed_table_rows", _by_section(unparsed_diags)["alarms"].unknown_tokens)

    def test_dptech_declared_port_count_mismatch_and_backspace_residuals(self) -> None:
        text = (
            "The number of ports: 54\n"
            "port-name speed inuti oututi duplex auto state VLAN description\n"
            "tengige0_0_0 1000M 1% 1% full disable up 10 port-a\n"
            "tengige0_0_1 1000M 0% 0% full disable down 10 port-b\n"
            "   \x08\x08\x08   \n"
        )
        diags: list[SectionDiag] = []
        parse_dptech_basic({"interface_status": text}, diagnostics=diags)
        iface = _by_section(diags)["interfaces"]
        self.assertEqual(iface.status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertEqual(iface.declared_count, 54)
        self.assertEqual(iface.parsed_count, 2)
        self.assertEqual(iface.unknown_lines, 1)
        self.assertIn("declared_count_mismatch", iface.unknown_tokens)
        self.assertIn("declared_count_mismatch", iface.notes)
        self.assertIn("backspace_residual", iface.unknown_tokens)
        self.assertIn("backspace_residual_dropped", iface.notes)

        # Backspace residue in DPtech standard log and environment
        std_diags: list[SectionDiag] = []
        parse_dptech_standard(
            {
                "environment": (
                    "Power:\n"
                    "Power[0] status: Normal.\n"
                    "\x08\x08\n"
                ),
                "power": "Power[0] status: Normal.\n\x08\x08\n",
                "log": (
                    "| 2026-08-16 20:00:00 | Warnings | SYSM | ok line\n"
                    "\x08\x08   \n"
                ),
            },
            now=_NOW,
            diagnostics=std_diags,
        )
        std_by = _by_section(std_diags)
        self.assertEqual(std_by["power"].status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertIn("backspace_residual", std_by["power"].unknown_tokens)
        self.assertEqual(std_by["logs"].status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertIn("backspace_residual", std_by["logs"].unknown_tokens)

    def test_huawei_and_h3c_unrecognized_lines_and_unknown_states(self) -> None:
        hw_diags: list[SectionDiag] = []
        parse_huawei_basic(
            {
                "interface_brief": (
                    "Interface PHY Protocol\n"
                    "GE0/0/1 up up\n"
                    "GE0/0/2 weirdstate bogus\n"
                )
            },
            diagnostics=hw_diags,
        )
        hw_if = _by_section(hw_diags)["interfaces"]
        self.assertEqual(hw_if.status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertEqual(hw_if.parsed_lines, 1)
        self.assertEqual(hw_if.unknown_lines, 1)
        self.assertIn("unknown_interface_state", hw_if.unknown_tokens)

        h3c_diags: list[SectionDiag] = []
        parse_h3c_standard(
            {
                "power": "Power 0 State: Normal\nMysteryPowerRow foo bar\n",
                "fan": "Fan Frame 0 State: Normal\n",
                "environment": (
                    "Slot Sensor Temperature Lower Warning Alarm Shutdown\n"
                    "0 hotspot 1 35 0 80 97 NA\n"
                    "weird sensor line\n"
                ),
            },
            now=_NOW,
            diagnostics=h3c_diags,
        )
        h3c_by = _by_section(h3c_diags)
        self.assertEqual(h3c_by["power"].status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertEqual(h3c_by["power"].unknown_lines, 1)
        self.assertIn("unrecognized_power_line", h3c_by["power"].unknown_tokens)
        self.assertEqual(h3c_by["temperature"].status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertEqual(h3c_by["temperature"].unknown_lines, 1)
        self.assertIn("unrecognized_temp_line", h3c_by["temperature"].unknown_tokens)

    def test_partial_and_unparseable_log_timestamps(self) -> None:
        # Huawei: 1 valid + 1 invalid calendar date (Feb 30)
        hw_diags: list[SectionDiag] = []
        parse_huawei_standard(
            {
                "logbuffer": (
                    "Aug 16 2026 20:00:00+08:00 HOST %%01IFPDT/4/UP: ok\n"
                    "Feb 30 2026 20:00:00+08:00 HOST %%01IFPDT/4/UP: bad date\n"
                )
            },
            now=_NOW,
            diagnostics=hw_diags,
        )
        hw_logs = _by_section(hw_diags)["logs"]
        self.assertEqual(hw_logs.status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertEqual(hw_logs.parsed_lines, 1)
        self.assertEqual(hw_logs.unknown_lines, 1)
        self.assertIn("invalid_log_timestamp", hw_logs.unknown_tokens)
        self.assertIn("partial_timestamp_parse", hw_logs.notes)

        # H3C: all timestamps unparseable -> parse_partial + timestamps_unparseable
        h3c_diags: list[SectionDiag] = []
        parse_h3c_standard(
            {"logbuffer": "%Feb 30 12:00:00:000 2026 HOST %%10IFNET/3/UP: bad\n"},
            now=_NOW,
            diagnostics=h3c_diags,
        )
        h3c_logs = _by_section(h3c_diags)["logs"]
        self.assertEqual(h3c_logs.status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertIn("invalid_log_timestamp", h3c_logs.unknown_tokens)
        self.assertIn("timestamps_unparseable", h3c_logs.notes)

        # DPtech: body lines with no timestamp at all -> parse_failed
        dp_diags: list[SectionDiag] = []
        parse_dptech_standard(
            {"log": "completely unstructured line one\nunstructured line two\n"},
            now=_NOW,
            diagnostics=dp_diags,
        )
        dp_logs = _by_section(dp_diags)["logs"]
        self.assertEqual(dp_logs.status, DIAG_STATUS_PARSE_FAILED)
        self.assertIn("unrecognized_log_line", dp_logs.unknown_tokens)

    def test_fallback_field_names_recorded_without_values(self) -> None:
        # Huawei temperature fallback from health + ntp fallback from ntp_service
        hw_raw = {
            "health": (
                "Slot Card Sensor Status Current(C) Lower(C) Lower Upper(C) Upper\n"
                "6 - 1 Normal 36 0 3 68 66\n"
            ),
            "ntp_service": "clock status: synchronized\nclock stratum: 4\n",
        }
        hw_diags: list[SectionDiag] = []
        parse_huawei_standard(hw_raw, now=_NOW, diagnostics=hw_diags)
        hw_by = _by_section(hw_diags)
        self.assertIn("temperature", hw_by["temperature"].fallback_fields)
        self.assertIn("fallback_source_used", hw_by["temperature"].notes)
        self.assertIn("ntp", hw_by["ntp"].fallback_fields)

        # H3C power_supply fallback + memory ratio derivation fallback
        h3c_std: list[SectionDiag] = []
        parse_h3c_standard(
            {"power_supply": "Power 1 State: Normal\n"},
            now=_NOW,
            diagnostics=h3c_std,
        )
        self.assertIn("power", _by_section(h3c_std)["power"].fallback_fields)

        h3c_basic: list[SectionDiag] = []
        parse_h3c_basic(
            {
                "memory": (
                    "System Total Memory(bytes): 1000\n"
                    "Total Used Memory(bytes): 400\n"
                )
            },
            diagnostics=h3c_basic,
        )
        self.assertIn("memory_using_percent", _by_section(h3c_basic)["memory"].fallback_fields)

        # DPtech power/fan fallback from environment
        dp_std: list[SectionDiag] = []
        env_text = (_FIXTURES / "dptech_lsw6600_standard" / "environment.txt").read_text(encoding="utf-8")
        parse_dptech_standard({"environment": env_text}, now=_NOW, diagnostics=dp_std)
        dp_by = _by_section(dp_std)
        self.assertIn("power", dp_by["power"].fallback_fields)
        self.assertEqual(dp_by["power"].unknown_lines, 0)
        self.assertIn("fans", dp_by["fans"].fallback_fields)
        self.assertEqual(dp_by["fans"].unknown_lines, 0)
        self.assertEqual(dp_by["temperature"].unknown_lines, 0)

    def test_has_no_info_notice_matches_exact_kind_only(self) -> None:
        only_power_notice = "Info: There is no power information.\n"
        self.assertTrue(has_no_info_notice(only_power_notice, kind="power"))
        self.assertFalse(has_no_info_notice(only_power_notice, kind="fan"))
        self.assertFalse(has_no_info_notice(only_power_notice, kind="temperature"))

        # DPtech environment with ONLY a power no-info notice:
        # business output keeps env_source() behavior unchanged, while diagnostics
        # mark only power as explicit_no_info / field_missing.
        raw_only_notice = {"environment": only_power_notice}
        diags_only: list[SectionDiag] = []
        business_without = parse_dptech_standard(raw_only_notice, now=_NOW)
        business_with = parse_dptech_standard(raw_only_notice, now=_NOW, diagnostics=diags_only)
        self.assertEqual(business_with, business_without)
        self.assertIsNone(business_with["environment"]["power"]["source"])
        self.assertIsNone(business_with["environment"]["fans"]["source"])
        self.assertIsNone(business_with["environment"]["temperature"]["source"])

        by_only = _by_section(diags_only)
        self.assertEqual(by_only["power"].status, DIAG_STATUS_FIELD_MISSING)
        self.assertIn("explicit_no_info", by_only["power"].notes)
        for sec in ("fans", "temperature"):
            self.assertNotEqual(by_only[sec].status, DIAG_STATUS_FIELD_MISSING, sec)
            self.assertNotIn("explicit_no_info", by_only[sec].notes, sec)
            self.assertEqual(by_only[sec].status, DIAG_STATUS_PARSE_FAILED, sec)

        # Mixed DPtech environment: power subsection has no-info notice,
        # while fan and temperature subsections carry real rows.
        mixed_env = (
            "Temperature(Celsius):\n"
            "Slot ID   Board Name Board Temperature    CPU Temperature    Switch-chip Temperature\n"
            "0 DP1GEXM 33 36 41\n"
            "\n"
            "Fan:\n"
            "Fan[0] status: Normal Fan gear: Low. Fan speed(R/min): 3132~3828.\n"
            "\n"
            "Power:\n"
            "Info: There is no power information.\n"
        )
        diags_mixed: list[SectionDiag] = []
        parse_dptech_standard({"environment": mixed_env}, now=_NOW, diagnostics=diags_mixed)
        by_mixed = _by_section(diags_mixed)
        self.assertEqual(by_mixed["power"].status, DIAG_STATUS_FIELD_MISSING)
        self.assertIn("explicit_no_info", by_mixed["power"].notes)
        self.assertEqual(by_mixed["fans"].status, DIAG_STATUS_OK)
        self.assertNotIn("explicit_no_info", by_mixed["fans"].notes)
        self.assertEqual(by_mixed["temperature"].status, DIAG_STATUS_OK)
        self.assertNotIn("explicit_no_info", by_mixed["temperature"].notes)

    def test_basic_identity_line_counts_follow_line_semantics(self) -> None:
        # Huawei: 2 matched version lines (extracting 3 fields) + 2 ESN lines
        hw_ver = (
            "VRP (R) software, Version 5.170 (S12700E V200R019C10SPC500)\n"
            "HUAWEI S12700E-8 Routing Switch uptime is 10 weeks, 2 days\n"
        )
        hw_esn = (
            "ESN of chassis 1: 21020000000000000001\n"
            "ESN of chassis 2: 21020000000000000002\n"
        )
        hw_with_esn: list[SectionDiag] = []
        parse_huawei_basic({"version": hw_ver, "esn": hw_esn}, diagnostics=hw_with_esn)
        id_hw = _by_section(hw_with_esn)["identity"]
        self.assertEqual(id_hw.status, DIAG_STATUS_OK)
        self.assertEqual(id_hw.parsed_lines, 4)
        self.assertEqual(id_hw.candidate_lines, 4)
        self.assertEqual(id_hw.unknown_lines, 0)
        self.assertEqual(id_hw.parsed_count, 4)

        hw_no_esn: list[SectionDiag] = []
        parse_huawei_basic({"version": hw_ver}, diagnostics=hw_no_esn)
        id_hw_no_esn = _by_section(hw_no_esn)["identity"]
        self.assertEqual(id_hw_no_esn.status, DIAG_STATUS_FIELD_MISSING)
        self.assertEqual(id_hw_no_esn.parsed_lines, 2)
        self.assertEqual(id_hw_no_esn.candidate_lines, 2)
        self.assertEqual(id_hw_no_esn.unknown_lines, 0)
        self.assertEqual(id_hw_no_esn.parsed_count, 3)

        # H3C: 2 matched version lines (extracting 3 fields) +/- 2 manuinfo KV lines
        h3c_ver = (
            "H3C Comware Software, Version 7.1.070, Release 7557P01\n"
            "H3C S10506 uptime is 42 weeks, 3 days\n"
        )
        h3c_manu = (
            "DEVICE_NAME          : S10506\n"
            "DEVICE_SERIAL_NUMBER : 21023500000000000011\n"
        )
        h3c_no_manu: list[SectionDiag] = []
        parse_h3c_basic({"version": h3c_ver}, diagnostics=h3c_no_manu)
        id_h3c_no_manu = _by_section(h3c_no_manu)["identity"]
        self.assertEqual(id_h3c_no_manu.status, DIAG_STATUS_FIELD_MISSING)
        self.assertEqual(id_h3c_no_manu.parsed_lines, 2)
        self.assertEqual(id_h3c_no_manu.candidate_lines, 2)
        self.assertEqual(id_h3c_no_manu.unknown_lines, 0)
        self.assertEqual(id_h3c_no_manu.parsed_count, 3)

        h3c_with_manu: list[SectionDiag] = []
        parse_h3c_basic({"version": h3c_ver, "device_manuinfo": h3c_manu}, diagnostics=h3c_with_manu)
        id_h3c = _by_section(h3c_with_manu)["identity"]
        self.assertEqual(id_h3c.status, DIAG_STATUS_OK)
        self.assertEqual(id_h3c.parsed_lines, 4)
        self.assertEqual(id_h3c.candidate_lines, 4)
        self.assertEqual(id_h3c.unknown_lines, 0)
        self.assertEqual(id_h3c.parsed_count, 4)

        # DPtech: leading-space Uptime line triggers model fallback from device_manuinfo;
        # device_name line must NOT be double-counted in parsed_lines (2 + 2 = 4, not 5).
        dp_ver = (
            " Software Release B311CM006D010P25PATCH34\n"
            " ADX3000-TS-XI Uptime is 51 week(s), 4 day(s)\n"
        )
        dp_manu = (
            "device_name:ADX3000-TS-XI\n"
            "device_serial_number:020500000000000001\n"
        )
        dp_diags: list[SectionDiag] = []
        parse_dptech_basic({"version": dp_ver, "device_manuinfo": dp_manu}, diagnostics=dp_diags)
        id_dp = _by_section(dp_diags)["identity"]
        self.assertEqual(id_dp.status, DIAG_STATUS_OK)
        self.assertEqual(id_dp.parsed_lines, 4)
        self.assertEqual(id_dp.candidate_lines, 4)
        self.assertEqual(id_dp.unknown_lines, 0)
        self.assertEqual(id_dp.parsed_count, 4)
        self.assertIn("model", id_dp.fallback_fields)
        self.assertIn("uptime", id_dp.fallback_fields)

        # Garbage multi-line version counts actual non-blank data lines as unknown_lines
        garbage_ver = "unexpected line one\nunexpected line two\n"
        for name, fn in (
            ("huawei", parse_huawei_basic),
            ("h3c", parse_h3c_basic),
            ("dptech", parse_dptech_basic),
        ):
            with self.subTest(vendor=name):
                bad_diags: list[SectionDiag] = []
                fn({"version": garbage_ver}, diagnostics=bad_diags)
                bad_id = _by_section(bad_diags)["identity"]
                self.assertEqual(bad_id.status, DIAG_STATUS_PARSE_FAILED)
                self.assertEqual(bad_id.parsed_lines, 0)
                self.assertEqual(bad_id.unknown_lines, 2)
                self.assertEqual(bad_id.candidate_lines, 2)
                self.assertEqual(bad_id.parsed_count, 0)


class TestUpstreamReconciliationAndSidecar(unittest.TestCase):
    def test_reconcile_upstream_states_never_become_parse_failed(self) -> None:
        raw_diags = [
            SectionDiag(
                section="cpu",
                status=DIAG_STATUS_PARSE_FAILED,
                inputs=("cpu",),
                candidate_lines=1,
                parsed_lines=0,
                unknown_lines=1,
                unknown_tokens=("unrecognized_cpu_line",),
                notes=("required_structure_missing",),
            ),
            SectionDiag(
                section="alarms",
                status=DIAG_STATUS_NOT_EVALUATED,
                inputs=("alarm",),
                notes=("cli_reject_in_raw",),
            ),
            SectionDiag(
                section="temperature",
                status=DIAG_STATUS_NOT_EVALUATED,
                inputs=("temperature",),
                notes=("cli_reject_in_raw",),
            ),
            SectionDiag(
                section="memory",
                status=DIAG_STATUS_NOT_EVALUATED,
                inputs=("memory",),
            ),
            SectionDiag(
                section="interfaces",
                status=DIAG_STATUS_OK,
                inputs=("interface_brief",),
                candidate_lines=10,
                parsed_lines=10,
                parsed_count=10,
            ),
        ]
        metas = [
            {"name": "cpu", "ok": False, "rejected": False, "truncated": False},
            {
                "name": "alarm",
                "ok": False,
                "rejected": True,
                "unsupported": True,
                "reject_status": "confirmed_unsupported",
            },
            {
                "name": "temperature",
                "ok": False,
                "rejected": True,
                "unsupported": False,
                "reject_status": "rejected_unconfirmed",
            },
            {"name": "interface_brief", "ok": True, "nonblank": True, "truncated": True},
        ]
        by_sec = _by_section(reconcile_section_diagnostics(raw_diags, metas))
        self.assertEqual(by_sec["cpu"].status, DIAG_STATUS_NOT_EVALUATED)
        self.assertIn("upstream_command_failed", by_sec["cpu"].notes)
        self.assertEqual(by_sec["alarms"].status, DIAG_STATUS_NOT_EVALUATED)
        self.assertIn("upstream_confirmed_unsupported", by_sec["alarms"].notes)
        self.assertEqual(by_sec["temperature"].status, DIAG_STATUS_NOT_EVALUATED)
        self.assertIn("upstream_rejected_unconfirmed", by_sec["temperature"].notes)
        self.assertEqual(by_sec["memory"].status, DIAG_STATUS_NOT_EVALUATED)
        self.assertIn("upstream_not_collected", by_sec["memory"].notes)
        self.assertEqual(by_sec["interfaces"].status, DIAG_STATUS_PARSE_PARTIAL)
        self.assertIn("upstream_truncated", by_sec["interfaces"].notes)

    def test_collect_one_writes_isolated_sidecars_and_attributes_rejects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            device = {
                "id": "dev-ei",
                "hostname": "SITE-A-Access-S5120-01",
                "management_ip": "192.0.2.21",
                "vendor": "H3C",
                "device_type": "switch",
                "model": "S5120-28C-EI",
                "role": "access",
                "site": "SITE-A",
                "enabled": True,
                "username": "readonly",
                "ssh_port": 22,
                "ssh_key": "readonly_rsa",
            }
            inv_path = _make_inventory(root, device)
            ei_basic = _FIXTURES / "h3c_s5120ei"
            ei_std = _FIXTURES / "h3c_s5120ei_standard"
            _FakeSSHClient.responses = {
                "display version": (ei_basic / "display_version.txt").read_text(encoding="utf-8"),
                "display device manuinfo": (ei_basic / "display_device_manuinfo.txt").read_text(encoding="utf-8"),
                "display cpu-usage": (ei_basic / "display_cpu-usage.txt").read_text(encoding="utf-8"),
                "display memory": (ei_basic / "display_memory.txt").read_text(encoding="utf-8"),
                "display interface brief": (ei_basic / "display_interface_brief.txt").read_text(encoding="utf-8"),
                "display brief interface": (ei_basic / "display_brief_interface.txt").read_text(encoding="utf-8"),
                "display current-configuration": "# synthetic config\n",
                "display power": (ei_std / "power.txt").read_text(encoding="utf-8"),
                "display fan": (ei_std / "fan.txt").read_text(encoding="utf-8"),
                "display environment": (ei_std / "environment.txt").read_text(encoding="utf-8"),
                "display alarm": _REJECT_ERR,
                "display logbuffer size 50": SSHError("timeout"),
            }
            with (
                patch("aion.collect.SSHClient", _FakeSSHClient),
                patch("aion.collect.resolve_device_ssh_key", return_value=root / "fake_key"),
            ):
                basic_res = collect_one(
                    "dev-ei",
                    profile="basic",
                    inventory_path=inv_path,
                    settings=_fake_settings(),
                    day=_DAY,
                    project_root=root,
                )
                std_res = collect_one(
                    "dev-ei",
                    profile="standard",
                    inventory_path=inv_path,
                    settings=_fake_settings(),
                    day=_DAY,
                    project_root=root,
                )

            self.assertTrue(basic_res.success)
            self.assertTrue(std_res.success)
            basic_path = parse_diagnostics_file("dev-ei", "basic", _DAY, root)
            std_path = parse_diagnostics_file("dev-ei", "standard", _DAY, root)
            self.assertTrue(basic_path.is_file())
            self.assertTrue(std_path.is_file())
            self.assertEqual(list(basic_path.parent.glob("*.tmp")), [])

            basic_doc = json.loads(basic_path.read_text(encoding="utf-8"))
            std_doc = json.loads(std_path.read_text(encoding="utf-8"))
            self.assertEqual(basic_doc["schema_version"], DIAG_SCHEMA_VERSION)
            self.assertEqual(basic_doc["profile"], "basic")
            self.assertEqual(std_doc["profile"], "standard")

            # Identity records hostname inventory fallback without downgrading ok
            basic_by = {s["section"]: s for s in basic_doc["sections"]}
            self.assertEqual(basic_by["identity"]["status"], "ok")
            self.assertIn("hostname", basic_by["identity"]["fallback_fields"])
            self.assertIn("inventory_fallback", basic_by["identity"]["notes"])

            # Confirmed unsupported alarm & SSH-failed logbuffer are not_evaluated
            std_by = {s["section"]: s for s in std_doc["sections"]}
            self.assertEqual(std_by["alarms"]["status"], "not_evaluated")
            self.assertIn("upstream_confirmed_unsupported", std_by["alarms"]["notes"])
            self.assertEqual(std_by["logs"]["status"], "not_evaluated")
            self.assertIn("upstream_command_failed", std_by["logs"]["notes"])

            # Business JSONs contain zero diagnostic fields
            for biz_name in ("identity.json", "resources.json", "interfaces.json", "alarms.json"):
                biz = json.loads((basic_path.parent / biz_name).read_text(encoding="utf-8"))
                self.assertNotIn("diagnostics", biz)
                self.assertNotIn("parse_diagnostics", biz)
                self.assertNotIn("unknown_tokens", biz)

    def test_sidecar_write_failure_does_not_fail_business_collection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            device = {
                "id": "dev-hw",
                "hostname": "SITE-A-Core-S12700E-01",
                "management_ip": "192.0.2.10",
                "vendor": "Huawei",
                "device_type": "switch",
                "model": "S12700E-8",
                "role": "core",
                "site": "SITE-A",
                "enabled": True,
                "username": "readonly",
                "ssh_port": 22,
                "ssh_key": "readonly_rsa",
            }
            inv_path = _make_inventory(root, device)
            hw_dir = _FIXTURES / "huawei_s12700e"
            _FakeSSHClient.responses = {
                "display version": (hw_dir / "display_version.txt").read_text(encoding="utf-8"),
                "display esn": (hw_dir / "display_esn.txt").read_text(encoding="utf-8"),
                "display cpu-usage": (hw_dir / "display_cpu-usage.txt").read_text(encoding="utf-8"),
                "display memory-usage": (hw_dir / "display_memory-usage.txt").read_text(encoding="utf-8"),
                "display interface brief": (hw_dir / "display_interface_brief.txt").read_text(encoding="utf-8"),
                "display current-configuration": "# synthetic config\n",
            }

            def _fail_sidecar(path: Path, data: Any, *, indent: int = 2) -> Path:
                if path.name.startswith("parse_diagnostics_"):
                    raise OSError("disk full simulated")
                return real_write_json(path, data, indent=indent)

            with (
                patch("aion.collect.SSHClient", _FakeSSHClient),
                patch("aion.collect.resolve_device_ssh_key", return_value=root / "fake_key"),
                patch("aion.collect.write_json", side_effect=_fail_sidecar),
            ):
                res = collect_one(
                    "dev-hw",
                    profile="basic",
                    inventory_path=inv_path,
                    settings=_fake_settings(),
                    day=_DAY,
                    project_root=root,
                )

            self.assertTrue(res.success)
            self.assertEqual(res.exit_hint, 0)
            dev_dir = root / "data" / _DAY.isoformat() / "dev-hw"
            self.assertTrue((dev_dir / "identity.json").is_file())
            self.assertTrue((dev_dir / "meta_basic.json").is_file())
            self.assertFalse((dev_dir / "parse_diagnostics_basic.json").exists())

    def test_demo_sanitizer_preserves_controlled_diag_and_strips_bad_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src"
            out = base / "demo"
            _write_json(
                src / "docs" / "device-inventory.json",
                [
                    {
                        "id": "dev-01",
                        "hostname": "HQ-Core-Real",
                        "management_ip": "172.16.10.1",
                        "vendor": "H3C",
                        "model": "S5120-28C-EI",
                        "role": "access",
                        "site": "HQ",
                        "enabled": True,
                        "notes": "private rack note must be dropped",
                    }
                ],
            )
            diag_path = src / "data" / _DAY.isoformat() / "dev-01" / "parse_diagnostics_standard.json"
            _write_json(
                diag_path,
                {
                    "schema_version": 1,
                    "device_id": "dev-01",
                    "vendor": "H3C",
                    "profile": "standard",
                    "collection_date": _DAY.isoformat(),
                    "sections": [
                        {
                            "section": "alarms",
                            "status": "not_evaluated",
                            "inputs": ["alarm"],
                            "candidate_lines": 0,
                            "parsed_lines": 0,
                            "unknown_lines": 0,
                            "unknown_tokens": ["unrecognized_alarm_line", "HQ-Core-Real", "172.16.10.1"],
                            "declared_count": None,
                            "parsed_count": None,
                            "fallback_fields": ["hostname", "bad-free-text!"],
                            "notes": ["upstream_confirmed_unsupported", "secret free text"],
                        }
                    ],
                },
            )
            report = build_demo_dataset(src, out, days=None, rebuild_index=False)
            self.assertEqual(report.leaks, [])
            sanitized_inv = json.loads((out / "docs" / "device-inventory.json").read_text(encoding="utf-8"))
            self.assertNotIn("notes", sanitized_inv[0])

            sanitized_diag = json.loads(
                (out / "data" / _DAY.isoformat() / "dev-01" / "parse_diagnostics_standard.json").read_text(
                    encoding="utf-8"
                )
            )
            sec = sanitized_diag["sections"][0]
            self.assertEqual(sec["unknown_tokens"], ["unrecognized_alarm_line"])
            self.assertEqual(sec["fallback_fields"], ["hostname"])
            self.assertEqual(sec["notes"], ["upstream_confirmed_unsupported"])


if __name__ == "__main__":
    unittest.main()
