"""LAN-237: AI-OM-assist daily at 13:00, and the administrator's "run now" button. No real model, no real task.

Covers the run side (``assist/run.lock``, ``assist/run-state.json``, offline skip, results), the web side
(``/api/auth/assist-run`` and ``assist-run-start``: roles, cross-site, one at a time, offline refusal, fixed
``schtasks`` command line, audit) and the deployment scripts (13:00, 2-hour limit, the one-task right).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import urlencode

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.assist import cli, runstate  # noqa: E402
from aion.assist.client import AssistTransportError  # noqa: E402
from aion.assist.queue import QUEUED, load_items  # noqa: E402
from aion.auth import assist_run, passwords, service  # noqa: E402
from aion.auth.store import Store  # noqa: E402
from aion.recovery.lock import probe_open_error  # noqa: E402
from test_lan190_assist import FakeTransport  # noqa: E402
from test_lan191_assist_queue import _registry  # noqa: E402

_NOW = datetime(2026, 12, 21, 13, 0)
_DAY = "2026-12-21"
_BOSS = "correct-horse-9"
_ANN = "battery-staple-7"
_DEPLOY = _ROOT / "deploy" / "aiom"


class _Offline:
    """A model host that does not answer: every request fails like a refused connection."""

    def __init__(self) -> None:
        self.requests: list[str] = []

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):  # type: ignore[no-untyped-def]
        self.requests.append(url)
        raise AssistTransportError("URLError")


class _Token(runstate.RunToken):
    def __init__(self) -> None:
        self.released = 0

    def release(self) -> None:
        self.released += 1


class TestClassify(unittest.TestCase):
    def test_every_outcome_has_a_result(self) -> None:
        table = [
            (("drained", 2, None), ("success", "")),
            (("idle", 0, True), ("success", "")),
            (("idle", 0, None), ("success", "")),
            (("idle", 0, False), ("skipped", "offline")),
            (("offline", 0, True), ("skipped", "offline")),
            (("offline", 2, True), ("success", "partial")),
            (("offline_skip", 0, False), ("skipped", "offline")),
            (("batch_not_finished", 0, None), ("skipped", "batch_not_finished")),
            (("pipeline_busy", 0, True), ("skipped", "pipeline_busy")),
            (("qa_busy", 1, True), ("skipped", "qa_busy")),
            (("budget", 5, True), ("skipped", "budget")),
            (("stopped:no_token", 0, None), ("skipped", "stopped:no_token")),
            (("stopped:eval_only", 0, None), ("skipped", "stopped:eval_only")),
            (("disabled", 0, None), ("skipped", "disabled")),
        ]
        for (outcome, done, online), want in table:
            self.assertEqual(runstate.classify(outcome, done=done, online=online), want, outcome)


class TestDescribe(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_never_run(self) -> None:
        view = runstate.describe(self.root, running=False, now=_NOW)
        self.assertEqual((view["state"], view["result"], view["started_at"], view["progress"]), ("idle", None, None, None))

    def test_running_progress_is_validated_and_cleared_when_finished(self) -> None:
        runstate.write_running(
            self.root,
            started=_NOW,
            progress={"processed": 3, "total": 5, "done": 2, "failed": 0, "retried": 1},
        )
        running = runstate.describe(self.root, running=True, now=_NOW)
        self.assertEqual(running["progress"], {"processed": 3, "total": 5, "done": 2, "failed": 0, "retried": 1})
        # Processed > total is clamped; malformed dicts become None.
        runstate.write_running(
            self.root,
            started=_NOW,
            progress={"processed": 9, "total": 5, "done": 5, "failed": 0, "retried": 0},
        )
        self.assertEqual(runstate.describe(self.root, running=True, now=_NOW)["progress"]["processed"], 5)
        runstate.state_path(self.root).write_text(
            json.dumps({"state": "running", "started_at": _NOW.isoformat(), "progress": {"processed": "x"}}),
            encoding="utf-8",
        )
        self.assertIsNone(runstate.describe(self.root, running=True, now=_NOW)["progress"])
        # Finished runs clear progress.
        runstate.write_finished(self.root, started=_NOW, finished=_NOW, outcome="drained", result="success")
        self.assertIsNone(runstate.describe(self.root, running=False, now=_NOW)["progress"])
        # A stale running state flipped to failed clears progress too.
        runstate.write_running(
            self.root,
            started=_NOW,
            progress={"processed": 1, "total": 4, "done": 1, "failed": 0, "retried": 0},
        )
        interrupted = runstate.describe(self.root, running=False, now=_NOW + timedelta(minutes=5), lock_free=lambda: True)
        self.assertEqual((interrupted["result"], interrupted["progress"]), ("failed", None))

    def test_finished_result_is_shown(self) -> None:
        runstate.write_finished(
            self.root, started=_NOW, finished=_NOW + timedelta(minutes=3), outcome="offline_skip", result="skipped", reason="offline"
        )
        view = runstate.describe(self.root, running=False, now=_NOW + timedelta(hours=1))
        self.assertEqual(
            (view["state"], view["result"], view["reason"], view["day"], view["finished_at"]),
            ("finished", "skipped", "offline", _DAY, "2026-12-21T13:03:00"),
        )

    def test_a_held_lock_is_running_even_over_an_old_result(self) -> None:
        runstate.write_finished(self.root, started=_NOW, finished=_NOW, outcome="drained", result="success")
        view = runstate.describe(self.root, running=True, now=_NOW + timedelta(days=1))
        self.assertEqual((view["state"], view["result"], view["started_at"]), ("running", None, None))

    def test_running_state_with_a_free_lock_fails_after_two_hours(self) -> None:
        runstate.write_running(self.root, started=_NOW)
        soon = runstate.describe(self.root, running=False, now=_NOW + timedelta(minutes=90))
        self.assertEqual(soon["state"], "running")
        late = runstate.describe(self.root, running=False, now=_NOW + timedelta(hours=2, minutes=1))
        self.assertEqual((late["state"], late["result"], late["reason"]), ("finished", "failed", "interrupted"))

    def test_running_state_with_a_lock_that_opens_fails_at_once(self) -> None:
        runstate.write_running(self.root, started=_NOW)
        view = runstate.describe(self.root, running=False, now=_NOW + timedelta(minutes=5), lock_free=lambda: True)
        self.assertEqual((view["state"], view["result"], view["reason"]), ("finished", "failed", "interrupted"))

    def test_lock_that_cannot_be_asked_keeps_the_two_hour_rule(self) -> None:
        runstate.write_running(self.root, started=_NOW)
        view = runstate.describe(self.root, running=False, now=_NOW + timedelta(minutes=5), lock_free=lambda: False)
        self.assertEqual(view["state"], "running")

    def test_run_that_finished_between_the_reads_shows_its_result(self) -> None:
        runstate.write_running(self.root, started=_NOW)

        def finished_meanwhile() -> bool:
            runstate.write_finished(self.root, started=_NOW, finished=_NOW, outcome="drained", result="success")
            return True

        view = runstate.describe(self.root, running=False, now=_NOW + timedelta(minutes=5), lock_free=finished_meanwhile)
        self.assertEqual((view["state"], view["result"]), ("finished", "success"))

    def test_new_run_that_started_between_the_reads_is_not_called_interrupted(self) -> None:
        runstate.write_running(self.root, started=_NOW)

        def restarted() -> bool:
            runstate.write_running(self.root, started=_NOW + timedelta(minutes=4))
            return True

        view = runstate.describe(self.root, running=False, now=_NOW + timedelta(minutes=5), lock_free=restarted)
        self.assertEqual((view["state"], view["result"]), ("running", None))

    def test_lock_free_answers_only_for_a_lock_file_that_opens(self) -> None:
        for code, free in ((0, True), (32, False), (2, False), (3, False), (5, False)):
            with self.subTest(code=code):
                self.assertEqual(runstate.lock_free(self.root, probe=lambda _path, c=code: c), free)

    @unittest.skipIf(os.name == "nt", "off Windows only")
    def test_lock_free_off_windows_cannot_tell(self) -> None:
        self.assertFalse(runstate.lock_free(self.root))

    def test_damaged_state_file_reads_as_never_run(self) -> None:
        runstate.state_path(self.root).parent.mkdir(parents=True)
        runstate.state_path(self.root).write_text("{", encoding="utf-8")
        self.assertEqual(runstate.describe(self.root, running=False, now=_NOW)["state"], "idle")

    def test_probe_of_a_missing_lock_file_creates_nothing(self) -> None:
        self.assertFalse(runstate.lock_held(self.root))
        self.assertFalse(runstate.lock_path(self.root).exists())


class _FakeLock:
    """Busy for the first ``busy`` tries, then free; counts the tries."""

    tries = 0

    def __init__(self, busy: int) -> None:
        self.busy = busy

    def try_acquire(self) -> object | None:
        type(self).tries += 1
        return None if type(self).tries <= self.busy else object()

    def release(self) -> None:
        return


class TestAcquireRetry(unittest.TestCase):
    def _run(self, busy: int, attempts: int = 5) -> tuple[object, list[float]]:
        _FakeLock.tries = 0
        sleeps: list[float] = []
        got = runstate.acquire_with_retry(
            lambda: _FakeLock(busy),  # type: ignore[arg-type,return-value]
            attempts=attempts,
            delay_s=0.2,
            sleep=sleeps.append,
        )
        return got, sleeps

    def test_a_brief_probe_does_not_make_the_start_give_up(self) -> None:
        got, sleeps = self._run(busy=3)
        self.assertIsNotNone(got, "free on the 4th try: the run goes on")
        self.assertEqual((_FakeLock.tries, sleeps), (4, [0.2, 0.2, 0.2]))

    def test_free_at_once_does_not_sleep(self) -> None:
        got, sleeps = self._run(busy=0)
        self.assertIsNotNone(got)
        self.assertEqual((_FakeLock.tries, sleeps), (1, []))

    def test_a_real_run_still_means_already_running(self) -> None:
        got, sleeps = self._run(busy=99)
        self.assertIsNone(got)
        self.assertEqual((_FakeLock.tries, sleeps), (5, [0.2, 0.2, 0.2, 0.2]))

    def test_defaults_are_five_tries_200ms_apart(self) -> None:
        self.assertEqual((runstate.ACQUIRE_ATTEMPTS, runstate.ACQUIRE_DELAY_S), (5, 0.2))


class TestLockHeldMapping(unittest.TestCase):
    """Only a sharing violation means a run holds the lock (runs on any OS: the probe is injected)."""

    def test_only_error_32_counts_as_held(self) -> None:
        root = Path("unused-root")
        for code, held in ((0, False), (2, False), (3, False), (5, False), (32, True), (33, False), (1, False)):
            with self.subTest(win32_error=code):
                self.assertEqual(runstate.lock_held(root, probe=lambda _path, c=code: c), held)

    def test_probe_is_given_the_lock_file_path(self) -> None:
        seen: list[Path] = []
        runstate.lock_held(Path("data"), probe=lambda path: seen.append(path) or 0)
        self.assertEqual(seen, [runstate.lock_path(Path("data"))])

    def test_default_probe_off_windows_reads_as_not_running(self) -> None:
        if os.name == "nt":
            self.skipTest("the real probe is covered by TestRealLock")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(runstate.lock_held(Path(tmp)))
            self.assertFalse(runstate.lock_path(Path(tmp)).exists())


@unittest.skipUnless(os.name == "nt", "kernel file lock is Windows only")
class TestRealLock(unittest.TestCase):
    def test_probe_sees_the_held_lock_and_its_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            token = runstate.acquire_run_lock(root)
            try:
                self.assertIsNotNone(token)
                self.assertTrue(runstate.lock_held(root))
                self.assertIsNone(runstate.acquire_run_lock(root), "a second run does not get the lock")
            finally:
                if token is not None:
                    token.release()
            self.assertFalse(runstate.lock_held(root))
            again = runstate.acquire_run_lock(root)
            try:
                self.assertIsNotNone(again)
            finally:
                if again is not None:
                    again.release()

    def test_probe_never_creates_the_lock_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(runstate.lock_held(root))
            self.assertFalse(runstate.lock_path(root).exists())
            # No assist/ folder either: ERROR_PATH_NOT_FOUND (3). A folder without the file gives 2.
            self.assertEqual(probe_open_error(runstate.lock_path(root)), 3)
            runstate.lock_path(root).parent.mkdir()
            self.assertEqual(probe_open_error(runstate.lock_path(root)), 2)
            self.assertFalse(runstate.lock_path(root).exists())

    def test_probe_error_codes_against_a_real_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.lock"
            path.write_bytes(b"")
            self.assertEqual(probe_open_error(path), 0)
            holder = path.open("rb")  # Python opens share read/write: still readable
            try:
                self.assertEqual(probe_open_error(path), 0)
            finally:
                holder.close()


class _CliCase(unittest.TestCase):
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
        self.token = _Token()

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

    def run_pass(
        self,
        transport: Any,
        *,
        finished: bool = True,
        registry: Any = None,
        argv: list[str] | None = None,
        run_lock: Any = None,
    ) -> int:
        with mock.patch("aion.assist.cli.REGISTRY", registry if registry is not None else _registry()):
            return cli.main(
                ["--config", str(self.config), *(argv or [])],
                now=lambda: _NOW,
                lock_busy=lambda: False,
                transport=transport,
                finished=lambda _r, _d: finished,
                sleep=lambda _s: None,
                monotonic=lambda: 0.0,
                run_lock=run_lock or (lambda _root: self.token),
            )

    def state(self) -> dict[str, Any]:
        saved = runstate.read_state(self.data)
        assert saved is not None
        return saved

    def log(self) -> str:
        return (self.data / "logs" / f"assist-{_DAY}.log").read_text(encoding="utf-8")


class TestRunSide(_CliCase):
    def test_offline_skips_for_the_day_and_keeps_the_queue(self) -> None:
        transport = _Offline()
        self.assertEqual(self.run_pass(transport), 0)
        saved = self.state()
        self.assertEqual((saved["state"], saved["result"], saved["reason"]), ("finished", "skipped", "offline"))
        self.assertEqual(saved["day"], _DAY)
        self.assertTrue(transport.requests, "the host was asked first")
        self.assertTrue(all(url.endswith("/models") for url in transport.requests), "only a model list, no chat")
        items = load_items(self.data)
        self.assertEqual([it["state"] for it in items], [QUEUED], "today's input is queued and stays")
        self.assertIn("probe=offline", self.log())
        self.assertEqual(self.token.released, 1, "the run lock is released at the end")

    def test_offline_with_an_empty_queue_is_a_skip_too(self) -> None:
        self.assertEqual(self.run_pass(_Offline(), registry=_registry([])), 0)
        saved = self.state()
        self.assertEqual((saved["result"], saved["reason"], saved["outcome"]), ("skipped", "offline", "offline_skip"))

    def test_model_probe_without_a_200_is_offline(self) -> None:
        self.assertEqual(self.run_pass(FakeTransport(probe_status=503)), 0)
        self.assertEqual((self.state()["result"], self.state()["reason"]), ("skipped", "offline"))

    def test_online_run_is_a_success(self) -> None:
        fake = FakeTransport()
        self.assertEqual(self.run_pass(fake), 0)
        saved = self.state()
        self.assertEqual((saved["state"], saved["result"], saved["reason"], saved["outcome"]), ("finished", "success", "", "drained"))
        self.assertTrue(saved["finished_at"] and saved["started_at"])
        self.assertEqual(self.token.released, 1)

    def test_online_with_nothing_queued_is_a_success(self) -> None:
        self.assertEqual(self.run_pass(FakeTransport(), registry=_registry([])), 0)
        self.assertEqual((self.state()["result"], self.state()["outcome"]), ("success", "idle"))

    def test_state_says_running_while_the_pass_works(self) -> None:
        seen: list[dict[str, Any]] = []
        fake = FakeTransport()

        def spy(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):  # type: ignore[no-untyped-def]
            seen.append(self.state())
            return fake(method, url, headers, body, timeout)

        self.assertEqual(self.run_pass(spy), 0)
        self.assertEqual(seen[0]["state"], "running")
        self.assertEqual((seen[0]["started_at"], seen[0]["result"]), ("2026-12-21T13:00:00", None))
        self.assertEqual(self.state()["state"], "finished")

    def test_second_start_leaves_the_running_state_alone(self) -> None:
        runstate.write_running(self.data, started=_NOW - timedelta(minutes=5))
        before = runstate.state_path(self.data).read_bytes()
        fake = FakeTransport()
        self.assertEqual(self.run_pass(fake, run_lock=lambda _root: None), 0)
        self.assertEqual(runstate.state_path(self.data).read_bytes(), before)
        self.assertEqual(fake.requests, [], "nothing is sent to the model host")
        self.assertEqual(load_items(self.data), [])
        self.assertEqual(self.log().strip(), "[2026-12-21 13:00:00] outcome=already_running")

    def test_disabled_is_a_skip_and_sends_nothing(self) -> None:
        self._write(enabled=False)
        fake = FakeTransport()
        self.assertEqual(self.run_pass(fake), 0)
        self.assertEqual((self.state()["result"], self.state()["reason"]), ("skipped", "disabled"))
        self.assertEqual(fake.requests, [])

    def test_batch_not_finished_is_a_skip(self) -> None:
        fake = FakeTransport()
        self.assertEqual(self.run_pass(fake, finished=False, argv=["--wait-minutes", "0"]), 0)
        self.assertEqual((self.state()["result"], self.state()["reason"]), ("skipped", "batch_not_finished"))
        self.assertEqual(fake.requests, [], "no probe and no chat while the batch is not over")

    def test_a_crash_is_recorded_as_failed(self) -> None:
        with mock.patch("aion.assist.cli.run_once", side_effect=RuntimeError("boom")), self.assertRaises(RuntimeError):
            self.run_pass(FakeTransport())
        saved = self.state()
        self.assertEqual((saved["state"], saved["result"], saved["reason"]), ("finished", "failed", "RuntimeError"))
        self.assertEqual(self.token.released, 1, "the lock is released after a crash too")

    def test_a_write_error_is_a_failure_with_exit_1(self) -> None:
        with mock.patch("aion.assist.cli.run_once", side_effect=OSError("disk")):
            self.assertEqual(self.run_pass(FakeTransport()), 1)
        self.assertEqual((self.state()["result"], self.state()["reason"]), ("failed", "OSError"))

    def test_default_wait_is_30_minutes(self) -> None:
        self.assertEqual(cli.build_parser().parse_args([]).wait_minutes, 30)


class _Web(unittest.TestCase):
    """The sign-in service with a fake control: no task is started, no model host is asked."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        cls.patcher.start()
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.data = root / "data"
        cls.program = root / "program"
        (cls.program / "config").mkdir(parents=True)
        cls.data.mkdir()
        (root / "host.token").write_text("sk-secret\n", encoding="utf-8")
        (cls.program / "config" / "settings.yaml").write_text(
            f"""assist:
  enabled: true
  current: dev-mac
  hosts:
    dev-mac:
      base_url: "http://192.0.2.200:1234/v1"
      model: "m"
      token_file: "{(root / "host.token").as_posix()}"
      levels: [summary]
      personal: true
""",
            encoding="utf-8",
        )
        cls.db = root / "auth.db"
        store = Store(cls.db, clock=lambda: 1_800_000_000.0, create=True)
        store.create_account("boss", password=_BOSS, role="admin", must_change=False, actor="t", first=True)
        store.create_account("ann", password=_ANN, must_change=False, actor="boss")
        cls.store = store
        cls.now = [1_800_000_000.0]
        cls.started: list[int] = []
        cls.online: list[bool | None] = [True]
        cls.start_ok = [True]
        cls.held = [False]
        cls.gate: list[threading.Event | None] = [None]

        def run_task() -> bool:
            cls.started.append(1)
            if cls.gate[0] is not None:
                cls.gate[0].wait(5)
            return cls.start_ok[0]

        cls.control = assist_run.AssistRunControl(
            run_task=run_task,
            probe=lambda _roots: cls.online[0],
            clock=lambda: cls.now[0],
            lock_held=lambda _root: cls.held[0],
            lock_free=lambda _root: False,
        )
        cls.httpd = service.serve(
            service.Accounts(cls.db, clock=lambda: 1_800_000_000.0),
            0,
            secure_cookie=True,
            holds_roots=lambda: (cls.data, cls.program),
            assist_run=cls.control,
        )
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.boss = cls._sign_in("boss", _BOSS)
        cls.ann = cls._sign_in("ann", _ANN)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        cls.patcher.stop()
        cls.tmp.cleanup()

    def setUp(self) -> None:
        type(self).now[0] += 3600.0  # far from any earlier start: the 60-second window is over
        type(self).started.clear()
        type(self).online[0] = True
        type(self).start_ok[0] = True
        type(self).held[0] = False
        type(self).gate[0] = None
        for name in (runstate.STATE_NAME, runstate.LOCK_NAME):
            (self.data / "assist" / name).unlink(missing_ok=True)

    @classmethod
    def _sign_in(cls, user: str, password: str) -> str:
        code, headers, _ = cls._raw(
            "POST",
            "/_gate/login",
            urlencode({"username": user, "password": password}),
            "",
            Content_Type="application/x-www-form-urlencoded",
        )
        found = re.search(rf"{service.COOKIE_NAME}=([^;]*)", headers.get("Set-Cookie", ""))
        if code != 303 or found is None:
            raise AssertionError((code, headers))
        return found.group(1)

    @classmethod
    def _raw(cls, method: str, path: str, body: Any, cookie: str, **headers: str) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", cls.httpd.server_address[1], timeout=10)
        send = {"X-Real-IP": "192.0.2.10", **{key.replace("_", "-"): value for key, value in headers.items()}}
        if cookie:
            send["Cookie"] = f"{service.COOKIE_NAME}={cookie}"
        raw = None
        if body is not None:
            raw = body if isinstance(body, str) else json.dumps(body)
            send.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, raw, send)
            res = conn.getresponse()
            return res.status, {key: value for key, value in res.getheaders()}, res.read()
        finally:
            conn.close()

    def get(self, cookie: str | None = None) -> tuple[int, dict[str, Any]]:
        code, _, raw = self._raw("GET", "/api/auth/assist-run", None, self.boss if cookie is None else cookie)
        return code, json.loads(raw)

    def start(self, body: Any = None, cookie: str | None = None, **headers: str) -> tuple[int, dict[str, Any]]:
        code, _, raw = self._raw(
            "POST", "/api/auth/assist-run-start", {} if body is None else body, self.boss if cookie is None else cookie, **headers
        )
        return code, json.loads(raw)

    def audit_rows(self) -> list[dict[str, Any]]:
        return self.store.read_audit(kind="assist_run")


class TestWebAccess(_Web):
    def test_signed_out_is_401_and_a_viewer_is_403_without_a_side_effect(self) -> None:
        self.assertEqual(self.get(cookie="")[0], 401)
        self.assertEqual(self.start(cookie="")[0], 401)
        self.assertEqual(self.get(cookie=self.ann), (403, {"error": "forbidden"}))
        before = len(self.audit_rows())
        self.assertEqual(self.start(cookie=self.ann), (403, {"error": "forbidden"}))
        self.assertEqual(self.started, [], "a refused request starts nothing")
        self.assertFalse((self.data / "assist").exists(), "and writes no state")
        rows = self.audit_rows()
        self.assertEqual(len(rows), before + 1)
        self.assertEqual((rows[0]["actor"], rows[0]["detail"]["result"]), ("ann", "denied"))

    def test_another_site_is_refused(self) -> None:
        code, body = self.start(Sec_Fetch_Site="cross-site")
        self.assertEqual((code, body["error"]), (400, "bad_value"))
        code, body = self.start(Origin="https://evil.example")
        self.assertEqual(code, 400)
        self.assertEqual(self.started, [])
        self.assertEqual(self.audit_rows()[0]["detail"]["result"], "bad_request")

    def test_the_body_must_be_an_empty_object(self) -> None:
        for body in ({"task": "AI-OM-nightly"}, [], "x"):
            self.assertEqual(self.start(body)[0], 400, body)
        code, _, _ = self._raw("POST", "/api/auth/assist-run-start", "{", self.boss)
        self.assertEqual(code, 400)
        code, _, _ = self._raw("POST", "/api/auth/assist-run-start", "{}", self.boss, Content_Type="text/plain")
        self.assertEqual(code, 400)
        self.assertEqual(self.started, [])

    def test_wrong_method_is_not_found(self) -> None:
        self.assertEqual(self._raw("GET", "/api/auth/assist-run-start", None, self.boss)[0], 404)
        self.assertEqual(self._raw("POST", "/api/auth/assist-run", {}, self.boss)[0], 404)


class TestWebStart(_Web):
    def test_admin_start_runs_the_task_once_and_is_audited(self) -> None:
        code, body = self.start()
        self.assertEqual((code, body), (200, {"ok": True, "started": True}))
        self.assertEqual(self.started, [1])
        row = self.audit_rows()[0]
        self.assertEqual((row["actor"], row["target"], row["detail"]), ("boss", "AI-OM-assist", {"result": "started"}))
        self.assertEqual(row["ip"], "192.0.2.10")

    def test_a_second_click_within_60_seconds_is_busy(self) -> None:
        self.assertEqual(self.start()[0], 200)
        self.now[0] += 30
        code, body = self.start()
        self.assertEqual((code, body["error"]), (409, "busy"))
        self.assertEqual(self.started, [1], "the task was started once")
        self.assertEqual(self.audit_rows()[0]["detail"]["result"], "busy")
        self.now[0] += 31
        self.assertEqual(self.start()[0], 200, "after the window and with the lock free it may run again")
        self.assertEqual(self.started, [1, 1])

    def test_a_held_lock_is_busy_and_starts_nothing(self) -> None:
        type(self).held[0] = True
        code, body = self.start()
        self.assertEqual((code, body["error"]), (409, "busy"))
        self.assertEqual(self.started, [])

    def test_offline_refuses_without_starting(self) -> None:
        type(self).online[0] = False
        code, body = self.start()
        self.assertEqual((code, body["error"]), (409, "offline"))
        self.assertIn("不在线", body["message"])
        self.assertEqual(self.started, [])
        self.assertEqual(self.audit_rows()[0]["detail"]["result"], "offline")
        # A refused start does not open the 60-second window: the next try is judged on its own.
        type(self).online[0] = True
        self.assertEqual(self.start()[0], 200)

    def test_not_set_up_is_refused(self) -> None:
        type(self).online[0] = None
        code, body = self.start()
        self.assertEqual((code, body["error"]), (409, "disabled"))
        self.assertEqual(self.started, [])

    def test_schtasks_failure_is_503_and_not_a_start(self) -> None:
        type(self).start_ok[0] = False
        code, body = self.start()
        self.assertEqual((code, body["error"]), (503, "start_failed"))
        self.assertEqual(self.audit_rows()[0]["detail"]["result"], "start_failed")
        type(self).start_ok[0] = True
        self.assertEqual(self.start()[0], 200, "a failed start leaves no 60-second window")

    def test_two_clicks_at_once_start_one_task(self) -> None:
        gate = threading.Event()
        type(self).gate[0] = gate
        answers: list[int] = []
        first = threading.Thread(target=lambda: answers.append(self.start()[0]))
        first.start()
        for _ in range(100):  # wait until the first request is inside the task start
            if self.started:
                break
            threading.Event().wait(0.05)
        self.assertEqual(self.start()[1]["error"], "busy")
        gate.set()
        first.join(5)
        self.assertEqual(answers, [200])
        self.assertEqual(self.started, [1])

    def test_nothing_is_written_under_the_data_or_program_root(self) -> None:
        before = sorted(p.relative_to(self.tmp.name).as_posix() for p in Path(self.tmp.name).rglob("*") if p.name != "auth.db")
        self.assertEqual(self.start()[0], 200)
        self.get()
        after = sorted(p.relative_to(self.tmp.name).as_posix() for p in Path(self.tmp.name).rglob("*") if p.name != "auth.db")
        self.assertEqual(
            [p for p in after if not p.startswith("auth.db")], [p for p in before if not p.startswith("auth.db")]
        )


class TestWebState(_Web):
    def test_state_before_any_run(self) -> None:
        code, body = self.get()
        self.assertEqual(code, 200)
        self.assertEqual(body["state"], "idle")
        self.assertEqual(
            set(body),
            {"state", "started_at", "finished_at", "result", "reason", "day", "progress", "enabled", "can_start"},
        )
        self.assertIsNone(body["progress"])
        self.assertTrue(body["enabled"] and body["can_start"])

    def test_last_result_and_the_button_condition(self) -> None:
        runstate.write_finished(
            self.data, started=_NOW, finished=_NOW, outcome="offline_skip", result="skipped", reason="offline"
        )
        body = self.get()[1]
        self.assertEqual((body["state"], body["result"], body["reason"], body["can_start"]), ("finished", "skipped", "offline", True))
        type(self).held[0] = True
        body = self.get()[1]
        self.assertEqual((body["state"], body["can_start"]), ("running", False))
        type(self).held[0] = False
        self.assertEqual(self.start()[0], 200)
        self.assertFalse(self.get()[1]["can_start"], "no button for the 60 seconds after a start")

    def test_disabled_settings_show_no_button(self) -> None:
        path = self.program / "config" / "settings.yaml"
        original = path.read_text(encoding="utf-8")
        try:
            path.write_text(original.replace("enabled: true", "enabled: false"), encoding="utf-8")
            body = self.get()[1]
            self.assertEqual((body["enabled"], body["can_start"]), (False, False))
        finally:
            path.write_text(original, encoding="utf-8")


class TestSchtasks(unittest.TestCase):
    def test_the_command_line_is_fixed(self) -> None:
        self.assertEqual(assist_run.SCHTASKS_COMMAND, ("schtasks.exe", "/run", "/tn", "AI-OM-assist"))
        with mock.patch("aion.auth.assist_run.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertTrue(assist_run.default_task_runner())
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["schtasks.exe", "/run", "/tn", "AI-OM-assist"])
        self.assertIs(kwargs["shell"], False)
        self.assertEqual(kwargs["timeout"], 10)

    def test_failures_are_false(self) -> None:
        import subprocess

        with mock.patch("aion.auth.assist_run.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=1)
            self.assertFalse(assist_run.default_task_runner())
            run.side_effect = subprocess.TimeoutExpired("schtasks.exe", 10)
            self.assertFalse(assist_run.default_task_runner())
            run.side_effect = FileNotFoundError("schtasks.exe")
            self.assertFalse(assist_run.default_task_runner())

    def test_no_request_text_reaches_the_command(self) -> None:
        source = (_SRC / "aion" / "auth" / "assist_run.py").read_text(encoding="utf-8")
        self.assertNotIn("shell=True", source)
        runner = source[source.index("def default_task_runner") : source.index("def _model_host")]
        self.assertNotRegex(runner, r"\b(body|name|task|query|header)s?\b\s*[,)+]")


class TestHostProbe(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.program = Path(self._tmp.name)
        (self.program / "config").mkdir()
        self.write(enabled=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, *, enabled: bool) -> None:
        (self.program / "config" / "settings.yaml").write_text(
            f"""assist:
  enabled: {"true" if enabled else "false"}
  current: dev-mac
  hosts:
    dev-mac:
      base_url: "http://192.0.2.200:1234/v1"
      model: "m"
      token_file: "{(self.program / "does-not-exist.token").as_posix()}"
      levels: [summary]
      personal: true
""",
            encoding="utf-8",
        )

    def test_any_http_answer_is_on_and_no_token_is_used(self) -> None:
        roots = (self.program, self.program)
        for status in (200, 401, 403, 500):
            with mock.patch("aion.auth.assist_run.urllib_transport", return_value=(status, b"")) as send:
                self.assertIs(assist_run.host_online(roots), True, status)
            method, url, headers, body, timeout = send.call_args.args
            self.assertEqual((method, url, body, timeout), ("GET", "http://192.0.2.200:1234/v1/models", None, 3.0))
            self.assertNotIn("Authorization", headers)

    def test_no_answer_is_offline(self) -> None:
        with mock.patch("aion.auth.assist_run.urllib_transport", side_effect=AssistTransportError("timeout")):
            self.assertIs(assist_run.host_online((self.program, self.program)), False)

    def test_disabled_or_broken_settings_are_none_and_nothing_is_sent(self) -> None:
        self.write(enabled=False)
        with mock.patch("aion.auth.assist_run.urllib_transport") as send:
            self.assertIsNone(assist_run.host_online((self.program, self.program)))
            (self.program / "config" / "settings.yaml").write_text("assist: [", encoding="utf-8")
            self.assertIsNone(assist_run.host_online((self.program, self.program)))
        send.assert_not_called()


class _Answer(BaseHTTPRequestHandler):
    """A model host that wants a token: it answers 401 (or whatever ``status`` says) to a request without one."""

    status = 401
    seen: list[dict[str, str]] = []

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        type(self).seen.append({"path": self.path, "auth": self.headers.get("Authorization") or ""})
        self.send_response(type(self).status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return


class TestHostProbeReal(unittest.TestCase):
    """The real ``urllib_transport``, no mock: a 4xx / 5xx answer is a status code, not an exception."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.program = Path(self._tmp.name)
        (self.program / "config").mkdir()
        _Answer.seen = []
        self.httpd = HTTPServer(("127.0.0.1", 0), _Answer)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.write(self.httpd.server_address[1])

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self._tmp.cleanup()

    def write(self, port: int) -> None:
        (self.program / "config" / "settings.yaml").write_text(
            f"""assist:
  enabled: true
  current: dev-mac
  hosts:
    dev-mac:
      base_url: "http://127.0.0.1:{port}/v1"
      model: "m"
      token_file: "{(self.program / "no.token").as_posix()}"
      levels: [summary]
      personal: true
""",
            encoding="utf-8",
        )

    def test_401_403_and_500_mean_the_host_is_on(self) -> None:
        for status in (200, 401, 403, 404, 500, 503):
            _Answer.status = status
            self.assertIs(assist_run.host_online((self.program, self.program)), True, status)
        self.assertTrue(_Answer.seen)
        self.assertTrue(all(row["path"] == "/v1/models" and row["auth"] == "" for row in _Answer.seen), "no token is sent")

    def test_nothing_listening_means_offline(self) -> None:
        port = self.httpd.server_address[1]
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.write(port)
        self.assertIs(assist_run.host_online((self.program, self.program)), False)
        self.httpd = HTTPServer(("127.0.0.1", 0), _Answer)  # so tearDown has something to close
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()


class TestDeployScripts(unittest.TestCase):
    def test_task_runs_daily_at_1300_for_two_hours(self) -> None:
        text = (_DEPLOY / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
        found = re.search(r"\$assistDef = @\{[^\n]*\}", text)
        assert found is not None
        line = found.group(0)
        self.assertIn("At='13:00'", line)
        self.assertIn("L=(New-TimeSpan -Hours 2)", line)
        self.assertNotIn("03:00", text)
        self.assertNotIn("RepetitionInterval", text)
        self.assertIn("$set.StartWhenAvailable = $false", text)

    def test_nightly_schedule_is_untouched(self) -> None:
        text = (_DEPLOY / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
        self.assertIn("N='AI-OM-nightly'; Script='run_nightly.ps1'; At='02:30'", text)
        self.assertIn("N='AI-OM-basic-daily';        S='run_basic_all.ps1';          T='02:30'", text)

    def test_acl_script_grants_one_right_on_one_task(self) -> None:
        raw = (_DEPLOY / "assist_run_acl.ps1").read_bytes()
        self.assertTrue(all(b < 0x80 for b in raw), "the host reads these scripts as ASCII")
        text = raw.decode("ascii")
        self.assertIn("(A;;GRGX;;;$sid)", text)
        self.assertIn("$taskName = 'AI-OM-assist'", text)
        self.assertIn("GetFolder('\\').GetTask($taskName)", text)
        self.assertEqual(len(re.findall(r"GetTask\(", text)), 1)
        self.assertEqual(len(re.findall(r"SetSecurityDescriptor\(", text)), 1)
        for forbidden in (
            "AI-OM-basic", "AI-OM-standard", "AI-OM-report", "AI-OM-registration", "AI-OM-nightly", "AION-web",
            "icacls", "config", "Set-LocalUser", "Password", "Add-LocalGroupMember", "Get-ScheduledTask", "Set-ScheduledTask",
            "Register-ScheduledTask", "Unregister-ScheduledTask", "FA;", "GA;", "(A;;GRGXGW", "SDDL_",
        ):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertIn("-ceq", text, "written back only when the descriptor text changed")
        self.assertIn("[switch]$Remove", text)

    def test_acl_entry_pattern_drops_only_aionweb(self) -> None:
        text = (_DEPLOY / "assist_run_acl.ps1").read_text(encoding="ascii")
        found = re.search(r"\$entry = '([^\n]*?)' \+ \[regex\]::Escape\(\$sid\) \+ '([^\n]*?)'", text)
        assert found is not None
        sid = "S-1-5-21-1-2-3-1004"
        other = "S-1-5-21-1-2-3-1005"
        pattern = re.compile(found.group(1) + re.escape(sid) + found.group(2))
        before = f"D:AI(A;;FA;;;BA)(A;;FA;;;SY)(A;;FR;;;{other})(A;;GR;;;{sid})(A;;FRFX;;;LS)"
        kept = pattern.sub("", before)
        self.assertEqual(kept, f"D:AI(A;;FA;;;BA)(A;;FA;;;SY)(A;;FR;;;{other})(A;;FRFX;;;LS)")
        after = kept + f"(A;;GRGX;;;{sid})"
        self.assertEqual(pattern.sub("", after) + f"(A;;GRGX;;;{sid})", after, "a second run changes nothing")

    def test_acl_grant_accepts_the_mapped_mask(self) -> None:
        # On aiom Task Scheduler stored (A;;GRGX;;;sid) as (A;;0x1200a9;;;sid): the same read + execute rights.
        # The check after writing and the rerun check must take both forms, and nothing wider.
        text = (_DEPLOY / "assist_run_acl.ps1").read_text(encoding="ascii")
        found = re.search(r"\$granted = '([^\n]*?)' \+ \[regex\]::Escape\(\$sid\) \+ '([^\n]*?)'", text)
        assert found is not None
        sid = "S-1-5-21-2267124420-2908455685-3942357611-1001"
        other = "S-1-5-21-2267124420-2908455685-3942357611-1000"
        granted = re.compile(found.group(1) + re.escape(sid) + found.group(2))
        for ok in (f"(A;;GRGX;;;{sid})", f"(A;;0x1200a9;;;{sid})", f"(A;;0x1200A9;;;{sid})"):
            self.assertIsNotNone(granted.search(ok), ok)
        for wrong in (
            f"(A;;GRGXGW;;;{sid})", f"(A;;0x1201bf;;;{sid})", f"(A;;FA;;;{sid})", f"(A;;GR;;;{sid})",
            f"(A;;0x1200a9;;;{other})", f"(D;;0x1200a9;;;{sid})", f"(A;OICI;0x1200a9;;;{sid})",
            f"(A;;0x1200a9;;;{sid})(A;;FA;;;{sid})",
        ):
            self.assertIsNone(granted.search(wrong), wrong)
        # The rerun says "unchanged" only for exactly one aionweb entry in either form, never under -Remove.
        self.assertIn("if (-not $Remove -and $mine.Count -eq 1 -and $mine[0] -match $granted)", text)
        # The check after writing uses the same pattern, not the literal text that was written.
        self.assertIn("$stored[0] -notmatch $granted", text)
        self.assertNotIn('[regex]::Escape("(A;;GRGX;;;$sid)")', text)
        # The descriptor seen on aiom after deployment (2026-12-21): one aionweb entry, in the mapped form.
        stored = (
            f"D:AI(A;;FR;;;{other})(A;;0x1200a9;;;{sid})(A;ID;0x1f019f;;;BA)(A;ID;0x1f019f;;;SY)(A;ID;FA;;;BA)"
        )
        entry = re.search(r"\$entry = '([^\n]*?)' \+ \[regex\]::Escape\(\$sid\) \+ '([^\n]*?)'", text)
        assert entry is not None
        mine = re.findall(entry.group(1) + re.escape(sid) + entry.group(2), stored)
        self.assertEqual(len(mine), 1)
        self.assertIsNotNone(granted.search(mine[0]))

    def test_registering_and_web_setup_call_the_acl_script(self) -> None:
        register = (_DEPLOY / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
        self.assertLess(register.index("Register-ScheduledTask @reg"), register.index("assist_run_acl.ps1')"))
        self.assertIn("Get-LocalUser -Name 'aionweb'", register)
        web = (_DEPLOY / "setup_aion_web.ps1").read_text(encoding="utf-8")
        self.assertIn("assist_run_acl.ps1", web)
        # No new write access: the only write grant on aionweb's behalf under config\ is still config\holds.
        for name in ("setup_aion_web.ps1", "setup_aiomsvc.ps1"):
            for line in (_DEPLOY / name).read_text(encoding="utf-8").splitlines():
                if "aionweb:(OI)(CI)M" in line:
                    self.assertIn("$holds", line, name)

    def test_rollback_never_forces_a_push(self) -> None:
        text = (_ROOT / "docs" / "ops-migrate-gw-to-vm.md").read_text(encoding="utf-8")
        start = text.index("### AI 解读改每天 13:00")
        section = text[start : text.index("### 升级", start)]
        self.assertNotIn("--force", section)
        self.assertIn("git revert", section)
        self.assertNotIn("-m 1", section, "a squash-merged PR is a plain commit; revert -m fails on it")

    def test_the_audit_kind_exists(self) -> None:
        from aion.auth.store import AUDIT_KINDS

        self.assertIn("assist_run", AUDIT_KINDS)


if __name__ == "__main__":
    unittest.main()
