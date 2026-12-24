"""LAN-262: one answer is worked out at a time.

Working out an answer is almost only Python: files are read and joined, JSON is written. Threads that do that side by
side do not get done sooner, they take the interpreter from each other, and six pages opened at once took ten times
as long as the same requests one after another.

Only the work waits here. Reading a request and sending an answer do not, so a slow client holds nobody up.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Hashable
from concurrent.futures import Future
from typing import Generic, TypeVar

T = TypeVar("T")

# Work that takes longer than this no longer keeps the next one waiting; from then on both run.
PATIENCE_S = 1.0


class Turns(Generic[T]):
    """``run`` works out an answer when it is its turn. First come, first served.

    Requests for the same thing that wait at the same moment share one answer and the place of the first of them. Work
    that has begun is never joined: it may have read a file before the batch wrote it, and an answer is never older
    than the request for it.
    """

    def __init__(self, patience_s: float = PATIENCE_S) -> None:
        self._patience_s = patience_s
        self._lock = threading.Lock()
        self._working: object | None = None
        self._since = 0.0
        self._waiting: dict[Hashable, Future[T]] = {}
        # Whoever finds the turn free still goes to the end of the line. Without it a new request would take the turn
        # before the one that was just woken, and while requests keep coming that one would never get it.
        self._line: deque[threading.Condition] = deque()

    def run(self, key: Hashable, work: Callable[[], T]) -> T:
        with self._lock:
            shared = self._waiting.get(key)
            if shared is None:
                answer = self._waiting[key] = Future()
                me = threading.Condition(self._lock)
                self._line.append(me)
                self._wait(me)
                self._line.popleft()
                self._working, self._since = me, time.monotonic()
                del self._waiting[key]
                self._wake()  # the next one watches the clock from here
        if shared is not None:
            return shared.result()
        try:
            result = work()
        except BaseException as exc:
            answer.set_exception(exc)
            raise
        finally:
            with self._lock:
                if self._working is me:
                    self._working = None
                    self._wake()
        answer.set_result(result)
        return result

    def _wait(self, me: threading.Condition) -> None:
        """Until ``me`` is the first in line and the work before it is done or has taken too long."""
        while True:
            if self._line[0] is not me:
                me.wait()
            elif self._working is None or (left := self._since + self._patience_s - time.monotonic()) <= 0:
                return
            else:
                me.wait(left)

    def _wake(self) -> None:
        if self._line:
            self._line[0].notify()
