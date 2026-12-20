"""One model request at a time, questions first (LAN-208).

The daily queue pass (``run_assist``) and the Q&A service are two processes under two accounts
that share one model host. Both hold ``<data root>/assist/qa/model.lock`` for the length of
one request. The Q&A service also touches ``waiting`` while a question is in line; the queue
does not start its next item while that marker is fresh, so a question waits for at most the
item already running.

The lock is released by the OS when its process dies, and a marker left behind goes stale.
A lock that cannot be opened at all (permissions) never stops either side: the model host
then simply sees two requests.
"""

from __future__ import annotations

import importlib
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from aion.recovery.lock import ExclusiveFileLock, LockError

MARKER_FRESH_S = 600.0
POLL_S = 0.5


class ChannelBusy(Exception):
    """The turn did not come within the waiting time."""


def qa_dir(root: Path) -> Path:
    return Path(root) / "assist" / "qa"


def _try_lock(path: Path) -> Callable[[], None] | None:
    """A release function, or ``None`` while another process holds the lock. ``OSError`` / ``LockError`` when unusable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        token = ExclusiveFileLock(path).try_acquire()
        return token.release if token is not None else None
    fcntl: Any = importlib.import_module("fcntl")  # POSIX only; development machines
    handle = path.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle.close


class ModelChannel:
    def __init__(self, root: Path, *, sleep: Callable[[float], None] = time.sleep) -> None:
        self._lock = qa_dir(root) / "model.lock"
        self._marker = qa_dir(root) / "waiting"
        self._sleep = sleep

    def announce(self) -> None:
        """A question is in line."""
        try:
            self._marker.parent.mkdir(parents=True, exist_ok=True)
            self._marker.touch()
        except OSError:
            return

    def withdraw(self) -> None:
        try:
            self._marker.unlink(missing_ok=True)
        except OSError:
            return

    def question_waiting(self) -> bool:
        try:
            return time.time() - self._marker.stat().st_mtime < MARKER_FRESH_S
        except OSError:
            return False

    @contextmanager
    def turn(self, *, question: bool, wait_s: float) -> Iterator[None]:
        """Hold the channel for one request. Raises ``ChannelBusy`` after ``wait_s``."""
        release: Callable[[], None] | None = None
        waited = 0.0
        while True:
            if question or not self.question_waiting():
                try:
                    release = _try_lock(self._lock)
                except (OSError, LockError):
                    break
                if release is not None:
                    break
            if waited >= wait_s:
                raise ChannelBusy
            self._sleep(POLL_S)
            waited += POLL_S
        try:
            yield
        finally:
            if release is not None:
                release()
