"""LAN-228: the model side-commentary runs once a day, after the nightly batch. No real model.

Before LAN-228 ``AI-OM-assist`` started every 30 minutes from 08:00 to 22:00, so the
model host kept the model loaded all day. Now the task starts once a day (13:00 since
LAN-237), waits for that day's batch to finish (only a hand start can find it still
running) and runs the queue once. Covers: when a batch counts as
finished, the wait sends nothing to the model host, a pass after the batch, giving up
after the wait, ``--no-wait``, the task template (daily, no repetition), the nightly
batch itself never starting a model run, and the Q&A status probe only listing models.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.assist import cli, schedule  # noqa: E402
from aion.assist.client import ChatClient  # noqa: E402
from test_lan190_assist import FakeTransport  # noqa: E402
from test_lan191_assist_queue import _registry, _settings  # noqa: E402

_DAY = "2026-12-20"
_NOW = datetime(2026, 12, 20, 13, 0)


def _log(root: Path, name: str, *lines: str) -> None:
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / name).open("a", encoding="utf-8") as fh:
        for line in lines:
            fh.write(line + "\n")


class TestBatchFinished(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_no_logs_is_not_finished(self) -> None:
        self.assertFalse(schedule.batch_finished(self.root, _DAY))

    def test_registration_exit_after_start(self) -> None:
        _log(self.root, f"registration-{_DAY}.log", "[2026-12-20 03:20:00] start python=x")
        self.assertFalse(schedule.batch_finished(self.root, _DAY))
        _log(self.root, f"registration-{_DAY}.log", "[2026-12-20 03:21:10] exit=0")
        self.assertTrue(schedule.batch_finished(self.root, _DAY))

    def test_failed_registration_still_ends_the_batch(self) -> None:
        _log(self.root, f"registration-{_DAY}.log", "[2026-12-20 03:20:00] start", "[2026-12-20 03:21:00] exit=1")
        self.assertTrue(schedule.batch_finished(self.root, _DAY))

    def test_rerun_started_after_an_exit_is_not_finished(self) -> None:
        _log(
            self.root,
            f"registration-{_DAY}.log",
            "[2026-12-20 03:20:00] start",
            "[2026-12-20 03:21:00] exit=0",
            "[2026-12-20 03:40:00] start",
        )
        self.assertFalse(schedule.batch_finished(self.root, _DAY))

    def test_registration_skipped_on_the_lock_ends_the_batch(self) -> None:
        _log(self.root, f"registration-{_DAY}.log", "[2026-12-20 04:35:00] skip=lock reason=wait_timeout stage=registration waited=1200s")
        self.assertTrue(schedule.batch_finished(self.root, _DAY))

    def test_sequential_end_line(self) -> None:
        name = f"nightly-{_DAY}.log"
        _log(self.root, name, "[2026-12-20 02:30:00] start mode=sequential stages=basic,standard,report,registration")
        _log(self.root, name, "[2026-12-20 02:30:01] stage=basic begin limit=3300s")
        self.assertFalse(schedule.batch_finished(self.root, _DAY))
        _log(self.root, name, "[2026-12-20 03:25:00] end failed=none")
        self.assertTrue(schedule.batch_finished(self.root, _DAY))
        # A second run started by hand reopens the day until it ends too.
        _log(self.root, name, "[2026-12-20 09:00:00] start mode=sequential stages=basic,standard,report,registration")
        self.assertFalse(schedule.nightly_finished(self.root, _DAY))

    def test_other_day_does_not_count(self) -> None:
        _log(self.root, "registration-2026-12-19.log", "[2026-12-19 03:20:00] start", "[2026-12-19 03:21:00] exit=0")
        _log(self.root, "nightly-2026-12-19.log", "[2026-12-19 02:30:00] start mode=sequential", "[2026-12-19 03:21:00] end failed=none")
        self.assertFalse(schedule.batch_finished(self.root, _DAY))


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


class TestWaitForBatch(unittest.TestCase):
    def test_returns_once_finished_and_unlocked(self) -> None:
        clock = _Clock()
        done_at, unlocked_at = 120.0, 240.0
        ok = cli.wait_for_batch(
            Path("."),
            _DAY,
            wait_s=3600,
            lock_busy=lambda: clock.t < unlocked_at,
            finished=lambda _r, _d: clock.t >= done_at,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
            poll_s=60,
        )
        self.assertTrue(ok)
        self.assertEqual(clock.t, 240.0)

    def test_gives_up_after_the_wait(self) -> None:
        clock = _Clock()
        ok = cli.wait_for_batch(
            Path("."),
            _DAY,
            wait_s=150,
            lock_busy=lambda: False,
            finished=lambda _r, _d: False,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
            poll_s=60,
        )
        self.assertFalse(ok)
        self.assertEqual(clock.sleeps, [60, 60, 30])

    def test_ready_at_once_does_not_sleep(self) -> None:
        clock = _Clock()
        ok = cli.wait_for_batch(
            Path("."), _DAY, wait_s=600, lock_busy=lambda: False, finished=lambda _r, _d: True,
            sleep=clock.sleep, monotonic=clock.monotonic,
        )
        self.assertTrue(ok)
        self.assertEqual(clock.sleeps, [])


class TestCliDaily(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.data = self.dir / "data-root"
        (self.dir / "host.token").write_text("sk-test\n", encoding="utf-8")
        self.config = self.dir / "settings.yaml"
        self._write(enabled=True)
        patcher = mock.patch.dict(os.environ, {"AION_DATA_ROOT": str(self.data)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, *, enabled: bool) -> None:
        inv = (_ROOT / "docs" / "device-inventory.example.json").as_posix()
        token = (self.dir / "host.token").as_posix()
        self.config.write_text(
            f"""paths:
  inventory: "{inv}"
assist:
  enabled: {"true" if enabled else "false"}
  current: dev-mac
  hosts:
    dev-mac:
      base_url: "http://192.0.2.200:1234/v1"
      model: "m"
      token_file: "{token}"
      levels: [summary]
      personal: true
""",
            encoding="utf-8",
        )

    def _log(self) -> str:
        return (self.data / "logs" / f"assist-{_DAY}.log").read_text(encoding="utf-8")

    def _run(self, argv: list[str], *, finished: bool, fake: FakeTransport) -> tuple[int, _Clock, list[str]]:
        clock = _Clock()
        asked: list[str] = []

        def batch(_root: Path, day: str) -> bool:
            asked.append(day)
            return finished

        with mock.patch("aion.assist.cli.REGISTRY", _registry()):
            code = cli.main(
                ["--config", str(self.config), *argv],
                now=lambda: _NOW,
                lock_busy=lambda: False,
                transport=fake,
                finished=batch,
                sleep=clock.sleep,
                monotonic=clock.monotonic,
            )
        return code, clock, asked

    def test_pass_runs_after_the_batch(self) -> None:
        fake = FakeTransport()
        code, clock, asked = self._run([], finished=True, fake=fake)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [_DAY])
        self.assertEqual(clock.sleeps, [])
        self.assertTrue(fake.requests, "the pass talks to the model host once the batch is over")
        self.assertIn("outcome=drained enqueued=1 done=1", self._log())

    def test_batch_not_finished_sends_nothing(self) -> None:
        fake = FakeTransport()
        code, clock, _asked = self._run(["--wait-minutes", "5"], finished=False, fake=fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.requests, [], "no probe and no chat while the batch is not over")
        self.assertEqual(sum(clock.sleeps), 300)
        self.assertEqual(self._log().splitlines(), ["[2026-12-20 13:00:00] outcome=batch_not_finished day=2026-12-20 waited=5m"])

    def test_no_wait_skips_the_batch_check(self) -> None:
        fake = FakeTransport()
        code, clock, asked = self._run(["--no-wait"], finished=False, fake=fake)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])
        self.assertEqual(clock.sleeps, [])
        self.assertIn("outcome=drained", self._log())

    def test_disabled_does_not_wait(self) -> None:
        self._write(enabled=False)
        fake = FakeTransport()
        code, clock, asked = self._run([], finished=False, fake=fake)
        self.assertEqual(code, 0)
        self.assertEqual((asked, clock.sleeps, fake.requests), ([], [], []))
        self.assertIn("outcome=disabled", self._log())

    def test_default_wait_is_short_because_the_task_starts_after_the_batch(self) -> None:
        # LAN-237: 13:00 is hours after the 02:30 batch; the wait only covers a hand start made too early.
        self.assertEqual(cli.DEFAULT_WAIT_MINUTES, 30)


class TestSchedule(unittest.TestCase):
    def _assist_block(self) -> str:
        text = (_ROOT / "deploy" / "aiom" / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
        start = text.index("if ($d.Mode -eq 'assist') {\n          # LAN-228")
        return text[start : text.index("$settings = New-ScheduledTaskSettingsSet", start)]

    def test_task_is_daily_without_repetition(self) -> None:
        text = (_ROOT / "deploy" / "aiom" / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
        self.assertRegex(text, r"N='AI-OM-assist';\s*Script='run_assist\.ps1';\s*At='13:00';\s*L=\(New-TimeSpan -Hours 2\)")
        self.assertIn("$reg.Trigger = New-ScheduledTaskTrigger -Daily -At $d.T", text)
        block = self._assist_block()
        self.assertNotIn("Repetition", block)
        self.assertIn("$set.StartWhenAvailable = $false", block)
        self.assertNotIn("RepetitionInterval", text)

    def test_task_limit_covers_wait_budget_and_last_item(self) -> None:
        from aion.assist.queue import DEFAULT_BUDGET_S

        # 2-hour task limit: wait + queue budget + one more item at aiom's 600 s host timeout.
        self.assertLessEqual(cli.DEFAULT_WAIT_MINUTES * 60 + DEFAULT_BUDGET_S + 2 * 600, 2 * 3600)

    def test_nightly_batch_never_starts_a_model_run(self) -> None:
        # Hard rule: the batch stages do not call the model; the pass is a separate task.
        for name in (
            "run_nightly.ps1",
            "run_basic_all.ps1",
            "run_standard_all.ps1",
            "run_report_daily.ps1",
            "run_registration_daily.ps1",
        ):
            body = (_ROOT / "scripts" / name).read_text(encoding="utf-8").lower()
            self.assertNotIn("run_assist", body, name)
            self.assertNotIn("ai-om-assist", body, name)


class TestQaProbe(unittest.TestCase):
    def test_status_probe_only_lists_models(self) -> None:
        # LM Studio loads a model only for inference requests; GET /v1/models never loads one.
        with tempfile.TemporaryDirectory() as tmp:
            settings = _settings(Path(tmp))
            host = settings.current_host()
            assert host is not None
            fake = FakeTransport()
            self.assertTrue(ChatClient(host, "sk-test", fake).probe())
        self.assertEqual([(m, u.rsplit("/", 1)[-1]) for m, u, _h, _b in fake.requests], [("GET", "models")])


if __name__ == "__main__":
    unittest.main()

