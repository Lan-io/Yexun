"""LAN-196: sequential nightly batch (one entry runs the four wrappers in order).

Cross-platform: the cockpit reads ``logs/nightly-<day>.log``. While the run is
open, stages it has not reached are queued (not missed, not blocked); a stage it
has begun reads as running; finished stages keep their own state. Budgets: the
per-stage limits fit the task limit and the cockpit's running grace. The
registration script keeps the two schedules exclusive.

Windows only: ``run_nightly.ps1`` runs from a temporary repo copy with fake stage
wrappers: order, keep-going after a failure, the outer stage limit, and the
nightly lock. Nothing is written under this source tree.
"""

from __future__ import annotations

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
    NIGHTLY_GRACE,
    RUNNING_GRACE,
    assemble_pipeline,
    read_nightly,
)
from aion.recovery.lock import ExclusiveFileLock  # noqa: E402
from test_lan110_pipeline_status import (  # noqa: E402
    _BASIC_DONE,
    _D,
    _DAY,
    _MORNING,
    _complete_basic,
    _complete_day,
    _run,
    _stamp,
    _states,
)

_SCRIPTS = _ROOT / "scripts"
_NIGHTLY = _SCRIPTS / "run_nightly.ps1"
_REGISTER = _ROOT / "deploy" / "aiom" / "register_aiom_tasks.ps1"
_WINDOWS_ONLY = unittest.skipUnless(sys.platform == "win32", "Windows-only: PowerShell orchestrator")

_START = _D.replace(hour=2, minute=30)


def _nightly(root: Path, lines: list[tuple[datetime, str]], day: str = _DAY) -> Path:
    path = root / "logs" / f"nightly-{day}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for moment, text in lines:
            handle.write(f"[{_stamp(moment)}] {text}\n")
    return path


def _row(payload: dict, stage: str) -> dict:
    return next(row for row in payload["stages"] if row["stage"] == stage)


def _ps_default(text: str, name: str) -> int:
    match = re.search(r"\$" + name + r"\s*=\s*(\d+)", text)
    assert match, name
    return int(match.group(1))


class _RootCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "logs").mkdir()
        (self.root / "data").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestReadNightly(_RootCase):
    def test_latest_run_and_its_stage_lines(self) -> None:
        path = _nightly(
            self.root,
            [
                (_START, "start mode=sequential stages=basic,standard,report,registration"),
                (_START, "stage=basic begin limit=3300s"),
                (_BASIC_DONE, "stage=basic end code=0 seconds=240"),
                (_BASIC_DONE, "stage=standard begin limit=3000s"),
            ],
        )
        run = read_nightly([path])
        assert run is not None
        self.assertEqual(run.started_at, _START)
        self.assertIsNone(run.ended_at)
        self.assertEqual(run.begun, frozenset({"basic", "standard"}))
        self.assertEqual(run.ended, frozenset({"basic"}))

        # A second (manual) run later the same day replaces the first.
        later = _D.replace(hour=10)
        _nightly(self.root, [(later, "start mode=sequential stages=basic"), (later, "end failed=none")])
        run = read_nightly([path])
        assert run is not None
        self.assertEqual((run.started_at, run.ended_at, run.begun), (later, later, frozenset()))

    def test_no_run_and_skip_only(self) -> None:
        self.assertIsNone(read_nightly([self.root / "logs" / "nightly-x.log"]))
        path = _nightly(self.root, [(_START, "skip=lock reason=nightly_busy stage=nightly")])
        self.assertIsNone(read_nightly([path]))


class TestCockpitSequential(_RootCase):
    def test_fixed_mode_without_nightly_logs_is_unchanged(self) -> None:
        _complete_day(self.root)
        payload = assemble_pipeline(self.root, now=_MORNING)
        self.assertEqual(payload["mode"], "fixed")
        self.assertIsNone(payload["nightly"])
        self.assertEqual(payload["level"], "ok")

    def test_later_stages_are_queued_while_a_slow_stage_runs(self) -> None:
        # basic took long; standard started at 03:50 and is still running at 04:30,
        # past report's and registration's old fixed times.
        _complete_basic(self.root)
        standard_at = _D.replace(hour=3, minute=50)
        _nightly(
            self.root,
            [
                (_START, "start mode=sequential stages=basic,standard,report,registration"),
                (_START, "stage=basic begin limit=3300s"),
                (standard_at, "stage=basic end code=0 seconds=4800"),
                (standard_at, "stage=standard begin limit=3000s"),
            ],
        )
        _run(self.root, "standard", standard_at, None)
        payload = assemble_pipeline(self.root, now=_D.replace(hour=4, minute=30))
        self.assertEqual(payload["mode"], "sequential")
        self.assertTrue(payload["nightly"]["open"])
        states = _states(payload)
        self.assertEqual(states, {"basic": "complete", "standard": "running", "report": "pending", "registration": "pending"})
        self.assertEqual(_row(payload, "report")["reason"], "queued")
        self.assertEqual(payload["level"], "pending")

    def test_begun_stage_without_its_start_line_is_running(self) -> None:
        _complete_basic(self.root)
        _nightly(
            self.root,
            [
                (_START, "start mode=sequential stages=basic,standard,report,registration"),
                (_START, "stage=basic begin limit=3300s"),
                (_BASIC_DONE, "stage=basic end code=0 seconds=240"),
                (_BASIC_DONE, "stage=standard begin limit=3000s"),
            ],
        )
        row = _row(assemble_pipeline(self.root, now=_BASIC_DONE + timedelta(seconds=5)), "standard")
        self.assertEqual((row["state"], row["reason"]), ("running", "nightly_started"))

    def test_a_failed_stage_keeps_its_failure_and_the_rest_ran(self) -> None:
        _complete_day(self.root)
        # Replace the report run with a failed one inside the nightly run.
        report_log = self.root / "logs" / f"report-daily-{_DAY}.log"
        report_log.unlink()
        _run(self.root, "report", _D.replace(hour=2, minute=40), _D.replace(hour=2, minute=41), 2)
        _nightly(
            self.root,
            [
                (_START, "start mode=sequential stages=basic,standard,report,registration"),
                *[(_START, f"stage={s} begin limit=1s") for s in ("basic", "standard", "report", "registration")],
                *[(_START, f"stage={s} end code=0 seconds=1") for s in ("basic", "standard", "registration")],
                (_START, "stage=report end code=2 seconds=60"),
                (_D.replace(hour=2, minute=50), "end failed=report"),
            ],
        )
        payload = assemble_pipeline(self.root, now=_MORNING)
        self.assertFalse(payload["nightly"]["open"])
        self.assertEqual(_row(payload, "report")["state"], "failed")
        self.assertEqual(payload["level"], "alert")

    def test_a_run_past_its_task_limit_no_longer_holds_stages_back(self) -> None:
        _nightly(self.root, [(_START, "start mode=sequential stages=basic,standard,report,registration")])
        late = _START + NIGHTLY_GRACE + timedelta(minutes=1)
        payload = assemble_pipeline(self.root, now=late)
        self.assertFalse(payload["nightly"]["open"])
        self.assertEqual(_states(payload)["basic"], "missing")

    def test_yesterdays_run_sets_the_mode_before_tonight(self) -> None:
        yesterday = (_D - timedelta(days=1)).strftime("%Y-%m-%d")
        _nightly(self.root, [(_START - timedelta(days=1), "start mode=sequential stages=basic")], day=yesterday)
        payload = assemble_pipeline(self.root, now=_D.replace(hour=1))
        self.assertEqual(payload["mode"], "sequential")
        self.assertIsNone(payload["nightly"])
        self.assertEqual(set(_states(payload).values()), {"pending"})


class TestBudgets(unittest.TestCase):
    def setUp(self) -> None:
        self.text = _NIGHTLY.read_text(encoding="utf-8")
        self.limits = {
            stage: _ps_default(self.text, f"{stage}LimitSeconds")
            for stage in ("Basic", "Standard", "Report", "Registration")
        }

    def test_stage_limits(self) -> None:
        basic_own = _ps_default((_SCRIPTS / "run_basic_all.ps1").read_text(encoding="utf-8"), "TimeoutSeconds")
        # basic keeps its own limit; the outer one is only a backstop.
        self.assertGreater(self.limits["Basic"], basic_own)
        # A stage the cockpit reads as running is killed before it would read as an open start.
        for stage, seconds in self.limits.items():
            self.assertLessEqual(timedelta(seconds=seconds), RUNNING_GRACE, stage)
        total = timedelta(seconds=sum(self.limits.values()))
        self.assertLessEqual(total + timedelta(minutes=30), NIGHTLY_GRACE)

    def test_task_limit_matches_the_cockpit_grace(self) -> None:
        text = _REGISTER.read_text(encoding="utf-8")
        match = re.search(r"N='AI-OM-nightly';\s*Script='run_nightly\.ps1';\s*At='02:30';\s*L=\(New-TimeSpan -Hours (\d+)\)", text)
        assert match, "AI-OM-nightly definition"
        self.assertEqual(timedelta(hours=int(match.group(1))), NIGHTLY_GRACE)

    def test_order_and_wrappers(self) -> None:
        names = re.findall(r'Name = "(\w+)";\s*Script = "(run_\w+\.ps1)"', self.text)
        self.assertEqual(
            names,
            [
                ("basic", "run_basic_all.ps1"),
                ("standard", "run_standard_all.ps1"),
                ("report", "run_report_daily.ps1"),
                ("registration", "run_registration_daily.ps1"),
            ],
        )
        for _stage, script in names:
            self.assertTrue((_SCRIPTS / script).is_file(), script)

    def test_scripts_stay_ascii(self) -> None:
        for path in (_NIGHTLY, _REGISTER):
            self.assertTrue(all(b < 0x80 for b in path.read_bytes()), path.name)

    def test_schedules_are_exclusive_and_default_keeps_state(self) -> None:
        text = _REGISTER.read_text(encoding="utf-8")
        self.assertIn("-Enable/-Fixed, -Sequential and -Disable are exclusive", text)
        self.assertIn("elseif ($Fixed) { $on = $d.Mode -eq 'fixed' }", text)
        # Sequential keeps the stage tasks enabled for manual reruns, but without a trigger.
        self.assertIn("elseif ($Sequential) { $on = $true }", text)
        self.assertIn("if ($Sequential) { $manualOnly = $true }", text)
        self.assertIn("if (-not $manualOnly) { $reg.Trigger = New-ScheduledTaskTrigger -Daily -At $d.T }", text)
        self.assertIn("else { $on = [bool]$keepOn }", text)

    def test_trigger_count_ignores_the_null_of_a_trigger_less_task(self) -> None:
        # A task with no trigger has Triggers = $null and @($null).Count is 1: the plain
        # count made a rotation-only run put the stage triggers back next to AI-OM-nightly.
        text = _REGISTER.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"@\(\$\w+\.Triggers\)\.Count")
        self.assertIn("$keepManual = $existing -and @($existing.Triggers | Where-Object { $_ }).Count -eq 0", text)

    def test_orchestrator_does_not_hold_the_pipeline_lock(self) -> None:
        self.assertIn("nightly.lock", self.text)
        self.assertNotIn("pipeline.lock", self.text)
        self.assertNotIn("Wait-AionPipelineLock", self.text)


# ---------------------------------------------------------------------------
# Windows: run_nightly.ps1 from a temporary repo copy with fake stage wrappers.
# ---------------------------------------------------------------------------

_FAKE_WRAPPER = """param()
$order = Join-Path (Split-Path -Parent $PSScriptRoot) "order.txt"
Add-Content -LiteralPath $order -Value "{name} begin" -Encoding ascii
Start-Sleep -Seconds {sleep}
Add-Content -LiteralPath $order -Value "{name} end" -Encoding ascii
exit {code}
"""


@_WINDOWS_ONLY
class TestNightlyWindows(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="lan196-nightly-"))
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        for name in ("_pipeline_lock.ps1", "_data_root.ps1", "run_nightly.ps1"):
            shutil.copyfile(_SCRIPTS / name, self.scripts / name)
        (self.scripts / "_print_data_root.py").write_text(f"print({str(self.root)!r})\n", encoding="utf-8")
        self.day = datetime.now().strftime("%Y-%m-%d")
        self.env = os.environ.copy()
        self.env.pop("AION_DATA_ROOT", None)
        self.env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + self.env.get("PATH", "")

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def _fakes(self, **spec: tuple[int, int]) -> None:
        names = {
            "basic": "run_basic_all.ps1",
            "standard": "run_standard_all.ps1",
            "report": "run_report_daily.ps1",
            "registration": "run_registration_daily.ps1",
        }
        for stage, script in names.items():
            sleep, code = spec.get(stage, (0, 0))
            (self.scripts / script).write_text(
                _FAKE_WRAPPER.format(name=stage, sleep=sleep, code=code), encoding="ascii"
            )

    def _run(self, *args: str, timeout: int = 240) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(self.scripts / "run_nightly.ps1"),
                *args,
            ],
            cwd=str(self.root),
            env=self.env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )

    def _order(self) -> list[str]:
        return (self.root / "order.txt").read_text(encoding="ascii").split("\n")[:-1]

    def _log(self) -> str:
        return (self.root / "logs" / f"nightly-{self.day}.log").read_text(encoding="utf-8-sig")

    def test_runs_in_order_and_keeps_going_after_a_failure(self) -> None:
        self._fakes(basic=(1, 0), standard=(1, 1), report=(0, 0), registration=(0, 0))
        proc = self._run()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        stages = ["basic", "standard", "report", "registration"]
        self.assertEqual(self._order(), [f"{s} {e}" for s in stages for e in ("begin", "end")])
        log = self._log()
        self.assertIn("start mode=sequential stages=basic,standard,report,registration", log)
        self.assertIn("stage=standard end code=1", log)
        self.assertIn("stage=registration end code=0", log)
        self.assertIn("end failed=standard", log)
        run = read_nightly([self.root / "logs" / f"nightly-{self.day}.log"])
        assert run is not None
        self.assertEqual(run.ended, frozenset(stages))

    def test_all_good_exits_zero(self) -> None:
        self._fakes()
        proc = self._run()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("end failed=none", self._log())

    def test_outer_limit_kills_the_stage_and_the_next_one_runs(self) -> None:
        self._fakes(standard=(300, 0))
        started = time.monotonic()
        proc = self._run("-StandardLimitSeconds", "5")
        self.assertLess(time.monotonic() - started, 180)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        order = self._order()
        self.assertIn("standard begin", order)
        self.assertNotIn("standard end", order)
        self.assertEqual(order[-2:], ["registration begin", "registration end"])
        stage_log = (self.root / "logs" / f"standard-all-{self.day}.log").read_text(encoding="utf-8-sig")
        self.assertIn("timeout=stage stage=standard limit=5s by=nightly", stage_log)
        self.assertIn("] exit=5", stage_log)
        self.assertIn("stage=standard end code=5", self._log())

    def test_second_run_while_one_holds_the_nightly_lock_exits_3(self) -> None:
        self._fakes()
        lock = ExclusiveFileLock(self.root / "temp" / "recovery" / "nightly.lock")
        token = lock.try_acquire()
        self.assertIsNotNone(token)
        assert token is not None
        try:
            proc = self._run()
        finally:
            token.release()
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertFalse((self.root / "order.txt").exists())
        self.assertIn("skip=lock reason=nightly_busy stage=nightly", self._log())


if __name__ == "__main__":
    unittest.main()
