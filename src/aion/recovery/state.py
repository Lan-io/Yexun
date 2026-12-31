"""Classify one business day's pipeline artifacts.

Collection completeness follows the on-disk summary, not the exit code alone.
A batch with ``exit=1`` and matching device counts is complete and must not
be collected again. An open start, meta without a summary, a second collection
start, or a summary that disagrees with the log is ambiguous: a person decides,
nothing runs ``--all`` over that day. A stage log that exists but
cannot be read is ambiguous too, never an empty log: a stale summary must not
masquerade as a finished run.

Report and registration may be stale after an earlier exit. One later repair
is judged complete only when every previous start already has an exit. A second
stale repair, or any start that is still open, is not.

``accept_rerun=True`` is for display only (the cockpit pipeline status, LAN-110).
A person who reran a failed collection stage on purpose leaves two closed starts
in the log; that mode judges such a log by its last start / exit pair, which the
summary must still agree with (``finished_at`` not before that start). The
strict default cannot tell whether the first run half-wrote, so it stays ambiguous.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import threading
import time as _time
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any

STAGES: tuple[str, ...] = ("basic", "standard", "report", "registration")

_DAY_INDEX_CACHE_LOCK = threading.Lock()
_DAY_INDEX_CACHE_MAX = 128
_DAY_INDEX_CACHE: dict[
    tuple[str, str], tuple[tuple[Any, ...], dict[str, Any] | None]
] = {}


def clear_day_index_cache() -> None:
    """Clear the cached ``day_index`` rows (for tests or manual invalidation)."""
    with _DAY_INDEX_CACHE_LOCK:
        _DAY_INDEX_CACHE.clear()

# Task Scheduler start times of the four daily wrappers (docs/ops-windows-*-schedule.md).
# The cockpit pipeline status reads this table.
DUE_AT: dict[str, time] = {
    "basic": time(2, 30),
    "standard": time(3, 30),
    "report": time(4, 0),
    "registration": time(4, 15),
}

LOG_PREFIX: dict[str, str] = {
    "basic": "basic-all",
    "standard": "standard-all",
    "report": "report-daily",
    "registration": "registration",
}

_PROFILES = ("basic", "standard")


@dataclass(frozen=True)
class Decision:
    kind: str
    reason: str


@dataclass(frozen=True)
class LogParse:
    starts: tuple[datetime, ...]
    exits: tuple[tuple[datetime, int], ...]
    missing: bool
    error: bool = False


def classify_stage(
    root: Path, day: str, stage: str, *, accept_rerun: bool = False
) -> Decision:
    if stage in _PROFILES:
        return _classify_collection(root, day, stage, accept_rerun=accept_rerun)
    if stage == "report":
        return _classify_report(root, day, accept_rerun=accept_rerun)
    if stage == "registration":
        return _classify_registration(root, day, accept_rerun=accept_rerun)
    return Decision("ambiguous", "unknown_stage")


def stage_log_path(root: Path, stage: str, day: str) -> Path:
    return Path(root) / "logs" / f"{LOG_PREFIX[stage]}-{day}.log"


def recovery_log_path(root: Path, day: str) -> Path:
    return Path(root) / "logs" / f"recovery-{day}.log"


def recovery_stage_log_path(root: Path, stage: str, day: str) -> Path:
    """Recovery-run stdout/stderr log. Kept out of the wrapper marker log."""
    return Path(root) / "logs" / f"recovery-{stage}-{day}.log"


def parse_wrapper_log(path: Path) -> LogParse:
    if not path.is_file():
        return LogParse((), (), True)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        # The file exists but cannot be read. That is a read error, not an
        # empty log: callers must fail closed instead of judging the day from
        # a summary that may be stale or half-written.
        return LogParse((), (), False, error=True)
    starts: list[datetime] = []
    exits: list[tuple[datetime, int]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if "] start " in line or line.endswith("] start"):
            stamp = _bracket_stamp(line)
            if stamp is None:
                continue
            starts.append(stamp)
            continue
        marker = "] exit="
        if marker in line:
            stamp = _bracket_stamp(line)
            code_text = line.split("exit=", 1)[1].strip()
            if stamp is None or not code_text.isdigit():
                exits.append((datetime.min, -1))
                continue
            exits.append((stamp, int(code_text)))
    return LogParse(tuple(starts), tuple(exits), False)


def _classify_collection(
    root: Path, day: str, profile: str, *, accept_rerun: bool = False
) -> Decision:
    log = parse_wrapper_log(stage_log_path(root, profile, day))
    if log.error:
        return Decision("ambiguous", "log_unreadable")
    if accept_rerun and len(log.starts) > 1 and _pairing(log, strict_single=False) is None:
        log = LogParse(log.starts[-1:], log.exits[-1:], False)
    problem = _pairing(log, strict_single=True)
    if problem:
        return Decision("ambiguous", problem)
    summary_path = root / "data" / day / f"summary_{profile}.json"
    if summary_path.is_file():
        payload = _load_json(summary_path)
        if not isinstance(payload, dict):
            return Decision("ambiguous", "summary_unreadable")
        reason = _summary_problem(payload, profile, day)
        if reason:
            return Decision("ambiguous", reason)
        if log.starts:
            agree = _exit_agrees(log, payload)
            if agree:
                return Decision("ambiguous", agree)
        return Decision("complete", "batch_complete")
    if _has_meta(root, day, profile):
        return Decision("ambiguous", "meta_without_summary")
    if log.starts:
        return Decision("ambiguous", "finished_without_summary")
    return Decision("not_started", "no_batch")


def _classify_report(root: Path, day: str, *, accept_rerun: bool = False) -> Decision:
    basic = _classify_collection(root, day, "basic", accept_rerun=accept_rerun)
    standard = _classify_collection(root, day, "standard", accept_rerun=accept_rerun)
    if basic.kind == "ambiguous" or standard.kind == "ambiguous":
        return Decision("blocked", "collection_ambiguous")
    if basic.kind != "complete" or standard.kind != "complete":
        return Decision("blocked", "collection_incomplete")
    log = parse_wrapper_log(stage_log_path(root, "report", day))
    if log.error:
        return Decision("ambiguous", "log_unreadable")
    problem = _pairing(log, strict_single=False)
    if problem:
        return Decision("ambiguous", problem)
    fresh = _report_fresh(root, day)
    if fresh is None:
        if len(log.starts) >= 2:
            return Decision("ambiguous", "duplicate_start")
        return Decision("not_started", "report_not_current")
    if log.starts:
        last = log.exits[-1]
        if last[1] != 0:
            return Decision("ambiguous", "exit_summary_conflict")
        if fresh < log.starts[-1]:
            return Decision("ambiguous", "finished_before_start")
    return Decision("complete", "report_current")


def _classify_registration(
    root: Path, day: str, *, accept_rerun: bool = False
) -> Decision:
    report = _classify_report(root, day, accept_rerun=accept_rerun)
    if report.kind == "ambiguous":
        return Decision("blocked", "report_ambiguous")
    if report.kind != "complete":
        return Decision("blocked", "report_incomplete")
    log = parse_wrapper_log(stage_log_path(root, "registration", day))
    if log.error:
        return Decision("ambiguous", "log_unreadable")
    problem = _pairing(log, strict_single=False)
    if problem:
        return Decision("ambiguous", problem)
    status, rebuilt = _registration_status(root, day)
    if status == "unreadable":
        return Decision("ambiguous", "index_unreadable")
    if status == "current":
        if log.starts:
            last = log.exits[-1]
            if last[1] != 0:
                return Decision("ambiguous", "exit_summary_conflict")
            if rebuilt is None or rebuilt < log.starts[-1]:
                return Decision("ambiguous", "finished_before_start")
        return Decision("complete", "registration_current")
    if len(log.starts) >= 2:
        return Decision("ambiguous", "duplicate_start")
    if status == "mismatch":
        return Decision("ambiguous", "registration_partial")
    return Decision("not_started", "registration_not_current")


def _pairing(log: LogParse, *, strict_single: bool) -> str | None:
    if len(log.starts) > len(log.exits):
        return "start_without_exit"
    if len(log.exits) > len(log.starts):
        return "exit_without_start"
    if any(code < 0 for _, code in log.exits):
        return "exit_unreadable"
    if strict_single and len(log.starts) > 1:
        return "duplicate_start"
    return None


def _summary_problem(payload: dict[str, Any], profile: str, day: str) -> str | None:
    if payload.get("profile") != profile:
        return "summary_profile"
    if payload.get("mode") != "all":
        return "summary_mode"
    if payload.get("fail_fast") is not False:
        return "summary_fail_fast"
    if payload.get("collection_date") != day:
        return "summary_date"
    eligible = _int_field(payload, "eligible_count")
    attempted = _int_field(payload, "attempted_count")
    succeeded = _int_field(payload, "succeeded_count")
    failed = _int_field(payload, "failed_count")
    skipped = _int_field(payload, "skipped_count")
    not_attempted = _int_field(payload, "not_attempted_count")
    counts = (eligible, attempted, succeeded, failed, skipped, not_attempted)
    if any(item is None or item < 0 for item in counts):
        return "summary_counts"
    assert eligible is not None and attempted is not None
    assert succeeded is not None and failed is not None
    assert skipped is not None and not_attempted is not None
    if attempted != eligible or not_attempted != 0:
        return "summary_partial"
    if succeeded + failed != attempted:
        return "summary_counts"
    devices = payload.get("devices")
    if not isinstance(devices, list) or len(devices) != attempted + skipped:
        return "summary_devices"
    ok_rows = 0
    fail_rows = 0
    skipped_rows = 0
    for row in devices:
        if not isinstance(row, dict):
            return "summary_devices"
        status = row.get("status")
        if status == "ok":
            ok_rows += 1
        elif status == "fail":
            fail_rows += 1
        elif status == "skipped":
            skipped_rows += 1
        else:
            return "summary_devices"
    if ok_rows != succeeded or fail_rows != failed or skipped_rows != skipped:
        return "summary_devices"
    if _parse_ts(payload.get("started_at")) is None:
        return "summary_timestamps"
    if _parse_ts(payload.get("finished_at")) is None:
        return "summary_timestamps"
    return None


def _exit_agrees(log: LogParse, payload: dict[str, Any]) -> str | None:
    finished = _parse_ts(payload.get("finished_at"))
    assert finished is not None
    start = log.starts[-1]
    exit_at, code = log.exits[-1]
    if exit_at < start or finished < start:
        return "finished_before_start"
    failed = _int_field(payload, "failed_count")
    success = payload.get("success")
    if code == 0:
        if failed != 0 or success is not True:
            return "exit_summary_conflict"
        return None
    if code == 1:
        if failed is None or failed <= 0 or success is not False:
            return "exit_summary_conflict"
        return None
    return "exit_summary_conflict"


def _report_fresh(root: Path, day: str) -> datetime | None:
    """Return the report timestamp when the report matches both summaries."""
    analysis_path = root / "reports" / day / "analysis.json"
    html_path = root / "reports" / day / "daily_inspection.html"
    if not analysis_path.is_file() or not html_path.is_file():
        return None
    payload = _load_json(analysis_path)
    if not isinstance(payload, dict) or payload.get("date") != day:
        return None
    profiles = payload.get("profiles")
    if not isinstance(profiles, dict):
        return None
    finished: list[datetime] = []
    for name in _PROFILES:
        block = profiles.get(name)
        if not isinstance(block, dict):
            return None
        if block.get("present") is not True or block.get("incomplete") is not False:
            return None
        stamp = _parse_ts(block.get("finished_at"))
        summary = _load_json(root / "data" / day / f"summary_{name}.json")
        if stamp is None or not isinstance(summary, dict):
            return None
        summary_finished = _parse_ts(summary.get("finished_at"))
        if summary_finished is None or stamp != summary_finished:
            return None
        finished.append(summary_finished)
    latest = max(finished)
    generated = _parse_ts(payload.get("generated_at"))
    if generated is None or generated < latest:
        return None
    if _mtime(analysis_path) < latest or _mtime(html_path) < latest:
        return None
    return generated


def _registration_status(root: Path, day: str) -> tuple[str, datetime | None]:
    xlsx_path = root / "reports" / day / "registration.xlsx"
    row = _read_day_index(root, day)
    if isinstance(row, dict) and row.get("error"):
        return "unreadable", None
    rebuilt = _registration_current(root, day, row=row)
    if rebuilt is not None:
        return "current", rebuilt
    if not xlsx_path.is_file() and row is None:
        return "missing", None
    return "mismatch", None


def _registration_current(
    root: Path, day: str, *, row: dict[str, Any] | None = None
) -> datetime | None:
    analysis_path = root / "reports" / day / "analysis.json"
    xlsx_path = root / "reports" / day / "registration.xlsx"
    if not analysis_path.is_file() or not xlsx_path.is_file():
        return None
    try:
        if xlsx_path.stat().st_size <= 0:
            return None
        if _mtime(xlsx_path) < _mtime(analysis_path):
            return None
    except OSError:
        return None
    generated = _report_fresh(root, day)
    if generated is None:
        return None
    if not isinstance(row, dict):
        return None
    if row.get("error"):
        return None
    if int(row.get("has_analysis_json") or 0) != 1:
        return None
    if int(row.get("has_daily_inspection_html") or 0) != 1:
        return None
    if int(row.get("has_registration_xlsx") or 0) != 1:
        return None
    rebuilt = _parse_ts(row.get("rebuilt_at"))
    if rebuilt is None or rebuilt < generated:
        return None
    for profile in _PROFILES:
        summary = _load_json(root / "data" / day / f"summary_{profile}.json")
        if not isinstance(summary, dict):
            return None
        for summary_key, index_key in (
            ("eligible_count", f"{profile}_eligible"),
            ("attempted_count", f"{profile}_attempted"),
            ("succeeded_count", f"{profile}_succeeded"),
            ("failed_count", f"{profile}_failed"),
        ):
            left = _int_field(summary, summary_key)
            right = row.get(index_key)
            if left is None or right != left:
                return None
    return rebuilt


_DAY_INDEX_SQL = """
SELECT has_analysis_json, has_daily_inspection_html,
       has_registration_xlsx, rebuilt_at,
       basic_eligible, basic_attempted, basic_succeeded, basic_failed,
       standard_eligible, standard_attempted,
       standard_succeeded, standard_failed
FROM day_index WHERE day = ?
"""


def _db_fingerprint(source: Path) -> tuple[tuple[Any, ...], bool] | None:
    wal_path = Path(f"{source}-wal")
    for attempt in range(3):
        try:
            st = source.stat()
            with source.open("rb") as fh:
                header = fh.read(100)
        except FileNotFoundError:
            return None
        except PermissionError:
            if attempt == 2:
                raise
            _time.sleep(0.02)
            continue
        wal_fp: tuple[int, int, bytes] | None = None
        try:
            wal_st = wal_path.stat()
            with wal_path.open("rb") as fh:
                wal_head = fh.read(32)
            wal_fp = (wal_st.st_mtime_ns, wal_st.st_size, wal_head)
        except FileNotFoundError:
            wal_fp = None
        except PermissionError:
            if attempt == 2:
                raise
            _time.sleep(0.02)
            continue
        is_wal = (wal_fp is not None) or (
            len(header) >= 20 and header[18:20] == b"\x02\x02"
        )
        return (st.st_mtime_ns, st.st_size, st.st_ino, header, wal_fp), is_wal
    raise AssertionError("unreachable")


def _is_transient_read_error(exc: BaseException) -> bool:
    if isinstance(exc, PermissionError):
        return True
    if isinstance(exc, sqlite3.OperationalError):
        msg = str(exc).lower()
        return "locked" in msg or "busy" in msg
    return False


def _query_day_index_direct(source: Path, day: str) -> dict[str, Any] | None:
    for attempt in range(3):
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.row_factory = sqlite3.Row
            found = conn.execute(_DAY_INDEX_SQL, (day,)).fetchone()
            if found is None:
                return None
            return {key: found[key] for key in found.keys()}
        except (PermissionError, sqlite3.OperationalError) as exc:
            if not _is_transient_read_error(exc) or attempt == 2:
                raise
            _time.sleep(0.02)
        finally:
            if conn is not None:
                conn.close()
    return None


def _query_day_index_wal_copy(source: Path, day: str) -> dict[str, Any] | None:
    """Copy a WAL-mode DB before reading so the live directory gains no sidecar."""
    with tempfile.TemporaryDirectory(prefix="aion-index-") as tmp:
        dest = Path(tmp) / "cockpit.sqlite"
        shutil.copy2(source, dest)
        wal = Path(str(source) + "-wal")
        if wal.is_file():
            shutil.copy2(wal, Path(str(dest) + "-wal"))
        conn = sqlite3.connect(dest)
        try:
            conn.row_factory = sqlite3.Row
            found = conn.execute(_DAY_INDEX_SQL, (day,)).fetchone()
        finally:
            conn.close()
    if found is None:
        return None
    return {key: found[key] for key in found.keys()}


def _read_day_index(root: Path, day: str) -> dict[str, Any] | None:
    """Read one ``day_index`` row without copying DELETE-mode DBs on every request.

    DELETE-mode indexes are queried directly via ``?mode=ro`` and cached by
    ``(mtime_ns, size, ino, header, wal_fp)``. WAL-mode indexes fall back to a
    temp copy on cache miss so the live directory never gains a ``-shm`` sidecar.
    Read/SQLite errors are never cached.
    """
    source = root / "data" / "cockpit.sqlite"
    try:
        cache_key = (str(source.resolve()), day)
    except OSError:
        return {"error": "index_unreadable"}
    if not source.is_file():
        with _DAY_INDEX_CACHE_LOCK:
            _DAY_INDEX_CACHE.pop(cache_key, None)
        return None

    for attempt in range(3):
        try:
            fp_info = _db_fingerprint(source)
        except OSError:
            with _DAY_INDEX_CACHE_LOCK:
                _DAY_INDEX_CACHE.pop(cache_key, None)
            return {"error": "index_unreadable"}
        if fp_info is None:
            with _DAY_INDEX_CACHE_LOCK:
                _DAY_INDEX_CACHE.pop(cache_key, None)
            return None
        fp, is_wal = fp_info

        with _DAY_INDEX_CACHE_LOCK:
            cached = _DAY_INDEX_CACHE.get(cache_key)
            if cached is not None and cached[0] == fp:
                cached_row = cached[1]
                return dict(cached_row) if cached_row is not None else None

        try:
            result = (
                _query_day_index_wal_copy(source, day)
                if is_wal
                else _query_day_index_direct(source, day)
            )
        except (OSError, sqlite3.Error):
            with _DAY_INDEX_CACHE_LOCK:
                _DAY_INDEX_CACHE.pop(cache_key, None)
            return {"error": "index_unreadable"}

        try:
            fp_after = _db_fingerprint(source)
        except OSError:
            fp_after = None
        if fp_after is not None and fp_after[0] == fp:
            with _DAY_INDEX_CACHE_LOCK:
                if len(_DAY_INDEX_CACHE) >= _DAY_INDEX_CACHE_MAX and cache_key not in _DAY_INDEX_CACHE:
                    oldest = next(iter(_DAY_INDEX_CACHE))
                    _DAY_INDEX_CACHE.pop(oldest, None)
                _DAY_INDEX_CACHE[cache_key] = (
                    fp,
                    dict(result) if result is not None else None,
                )
            return dict(result) if result is not None else None
        if attempt < 2:
            _time.sleep(0.02)

    with _DAY_INDEX_CACHE_LOCK:
        _DAY_INDEX_CACHE.pop(cache_key, None)
    return {"error": "index_unreadable"}


def _has_meta(root: Path, day: str, profile: str) -> bool:
    day_dir = root / "data" / day
    if not day_dir.is_dir():
        return False
    name = f"meta_{profile}.json"
    try:
        children = list(day_dir.iterdir())
    except OSError:
        return False
    for child in children:
        if child.is_dir() and (child / name).is_file():
            return True
    return False


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None


def _int_field(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime).replace(microsecond=0)


def _bracket_stamp(line: str) -> datetime | None:
    if not line.startswith("[") or "]" not in line:
        return None
    return _parse_ts(line[1 : line.index("]")])
