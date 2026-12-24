"""LAN-262: one answer is worked out at a time.

Working out an answer is almost only Python: files are read and joined, JSON is written. Threads that do that side by
side do not get done sooner, they take the interpreter from each other, and six pages opened at once took ten times
as long as the same requests one after another.

Only the work waits here. Reading a request and sending an answer do not, so a slow client holds nobody up.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Hashable
from concurrent.futures import Future
from typing import Generic, TypeVar

T = TypeVar("T")

# Work that takes longer than this no longer keeps the next one waiting; from then on both run.
PATIENCE_S = 1.0


class Turns(Generic[T]):
    """``run`` works out an answer when it is its turn.

    Requests for the same thing that wait at the same moment share one answer. Work that has begun is never joined: it
    may have read a file before the batch wrote it, and an answer is never older than the request for it.
    """

    def __init__(self, patience_s: float = PATIENCE_S) -> None:
        self._patience_s = patience_s
        self._turn = threading.Condition()
        self._working: object | None = None
        self._since = 0.0
        self._waiting: dict[Hashable, Future[T]] = {}

    def run(self, key: Hashable, work: Callable[[], T]) -> T:
        with self._turn:
            shared = self._waiting.get(key)
            if shared is None:
                answer = self._waiting[key] = Future()
        if shared is not None:
            return shared.result()
        me = object()
        with self._turn:
            while self._working is not None:
                left = self._since + self._patience_s - time.monotonic()
                if left <= 0:
                    break
                self._turn.wait(left)
            self._working, self._since = me, time.monotonic()
            del self._waiting[key]
        try:
            result = work()
        except BaseException as exc:
            answer.set_exception(exc)
            raise
        finally:
            with self._turn:
                if self._working is me:
                    self._working = None
                    self._turn.notify()
        answer.set_result(result)
        return result
