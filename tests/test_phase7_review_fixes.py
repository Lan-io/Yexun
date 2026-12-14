"""Regressions found in the Phase 7 code review (LAN-195 follow-up, PR #209).

1. Queue: an item whose level the current host does not take stays queued after an
   ``assist.current`` switch, instead of failing for good with ``level_refused``.
2. Queue: an answer cut off at ``max_tokens`` is an answer problem, not an offline host.
3. Transport: a dropped HTTP response (``http.client`` errors) is a transport error.
4. Fact check: numbers written right next to CJK text are checked too.
"""

from __future__ import annotations

import http.client
import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.assist import client as client_mod  # noqa: E402
from aion.assist.check import fact_errors, numbers_in  # noqa: E402
from aion.assist.client import AssistTransportError, urllib_transport  # noqa: E402
from aion.assist.queue import QUEUED, Registered, load_items  # noqa: E402
from aion.assist.settings import DataLevel  # noqa: E402
from test_lan190_assist import _INVENTORY, FakeTransport, _input, _use_case  # noqa: E402
from test_lan191_assist_queue import _Case  # noqa: E402


class LevelSwitchTests(_Case):
    def test_item_for_a_level_the_host_no_longer_takes_stays_queued(self) -> None:
        log_case = _use_case(DataLevel.LOG)
        registry = {"test_case": Registered(log_case, lambda _r, _d, _i: [("all", _input())])}
        self.run_once(registry, transport=FakeTransport(probe_status=503))
        self.assertEqual(list(self.states().values()), [QUEUED])

        # The owner switches to a host that only takes summaries.
        host = self.settings.hosts["dev-mac"]
        narrow = replace(host, levels=frozenset({DataLevel.SUMMARY}))
        self.settings = replace(self.settings, hosts={"dev-mac": narrow})
        fake = FakeTransport()
        report = self.run_once(registry, transport=fake)

        self.assertEqual(report.failed, 0)
        self.assertEqual(fake.posts, [])
        item = load_items(self.root)[0]
        self.assertEqual(item["state"], QUEUED)
        self.assertEqual(item["attempts"], 0)
        self.assertIn("input", item)


class CutOffTests(_Case):
    def test_cut_off_answer_does_not_stop_the_run(self) -> None:
        class CutOff(FakeTransport):
            def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
                if method == "POST":
                    self.requests.append((method, url, headers, body))
                    envelope = {"choices": [{"message": {"content": "{"}, "finish_reason": "length"}]}
                    return 200, json.dumps(envelope).encode("utf-8")
                return super().__call__(method, url, headers, body, timeout)

        second = _input()
        second["date"] = "2026-12-14b"
        fake = CutOff()
        rows = [("a", _input()), ("b", second)]
        report = self.run_once({"test_case": Registered(_use_case(), lambda _r, _d, _i: list(rows))}, transport=fake)
        self.assertEqual(report.outcome, "drained")
        self.assertEqual(len(fake.posts), 2)


class TransportTests(unittest.TestCase):
    def test_dropped_response_is_a_transport_error(self) -> None:
        opener = mock.Mock()
        opener.open.side_effect = http.client.IncompleteRead(b"partial")
        with mock.patch.object(client_mod, "_OPENER", opener):
            with self.assertRaises(AssistTransportError):
                urllib_transport("GET", "http://192.0.2.200:1234/v1/models", {}, None, 1.0)


class NumberCheckTests(unittest.TestCase):
    def test_numbers_next_to_cjk_are_seen(self) -> None:
        self.assertEqual(numbers_in("共3处变化，影响24台设备"), {"3", "24"})

    def test_made_up_number_next_to_cjk_is_rejected(self) -> None:
        model_input: dict[str, Any] = {"date": "2026-12-14", "count": 3}
        answer = {"summary": "共3处变化，影响24台设备"}
        errors = fact_errors(answer, model_input=model_input, inventory=_INVENTORY)
        self.assertEqual(errors, ["answer has numbers not in the input: ['24']"])

    def test_identifiers_are_still_not_numbers(self) -> None:
        self.assertEqual(numbers_in("GE1 在 vlan10 上"), set())


if __name__ == "__main__":
    unittest.main()
