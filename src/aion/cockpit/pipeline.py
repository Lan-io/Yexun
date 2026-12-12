"""Tonight's pipeline status for the cockpit (LAN-110). Read-only.

Four daily wrappers run in order (basic 02:30, standard 03:30, report 04:00,
registration 04:15). This module tells the cockpit, for the local business day,
which of them finished, which were skipped on the pipeline lock, which failed,
and which have not reached their start time yet.

Completeness comes from ``aion.recovery.state.classify_stage``, the same
artifact check the (undeployed) recovery coordinator uses, in its display-only
``accept_rerun`` mode. On top of that this
module reads the wrapper marker logs for ``skip=lock`` lines, the last exit code
and an open ``start``. Since LAN-186 standard, report and registration wait a
bounded time for a busy lock (``wait=lock`` / ``lock=acquired`` lines) and basic
has a hard time limit (``timeout=stage`` line, exit 5); those markers make a
stage read as waiting, completed after a wait, skipped after the wait ran out,
or stopped at its time limit.

It never takes the pipeline lock, never starts a stage, never writes under the
data root and never touches the cockpit index file in place (``classify_stage``
reads a temporary copy). It is computed per request and never stored in the
index, because the index itself is rebuilt by registration, the last stage,
which may be the one that was skipped.

A demo data root, or a root without ``logs/``, has no pipeline record: the status
is ``unavailable`` and no stage state is made up.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aion.paths import is_demo_root
from aion.recovery.state import (
    DUE_AT,
    LOG_PREFIX,
    STAGES,
    LogParse,
    classify_stage,
    parse_wrapper_log,
    stage_log_path,
)

RUNBOOK = "docs/ops-windows-recovery.md"

# A stage with nothing in its log stays "pending" this long after its start time,
# so a scheduler start a few minutes late is not reported as a missed run.
START_GRACE = timedelta(minutes=10)
# An open ``start`` younger than this reads as running. Each stage takes minutes
# on aiom (basic about 4); an older open start is an interrupted run, which needs
# a person (docs/ops-windows-recovery.md, 手动恢复).
RUNNING_GRACE = timedelta(minutes=60)
# A ``wait=lock`` line with no outcome stays "waiting" for its own ``max=`` plus
# this margin; after that the wrapper was stopped while waiting.
WAIT_GRACE = timedelta(minutes=5)
# run_basic_all.ps1 exits 5 when its hard time limit stops collection (LAN-186).
TIMEOUT_EXIT = 5

COMPLETE = "complete"
PENDING = "pending"
RUNNING = "running"
SKIPPED = "skipped"
FAILED = "failed"
BLOCKED = "blocked"
MISSING = "missing"
AMBIGUOUS = "ambiguous"
WAITING = "waiting"

ALERT_STATES = frozenset({SKIPPED, FAILED, BLOCKED, MISSING, AMBIGUOUS})

_SKIP_MARKER = "] skip=lock"
_WAIT_MARKER = "] wait=lock"
_ACQUIRED_MARKER = "] lock=acquired"
_TIMEOUT_MARKER = "] timeout=stage"


@dataclass(frozen=True)
class SkipMarks:
    count: int
    last_at: datetime | None
    last_reason: str | None


def read_skip_marks(paths: list[Path]) -> SkipMarks:
    """``skip=lock`` lines that the wrappers write before any ``start`` line.

    An unreadable file adds nothing here: ``parse_wrapper_log`` reports the same
    file as unreadable and the stage becomes ambiguous.
    """
    count = 0
    last_at: datetime | None = None
    last_reason: str | None = None
    for path in paths:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        for raw in text.splitlines():
            line = raw.strip()
            if _SKIP_MARKER not in line:
                continue
            count += 1
            stamp = _bracket_stamp(line)
            if stamp is not None and (last_at is None or stamp >= last_at):
                last_at = stamp
                last_reason = _field(line, "reason")
    return SkipMarks(count, last_at, last_reason)


@dataclass(frozen=True)
class LockMarks:
    """``wait=lock`` / ``lock=acquired`` / ``timeout=stage`` lines (LAN-186)."""

    last_wait_at: datetime | None
    last_wait_max: int | None
    last_acquired_at: datetime | None
    last_acquired_waited: int | None
    last_timeout_at: datetime | None


def read_lock_marks(paths: list[Path]) -> LockMarks:
    """The newest wait, lock-acquired and timeout marker lines of one stage."""
    wait_at: datetime | None = None
    wait_max: int | None = None
    acquired_at: datetime | None = None
    acquired_waited: int | None = None
    timeout_at: datetime | None = None
    for path in paths:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        for raw in text.splitlines():
            line = raw.strip()
            stamp = _bracket_stamp(line)
            if stamp is None:
                continue
            if _WAIT_MARKER in line:
                if wait_at is None or stamp >= wait_at:
                    wait_at, wait_max = stamp, _seconds(_field(line, "max"))
            elif _ACQUIRED_MARKER in line:
                if acquired_at is None or stamp >= acquired_at:
                    acquired_at, acquired_waited = stamp, _seconds(_field(line, "waited"))
            elif _TIMEOUT_MARKER in line:
                if timeout_at is None or stamp >= timeout_at:
                    timeout_at = stamp
    return LockMarks(wait_at, wait_max, acquired_at, acquired_waited, timeout_at)


def assemble_pipeline(
    root: Path, *, now: datetime, program_root: Path | None = None
) -> dict[str, Any]:
    """Status of the four stages for the local day of ``now``."""
    day = now.date().isoformat()
    base: dict[str, Any] = {
        "day": day,
        "now": now.replace(microsecond=0).isoformat(),
        "runbook": RUNBOOK,
        "total": len(STAGES),
    }
    unavailable = _unavailable_reason(root)
    if unavailable is not None:
        return {
            **base,
            "available": False,
            "reason": unavailable,
            "level": "unavailable",
            "complete_count": None,
            "stages": [],
        }

    stages = [
        _stage_status(root, day, stage, now=now, program_root=program_root)
        for stage in STAGES
    ]
    complete = sum(1 for row in stages if row["state"] == COMPLETE)
    if complete == len(stages):
        level = "ok"
    elif any(row["state"] in ALERT_STATES for row in stages):
        level = "alert"
    else:
        level = "pending"
    return {
        **base,
        "available": True,
        "reason": None,
        "level": level,
        "complete_count": complete,
        "stages": stages,
    }


def _unavailable_reason(root: Path) -> str | None:
    if is_demo_root(root):
        return "demo_root"
    logs = Path(root) / "logs"
    if not logs.is_dir():
        return "no_logs"
    try:
        os.listdir(logs)
    except OSError:
        return "logs_unreadable"
    return None


def _skip_paths(root: Path, stage: str, day: str, program_root: Path | None) -> list[Path]:
    # The wrappers write skip lines before they resolve the data root: into
    # $env:AION_DATA_ROOT/logs when set, else the program root's logs/.
    paths = [stage_log_path(root, stage, day)]
    if program_root is not None:
        other = Path(program_root) / "logs" / f"{LOG_PREFIX[stage]}-{day}.log"
        if _real(other) != _real(paths[0]):
            paths.append(other)
    return paths


def _stage_status(
    root: Path,
    day: str,
    stage: str,
    *,
    now: datetime,
    program_root: Path | None,
) -> dict[str, Any]:
    log = parse_wrapper_log(stage_log_path(root, stage, day))
    marks_paths = _skip_paths(root, stage, day, program_root)
    skips = read_skip_marks(marks_paths)
    marks = read_lock_marks(marks_paths)
    # accept_rerun: a deliberate manual rerun (runbook step 3) reads as complete
    # once its summary agrees with the last start / exit pair.
    decision = classify_stage(Path(root), day, stage, accept_rerun=True)
    due = datetime.combine(now.date(), DUE_AT[stage])
    state, reason = _decide(
        decision.kind, decision.reason, log, skips, now=now, due=due, marks=marks
    )
    return {
        "stage": stage,
        "due": DUE_AT[stage].strftime("%H:%M"),
        "state": state,
        "reason": reason,
        "started_at": _iso(log.starts[-1]) if log.starts else None,
        "finished_at": _iso(log.exits[-1][0]) if log.exits and log.exits[-1][1] >= 0 else None,
        "exit_code": log.exits[-1][1] if log.exits and log.exits[-1][1] >= 0 else None,
        "skip_count": skips.count,
        "last_skip_at": _iso(skips.last_at) if skips.last_at else None,
        "lock_wait_s": _lock_wait(log, marks),
        "wait_started_at": _iso(marks.last_wait_at)
        if state == WAITING and marks.last_wait_at
        else None,
    }


def _lock_wait(log: LogParse, marks: LockMarks) -> int | None:
    """Seconds the last run waited for the lock, when it had to wait.

    Only a ``lock=acquired`` line written at or before the last ``start`` (and
    after the previous one) belongs to that run.
    """
    if marks.last_acquired_at is None or not log.starts:
        return None
    last_start = log.starts[-1]
    previous = log.starts[-2] if len(log.starts) > 1 else None
    if marks.last_acquired_at > last_start:
        return None
    if previous is not None and marks.last_acquired_at < previous:
        return None
    return marks.last_acquired_waited


def _decide(
    kind: str,
    reason: str,
    log: LogParse,
    skips: SkipMarks,
    *,
    now: datetime,
    due: datetime,
    marks: LockMarks | None = None,
) -> tuple[str, str]:
    """One display state. Order matters: the artifacts win, then the newest log event."""
    marks = marks or LockMarks(None, None, None, None, None)
    if kind == "complete":
        return COMPLETE, reason
    if log.error:
        return AMBIGUOUS, "log_unreadable"
    if len(log.starts) > len(log.exits):
        if now - log.starts[-1] <= RUNNING_GRACE:
            return RUNNING, "start_without_exit"
        return AMBIGUOUS, "start_without_exit"
    last_start = log.starts[-1] if log.starts else None
    wait_at = marks.last_wait_at
    if wait_at is not None and last_start is not None and wait_at < last_start:
        wait_at = None  # that wait belongs to a run that has started since
    skip_at = skips.last_at
    skip_current = bool(skips.count) and (
        last_start is None or (skip_at is not None and skip_at >= last_start)
    )
    if skip_current and wait_at is not None and skip_at is not None and skip_at < wait_at:
        skip_current = False  # a newer run is waiting for the lock
    if skip_current:
        return SKIPPED, skips.last_reason or "skip_lock"
    if wait_at is not None:
        acquired = marks.last_acquired_at
        if acquired is None or acquired < wait_at:
            limit = timedelta(seconds=marks.last_wait_max or 0) + WAIT_GRACE
            if now - wait_at <= limit:
                return WAITING, "lock_wait"
            return AMBIGUOUS, "wait_without_outcome"
        if last_start is None:
            # Got the lock a moment ago; the start line follows once the data
            # root is resolved.
            if now - acquired <= RUNNING_GRACE:
                return RUNNING, "lock_acquired"
            return AMBIGUOUS, "acquired_without_start"
    if log.exits:
        code = log.exits[-1][1]
        if code < 0:
            return AMBIGUOUS, "exit_unreadable"
        if code == TIMEOUT_EXIT and _timed_out(log, marks):
            return FAILED, "timeout"
        if code != 0:
            return FAILED, f"exit_{code}"
    if not log.starts and now < due + START_GRACE:
        return PENDING, "not_due" if now < due else "starting"
    if kind == "blocked":
        return BLOCKED, reason
    if kind == "ambiguous":
        return AMBIGUOUS, reason
    if log.starts:
        # Ran and exited 0, yet the artifacts are not current.
        return AMBIGUOUS, reason
    return MISSING, "not_run"


def _timed_out(log: LogParse, marks: LockMarks) -> bool:
    at = marks.last_timeout_at
    return at is not None and bool(log.starts) and at >= log.starts[-1]


def _seconds(value: str | None) -> int | None:
    if not value:
        return None
    text = value[:-1] if value.endswith("s") else value
    return int(text) if text.isdigit() else None


def _real(path: Path) -> str:
    try:
        return str(path.resolve())
    except OSError:
        return str(path)


def _iso(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat()


def _field(line: str, key: str) -> str | None:
    for part in line.split():
        if part.startswith(key + "="):
            value = part[len(key) + 1 :]
            return value or None
    return None


def _bracket_stamp(line: str) -> datetime | None:
    if not line.startswith("[") or "]" not in line:
        return None
    text = line[1 : line.index("]")].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None
