"""``scripts/run_assist.py``: the daily model side-commentary pass (LAN-191, LAN-228, LAN-237).

``AI-OM-assist`` starts this once a day at 13:00 (LAN-237; an administrator may also start it
from the cockpit). It first takes ``assist/run.lock`` so that the scheduled and the hand start
never run at once; a second one logs ``outcome=already_running`` and leaves the first run's state
alone. It then waits until that day's batch is over (``aion.assist.schedule.batch_finished``)
and neither the pipeline lock nor the sequential nightly lock is held, for at most
``--wait-minutes``; probes the model host; works through the queue once and exits. Outside that
one pass nothing here talks to the model host (LAN-228: the model stays unloaded; cockpit Q&A
still calls it on demand). ``--no-wait`` skips the wait for a hand-started rerun, still refusing
while a nightly lock is held.

Only when ``assist.enabled`` is true. Every run appends one line to
``<data root>/logs/assist-<day>.log`` and leaves ``assist/run-state.json`` for the cockpit
(``aion.assist.runstate``). An unreachable model host is a normal outcome (exit 0, result
"skipped"): the work stays queued for the next pass and nothing is retried the same day.

Exit codes: 0 run finished (any outcome, including offline / busy / disabled / batch
not finished in time / already running); 2 settings, inventory or license error; 1 any other failure.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from aion.assist import runstate
from aion.assist.client import ChatClient, Transport, urllib_transport
from aion.assist.queue import DEFAULT_BUDGET_S, RunReport, run_once
from aion.assist.schedule import batch_finished
from aion.assist.settings import AssistSettings, parse_assist
from aion.assist.usecases import REGISTRY
from aion.config import PROJECT_ROOT, ConfigError, inventory_path, load_settings, resolve_data_root
from aion.inventory import InventoryError, load_inventory
from aion.license import enforce_license
from aion.recovery.lock import ExclusiveFileLock, LockError, nightly_lock_path, pipeline_lock_path

# AI-OM-assist starts at 13:00 (LAN-237), long after the 02:30 batch (its stage limits add up to
# under 3 hours). The wait only covers a hand start made while the batch is still running; the
# task's 2-hour limit holds this wait, the 60-minute queue budget and the last item.
DEFAULT_WAIT_MINUTES = 30
POLL_SECONDS = 60.0


def nightly_locks_busy(program_root: Path = PROJECT_ROOT) -> bool:
    """True while a nightly stage or the sequential nightly run holds its lock.

    Each lock is opened and closed at once: the model task never holds a
    nightly lock while it talks to the model host. Off Windows there are no
    nightly wrappers, so nothing is busy.
    """
    if os.name != "nt":
        return False
    for path in (pipeline_lock_path(program_root), nightly_lock_path(program_root)):
        lock = ExclusiveFileLock(path)
        try:
            token = lock.try_acquire()
        except LockError:
            return True  # cannot tell: treat as busy and try next time
        if token is None:
            return True
        token.release()
    return False


def wait_for_batch(
    root: Path,
    day: str,
    *,
    wait_s: float,
    lock_busy: Callable[[], bool],
    finished: Callable[[Path, str], bool] = batch_finished,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    poll_s: float = POLL_SECONDS,
) -> bool:
    """True once ``day``'s nightly batch is over and no nightly lock is held; False after ``wait_s``.

    Reads logs and probes locks only; sends nothing to the model host while waiting.
    """
    deadline = monotonic() + max(0.0, wait_s)
    while True:
        if finished(root, day) and not lock_busy():
            return True
        left = deadline - monotonic()
        if left <= 0:
            return False
        sleep(min(poll_s, left))


def probe_host(assist: AssistSettings, transport: Transport) -> bool | None:
    """Can the model host be reached? ``None`` when there is nothing to probe (no host, or no token).

    Lists models only (``GET /v1/models``), which never loads a model on the host.
    """
    host = assist.current_host()
    if host is None or host.eval_only:
        return None
    try:
        token = host.read_token()
    except ConfigError:
        return None
    return ChatClient(host, token, transport).probe()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="The daily model side-commentary pass, after the nightly batch (LAN-191, LAN-228)."
    )
    parser.add_argument("--config", type=Path, default=None, help="settings.yaml (default config/settings.yaml)")
    parser.add_argument(
        "--wait-minutes",
        type=int,
        default=DEFAULT_WAIT_MINUTES,
        help="how long to wait for the day's nightly batch to finish before giving up",
    )
    parser.add_argument(
        "--no-wait", action="store_true", help="do not wait for the nightly batch (hand-started rerun)"
    )
    parser.add_argument("--budget-seconds", type=int, default=DEFAULT_BUDGET_S, help="stop starting new items after this")
    return parser


def _log(root: Path, now: datetime, text: str) -> None:
    logs = Path(root) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    line = f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] {text}"
    with (logs / f"assist-{now.date().isoformat()}.log").open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line)


def main(
    argv: list[str] | None = None,
    *,
    now: Callable[[], datetime] = datetime.now,
    lock_busy: Callable[[], bool] = nightly_locks_busy,
    transport: Transport = urllib_transport,
    finished: Callable[[Path, str], bool] = batch_finished,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    run_lock: runstate.RunLock = runstate.acquire_run_lock,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(args.config)
        enforce_license(settings)
        assist = parse_assist(settings.get("assist"), program_root=PROJECT_ROOT)
        root = resolve_data_root(settings)
    except ConfigError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    started = now()
    try:
        token = run_lock(root)
    except LockError as exc:
        _log(root, started, f"outcome=error lock winerror={exc.winerror}")
        return 1
    if token is None:
        # The run that holds the lock owns run-state.json: leave it alone.
        _log(root, started, "outcome=already_running")
        return 0
    try:
        return _pass(
            args, assist, settings, root, started,
            now=now, lock_busy=lock_busy, transport=transport, finished=finished, sleep=sleep, monotonic=monotonic,
        )
    finally:
        token.release()


def _finish(root: Path, started: datetime, finished: datetime, outcome: str, result: str, reason: str = "") -> None:
    try:
        runstate.write_finished(root, started=started, finished=finished, outcome=outcome, result=result, reason=reason)
    except OSError as exc:  # the run itself is over; only the cockpit's note is missing
        print(f"[warn] run-state not written: {type(exc).__name__}", file=sys.stderr)


def _pass(
    args: argparse.Namespace,
    assist: AssistSettings,
    settings: dict[str, Any],
    root: Path,
    started: datetime,
    *,
    now: Callable[[], datetime],
    lock_busy: Callable[[], bool],
    transport: Transport,
    finished: Callable[[Path, str], bool],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> int:
    """Everything after the run lock is taken; writes ``run-state.json`` on every way out."""
    try:
        runstate.write_running(root, started=started)
    except OSError as exc:
        print(f"[warn] run-state not written: {type(exc).__name__}", file=sys.stderr)
    try:
        code, outcome, result, reason = _work(
            args, assist, settings, root, started,
            now=now, lock_busy=lock_busy, transport=transport, finished=finished, sleep=sleep, monotonic=monotonic,
        )
    except Exception as exc:  # noqa: BLE001 - the cockpit must see "failed", not a stuck "running"
        _log(root, started, f"outcome=error {type(exc).__name__}")
        _finish(root, started, now(), "error", runstate.FAILED, type(exc).__name__)
        raise
    _finish(root, started, now(), outcome, result, reason)
    return code


def _work(
    args: argparse.Namespace,
    assist: AssistSettings,
    settings: dict[str, Any],
    root: Path,
    started: datetime,
    *,
    now: Callable[[], datetime],
    lock_busy: Callable[[], bool],
    transport: Transport,
    finished: Callable[[Path, str], bool],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> tuple[int, str, str, str]:
    """``(exit code, outcome, result, reason)``."""
    moment = started
    if not assist.enabled:
        _log(root, moment, "outcome=disabled")
        return 0, "disabled", runstate.SKIPPED, "disabled"
    if not args.no_wait:
        # The batch day is the day the pass started (the 02:30 batch of the same calendar day).
        day = moment.date().isoformat()
        ready = wait_for_batch(
            root,
            day,
            wait_s=max(0, args.wait_minutes) * 60.0,
            lock_busy=lock_busy,
            finished=finished,
            sleep=sleep,
            monotonic=monotonic,
        )
        if not ready:
            _log(root, now(), f"outcome=batch_not_finished day={day} waited={max(0, args.wait_minutes)}m")
            return 0, "batch_not_finished", runstate.SKIPPED, "batch_not_finished"
        moment = now()
    try:
        inventory = load_inventory(inventory_path(settings))
    except InventoryError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2, "error", runstate.FAILED, "inventory"

    # LAN-237: ask the host first. Offline = a normal skip; the queue is still filled below and kept.
    online = probe_host(assist, transport)

    def _progress(snapshot: dict[str, int]) -> None:
        try:
            runstate.write_running(root, started=started, progress=snapshot)
        except OSError as exc:  # never stop model work over a transient state-file write error
            print(f"[warn] run-state progress not written: {type(exc).__name__}", file=sys.stderr)

    try:
        report: RunReport = run_once(
            root,
            assist,
            inventory,
            REGISTRY,
            now=moment,
            lock_busy=lock_busy,
            transport=transport,
            budget_s=max(0, args.budget_seconds),
            on_progress=_progress,
        )
    except OSError as exc:
        _log(root, moment, f"outcome=error {type(exc).__name__}")
        print(f"[error] {exc}", file=sys.stderr)
        return 1, "error", runstate.FAILED, type(exc).__name__
    _log(root, moment, report.line() + ("" if online is not False else " probe=offline"))
    outcome = report.outcome
    if online is False and outcome == "idle":
        outcome = "offline_skip"
    result, reason = runstate.classify(outcome, done=report.done, online=online)
    return 0, outcome, result, reason
