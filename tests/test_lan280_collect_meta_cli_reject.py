"""LAN-280 tests: collect metadata enrichment, unified CLI reject attribution,
failure stage attribution, identity field_sources, and legacy meta compatibility.

Uses isolated temporary directories and existing sanitized fixtures only —
never touches real devices, probe scripts, production paths, or Task Scheduler.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis import analyze_day, load_day  # noqa: E402
from aion.analysis.load_day import collect_parse_warnings  # noqa: E402
from aion.cli_reject import (  # noqa: E402
    CLI_REJECT_BODY_MAX,
    cli_rejected_message,
    is_cli_rejected,
    paging_disable_rejected,
)
from aion.cockpit.deck import assemble_device_dossier, assemble_fleet  # noqa: E402
from aion.collect import (  # noqa: E402
    IDENTITY_SOURCE_DEVICE,
    IDENTITY_SOURCE_INVENTORY,
    IDENTITY_SOURCE_MISSING,
    REJECT_STATUS_CONFIRMED_UNSUPPORTED,
    REJECT_STATUS_UNCONFIRMED,
    STAGE_ERROR_IO,
    STAGE_ERROR_PARSE,
    STAGE_ERROR_SSH,
    _IDLE_TIMEOUT_RAW_CAP_BYTES,  # pyright: ignore[reportPrivateUsage]
    _recorded_software_version,  # pyright: ignore[reportPrivateUsage]
    collect_one,
)
from aion.parsers.dptech_basic import parse_dptech_basic  # noqa: E402
from aion.parsers.h3c_basic import parse_h3c_basic  # noqa: E402
from aion.parsers.huawei_standard import parse_huawei_standard  # noqa: E402
from aion.ssh.client import SSHError  # noqa: E402

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_DAY = date(2026, 12, 30)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _read_fixture(folder: str, filename: str) -> str:
    return (_FIXTURES / folder / filename).read_text(encoding="utf-8")


def _device(
    device_id: str,
    *,
    vendor: str,
    model: str | None = None,
    device_type: str = "switch",
    hostname: str | None = "SITE-A-SW-01",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": device_id,
        "hostname": hostname,
        "management_ip": "192.0.2.10",
        "vendor": vendor,
        "device_type": device_type,
        "role": "access",
        "site": "SITE-A",
        "enabled": True,
        "username": "readonly",
        "ssh_port": 22,
        "ssh_key": "readonly_rsa",
    }
    if model is not None:
        row["model"] = model
    if extra:
        row.update(extra)
    return row


def _run_collect(
    device: dict[str, Any],
    *,
    profile: str,
    outputs: Mapping[str, str | Exception],
    day: date = _DAY,
    existing_identity: dict[str, Any] | None = None,
    connect_error: Exception | None = None,
) -> tuple[Path, Any]:
    work = Path(tempfile.mkdtemp())
    inv = work / "inventory.json"
    _write_json(inv, [device])
    _write_json(work / "docs" / "device-inventory.json", [device])
    key = work / "readonly_rsa"
    key.write_text("dummy", encoding="utf-8")
    if existing_identity is not None:
        _write_json(
            work / "data" / day.isoformat() / str(device["id"]) / "identity.json",
            existing_identity,
        )

    class _FakeClient:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def __enter__(self) -> "_FakeClient":
            if connect_error is not None:
                raise connect_error
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

        def run(self, command: str, timeout: float | None = None) -> str:
            _ = timeout
            reply = outputs.get(command, "")
            if isinstance(reply, Exception):
                raise reply
            return reply

    with (
        patch("aion.collect.SSHClient", _FakeClient),
        patch("aion.collect.resolve_device_ssh_key", return_value=key),
    ):
        result = collect_one(
            str(device["id"]),
            profile=profile,
            inventory_path=inv,
            settings={"ssh": {}},
            day=day,
            project_root=work,
        )
    return work, result


def _load_script(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"_lan280_{path.stem}", str(path))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TestUnifiedCliReject(unittest.TestCase):
    """Category B: unified CLI reject detection across all vendors, parsers, and probes."""

    def test_three_vendors_english_and_chinese_rejects_match_consistently(self) -> None:
        samples = (
            # Huawei
            " ^\nError: Unrecognized command found at '^' position.\n",
            " ^\nError:Too many parameters found at '^' position.\n",
            " ^\nError: Wrong parameter found at '^' position.\n",
            " ^\nError: Incomplete command found at '^' position.\n",
            " ^\nError: Ambiguous command found at '^' position.\n",
            " ^\nError: Invalid input detected at '^' marker.\n",
            # H3C
            "           ^\n % Unrecognized command found at '^' position.\n",
            " % Wrong parameter found at '^' position.\n",
            " % Incomplete command found at '^' position.\n",
            " % Incomplete command\n",
            " % Ambiguous command found at '^' position.\n",
            " % Too many parameters found at '^' position.\n",
            " % Error: Invalid input detected at '^' marker.\n",
            # DPtech
            "% Unknown command.\n",
            "% Invalid command.\n",
            "% Command not found.\n",
            "% Error: Unknown command.\n",
            # Chinese variants
            "错误：无法识别的命令\n",
            "% 未知命令。\n",
            "错误: 不完整的命令\n",
            "% 命令不完整\n",
            "% 错误的参数\n",
            "Error: 参数错误\n",
            "% 无效命令\n",
        )
        for sample in samples:
            with self.subTest(sample=sample):
                msg = cli_rejected_message(sample)
                self.assertIsNotNone(msg)
                self.assertTrue(is_cli_rejected(sample))
                assert msg is not None
                self.assertLessEqual(len(msg), 200)
                self.assertNotIn("\n", msg)

    def test_normal_empty_logs_tables_and_similar_words_are_not_rejected(self) -> None:
        non_rejects = (
            "",
            "   \n\t\n",
            "No alarm information.\n",
            "Info: No active alarm.\n",
            "Info: something invalid here\n",
            "Error: link down on GigabitEthernet0/0/1\n",
            "Error count: 0\nInvalid packets: 0\n",
            # Logs mentioning reject words must NOT be misclassified as CLI reject
            "Aug 14 2026 10:00:00+08:00 SW1 %%01SHELL/4/CMD: unrecognized command entered\n",
            "%Aug 14 08:43:20:084 2026 H3C-SW SHELL/5/CMD: wrong parameter from user\n",
            "| 2026-08-15 00:04:01 | Notifications | SYSM | Unknown command tried |\n",
            # Short config / interface table snippets mentioning reject words
            "interface GigabitEthernet0/0/1\n description unrecognized command lab\n",
            "Interface   PHY  Protocol  InErrors  OutErrors\nGE1/0/1     up   up        0         0\n",
            # Multi-line output exceeding CLI_REJECT_MAX_LINES even if under body cap
            "\n".join(
                [
                    "line 1",
                    "line 2",
                    "line 3",
                    "line 4",
                    "line 5",
                    "line 6",
                    "Unknown command",
                ]
            ),
            # Long output exceeding CLI_REJECT_BODY_MAX
            "x" * (CLI_REJECT_BODY_MAX + 5) + "\n% Unknown command.\n",
        )
        for sample in non_rejects:
            with self.subTest(sample=sample[:60]):
                self.assertIsNone(cli_rejected_message(sample))
                self.assertFalse(is_cli_rejected(sample))

    def test_paging_disable_keeps_broader_rule_distinct_from_collect(self) -> None:
        # Bare "invalid" and "% error" remain paging-only, never collect rejects.
        self.assertIsNone(cli_rejected_message("Invalid parameter\n"))
        self.assertTrue(paging_disable_rejected("Invalid parameter\n"))
        self.assertIsNone(cli_rejected_message("% Error: permission denied\n"))
        self.assertTrue(paging_disable_rejected("% Error: permission denied\n"))
        self.assertFalse(paging_disable_rejected(""))
        self.assertFalse(paging_disable_rejected("Info: Current terminal screen-length is 0.\n"))

    def test_parsers_use_unified_cli_reject(self) -> None:
        # H3C basic falls back cleanly when primary interface command is rejected
        h3c_brief = _read_fixture("h3c_s5120ei", "display_brief_interface.txt")
        parsed_h3c = parse_h3c_basic(
            {
                "interface_brief": "% Unknown command.\n",
                "brief_interface": h3c_brief,
            }
        )
        self.assertGreater(parsed_h3c["interfaces"]["total"], 0)
        # DPtech basic ignores rejected cpu/memory/interface outputs consistently
        parsed_dp = parse_dptech_basic(
            {
                "cpu": "% Unknown command.\n",
                "memory": "% Command not found.\n",
                "interface_status": "错误：无法识别的命令\n",
                "interface_brief": _read_fixture("dptech_adx3000", "show_ip_interface_brief.txt"),
            }
        )
        self.assertIsNone(parsed_dp["resources"]["cpu"]["system_cpu_usage_percent"])
        self.assertIsNone(parsed_dp["resources"]["memory"]["memory_using_percent"])
        self.assertGreater(parsed_dp["interfaces"]["total"], 0)
        # Huawei standard active alarms ignores CLI reject responses
        parsed_hw = parse_huawei_standard(
            {"alarm_active": "% Unknown command.\n"}
        )
        self.assertEqual(parsed_hw["alarms"]["active_count"], 0)

    def test_probe_scripts_delegate_to_shared_cli_reject(self) -> None:
        for script_name in (
            "probe_huawei_standard.py",
            "probe_h3c_standard.py",
            "probe_dptech_standard.py",
            "probe_dptech_adx_standard.py",
        ):
            with self.subTest(script=script_name):
                mod = _load_script(_ROOT / "scripts" / script_name)
                self.assertIs(mod.cli_rejected_message, cli_rejected_message)
                self.assertEqual(mod._classify("% Unknown command.\n")[0], "reject")
                self.assertEqual(mod._classify("No alarm information.\n")[0], "success")


class TestCollectMetadataEnhancement(unittest.TestCase):
    """Category A: command metadata across vendors, profiles, timing, line count, and truncation."""

    def test_huawei_h3c_dptech_basic_and_standard_metadata_and_sections(self) -> None:
        cases = (
            (
                "Huawei",
                "switch",
                "S12700E-8",
                "basic",
                {
                    "display version": _read_fixture("huawei_ac6005", "display_version.txt"),
                    "display esn": _read_fixture("huawei_ac6005", "display_esn.txt"),
                    "display cpu-usage": _read_fixture("huawei_ac6005", "display_cpu-usage.txt"),
                    "display memory-usage": _read_fixture("huawei_ac6005", "display_memory-usage.txt"),
                    "display interface brief": _read_fixture("huawei_ac6005", "display_interface_brief.txt"),
                    "display current-configuration": "sysname SITE-A-SW-01\nreturn\n",
                },
                {
                    "version": ("identity", ["identity"]),
                    "esn": ("identity", ["identity"]),
                    "cpu": ("cpu", ["cpu"]),
                    "memory": ("memory", ["memory"]),
                    "interface_brief": ("interfaces", ["interfaces"]),
                    "current_configuration": ("config_backup", ["config_backup"]),
                },
            ),
            (
                "H3C",
                "switch",
                "S10506",
                "basic",
                {
                    "display version": _read_fixture("h3c_s10506", "display_version.txt"),
                    "display device manuinfo": _read_fixture("h3c_s10506", "display_device_manuinfo.txt"),
                    "display cpu-usage": _read_fixture("h3c_s10506", "display_cpu-usage.txt"),
                    "display memory": _read_fixture("h3c_s10506", "display_memory.txt"),
                    "display interface brief": _read_fixture("h3c_s10506", "display_interface_brief.txt"),
                    "display brief interface": "% Wrong parameter found at '^' position.\n",
                    "display current-configuration": "sysname SITE-A-SW-01\nreturn\n",
                },
                {
                    "version": ("identity", ["identity"]),
                    "device_manuinfo": ("identity", ["identity"]),
                    "cpu": ("cpu", ["cpu"]),
                    "memory": ("memory", ["memory"]),
                    "interface_brief": ("interfaces", ["interfaces"]),
                    "brief_interface": ("interfaces", ["interfaces"]),
                    "current_configuration": ("config_backup", ["config_backup"]),
                },
            ),
            (
                "DPtech",
                "switch",
                "LSW6600",
                "basic",
                {
                    "show version": _read_fixture("dptech_lsw6600", "show_version.txt"),
                    "show device manuinfo": _read_fixture("dptech_lsw6600", "show_device_manuinfo.txt"),
                    "show cpu-usage": _read_fixture("dptech_lsw6600", "show_cpu-usage.txt"),
                    "show memory": _read_fixture("dptech_lsw6600", "show_memory.txt"),
                    "show ip interface brief": _read_fixture("dptech_lsw6600", "show_ip_interface_brief.txt"),
                    "show interface status": _read_fixture("dptech_lsw6600", "show_interface_status.txt"),
                    "show running-config": "hostname SITE-A-SW-01\nend\n",
                },
                {
                    "version": ("identity", ["identity"]),
                    "device_manuinfo": ("identity", ["identity"]),
                    "cpu": ("cpu", ["cpu"]),
                    "memory": ("memory", ["memory"]),
                    "interface_brief": ("interfaces", ["interfaces"]),
                    "interface_status": ("interfaces", ["interfaces"]),
                    "current_configuration": ("config_backup", ["config_backup"]),
                },
            ),
            (
                "Huawei",
                "switch",
                "S12700E-8",
                "standard",
                {
                    "display device": "Slot 1 Normal\n",
                    "display css status": _read_fixture("huawei_s12700e_standard", "stack.txt"),
                    "display power": _read_fixture("huawei_s12700e_standard", "power.txt"),
                    "display fan": _read_fixture("huawei_s12700e_standard", "fan.txt"),
                    "display temperature all": _read_fixture("huawei_s12700e_standard", "environment.txt"),
                    "display alarm active": "",
                    "display clock": _read_fixture("huawei_s12700e_standard", "clock.txt"),
                    "display ntp status": _read_fixture("huawei_s12700e_standard", "ntp.txt"),
                },
                {
                    "device": (None, []),
                    "stack": ("stack", ["stack"]),
                    "css_status": ("stack", ["stack"]),
                    "power": ("power", ["power"]),
                    "fan": ("fans", ["fans"]),
                    "environment": (None, []),
                    "temperature": ("temperature", ["temperature"]),
                    "health": ("temperature", ["temperature"]),
                    "alarm_active": ("alarms", ["alarms"]),
                    "trapbuffer": ("traps", ["traps"]),
                    "logbuffer": ("logs", ["logs"]),
                    "clock": ("clock", ["clock"]),
                    "ntp": ("ntp", ["ntp"]),
                    "ntp_service": ("ntp", ["ntp"]),
                },
            ),
            (
                "H3C",
                "switch",
                "S10506",
                "standard",
                {
                    "display device": _read_fixture("h3c_s10506_standard", "device.txt"),
                    "display irf configuration": _read_fixture("h3c_s10506_standard", "irf.txt"),
                    "display power": _read_fixture("h3c_s10506_standard", "power.txt"),
                    "display fan": _read_fixture("h3c_s10506_standard", "fan.txt"),
                    "display environment": _read_fixture("h3c_s10506_standard", "environment.txt"),
                    "display alarm": _read_fixture("h3c_s10506_standard", "alarm.txt"),
                    "display logbuffer size 50": _read_fixture("h3c_s10506_standard", "logbuffer.txt"),
                    "display clock": _read_fixture("h3c_s10506_standard", "clock.txt"),
                    "display ntp status": _read_fixture("h3c_s10506_standard", "ntp.txt"),
                },
                {
                    "device": (None, []),
                    "irf": ("stack", ["stack"]),
                    "irf_configuration": ("stack", ["stack"]),
                    "power": ("power", ["power"]),
                    "power_supply": ("power", ["power"]),
                    "fan": ("fans", ["fans"]),
                    "environment": ("temperature", ["temperature"]),
                    "alarm": ("alarms", ["alarms"]),
                    "logbuffer": ("logs", ["logs"]),
                    "clock": ("clock", ["clock"]),
                    "ntp": ("ntp", ["ntp"]),
                    "ntp_service": ("ntp", ["ntp"]),
                },
            ),
            (
                "DPtech",
                "switch",
                "LSW6600",
                "standard",
                {
                    "show device": _read_fixture("dptech_lsw6600_standard", "device.txt"),
                    "show vsm": _read_fixture("dptech_lsw6600_standard", "stack.txt"),
                    "show environment power": _read_fixture("dptech_lsw6600_standard", "power.txt"),
                    "show environment fan": _read_fixture("dptech_lsw6600_standard", "fan.txt"),
                    "show environment": _read_fixture("dptech_lsw6600_standard", "environment.txt"),
                    "show logging syslog recent 50": _read_fixture("dptech_lsw6600_standard", "log.txt"),
                    "show clock": _read_fixture("dptech_lsw6600_standard", "clock.txt"),
                    "show ntp status": _read_fixture("dptech_lsw6600_standard", "ntp.txt"),
                },
                {
                    "device": (None, []),
                    "stack": ("stack", ["stack"]),
                    "power": ("power", ["power"]),
                    "fan": ("fans", ["fans"]),
                    # Multi-section command: never arbitrarily pick one section
                    "environment": (None, ["power", "fans", "temperature"]),
                    "log": ("logs", ["logs"]),
                    "clock": ("clock", ["clock"]),
                    "ntp": ("ntp", ["ntp"]),
                },
            ),
            (
                "DPtech",
                "loadbalancer",
                "ADX3000",
                "standard",
                {
                    "show device": _read_fixture("dptech_adx3000_standard", "device.txt"),
                    "show hotbackup state": _read_fixture("dptech_adx3000_standard", "ha.txt"),
                    "show hotbackup configuration": _read_fixture("dptech_adx3000_standard", "ha_config.txt"),
                    "show environment power": _read_fixture("dptech_adx3000_standard", "power.txt"),
                    "show environment fan": _read_fixture("dptech_adx3000_standard", "fan.txt"),
                    "show environment": _read_fixture("dptech_adx3000_standard", "environment.txt"),
                    "show logging syslog recent 50": _read_fixture("dptech_adx3000_standard", "log.txt"),
                    "show clock": _read_fixture("dptech_adx3000_standard", "clock.txt"),
                    "show ntp status": _read_fixture("dptech_adx3000_standard", "ntp.txt"),
                },
                {
                    "device": (None, []),
                    "ha": ("stack", ["stack"]),
                    "ha_config": ("stack", ["stack"]),
                    "power": ("power", ["power"]),
                    "fan": ("fans", ["fans"]),
                    "environment": (None, ["power", "fans", "temperature"]),
                    "log": ("logs", ["logs"]),
                    "clock": ("clock", ["clock"]),
                    "ntp": ("ntp", ["ntp"]),
                },
            ),
        )

        for vendor, dtype, model, profile, outputs, expected_sections in cases:
            with self.subTest(vendor=vendor, device_type=dtype, profile=profile):
                work, result = _run_collect(
                    _device("dev-01", vendor=vendor, model=model, device_type=dtype),
                    profile=profile,
                    outputs=outputs,
                )
                self.addCleanup(shutil.rmtree, work, True)
                self.assertTrue(result.success, result.message)
                meta_path = work / "data" / _DAY.isoformat() / "dev-01" / f"meta_{profile}.json"
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                self.assertIsNone(meta["stage_error_kind"])
                by_name = {c["name"]: c for c in meta["commands"]}
                self.assertEqual(set(by_name), set(expected_sections))
                for name, (exp_section, exp_sections) in expected_sections.items():
                    row = by_name[name]
                    self.assertEqual(row["section"], exp_section, name)
                    self.assertEqual(row["sections"], exp_sections, name)
                    self.assertIsInstance(row["duration_ms"], int)
                    self.assertGreaterEqual(row["duration_ms"], 0)
                    self.assertIsInstance(row["raw_lines"], int)
                    self.assertGreaterEqual(row["raw_lines"], 0)
                    self.assertIsInstance(row["truncated"], bool)
                    self.assertFalse(row["truncated"])
                    expected_text = outputs.get(row["command"], "")
                    assert isinstance(expected_text, str)
                    self.assertEqual(row["raw_lines"], len(expected_text.splitlines()))
                    # Existing fields preserved
                    for key in ("name", "command", "ok", "required", "raw_path", "bytes", "nonblank", "error", "unsupported"):
                        self.assertIn(key, row)
                # meta.json stays compatible last-run copy
                last_meta = json.loads(
                    (work / "data" / _DAY.isoformat() / "dev-01" / "meta.json").read_text(encoding="utf-8")
                )
                self.assertEqual(last_meta["profile"], profile)

    def test_duration_ms_uses_monotonic_clock(self) -> None:
        # Even if wall clock moves or jumps, duration_ms comes from time.monotonic().
        ticks = iter([1000.0, 1000.125, 2000.0, 2000.5] * 20)
        with patch("aion.collect.time.monotonic", side_effect=lambda: next(ticks)):
            work, result = _run_collect(
                _device("dev-01", vendor="Huawei", model="S5720"),
                profile="standard",
                outputs={"display clock": "2026-12-30 02:30:00\n"},
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertTrue(result.success)
        durations = [c["duration_ms"] for c in result.meta["commands"]]
        self.assertEqual(durations[0], 125)
        self.assertEqual(durations[1], 500)

    def test_truncation_from_actual_execution_not_guessed_by_length(self) -> None:
        # 1) Normal large config (>64KiB) is NOT truncated.
        large_cfg = ("interface GigabitEthernet0/0/1\n description ok\n" * 2000)
        self.assertGreater(len(large_cfg.encode("utf-8")), _IDLE_TIMEOUT_RAW_CAP_BYTES)
        work_ok, res_ok = _run_collect(
            _device("dev-ok", vendor="Huawei", model="S5720"),
            profile="basic",
            outputs={
                "display version": _read_fixture("huawei_ac6005", "display_version.txt"),
                "display esn": _read_fixture("huawei_ac6005", "display_esn.txt"),
                "display cpu-usage": _read_fixture("huawei_ac6005", "display_cpu-usage.txt"),
                "display memory-usage": _read_fixture("huawei_ac6005", "display_memory-usage.txt"),
                "display interface brief": _read_fixture("huawei_ac6005", "display_interface_brief.txt"),
                "display current-configuration": large_cfg,
            },
        )
        self.addCleanup(shutil.rmtree, work_ok, True)
        self.assertTrue(res_ok.success)
        cfg_ok = next(c for c in res_ok.meta["commands"] if c["name"] == "current_configuration")
        self.assertFalse(cfg_ok["truncated"])
        self.assertEqual(cfg_ok["raw_lines"], len(large_cfg.splitlines()))

        # 2) Idle timeout with partial >64KiB (UTF-8 boundary) -> truncated=True, raw_lines matches kept fragment.
        # 3-byte UTF-8 char repeated so cap cuts mid-codepoint (kept bytes < 65536).
        utf8_partial = ("中" * 20 + "\n") * 1200
        self.assertGreater(len(utf8_partial.encode("utf-8")), _IDLE_TIMEOUT_RAW_CAP_BYTES)
        short_partial = "line1\nline2\n"
        work_to, res_to = _run_collect(
            _device("dev-to", vendor="Huawei", model="S5720"),
            profile="standard",
            outputs={
                "display logbuffer size 50": SSHError(
                    "Command idle-timed out after 300s without data",
                    partial=utf8_partial,
                ),
                "display trapbuffer size 50": SSHError(
                    "Command idle-timed out after 300s without data",
                    partial=short_partial,
                ),
                "display fan": SSHError(
                    "Exceeded max More pages (5000) on 192.0.2.10",
                    truncated=True,
                ),
            },
        )
        self.addCleanup(shutil.rmtree, work_to, True)
        self.assertTrue(res_to.success)  # standard commands are optional
        by_name = {c["name"]: c for c in res_to.meta["commands"]}
        # Capped UTF-8 partial: bytes < 65536 due to dropped partial glyph, yet truncated=True
        log_row = by_name["logbuffer"]
        self.assertFalse(log_row["ok"])
        self.assertTrue(log_row["truncated"])
        self.assertLess(log_row["bytes"], _IDLE_TIMEOUT_RAW_CAP_BYTES)
        self.assertGreater(log_row["raw_lines"], 0)
        # Uncapped short partial: all buffered lines kept, truncated=False
        trap_row = by_name["trapbuffer"]
        self.assertFalse(trap_row["ok"])
        self.assertFalse(trap_row["truncated"])
        self.assertEqual(trap_row["raw_lines"], 2)
        self.assertEqual(trap_row["bytes"], len(short_partial.encode("utf-8")))
        # max_more_pages truncation flag propagates
        fan_row = by_name["fan"]
        self.assertFalse(fan_row["ok"])
        self.assertTrue(fan_row["truncated"])
        self.assertFalse(fan_row["rejected"])
        self.assertIsNone(fan_row["reject_status"])


class TestRejectAttribution(unittest.TestCase):
    """Category B/E: confirmed_unsupported vs rejected_unconfirmed vs SSH failure."""

    def test_confirmed_unsupported_only_when_registry_matches(self) -> None:
        reject_text = _read_fixture("h3c_s5120ei_standard", "alarm.txt")
        work, result = _run_collect(
            _device("sw-1", vendor="H3C", model="S5120-28C-EI"),
            profile="standard",
            existing_identity={
                "software_version": "5.20, Release 2202P06",
                "field_sources": {
                    "hostname": IDENTITY_SOURCE_INVENTORY,
                    "model": IDENTITY_SOURCE_DEVICE,
                    "software_version": IDENTITY_SOURCE_DEVICE,
                },
            },
            outputs={
                "display alarm": reject_text,
                "display power-supply": "% Unrecognized command found at '^' position.\n",
                "display clock": "16:38:34 bj Wed 12/30/2026\n",
            },
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertTrue(result.success)
        by_name = {c["name"]: c for c in result.meta["commands"]}

        # Registered command -> confirmed_unsupported
        alarm = by_name["alarm"]
        self.assertFalse(alarm["ok"])
        self.assertTrue(alarm["rejected"])
        self.assertTrue(alarm["unsupported"])
        self.assertEqual(alarm["reject_status"], REJECT_STATUS_CONFIRMED_UNSUPPORTED)

        # Unregistered command on same device -> rejected_unconfirmed, NOT unsupported
        ps = by_name["power_supply"]
        self.assertFalse(ps["ok"])
        self.assertTrue(ps["rejected"])
        self.assertFalse(ps["unsupported"])
        self.assertEqual(ps["reject_status"], REJECT_STATUS_UNCONFIRMED)

        # Accepted command -> neither rejected nor unsupported
        clock = by_name["clock"]
        self.assertTrue(clock["ok"])
        self.assertFalse(clock["rejected"])
        self.assertFalse(clock["unsupported"])
        self.assertIsNone(clock["reject_status"])

        # load_day emits capability_unsupported for alarms
        _write_json(
            work / "data" / _DAY.isoformat() / "sw-1" / "config_backup.json",
            {"collected": True},
        )
        warnings = collect_parse_warnings(load_day(_DAY, root=work))
        alarm_warnings = [w for w in warnings if w.get("section") == "alarms"]
        self.assertEqual([w["code"] for w in alarm_warnings], ["capability_unsupported"])

    def test_unregistered_reject_is_unconfirmed_and_stays_command_failed(self) -> None:
        reject_text = _read_fixture("h3c_s5120ei_standard", "alarm.txt")
        work, result = _run_collect(
            _device("sw-2", vendor="H3C", model="S5120-28C-EI"),
            profile="standard",
            existing_identity={"software_version": "5.20, Release 2210"},
            outputs={"display alarm": reject_text},
        )
        self.addCleanup(shutil.rmtree, work, True)
        alarm = next(c for c in result.meta["commands"] if c["name"] == "alarm")
        self.assertFalse(alarm["ok"])
        self.assertTrue(alarm["rejected"])
        self.assertFalse(alarm["unsupported"])
        self.assertEqual(alarm["reject_status"], REJECT_STATUS_UNCONFIRMED)

        warnings = collect_parse_warnings(load_day(_DAY, root=work))
        alarm_warnings = [w for w in warnings if w.get("section") == "alarms"]
        self.assertEqual([w["code"] for w in alarm_warnings], ["command_failed"])

    def test_ssh_error_with_reject_like_wording_never_marks_rejected_or_unsupported(self) -> None:
        for ssh_msg in (
            "Command idle-timed out after 60s: Unrecognized command",
            "SSH publickey authentication failed for readonly@192.0.2.10:22",
            "SSH channel closed unexpectedly on 192.0.2.10",
        ):
            with self.subTest(msg=ssh_msg):
                work, result = _run_collect(
                    _device("sw-1", vendor="H3C", model="S5120-28C-EI"),
                    profile="standard",
                    existing_identity={"software_version": "5.20, Release 2202P06"},
                    outputs={"display alarm": SSHError(ssh_msg)},
                )
                self.addCleanup(shutil.rmtree, work, True)
                alarm = next(c for c in result.meta["commands"] if c["name"] == "alarm")
                self.assertFalse(alarm["ok"])
                self.assertFalse(alarm["rejected"])
                self.assertFalse(alarm["unsupported"])
                self.assertIsNone(alarm["reject_status"])


class TestFailureStageAttribution(unittest.TestCase):
    """Category C: explicit ssh / parse / io failure stage attribution."""

    def test_ssh_connect_failure_attributed_to_ssh(self) -> None:
        work, result = _run_collect(
            _device("dev-1", vendor="Huawei", model="S5720"),
            profile="basic",
            outputs={},
            connect_error=SSHError("TCP connect failed to 192.0.2.10:22: timed out"),
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_SSH)

    def test_required_command_ssh_timeout_attributed_to_ssh(self) -> None:
        work, result = _run_collect(
            _device("dev-1", vendor="Huawei", model="S5720"),
            profile="basic",
            outputs={
                "display version": SSHError("Command idle-timed out after 60s"),
                "display cpu-usage": "CPU usage: 5%\n",
                "display memory-usage": "Memory Using Percentage Is: 10%\n",
                "display interface brief": "Interface PHY Protocol\nGE0/0/1 up up\n",
                "display current-configuration": "sysname SW\nreturn\n",
            },
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_SSH)

    def test_required_command_cli_reject_does_not_masquerade_as_ssh(self) -> None:
        work, result = _run_collect(
            _device("dev-1", vendor="Huawei", model="S5720"),
            profile="basic",
            outputs={
                "display version": "Error: Unrecognized command found at '^' position.\n",
                "display cpu-usage": "CPU usage: 5%\n",
                "display memory-usage": "Memory Using Percentage Is: 10%\n",
                "display interface brief": "Interface PHY Protocol\nGE0/0/1 up up\n",
                "display current-configuration": "sysname SW\nreturn\n",
            },
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertIsNone(result.meta["stage_error_kind"])
        ver = next(c for c in result.meta["commands"] if c["name"] == "version")
        self.assertTrue(ver["rejected"])
        self.assertFalse(ver["unsupported"])
        self.assertEqual(ver["reject_status"], REJECT_STATUS_UNCONFIRMED)

    def test_parser_exception_attributed_to_parse(self) -> None:
        with patch("aion.collect._parse_outputs", side_effect=ValueError("bad vendor layout")):
            work, result = _run_collect(
                _device("dev-1", vendor="DPtech", model="LSW6600", device_type="switch"),
                profile="standard",
                outputs={"show clock": "Sun Aug 16 20:52:44 2026 GMT +8:00\n"},
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_PARSE)
        self.assertIn("ValueError: bad vendor layout", result.meta["error"])
        # Even on parse failure, DPtech multi-section command retains accurate sections.
        env_cmd = next(c for c in result.meta["commands"] if c["name"] == "environment")
        self.assertIsNone(env_cmd["section"])
        self.assertEqual(env_cmd["sections"], ["power", "fans", "temperature"])

    def test_local_write_raw_failure_attributed_to_io(self) -> None:
        with patch("aion.collect.write_raw", side_effect=PermissionError("disk read-only")):
            work, result = _run_collect(
                _device("dev-1", vendor="H3C", model="S5120-28C-EI"),
                profile="standard",
                existing_identity={"software_version": "5.20, Release 2202P06"},
                outputs={"display alarm": "% Unrecognized command found at '^' position.\n"},
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_IO)
        # Local I/O error must never be misreported as unsupported
        self.assertFalse(any(c.get("unsupported") for c in result.meta["commands"]))

    def test_local_write_parsed_json_failure_attributed_to_io(self) -> None:
        with patch("aion.collect._write_parsed_outputs", side_effect=OSError("no space left")):
            work, result = _run_collect(
                _device("dev-1", vendor="Huawei", model="S5720"),
                profile="standard",
                outputs={"display clock": "2026-12-30 02:30:00\n"},
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_IO)
        self.assertIn("OSError: no space left", result.meta["error"])

    def test_local_write_meta_failure_attributed_to_io(self) -> None:
        with patch("aion.collect._write_device_meta", side_effect=OSError("meta write failed")):
            work, result = _run_collect(
                _device("dev-1", vendor="Huawei", model="S5720"),
                profile="standard",
                outputs={"display clock": "2026-12-30 02:30:00\n"},
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_IO)

    def test_local_read_raw_failure_attributed_to_io(self) -> None:
        with patch.object(Path, "read_text", side_effect=OSError("raw read failed")):
            work, result = _run_collect(
                _device("dev-1", vendor="Huawei", model="S5720"),
                profile="standard",
                outputs={"display clock": "2026-12-30 02:30:00\n"},
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertFalse(result.success)
        self.assertEqual(result.exit_hint, 1)
        self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_IO)
        self.assertFalse(any(c.get("unsupported") for c in result.meta["commands"]))

    def test_unicode_errors_across_local_io_boundaries_attributed_to_io(self) -> None:
        encode_err = UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")
        decode_err = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        cases = (
            ("write_raw", patch("aion.collect.write_raw", side_effect=encode_err)),
            ("read_raw", patch.object(Path, "read_text", side_effect=decode_err)),
            ("write_parsed", patch("aion.collect._write_parsed_outputs", side_effect=encode_err)),
            ("write_meta", patch("aion.collect._write_device_meta", side_effect=encode_err)),
        )
        for label, ctx in cases:
            with self.subTest(boundary=label):
                with ctx:
                    work, result = _run_collect(
                        _device("dev-1", vendor="Huawei", model="S5720"),
                        profile="standard",
                        outputs={"display clock": "2026-12-30 02:30:00\n"},
                    )
                    self.addCleanup(shutil.rmtree, work, True)
                self.assertFalse(result.success)
                self.assertEqual(result.exit_hint, 1)
                self.assertEqual(result.meta["stage_error_kind"], STAGE_ERROR_IO)
                self.assertFalse(any(c.get("unsupported") for c in result.meta["commands"]))


class TestIdentityFieldSources(unittest.TestCase):
    """Category D: identity.json field_sources without changing values or fallbacks."""

    def test_device_and_inventory_sources_recorded_accurately(self) -> None:
        # H3C basic parses model & software_version from device, hostname falls back to inventory.
        work, result = _run_collect(
            _device("dev-01", vendor="H3C", model="S10506", hostname="SITE-A-AGG-01"),
            profile="basic",
            outputs={
                "display version": _read_fixture("h3c_s10506", "display_version.txt"),
                "display device manuinfo": _read_fixture("h3c_s10506", "display_device_manuinfo.txt"),
                "display cpu-usage": _read_fixture("h3c_s10506", "display_cpu-usage.txt"),
                "display memory": _read_fixture("h3c_s10506", "display_memory.txt"),
                "display interface brief": _read_fixture("h3c_s10506", "display_interface_brief.txt"),
                "display current-configuration": "sysname SITE-A-AGG-01\nreturn\n",
            },
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertTrue(result.success)
        ident = json.loads(
            (work / "data" / _DAY.isoformat() / "dev-01" / "identity.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ident["hostname"], "SITE-A-AGG-01")
        self.assertEqual(ident["model"], "H3C S10506")
        self.assertEqual(ident["software_version"], "7.1.070, Release 7557P01")
        self.assertEqual(
            ident["field_sources"],
            {
                "hostname": IDENTITY_SOURCE_INVENTORY,
                "model": IDENTITY_SOURCE_DEVICE,
                "software_version": IDENTITY_SOURCE_DEVICE,
            },
        )

    def test_device_hostname_marked_as_device_and_inventory_software_never_used(self) -> None:
        fake_parsed = {
            "identity": {
                "hostname": "DEV-MEASURED-HOST",
                "model": None,
                "software_version": None,
                "uptime": None,
                "serial_number": None,
                "esns": [],
            },
            "resources": {"cpu": {}, "memory": {}},
            "interfaces": {"total": 0, "up": 0, "down": 0, "admin_down": 0, "other": 0, "interfaces_sample": []},
        }
        dev = _device(
            "dev-02",
            vendor="Huawei",
            model="S5720-52X-LI",
            hostname="INV-HOST",
            extra={"software_version": "FAKE-INVENTORY-VERSION"},
        )
        with patch("aion.collect._parse_outputs", return_value=fake_parsed):
            work, result = _run_collect(
                dev,
                profile="basic",
                outputs={
                    "display version": "unparseable\n",
                    "display cpu-usage": "ok\n",
                    "display memory-usage": "ok\n",
                    "display interface brief": "ok\n",
                    "display current-configuration": "ok\n",
                },
            )
            self.addCleanup(shutil.rmtree, work, True)
        self.assertTrue(result.success)
        ident = json.loads(
            (work / "data" / _DAY.isoformat() / "dev-02" / "identity.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ident["hostname"], "DEV-MEASURED-HOST")
        self.assertEqual(ident["model"], "S5720-52X-LI")
        self.assertIsNone(ident["software_version"])
        self.assertEqual(
            ident["field_sources"],
            {
                "hostname": IDENTITY_SOURCE_DEVICE,
                "model": IDENTITY_SOURCE_INVENTORY,
                "software_version": IDENTITY_SOURCE_MISSING,
            },
        )

    def test_all_missing_sources_when_device_and_inventory_lack_values(self) -> None:
        dev = _device("dev-03", vendor="Huawei", model=None, hostname=None)
        work, result = _run_collect(
            dev,
            profile="basic",
            outputs={
                "display version": "unrecognized layout\n",
                "display cpu-usage": "ok\n",
                "display memory-usage": "ok\n",
                "display interface brief": "ok\n",
                "display current-configuration": "ok\n",
            },
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertTrue(result.success)
        ident = json.loads(
            (work / "data" / _DAY.isoformat() / "dev-03" / "identity.json").read_text(encoding="utf-8")
        )
        self.assertIsNone(ident["hostname"])
        self.assertIsNone(ident["model"])
        self.assertIsNone(ident["software_version"])
        self.assertEqual(
            ident["field_sources"],
            {
                "hostname": IDENTITY_SOURCE_MISSING,
                "model": IDENTITY_SOURCE_MISSING,
                "software_version": IDENTITY_SOURCE_MISSING,
            },
        )

    def test_recorded_software_version_rejects_non_device_source_and_accepts_legacy(self) -> None:
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work, True)
        dev_dir = work / "data" / _DAY.isoformat() / "sw-1"
        # Legacy identity without field_sources remains readable
        _write_json(dev_dir / "identity.json", {"software_version": "5.20, Release 2202P06"})
        self.assertEqual(_recorded_software_version("sw-1", _DAY, work), "5.20, Release 2202P06")
        # Device-sourced identity is accepted
        _write_json(
            dev_dir / "identity.json",
            {
                "software_version": "5.20, Release 2202P06",
                "field_sources": {"software_version": IDENTITY_SOURCE_DEVICE},
            },
        )
        self.assertEqual(_recorded_software_version("sw-1", _DAY, work), "5.20, Release 2202P06")
        # Inventory-sourced, missing, malformed, or incomplete field_sources fail closed
        rejected_payloads: tuple[tuple[str, Any], ...] = (
            ("inventory", {"software_version": IDENTITY_SOURCE_INVENTORY}),
            ("missing", {"software_version": IDENTITY_SOURCE_MISSING}),
            ("unknown_string", {"software_version": "manual"}),
            ("empty_dict", {}),
            ("missing_sw_key", {"hostname": IDENTITY_SOURCE_INVENTORY}),
            ("null_value", {"software_version": None}),
            ("non_string_value", {"software_version": 123}),
            ("null_field_sources", None),
            ("list_field_sources", ["device"]),
            ("string_field_sources", "device"),
        )
        for label, bad_sources in rejected_payloads:
            with self.subTest(case=label):
                _write_json(
                    dev_dir / "identity.json",
                    {
                        "software_version": "5.20, Release 2202P06",
                        "field_sources": bad_sources,
                    },
                )
                self.assertIsNone(_recorded_software_version("sw-1", _DAY, work))


class TestLegacyAndNewMetaCompatibility(unittest.TestCase):
    """Category A/E: consumers degrade safely on old meta and read new meta cleanly."""

    def test_load_day_analyze_and_cockpit_accept_both_legacy_and_new_meta(self) -> None:
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work, True)
        inv = [
            _device("dev-old", vendor="H3C", model="S5120-28C-EI", hostname="SITE-A-OLD"),
            _device("dev-new", vendor="H3C", model="S5120-28C-EI", hostname="SITE-A-NEW"),
        ]
        _write_json(work / "docs" / "device-inventory.json", inv)
        day_dir = work / "data" / _DAY.isoformat()

        # Legacy format: no stage_error_kind, section, sections, rejected, reject_status,
        # truncated, duration_ms, raw_lines, or identity.field_sources.
        old_dir = day_dir / "dev-old"
        _write_json(old_dir / "identity.json", {"hostname": "SITE-A-OLD", "model": "S5120-28C-EI"})
        _write_json(old_dir / "resources.json", {"cpu": {"system_cpu_usage_percent": 5.0}, "memory": {"memory_using_percent": 20.0}})
        _write_json(old_dir / "interfaces.json", {"total": 1, "up": 1, "down": 0, "admin_down": 0, "other": 0, "interfaces_sample": []})
        _write_json(old_dir / "config_backup.json", {"collected": True, "bytes": 100})
        _write_json(old_dir / "alarms.json", {"active_count": 0, "alarm_outcome": "unevaluated", "inputs": {"alarms": ["alarm"], "logs": ["logbuffer"]}})
        _write_json(
            old_dir / "meta_basic.json",
            {
                "device_id": "dev-old",
                "profile": "basic",
                "success": True,
                "commands": [{"name": "version", "command": "display version", "ok": True, "required": True, "bytes": 42}],
            },
        )
        _write_json(
            old_dir / "meta_standard.json",
            {
                "device_id": "dev-old",
                "profile": "standard",
                "success": True,
                "commands": [{"name": "alarm", "command": "display alarm", "ok": False, "required": False, "bytes": 40, "error": "% Unrecognized command"}],
            },
        )

        # New format: full LAN-280 metadata + identity.field_sources
        new_dir = day_dir / "dev-new"
        _write_json(
            new_dir / "identity.json",
            {
                "hostname": "SITE-A-NEW",
                "model": "S5120-28C-EI",
                "software_version": "5.20, Release 2202P06",
                "field_sources": {
                    "hostname": IDENTITY_SOURCE_INVENTORY,
                    "model": IDENTITY_SOURCE_DEVICE,
                    "software_version": IDENTITY_SOURCE_DEVICE,
                },
            },
        )
        _write_json(new_dir / "resources.json", {"cpu": {"system_cpu_usage_percent": 6.0}, "memory": {"memory_using_percent": 22.0}})
        _write_json(new_dir / "interfaces.json", {"total": 1, "up": 1, "down": 0, "admin_down": 0, "other": 0, "interfaces_sample": []})
        _write_json(new_dir / "config_backup.json", {"collected": True, "bytes": 120})
        _write_json(new_dir / "alarms.json", {"active_count": 0, "alarm_outcome": "unevaluated", "inputs": {"alarms": ["alarm"], "logs": ["logbuffer"]}})
        _write_json(
            new_dir / "meta_basic.json",
            {
                "device_id": "dev-new",
                "profile": "basic",
                "success": True,
                "error": None,
                "stage_error_kind": None,
                "commands": [
                    {
                        "name": "version",
                        "command": "display version",
                        "section": "identity",
                        "sections": ["identity"],
                        "ok": True,
                        "required": True,
                        "bytes": 42,
                        "raw_lines": 3,
                        "nonblank": True,
                        "error": None,
                        "rejected": False,
                        "reject_status": None,
                        "unsupported": False,
                        "truncated": False,
                        "duration_ms": 12,
                    }
                ],
            },
        )
        _write_json(
            new_dir / "meta_standard.json",
            {
                "device_id": "dev-new",
                "profile": "standard",
                "success": True,
                "error": None,
                "stage_error_kind": None,
                "commands": [
                    {
                        "name": "alarm",
                        "command": "display alarm",
                        "section": "alarms",
                        "sections": ["alarms"],
                        "ok": False,
                        "required": False,
                        "bytes": 45,
                        "raw_lines": 2,
                        "nonblank": True,
                        "error": "% Unrecognized command found at '^' position.",
                        "rejected": True,
                        "reject_status": REJECT_STATUS_CONFIRMED_UNSUPPORTED,
                        "unsupported": True,
                        "truncated": False,
                        "duration_ms": 18,
                    }
                ],
            },
        )

        snapshot = load_day(_DAY, root=work)
        analysis = analyze_day(snapshot)
        warnings = collect_parse_warnings(snapshot)
        old_alarm = [w for w in warnings if w["device_id"] == "dev-old" and w.get("section") == "alarms"]
        new_alarm = [w for w in warnings if w["device_id"] == "dev-new" and w.get("section") == "alarms"]
        self.assertEqual([w["code"] for w in old_alarm], ["command_failed"])
        self.assertEqual([w["code"] for w in new_alarm], ["capability_unsupported"])
        self.assertEqual(analysis["inspected_count"], 2)

        # Cockpit read models handle both formats without error
        fleet = assemble_fleet(work, _DAY, program_root=work)
        self.assertEqual(len(fleet["devices"]), 2)
        for dev_id in ("dev-old", "dev-new"):
            detail = assemble_device_dossier(work, _DAY, dev_id, program_root=work)
            self.assertIsNotNone(detail)

    def test_privacy_minimization_no_raw_body_or_secret_copied_into_new_fields(self) -> None:
        secret_cfg = "sysname SECRET-HOST\nlocal-user admin password cipher $c$3$abc\n"
        work, result = _run_collect(
            _device("dev-priv", vendor="Huawei", model="S5720", hostname="SECRET-HOST"),
            profile="basic",
            outputs={
                "display version": _read_fixture("huawei_ac6005", "display_version.txt"),
                "display esn": _read_fixture("huawei_ac6005", "display_esn.txt"),
                "display cpu-usage": _read_fixture("huawei_ac6005", "display_cpu-usage.txt"),
                "display memory-usage": _read_fixture("huawei_ac6005", "display_memory-usage.txt"),
                "display interface brief": _read_fixture("huawei_ac6005", "display_interface_brief.txt"),
                "display current-configuration": secret_cfg,
            },
        )
        self.addCleanup(shutil.rmtree, work, True)
        self.assertTrue(result.success)
        meta = json.loads(
            (work / "data" / _DAY.isoformat() / "dev-priv" / "meta_basic.json").read_text(encoding="utf-8")
        )
        for cmd in meta["commands"]:
            self.assertIsInstance(cmd["raw_lines"], int)
            self.assertNotIn("password", json.dumps(cmd))
            self.assertNotIn("SECRET-HOST", json.dumps({
                k: cmd[k]
                for k in ("section", "sections", "rejected", "reject_status", "truncated", "duration_ms", "raw_lines")
            }))
        ident = json.loads(
            (work / "data" / _DAY.isoformat() / "dev-priv" / "identity.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            set(ident["field_sources"].values()) <= {
                IDENTITY_SOURCE_DEVICE,
                IDENTITY_SOURCE_INVENTORY,
                IDENTITY_SOURCE_MISSING,
            },
            True,
        )


if __name__ == "__main__":
    unittest.main()
