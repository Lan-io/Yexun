"""LAN-199: fault guidance cards (summary level, pseudonymized) and the cockpit card data.

One queue item per risk row of the day's ``analysis.json`` (worst first, capped): the
rule engine's own words about that risk plus the device model; no hostname, address or
raw alarm text. Recorded fake answers cover the kept card and every check that drops an
answer (write command, another device's command, invented number, a change suggested in
the steps, empty causes). An unchanged risk is explained once and the card stands for
later days. Nothing changes risks, levels or the report.
"""

from __future__ import annotations

import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.assist import evaluate, fault_guide  # noqa: E402
from aion.assist.queue import item_id, run_once  # noqa: E402
from aion.assist.run import run_use_case  # noqa: E402
from aion.assist.settings import DataLevel  # noqa: E402
from aion.assist.usecases import REGISTRY  # noqa: E402
from aion.cockpit.assist_view import assemble_assist, fault_item_id, fault_key  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402
from aion.inventory import inventory_file, load_inventory  # noqa: E402
from test_lan192_briefing import _settings  # noqa: E402

_TODAY = date(2026, 12, 14)
_DAY = _TODAY.isoformat()
_PREV = (_TODAY - timedelta(days=1)).isoformat()
_NOW = datetime(2026, 12, 14, 9, 0)

# Risk rows as the rule engine writes them (sample inventory: dev-01 Huawei S12700E,
# dev-02 Huawei USG9560, dev-04 DPtech LSW6600).
_RISKS: list[dict[str, Any]] = [
    {
        "device_id": "dev-04",
        "hostname": "sample-agg-01",
        "management_ip": "192.0.2.14",
        "vendor": "DPtech",
        "role": "aggregation",
        "severity": "P2",
        "code": "cpu_high",
        "problem": "CPU 使用率 86%（阈值 80%）",
        "impact": "控制面繁忙，可能影响协议收敛。",
        "recommendation": "查看 CPU 占用最高的任务。",
        "deduction": 5,
    },
    {
        "device_id": "dev-01",
        "hostname": "sample-core-01",
        "management_ip": "192.0.2.11",
        "vendor": "Huawei",
        "role": "core",
        "severity": "P1",
        "code": "alarm_port_down",
        "problem": "GigabitEthernet1/0/4 Down 3 次",
        "impact": "上联中断可能导致业务中断。",
        "recommendation": "核对端口与对端设备状态。",
        "deduction": 8,
        "alarm_kind": "port_down",
        "native_level": "2",
        "sample": "Dec 14 2026 sample-core-01 %%01IFNET/2/linkDown_active GigabitEthernet1/0/4 DOWN",
        "sample_full": "Dec 14 2026 sample-core-01 %%01IFNET/2/linkDown_active GigabitEthernet1/0/4 DOWN",
        "port": "GigabitEthernet1/0/4",
        "ports": ["GigabitEthernet1/0/4"] + [f"GigabitEthernet1/0/{i}" for i in range(10, 20)],
    },
    {
        "device_id": "dev-02",
        "hostname": "sample-fw-01",
        "management_ip": "192.0.2.12",
        "vendor": "Huawei",
        "role": "firewall",
        "severity": "P1",
        "code": "env_fan_fault",
        "problem": "FAN1 故障",
        "impact": "散热不足可能导致设备过热。",
        "recommendation": "现场检查风扇模块。",
        "deduction": 8,
    },
    {  # same device + code again: one card only
        "device_id": "dev-02",
        "severity": "P2",
        "code": "env_fan_fault",
        "problem": "FAN2 故障",
    },
    {"device_id": "dev-99", "severity": "P0", "code": "collect_fail", "problem": "不在清单"},
]


def _answer_for(user: dict[str, Any], mode: str) -> dict[str, Any]:
    device_id = user["device_id"]
    verb = "show" if user.get("vendor") == "DPtech" else "display"
    target = (user.get("ports") or [""])[0]
    command = f"{verb} interface {target}".strip() if target else f"{verb} device"
    answer: dict[str, Any] = {
        "causes": [f"{user.get('model', '')} 上的 {user['code']} 常见于线缆或模块问题"],
        "steps": ["查看端口状态与对端设备", "现场检查线缆与光模块"],
        "commands": [{"device_id": device_id, "command": command}],
    }
    if mode == "write_command":
        answer["commands"][0]["command"] = "undo shutdown"
    elif mode == "other_device":
        answer["commands"][0]["device_id"] = "dev-03"
        answer["commands"][0]["command"] = "display device"
    elif mode == "invented_number":
        answer["commands"][0]["command"] = f"{verb} interface GigabitEthernet9/9/77"
    elif mode == "restart":
        answer["steps"].append("如仍异常可重启设备")
    elif mode == "cause_advice":
        answer["causes"].append("建议重启设备恢复端口")
    elif mode == "cause_factual_reboot":
        answer["causes"] = ["对端设备重启或断电，导致链路中断"]
    elif mode == "no_causes":
        answer["causes"] = []
    elif mode == "html":
        answer["causes"] = ["<b>光模块</b> 老化"]
    return answer


class FaultHost:
    """Fake model host: answers fault guidance inputs (``code`` key); others get an invalid answer."""

    def __init__(self, mode: str = "ok", probe_status: int = 200) -> None:
        self.mode = mode
        self.probe_status = probe_status
        self.sent: list[dict[str, Any]] = []
        self.system: list[str] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        if url.endswith("/models"):
            return self.probe_status, b'{"data": []}'
        assert body is not None
        messages = json.loads(body.decode("utf-8"))["messages"]
        user = json.loads(messages[1]["content"])
        if "code" in user:
            self.sent.append(user)
            self.system.append(messages[0]["content"])
            answer: dict[str, Any] = _answer_for(user, self.mode)
        else:
            answer = {"nope": True}
        env = {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}}]}
        return 200, json.dumps(env, ensure_ascii=False).encode("utf-8")


class _Root(unittest.TestCase):
    _base: Path
    _tmp_cls: tempfile.TemporaryDirectory[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_cls = tempfile.TemporaryDirectory()
        cls._base = Path(cls._tmp_cls.name) / "sample"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            build_sample_dataset(cls._base, days=2, today=_TODAY)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp_cls.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.root = self.dir / "root"
        shutil.copytree(self._base, self.root)
        self.inventory = load_inventory(inventory_file(self.root))
        for day in (_PREV, _DAY):
            self.set_risks(day, _RISKS)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def analysis_path(self, day: str) -> Path:
        return self.root / "reports" / day / "analysis.json"

    def set_risks(self, day: str, risks: list[dict[str, Any]]) -> None:
        path = self.analysis_path(day)
        analysis = json.loads(path.read_text(encoding="utf-8"))
        analysis["risks"] = copy.deepcopy(risks)
        path.write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")

    def run_fault(self, host: FaultHost, now: datetime = _NOW):  # type: ignore[no-untyped-def]
        return run_once(
            self.root,
            _settings(self.dir),
            self.inventory,
            {fault_guide.NAME: REGISTRY[fault_guide.NAME]},
            now=now,
            lock_busy=lambda: False,
            transport=host,
        )

    def inputs(self, day: str = _DAY) -> list[tuple[str, dict[str, Any]]]:
        return fault_guide.build(self.root, day, self.inventory)  # type: ignore[return-value]


class InputTests(_Root):
    def test_registered_at_summary_level(self) -> None:
        reg = REGISTRY["fault_guide"]
        self.assertEqual(reg.use_case.level, DataLevel.SUMMARY)
        self.assertEqual(reg.eval_entries, 3)
        self.assertEqual(reg.use_case.prompt_version, "fault-guide-v2")

    def test_cockpit_key_and_item_id_match_the_queue(self) -> None:
        for dev, code in (("dev-01", "alarm_port_down"), ("dev x/1", "a b"), ("d" * 90, "c" * 40)):
            key = fault_guide.risk_key(dev, code)
            self.assertEqual(fault_key(dev, code), key)
            self.assertEqual(fault_item_id(_DAY, dev, code), item_id(_DAY, fault_guide.NAME, key))

    def test_one_per_risk_worst_first_known_devices_only(self) -> None:
        entries = self.inputs()
        self.assertEqual(
            [k for k, _ in entries],
            ["dev-01_alarm_port_down", "dev-02_env_fan_fault", "dev-04_cpu_high"],
        )
        self.assertEqual(entries[1][1]["problem"], "FAN1 故障")  # the worse row of the pair

    def test_input_is_summary_level_only(self) -> None:
        _key, port = self.inputs()[0]
        text = json.dumps(port, ensure_ascii=False)
        for absent in ("sample-core-01", "192.0.2.11", "linkDown_active", "deduction"):
            self.assertNotIn(absent, text)
        self.assertNotIn("date", port)  # an unchanged risk keeps the same input hash
        self.assertEqual(port["model"], "S12700E")  # from the inventory
        self.assertEqual(port["vendor"], "Huawei")
        self.assertEqual(len(port["ports"]), fault_guide.MAX_PORTS)

    def test_capped(self) -> None:
        many = [
            {"device_id": "dev-01", "severity": "P3", "code": f"code_{i:02d}", "problem": "x"} for i in range(15)
        ]
        self.set_risks(_DAY, many)
        self.assertEqual(len(self.inputs()), fault_guide.MAX_RISKS)

    def test_builder_needs_that_days_analysis(self) -> None:
        self.assertEqual(fault_guide.build(self.root, "2026-12-01", self.inventory), [])
        self.analysis_path(_DAY).write_text(json.dumps({"date": _PREV, "risks": _RISKS}), encoding="utf-8")
        self.assertEqual(self.inputs(), [])


class QueueAndCardTests(_Root):
    def test_kept_cards_show_under_their_risk_rows(self) -> None:
        before = self.analysis_path(_DAY).read_bytes()
        host = FaultHost()
        report = self.run_fault(host)
        self.assertEqual((report.enqueued, report.done, report.failed), (3, 3, 0), report.line())
        self.assertIn("故障指导", host.system[0])
        for sent in host.sent:  # pseudonymized: the sample hostnames never leave
            self.assertNotIn("sample-", json.dumps(sent, ensure_ascii=False))

        result = json.loads(
            (self.root / "reports" / _DAY / "assist" / f"{fault_item_id(_DAY, 'dev-01', 'alarm_port_down')}.json").read_text(encoding="utf-8")
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["label"], "AI 解读 · 仅供参考")
        self.assertEqual(result["answer"]["risk"]["code"], "alarm_port_down")  # copied from the input

        names = {r["id"]: r["hostname"] for r in self.inventory}
        cards = assemble_assist(self.root, _DAY, names)["fault_guides"]
        self.assertEqual(set(cards), {"dev-01::alarm_port_down", "dev-02::env_fan_fault", "dev-04::cpu_high"})
        port = cards["dev-01::alarm_port_down"]
        self.assertEqual(port["state"], "done")
        self.assertEqual(port["from_day"], _DAY)
        self.assertEqual(port["commands"], [{"device_id": "dev-01", "command": "display interface GigabitEthernet1/0/4", "hostname": "sample-core-01"}])
        self.assertEqual(cards["dev-04::cpu_high"]["commands"][0]["command"], "show device")
        self.assertEqual(self.analysis_path(_DAY).read_bytes(), before)  # risks untouched

    def test_unchanged_risk_is_explained_once(self) -> None:
        yesterday = datetime(2026, 12, 13, 9, 0)
        self.assertEqual(self.run_fault(FaultHost(), now=yesterday).done, 3)
        host = FaultHost()
        report = self.run_fault(host)
        self.assertEqual((report.enqueued, len(host.sent)), (0, 0))
        card = assemble_assist(self.root, _DAY)["fault_guides"]["dev-01::alarm_port_down"]
        self.assertEqual((card["state"], card["from_day"]), ("done", _PREV))

        changed = copy.deepcopy(_RISKS)
        changed[1]["problem"] = "GigabitEthernet1/0/4 Down 5 次"
        self.set_risks(_DAY, changed)
        self.assertEqual(self.run_fault(FaultHost()).enqueued, 1)
        card = assemble_assist(self.root, _DAY)["fault_guides"]["dev-01::alarm_port_down"]
        self.assertEqual(card["from_day"], _DAY)
        # Looking back at yesterday still shows yesterday's card, never a later one.
        self.assertEqual(assemble_assist(self.root, _PREV)["fault_guides"]["dev-01::alarm_port_down"]["from_day"], _PREV)

    def test_card_only_for_the_risk_as_it_is_that_day(self) -> None:
        # Review fix: the newest item by key alone could explain other risk content.
        self.run_fault(FaultHost(), now=datetime(2026, 12, 13, 9, 0))  # A on the previous day
        changed = copy.deepcopy(_RISKS)
        changed[0]["problem"] = "CPU 使用率 97%（阈值 80%）"
        self.set_risks(_DAY, changed)  # B today; the daytime task has not run today
        self.assertNotIn("dev-04::cpu_high", assemble_assist(self.root, _DAY)["fault_guides"])
        self.assertEqual(self.run_fault(FaultHost()).enqueued, 1)  # B explained today
        self.assertEqual(assemble_assist(self.root, _DAY)["fault_guides"]["dev-04::cpu_high"]["from_day"], _DAY)

        self.set_risks(_DAY, _RISKS)  # back to A: its hash was seen, nothing new is queued
        self.assertEqual(self.run_fault(FaultHost(), now=_NOW + timedelta(hours=6)).enqueued, 0)
        card = assemble_assist(self.root, _DAY)["fault_guides"]["dev-04::cpu_high"]
        self.assertEqual((card["state"], card["from_day"]), ("done", _PREV))  # A's card, not B's

    def test_card_follows_the_worse_row_of_a_pair(self) -> None:
        self.run_fault(FaultHost())
        rows = copy.deepcopy(_RISKS)
        rows[2], rows[3] = rows[3], rows[2]  # the P2 FAN2 row now comes before the P1 FAN1 row
        self.set_risks(_DAY, rows)
        self.assertEqual(assemble_assist(self.root, _DAY)["fault_guides"]["dev-02::env_fan_fault"]["state"], "done")

    def test_queued_state_and_risk_without_item(self) -> None:
        report = self.run_fault(FaultHost(probe_status=503))
        self.assertEqual(report.outcome, "offline")
        cards = assemble_assist(self.root, _DAY)["fault_guides"]
        self.assertEqual(cards["dev-01::alarm_port_down"]["state"], "queued")
        self.assertNotIn("causes", cards["dev-01::alarm_port_down"])
        self.assertNotIn("dev-99::collect_fail", cards)

    def test_not_in_use(self) -> None:
        self.assertEqual(assemble_assist(self.root, _DAY)["fault_guides"], {})

    def test_failed_answers_leave_no_card_text(self) -> None:
        for _ in range(3):
            self.run_fault(FaultHost("write_command"))
        card = assemble_assist(self.root, _DAY)["fault_guides"]["dev-01::alarm_port_down"]
        self.assertEqual(card["state"], "failed")
        self.assertNotIn("causes", card)


class CheckTests(_Root):
    def _run(self, mode: str):  # type: ignore[no-untyped-def]
        _key, model_input = self.inputs()[0]
        return run_use_case(
            _settings(self.dir), fault_guide.USE_CASE, model_input, inventory=self.inventory, transport=FaultHost(mode)
        )

    def test_good_answer_passes(self) -> None:
        self.assertEqual(self._run("ok").status, "ok")
        self.assertEqual(self._run("cause_factual_reboot").status, "ok")

    def test_bad_answers_are_dropped(self) -> None:
        expect = {
            "write_command": "not read-only",
            "other_device": "not the risk's device",
            "invented_number": "numbers not in the input",
            "restart": "suggests a change (重启)",
            "cause_advice": "$.causes[1]: suggests a change (重启)",
            "no_causes": "$.causes: empty",
        }
        for mode, needle in expect.items():
            with self.subTest(mode=mode):
                result = self._run(mode)
                self.assertEqual(result.status, "failed")
                self.assertIsNone(result.answer)
                self.assertTrue(any(needle in e for e in result.errors), result.errors)

    def test_html_stays_plain_text(self) -> None:
        result = self._run("html")
        self.assertEqual(result.status, "ok")
        assert result.answer is not None
        self.assertEqual(result.answer["causes"], ["<b>光模块</b> 老化"])  # the cockpit renders text nodes


class EvalTests(_Root):
    def _config(self) -> Path:
        token = self.dir / "eval.token"
        token.write_text("sk-test\n", encoding="utf-8")
        path = self.dir / "settings.yaml"
        path.write_text(
            "assist:\n"
            "  enabled: false\n"
            "  current: dev-mac\n"
            "  hosts:\n"
            "    dev-mac:\n"
            "      base_url: http://192.0.2.200:1234/v1\n"
            "      model: ornith-1.5-35b-a3b-uncensored-mlx\n"
            f"      token_file: {json.dumps(str(token))}\n"
            "      levels: [summary, log]\n"
            "      personal: true\n",
            encoding="utf-8",
        )
        return path

    def _main(self, argv: list[str], host: FaultHost) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = evaluate.main(argv, transport=host)
        return code, out.getvalue()

    def test_three_worst_risks_per_day_and_compare_by_risk(self) -> None:
        cfg = self._config()
        before = self.dir / "before.json"
        one = ["--use-case", "fault_guide"]
        code, text = self._main(["--root", str(self.root), "--config", str(cfg), "--out", str(before), *one], FaultHost())
        self.assertEqual(code, 0, text)
        report = json.loads(before.read_text(encoding="utf-8"))
        self.assertEqual((report["runs"], report["passed"]), (6, 6))
        self.assertEqual({r["key"] for r in report["rows"]}, {"dev-01_alarm_port_down", "dev-02_env_fan_fault", "dev-04_cpu_high"})
        self.assertFalse((self.root / "assist").exists())

        code, text = self._main(["--root", str(self.root), "--config", str(cfg), "--compare", str(before), *one], FaultHost("restart"))
        self.assertEqual(code, 0, text)
        self.assertIn("fault_guide fault-guide-v2 0/6", text)
        self.assertIn(f"{_DAY} fault_guide dev-01_alarm_port_down: ok -> failed", text)


class BoundaryTests(unittest.TestCase):
    def test_nightly_side_and_cockpit_never_import_it(self) -> None:
        for rel in ("cockpit/assist_view.py", "report/renderer.py", "analysis/risk_engine.py"):
            text = (_SRC / "aion" / rel).read_text(encoding="utf-8")
            self.assertNotIn("from aion.assist", text)
            self.assertNotIn("import aion.assist", text)

    def test_prompt_forbids_changes(self) -> None:
        for word in ("只读", "不要建议重启", "不要改判"):
            self.assertIn(word, fault_guide.SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
