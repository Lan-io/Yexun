"""LAN-275 revision: cross-thread and cross-process SQLite write mutex tests.

Uses temporary directories, isolated test databases, and ``multiprocessing``
with ``spawn`` + Event/Barrier synchronization so the exact same tests verify
Linux, macOS, and Windows lock semantics deterministically.
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import shutil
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
from aion.cockpit import index as cockpit_index  # noqa: E402
from aion.cockpit.cli import main as rebuild_main  # noqa: E402
from aion.cockpit.index import (  # noqa: E402
    SCHEMA_VERSION,
    IndexLockError,
    IndexLockTimeoutError,
    _prune_index_days_unlocked,
    _rebuild_index_unlocked,
    index_lock_path,
    index_write_lock,
    prune_index_days,
    rebuild_index,
)
from aion.paths import cockpit_index_file  # noqa: E402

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


def _make_day(root: Path, day_str: str, *, severity: str = "P2") -> None:
    if not (root / "docs" / "device-inventory.json").is_file():
        _write_json(
            root / "docs" / "device-inventory.json",
            [
                {
                    "id": "dev-01",
                    "hostname": "SITE-01",
                    "management_ip": "192.0.2.1",
                    "vendor": "Huawei",
                    "role": "access",
                    "site": "SITE-A",
                    "enabled": True,
                }
            ],
        )
    gen_at = datetime.strptime(f"{day_str} 04:00:05", "%Y-%m-%d %H:%M:%S")
    for profile, start_h in (("basic", "02:30:00"), ("standard", "03:30:00")):
        _write_json(
            root / "data" / day_str / f"summary_{profile}.json",
            {
                "profile": profile,
                "mode": "all",
                "collection_date": day_str,
                "started_at": f"{day_str} {start_h}",
                "finished_at": f"{day_str} {start_h[:3]}35:00",
                "fail_fast": False,
                "eligible_count": 1,
                "attempted_count": 1,
                "succeeded_count": 1,
                "failed_count": 0,
                "skipped_count": 0,
                "not_attempted_count": 0,
                "success": True,
                "devices": [{"device_id": "dev-01", "status": "ok"}],
            },
        )
    analysis_path = root / "reports" / day_str / "analysis.json"
    _write_json(
        analysis_path,
        {
            "date": day_str,
            "generated_at": gen_at.strftime("%Y-%m-%d %H:%M:%S"),
            "risk_level": "WARNING" if severity in ("P1", "P2") else "LOW",
            "inspected": [
                {
                    "device_id": "dev-01",
                    "basic_status": "ok",
                    "standard_status": "ok",
                    "worst_severity": severity,
                }
            ],
            "risks": [
                {
                    "device_id": "dev-01",
                    "severity": severity,
                    "code": "cpu_high",
                    "problem": "CPU high",
                }
            ],
        },
    )
    html_path = root / "reports" / day_str / "daily_inspection.html"
    html_path.write_text("<html></html>\n", encoding="utf-8")
    xlsx_path = root / "reports" / day_str / "registration.xlsx"
    xlsx_path.write_bytes(b"PK-synthetic")
    ts = (gen_at + timedelta(seconds=5)).timestamp()
    for p in (analysis_path, html_path, xlsx_path):
        os.utime(p, (ts, ts))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _db_days(path: Path) -> list[str]:
    conn = sqlite3.connect(str(path))
    try:
        return [
            str(r[0])
            for r in conn.execute("SELECT day FROM day_index ORDER BY day").fetchall()
        ]
    finally:
        conn.close()


def _db_device_days(path: Path) -> list[str]:
    conn = sqlite3.connect(str(path))
    try:
        return [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT day FROM device_index ORDER BY day"
            ).fetchall()
        ]
    finally:
        conn.close()


def _assert_healthy_v3_delete_db(tc: unittest.TestCase, path: Path) -> None:
    tc.assertTrue(path.is_file(), f"missing DB: {path}")
    conn = sqlite3.connect(str(path))
    try:
        integrity = str(conn.execute("PRAGMA integrity_check;").fetchone()[0]).lower()
        mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        ver = str(
            conn.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()[0]
        )
        day_cols = tuple(
            str(r[1]) for r in conn.execute("PRAGMA table_info(day_index)").fetchall()
        )
        dev_cols = tuple(
            str(r[1]) for r in conn.execute("PRAGMA table_info(device_index)").fetchall()
        )
        tables = {
            str(r[0])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    finally:
        conn.close()
    tc.assertEqual(integrity, "ok")
    tc.assertEqual(mode, "delete")
    tc.assertEqual(ver, SCHEMA_VERSION)
    tc.assertEqual(ver, "4")
    tc.assertEqual(day_cols, _EXPECTED_DAY_COLS)
    tc.assertEqual(dev_cols, _EXPECTED_DEVICE_COLS)
    tc.assertTrue(
        {"quality_day", "quality_device", "device_metrics", "risk_facts", "port_transitions"}.issubset(
            tables
        )
    )

    # No residual SQLite sidecars or temporary DB files from completed operations.
    for suffix in ("-wal", "-shm", "-journal"):
        tc.assertFalse(Path(f"{path}{suffix}").exists(), f"residual sidecar: {path}{suffix}")
    leftover_tmp = [p.name for p in path.parent.iterdir() if ".tmp" in p.name]
    tc.assertEqual(leftover_tmp, [])


# ---------------------------------------------------------------------------
# Top-level spawnable multiprocessing workers (Linux, macOS, Windows)
# ---------------------------------------------------------------------------


def _proc_rebuild_worker(
    root_str: str,
    day_iso: str,
    entered_ev: Any,
    peer_ready_ev: Any,
    wait_for_ev: Any,
    hold_s: float,
    active_val: Any,
    max_active_val: Any,
    counter_lock: Any,
    result_q: Any,
    label: str,
) -> None:
    """Run ``rebuild_index`` in an isolated process with deterministic critical-section probes."""
    root = Path(root_str)
    real_backup = cockpit_index._backup_db_to_temp  # pyright: ignore[reportPrivateUsage]
    real_replace = cockpit_index._atomic_replace_db  # pyright: ignore[reportPrivateUsage]
    enter_ns = 0
    exit_ns = 0
    entered = False

    def wrapped_backup(src: Path, dst: Path) -> sqlite3.Connection:
        nonlocal enter_ns, entered
        with counter_lock:
            active_val.value += 1
            if active_val.value > max_active_val.value:
                max_active_val.value = active_val.value
            entered = True
        enter_ns = time.perf_counter_ns()
        if entered_ev is not None:
            entered_ev.set()
        if peer_ready_ev is not None:
            peer_ready_ev.wait(timeout=10.0)
        if hold_s > 0:
            time.sleep(hold_s)
        return real_backup(src, dst)

    def wrapped_replace(tmp_p: Path, target_p: Path, *args: Any, **kwargs: Any) -> None:
        nonlocal exit_ns, entered
        try:
            real_replace(tmp_p, target_p, *args, **kwargs)
        finally:
            exit_ns = time.perf_counter_ns()
            if entered:
                with counter_lock:
                    active_val.value -= 1
                    entered = False

    try:
        if wait_for_ev is not None:
            if not wait_for_ev.wait(timeout=10.0):
                raise TimeoutError("timed out waiting for peer to enter critical section")
            if peer_ready_ev is not None:
                peer_ready_ev.set()
        with (
            patch.object(cockpit_index, "_backup_db_to_temp", side_effect=wrapped_backup),
            patch.object(cockpit_index, "_atomic_replace_db", side_effect=wrapped_replace),
        ):
            res = rebuild_index(root, day=date.fromisoformat(day_iso))
        result_q.put(
            {
                "label": label,
                "ok": True,
                "days": [d.isoformat() for d in res.days],
                "enter_ns": enter_ns,
                "exit_ns": exit_ns,
                "pid": os.getpid(),
            }
        )
    except BaseException as exc:
        if entered:
            with counter_lock:
                active_val.value -= 1
                entered = False
        result_q.put(
            {
                "label": label,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "pid": os.getpid(),
            }
        )


def _proc_prune_worker(
    root_str: str,
    date_ref_iso: str,
    entered_ev: Any,
    peer_ready_ev: Any,
    wait_for_ev: Any,
    hold_s: float,
    active_val: Any,
    max_active_val: Any,
    counter_lock: Any,
    result_q: Any,
    label: str,
) -> None:
    """Run ``prune_index_days`` in an isolated process with critical-section probes."""
    root = Path(root_str)
    real_backup = cockpit_index._backup_db_to_temp  # pyright: ignore[reportPrivateUsage]
    real_replace = cockpit_index._atomic_replace_db  # pyright: ignore[reportPrivateUsage]
    enter_ns = 0
    exit_ns = 0
    entered = False

    def wrapped_backup(src: Path, dst: Path) -> sqlite3.Connection:
        nonlocal enter_ns, entered
        with counter_lock:
            active_val.value += 1
            if active_val.value > max_active_val.value:
                max_active_val.value = active_val.value
            entered = True
        enter_ns = time.perf_counter_ns()
        if entered_ev is not None:
            entered_ev.set()
        if peer_ready_ev is not None:
            peer_ready_ev.wait(timeout=10.0)
        if hold_s > 0:
            time.sleep(hold_s)
        return real_backup(src, dst)

    def wrapped_replace(tmp_p: Path, target_p: Path, *args: Any, **kwargs: Any) -> None:
        nonlocal exit_ns, entered
        try:
            real_replace(tmp_p, target_p, *args, **kwargs)
        finally:
            exit_ns = time.perf_counter_ns()
            if entered:
                with counter_lock:
                    active_val.value -= 1
                    entered = False

    try:
        if wait_for_ev is not None:
            if not wait_for_ev.wait(timeout=10.0):
                raise TimeoutError("timed out waiting for peer to enter critical section")
            if peer_ready_ev is not None:
                peer_ready_ev.set()
        with (
            patch.object(cockpit_index, "_backup_db_to_temp", side_effect=wrapped_backup),
            patch.object(cockpit_index, "_atomic_replace_db", side_effect=wrapped_replace),
        ):
            pruned = prune_index_days(root, date_ref=date.fromisoformat(date_ref_iso))
        result_q.put(
            {
                "label": label,
                "ok": True,
                "pruned": pruned,
                "enter_ns": enter_ns,
                "exit_ns": exit_ns,
                "pid": os.getpid(),
            }
        )
    except BaseException as exc:
        if entered:
            with counter_lock:
                active_val.value -= 1
                entered = False
        result_q.put(
            {
                "label": label,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "pid": os.getpid(),
            }
        )


def _proc_barrier_rebuild_worker(
    root_str: str,
    day_isos: list[str],
    barrier: Any,
    result_q: Any,
    label: str,
) -> None:
    """Simultaneously trigger multiple ``rebuild_index`` calls behind a Barrier."""
    root = Path(root_str)
    try:
        barrier.wait(timeout=15.0)
        for day_iso in day_isos:
            rebuild_index(root, day=date.fromisoformat(day_iso))
        result_q.put({"label": label, "ok": True, "days": day_isos, "pid": os.getpid()})
    except BaseException as exc:
        result_q.put(
            {
                "label": label,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "pid": os.getpid(),
            }
        )


def _proc_cleanup_worker(
    root_str: str,
    date_ref_iso: str,
    entered_ev: Any,
    peer_ready_ev: Any,
    wait_for_ev: Any,
    hold_s: float,
    active_val: Any,
    max_active_val: Any,
    counter_lock: Any,
    result_q: Any,
    label: str,
) -> None:
    """Run ``cleanup.run_cleanup`` in an isolated process with mid-cleanup probes."""
    root = Path(root_str)
    real_apply = cleanup._apply_cleanup  # pyright: ignore[reportPrivateUsage]
    real_prune = cleanup._prune_index_days_unlocked  # pyright: ignore[reportPrivateUsage]
    enter_ns = 0
    exit_ns = 0
    entered = False

    def wrapped_apply(*args: Any, **kwargs: Any) -> tuple[list[Path], list[Path]]:
        nonlocal enter_ns, entered
        with counter_lock:
            active_val.value += 1
            if active_val.value > max_active_val.value:
                max_active_val.value = active_val.value
            entered = True
        enter_ns = time.perf_counter_ns()
        out = real_apply(*args, **kwargs)
        # Signal right AFTER expired directories are deleted and BEFORE index prune runs.
        if entered_ev is not None:
            entered_ev.set()
        if peer_ready_ev is not None:
            peer_ready_ev.wait(timeout=10.0)
        if hold_s > 0:
            time.sleep(hold_s)
        return out

    def wrapped_prune(*args: Any, **kwargs: Any) -> list[str]:
        nonlocal exit_ns, entered
        try:
            return real_prune(*args, **kwargs)
        finally:
            exit_ns = time.perf_counter_ns()
            if entered:
                with counter_lock:
                    active_val.value -= 1
                    entered = False

    try:
        if wait_for_ev is not None:
            if not wait_for_ev.wait(timeout=10.0):
                raise TimeoutError("timed out waiting for peer to enter critical section")
            if peer_ready_ev is not None:
                peer_ready_ev.set()
        with (
            patch.object(cleanup, "_apply_cleanup", side_effect=wrapped_apply),
            patch.object(cleanup, "_prune_index_days_unlocked", side_effect=wrapped_prune),
        ):
            res = cleanup.run_cleanup(
                root=root,
                date_ref=date.fromisoformat(date_ref_iso),
                retention=dict(cleanup.DEFAULT_RETENTION_DAYS),
                dry_run=False,
            )
        result_q.put(
            {
                "label": label,
                "ok": True,
                "failed": [str(p) for p in res["failed"]],
                "pruned_index_days": list(res["pruned_index_days"]),
                "enter_ns": enter_ns,
                "exit_ns": exit_ns,
                "pid": os.getpid(),
            }
        )
    except BaseException as exc:
        if entered:
            with counter_lock:
                active_val.value -= 1
                entered = False
        result_q.put(
            {
                "label": label,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "pid": os.getpid(),
            }
        )


def _proc_hold_lock_worker(
    db_path_str: str,
    held_ev: Any,
    release_ev: Any,
    crash: bool,
) -> None:
    """Acquire ``index_write_lock`` in a child process and either release cleanly or crash."""
    with index_write_lock(Path(db_path_str), timeout_s=10.0):
        held_ev.set()
        release_ev.wait(timeout=15.0)
        if crash:
            # Bypass Python finally blocks completely to verify OS-level lock release on crash.
            os._exit(1)


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------


class TestThreadWriteMutex(unittest.TestCase):
    """Intra-process multi-thread serialization for rebuild_index and prune_index_days."""

    def test_two_threads_rebuild_and_prune_serialize_without_lost_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)

            # Turn 2025-01-01 into an expired ghost row and add a new day 2026-09-11 on disk.
            shutil.rmtree(root / "data" / "2025-01-01")
            shutil.rmtree(root / "reports" / "2025-01-01")
            _make_day(root, "2026-09-11")

            a_in_backup = threading.Event()
            b_about_to_lock = threading.Event()
            state_guard = threading.Lock()
            active = 0
            max_active = 0
            intervals: list[tuple[str, int, int]] = []
            errors: list[BaseException] = []
            real_backup = cockpit_index._backup_db_to_temp  # pyright: ignore[reportPrivateUsage]
            real_replace = cockpit_index._atomic_replace_db  # pyright: ignore[reportPrivateUsage]
            tls = threading.local()

            def hooked_backup(src: Path, dst: Path) -> sqlite3.Connection:
                nonlocal active, max_active
                with state_guard:
                    active += 1
                    max_active = max(max_active, active)
                tls.enter_ns = time.perf_counter_ns()
                if getattr(tls, "role", "") == "rebuild":
                    a_in_backup.set()
                    b_about_to_lock.wait(timeout=5.0)
                    time.sleep(0.12)
                return real_backup(src, dst)

            def hooked_replace(tmp_p: Path, target_p: Path, *args: Any, **kwargs: Any) -> None:
                nonlocal active
                try:
                    real_replace(tmp_p, target_p, *args, **kwargs)
                finally:
                    exit_ns = time.perf_counter_ns()
                    with state_guard:
                        active -= 1
                        intervals.append(
                            (str(getattr(tls, "role", "?")), int(tls.enter_ns), exit_ns)
                        )

            def run_rebuild() -> None:
                tls.role = "rebuild"
                try:
                    rebuild_index(root, day=date(2026, 9, 11))
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            def run_prune() -> None:
                tls.role = "prune"
                try:
                    if not a_in_backup.wait(timeout=5.0):
                        raise TimeoutError("rebuild never entered backup")
                    b_about_to_lock.set()
                    pruned = prune_index_days(root, date_ref=date(2026, 12, 20))
                    self.assertEqual(pruned, ["2025-01-01"])
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            with (
                patch.object(cockpit_index, "_backup_db_to_temp", side_effect=hooked_backup),
                patch.object(cockpit_index, "_atomic_replace_db", side_effect=hooked_replace),
            ):
                t_rebuild = threading.Thread(target=run_rebuild)
                t_prune = threading.Thread(target=run_prune)
                t_rebuild.start()
                t_prune.start()
                t_rebuild.join(timeout=15.0)
                t_prune.join(timeout=15.0)

            self.assertEqual(errors, [])
            self.assertEqual(max_active, 1)
            self.assertEqual(len(intervals), 2)
            # First writer must finish replacing before second writer starts backing up.
            ordered = sorted(intervals, key=lambda item: item[1])
            self.assertLessEqual(ordered[0][2], ordered[1][1])

            index_path = cockpit_index_file(root)
            self.assertEqual(_db_days(index_path), ["2026-09-10", "2026-09-11"])
            self.assertEqual(_db_device_days(index_path), ["2026-09-10", "2026-09-11"])
            _assert_healthy_v3_delete_db(self, index_path)

    def test_barrier_multi_thread_rebuilds_and_prune_keep_all_valid_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for ghost in ("2025-01-01", "2025-01-02"):
                _make_day(root, ghost)
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)

            for ghost in ("2025-01-01", "2025-01-02"):
                shutil.rmtree(root / "data" / ghost)
                shutil.rmtree(root / "reports" / ghost)
            new_days = ("2026-09-11", "2026-09-12", "2026-09-13")
            for day_str in new_days:
                _make_day(root, day_str)

            barrier = threading.Barrier(len(new_days) + 1)
            errors: list[BaseException] = []

            def rebuild_worker(day_str: str) -> None:
                try:
                    barrier.wait(timeout=10.0)
                    rebuild_index(root, day=date.fromisoformat(day_str))
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            def prune_worker() -> None:
                try:
                    barrier.wait(timeout=10.0)
                    prune_index_days(root, date_ref=date(2026, 12, 20))
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=rebuild_worker, args=(d,)) for d in new_days]
            threads.append(threading.Thread(target=prune_worker))
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=20.0)

            self.assertEqual(errors, [])
            index_path = cockpit_index_file(root)
            self.assertEqual(
                _db_days(index_path),
                ["2026-09-10", "2026-09-11", "2026-09-12", "2026-09-13"],
            )
            _assert_healthy_v3_delete_db(self, index_path)


class TestCrossProcessWriteMutex(unittest.TestCase):
    """True OS-level cross-process mutex verification using spawned processes."""

    def _run_pair(
        self,
        ctx: Any,
        proc_a: Any,
        proc_b: Any,
        result_q: Any,
    ) -> dict[str, dict[str, Any]]:
        proc_a.start()
        proc_b.start()
        results: dict[str, dict[str, Any]] = {}
        try:
            for _ in range(2):
                item = result_q.get(timeout=25.0)
                results[str(item["label"])] = item
            proc_a.join(timeout=15.0)
            proc_b.join(timeout=15.0)
        finally:
            for proc in (proc_a, proc_b):
                if proc.is_alive():
                    proc.terminate()
                    proc.join(timeout=5.0)
        self.assertEqual(proc_a.exitcode, 0)
        self.assertEqual(proc_b.exitcode, 0)
        for label, item in results.items():
            self.assertTrue(item.get("ok"), f"{label} failed: {item}")
        self.assertNotEqual(results[next(iter(results))]["pid"], os.getpid())
        pids = {item["pid"] for item in results.values()}
        self.assertEqual(len(pids), 2, "must execute in two distinct OS processes")
        return results

    def test_two_processes_rebuild_and_prune_serialize_without_overwrite(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)
            shutil.rmtree(root / "data" / "2025-01-01")
            shutil.rmtree(root / "reports" / "2025-01-01")
            _make_day(root, "2026-09-11")

            a_in_critical = ctx.Event()
            b_ready = ctx.Event()
            active_val = ctx.Value("i", 0)
            max_active_val = ctx.Value("i", 0)
            counter_lock = ctx.Lock()
            result_q = ctx.Queue()

            proc_a = ctx.Process(
                target=_proc_rebuild_worker,
                args=(
                    str(root),
                    "2026-09-11",
                    a_in_critical,
                    b_ready,
                    None,
                    0.2,
                    active_val,
                    max_active_val,
                    counter_lock,
                    result_q,
                    "rebuild",
                ),
            )
            proc_b = ctx.Process(
                target=_proc_prune_worker,
                args=(
                    str(root),
                    "2026-12-20",
                    None,
                    b_ready,
                    a_in_critical,
                    0.0,
                    active_val,
                    max_active_val,
                    counter_lock,
                    result_q,
                    "prune",
                ),
            )
            results = self._run_pair(ctx, proc_a, proc_b, result_q)

            self.assertEqual(max_active_val.value, 1)
            self.assertEqual(active_val.value, 0)
            self.assertEqual(results["prune"]["pruned"], ["2025-01-01"])
            # Process B must wait for Process A to complete replace and drop the OS lock.
            self.assertGreaterEqual(results["prune"]["enter_ns"], results["rebuild"]["exit_ns"])

            index_path = cockpit_index_file(root)
            self.assertEqual(_db_days(index_path), ["2026-09-10", "2026-09-11"])
            self.assertEqual(_db_device_days(index_path), ["2026-09-10", "2026-09-11"])
            _assert_healthy_v3_delete_db(self, index_path)

    def test_two_processes_concurrent_rebuild_preserve_all_days(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)
            for day_str in (
                "2026-09-11",
                "2026-09-12",
                "2026-09-13",
                "2026-09-14",
                "2026-09-15",
                "2026-09-16",
            ):
                _make_day(root, day_str)

            # Part 1: Deterministic overlap where Process B arrives while Process A holds lock.
            a_in_critical = ctx.Event()
            b_ready = ctx.Event()
            active_val = ctx.Value("i", 0)
            max_active_val = ctx.Value("i", 0)
            counter_lock = ctx.Lock()
            result_q = ctx.Queue()
            proc_a = ctx.Process(
                target=_proc_rebuild_worker,
                args=(
                    str(root),
                    "2026-09-11",
                    a_in_critical,
                    b_ready,
                    None,
                    0.2,
                    active_val,
                    max_active_val,
                    counter_lock,
                    result_q,
                    "proc_a",
                ),
            )
            proc_b = ctx.Process(
                target=_proc_rebuild_worker,
                args=(
                    str(root),
                    "2026-09-12",
                    None,
                    b_ready,
                    a_in_critical,
                    0.0,
                    active_val,
                    max_active_val,
                    counter_lock,
                    result_q,
                    "proc_b",
                ),
            )
            results = self._run_pair(ctx, proc_a, proc_b, result_q)
            self.assertEqual(max_active_val.value, 1)
            self.assertEqual(active_val.value, 0)
            self.assertGreaterEqual(results["proc_b"]["enter_ns"], results["proc_a"]["exit_ns"])

            index_path = cockpit_index_file(root)
            self.assertEqual(_db_days(index_path), ["2026-09-10", "2026-09-11", "2026-09-12"])

            # Part 2: Simultaneous Barrier-released multi-day rebuilds from two processes.
            barrier = ctx.Barrier(2)
            race_q = ctx.Queue()
            p1 = ctx.Process(
                target=_proc_barrier_rebuild_worker,
                args=(str(root), ["2026-09-13", "2026-09-15"], barrier, race_q, "race_a"),
            )
            p2 = ctx.Process(
                target=_proc_barrier_rebuild_worker,
                args=(str(root), ["2026-09-14", "2026-09-16"], barrier, race_q, "race_b"),
            )
            self._run_pair(ctx, p1, p2, race_q)

            self.assertEqual(
                _db_days(index_path),
                [
                    "2026-09-10",
                    "2026-09-11",
                    "2026-09-12",
                    "2026-09-13",
                    "2026-09-14",
                    "2026-09-15",
                    "2026-09-16",
                ],
            )
            _assert_healthy_v3_delete_db(self, index_path)

    def test_process_run_cleanup_concurrent_with_rebuild_both_orders(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        for first_op in ("cleanup_first", "rebuild_first"):
            with self.subTest(order=first_op), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                # 2025-01-01: expired data+reports (> 365d)
                # 2026-08-01: expired data (> 90d), retained reports (< 365d)
                # 2026-12-10: retained history in DB
                _make_day(root, "2025-01-01")
                _make_day(root, "2026-08-01")
                _make_day(root, "2026-12-10")
                rebuild_index(root, all_days=True)

                # Add fresh day 2026-12-19 on disk (not yet indexed).
                _make_day(root, "2026-12-19")

                # Age the sidecar lock file past 48h to confirm cleanup never deletes it.
                index_path = cockpit_index_file(root)
                lock_file = index_lock_path(index_path)
                self.assertTrue(lock_file.is_file())
                old_ts = time.time() - 48 * 3600
                os.utime(lock_file, (old_ts, old_ts))

                first_entered = ctx.Event()
                second_ready = ctx.Event()
                active_val = ctx.Value("i", 0)
                max_active_val = ctx.Value("i", 0)
                counter_lock = ctx.Lock()
                result_q = ctx.Queue()

                if first_op == "cleanup_first":
                    proc_a = ctx.Process(
                        target=_proc_cleanup_worker,
                        args=(
                            str(root),
                            "2026-12-20",
                            first_entered,
                            second_ready,
                            None,
                            0.2,
                            active_val,
                            max_active_val,
                            counter_lock,
                            result_q,
                            "cleanup",
                        ),
                    )
                    proc_b = ctx.Process(
                        target=_proc_rebuild_worker,
                        args=(
                            str(root),
                            "2026-12-19",
                            None,
                            second_ready,
                            first_entered,
                            0.0,
                            active_val,
                            max_active_val,
                            counter_lock,
                            result_q,
                            "rebuild",
                        ),
                    )
                else:
                    proc_a = ctx.Process(
                        target=_proc_rebuild_worker,
                        args=(
                            str(root),
                            "2026-12-19",
                            first_entered,
                            second_ready,
                            None,
                            0.2,
                            active_val,
                            max_active_val,
                            counter_lock,
                            result_q,
                            "rebuild",
                        ),
                    )
                    proc_b = ctx.Process(
                        target=_proc_cleanup_worker,
                        args=(
                            str(root),
                            "2026-12-20",
                            None,
                            second_ready,
                            first_entered,
                            0.0,
                            active_val,
                            max_active_val,
                            counter_lock,
                            result_q,
                            "cleanup",
                        ),
                    )

                results = self._run_pair(ctx, proc_a, proc_b, result_q)
                self.assertEqual(max_active_val.value, 1)
                self.assertEqual(active_val.value, 0)
                self.assertEqual(results["cleanup"]["failed"], [])
                self.assertEqual(results["cleanup"]["pruned_index_days"], ["2025-01-01"])

                if first_op == "cleanup_first":
                    self.assertGreaterEqual(
                        results["rebuild"]["enter_ns"], results["cleanup"]["exit_ns"]
                    )
                else:
                    self.assertGreaterEqual(
                        results["cleanup"]["enter_ns"], results["rebuild"]["exit_ns"]
                    )

                # Directory state and SQLite state must be mutually consistent.
                self.assertFalse((root / "data" / "2025-01-01").exists())
                self.assertFalse((root / "reports" / "2025-01-01").exists())
                self.assertFalse((root / "data" / "2026-08-01").exists())
                self.assertTrue((root / "reports" / "2026-08-01").is_dir())
                self.assertTrue((root / "data" / "2026-12-10").is_dir())
                self.assertTrue((root / "data" / "2026-12-19").is_dir())
                self.assertTrue(lock_file.is_file(), "cleanup must never delete sidecar lock file")

                self.assertEqual(
                    _db_days(index_path),
                    ["2026-08-01", "2026-12-10", "2026-12-19"],
                )
                self.assertEqual(
                    _db_device_days(index_path),
                    ["2026-08-01", "2026-12-10", "2026-12-19"],
                )
                conn = sqlite3.connect(str(index_path))
                try:
                    row = conn.execute(
                        "SELECT data_present, reports_present FROM day_index WHERE day = '2026-08-01'"
                    ).fetchone()
                finally:
                    conn.close()
                self.assertEqual(tuple(row), (0, 1))
                _assert_healthy_v3_delete_db(self, index_path)


class TestLockTimeoutAndCrashRecovery(unittest.TestCase):
    """Bounded timeout failure, crash/exception recovery, corruption recovery, and guard rails."""

    def test_lock_timeout_fails_safely_without_modifying_db_or_directories(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)
            _make_day(root, "2026-09-11")

            index_path = cockpit_index_file(root)
            before_hash = _sha256(index_path)

            held_ev = ctx.Event()
            release_ev = ctx.Event()
            holder = ctx.Process(
                target=_proc_hold_lock_worker,
                args=(str(index_path), held_ev, release_ev, False),
            )
            holder.start()
            try:
                self.assertTrue(held_ev.wait(timeout=10.0))

                t0 = time.monotonic()
                with self.assertRaises(IndexLockTimeoutError):
                    rebuild_index(root, day=date(2026, 9, 11), lock_timeout_s=0.25)
                elapsed = time.monotonic() - t0
                self.assertGreaterEqual(elapsed, 0.20)
                self.assertLess(elapsed, 5.0)

                with self.assertRaises(IndexLockTimeoutError):
                    prune_index_days(root, date_ref=date(2026, 12, 20), lock_timeout_s=0.20)

                with self.assertRaises(IndexLockTimeoutError):
                    cleanup.run_cleanup(
                        root=root,
                        date_ref=date(2026, 12, 20),
                        retention=dict(cleanup.DEFAULT_RETENTION_DAYS),
                        dry_run=False,
                        lock_timeout_s=0.20,
                    )

                # CLI entrypoints surface IndexLockTimeoutError as non-zero exit without mutating DB.
                with patch("aion.cockpit.cli.rebuild_index", side_effect=IndexLockTimeoutError("busy")):
                    self.assertEqual(
                        rebuild_main(["--date", "2026-09-11", "--root", str(root)]),
                        2,
                    )
                with patch("aion.cleanup.run_cleanup", side_effect=IndexLockTimeoutError("busy")):
                    self.assertEqual(
                        cleanup.main(["--root", str(root), "--date-ref", "2026-12-20"]),
                        1,
                    )

                # Dry-run cleanup remains read-only and never blocks on the write lock.
                dry = cleanup.run_cleanup(
                    root=root,
                    date_ref=date(2026, 12, 20),
                    retention=dict(cleanup.DEFAULT_RETENTION_DAYS),
                    dry_run=True,
                )
                self.assertEqual(dry["pruned_index_days"], ["2025-01-01"])

                # Live DB and expired directories must be completely untouched after lock timeout.
                self.assertEqual(_sha256(index_path), before_hash)
                self.assertTrue((root / "data" / "2025-01-01").is_dir())
                self.assertTrue((root / "reports" / "2025-01-01").is_dir())
                _assert_healthy_v3_delete_db(self, index_path)
            finally:
                release_ev.set()
                holder.join(timeout=10.0)
                if holder.is_alive():
                    holder.terminate()
                    holder.join(timeout=5.0)

            self.assertEqual(holder.exitcode, 0)
            # Once released, writes succeed immediately.
            rebuild_index(root, day=date(2026, 9, 11), lock_timeout_s=2.0)
            self.assertEqual(_db_days(index_path), ["2025-01-01", "2026-09-10", "2026-09-11"])
            _assert_healthy_v3_delete_db(self, index_path)

    def test_exception_and_hard_process_crash_release_lock_cleanly(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2025-01-01")
            _make_day(root, "2026-09-10")
            rebuild_index(root, all_days=True)
            index_path = cockpit_index_file(root)
            before_hash = _sha256(index_path)

            # 1. In-process exception must release lock and leave DB intact.
            _make_day(root, "2026-09-11")
            with patch.object(cockpit_index, "rebuild_day", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    rebuild_index(root, day=date(2026, 9, 11))
            self.assertEqual(_sha256(index_path), before_hash)
            rebuild_index(root, day=date(2026, 9, 11), lock_timeout_s=2.0)
            self.assertEqual(_db_days(index_path), ["2025-01-01", "2026-09-10", "2026-09-11"])

            # 2. Hard crash (os._exit) in another process must release OS lock automatically.
            held_ev = ctx.Event()
            crash_ev = ctx.Event()
            crasher = ctx.Process(
                target=_proc_hold_lock_worker,
                args=(str(index_path), held_ev, crash_ev, True),
            )
            crasher.start()
            try:
                self.assertTrue(held_ev.wait(timeout=10.0))
                # Confirm lock is genuinely held right before crash.
                with self.assertRaises(IndexLockTimeoutError):
                    rebuild_index(root, day=date(2026, 9, 11), lock_timeout_s=0.1)
                crash_ev.set()
                crasher.join(timeout=10.0)
            finally:
                if crasher.is_alive():
                    crasher.terminate()
                    crasher.join(timeout=5.0)
            self.assertEqual(crasher.exitcode, 1)

            # Sidecar lock file remains on disk; subsequent operations succeed without deleting it.
            lock_file = index_lock_path(index_path)
            self.assertTrue(lock_file.is_file())
            shutil.rmtree(root / "data" / "2025-01-01")
            shutil.rmtree(root / "reports" / "2025-01-01")
            _make_day(root, "2026-09-12")
            rebuild_index(root, day=date(2026, 9, 12), lock_timeout_s=2.0)
            pruned = prune_index_days(root, date_ref=date(2026, 12, 20), lock_timeout_s=2.0)
            self.assertEqual(pruned, ["2025-01-01"])
            self.assertEqual(_db_days(index_path), ["2026-09-10", "2026-09-11", "2026-09-12"])
            _assert_healthy_v3_delete_db(self, index_path)

    def test_prune_corrupt_db_recovers_without_self_deadlock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-09-10")
            _make_day(root, "2026-09-11")
            index_path = cockpit_index_file(root)
            index_path.parent.mkdir(parents=True, exist_ok=True)
            index_path.write_bytes(b"corrupted-not-a-db" * 16)

            pruned = prune_index_days(root, date_ref=date(2026, 12, 20), lock_timeout_s=2.0)
            self.assertEqual(pruned, [])
            self.assertEqual(_db_days(index_path), ["2026-09-10", "2026-09-11"])
            _assert_healthy_v3_delete_db(self, index_path)

    def test_unlocked_helpers_fail_closed_and_same_thread_reentry_fails_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_day(root, "2026-09-10")
            index_path = cockpit_index_file(root)

            with self.assertRaises(IndexLockError):
                _rebuild_index_unlocked(root, day=date(2026, 9, 10), index_path=index_path)

            with self.assertRaises(IndexLockError):
                _prune_index_days_unlocked(
                    root, date_ref=date(2026, 12, 20), index_path=index_path
                )

            # Equivalent unnormalized path resolves to the exact same lock identity.
            alt_path = root / "data" / "." / ".." / "data" / "cockpit.sqlite"
            self.assertEqual(index_lock_path(index_path), index_lock_path(alt_path))
            t0 = time.monotonic()
            with index_write_lock(index_path, timeout_s=5.0):
                with self.assertRaises(IndexLockError) as ctx_err:
                    with index_write_lock(alt_path, timeout_s=5.0):
                        pass  # pragma: no cover
                self.assertNotIsInstance(ctx_err.exception, IndexLockTimeoutError)
            # Re-entry must fail immediately rather than waiting for timeout_s.
            self.assertLess(time.monotonic() - t0, 1.0)


if __name__ == "__main__":
    unittest.main()
