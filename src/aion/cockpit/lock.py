"""Cross-process and cross-thread exclusive write lock for ``cockpit.sqlite``.

All writers (``rebuild_index``, ``prune_index_days``, ``run_cleanup``) serialize
through a stable sidecar lock file keyed by the database's canonical absolute
path. The database file itself is never locked directly because writers replace
it atomically via ``os.replace``.

Two layers cooperate:
1. An in-process ``threading.Lock`` keyed by normalized canonical DB path
   serializes threads inside the same process and detects accidental same-thread
   re-entry immediately.
2. An OS-level non-blocking file lock on ``.<db_name>.lock`` serializes across
   independent processes and is automatically released by the OS kernel if a
   process crashes or exits abnormally:
   - POSIX (Linux / macOS): ``fcntl.flock(fd, LOCK_EX | LOCK_NB)``
   - Windows: ``msvcrt.locking(fd, LK_NBLCK, 1)`` on byte offset 0

The sidecar lock file is kept 0-byte and is never unlinked on release so every
process contends on the exact same inode / file object.
"""

from __future__ import annotations

import errno
import importlib
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DEFAULT_INDEX_LOCK_TIMEOUT_S = 30.0
DEFAULT_INDEX_LOCK_POLL_S = 0.05

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCK_OWNERS: dict[str, int] = {}


class IndexLockError(OSError):
    """Raised when the cockpit index write lock cannot be acquired or is misused."""


class IndexLockTimeoutError(IndexLockError, TimeoutError):
    """Raised when waiting for the cockpit index write lock exceeds its bounded timeout."""


def canonical_db_path(db_path: Path) -> Path:
    """Return the canonical absolute path of a database file."""
    return Path(db_path).resolve()


def index_lock_path(db_path: Path) -> Path:
    """Return the stable sidecar lock file path for ``db_path``."""
    resolved = canonical_db_path(db_path)
    return resolved.parent / f".{resolved.name}.lock"


def _lock_key(db_path: Path) -> str:
    return os.path.normcase(str(canonical_db_path(db_path)))


def _get_thread_lock(key: str) -> threading.Lock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[key] = lock
        return lock


def is_index_lock_held_by_current_thread(db_path: Path) -> bool:
    """Return True if the current thread currently holds the write lock for ``db_path``."""
    key = _lock_key(db_path)
    tid = threading.get_ident()
    with _THREAD_LOCKS_GUARD:
        return _THREAD_LOCK_OWNERS.get(key) == tid


def assert_index_lock_held(db_path: Path) -> None:
    """Fail closed if an internal unlocked write helper is invoked without holding the lock."""
    if not is_index_lock_held_by_current_thread(db_path):
        raise IndexLockError(
            f"Cockpit index write lock must be held before modifying {canonical_db_path(db_path)}"
        )


def _is_os_lock_busy(exc: OSError) -> bool:
    if isinstance(exc, BlockingIOError):
        return True
    if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
        return True
    ewouldblock = getattr(errno, "EWOULDBLOCK", None)
    if ewouldblock is not None and exc.errno == ewouldblock:
        return True
    winerr = getattr(exc, "winerror", None)
    if winerr in (32, 33):  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
        return True
    return False


def _open_lock_fd(lock_file: Path) -> int:
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR
    o_cloexec = getattr(os, "O_CLOEXEC", 0)
    if o_cloexec:
        flags |= o_cloexec
    return os.open(str(lock_file), flags, 0o666)


def _try_acquire_os_lock(fd: int) -> bool:
    if os.name == "nt":
        msvcrt_mod: Any = importlib.import_module("msvcrt")
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt_mod.locking(fd, msvcrt_mod.LK_NBLCK, 1)
            return True
        except OSError as exc:
            if _is_os_lock_busy(exc):
                return False
            raise
    fcntl_mod: Any = importlib.import_module("fcntl")  # POSIX only
    try:
        fcntl_mod.flock(fd, fcntl_mod.LOCK_EX | fcntl_mod.LOCK_NB)
        return True
    except OSError as exc:
        if _is_os_lock_busy(exc):
            return False
        raise


def _release_os_lock(fd: int) -> None:
    try:
        if os.name == "nt":
            msvcrt_mod: Any = importlib.import_module("msvcrt")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt_mod.locking(fd, msvcrt_mod.LK_UNLCK, 1)
        else:
            fcntl_mod: Any = importlib.import_module("fcntl")  # POSIX only
            fcntl_mod.flock(fd, fcntl_mod.LOCK_UN)
    except OSError:
        pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


@contextmanager
def index_write_lock(
    db_path: Path,
    *,
    timeout_s: float = DEFAULT_INDEX_LOCK_TIMEOUT_S,
    poll_interval_s: float = DEFAULT_INDEX_LOCK_POLL_S,
) -> Iterator[Path]:
    """Acquire exclusive thread + process write lock for ``db_path``.

    Raises:
        ValueError: If ``timeout_s < 0`` or ``poll_interval_s <= 0``.
        IndexLockError: If the current thread attempts re-entrant acquisition.
        IndexLockTimeoutError: If the lock cannot be acquired within ``timeout_s``.
        OSError: If the sidecar lock file cannot be opened (e.g. read-only directory).
    """
    if timeout_s < 0:
        raise ValueError(f"timeout_s must be >= 0, got {timeout_s!r}")
    if poll_interval_s <= 0:
        raise ValueError(f"poll_interval_s must be > 0, got {poll_interval_s!r}")

    resolved = canonical_db_path(db_path)
    key = _lock_key(resolved)
    lock_file = index_lock_path(resolved)
    tid = threading.get_ident()

    with _THREAD_LOCKS_GUARD:
        if _THREAD_LOCK_OWNERS.get(key) == tid:
            raise IndexLockError(
                f"Re-entrant acquisition of non-reentrant cockpit index write lock: {resolved}"
            )

    thread_lock = _get_thread_lock(key)
    deadline = time.monotonic() + timeout_s

    if timeout_s == 0:
        acquired_thread = thread_lock.acquire(blocking=False)
    else:
        acquired_thread = thread_lock.acquire(timeout=timeout_s)

    if not acquired_thread:
        raise IndexLockTimeoutError(
            f"Timed out after {timeout_s:.2f}s waiting for cockpit index write lock: {resolved}"
        )

    with _THREAD_LOCKS_GUARD:
        _THREAD_LOCK_OWNERS[key] = tid

    fd: int | None = None
    try:
        while True:
            candidate_fd = _open_lock_fd(lock_file)
            try:
                if _try_acquire_os_lock(candidate_fd):
                    fd = candidate_fd
                    break
            except BaseException:
                try:
                    os.close(candidate_fd)
                except OSError:
                    pass
                raise
            try:
                os.close(candidate_fd)
            except OSError:
                pass
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise IndexLockTimeoutError(
                    f"Timed out after {timeout_s:.2f}s waiting for cockpit index write lock: {resolved}"
                )
            time.sleep(min(poll_interval_s, remaining))
        yield lock_file
    finally:
        if fd is not None:
            _release_os_lock(fd)
        with _THREAD_LOCKS_GUARD:
            if _THREAD_LOCK_OWNERS.get(key) == tid:
                del _THREAD_LOCK_OWNERS[key]
        thread_lock.release()
