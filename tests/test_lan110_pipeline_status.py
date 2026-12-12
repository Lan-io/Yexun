"""LAN-110: tonight's pipeline status on the cockpit (read-only).

Synthetic logs and artifacts only. Covers the five cases the ticket names
(complete, ``skip=lock``, exit != 0, open start, not yet due) plus the missed
run, the demo / no-logs roots and the API's read-only contract.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.pipeline import assemble_pipeline, read_skip_marks  # noqa: E402
from aion.paths import DEMO_MANIFEST  # noqa: E402
from aion.recovery.state import DUE_AT, STAGES, stage_log_path  # noqa: E402

_DAY = "2026-12-12"
_D = datetime(2026, 12, 12)
_BASIC_DONE = _D.replace(hour=2, minute=34)
_STANDARD_DONE = _D.replace(hour=3, minute=33, second=30)
_REPORT_AT = _D.replace(hour=4, minute=0, second=9)
_REGISTERED = _D.replace(hour=4, minute=15, second=4)
_MORNING = _D.replace(hour=9, minute=0)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _touch(path: Path, moment: datetime) -> None:
    epoch = moment.timestamp()
    os.utime(path, (epoch, epoch))


def _summary(root: Path, profile: str, *, done: datetime, eligible: int = 5, failed: int = 0) -> None:
    devices = [
        {"device_id": f"dev-{i:02d}", "status": "fail" if i <= failed else "ok"}
        for i in range(1, eligible + 1)
    ]
    _write_json(
        root / "data" / _DAY / f"summary_{profile}.json",
        {
            "profile": profile,
            "mode": "all",
            "collection_date": _DAY,
            "started_at": _stamp(done - timedelta(minutes=4)),
            "finished_at": _stamp(done),
            "fail_fast": False,
            "eligible_count": eligible,
            "attempted_count": eligible,
            "succeeded_count": eligible - failed,
            "failed_count": failed,
            "skipped_count": 0,
            "not_attempted_count": 0,
            "success": failed == 0,
            "devices": devices,
        },
    )


def _log_lines(root: Path, stage: str, lines: list[str], *, base: Path | None = None) -> Path:
    path = stage_log_path(base or root, stage, _DAY)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(line + "\n")
    return path


def _run(root: Path, stage: str, start: datetime, end: datetime | None, code: int = 0) -> None:
    lines = [f"[{_stamp(start)}] start python=py cwd=repo profile={stage}"]
    if end is not None:
        lines.append(f"[{_stamp(end)}] exit={code}")
    _log_lines(root, stage, lines)


def _skip(root: Path, stage: str, moment: datetime, reason: str = "pipeline_busy", *, base: Path | None = None) -> None:
    _log_lines(root, stage, [f"[{_stamp(moment)}] skip=lock reason={reason} stage={stage}"], base=base)


def _report(root: Path) -> None:
    analysis = root / "reports" / _DAY / "analysis.json"
    html = root / "reports" / _DAY / "daily_inspection.html"
    _write_json(
        analysis,
        {
            "date": _DAY,
            "generated_at": _stamp(_REPORT_AT),
            "profiles": {
                "basic": {"present": True, "incomplete": False, "finished_at": _stamp(_BASIC_DONE)},
                "standard": {"present": True, "incomplete": False, "finished_at": _stamp(_STANDARD_DONE)},
            },
        },
    )
    html.write_text("<html></html>", encoding="utf-8")
    _touch(analysis, _REPORT_AT)
    _touch(html, _REPORT_AT)


def _registration(root: Path, *, basic_failed: int = 0) -> None:
    xlsx = root / "reports" / _DAY / "registration.xlsx"
    xlsx.write_bytes(b"PK-synthetic")
    _touch(xlsx, _REGISTERED)
    path = root / "data" / "cockpit.sqlite"
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE day_index (
          day TEXT PRIMARY KEY, has_analysis_json INTEGER, has_daily_inspection_html INTEGER,
          has_registration_xlsx INTEGER, rebuilt_at TEXT,
          basic_eligible INTEGER, basic_attempted INTEGER, basic_succeeded INTEGER, basic_failed INTEGER,
          standard_eligible INTEGER, standard_attempted INTEGER, standard_succeeded INTEGER,
          standard_failed INTEGER)
        """
    )
    conn.execute(
        "INSERT INTO day_index VALUES (?, 1, 1, 1, ?, 5, 5, ?, ?, 5, 5, 5, 0)",
        (_DAY, _stamp(_REGISTERED), 5 - basic_failed, basic_failed),
    )
    conn.commit()
    conn.close()


def _complete_basic(root: Path, *, failed: int = 0) -> None:
    _summary(root, "basic", done=_BASIC_DONE, failed=failed)
    _run(root, "basic", _BASIC_DONE - timedelta(minutes=4), _BASIC_DONE, 1 if failed else 0)


def _complete_standard(root: Path) -> None:
    _summary(root, "standard", done=_STANDARD_DONE)
    _run(root, "standard", _STANDARD_DONE - timedelta(minutes=3), _STANDARD_DONE)


def _complete_day(root: Path, *, basic_failed: int = 0) -> None:
    _complete_basic(root, failed=basic_failed)
    _complete_standard(root)
    _report(root)
    _run(root, "report", _REPORT_AT, _REPORT_AT)
    _registration(root, basic_failed=basic_failed)
    _run(root, "registration", _REGISTERED, _REGISTERED)


def _states(payload: dict) -> dict[str, str]:
    return {row["stage"]: row["state"] for row in payload["stages"]}


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            out[str(path.relative_to(root))] = (
                path.stat().st_mtime_ns,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
    return out


class _RootCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "logs").mkdir()
        (self.root / "data").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestStageStates(_RootCase):
    def test_schedule_table_is_shared_with_the_coordinator(self) -> None:
        from aion.recovery import coordinator

        self.assertIs(coordinator.DUE_AT, DUE_AT)
        self.assertEqual(
            {k: v.strftime("%H:%M") for k, v in DUE_AT.items()},
            {"basic": "02:30", "standard": "03:30", "report": "04:00", "registration": "04:15"},
        )

    def test_complete_night_is_four_of_four(self) -> None:
        _complete_day(self.root)
        payload = assemble_pipeline(self.root, now=_MORNING)
        self.assertTrue(payload["available"])
        self.assertEqual(payload["level"], "ok")
        self.assertEqual(payload["complete_count"], 4)
        self.assertEqual(payload["total"], 4)
        self.assertEqual(payload["day"], _DAY)
        self.assertEqual([row["stage"] for row in payload["stages"]], list(STAGES))
        self.assertEqual(set(_states(payload).values()), {"complete"})
        basic = payload["stages"][0]
        self.assertEqual(basic["due"], "02:30")
        self.assertEqual(basic["exit_code"], 0)
        self.assertEqual(basic["started_at"], "2026-12-12T02:30:00")
        self.assertEqual(basic["finished_at"], "2026-12-12T02:34:00")
        self.assertEqual(basic["skip_count"], 0)

    def test_exit_one_with_matching_counts_is_complete(self) -> None:
        # One device failed: the batch is still complete (same rule as the coordinator).
        _complete_day(self.root, basic_failed=1)
        payload = assemble_pipeline(self.root, now=_MORNING)
        self.assertEqual(payload["level"], "ok")
        self.assertEqual(payload["stages"][0]["exit_code"], 1)

    def test_skip_lock_marks_the_stage_skipped_and_blocks_later_stages(self) -> None:
        _complete_basic(self.root)
        _skip(self.root, "standard", _D.replace(hour=3, minute=30))
        # The report wrapper still ran at 04:00 over the basic-only day.
        _run(self.root, "report", _REPORT_AT, _REPORT_AT)
        payload = assemble_pipeline(self.root, now=_MORNING)
        states = _states(payload)
        self.assertEqual(states["basic"], "complete")
        self.assertEqual(states["standard"], "skipped")
        self.assertEqual(states["report"], "blocked")
        self.assertEqual(states["registration"], "blocked")
        self.assertEqual(payload["level"], "alert")
        self.assertEqual(payload["complete_count"], 1)
        standard = payload["stages"][1]
        self.assertEqual(standard["reason"], "pipeline_busy")
        self.assertEqual(standard["skip_count"], 1)
        self.assertEqual(standard["last_skip_at"], "2026-12-12T03:30:00")
        self.assertIsNone(standard["started_at"])

    def test_lock_error_reason_is_kept(self) -> None:
        _skip(self.root, "basic", _D.replace(hour=2, minute=30), "lock_error")
        row = assemble_pipeline(self.root, now=_MORNING)["stages"][0]
        self.assertEqual((row["state"], row["reason"]), ("skipped", "lock_error"))

    def test_skip_followed_by_a_manual_rerun_is_complete(self) -> None:
        _complete_basic(self.root)
        _skip(self.root, "standard", _D.replace(hour=3, minute=30))
        _complete_standard(self.root)
        row = assemble_pipeline(self.root, now=_MORNING)["stages"][1]
        self.assertEqual(row["state"], "complete")
        self.assertEqual(row["skip_count"], 1)

    def test_skip_followed_by_a_failed_rerun_is_failed(self) -> None:
        _skip(self.root, "basic", _D.replace(hour=2, minute=30))
        _run(self.root, "basic", _D.replace(hour=8), _D.replace(hour=8, minute=1), code=2)
        row = assemble_pipeline(self.root, now=_MORNING)["stages"][0]
        self.assertEqual((row["state"], row["reason"]), ("failed", "exit_2"))

    def test_nonzero_exit_is_failed(self) -> None:
        _complete_basic(self.root)
        _complete_standard(self.root)
        _run(self.root, "report", _REPORT_AT, _REPORT_AT, code=2)
        payload = assemble_pipeline(self.root, now=_MORNING)
        report = payload["stages"][2]
        self.assertEqual((report["state"], report["reason"]), ("failed", "exit_2"))
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(_states(payload)["registration"], "blocked")
        self.assertEqual(payload["level"], "alert")

    def test_collection_exit_two_without_summary_is_failed(self) -> None:
        _run(self.root, "basic", _D.replace(hour=2, minute=30), _D.replace(hour=2, minute=30, second=2), code=2)
        row = assemble_pipeline(self.root, now=_MORNING)["stages"][0]
        self.assertEqual(row["state"], "failed")

    def test_open_start_reads_running_then_ambiguous(self) -> None:
        _run(self.root, "basic", _D.replace(hour=2, minute=30), None)
        early = assemble_pipeline(self.root, now=_D.replace(hour=2, minute=33))
        self.assertEqual(_states(early)["basic"], "running")
        self.assertEqual(_states(early)["standard"], "pending")
        self.assertEqual(early["level"], "pending")
        late = assemble_pipeline(self.root, now=_D.replace(hour=4, minute=0))
        row = late["stages"][0]
        self.assertEqual((row["state"], row["reason"]), ("ambiguous", "start_without_exit"))
        self.assertIsNone(row["finished_at"])
        self.assertEqual(late["level"], "alert")

    def test_before_the_first_start_everything_is_pending(self) -> None:
        payload = assemble_pipeline(self.root, now=_D.replace(hour=1))
        self.assertEqual(set(_states(payload).values()), {"pending"})
        self.assertEqual({row["reason"] for row in payload["stages"]}, {"not_due"})
        self.assertEqual(payload["level"], "pending")
        self.assertEqual(payload["complete_count"], 0)

    def test_start_grace_then_missing(self) -> None:
        starting = assemble_pipeline(self.root, now=_D.replace(hour=2, minute=35))
        self.assertEqual(starting["stages"][0]["reason"], "starting")
        self.assertEqual(starting["level"], "pending")
        payload = assemble_pipeline(self.root, now=_MORNING)
        self.assertEqual((payload["stages"][0]["state"], payload["stages"][0]["reason"]), ("missing", "not_run"))
        self.assertEqual(payload["level"], "alert")

    def test_report_waits_for_its_time_even_while_standard_is_due(self) -> None:
        _complete_basic(self.root)
        payload = assemble_pipeline(self.root, now=_D.replace(hour=3, minute=31))
        states = _states(payload)
        self.assertEqual(states["standard"], "pending")
        self.assertEqual(states["report"], "pending")
        self.assertEqual(states["registration"], "pending")

    def test_zero_exit_with_stale_report_is_ambiguous(self) -> None:
        _complete_basic(self.root)
        _complete_standard(self.root)
        # The wrapper says exit=0 but no current report is on disk.
        _run(self.root, "report", _REPORT_AT, _REPORT_AT)
        row = assemble_pipeline(self.root, now=_MORNING)["stages"][2]
        self.assertEqual(row["state"], "ambiguous")

    def test_skip_line_in_the_program_root_log_counts(self) -> None:
        # Without AION_DATA_ROOT the wrapper writes skip lines under the program root.
        with tempfile.TemporaryDirectory() as program:
            program_root = Path(program)
            _complete_basic(self.root)
            _skip(self.root, "standard", _D.replace(hour=3, minute=30), base=program_root)
            payload = assemble_pipeline(self.root, now=_MORNING, program_root=program_root)
            self.assertEqual(_states(payload)["standard"], "skipped")
            # Same directory given twice is read once.
            same = assemble_pipeline(self.root, now=_MORNING, program_root=self.root)
            self.assertEqual(same["stages"][1]["skip_count"], 0)

    def test_read_skip_marks_ignores_other_lines(self) -> None:
        path = _log_lines(
            self.root,
            "basic",
            [
                "[2026-12-12 02:30:00] start python=py",
                "device said skip=lock in its output",
                "[2026-12-12 02:31:00] skip=lock reason=pipeline_busy stage=basic",
                "[bad] skip=lock reason=x",
            ],
        )
        marks = read_skip_marks([path, self.root / "nope.log"])
        self.assertEqual(marks.count, 2)
        self.assertEqual(marks.last_at, _D.replace(hour=2, minute=31))
        self.assertEqual(marks.last_reason, "pipeline_busy")


class TestManualRerun(_RootCase):
    """Runbook step 3: a failed collection rerun by hand leaves two closed starts."""

    def _failed_then_rerun(self) -> None:
        first = _D.replace(hour=2, minute=30)
        _run(self.root, "basic", first, first + timedelta(seconds=5), code=2)
        rerun_done = _D.replace(hour=8, minute=4)
        _run(self.root, "basic", _D.replace(hour=8), rerun_done, code=0)
        _summary(self.root, "basic", done=rerun_done)

    def test_rerun_with_a_matching_summary_reads_complete(self) -> None:
        from aion.recovery.state import classify_stage

        self._failed_then_rerun()
        row = assemble_pipeline(self.root, now=_D.replace(hour=9))["stages"][0]
        self.assertEqual((row["state"], row["exit_code"]), ("complete", 0))
        # The coordinator's strict default is unchanged: two starts stay ambiguous.
        strict = classify_stage(self.root, _DAY, "basic")
        self.assertEqual((strict.kind, strict.reason), ("ambiguous", "duplicate_start"))

    def test_rerun_whose_summary_is_older_than_the_last_start_is_not_complete(self) -> None:
        self._failed_then_rerun()
        _summary(self.root, "basic", done=_D.replace(hour=7))  # stale: before the 08:00 start
        row = assemble_pipeline(self.root, now=_D.replace(hour=9))["stages"][0]
        self.assertEqual((row["state"], row["reason"]), ("ambiguous", "finished_before_start"))

    def test_open_second_start_is_not_trimmed(self) -> None:
        first = _D.replace(hour=2, minute=30)
        _run(self.root, "basic", first, first + timedelta(seconds=5), code=2)
        _run(self.root, "basic", _D.replace(hour=8), None)
        row = assemble_pipeline(self.root, now=_D.replace(hour=8, minute=2))["stages"][0]
        self.assertEqual(row["state"], "running")


class TestAiomGrant(unittest.TestCase):
    def test_aionweb_gets_read_only_on_logs(self) -> None:
        ps1 = (_ROOT / "deploy" / "aiom" / "setup_aion_web.ps1").read_text(encoding="utf-8")
        lines = [line for line in ps1.splitlines() if "\\logs" in line and "icacls" in line and "$repo" in line]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn('"${u}:(OI)(CI)RX"', lines[0])
        self.assertNotRegex(lines[0], r"\((?:OI\)\(CI\))?(?:M|F|W)\)")


class TestUnavailable(unittest.TestCase):
    def test_demo_root_is_unavailable_not_invented(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs").mkdir()
            (root / "data").mkdir()
            _complete_day(root)
            (root / DEMO_MANIFEST).write_text("{}", encoding="utf-8")
            payload = assemble_pipeline(root, now=_MORNING)
            self.assertFalse(payload["available"])
            self.assertEqual(payload["reason"], "demo_root")
            self.assertEqual(payload["level"], "unavailable")
            self.assertEqual(payload["stages"], [])
            self.assertIsNone(payload["complete_count"])

    def test_root_without_logs_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            payload = assemble_pipeline(Path(tmp), now=_MORNING)
            self.assertEqual((payload["available"], payload["reason"]), (False, "no_logs"))


class TestApi(_RootCase):
    def _get(self, now: datetime, program_root: Path | None = None) -> dict:
        resp = dispatch(self.root, "GET", "/api/pipeline?date=2020-01-01", now=now, program_root=program_root)
        self.assertEqual(resp.status, 200)
        return json.loads(resp.body.decode("utf-8"))

    def test_endpoint_reports_the_local_day_of_now(self) -> None:
        _complete_day(self.root)
        payload = self._get(_MORNING)
        # The date query is ignored: the strip is always tonight's run.
        self.assertEqual(payload["day"], _DAY)
        self.assertEqual(payload["complete_count"], 4)

    def test_post_is_refused(self) -> None:
        resp = dispatch(self.root, "POST", "/api/pipeline", now=_MORNING)
        self.assertEqual(resp.status, 405)

    def test_endpoint_writes_nothing(self) -> None:
        _complete_day(self.root)
        _skip(self.root, "standard", _D.replace(hour=3, minute=30))
        with tempfile.TemporaryDirectory() as program:
            program_root = Path(program)
            before_root = _snapshot(self.root)
            before_program = _snapshot(program_root)
            for moment in (_D.replace(hour=1), _D.replace(hour=2, minute=33), _MORNING):
                self._get(moment, program_root)
            self.assertEqual(_snapshot(self.root), before_root)
            self.assertEqual(_snapshot(program_root), before_program)
            # No lock file, no sqlite sidecar, no temp/ under either root.
            self.assertFalse((program_root / "temp").exists())
            self.assertFalse((self.root / "temp").exists())
            self.assertFalse((self.root / "data" / "cockpit.sqlite-wal").exists())

    def test_pipeline_module_never_imports_the_lock_or_runner(self) -> None:
        source = (_SRC / "aion" / "cockpit" / "pipeline.py").read_text(encoding="utf-8")
        imported: set[str] = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
            elif isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
        self.assertIn("aion.recovery.state", imported)
        for forbidden in ("aion.recovery.lock", "aion.recovery.run", "aion.recovery.coordinator", "subprocess"):
            self.assertNotIn(forbidden, imported)

    @unittest.skipUnless(sys.platform == "win32", "Windows-only: kernel32 lock")
    def test_held_pipeline_lock_does_not_change_the_answer(self) -> None:
        from aion.recovery.lock import ExclusiveFileLock, pipeline_lock_path

        _complete_day(self.root)
        with tempfile.TemporaryDirectory() as program:
            program_root = Path(program)
            lock_path = pipeline_lock_path(program_root)
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            holder = ExclusiveFileLock(lock_path).try_acquire()
            self.assertIsNotNone(holder)
            try:
                payload = self._get(_MORNING, program_root)
            finally:
                assert holder is not None
                holder.release()
            self.assertEqual(payload["level"], "ok")


if __name__ == "__main__":
    unittest.main()
