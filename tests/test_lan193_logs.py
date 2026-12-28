"""LAN-193: log triage suggestions (log level, pseudonymized) and the cockpit panel data.

Input is only the day's unrecognised log lines (``classify_kind == "other"``), secrets
masked, one example per message pattern. Answers are checked (line ids, keywords from
the group's own lines, devices of those lines); kept answers carry program-side
example lines. Nothing changes alarms or risks.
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

from aion.assist import logs  # noqa: E402
from aion.assist.queue import item_id, run_once  # noqa: E402
from aion.assist.settings import DataLevel  # noqa: E402
from aion.assist.usecases import REGISTRY  # noqa: E402
from aion.cockpit.assist_view import assemble_assist, logs_item_id  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402
from aion.inventory import inventory_file, load_inventory  # noqa: E402
from test_lan192_briefing import _settings  # noqa: E402

_TODAY = date(2026, 12, 14)
_NOW = datetime(2026, 12, 14, 9, 0)
_DAY = _TODAY.isoformat()


class LogsHost:
    """Fake model host for log triage; ``mode`` picks a bad answer. Briefing gets an invalid answer."""

    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.sent: list[dict[str, Any]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        if url.endswith("/models"):
            return 200, b'{"data": []}'
        assert body is not None
        user = json.loads(json.loads(body.decode("utf-8"))["messages"][1]["content"])
        if "lines" not in user:
            answer: dict[str, Any] = {"nope": True}
        else:
            self.sent.append(user)
            ntp = [r for r in user["lines"] if "NTP" in r["text"]]
            answer = {
                "summary": "主要是 NTP 时钟源切换日志。",
                "groups": [
                    {
                        "label": "NTP 时钟源切换",
                        "line_ids": [r["id"] for r in ntp],
                        "device_ids": sorted({r["device_id"] for r in ntp}),
                        "keywords": ["STRATUM_CHANGE", "SOURCE_LOST"],
                        "why": "同一台设备反复切换时钟源。",
                    }
                ],
            }
            group = answer["groups"][0]
            if self.mode == "invented_keyword":
                group["keywords"] = ["LINK_FLAP"]
            elif self.mode == "unknown_line":
                group["line_ids"] = ["L99"]
            elif self.mode == "wrong_devices":
                group["device_ids"] = ["dev-02"]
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
            build_sample_dataset(cls._base, days=1, today=_TODAY)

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

    def run_logs(self, host: LogsHost):  # type: ignore[no-untyped-def]
        return run_once(
            self.root,
            _settings(self.dir),
            self.inventory,
            {logs.NAME: REGISTRY[logs.NAME]},
            now=_NOW,
            lock_busy=lambda: False,
            transport=host,
        )


class InputTests(_Root):
    def test_registered_at_log_level(self) -> None:
        self.assertEqual(REGISTRY["log_triage"].use_case.level, DataLevel.LOG)
        self.assertEqual(logs_item_id(_DAY), item_id(_DAY, logs.NAME, logs.KEY))
        self.assertEqual(logs.USE_CASE.cutoff_retry_temperatures, (0.5, 0.7))
        self.assertEqual(logs.USE_CASE.max_tokens, 24000)
        self.assertEqual(REGISTRY["briefing"].use_case.cutoff_retry_temperatures, ())
        self.assertEqual(REGISTRY["fault_guide"].use_case.cutoff_retry_temperatures, ())

    def test_only_unrecognised_lines_one_per_pattern(self) -> None:
        data = logs.log_input(self.root, _DAY, self.inventory)
        assert data is not None
        texts = [r["text"] for r in data["lines"]]
        self.assertEqual(len(texts), len({logs.pattern_of(t) for t in texts}))
        self.assertEqual([r["id"] for r in data["lines"]], [f"L{i}" for i in range(1, len(texts) + 1)])
        ntp = next(r for r in data["lines"] if "STRATUM_CHANGE" in r["text"])
        self.assertGreater(ntp["count"], 1)

    def test_recognised_lines_and_secrets_and_caps(self) -> None:
        dev = self.root / "data" / _DAY / "dev-02"
        lines = ["Dec 14 2026 10:00:00+08:00 sw %%01IFNET/2/linkDown_active(l): Interface GigabitEthernet0/0/1 has turned into DOWN state."]
        lines += ["Dec 14 2026 10:00:01+08:00 sw %%01AAA/5/USER_EVENT: user cipher %^%#abcdefghijklmnop%^%# logged"]
        lines += [f"Dec 14 2026 10:00:02+08:00 sw %%01X/4/KIND{chr(65 + i)}: event {i}" for i in range(12)]
        (dev / "alarms.json").write_text(json.dumps({"recent_log_events": lines}), encoding="utf-8")
        data = logs.log_input(self.root, _DAY, self.inventory)
        assert data is not None
        mine = [r["text"] for r in data["lines"] if r["device_id"] == "dev-02"]
        self.assertEqual(len(mine), logs.MAX_PER_DEVICE)
        self.assertFalse(any("turned into DOWN" in t for t in mine))  # port_down rule already covers it
        self.assertFalse(any("abcdefghijklmnop" in t for t in mine))

    def test_size_budget_round_robin_across_devices(self) -> None:
        """LAN-203: a busy day stays inside ``INPUT_CHARS``, every device keeps a share, the cut is counted."""
        pad = "x" * 220
        for dev in self.inventory:
            folder = self.root / "data" / _DAY / str(dev["id"])
            folder.mkdir(parents=True, exist_ok=True)
            lines = [
                f"Dec 14 2026 10:00:0{i % 10}+08:00 sw %%01Y/4/KIND{chr(65 + i)}: {pad}" for i in range(logs.MAX_PER_DEVICE)
            ]
            lines += [lines[3]] * 5  # KINDD is the most frequent pattern on every device
            (folder / "alarms.json").write_text(json.dumps({"recent_log_events": lines}), encoding="utf-8")
        data = logs.log_input(self.root, _DAY, self.inventory)
        assert data is not None
        self.assertLessEqual(len(json.dumps(data, ensure_ascii=False)), logs.INPUT_CHARS)
        self.assertGreater(data["omitted"], 0)
        self.assertEqual(len(data["lines"]) + data["omitted"], len(self.inventory) * logs.MAX_PER_DEVICE)
        self.assertEqual({r["device_id"] for r in data["lines"]}, {str(d["id"]) for d in self.inventory})
        firsts = {}
        for row in data["lines"]:
            firsts.setdefault(row["device_id"], row)
        self.assertTrue(all("KINDD" in r["text"] and r["count"] == 6 for r in firsts.values()))

    def test_input_and_answer_fit_a_32k_context(self) -> None:
        """LAN-204: worst-case input (~2 chars per token) plus the answer budget stays under 32k tokens."""
        self.assertEqual(REGISTRY["log_triage"].use_case.max_tokens, logs.ANSWER_TOKENS)
        prompt_tokens = (logs.INPUT_CHARS + len(logs.SYSTEM_PROMPT) + len(json.dumps(logs.ANSWER_SCHEMA))) // 2
        self.assertLess(prompt_tokens + logs.ANSWER_TOKENS, 32768)

    def test_small_day_sends_everything(self) -> None:
        data = logs.log_input(self.root, _DAY, self.inventory)
        assert data is not None
        self.assertEqual(data["omitted"], 0)

    def test_no_lines_no_item(self) -> None:
        for path in (self.root / "data" / _DAY).glob("*/alarms.json"):
            path.unlink()
        self.assertEqual(logs.build(self.root, _DAY, self.inventory), [])


class RunTests(_Root):
    def test_kept_answer_with_program_examples(self) -> None:
        host = LogsHost()
        report = self.run_logs(host)
        self.assertEqual(report.done, 1, report.line())
        sent = json.dumps(host.sent, ensure_ascii=False)
        for row in self.inventory:
            self.assertNotIn(str(row["hostname"]), sent)
            self.assertNotIn(str(row["management_ip"]), sent)
        names = {str(r["id"]): str(r["hostname"]) for r in self.inventory}
        view = assemble_assist(self.root, _DAY, names)["logs"]
        self.assertEqual(view["state"], "done")
        group = view["groups"][0]
        self.assertEqual(group["label"], "NTP 时钟源切换")
        self.assertEqual(group["keywords"], ["STRATUM_CHANGE", "SOURCE_LOST"])
        self.assertEqual(group["devices"], [names["dev-01"]])
        self.assertTrue(group["examples"])
        self.assertTrue(all("NTP" in ex["text"] for ex in group["examples"]))
        self.assertEqual(group["examples"][0]["hostname"], names["dev-01"])
        self.assertGreater(view["line_total"], 0)

    def test_bad_answers_are_dropped(self) -> None:
        for mode in ("invented_keyword", "unknown_line", "wrong_devices"):
            with self.subTest(mode=mode):
                shutil.rmtree(self.root / "assist", ignore_errors=True)
                shutil.rmtree(self.root / "reports" / _DAY / "assist", ignore_errors=True)
                for _ in range(3):
                    self.run_logs(LogsHost(mode))
                view = assemble_assist(self.root, _DAY)["logs"]
                self.assertEqual(view["state"], "failed")
                self.assertNotIn("groups", view)

    def test_alarm_rules_untouched(self) -> None:
        rules = (_SRC / "aion" / "analysis" / "alarm_text.py").read_bytes()
        before = (self.root / "reports" / _DAY / "analysis.json").read_bytes()
        self.run_logs(LogsHost())
        self.assertEqual((_SRC / "aion" / "analysis" / "alarm_text.py").read_bytes(), rules)
        self.assertEqual((self.root / "reports" / _DAY / "analysis.json").read_bytes(), before)


class CheckTests(unittest.TestCase):
    _input: dict[str, Any] = {
        "lines": [
            {"id": "L1", "device_id": "d1", "text": "%%01NTP/4/STRATUM_CHANGE: x"},
            {"id": "L2", "device_id": "d2", "text": "SSH_FAIL login"},
        ]
    }

    def _group(self, **over: Any) -> dict[str, Any]:
        g: dict[str, Any] = {"label": "a", "line_ids": ["L1"], "device_ids": ["d1"], "keywords": ["stratum_change"], "why": "b"}
        g.update(over)
        return {"summary": "s", "groups": [g]}

    def test_rules(self) -> None:
        self.assertEqual(logs.check_answer(self._group(), self._input), [])  # keyword match ignores case
        self.assertTrue(logs.check_answer(self._group(keywords=["SSH_FAIL"]), self._input))  # other group's line
        self.assertTrue(logs.check_answer(self._group(keywords=[" "]), self._input))
        self.assertTrue(logs.check_answer(self._group(line_ids=[]), self._input))
        self.assertTrue(logs.check_answer(self._group(device_ids=["d1", "d2"]), self._input))

    def test_annotate_copies_input_lines_only(self) -> None:
        out = logs.annotate(self._group(), self._input)
        self.assertEqual(len(out["groups"][0]["examples"]), 1)
        self.assertEqual(out["groups"][0]["examples"][0]["text"], "%%01NTP/4/STRATUM_CHANGE: x")
        self.assertEqual(out["line_total"], 2)

    def test_pattern(self) -> None:
        self.assertEqual(
            logs.pattern_of("Aug 14 2026 14:31:23+08:00 h %%01NTP/4/X(l)[0]:from 5 to 4."),
            logs.pattern_of("Aug 14 2026 13:19:15+08:00 h %%01NTP/4/X(l)[7]:from 16 to 5."),
        )
        self.assertEqual(
            logs.pattern_of("| 2026-08-16 00:00:01  | Warnings | SYSM | x"),
            "Warnings | SYSM | x",
        )


if __name__ == "__main__":
    unittest.main()
