"""LAN-186: bounded lock wait for standard / report / registration, hard limit for basic.

Cross-platform: the cockpit reads the new marker lines (waiting, completed after a
wait, skipped after the wait ran out, basic stopped at its limit), the marker
lines never count as a ``start`` / ``exit``, and the wait and timeout budgets fit
the fixed schedule and the tasks' ExecutionTimeLimit.

Windows only: the real wrappers run from a copy in a temporary repo (as in the
LAN-131 isolation test), against a synthetic lock held by this process and fake
stage scripts. Nothing is written under this source tree.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = Path(__file__).resolve().parent
for _p in (_SRC, _TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aion.cockpit.pipeline import (  # noqa: E402
    WAIT_GRACE,
    assemble_pipeline,
    read_lock_marks,
)
from aion.recovery.lock import ExclusiveFileLock, pipeline_lock_path  # noqa: E402
from aion.recovery.state import DUE_AT, parse_wrapper_log  # noqa: E402
from test_lan110_pipeline_status import (  # noqa: E402
    _BASIC_DONE,
    _D,
    _DAY,
    _MORNING,
    _complete_basic,
    _complete_day,
    _log_lines,
    _registration,
    _report,
    _run,
    _stamp,
    _states,
    _summary,
)

_SCRIPTS = _ROOT / "scripts"
_WINDOWS_ONLY = unittest.skipUnless(sys.platform == "win32", "Windows-only: kernel32 lock / PowerShell wrappers")

_WAITING_WRAPPERS = {
    "run_standard_all.ps1": ("standard", "standard-all", 1500),
    "run_report_daily.ps1": ("report", "report-daily", 600),
    "run_registration_daily.ps1": ("registration", "registration", 1200),
}


def _mark(root: Path, stage: str, moment: datetime, text: str) -> None:
    _log_lines(root, stage, [f"[{_stamp(moment)}] {text}"])


def _row(payload: dict, stage: str) -> dict:
    return next(row for row in payload["stages"] if row["stage"] == stage)


class _RootCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "logs").mkdir()
        (self.root / "data").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestMarkersAreNotRuns(unittest.TestCase):
    def test_wait_acquired_timeout_and_skip_lines_are_not_starts_or_exits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "standard-all.log"
            path.write_text(
                "\n".join(
                    [
                        "[2026-12-12 03:30:02] wait=lock stage=standard max=1500s",
                        "[2026-12-12 03:41:10] lock=acquired stage=standard waited=668s",
                        "[2026-12-12 03:55:02] skip=lock reason=wait_timeout stage=standard waited=1500s",
                        "[2026-12-12 03:20:00] timeout=stage stage=basic limit=3000s",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            log = parse_wrapper_log(path)
            self.assertEqual(log.starts, ())
            self.assertEqual(log.exits, ())
            marks = read_lock_marks([path])
            self.assertEqual(marks.last_wait_max, 1500)
            self.assertEqual(marks.last_acquired_waited, 668)
            self.assertEqual(marks.last_timeout_at, datetime(2026, 12, 12, 3, 20))


class TestCockpitStates(_RootCase):
    def test_waiting_stage_is_not_an_alert(self) -> None:
        _complete_basic(self.root)
        wait_at = _D.replace(hour=3, minute=30, second=2)
        _mark(self.root, "standard", wait_at, "wait=lock stage=standard max=1500s")
        payload = assemble_pipeline(self.root, now=_D.replace(hour=3, minute=45))
        row = _row(payload, "standard")
        self.assertEqual((row["state"], row["reason"]), ("waiting", "lock_wait"))
        self.assertEqual(row["wait_started_at"], wait_at.isoformat())
        self.assertEqual(payload["level"], "pending")
        self.assertEqual(_states(payload)["report"], "pending")

    def test_wait_with_no_outcome_past_its_budget_is_ambiguous(self) -> None:
        wait_at = _D.replace(hour=3, minute=30, second=2)
        _mark(self.root, "standard", wait_at, "wait=lock stage=standard max=1500s")
        late = wait_at + timedelta(seconds=1500) + WAIT_GRACE + timedelta(seconds=1)
        row = _row(assemble_pipeline(self.root, now=late), "standard")
        self.assertEqual((row["state"], row["reason"]), ("ambiguous", "wait_without_outcome"))

    def test_completed_after_a_wait_reports_the_wait(self) -> None:
        _complete_day(self.root)
        log = self.root / "logs" / f"standard-all-{_DAY}.log"
        body = log.read_text(encoding="utf-8")
        log.write_text(
            # The fixture's standard run starts at 03:30:30.
            f"[{_stamp(_D.replace(hour=3, minute=30, second=0))}] wait=lock stage=standard max=1500s\n"
            f"[{_stamp(_D.replace(hour=3, minute=30, second=28))}] lock=acquired stage=standard waited=28s\n"
            + body,
            encoding="utf-8",
        )
        payload = assemble_pipeline(self.root, now=_MORNING)
        row = _row(payload, "standard")
        self.assertEqual(row["state"], "complete")
        self.assertEqual(row["lock_wait_s"], 28)
        self.assertEqual(payload["level"], "ok")
        self.assertIsNone(_row(payload, "basic")["lock_wait_s"])

    def test_skip_after_the_wait_ran_out_is_wait_timeout(self) -> None:
        _complete_day(self.root)
        (self.root / "data" / _DAY / "summary_standard.json").unlink()
        (self.root / "logs" / f"standard-all-{_DAY}.log").unlink()
        _mark(self.root, "standard", _D.replace(hour=3, minute=30, second=2), "wait=lock stage=standard max=1500s")
        _mark(
            self.root,
            "standard",
            _D.replace(hour=3, minute=55, second=2),
            "skip=lock reason=wait_timeout stage=standard waited=1500s",
        )
        payload = assemble_pipeline(self.root, now=_MORNING)
        row = _row(payload, "standard")
        self.assertEqual((row["state"], row["reason"]), ("skipped", "wait_timeout"))
        self.assertEqual(payload["level"], "alert")

    def test_a_new_wait_after_an_old_skip_reads_as_waiting(self) -> None:
        _mark(self.root, "report", _D.replace(hour=4, minute=10), "skip=lock reason=wait_timeout stage=report waited=600s")
        _mark(self.root, "report", _D.replace(hour=9, minute=0), "wait=lock stage=report max=600s")
        row = _row(assemble_pipeline(self.root, now=_D.replace(hour=9, minute=2)), "report")
        self.assertEqual((row["state"], row["reason"]), ("waiting", "lock_wait"))

    def test_lock_acquired_before_the_start_line_is_running(self) -> None:
        _mark(self.root, "report", _D.replace(hour=4, minute=0, second=3), "wait=lock stage=report max=600s")
        _mark(self.root, "report", _D.replace(hour=4, minute=3), "lock=acquired stage=report waited=177s")
        row = _row(assemble_pipeline(self.root, now=_D.replace(hour=4, minute=3, second=1)), "report")
        self.assertEqual((row["state"], row["reason"]), ("running", "lock_acquired"))

    def test_basic_stopped_at_its_limit_is_a_timeout_not_a_device_failure(self) -> None:
        start = _D.replace(hour=2, minute=30, second=3)
        stop = _D.replace(hour=3, minute=20, second=3)
        _run(self.root, "basic", start, None)
        _mark(self.root, "basic", stop, "timeout=stage stage=basic limit=3000s")
        _mark(self.root, "basic", stop, "exit=5")
        payload = assemble_pipeline(self.root, now=_MORNING)
        row = _row(payload, "basic")
        self.assertEqual((row["state"], row["reason"], row["exit_code"]), ("failed", "timeout", 5))
        self.assertEqual(payload["level"], "alert")

    def test_exit_5_without_the_timeout_line_stays_a_plain_failure(self) -> None:
        _run(self.root, "basic", _D.replace(hour=2, minute=30), _BASIC_DONE, code=5)
        row = _row(assemble_pipeline(self.root, now=_MORNING), "basic")
        self.assertEqual((row["state"], row["reason"]), ("failed", "exit_5"))

    def test_a_rerun_after_a_timeout_completes(self) -> None:
        _run(self.root, "basic", _D.replace(hour=2, minute=30), None)
        _mark(self.root, "basic", _D.replace(hour=3, minute=20), "timeout=stage stage=basic limit=3000s")
        _mark(self.root, "basic", _D.replace(hour=3, minute=20), "exit=5")
        rerun_end = _D.replace(hour=8, minute=34)
        _run(self.root, "basic", _D.replace(hour=8, minute=30), rerun_end)
        _summary(self.root, "basic", done=rerun_end)
        meta = self.root / "data" / _DAY / "dev-01" / "meta_basic.json"
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text("{}", encoding="utf-8")
        _report(self.root)
        _registration(self.root)
        row = _row(assemble_pipeline(self.root, now=_MORNING), "basic")
        self.assertEqual(row["state"], "complete")
        self.assertIsNone(row["lock_wait_s"])

    def test_untouched_night_reads_exactly_as_before(self) -> None:
        _complete_day(self.root)
        payload = assemble_pipeline(self.root, now=_MORNING)
        self.assertEqual(set(_states(payload).values()), {"complete"})
        self.assertTrue(all(row["lock_wait_s"] is None for row in payload["stages"]))
        self.assertTrue(all(row["wait_started_at"] is None for row in payload["stages"]))


def _ps_param_default(text: str, name: str) -> int:
    match = re.search(r"\]\s*\[int\]\$" + name + r"\s*=\s*(\d+)", text)
    assert match, name
    return int(match.group(1))


def _task_limits() -> dict[str, timedelta]:
    text = (_ROOT / "deploy" / "aiom" / "register_aiom_tasks.ps1").read_text(encoding="utf-8")
    out: dict[str, timedelta] = {}
    for match in re.finditer(r"S='(?P<s>run_\w+\.ps1)';\s*T='\d\d:\d\d';\s*L=\(New-TimeSpan -(?P<u>Hours|Minutes) (?P<n>\d+)\)", text):
        n = int(match.group("n"))
        out[match.group("s")] = timedelta(hours=n) if match.group("u") == "Hours" else timedelta(minutes=n)
    return out


class TestBudgets(unittest.TestCase):
    """The wait and timeout defaults against the fixed schedule and task limits."""

    def test_waits_end_five_minutes_before_the_next_stage_and_fit_the_task_limit(self) -> None:
        limits = _task_limits()
        self.assertEqual(set(limits), {"run_basic_all.ps1", *_WAITING_WRAPPERS})
        order = ["basic", "standard", "report", "registration"]
        for name, (stage, _prefix, expected) in _WAITING_WRAPPERS.items():
            text = (_SCRIPTS / name).read_text(encoding="utf-8")
            wait = _ps_param_default(text, "LockWaitSeconds")
            self.assertEqual(wait, expected, name)
            self.assertGreaterEqual(limits[name] - timedelta(seconds=wait), timedelta(minutes=10), name)
            start = datetime.combine(_D.date(), DUE_AT[stage])
            nxt = order.index(stage) + 1
            if nxt < len(order):
                following = datetime.combine(_D.date(), DUE_AT[order[nxt]])
                self.assertLessEqual(start + timedelta(seconds=wait), following - timedelta(minutes=5), name)

    def test_basic_limit_ends_before_standard_and_inside_its_task_limit(self) -> None:
        text = (_SCRIPTS / "run_basic_all.ps1").read_text(encoding="utf-8")
        limit = _ps_param_default(text, "TimeoutSeconds")
        self.assertEqual(limit, 3000)
        end = datetime.combine(_D.date(), DUE_AT["basic"]) + timedelta(seconds=limit)
        self.assertLessEqual(end, datetime.combine(_D.date(), DUE_AT["standard"]) - timedelta(minutes=10))
        self.assertLess(timedelta(seconds=limit), _task_limits()["run_basic_all.ps1"])
        self.assertNotIn("LockWaitSeconds", text)
        self.assertIn("Enter-AionExclusiveLock", text)

    def test_wrapper_scripts_stay_ascii(self) -> None:
        # Windows PowerShell 5.1 reads a BOM-less script in the ANSI code page.
        for name in ("_pipeline_lock.ps1", "_stage_timeout.ps1", "run_basic_all.ps1", *_WAITING_WRAPPERS):
            data = (_SCRIPTS / name).read_bytes()
            self.assertTrue(all(b < 0x80 for b in data), name)

    def test_timeout_kills_python_children_only(self) -> None:
        text = (_SCRIPTS / "_stage_timeout.ps1").read_text(encoding="utf-8")
        self.assertIn('StartsWith("python"', text)
        self.assertNotIn("taskkill", text)
        self.assertNotIn("Stop-Process", text)


# ---------------------------------------------------------------------------
# Windows: run the real wrappers from a temporary repo copy.
# ---------------------------------------------------------------------------


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _alive(pid: int) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


@_WINDOWS_ONLY
class TestWrappersWindows(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="lan186-wrapper-"))
        self.assertFalse(_within(self.root, _ROOT))
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        for name in ("_pipeline_lock.ps1", "_stage_timeout.ps1", "_data_root.ps1"):
            shutil.copyfile(_SCRIPTS / name, self.scripts / name)
        # Data root = this temp repo (never the real settings.yaml).
        (self.scripts / "_print_data_root.py").write_text(
            f"print({str(self.root)!r})\n", encoding="utf-8"
        )
        self.invoked = self.root / "stage-invoked"
        self.day = datetime.now().strftime("%Y-%m-%d")
        self.env = os.environ.copy()
        self.env.pop("AION_DATA_ROOT", None)
        self.env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + self.env.get("PATH", "")

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def _wrapper(self, name: str) -> Path:
        shutil.copyfile(_SCRIPTS / name, self.scripts / name)
        self.assertEqual((self.scripts / name).read_bytes(), (_SCRIPTS / name).read_bytes())
        return self.scripts / name

    def _fake_stage(self, name: str, body: str = "") -> None:
        (self.scripts / name).write_text(
            "import os, pathlib\n"
            f"p = pathlib.Path({str(self.invoked)!r})\n"
            "with p.open('a', encoding='utf-8') as h:\n"
            "    h.write(f'{os.getpid()}\\n')\n" + body,
            encoding="utf-8",
        )

    def _command(self, wrapper: Path, *args: str) -> list[str]:
        return [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(wrapper),
            *args,
        ]

    def _stage_log(self, prefix: str) -> Path:
        return self.root / "logs" / f"{prefix}-{self.day}.log"

    def _hold(self) -> ExclusiveFileLock:
        lock = ExclusiveFileLock(pipeline_lock_path(self.root))
        self.assertTrue(_within(lock.path, self.root))
        self.assertIsNotNone(lock.try_acquire())
        return lock

    def test_standard_waits_for_the_lock_then_runs(self) -> None:
        wrapper = self._wrapper("run_standard_all.ps1")
        self._fake_stage("collect.py", "raise SystemExit(0)\n")
        lock = self._hold()
        proc = subprocess.Popen(
            self._command(wrapper, "-LockWaitSeconds", "90", "-LockPollSeconds", "1"),
            cwd=str(self.root),
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        log = self._stage_log("standard-all")
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if log.is_file() and "wait=lock" in log.read_text(encoding="utf-8-sig"):
                    break
                time.sleep(0.5)
            self.assertFalse(self.invoked.exists(), "stage ran while the lock was held")
        finally:
            lock.release()
        out, _ = proc.communicate(timeout=120)
        self.assertEqual(proc.returncode, 0, out)
        text = log.read_text(encoding="utf-8-sig")
        order = [text.index(m) for m in ("wait=lock stage=standard max=90s", "lock=acquired stage=standard", "] start ", "] exit=0")]
        self.assertEqual(order, sorted(order), text)
        self.assertNotIn("skip=lock", text)
        self.assertTrue(self.invoked.exists())
        self.assertFalse((self.root / "temp" / "recovery" / "pipeline-skips.log").exists())

    def test_report_gives_up_after_its_wait_and_skips(self) -> None:
        wrapper = self._wrapper("run_report_daily.ps1")
        self._fake_stage("generate_daily_report.py", "raise SystemExit(0)\n")
        lock = self._hold()
        try:
            proc = subprocess.run(
                self._command(wrapper, "-LockWaitSeconds", "3", "-LockPollSeconds", "1"),
                cwd=str(self.root),
                env=self.env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=120,
                check=False,
            )
        finally:
            lock.release()
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        text = self._stage_log("report-daily").read_text(encoding="utf-8-sig")
        self.assertIn("wait=lock stage=report max=3s", text)
        self.assertRegex(text, r"skip=lock reason=wait_timeout stage=report waited=\d+s")
        self.assertNotIn("] start ", text)
        skips = (self.root / "temp" / "recovery" / "pipeline-skips.log").read_text(encoding="utf-8-sig")
        self.assertIn("reason=wait_timeout stage=report", skips)
        self.assertFalse(self.invoked.exists())

    def test_zero_wait_keeps_the_old_immediate_skip(self) -> None:
        wrapper = self._wrapper("run_registration_daily.ps1")
        self._fake_stage("generate_registration.py", "raise SystemExit(0)\n")
        self._fake_stage("rebuild_cockpit_index.py", "raise SystemExit(0)\n")
        lock = self._hold()
        try:
            proc = subprocess.run(
                self._command(wrapper, "-LockWaitSeconds", "0"),
                cwd=str(self.root),
                env=self.env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=120,
                check=False,
            )
        finally:
            lock.release()
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        text = self._stage_log("registration").read_text(encoding="utf-8-sig")
        self.assertIn("skip=lock reason=pipeline_busy stage=registration", text)
        self.assertNotIn("wait=lock", text)
        self.assertFalse(self.invoked.exists())

    def test_basic_hard_limit_kills_the_stage_and_frees_the_lock(self) -> None:
        wrapper = self._wrapper("run_basic_all.ps1")
        self._fake_stage("collect.py", "import time\ntime.sleep(300)\nraise SystemExit(0)\n")
        started = time.monotonic()
        proc = subprocess.run(
            self._command(wrapper, "-TimeoutSeconds", "5"),
            cwd=str(self.root),
            env=self.env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=180,
            check=False,
        )
        self.assertLess(time.monotonic() - started, 120, "wrapper did not stop the stage")
        self.assertEqual(proc.returncode, 5, proc.stdout + proc.stderr)
        text = self._stage_log("basic-all").read_text(encoding="utf-8-sig")
        self.assertIn("timeout=stage stage=basic limit=5s", text)
        self.assertIn("] exit=5", text)
        self.assertLess(text.index("timeout=stage"), text.index("] exit=5"))
        pids = [int(x) for x in self.invoked.read_text(encoding="utf-8").split()]
        self.assertTrue(pids)
        for pid in pids:
            self.assertFalse(_alive(pid), pid)
        lock = ExclusiveFileLock(pipeline_lock_path(self.root))
        token = lock.try_acquire()
        self.assertIsNotNone(token, "pipeline lock still held after the timeout")
        assert token is not None
        token.release()

    def test_basic_within_its_limit_is_unchanged(self) -> None:
        wrapper = self._wrapper("run_basic_all.ps1")
        self._fake_stage("collect.py", "raise SystemExit(0)\n")
        proc = subprocess.run(
            self._command(wrapper, "-TimeoutSeconds", "120"),
            cwd=str(self.root),
            env=self.env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=180,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        text = self._stage_log("basic-all").read_text(encoding="utf-8-sig")
        self.assertIn("] exit=0", text)
        self.assertNotIn("timeout=stage", text)


if __name__ == "__main__":
    unittest.main()
