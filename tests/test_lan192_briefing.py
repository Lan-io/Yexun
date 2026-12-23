"""LAN-192: briefing summary use case, cockpit 「AI 解读」 view, eval_assist.

Runs on a sample data root (LAN-178 builder) with a fake model host: input is
summary level only; one pass of the daytime queue writes
``reports/<day>/assist/<id>.json``; ``/api/assist`` shows the answer or the queue
state; the eval script refuses a non-sample root and reports a pass rate.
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
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.assist import briefing, evaluate  # noqa: E402
from aion.assist.queue import DONE, item_id, run_once, status_path  # noqa: E402
from aion.assist.settings import AssistSettings, DataLevel, parse_assist  # noqa: E402
from aion.assist.usecases import REGISTRY  # noqa: E402
from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.assist_view import LABEL, assemble_assist, briefing_item_id  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402
from aion.inventory import inventory_file, load_inventory  # noqa: E402

_TODAY = date(2026, 12, 14)
_NOW = datetime(2026, 12, 14, 9, 0)
_DAY = _TODAY.isoformat()


def _settings(dir_: Path, *, real_names: bool = False) -> AssistSettings:
    token = dir_ / "host.token"
    token.write_text("sk-test\n", encoding="utf-8")
    return parse_assist(
        {
            "enabled": True,
            "current": "dev-mac",
            "hosts": {
                "dev-mac": {
                    "base_url": "http://192.0.2.200:1234/v1",
                    "model": "ornith-1.5-35b-a3b-uncensored-mlx",
                    "token_file": str(token),
                    "levels": ["summary", "log"],
                    "real_names": real_names,
                    "personal": True,
                }
            },
        },
        program_root=dir_,
    )


class BriefingHost:
    """Fake model host. Answers from what it was sent; ``mode`` picks a bad answer."""

    def __init__(self, mode: str = "ok", probe_status: int = 200) -> None:
        self.mode = mode
        self.probe_status = probe_status
        self.sent: list[dict[str, Any]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        if url.endswith("/models"):
            return self.probe_status, b'{"data": []}'
        assert body is not None
        user = json.loads(json.loads(body.decode("utf-8"))["messages"][1]["content"])
        self.sent.append(user)
        if "lines" in user:  # LAN-193 log triage: one plain group, always valid
            first = user["lines"][0]
            logs = {"summary": "未识别日志一类。", "groups": [{"label": "样例", "line_ids": [first["id"]], "device_ids": [first["device_id"]], "keywords": [], "why": "同一类。"}]}
            return 200, json.dumps({"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(logs, ensure_ascii=False)}}]}, ensure_ascii=False).encode("utf-8")
        if "code" in user:  # LAN-199 fault guidance: one plain card, always valid
            card = {"causes": ["时钟源不可达。"], "steps": ["查看时钟同步状态。"], "commands": []}
            return 200, json.dumps({"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(card, ensure_ascii=False)}}]}, ensure_ascii=False).encode("utf-8")
        risk = user["risks"][0]
        summary = f"{user['date']} 全网风险等级 {user['risk_level']}，{risk['hostname']} {risk['problem']}，{risk.get('trend_label', '')}。"
        command = "show ntp status" if risk["vendor"] == "DPtech" else "display ntp-service status"
        answer: dict[str, Any] = {
            "summary": summary,
            "focus": [{"device_id": risk["device_id"], "note": f"{risk['hostname']} 时钟未同步"}],
            "commands": [{"device_id": risk["device_id"], "command": command}],
        }
        if self.mode == "invented_number":
            answer["summary"] += " 预计 37 台受影响。"
        elif self.mode == "write_command":
            answer["commands"][0]["command"] = "undo ntp-service enable"
        elif self.mode == "html":
            answer["summary"] = "<script>alert(1)</script> " + summary
        envelope = {
            "id": "chatcmpl-test",
            "model": "ornith-1.5-35b-a3b-uncensored-mlx",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}}],
        }
        return 200, json.dumps(envelope, ensure_ascii=False).encode("utf-8")


class _SampleRoot(unittest.TestCase):
    """A fresh copy of one sample data root per test."""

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
        self.analysis = json.loads((self.root / "reports" / _DAY / "analysis.json").read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_queue(self, host: BriefingHost, *, real_names: bool = False):  # type: ignore[no-untyped-def]
        return run_once(
            self.root,
            _settings(self.dir, real_names=real_names),
            self.inventory,
            REGISTRY,
            now=_NOW,
            lock_busy=lambda: False,
            transport=host,
        )


class BriefingInputTests(_SampleRoot):
    def test_registered_at_summary_level(self) -> None:
        self.assertIn("briefing", REGISTRY)
        self.assertEqual(REGISTRY["briefing"].use_case.level, DataLevel.SUMMARY)

    def test_input_is_summary_level_only(self) -> None:
        data = briefing.briefing_input(self.analysis)
        text = json.dumps(data, ensure_ascii=False)
        for row in self.inventory:
            self.assertNotIn(str(row["management_ip"]), text)
        for key in ("inspected", "parse_warnings", "alarm_lines", "charts", "recommendations"):
            self.assertNotIn(key, data)
        self.assertEqual(data["risk_level"], self.analysis["risk_level"])
        self.assertEqual(data["healthy_rate_percent"], self.analysis["healthy_rate"])
        self.assertEqual(data["risk_total"], len(self.analysis["risks"]))

    def test_risks_worst_first_and_capped(self) -> None:
        rows = [{"device_id": f"d{i}", "severity": sev, "problem": "x"} for i, sev in enumerate(["P3", "P1", "P2", "P0"] * 5)]
        data = briefing.briefing_input({"date": _DAY, "risks": rows})
        self.assertEqual(len(data["risks"]), briefing.MAX_RISKS)
        self.assertEqual(data["risks"][0]["severity"], "P0")
        self.assertEqual(data["risk_total"], 20)

    def test_builder_needs_that_days_analysis(self) -> None:
        self.assertEqual(briefing.build(self.root, "2026-12-01", self.inventory), [])
        [(key, data)] = briefing.build(self.root, _DAY, self.inventory)
        self.assertEqual(key, "day")
        self.assertEqual(data["date"], _DAY)

    def test_cockpit_item_id_matches_queue(self) -> None:
        self.assertEqual(briefing_item_id(_DAY), item_id(_DAY, briefing.NAME, briefing.KEY))


class QueueToCockpitTests(_SampleRoot):
    def test_answer_lands_next_to_the_report_and_shows_in_the_cockpit(self) -> None:
        host = BriefingHost()
        report = self.run_queue(host)
        self.assertEqual(report.done, 3, report.line())  # briefing + log triage + one fault card (LAN-199)
        # Sent pseudonymized: no real hostname leaves.
        sent = json.dumps(host.sent, ensure_ascii=False)
        for row in self.inventory:
            self.assertNotIn(str(row["hostname"]), sent)

        result = self.root / "reports" / _DAY / "assist" / f"{briefing_item_id(_DAY)}.json"
        self.assertTrue(result.is_file())
        status = json.loads(status_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual([i["state"] for i in status["items"]], [DONE, DONE, DONE])

        names = {str(r["id"]): str(r["hostname"]) for r in self.inventory}
        view = assemble_assist(self.root, _DAY, names)
        b = view["briefing"]
        self.assertEqual(view["label"], LABEL)
        self.assertEqual(b["state"], "done")
        # LAN-201: the display name, never the model file name.
        self.assertEqual(b["model"], "本地模型")
        self.assertNotIn("uncensored", json.dumps(view, ensure_ascii=False))
        risk = self.analysis["risks"][0]
        self.assertIn(risk["hostname"], b["summary"])  # real name restored
        self.assertEqual(b["focus"][0]["hostname"], risk["hostname"])
        self.assertTrue(b["commands"][0]["command"].startswith(("show ", "display ")))

    def test_failed_checks_leave_no_answer(self) -> None:
        for mode in ("invented_number", "write_command"):
            with self.subTest(mode=mode):
                shutil.rmtree(self.root / "assist", ignore_errors=True)
                shutil.rmtree(self.root / "reports" / _DAY / "assist", ignore_errors=True)
                for _ in range(3):
                    self.run_queue(BriefingHost(mode))
                b = assemble_assist(self.root, _DAY)["briefing"]
                self.assertEqual(b["state"], "failed")
                self.assertNotIn("summary", b)

    def test_html_in_the_answer_is_returned_as_plain_json_text(self) -> None:
        self.run_queue(BriefingHost("html"))
        resp = dispatch(self.root, "GET", f"/api/assist?date={_DAY}", now=_NOW, program_root=_ROOT)
        self.assertEqual(resp.status, 200)
        self.assertTrue(resp.content_type.startswith("application/json"))
        body = json.loads(resp.body.decode("utf-8"))
        self.assertTrue(body["briefing"]["summary"].startswith("<script>"))

    def test_offline_host_leaves_it_queued(self) -> None:
        report = self.run_queue(BriefingHost(probe_status=503))
        self.assertEqual(report.outcome, "offline")
        b = assemble_assist(self.root, _DAY)["briefing"]
        self.assertEqual(b["state"], "queued")

    def test_report_and_risk_unchanged_by_assist(self) -> None:
        before = (self.root / "reports" / _DAY / "analysis.json").read_bytes()
        self.run_queue(BriefingHost())
        self.assertEqual((self.root / "reports" / _DAY / "analysis.json").read_bytes(), before)
        for pkg in ("analysis", "report", "registration"):
            for path in (_SRC / "aion" / pkg).rglob("*.py"):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("assist", text, f"{path} must not read model results")


class AssistViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _status(self, **row: Any) -> None:
        (self.root / "assist").mkdir(exist_ok=True)
        payload = {"items": [{"id": briefing_item_id(_DAY), **row}]}
        (self.root / "assist" / "status.json").write_text(json.dumps(payload), encoding="utf-8")

    def _result(self, payload: Any) -> None:
        path = self.root / "reports" / _DAY / "assist" / f"{briefing_item_id(_DAY)}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")

    def test_not_in_use(self) -> None:
        view = assemble_assist(self.root, _DAY)
        self.assertFalse(view["configured"])
        self.assertEqual(view["briefing"]["state"], "none")

    def test_states(self) -> None:
        self._status(state="queued")
        self.assertEqual(assemble_assist(self.root, _DAY)["briefing"]["state"], "queued")
        self._status(state="failed", last_error="check: number 37 not in input")
        b = assemble_assist(self.root, _DAY)["briefing"]
        self.assertEqual((b["state"], b["last_error"]), ("failed", "check: number 37 not in input"))
        self._status(state="weird")
        self.assertEqual(assemble_assist(self.root, _DAY)["briefing"]["state"], "none")

    def test_broken_or_failed_result_is_ignored(self) -> None:
        self._status(state="done")
        self._result("{not json")
        self.assertNotIn("summary", assemble_assist(self.root, _DAY)["briefing"])
        self._result({"status": "failed", "answer": {"summary": "x"}})
        self.assertNotIn("summary", assemble_assist(self.root, _DAY)["briefing"])

    def test_long_text_is_cut(self) -> None:
        self._result({"status": "ok", "answer": {"summary": "长" * 5000, "focus": [{"device_id": "d", "note": "n"}] * 9}})
        b = assemble_assist(self.root, _DAY)["briefing"]
        self.assertLessEqual(len(b["summary"]), 600)
        self.assertEqual(len(b["focus"]), 5)

    def test_api_route(self) -> None:
        resp = dispatch(self.root, "GET", f"/api/assist?date={_DAY}", now=_NOW)
        self.assertEqual(resp.status, 200)
        self.assertEqual(json.loads(resp.body)["day"], _DAY)
        self.assertEqual(dispatch(self.root, "GET", "/api/assist?date=nope", now=_NOW).status, 400)

    def test_cockpit_never_imports_assist(self) -> None:
        text = (_SRC / "aion" / "cockpit" / "assist_view.py").read_text(encoding="utf-8")
        self.assertNotIn("from aion.assist", text)
        self.assertNotIn("import aion.assist", text)


class EvalTests(_SampleRoot):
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

    def _main(self, argv: list[str], host: BriefingHost) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = evaluate.main(argv, transport=host)
        return code, out.getvalue()

    def test_refuses_a_non_sample_root(self) -> None:
        (self.root / "DEMO_MANIFEST.json").unlink()
        code, text = self._main(["--root", str(self.root), "--config", str(self._config())], BriefingHost())
        self.assertEqual(code, 2)
        self.assertIn("not a sample or demo data root", text)

    def test_reports_pass_rate_and_compares(self) -> None:
        cfg = self._config()
        before = self.dir / "before.json"
        one = ["--use-case", "briefing"]
        code, text = self._main(["--root", str(self.root), "--config", str(cfg), "--out", str(before), *one], BriefingHost())
        self.assertEqual(code, 0, text)
        report = json.loads(before.read_text(encoding="utf-8"))
        self.assertEqual(report["runs"], 2)
        self.assertEqual(report["passed"], 2)
        self.assertEqual(report["use_cases"]["briefing"]["prompt_version"], briefing.PROMPT_VERSION)
        self.assertFalse((self.root / "assist").exists())  # nothing written under the data root

        code, text = self._main(["--root", str(self.root), "--config", str(cfg), "--compare", str(before), *one], BriefingHost("invented_number"))
        self.assertEqual(code, 0, text)
        self.assertIn(f"briefing {briefing.PROMPT_VERSION} 0/2", text)
        self.assertIn(f"{_DAY} briefing: ok -> failed", text)

    def test_offline_host(self) -> None:
        code, _text = self._main(["--root", str(self.root), "--config", str(self._config())], BriefingHost(probe_status=503))
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()


class PromptFormatTests(unittest.TestCase):
    """``response_format: prompt`` for thinking models (LM Studio MLX + ornith, LAN-192)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _host(self, **over: Any):  # type: ignore[no-untyped-def]
        token = self.dir / "t.token"
        token.write_text("sk-test\n", encoding="utf-8")
        raw: dict[str, Any] = {
            "base_url": "http://192.0.2.200:1234/v1",
            "model": "m",
            "token_file": str(token),
            "levels": ["summary"],
        }
        raw.update(over)
        return parse_assist({"enabled": True, "current": "h", "hosts": {"h": raw}}, program_root=self.dir).hosts["h"]

    def _send(self, host: Any, content: str, finish: str = "stop") -> tuple[dict[str, Any], Any]:
        from aion.assist.client import ChatClient

        seen: dict[str, Any] = {}

        def transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
            assert body is not None
            seen.update(json.loads(body))
            env = {"choices": [{"finish_reason": finish, "message": {"role": "assistant", "content": content, "reasoning_content": "思考……"}}]}
            return 200, json.dumps(env, ensure_ascii=False).encode("utf-8")

        client = ChatClient(host, "sk-test", transport)
        msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
        return seen, client.chat_json(msgs, schema_name="briefing", schema=briefing.ANSWER_SCHEMA)

    def test_default_is_json_schema(self) -> None:
        host = self._host()
        self.assertEqual(host.response_format, "json_schema")
        seen, _ = self._send(host, '{"summary": "x", "focus": [], "commands": []}')
        self.assertEqual(seen["response_format"]["type"], "json_schema")
        self.assertEqual(seen["messages"][0]["content"], "S")

    def test_prompt_mode_puts_the_schema_in_the_system_message(self) -> None:
        seen, answer = self._send(self._host(response_format="prompt"), '\n\n```json\n{"summary": "x", "focus": [], "commands": []}\n```')
        self.assertNotIn("response_format", seen)
        self.assertTrue(seen["messages"][0]["content"].startswith("S"))
        self.assertIn('"summary"', seen["messages"][0]["content"])
        self.assertEqual(seen["messages"][1]["content"], "U")
        self.assertEqual(answer["summary"], "x")  # reasoning_content ignored

    def test_cut_off_answer_is_reported(self) -> None:
        from aion.assist.client import AssistTransportError

        with self.assertRaisesRegex(AssistTransportError, "max_tokens"):
            self._send(self._host(response_format="prompt"), "", finish="length")

    def test_unknown_format_refused(self) -> None:
        from aion.config import ConfigError

        with self.assertRaises(ConfigError):
            self._host(response_format="grammar")
