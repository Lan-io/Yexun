"""When the daily model pass may start: after the day's nightly batch has finished (LAN-228).

``AI-OM-assist`` starts once a day, after the nightly batch has begun, and waits here until
the batch is over. Only then does it talk to the model host, once. Before LAN-228 the task
ran every 30 minutes from 08:00 to 22:00, which kept the model loaded on the model host all
day (LM Studio unloads a JIT-loaded model only after an idle TTL, 60 minutes by default).

The batch counts as finished for ``day`` when any of these is in the data root's logs:

- ``registration-<day>.log`` (the last stage, in both schedules) has an ``exit=`` line
  after its latest ``start``, or a ``skip=lock`` line (the stage gave up on the lock);
- ``nightly-<day>.log`` (LAN-196 sequential run) has an ``end`` line after its latest
  ``start mode=sequential``.

Read-only: nothing here takes a lock, starts a stage or writes a file.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from aion.recovery.state import parse_wrapper_log, stage_log_path

NIGHTLY_PREFIX = "nightly"


def _stamp(line: str) -> datetime | None:
    if not line.startswith("[") or "]" not in line:
        return None
    try:
        return datetime.strptime(line[1 : line.index("]")], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _read_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    try:
        return [raw.strip() for raw in path.read_text(encoding="utf-8-sig").splitlines()]
    except (OSError, UnicodeError):
        return []


def registration_finished(root: Path, day: str) -> bool:
    """The registration wrapper exited (any code) after its latest start, or skipped on the lock."""
    path = stage_log_path(Path(root), "registration", day)
    if any("skip=lock" in line for line in _read_lines(path)):
        return True
    log = parse_wrapper_log(path)
    if log.missing or log.error or not log.exits:
        return False
    if not log.starts:
        return True
    return max(stamp for stamp, _ in log.exits) >= max(log.starts)


def nightly_finished(root: Path, day: str) -> bool:
    """The latest sequential nightly run of ``day`` wrote its ``end`` line."""
    started: datetime | None = None
    ended = False
    for line in _read_lines(Path(root) / "logs" / f"{NIGHTLY_PREFIX}-{day}.log"):
        stamp = _stamp(line)
        if stamp is None:
            continue
        body = line[line.index("]") + 1 :].strip()
        if body.startswith("start ") and "mode=sequential" in body:
            started, ended = stamp, False
        elif started is not None and body.split()[:1] == ["end"]:
            ended = True
    return ended


def batch_finished(root: Path, day: str) -> bool:
    """True once the nightly batch of ``day`` is over, whichever schedule ran it."""
    return registration_finished(root, day) or nightly_finished(root, day)
