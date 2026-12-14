"""LAN-195: config change explanation and baseline explanation (config level).

Developed on fictional configs (``build_sample_dataset(fictional_configs=True)``). The
key property: a host that does not accept the config level (the Mac kind) never
receives a request for these two use cases: the queue does not even build them, and
``run_use_case`` refuses before sending. An ``eval_only`` host may take them, but only
through ``evaluate`` on a sample / demo root.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.analysis.backup_continuity import SENSITIVE_SNIPPET_PLACEHOLDER, mask_ciphers  # noqa: E402
from aion.assist import baseline_explain, config_change  # noqa: E402
from aion.assist.configs import GLOBAL_SECTION, section_headers  # noqa: E402
from aion.assist.evaluate import evaluate  # noqa: E402
from aion.assist.queue import load_items, run_once  # noqa: E402
from aion.assist.run import AssistRefused, run_use_case  # noqa: E402
from aion.assist.settings import AssistSettings, parse_assist  # noqa: E402
from aion.assist.usecases import REGISTRY  # noqa: E402
from aion.cockpit.assist_view import assemble_assist, baseline_item_id, config_item_id  # noqa: E402
from aion.config import ConfigError  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402
from aion.inventory import inventory_file, load_inventory  # noqa: E402

_TODAY = date(2026, 12, 14)
_NOW = datetime(2026, 12, 14, 9, 0)
_DAY = _TODAY.isoformat()
_CONFIG_CASES = {config_change.NAME, baseline_explain.NAME}


def _settings(dir_: Path, host: str) -> AssistSettings:
    """``mac``: summary + log, personal (today's dev Mac). ``win``: also config (the
    future Windows compute host). ``mac-eval``: config, but eval_only."""
    token = dir_ / "host.token"
    token.write_text("sk-test\n", encoding="utf-8")
    common = {"base_url": "http://192.0.2.200:1234/v1", "model": "test-model", "token_file": str(token)}
    hosts = {
        "mac": {**common, "levels": ["summary", "log"], "personal": True},
        "win": {**common, "levels": ["summary", "log", "config"]},
        "mac-eval": {**common, "levels": ["summary", "log", "config"], "personal": True, "eval_only": True},
    }
    return parse_assist({"enabled": True, "current": host, "hosts": hosts}, program_root=dir_)


class ConfigHost:
    """Fake model host. Answers config inputs from what it was sent; records every body."""

    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.bodies: list[str] = []
        self.sent: list[dict[str, Any]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        if url.endswith("/models"):
            return 200, b'{"data": []}'
        assert body is not None
        self.bodies.append(body.decode("utf-8"))
        user = json.loads(json.loads(body.decode("utf-8"))["messages"][1]["content"])
        answer: dict[str, Any]
        if "hunks" in user:
            self.sent.append(user)
            answer = {
                "summary": "接口描述与静态路由有变化。",
                "changes": [{"hunk_ids": [h["id"] for h in user["hunks"]], "what": "改了接口描述并新增静态路由。", "impact": "从差异本身看不出影响范围"}],
            }
            if self.mode == "blame":
                answer["changes"][0]["impact"] = "这是集成商的责任。"
            elif self.mode == "command":
                answer["changes"][0]["what"] = "建议执行 system-view 后回退。"
            elif self.mode == "unknown_hunk":
                answer["changes"][0]["hunk_ids"] = ["H99"]
        elif "rules" in user:
            self.sent.append(user)
            answer = {
                "summary": "集中在管理面与监控。",
                "explanations": [{"rule_id": r["rule_id"], "explanation": f"{r['title']}会带来管理风险。"} for r in user["rules"]],
            }
            if self.mode == "unknown_rule":
                answer["explanations"][0]["rule_id"] = "made_up"
        else:
            answer = {"nope": True}
        content = json.dumps(answer, ensure_ascii=False)
        reply = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        return 200, json.dumps(reply).encode("utf-8")


class _CfgRoot(unittest.TestCase):
    """A fresh copy of a 3-day sample root with fictional configs (change on the last day)."""

    _base: Path
    _tmp_cls: tempfile.TemporaryDirectory[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_cls = tempfile.TemporaryDirectory()
        cls._base = Path(cls._tmp_cls.name) / "sample"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            build_sample_dataset(cls._base, days=3, today=_TODAY, fictional_configs=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp_cls.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.root = self.dir / "root"
        shutil.copytree(self._base, self.root)
        self.inventory = load_inventory(inventory_file(self.root))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, host: str, transport: ConfigHost) -> Any:
        return run_once(
            self.root,
            _settings(self.dir, host),
            self.inventory,
            REGISTRY,
            now=_NOW,
            lock_busy=lambda: False,
            transport=transport,
        )


class SettingsTests(unittest.TestCase):
    def test_personal_host_takes_config_only_when_eval_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = {"base_url": "http://192.0.2.200:1234/v1", "model": "m", "token_file": "t", "personal": True}
            with self.assertRaises(ConfigError):
                parse_assist({"hosts": {"mac": {**base, "levels": ["config"]}}}, program_root=Path(tmp))
            ok = parse_assist(
                {"hosts": {"mac": {**base, "levels": ["config"], "eval_only": True}}}, program_root=Path(tmp)
            )
            self.assertTrue(ok.hosts["mac"].eval_only)
            with self.assertRaises(ConfigError):
                parse_assist(
                    {"hosts": {"c": {**base, "personal": False, "cloud": True, "levels": ["summary"], "eval_only": True}}},
                    program_root=Path(tmp),
                )

    def test_both_use_cases_are_config_level(self) -> None:
        for name in _CONFIG_CASES:
            with self.subTest(name=name):
                self.assertEqual(REGISTRY[name].use_case.level.value, "config")


class MacNeverReceivesTests(_CfgRoot):
    def test_queue_does_not_build_config_items_for_a_mac_host(self) -> None:
        host = ConfigHost()
        report = self._run("mac", host)
        self.assertEqual(sorted(report.skipped), sorted(_CONFIG_CASES))
        items = load_items(self.root)
        self.assertTrue(items)  # briefing / log triage were queued
        self.assertFalse(any(it["use_case"] in _CONFIG_CASES for it in items))
        self.assertEqual(host.sent, [])
        for body in host.bodies:
            self.assertNotIn("hunks", body)
            self.assertNotIn("ssh_disabled", body)
        for path in (self.root / "assist").rglob("*.json"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn('"hunks"', text)
            self.assertNotIn("route-static", text)

    def test_run_use_case_refuses_before_sending(self) -> None:
        entries = config_change.build(self.root, _DAY, self.inventory)
        baseline = baseline_explain.build(self.root, _DAY, self.inventory)
        self.assertTrue(entries and baseline)
        for use_case, model_input in (
            (config_change.USE_CASE, entries[0][1]),
            (baseline_explain.USE_CASE, baseline[0][1]),
        ):
            host = ConfigHost()
            with self.subTest(use_case=use_case.name):
                with self.assertRaises(AssistRefused) as ctx:
                    run_use_case(
                        _settings(self.dir, "mac"), use_case, model_input, inventory=self.inventory, transport=host
                    )
                self.assertEqual(ctx.exception.code, "level_refused")
                self.assertEqual(host.bodies, [])

    def test_eval_only_host_never_serves_the_queue(self) -> None:
        host = ConfigHost()
        report = self._run("mac-eval", host)
        self.assertEqual(report.outcome, "stopped:eval_only")
        self.assertEqual(host.bodies, [])
        self.assertEqual(load_items(self.root), [])
        entries = config_change.build(self.root, _DAY, self.inventory)
        with self.assertRaises(AssistRefused) as ctx:
            run_use_case(
                _settings(self.dir, "mac-eval"), config_change.USE_CASE, entries[0][1], inventory=self.inventory, transport=host
            )
        self.assertEqual(ctx.exception.code, "eval_only")
        self.assertEqual(host.bodies, [])


class ConfigHostTests(_CfgRoot):
    def test_config_host_gets_both_and_cockpit_shows_them(self) -> None:
        host = ConfigHost()
        self._run("win", host)
        items = {it["id"]: it for it in load_items(self.root)}
        self.assertIn(baseline_item_id(_DAY), items)
        self.assertIn(config_item_id(_DAY, "dev-01"), items)
        payload = assemble_assist(self.root, _DAY, {"dev-01": "sample-core-01"})
        change = payload["config_changes"]["dev-01"]
        self.assertEqual(change["state"], "done")
        self.assertEqual(change["previous_date"], "2026-12-13")
        self.assertTrue(change["changes"][0]["sections"])
        self.assertEqual(payload["baseline"]["state"], "done")
        self.assertEqual({r["rule_id"] for r in payload["baseline"]["rules"]}, {"ssh_disabled", "ntp_missing", "snmp_v1v2c"})
        self.assertEqual(payload["baseline"]["rules"][0]["title"], "SSH 未开启")

    def test_sent_inputs_are_pseudonymized_fragments(self) -> None:
        host = ConfigHost()
        self._run("win", host)
        self.assertTrue(host.sent)
        names = [str(r["hostname"]) for r in self.inventory] + [str(r["management_ip"]) for r in self.inventory]
        for body in host.bodies:
            for name in names:
                self.assertNotIn(name, body)
            self.assertNotIn("Yexun demo: fictional configuration", body)  # no whole file
            self.assertEqual(mask_ciphers(body), body)

    def test_bad_answers_are_dropped(self) -> None:
        for mode, iid in (
            ("blame", config_item_id(_DAY, "dev-01")),
            ("command", config_item_id(_DAY, "dev-01")),
            ("unknown_hunk", config_item_id(_DAY, "dev-01")),
            ("unknown_rule", baseline_item_id(_DAY)),
        ):
            with self.subTest(mode=mode):
                shutil.rmtree(self.root / "assist", ignore_errors=True)
                shutil.rmtree(self.root / "reports" / _DAY / "assist", ignore_errors=True)
                for _ in range(3):
                    self._run("win", ConfigHost(mode))
                items = {it["id"]: it for it in load_items(self.root)}
                self.assertEqual(items[iid]["state"], "failed")
                path = self.root / "reports" / _DAY / "assist" / f"{iid}.json"
                if path.is_file():  # a failed result keeps provenance only, never answer text
                    result = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual((result["status"], result["answer"]), ("failed", None))


class BuilderTests(_CfgRoot):
    def test_change_inputs_only_on_change_days(self) -> None:
        self.assertEqual(config_change.build(self.root, "2026-12-12", self.inventory), [])  # first backup
        self.assertEqual(config_change.build(self.root, "2026-12-13", self.inventory), [])  # unchanged
        entries = config_change.build(self.root, _DAY, self.inventory)
        self.assertEqual([k for k, _ in entries], [str(r["id"]) for r in self.inventory])

    def test_change_input_is_a_masked_fragment_with_sections(self) -> None:
        _key, data = config_change.build(self.root, _DAY, self.inventory)[0]
        self.assertEqual((data["date"], data["previous_date"]), (_DAY, "2026-12-13"))
        lines = [ln for h in data["hunks"] for ln in h["lines"]]
        self.assertLessEqual(len(lines), config_change.MAX_LINES)
        self.assertTrue(all(h["section"] for h in data["hunks"]))
        self.assertIn("interface GigabitEthernet1/0/4", {h["section"] for h in data["hunks"]})
        text = json.dumps(data, ensure_ascii=False)
        self.assertEqual(mask_ciphers(text), text)
        self.assertNotIn("sysname", text)  # unchanged lines far from a change are not sent
        self.assertNotIn("$1a$demo", text)

    def test_baseline_input_groups_by_rule_without_hidden_lines(self) -> None:
        _key, data = baseline_explain.build(self.root, _DAY, self.inventory)[0]
        self.assertEqual([r["rule_id"] for r in data["rules"]], ["ssh_disabled", "ntp_missing", "snmp_v1v2c"])
        huawei = sorted(str(r["id"]) for r in self.inventory if r["vendor"] == "Huawei")
        self.assertEqual(data["rules"][0]["device_ids"], huawei)
        for rule in data["rules"]:
            self.assertNotIn(SENSITIVE_SNIPPET_PLACEHOLDER, rule["examples"])


class CheckTests(unittest.TestCase):
    _INPUT = {"hunks": [{"id": "H1", "section": "（全局）", "lines": [{"op": "+", "text": "undo telnet server enable"}]}]}

    def _errors(self, what: str, impact: str = "无") -> list[str]:
        answer = {"summary": "s", "changes": [{"hunk_ids": ["H1"], "what": what, "impact": impact}]}
        return config_change.check_answer(answer, self._INPUT)

    def test_quoting_the_diff_is_fine_but_new_commands_are_not(self) -> None:
        self.assertEqual(self._errors("新增 undo telnet server enable，关闭了 Telnet。"), [])
        self.assertTrue(self._errors("建议 system-view 后修改。"))
        self.assertTrue(self._errors("第一行\n第二行"))
        self.assertTrue(self._errors("用 `display` 看"))

    def test_no_judgement_of_responsibility(self) -> None:
        for word in ("责任", "集成商", "失误"):
            with self.subTest(word=word):
                self.assertTrue(self._errors("改了路由", f"这是{word}"))

    def test_section_headers(self) -> None:
        text = "#\ninterface G1\n description x\n#\nip route-static 0.0.0.0 0.0.0.0 192.0.2.1\n#\n"
        headers = section_headers(text)
        self.assertEqual(headers[3], "interface G1")
        self.assertEqual(headers[5], GLOBAL_SECTION)


class EvalTests(_CfgRoot):
    def test_eval_only_host_runs_config_cases_on_a_sample_root(self) -> None:
        host = ConfigHost()
        report = evaluate(
            self.root,
            _settings(self.dir, "mac-eval"),
            self.inventory,
            use_cases={n: REGISTRY[n] for n in _CONFIG_CASES},
            transport=host,
        )
        self.assertEqual(report["use_cases"]["config_change"]["passed"], 1)  # one change day
        self.assertEqual(report["use_cases"]["baseline_explain"]["passed"], 3)

    def test_default_eval_skips_config_cases_on_a_mac_host(self) -> None:
        report = evaluate(self.root, _settings(self.dir, "mac"), self.inventory, transport=ConfigHost())
        self.assertEqual(report["skipped_use_cases"], sorted(_CONFIG_CASES))
        self.assertFalse(any(r["use_case"] in _CONFIG_CASES for r in report["rows"]))

    def test_eval_refuses_a_field_root(self) -> None:
        (self.root / "DEMO_MANIFEST.json").unlink()
        with self.assertRaises(AssistRefused) as ctx:
            evaluate(self.root, _settings(self.dir, "mac-eval"), self.inventory, transport=ConfigHost())
        self.assertEqual(ctx.exception.code, "not_demo_root")


if __name__ == "__main__":
    unittest.main()
