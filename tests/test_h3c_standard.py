"""H3C standard profile: command table, parser fixtures, timestamps."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.collect import collect_one  # noqa: E402
from aion.parsers.h3c_standard import (  # noqa: E402
    _tz_from_clock,
    parse_h3c_clock_line,
    parse_h3c_log_timestamp,
    parse_h3c_standard,
)
from aion.profiles.standard import get_standard_commands  # noqa: E402

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "h3c_s10506_standard"
_TZ8 = timezone(timedelta(hours=8))
_NOW = datetime(2026, 8, 14, 16, 40, 0, tzinfo=_TZ8)


def _load_dev01_raw() -> dict[str, str]:
    def read(name: str) -> str:
        path = _FIXTURES / name
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    return {
        "device": read("device.txt"),
        "irf_configuration": read("irf.txt"),
        "power": read("power.txt"),
        "fan": read("fan.txt"),
        "environment": read("environment.txt"),
        "alarm": read("alarm.txt"),
        "logbuffer": read("logbuffer.txt"),
        "clock": read("clock.txt"),
        "ntp": read("ntp.txt"),
    }


class TestH3CStandardCommandTable(unittest.TestCase):
    def test_all_optional_and_locked_commands(self) -> None:
        cmds = get_standard_commands("H3C")
        self.assertTrue(cmds)
        self.assertTrue(all(not c.required for c in cmds))
        self.assertTrue(all(not c.is_config for c in cmds))
        by_name = {c.name: c.command for c in cmds}
        self.assertEqual(by_name["device"], "display device")
        self.assertEqual(by_name["irf"], "display irf")
        self.assertEqual(by_name["irf_configuration"], "display irf configuration")
        self.assertEqual(by_name["power"], "display power")
        self.assertEqual(by_name["fan"], "display fan")
        self.assertEqual(by_name["environment"], "display environment")
        self.assertEqual(by_name["alarm"], "display alarm")
        self.assertNotIn("trapbuffer", by_name)
        self.assertEqual(by_name["logbuffer"], "display logbuffer size 50")
        self.assertEqual(by_name["clock"], "display clock")
        self.assertEqual(by_name["ntp"], "display ntp status")
        self.assertEqual(by_name["ntp_service"], "display ntp-service status")
        joined = " ".join(by_name.values())
        self.assertNotIn("alarm information", joined)
        huawei = [c.command for c in get_standard_commands("Huawei")]
        self.assertIn("display css status", huawei)
        self.assertNotIn("display irf configuration", huawei)


class TestH3CTimestamps(unittest.TestCase):
    def test_log_timestamp(self) -> None:
        line = (
            "%Aug 14 08:43:20:084 2026 SITE-A-9F-BG-Agg-S10506 "
            "OPTMOD/4/PHONY_MODULE: foo"
        )
        ts = parse_h3c_log_timestamp(line, _TZ8)
        self.assertIsNotNone(ts)
        assert ts is not None
        self.assertEqual(ts.year, 2026)
        self.assertEqual(ts.month, 8)
        self.assertEqual(ts.day, 14)
        self.assertEqual(ts.hour, 8)
        self.assertEqual(ts.minute, 43)
        self.assertEqual(ts.second, 20)

    def test_clock_line(self) -> None:
        text = "16:38:34 bj Fri 08/14/2026\nTime Zone : bj add 08:00:00\n"
        dt = parse_h3c_clock_line(text)
        self.assertIsNotNone(dt)
        assert dt is not None
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.month, 8)
        self.assertEqual(dt.day, 14)
        self.assertEqual(dt.hour, 16)
        self.assertEqual(dt.minute, 38)
        self.assertEqual(dt.tzinfo, _TZ8)

    def test_clock_negative_timezone(self) -> None:
        text = "16:38:34 EST Fri 08/14/2026\nTime Zone : EST minus 05:00:00\n"
        dt = parse_h3c_clock_line(text)
        self.assertIsNotNone(dt)
        assert dt is not None
        self.assertEqual(dt.tzinfo, timezone(timedelta(hours=-5)))
        self.assertEqual(
            _tz_from_clock({"timezone": "EST-05:00"}),
            timezone(timedelta(hours=-5)),
        )
        self.assertEqual(
            _tz_from_clock({"timezone": "NST-03:30"}),
            timezone(-timedelta(hours=3, minutes=30)),
        )
        self.assertEqual(
            _tz_from_clock({"timezone": "UTC-00:30"}),
            timezone(-timedelta(minutes=30)),
        )
        self.assertEqual(
            _tz_from_clock({"timezone": "UTC+00:00"}),
            timezone(timedelta(0)),
        )

        # End-to-end: log timestamp in EST-05:00 uses the negative device timezone
        # rather than falling back to UTC+08:00.
        log_line = (
            "%Aug 14 16:30:00:000 2026 SITE-A-SW "
            "OPTMOD/4/PHONY_MODULE: recent in EST"
        )
        parsed = parse_h3c_standard({"clock": text, "logbuffer": log_line})
        self.assertEqual(parsed["clock"]["timezone"], "EST-05:00")
        self.assertEqual(parsed["clock"]["device_time"], "2026-08-14 16:38:34-05:00")
        self.assertEqual(parsed["alarms"]["recent_log_last_24h_count"], 1)

    def test_garbage_timestamp_none(self) -> None:
        self.assertIsNone(parse_h3c_log_timestamp("no timestamp here", _TZ8))
        self.assertIsNone(parse_h3c_clock_line("not a clock"))


class TestH3CStandardParser(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = _load_dev01_raw()
        self.parsed = parse_h3c_standard(self.raw, now=_NOW)

    def test_irf_stack(self) -> None:
        stack = self.parsed["stack"]
        self.assertEqual(stack["stack_type"], "irf")
        self.assertEqual(stack["raw_source"], "irf_configuration")
        self.assertEqual(len(stack["members"]), 1)
        self.assertEqual(stack["members"][0]["chassis_id"], 1)
        self.assertEqual(stack["members"][0]["priority"], 1)
        self.assertEqual(stack["members"][0]["irf_port1"], "disable")

    def test_environment(self) -> None:
        env = self.parsed["environment"]
        self.assertEqual(env["power"]["present"], 2)
        self.assertEqual(env["power"]["count"], 4)
        self.assertEqual(env["fans"]["present"], 1)
        self.assertEqual(env["fans"]["items"][0]["id"], "FAN0")
        temp = env["temperature"]
        self.assertEqual(temp["source"], "environment")
        self.assertEqual(temp["count"], 14)
        self.assertEqual(temp["abnormal"], 0)
        self.assertEqual(temp["max_c"], 47)

    def test_alarm_info_rows(self) -> None:
        alarms = self.parsed["alarms"]
        self.assertEqual(alarms["active_count"], 2)
        self.assertEqual(alarms["max_severity"], "INFO")
        self.assertTrue(any("Power 2" in s for s in alarms["active_sample"]))

    def test_logs_24h_filter(self) -> None:
        alarms = self.parsed["alarms"]
        self.assertGreater(alarms["log_count"], 5)
        self.assertEqual(alarms["time_filter"], "parsed")
        self.assertEqual(alarms["recent_log_last_24h_count"], alarms["log_count"])
        far = parse_h3c_standard(
            self.raw, now=datetime(2026, 8, 20, 12, 0, tzinfo=_TZ8)
        )
        self.assertEqual(far["alarms"]["recent_log_last_24h_count"], 0)
        self.assertEqual(far["alarms"]["time_filter"], "parsed")

    def test_clock_and_ntp(self) -> None:
        clock = self.parsed["clock"]
        self.assertEqual(clock["device_time"], "2026-08-14 16:38:34+08:00")
        self.assertEqual(clock["timezone"], "bj+08:00")
        self.assertTrue(clock["ntp_synchronized"])
        self.assertIn("synchronized", clock["ntp_detail"] or "")
        self.assertIn("4", clock["ntp_detail"] or "")

    def test_empty_and_garbage_do_not_raise(self) -> None:
        empty = parse_h3c_standard({}, now=_NOW)
        self.assertEqual(empty["alarms"]["active_count"], 0)
        self.assertEqual(empty["stack"]["stack_type"], None)
        self.assertEqual(empty["clock"]["ntp_synchronized"], None)
        junk = parse_h3c_standard(
            {"alarm": "???", "logbuffer": "hello", "clock": "xx"},
            now=_NOW,
        )
        self.assertEqual(junk["alarms"]["time_filter"], "none")
        self.assertIn("stack", junk)


class TestH3CS5120EIMultiline(unittest.TestCase):
    """S5120-EI (dev-14/15): ``display fan``/``display power`` multi-line."""

    def setUp(self) -> None:
        d = Path(__file__).resolve().parent / "fixtures" / "h3c_s5120ei_standard"
        self.raw = {
            "fan": (d / "fan.txt").read_text(encoding="utf-8"),
            "power": (d / "power.txt").read_text(encoding="utf-8"),
        }
        self.parsed = parse_h3c_standard(self.raw, now=_NOW)

    def test_fan_fault_multiline(self) -> None:
        fans = self.parsed["environment"]["fans"]
        self.assertEqual(fans["count"], 1)
        item = fans["items"][0]
        self.assertEqual(item["chassis"], 1)
        self.assertEqual(item["id"], "FAN1")
        self.assertEqual(item["online"], "Present")
        self.assertEqual(item["state"], "Fault")

    def test_power_multiline(self) -> None:
        power = self.parsed["environment"]["power"]
        self.assertEqual(power["count"], 1)
        item = power["items"][0]
        self.assertEqual(item["chassis"], 1)
        self.assertEqual(item["id"], "PWR1")
        self.assertEqual(item["state"], "Normal")

    def test_sources_named_by_outputs_key(self) -> None:
        env = self.parsed["environment"]
        self.assertEqual(env["power"]["source"], "power")
        self.assertEqual(env["fans"]["source"], "fan")


class TestH3CS5130SMultiline(unittest.TestCase):
    """S5130S (dev-19): ``Fan n:`` / ``State : X`` block under ``Slot n:``."""

    def test_fan_all_normal(self) -> None:
        d = Path(__file__).resolve().parent / "fixtures" / "h3c_s5130s_standard"
        raw = {"fan": (d / "fan.txt").read_text(encoding="utf-8")}
        fans = parse_h3c_standard(raw, now=_NOW)["environment"]["fans"]
        self.assertEqual(fans["source"], "fan")
        self.assertEqual(fans["count"], 1)
        self.assertTrue(
            all(str(i["state"]).lower() == "normal" for i in fans["items"])
        )
        self.assertEqual(fans["items"][0]["id"], "FAN1")
        self.assertEqual(fans["items"][0]["chassis"], 1)


class TestCollectH3CStandardWiring(unittest.TestCase):
    def test_writes_standard_json(self) -> None:
        raw = _load_dev01_raw()
        command_out = {
            "display device": raw["device"],
            "display irf": "% Incomplete command found at '^' position.\n",
            "display irf configuration": raw["irf_configuration"],
            "display power": raw["power"],
            "display power-supply": "% Unrecognized command found at '^' position.\n",
            "display fan": raw["fan"],
            "display environment": raw["environment"],
            "display alarm": raw["alarm"],
            "display trapbuffer size 50": "% Unrecognized command found at '^' position.\n",
            "display logbuffer size 50": raw["logbuffer"],
            "display clock": raw["clock"],
            "display ntp status": raw["ntp"],
            "display ntp-service status": "% Unrecognized command found at '^' position.\n",
        }
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        json.dump(
            [
                {
                    "id": "dev-01",
                    "hostname": "SITE-A-9F-BG-Agg-S10506",
                    "management_ip": "10.0.0.1",
                    "vendor": "H3C",
                    "model": "S10506",
                    "device_type": "switch",
                    "enabled": True,
                    "username": "nmclaw",
                    "ssh_port": 22,
                    "ssh_key": "nmclaw_rsa",
                }
            ],
            tmp,
            ensure_ascii=False,
        )
        tmp.close()
        work = Path(tempfile.mkdtemp())
        key = work / "dummy_key"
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
                profile="standard",
                inventory_path=Path(tmp.name),
                settings={"ssh": {}},
                day=datetime(2026, 8, 14).date(),
                project_root=work,
            )

        self.assertTrue(result.success)
        data = work / "data" / "2026-08-14" / "dev-01"
        for name in (
            "stack.json",
            "environment.json",
            "alarms.json",
            "clock.json",
            "meta_standard.json",
        ):
            self.assertTrue((data / name).is_file(), name)
        stack = json.loads((data / "stack.json").read_text(encoding="utf-8"))
        self.assertEqual(stack["stack_type"], "irf")
        alarms = json.loads((data / "alarms.json").read_text(encoding="utf-8"))
        self.assertEqual(alarms["active_count"], 2)
        meta = json.loads((data / "meta_standard.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["profile"], "standard")
        by_name = {c["name"]: c for c in meta["commands"]}
        self.assertFalse(by_name["irf"]["ok"])
        self.assertTrue(by_name["irf_configuration"]["ok"])
        self.assertTrue(by_name["alarm"]["ok"])


class TestH3CFallbackGuards(unittest.TestCase):
    """LAN-304 regressions: CLI-rejected primary fallback guards for H3C standard parser."""

    _CLI_ERR = "% Unrecognized command found at '^' position.\n"

    def test_irf_configuration_cli_rejected_falls_back_to_irf(self) -> None:
        raw = _load_dev01_raw()
        diags: list[object] = []
        parsed = parse_h3c_standard(
            {"irf_configuration": self._CLI_ERR, "irf": raw["irf_configuration"]},
            now=_NOW,
            diagnostics=diags,  # type: ignore[arg-type]
        )
        stack = parsed["stack"]
        self.assertEqual(stack["stack_type"], "irf")
        self.assertEqual(stack["raw_source"], "irf")
        self.assertEqual(len(stack["members"]), 1)
        stack_diag = next(d for d in diags if getattr(d, "section", None) == "stack")
        self.assertEqual(getattr(stack_diag, "status"), "ok")
        self.assertEqual(getattr(stack_diag, "fallback_fields"), ("stack",))
        self.assertIn("fallback_source_used", getattr(stack_diag, "notes"))

    def test_irf_both_cli_rejected_records_cli_reject(self) -> None:
        diags: list[object] = []
        parsed = parse_h3c_standard(
            {"irf_configuration": self._CLI_ERR, "irf": self._CLI_ERR},
            now=_NOW,
            diagnostics=diags,  # type: ignore[arg-type]
        )
        self.assertIsNone(parsed["stack"]["stack_type"])
        self.assertEqual(parsed["stack"]["members"], [])
        stack_diag = next(d for d in diags if getattr(d, "section", None) == "stack")
        self.assertEqual(getattr(stack_diag, "status"), "not_evaluated")
        self.assertIn("cli_reject_in_raw", getattr(stack_diag, "notes"))

    def test_power_cli_rejected_falls_back_to_power_supply(self) -> None:
        raw = _load_dev01_raw()
        diags: list[object] = []
        parsed = parse_h3c_standard(
            {"power": self._CLI_ERR, "power_supply": raw["power"]},
            now=_NOW,
            diagnostics=diags,  # type: ignore[arg-type]
        )
        power = parsed["environment"]["power"]
        self.assertEqual(power["source"], "power_supply")
        self.assertGreater(power["count"], 0)
        power_diag = next(d for d in diags if getattr(d, "section", None) == "power")
        self.assertEqual(getattr(power_diag, "status"), "ok")
        self.assertEqual(getattr(power_diag, "fallback_fields"), ("power",))
        self.assertIn("fallback_source_used", getattr(power_diag, "notes"))

    def test_power_cli_rejected_with_blank_fallback_preserves_cli_reject_note(self) -> None:
        diags: list[object] = []
        parsed = parse_h3c_standard(
            {"power": self._CLI_ERR, "power_supply": ""},
            now=_NOW,
            diagnostics=diags,  # type: ignore[arg-type]
        )
        self.assertEqual(parsed["environment"]["power"]["count"], 0)
        power_diag = next(d for d in diags if getattr(d, "section", None) == "power")
        self.assertEqual(getattr(power_diag, "status"), "not_evaluated")
        self.assertIn("cli_reject_in_raw", getattr(power_diag, "notes"))

    def test_ntp_cli_rejected_falls_back_to_ntp_service(self) -> None:
        ntp_svc = (
            " Clock status: synchronized\n"
            " Clock stratum: 2\n"
            " Reference clock ID: 192.0.2.20\n"
        )
        diags: list[object] = []
        parsed = parse_h3c_standard(
            {"ntp": self._CLI_ERR, "ntp_service": ntp_svc},
            now=_NOW,
            diagnostics=diags,  # type: ignore[arg-type]
        )
        clock = parsed["clock"]
        self.assertTrue(clock["ntp_synchronized"])
        self.assertEqual(clock["ntp_detail"], "synchronized; stratum=2; ref=192.0.2.20")
        ntp_diag = next(d for d in diags if getattr(d, "section", None) == "ntp")
        self.assertEqual(getattr(ntp_diag, "status"), "ok")
        self.assertEqual(getattr(ntp_diag, "fallback_fields"), ("ntp",))
        self.assertIn("fallback_source_used", getattr(ntp_diag, "notes"))

    def test_ntp_both_cli_rejected_clears_detail_and_records_cli_reject(self) -> None:
        diags: list[object] = []
        parsed = parse_h3c_standard(
            {"ntp": self._CLI_ERR, "ntp_service": self._CLI_ERR},
            now=_NOW,
            diagnostics=diags,  # type: ignore[arg-type]
        )
        self.assertIsNone(parsed["clock"]["ntp_synchronized"])
        self.assertIsNone(parsed["clock"]["ntp_detail"])
        ntp_diag = next(d for d in diags if getattr(d, "section", None) == "ntp")
        self.assertEqual(getattr(ntp_diag, "status"), "not_evaluated")
        self.assertIn("cli_reject_in_raw", getattr(ntp_diag, "notes"))


if __name__ == "__main__":
    unittest.main()
