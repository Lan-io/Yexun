"""``scripts/run_assist.py``: the daily model side-commentary pass (LAN-191, LAN-228).

``AI-OM-assist`` starts this once a day after the nightly batch has begun (03:00). It
first waits until that day's batch is over (``aion.assist.schedule.batch_finished``)
and neither the pipeline lock nor the sequential nightly lock is held, for at most
``--wait-minutes``; then it works through the queue once and exits. Outside that one
pass nothing here talks to the model host (LAN-228: the model stays unloaded during
the day; cockpit Q&A still calls it on demand). ``--no-wait`` skips the wait for a
hand-started rerun, still refusing while a nightly lock is held.

Only when ``assist.enabled`` is true. Every run appends one line to
``<data root>/logs/assist-<day>.log``. An unreachable model host is a normal outcome
(exit 0): the work stays queued for the next day's pass.

Exit codes: 0 run finished (any outcome, including offline / busy / disabled / batch
not finished in time); 2 settings, inventory or license error; 1 any other failure.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from aion.assist.client import Transport, urllib_transport
from aion.assist.queue import DEFAULT_BUDGET_S, RunReport, run_once
from aion.assist.schedule import batch_finished
from aion.assist.settings import parse_assist
from aion.assist.usecases import REGISTRY
from aion.config import PROJECT_ROOT, ConfigError, inventory_path, load_settings, resolve_data_root
from aion.inventory import InventoryError, load_inventory
from aion.license import enforce_license
from aion.recovery.lock import ExclusiveFileLock, LockError, nightly_lock_path, pipeline_lock_path

# AI-OM-assist starts at 03:00; the sequential batch starts at 02:30 and its stage limits add
# up to under 3 hours, so a 3-hour wait covers a slow night (fixed schedule: registration 04:15).
DEFAULT_WAIT_MINUTES = 180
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

    moment = now()
    if not assist.enabled:
        _log(root, moment, "outcome=disabled")
        return 0
    if not args.no_wait:
        # The batch day is the day the task started (03:00, same calendar day as the 02:30 batch).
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
            return 0
        moment = now()
    try:
        inventory = load_inventory(inventory_path(settings))
    except InventoryError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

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
        )
    except OSError as exc:
        _log(root, moment, f"outcome=error {type(exc).__name__}")
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    _log(root, moment, report.line())
    return 0
