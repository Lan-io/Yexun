"""LAN-191: offline queue and the ``run_assist`` task. No real model.

Recorded answers come from tests/fixtures/assist/ (LAN-190). Covers: disabled and
busy runs do nothing, an unreachable host leaves work queued with one log line,
dedupe by input hash, oldest first, retries up to 3, final refusals, expiry after
7 days, pruning, the time budget and CLI exit codes. The once-a-day schedule after
the nightly batch (LAN-228) is in tests/test_lan228_assist_daily.py.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.assist import cli  # noqa: E402
from aion.assist.client import AssistTransportError  # noqa: E402
from aion.assist.queue import (  # noqa: E402
    DONE,
    EXPIRED,
    FAILED,
    MAX_ATTEMPTS,
    QUEUED,
    Registered,
    load_items,
    queue_dir,
    retry_temperature,
    run_once,
    status_path,
)
from aion.assist.run import UseCase  # noqa: E402
from aion.assist.settings import AssistSettings, parse_assist  # noqa: E402
from test_lan190_assist import _INVENTORY, FakeTransport, _input, _use_case  # noqa: E402

_NOW = datetime(2026, 12, 14, 9, 0)


def _settings(dir_: Path, *, enabled: bool = True) -> AssistSettings:
    token = dir_ / "host.token"
    token.write_text("sk-test\n", encoding="utf-8")
    return parse_assist(
        {
            "enabled": enabled,
            "current": "dev-mac",
            "hosts": {
                "dev-mac": {
                    "base_url": "http://192.0.2.200:1234/v1",
                    "model": "ornith-1.5-35b-a3b-uncensored-mlx",
                    "token_file": str(token),
                    "levels": ["summary", "log"],
                    "personal": True,
                }
            },
        },
        program_root=dir_,
    )


def _registry(entries: list[tuple[str, Any]] | None = None) -> dict[str, Registered]:
    rows = entries if entries is not None else [("all", _input())]
    return {"test_case": Registered(_use_case(), lambda _root, _day, _inv: list(rows))}


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.settings = _settings(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_once(self, registry: dict[str, Registered] | None = None, **kw: Any):  # type: ignore[no-untyped-def]
        kw.setdefault("now", _NOW)
        kw.setdefault("lock_busy", lambda: False)
        kw.setdefault("transport", FakeTransport())
        return run_once(self.root, self.settings, _INVENTORY, registry if registry is not None else _registry(), **kw)

    def states(self) -> dict[str, str]:
        return {it["id"]: it["state"] for it in load_items(self.root)}


class TestGates(_Case):
    def test_disabled_does_nothing(self) -> None:
        fake = FakeTransport()
        report = run_once(
            self.root, _settings(self.root, enabled=False), _INVENTORY, _registry(),
            now=_NOW, lock_busy=lambda: False, transport=fake,
        )
        self.assertEqual(report.outcome, "disabled")
        self.assertEqual(fake.requests, [])
        self.assertFalse((self.root / "assist").exists())

    def test_busy_nightly_lock_does_nothing(self) -> None:
        fake = FakeTransport()
        report = self.run_once(lock_busy=lambda: True, transport=fake)
        self.assertEqual(report.outcome, "pipeline_busy")
        self.assertEqual(fake.requests, [])
        self.assertFalse((self.root / "assist").exists())

    def test_offline_host_keeps_work_queued(self) -> None:
        fake = FakeTransport(probe_status=503)
        report = self.run_once(transport=fake)
        self.assertEqual(report.outcome, "offline")
        self.assertEqual(report.enqueued, 1)
        self.assertEqual([m for m, *_ in fake.requests], ["GET"])
        (item,) = load_items(self.root)
        self.assertEqual((item["state"], item["attempts"]), (QUEUED, 0))
        status = json.loads(status_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(status["counts"][QUEUED], 1)
        self.assertEqual(status["last_run"]["outcome"], "offline")

    def test_offline_host_raising_is_not_an_error(self) -> None:
        def down(*_a: Any) -> tuple[int, bytes]:
            raise AssistTransportError("URLError")

        report = self.run_once(transport=down)
        self.assertEqual(report.outcome, "offline")
        self.assertEqual(set(self.states().values()), {QUEUED})


class TestProcessing(_Case):
    def test_done_writes_the_result_and_drops_the_input(self) -> None:
        report = self.run_once()
        self.assertEqual((report.outcome, report.done), ("drained", 1))
        (item,) = load_items(self.root)
        self.assertEqual(item["state"], DONE)
        self.assertNotIn("input", item)
        result = json.loads((self.root / item["result"]).read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["label"], "AI 解读 · 仅供参考")
        self.assertEqual(item["result"], f"reports/2026-12-14/assist/{item['id']}.json")

    def test_same_input_is_processed_once(self) -> None:
        fake = FakeTransport()
        self.run_once(transport=fake)
        # Same input under another key, and the same key again on a later run.
        report = self.run_once(_registry([("all", _input()), ("other", _input())]), transport=fake)
        self.assertEqual(report.enqueued, 0)
        self.assertEqual(len(fake.posts), 1)
        self.assertEqual(len(load_items(self.root)), 1)

    def test_oldest_first(self) -> None:
        second = _input()
        second["devices"][0]["risk_count"] = 2  # same numbers as the recorded answer, other input
        second["date"] = "2026-12-14b"
        self.run_once(_registry([("b", second)]), transport=FakeTransport(probe_status=503))
        self.run_once(_registry([("a", _input())]), now=_NOW + timedelta(minutes=30), transport=FakeTransport(probe_status=503))
        fake = FakeTransport()
        self.run_once(_registry([]), now=_NOW + timedelta(hours=1), transport=fake)
        sent = [json.loads(json.loads(body)["messages"][1]["content"])["date"] for body in fake.posts]
        self.assertEqual(sent, ["2026-12-14b", "2026-12-14"])

    def test_rejected_answers_retry_up_to_three_times(self) -> None:
        bad = FakeTransport("answer_invented_number.json")
        for n in range(1, MAX_ATTEMPTS + 1):
            report = self.run_once(now=_NOW + timedelta(minutes=30 * n), transport=bad)
            (item,) = load_items(self.root)
            self.assertEqual(item["attempts"], n)
            self.assertEqual(item["state"], FAILED if n == MAX_ATTEMPTS else QUEUED)
        self.assertEqual(report.failed, 1)
        self.assertIn("numbers not in the input", item["last_error"])
        record = json.loads((self.root / item["result"]).read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "failed")
        self.assertIsNone(record["answer"])
        # Final: never sent again.
        fake = FakeTransport()
        self.run_once(now=_NOW + timedelta(hours=3), transport=fake)
        self.assertEqual(fake.posts, [])

    def test_http_error_mid_run_stops_and_counts_an_attempt(self) -> None:
        class Flaky(FakeTransport):
            def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
                if method == "POST":
                    self.requests.append((method, url, headers, body))
                    return 502, b""
                return super().__call__(method, url, headers, body, timeout)

        second = _input()
        second["date"] = "2026-12-14b"
        fake = Flaky()
        report = self.run_once(_registry([("a", _input()), ("b", second)]), transport=fake)
        self.assertEqual(report.outcome, "offline")
        self.assertEqual(len(fake.posts), 1)
        items = load_items(self.root)
        self.assertEqual([it["attempts"] for it in items], [1, 0])
        self.assertEqual(items[0]["last_error"], "transport: HTTP 502")

    def test_malformed_answer_does_not_stop_the_run(self) -> None:
        class Garbled(FakeTransport):
            def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
                if method == "POST":
                    self.requests.append((method, url, headers, body))
                    return 200, b'{"choices": [{"message": {"content": "not json"}}]}'
                return super().__call__(method, url, headers, body, timeout)

        second = _input()
        second["date"] = "2026-12-14b"
        fake = Garbled()
        report = self.run_once(_registry([("a", _input()), ("b", second)]), transport=fake)
        self.assertEqual(report.outcome, "drained")
        self.assertEqual(len(fake.posts), 2)

    def test_input_with_ciphertext_fails_at_once(self) -> None:
        bad = _input()
        bad["devices"][0]["note"] = "local-user admin password cipher %^%#AbCdEf%^%#"
        fake = FakeTransport()
        report = self.run_once(_registry([("a", bad)]), transport=fake)
        self.assertEqual(report.failed, 1)
        (item,) = load_items(self.root)
        self.assertEqual((item["state"], item["last_error"]), (FAILED, "unmasked_secret"))
        self.assertEqual(fake.requests, [])

    def test_unknown_use_case_in_the_queue_fails(self) -> None:
        self.run_once(transport=FakeTransport(probe_status=503))
        report = self.run_once({}, now=_NOW + timedelta(minutes=30))
        self.assertEqual(report.failed, 1)
        self.assertEqual(load_items(self.root)[0]["last_error"], "unknown_use_case")

    def test_lock_taken_between_items_stops_the_run(self) -> None:
        second = _input()
        second["date"] = "2026-12-14b"
        calls = iter([False, True])
        report = self.run_once(_registry([("a", _input()), ("b", second)]), lock_busy=lambda: next(calls))
        self.assertEqual(report.outcome, "pipeline_busy")
        self.assertEqual(sorted(self.states().values()), [DONE, QUEUED])

    def test_budget(self) -> None:
        second = _input()
        second["date"] = "2026-12-14b"
        clock = _Clock()

        class Slow(FakeTransport):
            def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
                if method == "POST":
                    clock.t += 100
                return super().__call__(method, url, headers, body, timeout)

        report = self.run_once(_registry([("a", _input()), ("b", second)]), transport=Slow(), budget_s=50, monotonic=clock)
        self.assertEqual((report.outcome, report.done), ("budget", 1))

    def test_builder_error_does_not_stop_other_use_cases(self) -> None:
        def broken(_root: Path, _day: str, _inv: list[dict[str, Any]]) -> list[tuple[str, Any]]:
            raise ValueError("bug")

        registry = {**_registry(), "broken": Registered(_use_case(), broken)}
        report = self.run_once(registry)
        self.assertEqual(report.done, 1)
        self.assertEqual(report.errors, ["build:broken:ValueError"])

    def test_on_progress_emits_initial_and_per_item_counts(self) -> None:
        second = _input()
        second["date"] = "2026-12-14b"
        snapshots: list[dict[str, int]] = []
        report = self.run_once(_registry([("a", _input()), ("b", second)]), on_progress=snapshots.append)
        self.assertEqual((report.outcome, report.done), ("drained", 2))
        self.assertEqual(
            snapshots,
            [
                {"processed": 0, "total": 2, "done": 0, "failed": 0, "retried": 0},
                {"processed": 1, "total": 2, "done": 1, "failed": 0, "retried": 0},
                {"processed": 2, "total": 2, "done": 2, "failed": 0, "retried": 0},
            ],
        )

    def test_retry_temperature_helper_bounds(self) -> None:
        plain = _use_case()
        self.assertIsNone(retry_temperature(plain, attempts=1, last_error="transport: answer cut off at max_tokens"))
        opted = UseCase(
            name=plain.name,
            level=plain.level,
            prompt_version=plain.prompt_version,
            system_prompt=plain.system_prompt,
            answer_schema=plain.answer_schema,
            temperature=0.2,
            cutoff_retry_temperatures=(0.5, 0.7),
        )
        cutoff = "transport: answer cut off at max_tokens"
        self.assertIsNone(retry_temperature(opted, attempts=0, last_error=cutoff))
        self.assertIsNone(retry_temperature(opted, attempts=1, last_error="transport: answer is not JSON"))
        self.assertEqual(retry_temperature(opted, attempts=1, last_error=cutoff), 0.5)
        self.assertEqual(retry_temperature(opted, attempts=2, last_error=cutoff), 0.7)
        self.assertEqual(retry_temperature(opted, attempts=5, last_error=cutoff), 0.7)
        capped = UseCase(
            name=plain.name,
            level=plain.level,
            prompt_version=plain.prompt_version,
            system_prompt=plain.system_prompt,
            answer_schema=plain.answer_schema,
            temperature=0.2,
            cutoff_retry_temperatures=(0.95,),
        )
        self.assertEqual(retry_temperature(capped, attempts=1, last_error=cutoff), 0.8)
        higher_base = UseCase(
            name=plain.name,
            level=plain.level,
            prompt_version=plain.prompt_version,
            system_prompt=plain.system_prompt,
            answer_schema=plain.answer_schema,
            temperature=0.75,
            cutoff_retry_temperatures=(0.5, 0.7),
        )
        self.assertIsNone(retry_temperature(higher_base, attempts=1, last_error=cutoff))

    def test_cutoff_retries_raise_temperature_and_keep_base_for_other_errors(self) -> None:
        base = _use_case()
        uc = UseCase(
            name=base.name,
            level=base.level,
            prompt_version=base.prompt_version,
            system_prompt=base.system_prompt,
            answer_schema=base.answer_schema,
            temperature=0.2,
            cutoff_retry_temperatures=(0.5, 0.7),
        )
        reg = {uc.name: Registered(uc, lambda _r, _d, _i: [("a", _input())])}
        temps: list[float] = []

        class CutoffThenOk(FakeTransport):
            def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
                if method == "POST" and body is not None:
                    temps.append(json.loads(body.decode("utf-8"))["temperature"])
                    if len(temps) <= 2:
                        return 200, b'{"choices": [{"finish_reason": "length", "message": {"content": ""}}]}'
                return super().__call__(method, url, headers, body, timeout)

        fake = CutoffThenOk()
        self.run_once(reg, transport=fake)
        self.assertEqual(load_items(self.root)[0]["last_error"], "transport: answer cut off at max_tokens")
        self.run_once(reg, now=_NOW + timedelta(minutes=10), transport=fake)
        self.run_once(reg, now=_NOW + timedelta(minutes=20), transport=fake)
        self.assertEqual(temps, [0.2, 0.5, 0.7])
        item = load_items(self.root)[0]
        self.assertEqual(item["state"], DONE)
        result = json.loads((self.root / item["result"]).read_text(encoding="utf-8"))
        self.assertEqual(result["provenance"]["temperature"], 0.7)

    def test_non_cutoff_retry_keeps_base_temperature(self) -> None:
        base = _use_case()
        uc = UseCase(
            name=base.name,
            level=base.level,
            prompt_version=base.prompt_version,
            system_prompt=base.system_prompt,
            answer_schema=base.answer_schema,
            temperature=0.2,
            cutoff_retry_temperatures=(0.5, 0.7),
        )
        reg = {uc.name: Registered(uc, lambda _r, _d, _i: [("a", _input())])}
        temps: list[float] = []

        class BadJsonThenOk(FakeTransport):
            def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> tuple[int, bytes]:
                if method == "POST" and body is not None:
                    temps.append(json.loads(body.decode("utf-8"))["temperature"])
                    if len(temps) == 1:
                        return 200, b'{"choices": [{"finish_reason": "stop", "message": {"content": "not json"}}]}'
                return super().__call__(method, url, headers, body, timeout)

        fake = BadJsonThenOk()
        self.run_once(reg, transport=fake)
        self.run_once(reg, now=_NOW + timedelta(minutes=10), transport=fake)
        self.assertEqual(temps, [0.2, 0.2])
        self.assertEqual(load_items(self.root)[0]["state"], DONE)


class TestAging(_Case):
    def test_expired_after_seven_days_and_pruned_after_thirty(self) -> None:
        self.run_once(transport=FakeTransport(probe_status=503))
        report = self.run_once(_registry([]), now=_NOW + timedelta(days=7, minutes=1), transport=FakeTransport(probe_status=503))
        self.assertEqual(report.expired, 1)
        (item,) = load_items(self.root)
        self.assertEqual(item["state"], EXPIRED)
        self.assertNotIn("input", item)
        self.run_once(_registry([]), now=_NOW + timedelta(days=31))
        self.assertEqual(load_items(self.root), [])
        self.assertEqual(list(queue_dir(self.root).glob("*.json")), [])
        status = json.loads(status_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(status["items"], [])


class TestCli(unittest.TestCase):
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

    def _write(self, *, enabled: bool, extra: str = "") -> None:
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
{extra}""",
            encoding="utf-8",
        )

    def _log(self, day: str = "2026-12-14") -> str:
        return (self.data / "logs" / f"assist-{day}.log").read_text(encoding="utf-8")

    def test_disabled(self) -> None:
        self._write(enabled=False)
        code = cli.main(["--config", str(self.config), "--no-wait"], now=lambda: _NOW, lock_busy=lambda: False)
        self.assertEqual(code, 0)
        self.assertIn("outcome=disabled", self._log())

    def test_unreachable_host_is_exit_zero_with_one_line(self) -> None:
        fake = FakeTransport(probe_status=503)
        with mock.patch("aion.assist.cli.REGISTRY", _registry()):
            code = cli.main(["--config", str(self.config), "--no-wait"], now=lambda: _NOW, lock_busy=lambda: False, transport=fake)
        self.assertEqual(code, 0)
        lines = self._log().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("outcome=offline enqueued=1", lines[0])

    def test_bad_settings_exit_2(self) -> None:
        self._write(enabled=True, extra="  surprise: 1\n")
        code = cli.main(["--config", str(self.config), "--no-wait"], now=lambda: _NOW, lock_busy=lambda: False)
        self.assertEqual(code, 2)



@unittest.skipUnless(sys.platform == "win32", "Windows-only: kernel32 lock")
class TestLockProbeWindows(unittest.TestCase):
    def test_held_pipeline_or_nightly_lock_reads_busy_and_probe_releases(self) -> None:
        from aion.recovery.lock import ExclusiveFileLock, nightly_lock_path, pipeline_lock_path

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.assertFalse(cli.nightly_locks_busy(repo))
            for path in (pipeline_lock_path(repo), nightly_lock_path(repo)):
                lock = ExclusiveFileLock(path)
                token = lock.try_acquire()
                assert token is not None
                try:
                    self.assertTrue(cli.nightly_locks_busy(repo))
                finally:
                    token.release()
            # The probe itself left nothing held.
            for path in (pipeline_lock_path(repo), nightly_lock_path(repo)):
                token = ExclusiveFileLock(path).try_acquire()
                self.assertIsNotNone(token)
                assert token is not None
                token.release()


@unittest.skipUnless(sys.platform == "win32", "Windows-only: PowerShell 5.1 as Task Scheduler runs it")
class TestWrapperWindows(unittest.TestCase):
    def test_exit_code_is_passed_on(self) -> None:
        import shutil
        import subprocess

        with tempfile.TemporaryDirectory(prefix="lan191-wrapper-") as tmp:
            repo = Path(tmp)
            (repo / "scripts").mkdir()
            shutil.copyfile(_ROOT / "scripts" / "run_assist.ps1", repo / "scripts" / "run_assist.ps1")
            env = os.environ.copy()
            env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
            for code in (0, 2):
                (repo / "scripts" / "run_assist.py").write_text(f"raise SystemExit({code})\n", encoding="utf-8")
                proc = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(repo / "scripts" / "run_assist.ps1")],
                    cwd=str(repo), env=env, capture_output=True, text=True, errors="replace", timeout=120, check=False,
                )
                self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)


class TestScripts(unittest.TestCase):
    def test_task_template(self) -> None:
        text = (_ROOT / "deploy" / "aiom" / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
        # LAN-228 / LAN-237: once a day at 13:00, never a repeating daytime trigger.
        self.assertRegex(text, r"N='AI-OM-assist';\s*Script='run_assist\.ps1';\s*At='13:00';\s*L=\(New-TimeSpan -Hours 2\)")
        self.assertNotIn("RepetitionInterval", text)
        # Only its own switches turn it on or off; a new task is created disabled.
        self.assertIn("if ($EnableAssist) { $on = $true } elseif ($DisableAssist) { $on = $false } else { $on = [bool]$keepOn }", text)
        self.assertIn("$set.MultipleInstances = 'IgnoreNew'", text)
        # No addresses or tokens in the template.
        self.assertNotRegex(text, r"\b\d{1,3}(\.\d{1,3}){3}\b")
        self.assertNotIn("token", text.lower())

    def test_wrapper_is_ascii_and_takes_no_lock(self) -> None:
        text = (_ROOT / "scripts" / "run_assist.ps1").read_bytes()
        self.assertTrue(all(b < 0x80 for b in text))
        body = text.decode("ascii")
        self.assertNotIn("Enter-AionExclusiveLock", body)
        self.assertNotIn("pipeline.lock", body)
        self.assertIn("run_assist.py", body)


if __name__ == "__main__":
    unittest.main()
