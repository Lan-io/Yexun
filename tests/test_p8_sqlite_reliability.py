"""Phase 8 M8.0 (LAN-275): SQLite v3 index reliability, recovery, WAL, cleanup, and auth concurrency."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion import cleanup  # noqa: E402
from aion.analysis.load_day import load_day  # noqa: E402
from aion.auth import passwords  # noqa: E402
from aion.auth.store import SCHEMA_VERSION as AUTH_SCHEMA_VERSION, Store  # noqa: E402
from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.cli import main as rebuild_main  # noqa: E402
from aion.cockpit.index import (  # noqa: E402
    SCHEMA_VERSION,
    IndexSettleError,
    _atomic_replace_db,
    _settle_journal_for_readers,
    prune_index_days,
    rebuild_day,
    rebuild_index,
)
from aion.cockpit.queries import (  # noqa: E402
    device_known_in_index,
    load_device_index_range,
    load_port_transitions_range,
    load_risk_facts_range,
    open_index_readonly,
)
from aion.paths import cockpit_index_file  # noqa: E402
from aion.recovery.state import (  # noqa: E402
    _read_day_index,
    classify_stage,
    clear_day_index_cache,
    stage_log_path,
)

_EXPECTED_DAY_COLS = (
    "day",
    "data_present",
    "reports_present",
    "basic_eligible",
    "basic_attempted",
    "basic_succeeded",
    "basic_failed",
    "standard_eligible",
    "standard_attempted",
    "standard_succeeded",
    "standard_failed",
    "has_analysis_json",
    "has_daily_inspection_html",
    "has_registration_xlsx",
    "rebuilt_at",
    "inspected_count",
    "high_risk_count",
    "info_risk_count",
    "risk_total",
    "healthy_devices",
    "healthy_rate",
    "analysis_risk_level",
)
_EXPECTED_DEVICE_COLS = (
    "day",
    "device_id",
    "basic_status",
    "standard_status",
    "risk_level",
    "inspected",
    "risks",
    "parse_warnings",
    "parse_warning_count",
)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _touch_mtime(path: Path, epoch: float) -> None:
    os.utime(path, (epoch, epoch))


def _write_inventory(root: Path, device_ids: tuple[str, ...] = ("dev-01", "dev-02")) -> None:
    rows = [
        {
            "id": dev_id,
            "hostname": f"SITE-{idx:02d}",
            "management_ip": f"192.0.2.{idx}",
            "vendor": "Huawei",
            "role": "access",
            "site": "SITE-A",
            "enabled": True,
        }
        for idx, dev_id in enumerate(device_ids, start=1)
    ]
    _write_json(root / "docs" / "device-inventory.json", rows)


def _summary_payload(
    profile: str,
    day_str: str,
    *,
    eligible: int = 2,
    attempted: int = 2,
    failed: int = 0,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> dict[str, Any]:
    succeeded = attempted - failed
    not_attempted = eligible - attempted
    devices = [
        {"device_id": f"dev-{i:02d}", "status": "fail" if i <= failed else "ok"}
        for i in range(1, attempted + 1)
    ]
    return {
        "profile": profile,
        "mode": "all",
        "collection_date": day_str,
        "started_at": started_at or f"{day_str} 02:30:00",
        "finished_at": finished_at or f"{day_str} 02:35:00",
        "fail_fast": False,
        "eligible_count": eligible,
        "attempted_count": attempted,
        "succeeded_count": succeeded,
        "failed_count": failed,
        "skipped_count": 0,
        "not_attempted_count": not_attempted,
        "success": failed == 0 and not_attempted == 0,
        "devices": devices,
    }


def _make_day(
    root: Path,
    day_str: str,
    *,
    failed: int = 0,
    severity: str = "P2",
    with_reports: bool = True,
    with_xlsx: bool = True,
    report_at: datetime | None = None,
) -> None:
    if not (root / "docs" / "device-inventory.json").is_file():
        _write_inventory(root)
    basic_done = f"{day_str} 02:35:00"
    std_done = f"{day_str} 03:35:00"
    gen_at = report_at or datetime.strptime(f"{day_str} 04:00:05", "%Y-%m-%d %H:%M:%S")
    _write_json(
        root / "data" / day_str / "summary_basic.json",
        _summary_payload("basic", day_str, failed=failed, started_at=f"{day_str} 02:30:00", finished_at=basic_done),
    )
    _write_json(
        root / "data" / day_str / "summary_standard.json",
        _summary_payload("standard", day_str, failed=0, started_at=f"{day_str} 03:30:00", finished_at=std_done),
    )
    if with_reports:
        analysis_path = root / "reports" / day_str / "analysis.json"
        html_path = root / "reports" / day_str / "daily_inspection.html"
        _write_json(
            analysis_path,
            {
                "date": day_str,
                "generated_at": _stamp(gen_at),
                "risk_level": "WARNING" if severity in ("P1", "P2") else "LOW",
                "inspected": [
                    {"device_id": "dev-01", "basic_status": "ok", "standard_status": "ok", "worst_severity": severity},
                    {"device_id": "dev-02", "basic_status": "fail" if failed else "ok", "standard_status": "ok"},
                ],
                "risks": [
                    {"device_id": "dev-01", "severity": severity, "code": "cpu_high", "problem": "CPU high"},
                ],
                "profiles": {
                    "basic": {"present": True, "incomplete": False, "finished_at": basic_done},
                    "standard": {"present": True, "incomplete": False, "finished_at": std_done},
                },
            },
        )
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text("<html></html>\n", encoding="utf-8")
        _touch_mtime(analysis_path, gen_at.timestamp())
        _touch_mtime(html_path, gen_at.timestamp())
        if with_xlsx:
            xlsx_path = root / "reports" / day_str / "registration.xlsx"
            xlsx_path.write_bytes(b"PK-synthetic")
            _touch_mtime(xlsx_path, (gen_at + timedelta(seconds=5)).timestamp())


def _write_log(
    root: Path,
    stage: str,
    day_str: str,
    entries: list[tuple[datetime, datetime | None, int]],
) -> None:
    lines: list[str] = []
    for start, end, code in entries:
        lines.append(f"[{_stamp(start)}] start python=py cwd=repo stage={stage}")
        if end is not None:
            lines.append(f"[{_stamp(end)}] exit={code}")
    path = stage_log_path(root, stage, day_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _db_days(path: Path) -> list[str]:
    conn = sqlite3.connect(str(path))
    try:
        return [str(r[0]) for r in conn.execute("SELECT day FROM day_index ORDER BY day").fetchall()]
    finally:
        conn.close()


def _db_mode_and_integrity(path: Path) -> tuple[str, str]:
    conn = sqlite3.connect(str(path))
    try:
        mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        integrity = str(conn.execute("PRAGMA integrity_check;").fetchone()[0]).lower()
        return mode, integrity
    finally:
        conn.close()


def _sidecars(path: Path) -> list[str]:
    parent = path.parent
    return sorted(
        p.name
        for p in parent.iterdir()
        if p.name.startswith(path.name) and p.name != path.name
    )


def _tmp_files(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if ".tmp" in p.name)


class TestCorruptFullHistoryRecovery(unittest.TestCase):
    """1. Corruption of cockpit.sqlite recovers all surviving days, never just today."""

    def test_single_day_rebuild_after_corruption_recovers_full_history(self) -> None:
        all_days = ("2026-09-10", "2026-09-11", "2026-09-12", "2026-09-15")
        for kind in ("garbage", "truncated_half", "truncated_zero", "missing_tables"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for d in all_days:
                    _make_day(root, d)
                rebuild_index(root, all_days=True)
                path = cockpit_index_file(root)
                original_bytes = path.read_bytes()

                if kind == "garbage":
                    path.write_bytes(b"not a valid sqlite database" * 20)
                elif kind == "truncated_half":
                    path.write_bytes(original_bytes[: len(original_bytes) // 2])
                elif kind == "truncated_zero":
                    path.write_bytes(b"")
                else:
                    path.unlink()
                    conn = sqlite3.connect(str(path))
                    conn.execute("CREATE TABLE other_table (id INTEGER PRIMARY KEY);")
                    conn.commit()
                    conn.close()

                res = rebuild_index(root, day=date(2026, 9, 15))
                self.assertTrue(res.recovered_all_days)
                self.assertEqual(_db_days(path), list(all_days))
                self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))
                self.assertEqual(_sidecars(path), [])
                self.assertEqual(_tmp_files(path.parent), [])

    def test_cli_single_day_rebuild_warns_and_recovers_all_days(self) -> None:
        import contextlib
        import io

        all_days = ("2026-09-10", "2026-09-11", "2026-09-15")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for d in all_days:
                _make_day(root, d)
            path = cockpit_index_file(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"corrupt-header" * 16)

            err_buf = io.StringIO()
            out_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                code = rebuild_main(["--date", "2026-09-15", "--root", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("recovered full history", err_buf.getvalue())
            self.assertEqual(_db_days(path), list(all_days))
            self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))


class TestMidRebuildFailurePreservesOldDb(unittest.TestCase):
    """2. Any failure during rebuild leaves the existing DB byte-for-byte intact."""

    def test_failures_preserve_old_db_and_clean_temp_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for d in ("2026-09-10", "2026-09-11", "2026-09-12"):
                _make_day(root, d)
            rebuild_index(root, all_days=True)
            path = cockpit_index_file(root)
            before_hash = _sha256(path)
            before_days = _db_days(path)

            with patch("aion.cockpit.index.rebuild_day", side_effect=RuntimeError("disk boom")):
                with self.assertRaises(RuntimeError):
                    rebuild_index(root, day=date(2026, 9, 12))
            self.assertEqual(_sha256(path), before_hash)
            self.assertEqual(_db_days(path), before_days)
            self.assertEqual(_tmp_files(path.parent), [])

            with patch(
                "aion.cockpit.index._settle_journal_for_readers",
                side_effect=IndexSettleError("checkpoint busy"),
            ):
                with self.assertRaises(IndexSettleError):
                    rebuild_index(root, day=date(2026, 9, 12))
                code = rebuild_main(["--date", "2026-09-12", "--root", str(root)])
                self.assertEqual(code, 2)
            self.assertEqual(_sha256(path), before_hash)
            self.assertEqual(_tmp_files(path.parent), [])

            with patch(
                "aion.cockpit.index._atomic_replace_db",
                side_effect=PermissionError("locked by reader"),
            ):
                with self.assertRaises(PermissionError):
                    rebuild_index(root, day=date(2026, 9, 12))
                code = rebuild_main(["--date", "2026-09-12", "--root", str(root)])
                self.assertEqual(code, 2)
            self.assertEqual(_sha256(path), before_hash)
            self.assertEqual(_db_days(path), before_days)
            self.assertEqual(_tmp_files(path.parent), [])


class TestConcurrentReaderAndReplace(unittest.TestCase):
    """3. Concurrent read-only readers vs atomic replace (Windows handles + mock)."""

    def test_transient_reader_allows_rebuild_to_succeed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-09-10")
            _make_day(root, "2026-09-11")
            rebuild_index(root, all_days=True)
            path = cockpit_index_file(root)
            ready = threading.Event()
            errors: list[BaseException] = []

            def transient_reader() -> None:
                try:
                    ro = open_index_readonly(path)
                    ready.set()
                    time.sleep(0.15)
                    if ro is not None:
                        _ = ro.execute("SELECT COUNT(*) FROM day_index").fetchone()
                        ro.close()
                except BaseException as exc:  # pragma: no cover - surfaced below
                    ready.set()
                    errors.append(exc)

            reader = threading.Thread(target=transient_reader)
            reader.start()
            self.assertTrue(ready.wait(timeout=5))
            _make_day(root, "2026-09-12")
            rebuild_index(root, day=date(2026, 9, 12))
            reader.join(timeout=5)
            self.assertEqual(errors, [])
            self.assertEqual(_db_days(path), ["2026-09-10", "2026-09-11", "2026-09-12"])
            self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))
            self.assertEqual(_tmp_files(path.parent), [])

    def test_atomic_replace_retries_then_raises_on_persistent_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "cockpit.sqlite"
            tmp_db = root / ".cockpit.sqlite.tmp"
            target.write_bytes(b"old-db")
            tmp_db.write_bytes(b"new-db")
            attempts: list[float] = []

            def always_busy(src: Path, dst: Path) -> None:
                raise PermissionError("file in use")

            with patch("aion.cockpit.index.os.replace", side_effect=always_busy):
                with self.assertRaises(PermissionError):
                    _atomic_replace_db(
                        tmp_db,
                        target,
                        max_retries=3,
                        retry_delay_s=0.001,
                        sleep=attempts.append,
                    )
            self.assertEqual(len(attempts), 3)
            self.assertEqual(target.read_bytes(), b"old-db")

    @unittest.skipUnless(sys.platform == "win32", "Windows-only: real NTFS handle lock")
    def test_windows_persistent_reader_blocks_replace_without_losing_old_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)
            path = cockpit_index_file(root)
            before_hash = _sha256(path)
            ro = open_index_readonly(path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                _ = ro.execute("SELECT day FROM day_index").fetchall()
                real_replace = _atomic_replace_db

                def short_replace(t: Path, dst: Path) -> None:
                    real_replace(t, dst, max_retries=2, retry_delay_s=0.02)

                _make_day(root, "2026-09-11")
                with patch("aion.cockpit.index._atomic_replace_db", side_effect=short_replace):
                    try:
                        rebuild_index(root, day=date(2026, 9, 11))
                    except PermissionError:
                        # Expected on Windows when reader holds the live handle.
                        self.assertEqual(_sha256(path), before_hash)
                        self.assertEqual(_tmp_files(path.parent), [])
                    else:
                        # If SQLite/Windows allowed replace, DB must still be fully valid.
                        self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))
            finally:
                ro.close()
            rebuild_index(root, day=date(2026, 9, 11))
            self.assertEqual(_db_days(path), ["2026-09-10", "2026-09-11"])
            self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))


class _FakeCursor:
    def __init__(self, row: tuple[Any, ...] | None) -> None:
        self._row = row

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._row


class _FakeConn:
    def __init__(
        self,
        *,
        mode_seq: list[str] | None = None,
        ckpt_seq: list[tuple[int, int, int] | None] | None = None,
        delete_seq: list[str | Exception] | None = None,
        integrity: str = "ok",
    ) -> None:
        self.in_transaction = False
        self._mode_seq = list(mode_seq or ["wal"])
        self._ckpt_seq = list(ckpt_seq or [(0, 0, 0)])
        self._delete_seq = list(delete_seq or ["delete"])
        self._integrity = integrity
        self.calls: list[str] = []

    def commit(self) -> None:
        self.in_transaction = False

    def execute(self, sql: str) -> _FakeCursor:
        self.calls.append(sql)
        upper = sql.strip().upper()
        if upper == "PRAGMA BUSY_TIMEOUT;":
            return _FakeCursor((5000,))
        if upper.startswith("PRAGMA BUSY_TIMEOUT="):
            return _FakeCursor(None)
        if upper == "PRAGMA JOURNAL_MODE;":
            val = self._mode_seq.pop(0) if len(self._mode_seq) > 1 else self._mode_seq[0]
            return _FakeCursor((val,))
        if upper == "PRAGMA WAL_CHECKPOINT(TRUNCATE);":
            val = self._ckpt_seq.pop(0) if len(self._ckpt_seq) > 1 else self._ckpt_seq[0]
            return _FakeCursor(val)
        if upper == "PRAGMA JOURNAL_MODE=DELETE;":
            val = self._delete_seq.pop(0) if len(self._delete_seq) > 1 else self._delete_seq[0]
            if isinstance(val, Exception):
                raise val
            return _FakeCursor((val,))
        if upper == "PRAGMA INTEGRITY_CHECK;":
            return _FakeCursor((self._integrity,))
        raise AssertionError(f"unexpected SQL: {sql}")


class TestSettleJournalErrors(unittest.TestCase):
    """4. WAL checkpoint busy and DELETE mode switch failures raise explicitly."""

    def test_real_open_wal_read_transaction_blocks_then_succeeds_after_close(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wal.sqlite"
            writer = sqlite3.connect(str(path), timeout=5.0)
            writer.execute("PRAGMA journal_mode=WAL;")
            writer.execute("CREATE TABLE t (k INTEGER PRIMARY KEY, v TEXT);")
            writer.execute("INSERT INTO t VALUES (1, 'a');")
            writer.commit()

            reader = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
            try:
                reader.execute("BEGIN DEFERRED;")
                self.assertEqual(reader.execute("SELECT v FROM t WHERE k = 1").fetchone()[0], "a")
                # Force a new frame in the WAL while reader holds the old snapshot.
                writer.execute("INSERT INTO t VALUES (2, 'b');")
                writer.commit()

                sleeps: list[float] = []
                with self.assertRaises(IndexSettleError) as ctx:
                    _settle_journal_for_readers(
                        writer,
                        max_retries=2,
                        retry_delay_s=0.01,
                        busy_timeout_ms=50,
                        sleep=sleeps.append,
                    )
                self.assertIsInstance(ctx.exception, sqlite3.OperationalError)
                self.assertEqual(len(sleeps), 2)
                # DB remains completely usable and readable.
                self.assertEqual(reader.execute("SELECT v FROM t WHERE k = 1").fetchone()[0], "a")
                reader.execute("COMMIT;")
            finally:
                reader.close()

            try:
                _settle_journal_for_readers(
                    writer, max_retries=2, retry_delay_s=0.01, busy_timeout_ms=50
                )
            finally:
                writer.close()
            self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))

    def test_mocked_checkpoint_busy_and_delete_failures_raise(self) -> None:
        busy_ckpt = _FakeConn(ckpt_seq=[(1, 4, 0)])
        with self.assertRaises(IndexSettleError):
            _settle_journal_for_readers(busy_ckpt, max_retries=2, retry_delay_s=0.0, sleep=lambda _: None)  # type: ignore[arg-type]

        stuck_wal = _FakeConn(delete_seq=["wal"])
        with self.assertRaises(IndexSettleError):
            _settle_journal_for_readers(stuck_wal, max_retries=2, retry_delay_s=0.0, sleep=lambda _: None)  # type: ignore[arg-type]

        locked = _FakeConn(delete_seq=[sqlite3.OperationalError("database is locked")])
        with self.assertRaises(IndexSettleError):
            _settle_journal_for_readers(locked, max_retries=2, retry_delay_s=0.0, sleep=lambda _: None)  # type: ignore[arg-type]

        bad_integrity = _FakeConn(integrity="row 1 missing from index")
        with self.assertRaises(sqlite3.DatabaseError):
            _settle_journal_for_readers(bad_integrity, max_retries=1, retry_delay_s=0.0, sleep=lambda _: None)  # type: ignore[arg-type]


class TestBatchInterruptionAndRecoveryState(unittest.TestCase):
    """5. Interrupted batches, partial meta, registration state consistency, and idempotency."""

    def test_missing_summary_meta_fallback_matches_load_day_and_stays_incomplete(self) -> None:
        day_str = "2026-10-16"
        day = date(2026, 10, 16)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_inventory(root, ("dev-01", "dev-02", "dev-03", "dev-04"))
            _write_json(
                root / "data" / day_str / "summary_basic.json",
                _summary_payload("basic", day_str, eligible=4, attempted=4, failed=0),
            )
            # No summary_standard.json: interrupted mid-batch.
            _write_json(
                root / "data" / day_str / "dev-01" / "meta_standard.json",
                {"profile": "standard", "success": True},
            )
            _write_json(
                root / "data" / day_str / "dev-02" / "meta_standard.json",
                {"profile": "standard", "success": False, "error": "timeout"},
            )
            bad_meta = root / "data" / day_str / "dev-03" / "meta_standard.json"
            bad_meta.parent.mkdir(parents=True, exist_ok=True)
            bad_meta.write_text("{corrupt", encoding="utf-8")
            _write_json(
                root / "data" / day_str / "dev-04" / "meta_standard.json",
                {"profile": "basic", "success": True},
            )

            snap = load_day(day, root=root)
            std_batch = snap.profiles["standard"]
            self.assertTrue(std_batch.incomplete)
            self.assertEqual((std_batch.succeeded, std_batch.failed), (1, 1))

            rebuild_index(root, day=day)
            conn = sqlite3.connect(str(cockpit_index_file(root)))
            conn.row_factory = sqlite3.Row
            try:
                day_row = conn.execute("SELECT * FROM day_index WHERE day = ?", (day_str,)).fetchone()
                self.assertIsNone(day_row["standard_eligible"])
                self.assertEqual(day_row["standard_attempted"], 2)
                self.assertEqual(day_row["standard_succeeded"], 1)
                self.assertEqual(day_row["standard_failed"], 1)
                devs = {
                    r["device_id"]: r["standard_status"]
                    for r in conn.execute("SELECT device_id, standard_status FROM device_index WHERE day = ?", (day_str,))
                }
            finally:
                conn.close()
            self.assertEqual(devs.get("dev-01"), "ok")
            self.assertEqual(devs.get("dev-02"), "fail")
            self.assertIsNone(devs.get("dev-03"))
            self.assertIsNone(devs.get("dev-04"))

            self.assertEqual(classify_stage(root, day_str, "standard").kind, "ambiguous")
            self.assertEqual(classify_stage(root, day_str, "standard").reason, "meta_without_summary")
            self.assertEqual(classify_stage(root, day_str, "report").kind, "blocked")
            self.assertEqual(classify_stage(root, day_str, "registration").kind, "blocked")

    def test_partial_summary_is_ambiguous(self) -> None:
        day_str = "2026-10-16"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "data" / day_str / "summary_basic.json",
                _summary_payload("basic", day_str, eligible=4, attempted=3, failed=0),
            )
            dec = classify_stage(root, day_str, "basic")
            self.assertEqual((dec.kind, dec.reason), ("ambiguous", "summary_partial"))

    def test_registration_interruption_states_and_idempotent_retry(self) -> None:
        clear_day_index_cache()
        day_str = "2026-10-16"
        day = date(2026, 10, 16)
        basic_start = datetime(2026, 10, 16, 2, 30, 0)
        basic_done = datetime(2026, 10, 16, 2, 35, 0)
        std_start = datetime(2026, 10, 16, 3, 30, 0)
        std_done = datetime(2026, 10, 16, 3, 35, 0)
        rep_at = datetime(2026, 10, 16, 4, 0, 5)
        reg_at = datetime(2026, 10, 16, 4, 15, 0)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, day_str, with_xlsx=False, report_at=rep_at)
            _write_log(root, "basic", day_str, [(basic_start, basic_done, 0)])
            _write_log(root, "standard", day_str, [(std_start, std_done, 0)])
            _write_log(root, "report", day_str, [(rep_at, rep_at + timedelta(seconds=2), 0)])

            # Neither xlsx nor index row -> not_started / registration_not_current.
            dec = classify_stage(root, day_str, "registration")
            self.assertEqual((dec.kind, dec.reason), ("not_started", "registration_not_current"))

            # xlsx without index row -> ambiguous / registration_partial.
            xlsx_path = root / "reports" / day_str / "registration.xlsx"
            xlsx_path.write_bytes(b"PK-synthetic")
            _touch_mtime(xlsx_path, reg_at.timestamp())
            dec = classify_stage(root, day_str, "registration")
            self.assertEqual((dec.kind, dec.reason), ("ambiguous", "registration_partial"))

            # 0-byte xlsx with index row -> still not complete.
            xlsx_path.write_bytes(b"")
            _touch_mtime(xlsx_path, reg_at.timestamp())
            rebuild_index(root, day=day, now=reg_at)
            dec = classify_stage(root, day_str, "registration")
            self.assertEqual((dec.kind, dec.reason), ("ambiguous", "registration_partial"))

            # Valid xlsx + index, but last registration exit code != 0 -> exit_summary_conflict.
            xlsx_path.write_bytes(b"PK-synthetic")
            _touch_mtime(xlsx_path, reg_at.timestamp())
            rebuild_index(root, day=day, now=reg_at)
            _write_log(root, "registration", day_str, [(reg_at, reg_at + timedelta(seconds=2), 2)])
            dec = classify_stage(root, day_str, "registration")
            self.assertEqual((dec.kind, dec.reason), ("ambiguous", "exit_summary_conflict"))

            # rebuilt_at before last registration start -> finished_before_start.
            late_start = reg_at + timedelta(minutes=5)
            _write_log(root, "registration", day_str, [(late_start, late_start + timedelta(seconds=2), 0)])
            dec = classify_stage(root, day_str, "registration")
            self.assertEqual((dec.kind, dec.reason), ("ambiguous", "finished_before_start"))

            # Retry completes cleanly and repeated rebuild is idempotent.
            rebuild_index(root, day=day, now=late_start + timedelta(seconds=1))
            rebuild_index(root, day=day, now=late_start + timedelta(seconds=1))
            dec = classify_stage(root, day_str, "registration")
            self.assertEqual((dec.kind, dec.reason), ("complete", "registration_current"))
            self.assertEqual(_db_days(cockpit_index_file(root)), [day_str])


class TestCleanupIndexAndTempSync(unittest.TestCase):
    """6. Cleanup prunes ghost SQLite rows, expired assist/, and >24h orphan *.tmp."""

    def test_cleanup_prunes_ghost_rows_assist_and_orphan_tmp(self) -> None:
        date_ref = date(2026, 12, 20)
        now_ts = time.time()
        old_ts = now_ts - 25 * 3600
        fresh_ts = now_ts - 3600

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Both data and reports expired (age > 365d).
            _make_day(root, "2025-01-01")
            # data expired (> 90d), reports retained (< 365d).
            _make_day(root, "2026-08-01")
            # Both retained + protected date_ref + future.
            _make_day(root, "2026-12-10")
            _make_day(root, "2026-12-20")
            _make_day(root, "2026-12-21")
            rebuild_index(root, all_days=True)

            # assist/ expired and active files.
            exp_assist_dir = root / "assist" / "2025-01-01"
            exp_assist_dir.mkdir(parents=True)
            (exp_assist_dir / "note.json").write_text("{}", encoding="utf-8")
            rec_old = root / "assist" / "qa" / "records" / "2025-01-01.jsonl"
            rec_old.parent.mkdir(parents=True, exist_ok=True)
            rec_old.write_text("{}\n", encoding="utf-8")
            rec_new = root / "assist" / "qa" / "records" / "2026-12-19.jsonl"
            rec_new.write_text("{}\n", encoding="utf-8")
            q_done = root / "assist" / "queue" / "2025-01-01_briefing_day.json"
            _write_json(q_done, {"id": "a", "state": "done"})
            q_fresh = root / "assist" / "queue" / "2026-12-19_briefing_day.json"
            _write_json(q_fresh, {"id": "b", "state": "queued"})
            active_files = [
                root / "assist" / "run.lock",
                root / "assist" / "run-state.json",
                root / "assist" / "status.json",
                root / "assist" / "qa" / "model.lock",
                root / "assist" / "qa" / "passcode.json",
                root / "assist" / ".gitkeep",
                root / "temp" / "recovery" / "stale.tmp",
            ]
            for af in active_files:
                af.parent.mkdir(parents=True, exist_ok=True)
                af.write_text("keep", encoding="utf-8")
                _touch_mtime(af, old_ts)

            # Orphan temp files.
            old_tmp = root / "data" / ".cockpit.sqlite.123.abcd.tmp"
            old_tmp_wal = root / "data" / ".cockpit.sqlite.123.abcd.tmp-wal"
            fresh_tmp = root / "data" / ".cockpit.sqlite.456.efgh.tmp"
            fresh_tmp_old_wal = root / "data" / ".cockpit.sqlite.456.efgh.tmp-wal"
            for p, ts in (
                (old_tmp, old_ts),
                (old_tmp_wal, old_ts),
                (fresh_tmp, fresh_ts),
                (fresh_tmp_old_wal, old_ts),
            ):
                p.write_bytes(b"tmp")
                _touch_mtime(p, ts)

            # Dry run changes nothing.
            index_path = cockpit_index_file(root)
            before_hash = _sha256(index_path)
            dry = cleanup.run_cleanup(
                root=root,
                date_ref=date_ref,
                retention=dict(cleanup.DEFAULT_RETENTION_DAYS),
                dry_run=True,
                now=now_ts,
            )
            self.assertEqual(dry["pruned_index_days"], ["2025-01-01"])
            self.assertEqual(_sha256(index_path), before_hash)
            self.assertTrue(exp_assist_dir.is_dir())
            self.assertTrue(old_tmp.is_file())

            # Real cleanup.
            res = cleanup.run_cleanup(
                root=root,
                date_ref=date_ref,
                retention=dict(cleanup.DEFAULT_RETENTION_DAYS),
                dry_run=False,
                now=now_ts,
            )
            self.assertEqual(res["failed"], [])
            self.assertEqual(res["pruned_index_days"], ["2025-01-01"])
            self.assertEqual(_db_days(index_path), ["2026-08-01", "2026-12-10", "2026-12-20", "2026-12-21"])
            self.assertEqual(_db_mode_and_integrity(index_path), ("delete", "ok"))

            conn = sqlite3.connect(str(index_path))
            try:
                ghost_devs = conn.execute(
                    "SELECT COUNT(*) FROM device_index WHERE day = '2025-01-01'"
                ).fetchone()[0]
                data_flag = conn.execute(
                    "SELECT data_present FROM day_index WHERE day = '2026-08-01'"
                ).fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(ghost_devs, 0)
            self.assertEqual(data_flag, 0)

            self.assertFalse(exp_assist_dir.exists())
            self.assertFalse(rec_old.exists())
            self.assertTrue(rec_new.is_file())
            self.assertFalse(q_done.exists())
            self.assertTrue(q_fresh.is_file())
            self.assertFalse(old_tmp.exists())
            self.assertFalse(old_tmp_wal.exists())
            self.assertTrue(fresh_tmp.is_file())
            self.assertTrue(fresh_tmp_old_wal.is_file())
            for af in active_files:
                self.assertTrue(af.is_file(), af)

    def test_cleanup_skips_in_use_tmp_and_exits_1_on_index_prune_failure(self) -> None:
        date_ref = date(2026, 12, 20)
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            rebuild_index(root, all_days=True)
            index_path = cockpit_index_file(root)
            before_hash = _sha256(index_path)

            locked_tmp = root / "data" / ".active.tmp"
            locked_tmp.write_bytes(b"active")
            _touch_mtime(locked_tmp, now_ts - 48 * 3600)

            with patch.object(Path, "unlink", side_effect=PermissionError("in use")):
                deleted, failed = cleanup._cleanup_orphan_temp_files(  # pyright: ignore[reportPrivateUsage]
                    [locked_tmp], root=root, dry_run=False
                )
            self.assertEqual(deleted, [])
            self.assertEqual(failed, [])
            self.assertTrue(locked_tmp.is_file())

            with patch("aion.cleanup._prune_index_days_unlocked", side_effect=IndexSettleError("busy")):
                code = cleanup.main(["--root", str(root), "--date-ref", date_ref.isoformat()])
            self.assertEqual(code, 1)
            self.assertEqual(_sha256(index_path), before_hash)

    @unittest.skipUnless(sys.platform == "win32", "Windows-only: real NTFS handle lock")
    def test_windows_cleanup_does_not_delete_open_orphan_tmp(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir(parents=True)
            open_tmp = root / "data" / ".held.tmp"
            open_tmp.write_bytes(b"active")
            _touch_mtime(open_tmp, now_ts - 48 * 3600)
            fh = open_tmp.open("rb")
            try:
                deleted, failed = cleanup._cleanup_orphan_temp_files(  # pyright: ignore[reportPrivateUsage]
                    [open_tmp], root=root, dry_run=False
                )
                self.assertEqual(deleted, [])
                self.assertEqual(failed, [])
                self.assertTrue(open_tmp.is_file())
            finally:
                fh.close()


class TestStateReadCacheNoFullCopy(unittest.TestCase):
    """7. _read_day_index avoids repeated full-DB copies and invalidates cleanly."""

    def setUp(self) -> None:
        clear_day_index_cache()

    def test_delete_mode_reads_never_copy_and_cache_invalidates(self) -> None:
        day_str = "2026-10-16"
        day = date(2026, 10, 16)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs").mkdir()
            _make_day(root, day_str)
            rebuild_index(root, day=day)
            path = cockpit_index_file(root)

            with (
                patch("aion.recovery.state.shutil.copy2", wraps=cleanup.shutil.copy2) as spy_copy,
                patch("aion.recovery.state.sqlite3.connect", wraps=sqlite3.connect) as spy_conn,
            ):
                first = _read_day_index(root, day_str)
                second = _read_day_index(root, day_str)
                resp = dispatch(root, "GET", "/api/pipeline", now=datetime(2026, 10, 16, 9, 0))
                self.assertEqual(resp.status, 200)
                self.assertEqual(spy_copy.call_count, 0)
                self.assertEqual(spy_conn.call_count, 1)

            self.assertIsNotNone(first)
            assert first is not None and second is not None
            self.assertEqual(first, second)
            # Mutating returned dict does not pollute cache.
            first["basic_succeeded"] = 999
            self.assertNotEqual(_read_day_index(root, day_str)["basic_succeeded"], 999)  # type: ignore[index]

            # In-place SQLite UPDATE with pinned mtime must still invalidate via header change counter.
            st_before = path.stat()
            conn = sqlite3.connect(str(path))
            conn.execute("UPDATE day_index SET basic_failed = 7 WHERE day = ?", (day_str,))
            conn.commit()
            conn.close()
            _touch_mtime(path, st_before.st_mtime)
            updated = _read_day_index(root, day_str)
            self.assertIsNotNone(updated)
            assert updated is not None
            self.assertEqual(updated["basic_failed"], 7)

            # Corrupt DB returns error and is never cached.
            good_bytes = path.read_bytes()
            path.write_bytes(b"corrupt")
            err = _read_day_index(root, day_str)
            self.assertEqual(err, {"error": "index_unreadable"})
            path.write_bytes(good_bytes)
            recovered = _read_day_index(root, day_str)
            self.assertIsNotNone(recovered)
            assert recovered is not None
            self.assertEqual(recovered["basic_failed"], 7)

            # Transient PermissionError in _db_fingerprint retries and still reads cleanly.
            orig_open = Path.open
            perm_failures = [0]

            def flaky_open(self_path: Path, *args: Any, **kwargs: Any) -> Any:
                if self_path == path and perm_failures[0] < 2:
                    perm_failures[0] += 1
                    raise PermissionError("sharing violation")
                return orig_open(self_path, *args, **kwargs)

            with (
                patch.object(Path, "open", new=flaky_open),
                patch("aion.recovery.state._time.sleep"),
            ):
                retried = _read_day_index(root, day_str)
            self.assertEqual(perm_failures[0], 2)
            self.assertIsNotNone(retried)
            assert retried is not None
            self.assertEqual(retried["basic_failed"], 7)

            # Deleted DB returns None and evicts cache.
            path.unlink()
            self.assertIsNone(_read_day_index(root, day_str))

    def test_concurrent_reads_during_rebuild_are_consistent(self) -> None:
        day_str = "2026-10-16"
        day = date(2026, 10, 16)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, day_str)
            rebuild_index(root, day=day)
            stop = threading.Event()
            errors: list[BaseException] = []
            read_counts = [0, 0, 0, 0]

            def reader(idx: int) -> None:
                while not stop.is_set():
                    try:
                        row = _read_day_index(root, day_str)
                        read_counts[idx] += 1
                        if row is not None and "error" not in row:
                            self.assertEqual(row["basic_eligible"], 2)
                    except BaseException as exc:  # pragma: no cover
                        errors.append(exc)
                        return
                    time.sleep(0.005)

            threads = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
            for t in threads:
                t.start()
            try:
                for _ in range(5):
                    rebuild_index(root, day=day)
            finally:
                stop.set()
                for t in threads:
                    t.join(timeout=5)
            self.assertEqual(errors, [])
            self.assertGreater(sum(read_counts), 0)
            path = cockpit_index_file(root)
            self.assertEqual(_db_mode_and_integrity(path), ("delete", "ok"))
            self.assertEqual(_tmp_files(path.parent), [])


class TestAuthDbConcurrentSessions(unittest.TestCase):
    """8. auth.db runs in WAL mode with NORMAL sync and handles concurrent writes."""

    def test_wal_and_concurrent_session_updates(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.multiple(passwords, _N=16, _P=1),
        ):
            db = Path(tmp) / "auth.db"
            clock_val = [1_800_000_000.0]
            store = Store(db, clock=lambda: clock_val[0], create=True)
            self.assertEqual(AUTH_SCHEMA_VERSION, 1)

            raw = sqlite3.connect(str(db))
            try:
                self.assertEqual(str(raw.execute("PRAGMA journal_mode;").fetchone()[0]).lower(), "wal")
            finally:
                raw.close()
            with store._connect() as sconn:  # pyright: ignore[reportPrivateUsage]
                self.assertEqual(int(sconn.execute("PRAGMA synchronous;").fetchone()[0]), 1)
                self.assertEqual(int(sconn.execute("PRAGMA busy_timeout;").fetchone()[0]), 10_000)

            store.create_account(
                "boss", password="correct-horse-9", role="admin", must_change=False, actor="setup", first=True
            )
            store.create_account(
                "ann", password="battery-staple-7", role="viewer", actor="boss"
            )
            tokens = [
                store.open_session("boss", "192.0.2.10"),
                store.open_session("ann", "192.0.2.11"),
            ]
            # Wind seen_at back so every thread triggers the seen_at UPDATE path.
            conn = sqlite3.connect(str(db))
            conn.execute("UPDATE sessions SET seen_at = ?", (clock_val[0] - 120.0,))
            conn.commit()
            conn.close()

            barrier = threading.Barrier(16)
            errors: list[BaseException] = []

            def worker(idx: int) -> None:
                try:
                    barrier.wait(timeout=5)
                    for step in range(4):
                        tok = tokens[idx % len(tokens)]
                        s = store.session(tok)
                        self.assertIsNotNone(s)
                        if idx % 4 == 0 and step == 0:
                            tok2 = store.open_session("ann", f"192.0.2.{20 + idx}")
                            self.assertIsNotNone(store.session(tok2))
                        if idx % 4 == 1 and step == 0:
                            store.authenticate("ann", "battery-staple-7", "192.0.2.12")
                        if idx % 4 == 2 and step == 0:
                            store.audit("export", actor="boss", target=f"item-{idx}")
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=15)
            self.assertEqual(errors, [])

            conn = sqlite3.connect(str(db))
            try:
                seen_rows = conn.execute("SELECT seen_at FROM sessions").fetchall()
                self.assertTrue(all(float(r[0]) >= clock_val[0] for r in seen_rows))
                self.assertEqual(int(conn.execute("PRAGMA user_version;").fetchone()[0]), 1)
                self.assertEqual(str(conn.execute("PRAGMA integrity_check;").fetchone()[0]).lower(), "ok")
            finally:
                conn.close()


class TestSchemaVersionStaysFour(unittest.TestCase):
    """9. SCHEMA_VERSION (v4 since LAN-282) and exact columns never regress across operations."""

    _V4_TABLES = frozenset(
        {
            "quality_day",
            "quality_device",
            "device_metrics",
            "risk_facts",
            "port_transitions",
        }
    )

    def _assert_v4(self, path: Path) -> None:
        conn = sqlite3.connect(str(path))
        try:
            ver = conn.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0]
            self.assertEqual(ver, "4")
            day_cols = tuple(str(r[1]) for r in conn.execute("PRAGMA table_info(day_index)").fetchall())
            dev_cols = tuple(str(r[1]) for r in conn.execute("PRAGMA table_info(device_index)").fetchall())
            self.assertEqual(day_cols, _EXPECTED_DAY_COLS)
            self.assertEqual(dev_cols, _EXPECTED_DEVICE_COLS)
            tables = {
                str(r[0])
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            self.assertTrue(self._V4_TABLES.issubset(tables))
        finally:
            conn.close()

    def test_schema_v4_preserved_through_all_lifecycle_ops(self) -> None:
        self.assertEqual(SCHEMA_VERSION, "4")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)

            rebuild_index(root, day=date(2026, 12, 19))
            self._assert_v4(path)

            path.write_bytes(b"corrupt")
            rebuild_index(root, day=date(2026, 12, 19))
            self._assert_v4(path)

            cleanup.run_cleanup(
                root=root,
                date_ref=date(2026, 12, 20),
                retention=dict(cleanup.DEFAULT_RETENTION_DAYS),
                dry_run=False,
            )
            self._assert_v4(path)
            self.assertEqual(prune_index_days(root, date_ref=date(2026, 12, 20)), [])
            self._assert_v4(path)

    def test_ensure_schema_rejects_newer_version_without_downgrade(self) -> None:
        from aion.cockpit.index import _ensure_schema

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "cockpit.sqlite"
            conn = sqlite3.connect(str(db))
            try:
                _ensure_schema(conn)
                conn.execute("UPDATE schema_meta SET value = '5' WHERE key = 'version'")
                conn.commit()
                with self.assertRaises(sqlite3.DatabaseError):
                    _ensure_schema(conn)
                ver = conn.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0]
                self.assertEqual(ver, "5")
            finally:
                conn.close()

    def test_wal_copy_skips_shm_and_retries_unstable_fingerprint(self) -> None:
        from unittest.mock import patch

        from aion.recovery import state as rec_state

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)
            rebuild_index(root, day=date(2026, 12, 19))
            shm = Path(str(path) + "-shm")
            shm.write_bytes(b"active-shm")
            copied: list[str] = []
            real_copy2 = rec_state.shutil.copy2

            def _track_copy(src: object, dst: object, *args: object, **kwargs: object) -> object:
                copied.append(Path(str(src)).name)
                return real_copy2(src, dst, *args, **kwargs)  # type: ignore[arg-type]

            with patch.object(rec_state.shutil, "copy2", _track_copy):
                rec_state._query_day_index_wal_copy(path, "2026-12-19")
            self.assertNotIn("cockpit.sqlite-shm", copied)

            fp_seq = iter([
                ((1, 10, 1, b"h", None), False),
                ((2, 10, 1, b"h", None), False),
                ((3, 10, 1, b"h", None), False),
                ((4, 10, 1, b"h", None), False),
                ((5, 10, 1, b"h", None), False),
                ((6, 10, 1, b"h", None), False),
            ])
            with (
                patch.object(rec_state, "_db_fingerprint", lambda _p: next(fp_seq)),
                patch.object(rec_state, "_query_day_index_direct", lambda _p, _d: {"day": "2026-12-19"}),
            ):
                got = rec_state._read_day_index(root, "2026-12-19")
            self.assertEqual(got, {"error": "index_unreadable"})

    def test_inspect_existing_index_opens_sqlite_readonly(self) -> None:
        from aion.cockpit import index as index_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)
            rebuild_index(root, day=date(2026, 12, 19))
            before_sha = _sha256(path)
            before_sidecars = _sidecars(path)

            connect_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
            real_connect = index_mod.sqlite3.connect

            def _capture_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
                connect_calls.append((args, kwargs))
                return real_connect(*args, **kwargs)

            with patch.object(index_mod.sqlite3, "connect", side_effect=_capture_connect):
                status = index_mod._inspect_existing_index(path)

            self.assertEqual(status, "ok")
            self.assertEqual(len(connect_calls), 1)
            args, kwargs = connect_calls[0]
            self.assertEqual(args[0], path.resolve().as_uri() + "?mode=ro")
            self.assertIs(kwargs.get("uri"), True)
            self.assertEqual(kwargs.get("timeout"), 5.0)
            self.assertEqual(_sha256(path), before_sha)
            self.assertEqual(_sidecars(path), before_sidecars)


class TestCompositeDeviceDayIndexes(unittest.TestCase):
    """LAN-308: composite (device_id, day) indexes in v4 schema without version bump."""

    _NEW_INDEXES = (
        "idx_device_index_dev_day",
        "idx_risk_facts_dev_day",
        "idx_port_transitions_dev_day",
    )
    _EXISTING_INDEXES = (
        "idx_quality_device_dev",
        "idx_device_metrics_dev_day",
        "idx_risk_facts_dev_code_day",
        "idx_port_transitions_dev_port_day",
    )

    @staticmethod
    def _index_names(conn: sqlite3.Connection) -> set[str]:
        return {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_autoindex_%'"
            ).fetchall()
        }

    @staticmethod
    def _explain(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> list[str]:
        return [str(r[3]) for r in conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()]

    def _assert_bounded_plan(
        self,
        conn: sqlite3.Connection,
        sql: str,
        params: tuple[Any, ...],
        expected_index: str,
        *,
        covering: bool = False,
    ) -> None:
        plan = self._explain(conn, sql, params)
        joined = " | ".join(plan)
        self.assertTrue(
            any("SEARCH " in line and expected_index in line for line in plan),
            f"expected SEARCH using {expected_index}, got: {joined}",
        )
        if covering:
            self.assertTrue(
                any(f"COVERING INDEX {expected_index}" in line for line in plan),
                f"expected COVERING INDEX {expected_index}, got: {joined}",
            )
        self.assertFalse(
            any("SCAN " in line for line in plan),
            f"unexpected SCAN in query plan: {joined}",
        )
        self.assertFalse(
            any("USE TEMP B-TREE FOR ORDER BY" in line for line in plan),
            f"unexpected full temp B-tree sort in query plan: {joined}",
        )

    def test_fresh_v4_db_creates_composite_device_day_indexes(self) -> None:
        self.assertEqual(SCHEMA_VERSION, "4")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)
            rebuild_index(root, day=date(2026, 12, 19))

            ro = open_index_readonly(path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                ver = str(ro.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0])
                self.assertEqual(ver, "4")
                mode = str(ro.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
                self.assertEqual(mode, "delete")

                indexes = self._index_names(ro)
                for idx_name in self._NEW_INDEXES + self._EXISTING_INDEXES:
                    self.assertIn(idx_name, indexes)

                for idx_name in self._NEW_INDEXES:
                    cols = [str(r[2]) for r in ro.execute(f"PRAGMA index_info({idx_name})").fetchall()]
                    self.assertEqual(cols, ["device_id", "day"], idx_name)
            finally:
                ro.close()

    def test_existing_v4_db_without_indexes_upgrades_atomically_on_rebuild_and_prune(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            _make_day(root, "2026-12-18")
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)
            rebuild_index(root, day=date(2025, 1, 1))
            rebuild_index(root, day=date(2026, 12, 18))
            rebuild_index(root, day=date(2026, 12, 19))

            # Simulate a pre-LAN-308 v4 database missing the three additive indexes.
            conn = sqlite3.connect(str(path))
            try:
                for idx_name in self._NEW_INDEXES:
                    conn.execute(f"DROP INDEX IF EXISTS {idx_name};")
                conn.commit()
                self.assertTrue(self._index_names(conn).isdisjoint(self._NEW_INDEXES))
            finally:
                conn.close()

            # Incremental rebuild uses _backup_db_to_temp -> _ensure_schema -> _settle_journal_for_readers.
            rebuild_index(root, day=date(2026, 12, 19))

            self.assertEqual(_sidecars(path), [])
            ro = open_index_readonly(path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                ver = str(ro.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0])
                self.assertEqual(ver, "4")
                mode = str(ro.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
                self.assertEqual(mode, "delete")
                self.assertTrue(set(self._NEW_INDEXES).issubset(self._index_names(ro)))
            finally:
                ro.close()

            # Prune path also restores missing additive indexes on a pre-existing v4 DB.
            conn = sqlite3.connect(str(path))
            try:
                for idx_name in self._NEW_INDEXES:
                    conn.execute(f"DROP INDEX IF EXISTS {idx_name};")
                conn.commit()
            finally:
                conn.close()

            removed = prune_index_days(
                root,
                date_ref=date(2026, 12, 20),
                ignore_data_days={"2025-01-01"},
                ignore_report_days={"2025-01-01"},
            )
            self.assertEqual(removed, ["2025-01-01"])
            self.assertEqual(_sidecars(path), [])
            ro = open_index_readonly(path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                ver = str(ro.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0])
                self.assertEqual(ver, "4")
                mode = str(ro.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
                self.assertEqual(mode, "delete")
                self.assertTrue(set(self._NEW_INDEXES).issubset(self._index_names(ro)))
            finally:
                ro.close()

    def test_query_plans_and_regression_if_any_index_removed(self) -> None:
        query_specs: tuple[tuple[str, str, tuple[Any, ...], bool], ...] = (
            (
                "idx_device_index_dev_day",
                "SELECT day, device_id, basic_status, standard_status, risk_level, "
                "inspected, risks, parse_warnings, parse_warning_count "
                "FROM device_index WHERE device_id = ? AND day >= ? AND day <= ? ORDER BY day",
                ("dev-01", "2026-12-01", "2026-12-31"),
                False,
            ),
            (
                "idx_device_index_dev_day",
                "SELECT 1 FROM device_index WHERE device_id = ? LIMIT 1",
                ("dev-unknown",),
                True,
            ),
            (
                "idx_risk_facts_dev_day",
                "SELECT day, device_id, code, port, state, severity, trend_status, "
                "unconfirmed_reason, consecutive_days, repeat_count, deduction "
                "FROM risk_facts WHERE device_id = ? AND day >= ? AND day <= ? ORDER BY day, code, port",
                ("dev-01", "2026-12-01", "2026-12-31"),
                False,
            ),
            (
                "idx_port_transitions_dev_day",
                "SELECT day, prev_day, device_id, port, transition_type, is_physical, "
                "prev_state, curr_state, prev_in_errors, curr_in_errors, delta_in_errors, "
                "prev_out_errors, curr_out_errors, delta_out_errors, counter_reset, partial_port_capture "
                "FROM port_transitions WHERE device_id = ? AND day >= ? AND day <= ? "
                "ORDER BY day, port, transition_type",
                ("dev-01", "2026-12-01", "2026-12-31"),
                False,
            ),
        )
        port_filtered_sql = (
            "SELECT day, prev_day, device_id, port, transition_type, is_physical, "
            "prev_state, curr_state, prev_in_errors, curr_in_errors, delta_in_errors, "
            "prev_out_errors, curr_out_errors, delta_out_errors, counter_reset, partial_port_capture "
            "FROM port_transitions WHERE device_id = ? AND port = ? AND day >= ? AND day <= ? "
            "ORDER BY day, port, transition_type"
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)
            rebuild_index(root, day=date(2026, 12, 19))

            ro = open_index_readonly(path)
            self.assertIsNotNone(ro)
            assert ro is not None
            try:
                for expected_idx, sql, params, covering in query_specs:
                    self._assert_bounded_plan(ro, sql, params, expected_idx, covering=covering)
                self._assert_bounded_plan(
                    ro,
                    port_filtered_sql,
                    ("dev-01", "ge1/0/1", "2026-12-01", "2026-12-31"),
                    "idx_port_transitions_dev_port_day",
                )
            finally:
                ro.close()

            # Regression check: dropping any one of the three indexes breaks its query plan.
            for idx_to_drop in self._NEW_INDEXES:
                copy_path = Path(tmp) / f"without_{idx_to_drop}.sqlite"
                src_conn = sqlite3.connect(str(path))
                dst_conn = sqlite3.connect(str(copy_path))
                try:
                    src_conn.backup(dst_conn)
                    dst_conn.execute(f"DROP INDEX {idx_to_drop};")
                    dst_conn.commit()
                finally:
                    src_conn.close()
                    dst_conn.close()

                ro_copy = open_index_readonly(copy_path)
                self.assertIsNotNone(ro_copy)
                assert ro_copy is not None
                try:
                    for expected_idx, sql, params, covering in query_specs:
                        if expected_idx == idx_to_drop:
                            with self.assertRaises(AssertionError):
                                self._assert_bounded_plan(ro_copy, sql, params, expected_idx, covering=covering)
                finally:
                    ro_copy.close()

    def test_query_results_identical_with_and_without_composite_indexes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-12-18")
            _make_day(root, "2026-12-19")
            path = cockpit_index_file(root)
            rebuild_index(root, day=date(2026, 12, 18))
            rebuild_index(root, day=date(2026, 12, 19))

            # Seed deterministic risk_facts and port_transitions across devices and days.
            rw = sqlite3.connect(str(path))
            try:
                rw.executemany(
                    "INSERT OR REPLACE INTO risk_facts "
                    "(day, device_id, code, port, state, severity, trend_status, "
                    "unconfirmed_reason, consecutive_days, repeat_count, deduction) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        ("2026-12-18", "dev-01", "cpu_high", "", "active", "P2", "new", None, 1, 1, 5),
                        ("2026-12-18", "dev-01", "link_down", "ge1/0/1", "active", "P1", "new", None, 1, 1, 10),
                        ("2026-12-19", "dev-01", "cpu_high", "", "active", "P2", "persisting", None, 2, 1, 5),
                        ("2026-12-19", "dev-02", "mem_high", "", "active", "P2", "new", None, 1, 1, 5),
                    ],
                )
                rw.executemany(
                    "INSERT OR REPLACE INTO port_transitions "
                    "(day, prev_day, device_id, port, transition_type, is_physical, "
                    "prev_state, curr_state, prev_in_errors, curr_in_errors, delta_in_errors, "
                    "prev_out_errors, curr_out_errors, delta_out_errors, counter_reset, partial_port_capture) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        ("2026-12-18", "2026-12-17", "dev-01", "ge1/0/1", "down", 1, "up", "down", 0, 2, 2, 0, 0, 0, 0, 0),
                        ("2026-12-19", "2026-12-18", "dev-01", "ge1/0/1", "up", 1, "down", "up", 2, 2, 0, 0, 0, 0, 0, 0),
                        ("2026-12-19", "2026-12-18", "dev-01", "ge1/0/2", "error_grow", 1, "up", "up", 1, 9, 8, 0, 0, 0, 0, 0),
                        ("2026-12-19", "2026-12-18", "dev-02", "ge1/0/1", "down", 1, "up", "down", 0, 0, 0, 0, 0, 0, 0, 0),
                    ],
                )
                rw.commit()
            finally:
                rw.close()

            def _run_queries(db_path: Path) -> dict[str, Any]:
                ro_conn = open_index_readonly(db_path)
                self.assertIsNotNone(ro_conn)
                assert ro_conn is not None
                try:
                    return {
                        "device_index": load_device_index_range(ro_conn, "dev-01", "2026-12-18", "2026-12-19"),
                        "risk_facts": load_risk_facts_range(ro_conn, "dev-01", "2026-12-18", "2026-12-19"),
                        "ports_all": load_port_transitions_range(ro_conn, "dev-01", "2026-12-18", "2026-12-19"),
                        "ports_one": load_port_transitions_range(
                            ro_conn, "dev-01", "2026-12-18", "2026-12-19", port="ge1/0/1"
                        ),
                        "known_hit": device_known_in_index(ro_conn, "dev-01"),
                        "known_miss": device_known_in_index(ro_conn, "dev-missing"),
                    }
                finally:
                    ro_conn.close()

            with_indexes = _run_queries(path)

            no_idx_path = Path(tmp) / "without_composite_indexes.sqlite"
            src_conn = sqlite3.connect(str(path))
            dst_conn = sqlite3.connect(str(no_idx_path))
            try:
                src_conn.backup(dst_conn)
                for idx_name in self._NEW_INDEXES:
                    dst_conn.execute(f"DROP INDEX {idx_name};")
                dst_conn.commit()
            finally:
                src_conn.close()
                dst_conn.close()

            without_indexes = _run_queries(no_idx_path)
            self.assertEqual(with_indexes, without_indexes)
            self.assertTrue(with_indexes["known_hit"])
            self.assertFalse(with_indexes["known_miss"])
            self.assertEqual(len(with_indexes["risk_facts"]), 3)
            self.assertEqual(len(with_indexes["ports_all"]), 3)
            self.assertEqual(len(with_indexes["ports_one"]), 2)


if __name__ == "__main__":
    unittest.main()
