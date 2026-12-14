"""``scripts/run_assist.py``: one pass of the daytime model side-commentary task (LAN-191).

Runs only between 08:00 and 22:00 local time (``--force-window`` overrides), only
when ``assist.enabled`` is true, and only while neither the pipeline lock nor the
sequential nightly lock is held. Every run appends one line to
``<data root>/logs/assist-<day>.log``. An unreachable model host is a normal
outcome (exit 0): the work stays queued for the next run.

Exit codes: 0 run finished (any outcome, including offline / busy / disabled);
2 settings, inventory or license error; 1 any other failure.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from aion.assist.client import Transport, urllib_transport
from aion.assist.queue import DEFAULT_BUDGET_S, RunReport, run_once
from aion.assist.settings import parse_assist
from aion.assist.usecases import REGISTRY
from aion.config import PROJECT_ROOT, ConfigError, inventory_path, load_settings, resolve_data_root
from aion.inventory import InventoryError, load_inventory
from aion.license import enforce_license
from aion.recovery.lock import ExclusiveFileLock, LockError, nightly_lock_path, pipeline_lock_path

WINDOW_START_HOUR = 8
WINDOW_END_HOUR = 22


def nightly_locks_busy(program_root: Path = PROJECT_ROOT) -> bool:
    """True while a nightly stage or the sequential nightly run holds its lock.

    Each lock is opened and closed at once: the daytime task never holds a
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


def in_window(now: datetime) -> bool:
    return WINDOW_START_HOUR <= now.hour < WINDOW_END_HOUR


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="One pass of the daytime model side-commentary queue (LAN-191).")
    parser.add_argument("--config", type=Path, default=None, help="settings.yaml (default config/settings.yaml)")
    parser.add_argument("--force-window", action="store_true", help="run outside 08:00-22:00")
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
    if not args.force_window and not in_window(moment):
        _log(root, moment, "outcome=outside_window")
        return 0
    if not assist.enabled:
        _log(root, moment, "outcome=disabled")
        return 0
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
