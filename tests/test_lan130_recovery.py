"""LAN-130 pipeline locks and stage completion checks (``aion.recovery.lock`` / ``state``).

The recovery coordinator itself was dropped in LAN-202; what stays is used by the
nightly wrappers, the cockpit pipeline strip and the daytime assist task.

The wrapper lock test copies the real scripts into a temp repo. It does not
execute ``scripts/run_*.ps1`` from this source tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.recovery.lock import (  # noqa: E402
    ExclusiveFileLock,
    LockReentryError,
    pipeline_lock_path,
)
from aion.recovery.state import classify_stage, parse_wrapper_log, stage_log_path  # noqa: E402

_DAY = "2026-10-16"
_PAST = "2026-10-15"
_PY = Path(sys.executable)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _devices(count: int, failed: int, skipped: int = 0) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for index in range(1, count + 1):
        status = "fail" if index <= failed else "ok"
        rows.append(
            {
                "device_id": f"dev-{index:02d}",
                "hostname": f"host-{index}",
                "vendor": "huawei",
                "management_ip": "192.0.2.10",
                "status": status,
                "message": "",
            }
        )
    for offset in range(1, skipped + 1):
        index = count + offset
        rows.append(
            {
                "device_id": f"dev-{index:02d}",
                "hostname": f"host-{index}",
                "vendor": "huawei",
                "management_ip": "192.0.2.10",
                "status": "skipped",
                "message": "skipped in profile",
            }
        )
    return rows


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _touch(path: Path, moment: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("x", encoding="utf-8")
    epoch = moment.timestamp()
    os.utime(path, (epoch, epoch))


def _summary(
    root: Path,
    profile: str,
    *,
    moment: datetime,
    eligible: int = 22,
    failed: int = 0,
    skipped: int = 0,
    day: str = _DAY,
) -> None:
    succeeded = eligible - failed
    started = moment - timedelta(minutes=9)
    payload = {
        "profile": profile,
        "mode": "all",
        "collection_date": day,
        "started_at": _stamp(started),
        "finished_at": _stamp(moment),
        "fail_fast": False,
        "eligible_count": eligible,
        "attempted_count": eligible,
        "succeeded_count": succeeded,
        "failed_count": failed,
        "skipped_count": skipped,
        "not_attempted_count": 0,
        "success": failed == 0,
        "devices": _devices(eligible, failed, skipped),
    }
    _write_json(root / "data" / day / f"summary_{profile}.json", payload)


def _log(
    root: Path,
    stage: str,
    *,
    start: datetime,
    end: datetime,
    code: int,
    day: str = _DAY,
    extra_start: datetime | None = None,
    open_start: bool = False,
) -> None:
    lines = [f"[{_stamp(start)}] start python=py cwd=repo profile={stage}"]
    if not open_start:
        lines.append(f"[{_stamp(end)}] exit={code}")
    if extra_start is not None:
        lines.append(f"[{_stamp(extra_start)}] start python=py cwd=repo again")
        lines.append(f"[{_stamp(extra_start)}] exit={code}")
    path = stage_log_path(root, stage, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _report_files(root: Path, generated: datetime, basic_done: datetime, standard_done: datetime) -> None:
    payload = {
        "date": _DAY,
        "generated_at": _stamp(generated),
        "inspected": [],
        "risks": [],
        "profiles": {
            "basic": {
                "present": True,
                "incomplete": False,
                "finished_at": _stamp(basic_done),
            },
            "standard": {
                "present": True,
                "incomplete": False,
                "finished_at": _stamp(standard_done),
            },
        },
    }
    analysis = root / "reports" / _DAY / "analysis.json"
    html = root / "reports" / _DAY / "daily_inspection.html"
    _write_json(analysis, payload)
    html.write_text("<html></html>", encoding="utf-8")
    _touch(analysis, generated)
    _touch(html, generated)


def _index(
    root: Path,
    *,
    rebuilt: datetime,
    basic_failed: int = 0,
    has_analysis: int = 1,
    day: str = _DAY,
) -> None:
    path = root / "data" / "cockpit.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE day_index (
          day TEXT PRIMARY KEY,
          has_analysis_json INTEGER,
          has_daily_inspection_html INTEGER,
          has_registration_xlsx INTEGER,
          rebuilt_at TEXT,
          basic_eligible INTEGER,
          basic_attempted INTEGER,
          basic_succeeded INTEGER,
          basic_failed INTEGER,
          standard_eligible INTEGER,
          standard_attempted INTEGER,
          standard_succeeded INTEGER,
          standard_failed INTEGER
        )
        """
    )
    conn.execute(
        """
        INSERT INTO day_index VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            day,
            has_analysis,
            1,
            1,
            _stamp(rebuilt),
            22,
            22,
            22 - basic_failed,
            basic_failed,
            22,
            22,
            22,
            0,
        ),
    )
    conn.commit()
    conn.close()


def _xlsx(root: Path, moment: datetime) -> None:
    path = root / "reports" / _DAY / "registration.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"PK-synthetic")
    _touch(path, moment)


# The pipeline lock is a Windows kernel32 share-mode lock (aion.recovery.lock) and the wrappers are
# PowerShell 5.1: these suites only run on Windows (CI is windows-latest). On a macOS / Linux dev
# machine they skip instead of failing, so a plain `pytest tests` is green there too.
_WINDOWS_ONLY = unittest.skipUnless(sys.platform == "win32", "Windows-only: kernel32 lock / PowerShell wrappers")


@_WINDOWS_ONLY
class TestLocks(unittest.TestCase):
    def test_second_open_fails_and_same_object_does_not_wait(self) -> None:
        root = Path(tempfile.mkdtemp())
        path = pipeline_lock_path(root)
        first = ExclusiveFileLock(path)
        second = ExclusiveFileLock(path)
        token = first.try_acquire()
        self.assertIsNotNone(token)
        assert token is not None
        started = datetime.now()
        self.assertIsNone(second.try_acquire())
        self.assertLess((datetime.now() - started).total_seconds(), 2)
        with self.assertRaises(LockReentryError):
            first.try_acquire()
        note = path.with_name(path.name + ".note.json")
        note.write_text(json.dumps({"pid": 4}), encoding="utf-8")
        self.assertIsNone(second.try_acquire())
        token.release()
        note.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
        again = second.try_acquire()
        self.assertIsNotNone(again)
        assert again is not None
        again.release()

    def test_child_keeps_lock_after_parent_releases(self) -> None:
        root = Path(tempfile.mkdtemp())
        path = pipeline_lock_path(root)
        ready = root / "ready"
        stop = root / "stop"
        child = root / "child.py"
        child.write_text(
            "import pathlib,sys,time\n"
            "pathlib.Path(sys.argv[1]).write_text('ready')\n"
            "stop=pathlib.Path(sys.argv[2])\n"
            "for _ in range(200):\n"
            "    if stop.exists():\n"
            "        break\n"
            "    time.sleep(0.05)\n",
            encoding="utf-8",
        )
        holder = ExclusiveFileLock(path)
        token = holder.try_acquire()
        self.assertIsNotNone(token)
        assert token is not None
        proc = subprocess.Popen(
            [sys.executable, str(child), str(ready), str(stop)],
            close_fds=False,
        )
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not ready.exists():
                time.sleep(0.05)
            self.assertTrue(ready.exists())
            token.release()
            self.assertIsNone(ExclusiveFileLock(path).try_acquire())
            stop.write_text("x", encoding="utf-8")
            proc.wait(timeout=5)
            released = ExclusiveFileLock(path).try_acquire()
            self.assertIsNotNone(released)
            assert released is not None
            released.release()
        finally:
            stop.write_text("x", encoding="utf-8")
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


class TestStateMachine(unittest.TestCase):
    def test_exit_1_full_batch_is_complete(self) -> None:
        root = Path(tempfile.mkdtemp())
        done = datetime(2026, 10, 16, 2, 39, 0)
        _summary(root, "basic", moment=done, failed=1)
        _log(root, "basic", start=done - timedelta(minutes=9), end=done, code=1)
        decision = classify_stage(root, _DAY, "basic")
        self.assertEqual(decision.kind, "complete")
        self.assertEqual(decision.reason, "batch_complete")

    def test_ambiguous_collection_shapes(self) -> None:
        done = datetime(2026, 10, 16, 2, 39, 0)
        extra = datetime(2026, 10, 16, 2, 50, 0)
        cases: tuple[tuple[str, bool, datetime | None, str], ...] = (
            ("open", True, None, "start_without_exit"),
            ("twice", False, extra, "duplicate_start"),
        )
        for name, open_start, extra_start, reason in cases:
            with self.subTest(name=name):
                root = Path(tempfile.mkdtemp())
                _summary(root, "basic", moment=done, failed=1)
                _log(
                    root,
                    "basic",
                    start=done - timedelta(minutes=9),
                    end=done,
                    code=1,
                    open_start=open_start,
                    extra_start=extra_start,
                )
                decision = classify_stage(root, _DAY, "basic")
                self.assertEqual(decision.kind, "ambiguous")
                self.assertEqual(decision.reason, reason)

    def test_meta_without_summary_is_ambiguous(self) -> None:
        root = Path(tempfile.mkdtemp())
        meta = root / "data" / _DAY / "dev-01" / "meta_standard.json"
        _write_json(meta, {"profile": "standard", "success": True})
        decision = classify_stage(root, _DAY, "standard")
        self.assertEqual((decision.kind, decision.reason), ("ambiguous", "meta_without_summary"))

    def test_partial_summary_is_ambiguous(self) -> None:
        root = Path(tempfile.mkdtemp())
        _summary(root, "basic", moment=datetime(2026, 10, 16, 2, 39, 0))
        path = root / "data" / _DAY / "summary_basic.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["attempted_count"] = 21
        payload["not_attempted_count"] = 1
        path.write_text(json.dumps(payload), encoding="utf-8")
        decision = classify_stage(root, _DAY, "basic")
        self.assertEqual(decision.kind, "ambiguous")

    def test_exit_disagrees_with_summary(self) -> None:
        root = Path(tempfile.mkdtemp())
        done = datetime(2026, 10, 16, 2, 39, 0)
        _summary(root, "basic", moment=done, failed=1)
        _log(root, "basic", start=done - timedelta(minutes=9), end=done, code=0)
        decision = classify_stage(root, _DAY, "basic")
        self.assertEqual(decision.reason, "exit_summary_conflict")

    def test_batch_with_skipped_devices_is_complete(self) -> None:
        basic_done = datetime(2026, 10, 16, 2, 39, 0)
        standard_done = datetime(2026, 10, 16, 3, 33, 0)
        report_at = datetime(2026, 10, 16, 4, 0, 3)

        cases: tuple[tuple[str, int, int, int, int], ...] = (
            ("ok_and_skipped", 1, 0, 1, 0),
            ("ok_fail_and_skipped", 2, 1, 2, 1),
        )
        for name, eligible, failed, skipped, code in cases:
            with self.subTest(name=name):
                root = Path(tempfile.mkdtemp())
                _summary(
                    root,
                    "basic",
                    moment=basic_done,
                    eligible=eligible,
                    failed=failed,
                    skipped=skipped,
                )
                _log(
                    root,
                    "basic",
                    start=basic_done - timedelta(minutes=9),
                    end=basic_done,
                    code=code,
                )
                _summary(
                    root,
                    "standard",
                    moment=standard_done,
                    eligible=eligible,
                    failed=0,
                    skipped=skipped,
                )
                _log(
                    root,
                    "standard",
                    start=standard_done - timedelta(minutes=3),
                    end=standard_done,
                    code=0,
                )
                _report_files(root, report_at, basic_done, standard_done)
                _log(root, "report", start=report_at, end=report_at, code=0)

                basic_decision = classify_stage(root, _DAY, "basic")
                standard_decision = classify_stage(root, _DAY, "standard")
                report_decision = classify_stage(root, _DAY, "report")
                self.assertEqual((basic_decision.kind, basic_decision.reason), ("complete", "batch_complete"))
                self.assertEqual((standard_decision.kind, standard_decision.reason), ("complete", "batch_complete"))
                self.assertEqual((report_decision.kind, report_decision.reason), ("complete", "report_current"))

    def test_all_skipped_batch_is_complete(self) -> None:
        root = Path(tempfile.mkdtemp())
        done = datetime(2026, 10, 16, 2, 39, 0)
        _summary(root, "standard", moment=done, eligible=0, failed=0, skipped=3)
        _log(root, "standard", start=done - timedelta(minutes=1), end=done, code=0)
        decision = classify_stage(root, _DAY, "standard")
        self.assertEqual((decision.kind, decision.reason), ("complete", "batch_complete"))

    def test_negative_summary_counts_are_ambiguous(self) -> None:
        done = datetime(2026, 10, 16, 2, 39, 0)
        for field in (
            "eligible_count",
            "attempted_count",
            "succeeded_count",
            "failed_count",
            "skipped_count",
            "not_attempted_count",
        ):
            with self.subTest(field=field):
                root = Path(tempfile.mkdtemp())
                _summary(root, "basic", moment=done, eligible=2, failed=0, skipped=1)
                path = root / "data" / _DAY / "summary_basic.json"
                payload = json.loads(path.read_text(encoding="utf-8"))
                payload[field] = -1
                path.write_text(json.dumps(payload), encoding="utf-8")
                decision = classify_stage(root, _DAY, "basic")
                self.assertEqual((decision.kind, decision.reason), ("ambiguous", "summary_counts"))

    def test_mismatched_skipped_device_rows_are_ambiguous(self) -> None:
        done = datetime(2026, 10, 16, 2, 39, 0)

        # Case 1: skipped_count=1 but skipped row omitted from devices list
        with self.subTest(case="missing_skipped_row"):
            root = Path(tempfile.mkdtemp())
            _summary(root, "basic", moment=done, eligible=1, failed=0, skipped=1)
            path = root / "data" / _DAY / "summary_basic.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["devices"] = [row for row in payload["devices"] if row["status"] != "skipped"]
            path.write_text(json.dumps(payload), encoding="utf-8")
            decision = classify_stage(root, _DAY, "basic")
            self.assertEqual((decision.kind, decision.reason), ("ambiguous", "summary_devices"))

        # Case 2: len(devices) matches attempted + skipped, but skipped row marked ok
        with self.subTest(case="wrong_status_for_skipped_row"):
            root = Path(tempfile.mkdtemp())
            _summary(root, "basic", moment=done, eligible=1, failed=0, skipped=1)
            path = root / "data" / _DAY / "summary_basic.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            for row in payload["devices"]:
                if row["status"] == "skipped":
                    row["status"] = "ok"
            path.write_text(json.dumps(payload), encoding="utf-8")
            decision = classify_stage(root, _DAY, "basic")
            self.assertEqual((decision.kind, decision.reason), ("ambiguous", "summary_devices"))

        # Case 3: skipped_count=0 but an extra skipped row is present
        with self.subTest(case="extra_skipped_row"):
            root = Path(tempfile.mkdtemp())
            _summary(root, "basic", moment=done, eligible=1, failed=0, skipped=0)
            path = root / "data" / _DAY / "summary_basic.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["devices"].append(
                {
                    "device_id": "dev-99",
                    "hostname": "host-99",
                    "vendor": "huawei",
                    "management_ip": "192.0.2.10",
                    "status": "skipped",
                    "message": "unexpected",
                }
            )
            path.write_text(json.dumps(payload), encoding="utf-8")
            decision = classify_stage(root, _DAY, "basic")
            self.assertEqual((decision.kind, decision.reason), ("ambiguous", "summary_devices"))


@_WINDOWS_ONLY
class TestUnreadableLogs(unittest.TestCase):
    """P1: a stage log that exists but cannot be read is never an empty log."""

    def _complete_day(self, root: Path) -> None:
        basic_done = datetime(2026, 10, 16, 2, 39, 0)
        standard_done = datetime(2026, 10, 16, 3, 33, 0)
        report_at = datetime(2026, 10, 16, 4, 0, 3)
        registered = datetime(2026, 10, 16, 4, 15, 2)
        _summary(root, "basic", moment=basic_done, failed=1)
        _log(root, "basic", start=basic_done - timedelta(minutes=9), end=basic_done, code=1)
        _summary(root, "standard", moment=standard_done)
        _log(root, "standard", start=standard_done - timedelta(minutes=3), end=standard_done, code=0)
        _report_files(root, report_at, basic_done, standard_done)
        _log(root, "report", start=report_at, end=report_at, code=0)
        _xlsx(root, registered)
        _index(root, rebuilt=registered, basic_failed=1)
        _log(root, "registration", start=registered, end=registered, code=0)

    def test_parse_wrapper_log_reports_read_errors(self) -> None:
        root = Path(tempfile.mkdtemp())
        path = stage_log_path(root, "basic", _DAY)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[2026-10-16 02:30:00] start python=py cwd=repo\n", encoding="utf-8")
        holder = ExclusiveFileLock(path).try_acquire()
        self.assertIsNotNone(holder)
        parse = parse_wrapper_log(path)
        self.assertFalse(parse.missing)
        self.assertTrue(parse.error)
        self.assertEqual(parse.starts, ())
        self.assertEqual(parse.exits, ())
        assert holder is not None
        holder.release()
        clean = parse_wrapper_log(path)
        self.assertFalse(clean.error)
        self.assertEqual(len(clean.starts), 1)
        # Broken encoding is a read error too, not an empty log.
        path.write_bytes(b"\xff\xfe not utf-8\n")
        broken = parse_wrapper_log(path)
        self.assertTrue(broken.error)
        self.assertFalse(broken.missing)

    def test_unreadable_collection_log_is_ambiguous_despite_a_valid_summary(self) -> None:
        root = Path(tempfile.mkdtemp())
        done = datetime(2026, 10, 16, 2, 39, 0)
        _summary(root, "basic", moment=done, failed=1)
        _log(root, "basic", start=done - timedelta(minutes=9), end=done, code=1)
        holder = ExclusiveFileLock(stage_log_path(root, "basic", _DAY)).try_acquire()
        self.assertIsNotNone(holder)
        decision = classify_stage(root, _DAY, "basic")
        assert holder is not None
        holder.release()
        self.assertEqual((decision.kind, decision.reason), ("ambiguous", "log_unreadable"))
        # Readable again, the same artifacts classify as complete.
        self.assertEqual(classify_stage(root, _DAY, "basic").kind, "complete")

    def test_unreadable_report_log_is_ambiguous(self) -> None:
        root = Path(tempfile.mkdtemp())
        self._complete_day(root)
        holder = ExclusiveFileLock(stage_log_path(root, "report", _DAY)).try_acquire()
        self.assertIsNotNone(holder)
        decision = classify_stage(root, _DAY, "report")
        assert holder is not None
        holder.release()
        self.assertEqual((decision.kind, decision.reason), ("ambiguous", "log_unreadable"))
        self.assertEqual(classify_stage(root, _DAY, "report").kind, "complete")

    def test_unreadable_registration_log_is_ambiguous(self) -> None:
        root = Path(tempfile.mkdtemp())
        self._complete_day(root)
        holder = ExclusiveFileLock(stage_log_path(root, "registration", _DAY)).try_acquire()
        self.assertIsNotNone(holder)
        decision = classify_stage(root, _DAY, "registration")
        assert holder is not None
        holder.release()
        self.assertEqual((decision.kind, decision.reason), ("ambiguous", "log_unreadable"))
        self.assertEqual(classify_stage(root, _DAY, "registration").kind, "complete")


def _within(path: Path, root: Path) -> bool:
    resolved = path.resolve()
    base = root.resolve()
    return resolved == base or base in resolved.parents


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_wrapper_fingerprints(day: str) -> dict[str, str | None]:
    """Hashes of the source-tree files a wrapper lock skip would touch."""
    recovery = _ROOT / "temp" / "recovery"
    logs = _ROOT / "logs"
    paths = (
        recovery / "pipeline-skips.log",
        recovery / "pipeline.lock",
        logs / f"basic-all-{day}.log",
        logs / f"standard-all-{day}.log",
        logs / f"report-daily-{day}.log",
        logs / f"registration-{day}.log",
    )
    return {str(path): _sha256_file(path) for path in paths}


@_WINDOWS_ONLY
class TestWrappers(unittest.TestCase):
    def test_wrappers_lock_before_start_and_do_not_pass_date(self) -> None:
        scripts = _ROOT / "scripts"
        expected = {
            "run_basic_all.ps1": "basic-all",
            "run_standard_all.ps1": "standard-all",
            "run_report_daily.ps1": "report-daily",
            "run_registration_daily.ps1": "registration",
        }
        lock_expr = 'Join-Path $RepoRoot "temp\\recovery\\pipeline.lock"'
        for name, prefix in expected.items():
            text = (scripts / name).read_text(encoding="utf-8")
            # LAN-186: basic still tries once; the later stages wait a bounded time.
            lock_call = "Enter-AionExclusiveLock" if name == "run_basic_all.ps1" else "Wait-AionPipelineLock"
            self.assertLess(text.index(lock_call), text.index("start python="), name)
            self.assertLess(text.index("exit 3"), text.index("start python="), name)
            self.assertIn(lock_expr, text, name)
            self.assertIn("skip=lock", (scripts / "_pipeline_lock.ps1").read_text(encoding="utf-8"))
            self.assertNotIn("--date", text, name)
            self.assertNotIn("--all-days", text, name)
            self.assertIn(prefix, text, name)
            self.assertIn("Get-AionDataRoot", text, name)
        registration = (scripts / "run_registration_daily.ps1").read_text(encoding="utf-8")
        self.assertLess(
            registration.index("generate_registration.py"),
            registration.index("rebuild_cockpit_index.py"),
        )
        self.assertIn("$RegCode -eq 2", registration)
        self.assertNotIn("collect.py", registration)

    def test_held_pipeline_lock_skips_wrapper_before_python_stage(self) -> None:
        # $PSScriptRoot's parent is the repo root. Copy the real wrapper into a
        # temp repo so the lock, skip log, and stage log cannot land in this tree.
        root = Path(tempfile.mkdtemp(prefix="lan131-wrapper-"))
        self.assertFalse(_within(root, _ROOT), root)
        scripts = root / "scripts"
        scripts.mkdir()
        source_scripts = _ROOT / "scripts"
        for name in ("run_basic_all.ps1", "_pipeline_lock.ps1"):
            shutil.copyfile(source_scripts / name, scripts / name)
        wrapper = scripts / "run_basic_all.ps1"
        prod_wrapper = source_scripts / "run_basic_all.ps1"
        self.assertEqual(wrapper.read_bytes(), prod_wrapper.read_bytes())
        self.assertTrue(_within(wrapper, root))
        self.assertFalse(_within(wrapper, _ROOT))
        self.assertNotEqual(wrapper.resolve(), prod_wrapper.resolve())
        # Reached only after the lock and the start line. Must stay uncalled.
        invoked = root / "collector-stage-invoked"
        (scripts / "collect.py").write_text(
            "import pathlib, sys\n"
            f"pathlib.Path({str(invoked)!r}).write_text('called', encoding='utf-8')\n"
            "raise SystemExit(0)\n",
            encoding="utf-8",
        )
        day = datetime.now().strftime("%Y-%m-%d")
        before = _source_wrapper_fingerprints(day)
        held = pipeline_lock_path(root)
        self.assertTrue(_within(held, root))
        self.assertFalse(_within(held, _ROOT))
        lock = ExclusiveFileLock(held)
        token = lock.try_acquire()
        self.assertIsNotNone(token)
        env = os.environ.copy()
        env.pop("AION_DATA_ROOT", None)
        command = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(wrapper),
        ]
        self.assertNotIn(str(source_scripts), "\n".join(command))
        try:
            proc = subprocess.run(
                command,
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=60,
                check=False,
            )
        finally:
            assert token is not None
            token.release()
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("pipeline_busy", proc.stdout)
        self.assertIn("skip=lock reason=pipeline_busy stage=basic", proc.stdout)
        self.assertNotIn("] start ", proc.stdout)
        skip_log = root / "temp" / "recovery" / "pipeline-skips.log"
        stage_log = root / "logs" / f"basic-all-{day}.log"
        prod_skip = _ROOT / "temp" / "recovery" / "pipeline-skips.log"
        prod_stage = _ROOT / "logs" / f"basic-all-{day}.log"
        self.assertNotEqual(skip_log.resolve(), prod_skip.resolve())
        self.assertNotEqual(stage_log.resolve(), prod_stage.resolve())
        for path in (skip_log, stage_log, held):
            self.assertTrue(path.is_file(), path)
            self.assertTrue(_within(path, root), path)
            self.assertFalse(_within(path, _ROOT), path)
        skip_text = skip_log.read_text(encoding="utf-8-sig")
        stage_text = stage_log.read_text(encoding="utf-8-sig")
        self.assertIn("skip=lock reason=pipeline_busy stage=basic", skip_text)
        self.assertIn("skip=lock reason=pipeline_busy stage=basic", stage_text)
        self.assertNotIn("] start ", stage_text)
        self.assertFalse(invoked.exists())
        self.assertFalse((root / "scripts" / "_data_root.ps1").exists())
        self.assertEqual(_source_wrapper_fingerprints(day), before)
