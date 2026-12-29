"""LAN-254: the briefing says whom to handle first and why, not the faults again.

The prompt itself can only be judged on a real model (``eval_assist.py --briefing-cases``).
Here: what is sent, the made-up nights, the repeat finder, and that an answer which ignores
the format never breaks the cockpit.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_lan192_briefing import _settings  # noqa: E402

from aion.analysis.risk_engine import _risk_level  # noqa: E402  # the rule engine's own words
from aion.assist import briefing, evaluate  # noqa: E402
from aion.assist.briefing_cases import CASE_HOLDS, CASE_INVENTORY, CASES  # noqa: E402
from aion.assist.run import run_use_case  # noqa: E402
from aion.cockpit.assist_view import assemble_assist, briefing_item_id  # noqa: E402

_DAY = "2026-12-23"


class Host:
    """Fake model host: gives ``answer`` to every question and keeps what it was sent."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.sent: list[str] = []

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
        if url.endswith("/models"):
            return 200, b'{"data": []}'
        assert body is not None
        self.sent.append(body.decode("utf-8"))
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer, ensure_ascii=False)
        message = {"finish_reason": "stop", "message": {"role": "assistant", "content": text}}
        return 200, json.dumps({"choices": [message]}, ensure_ascii=False).encode("utf-8")


GOOD = {
    "summary": "先确认失联的核心设备，再处理接入设备。",
    "focus": [
        {"device_id": "dev-01", "note": "核心设备状态不明，影响面最大，先确认是否在线。"},
        {"device_id": "dev-04", "note": "设备仍在运行，先备好备件再更换。"},
    ],
    "commands": [{"device_id": "dev-04", "command": "show environment"}],
}
REPEATING = {
    "summary": "SITE-A-Core-S12700 采集失败，另有风扇故障。",
    "focus": [{"device_id": "dev-04", "note": "0/FAN0 需要更换。"}],
    "commands": [],
}


class PromptTests(unittest.TestCase):
    def test_new_prompt_version(self) -> None:
        self.assertEqual(briefing.PROMPT_VERSION, "briefing-v4")
        self.assertEqual(briefing.USE_CASE.max_tokens, 24000)

    def test_the_prompt_never_breaks_its_own_rules(self) -> None:
        # The wording it offers for a quiet night and the good example hold no figure and no fault name.
        self.assertIn("没有需要优先处理的设备。", briefing.SYSTEM_PROMPT)
        good = briefing.SYSTEM_PROMPT.split("- 好：「")[1].split("」")[0]
        case = briefing.briefing_input(CASES["one-fault"])
        self.assertEqual(briefing.repeats({"summary": good}, case), [])

    def test_a_reason_has_the_rule_engines_impact_to_stand_on(self) -> None:
        data = briefing.briefing_input(CASES["one-fault"])
        self.assertEqual(data["risks"][0]["impact"], "散热能力下降，可能导致温度升高、降频或硬件损坏。")

    def test_answer_limits_are_unchanged(self) -> None:
        # The page is laid out for these; a longer answer is refused, never cut in half.
        props = briefing.ANSWER_SCHEMA["properties"]
        self.assertEqual(props["summary"]["maxLength"], 400)
        self.assertEqual((props["focus"]["maxItems"], props["focus"]["items"]["properties"]["note"]["maxLength"]), (5, 120))


class HoldTests(unittest.TestCase):
    """A risk on hold is not something to handle: it never reaches the model."""

    def _input(self, *holds: dict[str, Any], night: str = "several-faults", **analysis: Any) -> dict[str, Any]:
        return briefing.briefing_input({**CASES[night], **analysis}, list(holds))

    def _ids(self, data: dict[str, Any]) -> list[str]:
        return [r["device_id"] for r in data["risks"]]

    def test_active_hold_is_counted_and_not_named(self) -> None:
        data = self._input({"device_id": "dev-04", "code": "env_fan_fault", "state": "active", "note": "机柜#3"})
        self.assertEqual((self._ids(data), data["on_hold"]), (["dev-05", "dev-02", "dev-06"], 1))
        text = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("dev-04", text)
        self.assertNotIn("机柜", text)

    def test_a_hold_that_is_due_or_over_does_not_count(self) -> None:
        for state in ("expired", "ended"):
            data = self._input({"device_id": "dev-04", "code": "env_fan_fault", "state": state})
            self.assertEqual((self._ids(data)[0], data["on_hold"]), ("dev-04", 0))

    def test_a_hold_is_for_one_risk_of_one_device(self) -> None:
        data = self._input({"device_id": "dev-04", "code": "cpu_critical", "state": "active"})
        self.assertIn("dev-04", self._ids(data))

    def test_a_new_port_inside_a_held_risk_brings_it_back(self) -> None:
        row = {"device_id": "dev-04", "code": "alarm_port_down", "severity": "P2", "problem": "端口近期 Down", "trend": "continuing"}
        held = {"device_id": "dev-04", "code": "alarm_port_down", "state": "active"}
        trend = {"available": True, "new": [{**row, "port": "GE1"}]}
        self.assertEqual(self._ids(self._input(held, risks=[row], trend=trend)), ["dev-04"])
        self.assertEqual(self._ids(self._input(held, risks=[row], trend={"available": True, "new": []})), [])

    def test_everything_on_hold_reads_as_a_quiet_night(self) -> None:
        data = self._input({"device_id": "dev-04", "code": "env_fan_fault", "state": "active"}, night="one-fault")
        self.assertEqual((data["risks"], data["on_hold"]), ([], 1))

    def test_nothing_else_tells_of_a_risk_on_hold(self) -> None:
        # Busiest devices, level, rate and counts are worked out with every risk of the night.
        data = briefing.briefing_input(CASES["held-busy"], CASE_HOLDS["held-busy"])
        self.assertEqual(CASES["held-busy"]["top_cpu"][0]["device_id"], "dev-04")
        text = json.dumps(data, ensure_ascii=False)
        for word in ("dev-04", "SITE-A-7F-Access-LSW6600", "88"):
            self.assertNotIn(word, text)
        self.assertEqual([r["device_id"] for r in data["top_cpu_percent"]], ["dev-02", "dev-05", "dev-01"])
        self.assertEqual((data["risk_level"], data["risk_total"], data["on_hold"]), ("HIGH", 1, 1))

        data = briefing.briefing_input(CASES["all-held"], CASE_HOLDS["all-held"])
        self.assertEqual((data["risk_level"], data["risk_total"], data["risks"], data["on_hold"]), ("LOW", 0, [], 2))
        self.assertFalse({"healthy_devices", "healthy_rate_percent", "trend"} & set(data))
        self.assertEqual(set(data["counts"]), {"inspected", "backup_changed"})

    def test_the_other_risk_of_a_device_on_hold_is_still_sent(self) -> None:
        fan, cpu = CASES["one-fault"]["risks"][0], CASES["one-held"]["risks"][1]
        both = [fan, {**cpu, "device_id": "dev-04", "hostname": fan["hostname"]}]
        data = self._input({"device_id": "dev-04", "code": "env_fan_fault", "state": "active"}, night="held-busy", risks=both)
        self.assertEqual([(r["device_id"], r["severity"]) for r in data["risks"]], [("dev-04", "P2")])
        self.assertEqual((data["risk_level"], data["on_hold"]), ("MEDIUM", 1))

    def test_a_held_failure_or_backup_takes_its_figures_along(self) -> None:
        lost = {"device_id": "dev-03", "code": "collect_fail", "state": "active"}
        self.assertNotIn("collection", self._input(lost, night="collect-failed"))
        row = {"device_id": "dev-03", "code": "backup_missing", "severity": "P2", "problem": "配置备份未采集"}
        self.assertNotIn("backup_summary", self._input({**lost, "code": "backup_missing"}, risks=[row]))

    def test_without_a_hold_the_figures_are_the_reports(self) -> None:
        data = self._input()
        night = CASES["several-faults"]
        self.assertEqual((data["risk_level"], data["counts"], data["risk_total"]), (night["risk_level"], night["counts"], 4))
        self.assertEqual((data["healthy_devices"], data["trend"]), (night["healthy_devices"], night["trend"]["counts"]))

    def test_the_level_words_are_the_rule_engines(self) -> None:
        for level in ("P0", "P1", "P2", "P3"):
            self.assertEqual(briefing._LEVEL_WORD.get(level, "LOW"), _risk_level([{"severity": level}]))
        for name, night in CASES.items():
            self.assertEqual(night["risk_level"], _risk_level(night["risks"]), name)

    def test_the_queue_builder_reads_the_list_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = root / "reports" / _DAY / "analysis.json"
            report.parent.mkdir(parents=True)
            body = {
                **CASES["several-faults"],
                "inspected": [
                    {"device_id": r["id"], "basic_status": "ok", "standard_status": "ok"}
                    for r in CASE_INVENTORY
                ],
            }
            report.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            holds = root / "config" / "holds" / "risk-holds.yaml"
            holds.parent.mkdir(parents=True)
            text = (
                "holds:\n  - device_id: dev-04\n    code: env_fan_fault\n    reason: 等备件\n"
                "    since: 2026-12-20\n    until: 2027-01-15\n    by: 值班\n"
            )
            holds.write_text(text, encoding="utf-8")
            [(_, data)] = briefing.build(root, _DAY, CASE_INVENTORY)
            self.assertEqual((self._ids(data)[0], data["on_hold"]), ("dev-05", 1))
            self.assertEqual(holds.read_text(encoding="utf-8"), text)

            holds.write_text("holds: [", encoding="utf-8")  # broken: nothing is held back, nothing fails
            [(_, data)] = briefing.build(root, _DAY, CASE_INVENTORY)
            self.assertEqual((self._ids(data)[0], data["on_hold"]), ("dev-04", 0))


class CaseTests(unittest.TestCase):
    def test_cases_cover_the_nights_of_the_ticket(self) -> None:
        def levels(name: str) -> list[str]:
            return [r["severity"] for r in briefing.briefing_input(CASES[name], CASE_HOLDS.get(name))["risks"]]

        self.assertEqual(levels("no-fault"), [])
        self.assertEqual(levels("hints-only"), ["P3"])
        self.assertEqual(levels("one-fault"), ["P1"])
        self.assertEqual(levels("several-faults"), ["P1", "P1", "P2", "P3"])
        self.assertEqual(levels("one-held"), ["P2"])
        self.assertEqual(levels("all-held"), [])
        self.assertEqual(levels("held-busy"), ["P1"])
        self.assertEqual(levels("collect-failed"), ["P0", "P1", "P1"])

    def test_cases_use_the_codes_of_the_rule_engine(self) -> None:
        source = (_SRC / "aion" / "analysis" / "risk_engine.py").read_text(encoding="utf-8")
        for code in {r["code"] for night in CASES.values() for r in night["risks"]}:
            self.assertIn(f'code="{code}"', source)

    def test_a_device_nobody_asked_about_is_pointed_out(self) -> None:
        data = briefing.briefing_input(CASES["held-busy"], CASE_HOLDS["held-busy"])
        named = {"summary": "先处理汇聚设备。", "focus": [{"device_id": "dev-05", "note": "SITE-A-7F-Access-LSW6600 也要看。"}]}
        self.assertEqual(briefing.strangers(named, data, CASE_INVENTORY), ["dev-04"])
        self.assertEqual(briefing.strangers({"summary": "先处理 SITE-B-Agg-S7506。", "focus": []}, data, CASE_INVENTORY), [])

    def test_cases_hold_no_real_address(self) -> None:
        text = json.dumps([CASE_INVENTORY, CASES], ensure_ascii=False)
        for row in CASE_INVENTORY:
            self.assertTrue(row["management_ip"].startswith("192.0.2."))
            self.assertTrue(row["hostname"].startswith("SITE-"))
        self.assertNotIn("10.", text)

    def test_repeats_are_found_and_hostnames_are_not_repeats(self) -> None:
        data = briefing.briefing_input(CASES["collect-failed"])
        self.assertEqual(briefing.repeats(GOOD, data), [])
        self.assertEqual(
            [row.split(":")[0] for row in briefing.repeats(REPEATING, data)],
            ["dev-01", "dev-03", "dev-04"],
        )
        named = {"summary": "先看 SITE-A-7F-Access-LSW6600。", "focus": []}
        self.assertEqual(briefing.repeats(named, data), [])

    def test_a_figure_said_again_is_a_repeat(self) -> None:
        data = briefing.briefing_input(CASES["several-faults"])
        said = {"summary": "先处理出口。", "focus": [{"device_id": "dev-02", "note": "已经到 91%，先看进程。"}]}
        self.assertEqual(briefing.repeats(said, data), ["dev-02: 91"])

    def test_eval_prints_every_case_in_full(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "settings.yaml"
            token = Path(tmp) / "t"
            token.write_text("sk-test\n", encoding="utf-8")
            config.write_text(
                "assist:\n  enabled: false\n  current: m\n  hosts:\n    m:\n      base_url: http://192.0.2.200:1234/v1\n"
                f"      model: local\n      token_file: {json.dumps(str(token))}\n      levels: [summary]\n",
                encoding="utf-8",
            )
            out, report = io.StringIO(), Path(tmp) / "cases.json"
            with redirect_stdout(out), redirect_stderr(out):
                code = evaluate.main(["--briefing-cases", "--config", str(config), "--out", str(report)], transport=Host(REPEATING))
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("== collect-failed: ok", out.getvalue())
            self.assertIn("repeats the risk: dev-04", out.getvalue())
            # On the nights with that fan on hold its device was not sent, so naming it is refused.
            self.assertIn("5/8 passed the checks, 3 repeat a risk, 4 name another device", out.getvalue())
            self.assertIn("names a device without a risk to handle: dev-01", out.getvalue())
            rows = json.loads(report.read_text(encoding="utf-8"))["rows"]
            self.assertEqual([row["day"] for row in rows], list(CASES))
            self.assertEqual(rows[0]["answer"]["focus"][0]["device_id"], "dev-04")


class AnswerTests(unittest.TestCase):
    """The page for any answer: shown when it passes the checks, a state when it does not."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.names = {row["id"]: row["hostname"] for row in CASE_INVENTORY}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def ask(self, answer: Any) -> str:
        host = Host(answer)
        result = run_use_case(
            _settings(self.root), briefing.USE_CASE, briefing.briefing_input(CASES["collect-failed"]),
            inventory=CASE_INVENTORY, transport=host, evaluation=True,
        )
        for row in CASE_INVENTORY:
            self.assertNotIn(row["hostname"], host.sent[0])
        return result.status

    def view(self, answer: Any) -> dict[str, Any]:
        path = self.root / "reports" / _DAY / "assist" / f"{briefing_item_id(_DAY)}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"status": "ok", "answer": answer}, ensure_ascii=False), encoding="utf-8")
        return assemble_assist(self.root, _DAY, self.names)["briefing"]

    def test_good_and_repeating_answers_are_both_kept(self) -> None:
        self.assertEqual(self.ask(GOOD), "ok")
        self.assertEqual(self.ask(REPEATING), "ok")  # style only: an old-style answer still shows

    def test_answers_off_the_format_are_refused(self) -> None:
        for name, answer in {
            "not json": "先处理核心设备。",
            "no focus": {"summary": "先处理核心设备。", "commands": []},
            "too long": {**GOOD, "summary": "长" * 401},
            "extra key": {**GOOD, "level": "P0"},
            "unknown device": {**GOOD, "focus": [{"device_id": "dev-99", "note": "x"}]},
            "invented figure": {**GOOD, "summary": "预计 37 台受影响。"},
        }.items():
            with self.subTest(name):
                self.assertEqual(self.ask(answer), "failed")

    def test_a_kept_answer_of_any_shape_still_opens(self) -> None:
        view = self.view({"summary": "先处理核心设备", "focus": "dev-01", "commands": [1, {"device_id": "dev-01"}, None]})
        self.assertEqual((view["summary"], view["focus"], view["commands"]), ("先处理核心设备", [], []))
        self.assertEqual(self.view({"summary": 5})["state"], "none")
        self.assertEqual(self.view([1, 2])["state"], "none")
        shown = self.view(GOOD)
        self.assertEqual(shown["focus"][0]["hostname"], "SITE-A-Core-S12700")


if __name__ == "__main__":
    unittest.main()
