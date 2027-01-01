"""Regression tests for H3C Comware basic profile (CMW7 chassis + CMW5 box).

Drives ``parse_h3c_basic``, ``H3CPlugin``, and ``collect_one`` against
synthetic sanitized fixtures under ``tests/fixtures/h3c_s10506/`` and
``tests/fixtures/h3c_s5120ei/`` (LAN-278).
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.collect import collect_one  # noqa: E402
from aion.parsers.diagnostics import (  # noqa: E402
    DIAG_STATUS_OK,
    DIAG_STATUS_PARSE_FAILED,
    SectionDiag,
)
from aion.parsers.h3c_basic import parse_h3c_basic  # noqa: E402
from aion.profiles.basic import get_basic_commands  # noqa: E402
from aion.vendors import get_plugin  # noqa: E402

_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load_raw(device_dir: Path) -> dict[str, str]:
    mapping = {
        "version": "display_version.txt",
        "device_manuinfo": "display_device_manuinfo.txt",
        "cpu": "display_cpu-usage.txt",
        "memory": "display_memory.txt",
        "interface_brief": "display_interface_brief.txt",
        "brief_interface": "display_brief_interface.txt",
    }
    out: dict[str, str] = {}
    for key, filename in mapping.items():
        path = device_dir / filename
        if path.is_file():
            out[key] = path.read_text(encoding="utf-8")
    return out


class TestH3CBasicCommands(unittest.TestCase):
    def test_command_table_keeps_both_interface_syntaxes_optional(self) -> None:
        cmds = get_basic_commands("H3C", "switch")
        by_name = {c.name: c for c in cmds}
        self.assertIn("version", by_name)
        self.assertIn("device_manuinfo", by_name)
        self.assertIn("cpu", by_name)
        self.assertIn("memory", by_name)
        self.assertIn("interface_brief", by_name)
        self.assertIn("brief_interface", by_name)
        self.assertIn("current_configuration", by_name)
        self.assertFalse(by_name["interface_brief"].required)
        self.assertFalse(by_name["brief_interface"].required)
        required = {c.command for c in cmds if c.required}
        self.assertEqual(
            required,
            {
                "display version",
                "display cpu-usage",
                "display memory",
                "display current-configuration",
            },
        )


class TestParseH3CS10506Basic(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = _load_raw(_FIXTURES / "h3c_s10506")
        assert "version" in cls.raw, "missing H3C S10506 version fixture"

    def test_identity(self) -> None:
        identity = parse_h3c_basic(self.raw)["identity"]
        self.assertEqual(identity["model"], "H3C S10506")
        self.assertEqual(identity["comware_version"], "7.1.070, Release 7557P01")
        self.assertEqual(identity["software_version"], "7.1.070, Release 7557P01")
        self.assertEqual(identity["uptime"], "42 weeks, 3 days, 11 hours, 25 minutes")
        self.assertEqual(identity["serial_number"], "21023500000000000011")
        self.assertEqual(
            identity["serial_numbers"],
            [
                "21023500000000000011",
                "21023500000000000012",
                "21023500000000000013",
                "21023500000000000014",
            ],
        )

    def test_resources_multislot_cpu_and_memory(self) -> None:
        resources = parse_h3c_basic(self.raw)["resources"]
        cpu = resources["cpu"]
        mem = resources["memory"]
        self.assertEqual(cpu["system_cpu_usage_percent"], 12.0)
        self.assertIn("12.0%", cpu["raw_summary"] or "")
        self.assertEqual(mem["memory_using_percent"], 37.5)
        self.assertEqual(mem["total"], "8388608 KB")
        self.assertEqual(mem["used"], "2789212 KB")
        self.assertEqual(mem["free"], "5599396 KB")
        self.assertEqual(len(mem["slots"]), 2)
        self.assertEqual([s["using_percent"] for s in mem["slots"]], [37.5, 29.0])

    def test_interfaces_two_sections_and_legend_exclusion(self) -> None:
        interfaces = parse_h3c_basic(self.raw)["interfaces"]
        self.assertEqual(interfaces["total"], 17)
        self.assertEqual(interfaces["up"], 11)
        self.assertEqual(interfaces["down"], 4)
        self.assertEqual(interfaces["admin_down"], 2)
        self.assertEqual(interfaces["other"], 0)
        self.assertEqual(interfaces["physical_total"], 11)
        self.assertEqual(interfaces["physical_up"], 6)
        self.assertEqual(len(interfaces["interfaces_sample"]), 17)
        names = [row["name"] for row in interfaces["interfaces_sample"]]
        for legend in ("Link:", "Protocol:", "Speed:", "Duplex:", "Type:", "Interface"):
            self.assertNotIn(legend, names)
        self.assertIn("M-GE0/0/0", names)
        self.assertIn("BAGG1", names)
        self.assertIn("RAGG1", names)
        self.assertIn("XGE1/0/4", names)

    def test_vendor_plugin_parse_matches_direct_parser(self) -> None:
        plugin = get_plugin("H3C")
        self.assertIsNotNone(plugin)
        assert plugin is not None
        self.assertEqual(plugin.parse("basic", self.raw), parse_h3c_basic(self.raw))


class TestParseH3CS5120EIBasic(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = _load_raw(_FIXTURES / "h3c_s5120ei")
        assert "version" in cls.raw, "missing H3C S5120-EI version fixture"
        assert "brief_interface" in cls.raw, "missing H3C S5120-EI brief interface fixture"

    def test_identity(self) -> None:
        identity = parse_h3c_basic(self.raw)["identity"]
        self.assertEqual(identity["model"], "H3C S5120-28C-EI")
        self.assertEqual(identity["comware_version"], "5.20, Release 2202P06")
        self.assertEqual(identity["software_version"], "5.20, Release 2202P06")
        self.assertEqual(identity["uptime"], "28 weeks, 6 days, 4 hours, 18 minutes")
        self.assertEqual(identity["serial_number"], "21023500000000000021")
        self.assertEqual(identity["serial_numbers"], ["21023500000000000021"])

    def test_resources_cmw5_cpu_details_and_byte_memory(self) -> None:
        resources = parse_h3c_basic(self.raw)["resources"]
        cpu = resources["cpu"]
        mem = resources["memory"]
        self.assertEqual(cpu["system_cpu_usage_percent"], 15.0)
        self.assertEqual(cpu["details"], ["Slot 1 CPU 0: 15% (5s)"])
        self.assertEqual(mem["memory_using_percent"], 44.0)
        self.assertEqual(mem["total"], "134217728 bytes")
        self.assertEqual(mem["used"], "59055800 bytes")
        self.assertEqual(mem["free"], "75161928 bytes")
        self.assertEqual(mem["slots"], [])

    def test_interface_fallback_to_brief_interface(self) -> None:
        interfaces = parse_h3c_basic(self.raw)["interfaces"]
        self.assertEqual(interfaces["total"], 10)
        self.assertEqual(interfaces["up"], 7)
        self.assertEqual(interfaces["down"], 2)
        self.assertEqual(interfaces["admin_down"], 1)
        self.assertEqual(interfaces["other"], 0)
        self.assertEqual(interfaces["physical_total"], 6)
        self.assertEqual(interfaces["physical_up"], 3)
        names = [row["name"] for row in interfaces["interfaces_sample"]]
        self.assertEqual(
            names,
            [
                "InLoop0",
                "NULL0",
                "Vlan10",
                "BAGG1",
                "GE1/0/1",
                "GE1/0/2",
                "GE1/0/3",
                "GE1/0/4",
                "GE1/0/5",
                "GE1/0/6",
            ],
        )


class TestCollectH3CBasicWiring(unittest.TestCase):
    def test_writes_basic_json_and_config_backup(self) -> None:
        raw = _load_raw(_FIXTURES / "h3c_s10506")
        cfg = "sysname SITE-A-Aggregation-S10506-01\nreturn\n"
        command_out = {
            "display version": raw["version"],
            "display device manuinfo": raw["device_manuinfo"],
            "display cpu-usage": raw["cpu"],
            "display memory": raw["memory"],
            "display interface brief": raw["interface_brief"],
            "display brief interface": "% Wrong parameter found at '^' position.\n",
            "display current-configuration": cfg,
        }
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work, True)
        inv = work / "device-inventory.json"
        inv.write_text(
            json.dumps(
                [
                    {
                        "id": "dev-01",
                        "hostname": "SITE-A-Aggregation-S10506-01",
                        "management_ip": "192.0.2.1",
                        "vendor": "H3C",
                        "model": "S10506",
                        "device_type": "switch",
                        "enabled": True,
                        "username": "readonly",
                        "ssh_port": 22,
                        "ssh_key": "readonly_rsa",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        key = work / "readonly_rsa"
        key.write_text("x", encoding="utf-8")

        class _FakeClient:
            def __init__(self, **_kwargs: object) -> None:
                pass

            def __enter__(self) -> "_FakeClient":
                return self

            def __exit__(self, *_exc: object) -> None:
                return None

            def run(self, command: str, timeout: float | None = None) -> str:
                return command_out.get(command, "")

        with (
            patch("aion.collect.SSHClient", _FakeClient),
            patch("aion.collect.resolve_device_ssh_key", return_value=key),
        ):
            result = collect_one(
                "dev-01",
                profile="basic",
                inventory_path=inv,
                settings={"ssh": {}},
                day=date(2026, 8, 14),
                project_root=work,
            )

        self.assertTrue(result.success)
        data = work / "data" / "2026-08-14" / "dev-01"
        for name in (
            "identity.json",
            "resources.json",
            "interfaces.json",
            "config_backup.json",
            "meta_basic.json",
        ):
            self.assertTrue((data / name).is_file(), name)
        identity = json.loads((data / "identity.json").read_text(encoding="utf-8"))
        self.assertEqual(identity["model"], "H3C S10506")
        self.assertEqual(identity["serial_number"], "21023500000000000011")
        interfaces = json.loads((data / "interfaces.json").read_text(encoding="utf-8"))
        self.assertEqual(interfaces["total"], 17)
        self.assertEqual(interfaces["physical_total"], 11)
        backup = work / "backups" / "2026-08-14" / "dev-01.cfg"
        self.assertEqual(backup.read_text(encoding="utf-8"), cfg)


class TestH3CInterfaceBriefSeparators(unittest.TestCase):
    def test_separator_line_skipped_before_counting_and_sample(self) -> None:
        text = (
            "Interface            Link Protocol Primary IP      Description\n"
            "----------------------------------------------------------------\n"
            "GE1/0/1              UP   UP       --              uplink\n"
        )
        diags: list[SectionDiag] = []
        interfaces = parse_h3c_basic({"interface_brief": text}, diagnostics=diags)["interfaces"]
        if_diag = next(d for d in diags if d.section == "interfaces")
        self.assertEqual(interfaces["total"], 1)
        self.assertEqual(interfaces["up"], 1)
        self.assertEqual(interfaces["other"], 0)
        self.assertEqual([row["name"] for row in interfaces["interfaces_sample"]], ["GE1/0/1"])
        self.assertEqual(if_diag.status, DIAG_STATUS_OK)

    def test_separator_only_table_reports_parse_failed(self) -> None:
        text = (
            "Interface            Link Protocol Primary IP      Description\n"
            "----------------------------------------------------------------\n"
        )
        diags: list[SectionDiag] = []
        interfaces = parse_h3c_basic({"interface_brief": text}, diagnostics=diags)["interfaces"]
        if_diag = next(d for d in diags if d.section == "interfaces")
        self.assertEqual(interfaces["total"], 0)
        self.assertEqual(interfaces["other"], 0)
        self.assertEqual(interfaces["interfaces_sample"], [])
        self.assertEqual(if_diag.status, DIAG_STATUS_PARSE_FAILED)
        self.assertIn("required_structure_missing", if_diag.notes)


if __name__ == "__main__":
    unittest.main()
