"""Who is running the daily model pass, and how the last one ended (LAN-237).

``AI-OM-assist`` (aiomsvc) runs once a day at 13:00 and an administrator may start it from the
cockpit. Two files under the data root's ``assist/`` folder, both written by the pass only:

- ``run.lock``: an exclusive file lock (``aion.recovery.lock``) held for the whole process.
  The kernel frees it when the process ends, even after a crash. A second start finds it held and
  leaves, so the scheduled start and a hand start never run at once.
- ``run-state.json``: ``{state, started_at, finished_at, day, outcome, result, reason}``.
  ``state`` is ``running`` or ``finished``. ``result`` is ``success`` | ``skipped`` | ``failed``;
  ``outcome`` is the raw word of the log line; ``reason`` says why (``offline``, ``partial`` ...).

The cockpit's login service (aionweb, read only here) never writes either file: it asks
``lock_held`` by opening the lock file for reading (``CreateFileW``, ``GENERIC_READ``, every share
flag, ``OPEN_EXISTING``). While the pass holds the file open without sharing, that open fails with
``ERROR_SHARING_VIOLATION`` (32); every other error reads as "not running". Nothing in this module
reads the token, talks to the model host or writes anything but these two files.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aion.recovery.lock import ERROR_SHARING_VIOLATION, ExclusiveFileLock, probe_open_error

LOCK_NAME = "run.lock"
STATE_NAME = "run-state.json"
# A state still "running" this long after its start, with the lock free, is a run that died.
STALE_AFTER = timedelta(hours=2)

RUNNING = "running"
FINISHED = "finished"
IDLE = "idle"  # no state file yet: never run

SUCCESS = "success"
SKIPPED = "skipped"
FAILED = "failed"

# Reasons that are not a raw ``RunReport.outcome``.
REASON_PARTIAL = "partial"
REASON_OFFLINE = "offline"
REASON_INTERRUPTED = "interrupted"


class RunToken:
    """What ``acquire_run_lock`` hands out; ``release`` is safe to call twice."""

    def release(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError


RunLock = Callable[[Path], "RunToken | None"]


class _Held(RunToken):
    def __init__(self, lock: ExclusiveFileLock) -> None:
        self._lock = lock

    def release(self) -> None:
        self._lock.release()


class _NoLock(RunToken):
    """Off Windows there is no kernel lock: every start is the only one (tests inject their own)."""

    def release(self) -> None:
        return


def lock_path(root: Path) -> Path:
    return Path(root) / "assist" / LOCK_NAME


def state_path(root: Path) -> Path:
    return Path(root) / "assist" / STATE_NAME


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _parse(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


# The cockpit's status probe opens the lock file for a moment (read only, no sharing with our exclusive
# open), so a start that lands in that moment would find the lock "busy". Ask again briefly before giving up.
ACQUIRE_ATTEMPTS = 5
ACQUIRE_DELAY_S = 0.2


def acquire_with_retry(
    make_lock: Callable[[], ExclusiveFileLock],
    *,
    attempts: int = ACQUIRE_ATTEMPTS,
    delay_s: float = ACQUIRE_DELAY_S,
    sleep: Callable[[float], None] = time.sleep,
) -> RunToken | None:
    """Take the lock, trying again ``attempts`` times, ``delay_s`` apart, while it reads as busy.

    A page probe holds the file only for an instant; a real run holds it for the whole pass, so
    after the last try the lock counts as held by that run (``None``).
    """
    for attempt in range(max(1, attempts)):
        lock = make_lock()
        if lock.try_acquire() is not None:
            return _Held(lock)
        if attempt + 1 < attempts:
            sleep(delay_s)
    return None


def acquire_run_lock(root: Path) -> RunToken | None:
    """The run's lock, or ``None`` when another run holds it. Held until the token is released."""
    if os.name != "nt":
        return _NoLock()
    return acquire_with_retry(lambda: ExclusiveFileLock(lock_path(root)))


def lock_held(root: Path, *, probe: Callable[[Path], int] = probe_open_error) -> bool:
    """True when a run holds ``run.lock``. Opens the file for reading only; never creates or writes it.

    Only ``ERROR_SHARING_VIOLATION`` counts as held. A missing file, access denied, a file that
    opens and any other error read as "not running": the page may then start a run, and the run
    itself still takes the lock, so a wrong guess cannot start two. (Python's ``open`` is no use
    here: on Windows it raises ``PermissionError`` without a ``winerror`` for a sharing violation.)
    """
    return probe(lock_path(root)) == ERROR_SHARING_VIOLATION


def lock_free(root: Path, *, probe: Callable[[Path], int] | None = None) -> bool:
    """True only when ``run.lock`` exists and opens for reading: then no run holds it.

    A held lock (``ERROR_SHARING_VIOLATION``), a missing file, access denied or any other error is
    "cannot tell" (``False``). Off Windows there is no kernel lock to ask, so the answer is ``False``.
    """
    if probe is None:
        if os.name != "nt":
            return False
        probe = probe_open_error
    return probe(lock_path(root)) == 0


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _clean_progress(raw: Any) -> dict[str, int] | None:
    """Validate optional queue progress written while a pass is running (LAN-289)."""
    if not isinstance(raw, dict):
        return None
    keys = ("processed", "total", "done", "failed", "retried")
    out: dict[str, int] = {}
    for key in keys:
        val = raw.get(key)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            return None
        out[key] = val
    if out["processed"] > out["total"]:
        out["processed"] = out["total"]
    return out


def write_running(root: Path, *, started: datetime, progress: dict[str, int] | None = None) -> None:
    _write_json(
        state_path(root),
        {
            "state": RUNNING,
            "started_at": _iso(started),
            "finished_at": None,
            "day": started.date().isoformat(),
            "outcome": None,
            "result": None,
            "reason": None,
            "progress": _clean_progress(progress),
        },
    )


def write_finished(
    root: Path, *, started: datetime, finished: datetime, outcome: str, result: str, reason: str = ""
) -> None:
    _write_json(
        state_path(root),
        {
            "state": FINISHED,
            "started_at": _iso(started),
            "finished_at": _iso(finished),
            "day": started.date().isoformat(),
            "outcome": outcome,
            "result": result,
            "reason": reason,
            "progress": None,
        },
    )


def read_state(root: Path) -> dict[str, Any] | None:
    """The state file as written, or ``None`` when absent or not readable."""
    try:
        data = json.loads(state_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def classify(outcome: str, *, done: int = 0, online: bool | None = None) -> tuple[str, str]:
    """``(result, reason)`` for the raw outcome of one pass.

    ``online`` is the probe made before the pass: ``False`` makes an empty pass a skip, because the
    pass never reached the model host. ``None`` = not probed.
    """
    if outcome == "drained":
        return SUCCESS, ""
    if outcome == "idle":
        return (SKIPPED, REASON_OFFLINE) if online is False else (SUCCESS, "")
    if outcome == "offline":
        return (SUCCESS, REASON_PARTIAL) if done > 0 else (SKIPPED, REASON_OFFLINE)
    if outcome == "offline_skip":
        return SKIPPED, REASON_OFFLINE
    # batch_not_finished, pipeline_busy, qa_busy, budget, stopped:*, disabled
    return SKIPPED, outcome


def describe(
    root: Path, *, running: bool, now: datetime, lock_free: Callable[[], bool] | None = None
) -> dict[str, Any]:
    """What the cockpit shows: ``{state, started_at, finished_at, result, reason, day}``.

    ``running`` is the lock probe. A held lock always means running. A state file that still says
    ``running`` while the lock is not held is a run that died. When ``lock_free`` says the lock file
    opens (asked after the state was read), the run is over: the state is read once more, because a
    run writes ``finished`` before it lets go of the lock; if it still says the same ``running``, the
    run died and counts as failed at once. When the lock cannot be asked (access denied, no file, not
    Windows), the run counts as failed once ``STALE_AFTER`` has passed since its start, and as running
    until then.
    """
    saved = read_state(root) or {}
    state = saved.get("state") if saved.get("state") in (RUNNING, FINISHED) else IDLE
    progress = _clean_progress(saved.get("progress")) if state == RUNNING else None
    view: dict[str, Any] = {
        "state": state,
        "started_at": saved.get("started_at"),
        "finished_at": saved.get("finished_at"),
        "result": saved.get("result"),
        "reason": saved.get("reason"),
        "day": saved.get("day"),
        "progress": progress,
    }
    if running:
        if state != RUNNING:
            # The new run has not written its own state yet: the old result is not current.
            view.update(
                state=RUNNING,
                started_at=None,
                finished_at=None,
                day=None,
                result=None,
                reason=None,
                progress=None,
            )
        return view
    if state == RUNNING:
        if lock_free is not None and lock_free():
            again = read_state(root) or {}
            if again.get("state") == RUNNING and again.get("started_at") == saved.get("started_at"):
                view.update(state=FINISHED, finished_at=None, result=FAILED, reason=REASON_INTERRUPTED, progress=None)
                return view
            if again != saved:  # the run finished, or a new one started, between the two reads
                return describe(root, running=False, now=now)
        started = _parse(saved.get("started_at"))
        if started is None or now - started > STALE_AFTER:
            view.update(state=FINISHED, finished_at=None, result=FAILED, reason=REASON_INTERRUPTED, progress=None)
    return view
