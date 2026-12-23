"""LAN-242: interfaces.json keeps every parsed port and counts the physical ones separately."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis.load_day import load_day  # noqa: E402
from aion.analysis.risk_engine import analyze_day  # noqa: E402
from aion.cockpit.deck import assemble_device_dossier  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402
from aion.demo.sanitize import build_plan, sanitize_json  # noqa: E402
from aion.parsers._ports import is_physical_port  # noqa: E402
from aion.parsers.dptech_basic import parse_dptech_basic  # noqa: E402
from aion.parsers.h3c_basic import parse_h3c_basic  # noqa: E402
from aion.parsers.huawei_basic import parse_huawei_basic  # noqa: E402

_FIXTURES = _ROOT / "tests" / "fixtures"
_OLD_LIMIT = 50


def _fixture(folder: str, name: str) -> str:
    return (_FIXTURES / folder / name).read_text(encoding="utf-8")


def _h3c_brief(ports: int) -> str:
    """The two-section Comware 7 layout of ``test_lan144_regression``, with ``ports`` bridge ports."""
    rows = [f"GE1/0/{n} {'UP 1G(a)' if n % 2 else 'DOWN auto'} F(a) A 1 To-Room-{n}" for n in range(1, ports + 1)]
    return "\n".join(
        [
            "Brief information on interfaces in route mode:",
            "Link: ADM - administratively down; Stby - standby",
            "Protocol: (s) - spoofing",
            "Interface Link Protocol Primary IP Description",
            "InLoop0 UP UP(s) --",
            "M-GE0/0/0 UP UP 192.0.2.15 To-Mgmt",
            "NULL0 UP UP(s) --",
            "Vlan15 ADM DOWN 192.0.2.16",
            "Brief information on interfaces in bridge mode:",
            "Link: ADM - administratively down; Stby - standby",
            "Speed: (a) - auto",
            "Duplex: (a)/A - auto; H - half; F - full",
            "Type: A - access; T - trunk; H - hybrid",
            "Interface Link Speed Duplex Type PVID Description",
            "BAGG1 UP 20G(a) F(a) T 1 To-Core",
            *rows,
            "",
        ]
    )


def _dptech_ip_brief(vlans: int) -> str:
    """Layout of ``dptech_adx3000/show_ip_interface_brief.txt`` with ``vlans`` VLAN interfaces."""
    rows = [f"vlan-if{n}     up up 192.0.2.{n}/32     To-Room-{n} " for n in range(1, vlans + 1)]
    return "\n".join(
        [
            "Interface     Physical   Protocol     IP Address Description",
            "bond0 up up 198.51.100.1/30 heartbeat ",
            *rows,
            "gige0_12      down       down -- gige0_12 ",
            "meth0_20      up       up 192.0.2.250/24       meth0_20 ",
            "ppp1 up up -- 3G",
            "",
        ]
    )


class TestEveryPortIsKept(unittest.TestCase):
    def _check(self, interfaces: dict[str, Any]) -> list[str]:
        rows = interfaces["interfaces_sample"]
        self.assertGreater(interfaces["total"], _OLD_LIMIT)
        self.assertEqual(len(rows), interfaces["total"])
        for state in ("up", "down", "admin_down", "other"):
            self.assertEqual(sum(r["state"] == state for r in rows), interfaces[state], state)
        return [r["name"] for r in rows]

    def test_huawei_chassis(self) -> None:
        text = _fixture("huawei_s12700e", "display_interface_brief.txt")
        interfaces = parse_huawei_basic({"interface_brief": text})["interfaces"]
        names = self._check(interfaces)
        self.assertEqual((names[0], names[-1]), ("Eth-Trunk1", "40GE2/6/0/11"))
        self.assertEqual(interfaces["total"], 232)
        # 5 Eth-Trunk, 2 LoopBack, 1 NULL and 7 Vlanif are logical.
        self.assertEqual(interfaces["physical_total"], 217)

    def test_huawei_firewall(self) -> None:
        text = _fixture("huawei_usg9560", "display_interface_brief.txt")
        interfaces = parse_huawei_basic({"interface_brief": text})["interfaces"]
        self._check(interfaces)
        self.assertEqual((interfaces["total"], interfaces["physical_total"]), (56, 31))

    def test_h3c_two_sections(self) -> None:
        interfaces = parse_h3c_basic({"interface_brief": _h3c_brief(60)})["interfaces"]
        names = self._check(interfaces)
        self.assertEqual(names[-1], "GE1/0/60")
        self.assertEqual((interfaces["total"], interfaces["up"]), (65, 34))
        self.assertEqual((interfaces["physical_total"], interfaces["physical_up"]), (61, 31))

    def test_dptech_switch(self) -> None:
        text = _fixture("dptech_lsw6600", "show_interface_status.txt")
        interfaces = parse_dptech_basic({"interface_status": text})["interfaces"]
        names = self._check(interfaces)
        self.assertEqual(names[-1], "hundredgige1_0_25")
        # The status table lists two bond aggregations next to the 52 ports.
        self.assertEqual((interfaces["total"], interfaces["up"]), (54, 24))
        self.assertEqual((interfaces["physical_total"], interfaces["physical_up"]), (52, 22))

    def test_dptech_ip_brief(self) -> None:
        interfaces = parse_dptech_basic({"interface_brief": _dptech_ip_brief(60)})["interfaces"]
        names = self._check(interfaces)
        self.assertEqual(names[-1], "ppp1")
        self.assertEqual((interfaces["physical_total"], interfaces["physical_up"]), (2, 1))

    def test_no_output_counts_nothing(self) -> None:
        for parse in (parse_huawei_basic, parse_h3c_basic, parse_dptech_basic):
            interfaces = parse({})["interfaces"]
            self.assertEqual(interfaces["interfaces_sample"], [])
            self.assertEqual((interfaces["physical_total"], interfaces["physical_up"]), (0, 0))


class TestPhysicalPortNames(unittest.TestCase):
    def test_ethernet_ports(self) -> None:
        for name in (
            "GE1/0/1", "GigabitEthernet4/0/0(10G)", "XGigabitEthernet1/7/0/41", "XGE0/0/1", "10GE1/0/1",
            "40GE1/6/0/7", "100GE1/0/1", "Ethernet0/0/0/0", "MEth0/0/1", "Ten-GigabitEthernet1/0/1",
            "Twenty-FiveGigE1/0/1", "FGE1/0/49", "HundredGigE1/0/1", "XGE1/0/1:1", "M-GigabitEthernet0/0/0",
            "MGE0/0/0", "M-GE0/0/0", "gige0_12", "tengige1_0_9", "hundredgige0_0_24", "meth0_0",
        ):  # fmt: skip
            self.assertTrue(is_physical_port(name), name)

    def test_logical_interfaces(self) -> None:
        for name in (
            "", "Eth-Trunk1", "Vlanif10", "LoopBack0", "NULL0", "Virtual-if0", "Virtual-Template1",
            "Virtual-Ethernet1/0/0", "Tunnel0/0/1", "Aux0/0/1", "Stack-Port0/1", "Cellular0/0/0",
            "GE1/0/1.100", "GigabitEthernet0/0/1.10", "Vlan-interface15", "Vlan15", "InLoop0", "InLoopBack0",
            "BAGG1", "Bridge-Aggregation1", "RAGG1", "Route-Aggregation1", "REG0", "Register-Tunnel0",
            "bond1", "vlan-if1", "ppp1", "veth0", "gige0_12.5", "Reth1", "Bridge1",
        ):  # fmt: skip
            self.assertFalse(is_physical_port(name), name)


class TestDemoRowsHaveNoDescription(unittest.TestCase):
    def _lines(self, interfaces: dict[str, Any]) -> list[tuple[str, str]]:
        cleaned = sanitize_json(interfaces, build_plan([], bytes(16)), "dev-01")
        rows = cleaned["interfaces_sample"]
        self.assertEqual(len(rows), interfaces["total"])
        return [(before["line"], after["line"]) for before, after in zip(interfaces["interfaces_sample"], rows)]

    def test_huawei_rows_have_no_description_and_stay(self) -> None:
        for folder in ("huawei_s12700e", "huawei_usg9560", "huawei_ac6005"):
            text = _fixture(folder, "display_interface_brief.txt")
            for before, after in self._lines(parse_huawei_basic({"interface_brief": text})["interfaces"]):
                self.assertEqual(before, after)

    def test_dptech_switch_carrier_names_are_dropped(self) -> None:
        text = _fixture("dptech_lsw6600", "show_interface_status.txt")
        lines = dict(self._lines(parse_dptech_basic({"interface_status": text})["interfaces"]))
        for after in lines.values():
            self.assertRegex(after, r"(?:up|down)(?:\s+[\d,-]+)?$")
            self.assertNotRegex(after, r"CMCC|Telecom|Unicom|CERNET|ADX|负载")
        self.assertTrue(any(a.endswith("up     101") for a in lines.values()))

    def test_address_tables_and_bridge_rows(self) -> None:
        for interfaces in (
            parse_dptech_basic({"interface_brief": _dptech_ip_brief(60)})["interfaces"],
            parse_dptech_basic({"interface_brief": _fixture("dptech_adx3000", "show_ip_interface_brief.txt")})["interfaces"],
            parse_h3c_basic({"interface_brief": _h3c_brief(60)})["interfaces"],
        ):
            for before, after in self._lines(interfaces):
                self.assertNotRegex(after, r"To-|China|icmp|CERNET|FW|3G|heartbeat|心跳|192\.0\.2\.")
                self.assertGreaterEqual(len(after.split()), 3, before)

    def test_unknown_layout_keeps_the_name_only(self) -> None:
        payload = {"interfaces_sample": [{"name": "GE1/0/1", "state": "up", "line": "GE1/0/1 up Finance room 3"}, "x"]}
        rows = sanitize_json(payload, build_plan([], bytes(16)))["interfaces_sample"]
        self.assertEqual(rows, [{"name": "GE1/0/1", "state": "up", "line": "GE1/0/1"}, "x"])


class TestReadersOfTheFile(unittest.TestCase):
    """One sample root, read with the new files and again with files as they were written before."""

    def test_report_is_the_same_and_old_days_still_open(self) -> None:
        day = date(2026, 4, 2)
        now = datetime(2026, 4, 2, 8, tzinfo=timezone(timedelta(hours=8)))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sample"
            build_sample_dataset(root, days=1, today=day, now=now)
            files = sorted((root / "data" / day.isoformat()).glob("*/interfaces.json"))
            self.assertGreaterEqual(len(files), 5)
            new_report = analyze_day(load_day(day, root=root))
            dossier = assemble_device_dossier(root, day, "dev-01")
            assert dossier is not None
            self.assertEqual(len(dossier["interfaces"]["sample"]), 232)

            for path in files:
                payload = json.loads(path.read_text(encoding="utf-8"))
                payload["interfaces_sample"] = payload["interfaces_sample"][:_OLD_LIMIT]
                del payload["physical_total"], payload["physical_up"]
                path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            old_report = analyze_day(load_day(day, root=root))
            old_dossier = assemble_device_dossier(root, day, "dev-01")
            assert old_dossier is not None
            self.assertEqual(len(old_dossier["interfaces"]["sample"]), _OLD_LIMIT)
            # LAN-244 passes the physical counts on; an old day has none, and every other count is the same.
            new_totals = dict(dossier["interfaces"]["totals"])
            self.assertEqual((new_totals.pop("physical_total"), new_totals.pop("physical_up")), (217, 31))
            old_totals = old_dossier["interfaces"]["totals"]
            self.assertEqual({k: v for k, v in old_totals.items() if v is not None}, new_totals)

            for report in (new_report, old_report):
                report.pop("generated_at", None)
            self.assertEqual(old_report, new_report)


if __name__ == "__main__":
    unittest.main()
