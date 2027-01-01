"""Write raw text and structured JSON under conventions paths.

JSON (and raw) are written to a same-directory temp file then ``os.replace``
so a killed process cannot leave a truncated target for the daily report.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

JsonReadStatus = Literal["ok", "missing", "os_error", "json_error"]


@dataclass(frozen=True)
class JsonReadResult:
    """Cached outcome of reading a UTF-8 JSON file from disk."""

    status: JsonReadStatus
    data: Any = None
    exists: bool = False


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


class JsonReadCache:
    """Per-run in-memory cache for JSON reads and path existence checks.

    Callers must treat returned JSON objects as read-only and must discard the
    cache when the run completes (no module-level global state).
    """

    def __init__(self) -> None:
        self._json: dict[str, JsonReadResult] = {}
        self._file_exists: dict[str, bool] = {}
        self._dir_exists: dict[str, bool] = {}

    @staticmethod
    def _key(path: Path) -> str:
        return os.path.normcase(os.path.normpath(os.path.abspath(os.fspath(path))))

    def cached_is_file(self, path: Path) -> bool | None:
        """Return cached file-existence boolean if known, else ``None`` (no I/O)."""
        return self._file_exists.get(self._key(path))

    def safe_is_file(self, path: Path) -> bool:
        """Return whether ``path`` is a regular file (OSError-safe), caching the result."""
        key = self._key(path)
        cached = self._file_exists.get(key)
        if cached is not None:
            return cached
        exists = _safe_is_file(path)
        self._file_exists[key] = exists
        return exists

    def is_file(self, path: Path) -> bool:
        """Return whether ``path`` is a regular file, caching the result."""
        return self.safe_is_file(path)

    def safe_is_dir(self, path: Path) -> bool:
        """Return whether ``path`` is a directory (OSError-safe), caching the result."""
        key = self._key(path)
        cached = self._dir_exists.get(key)
        if cached is not None:
            return cached
        exists = _safe_is_dir(path)
        self._dir_exists[key] = exists
        return exists

    def is_dir(self, path: Path) -> bool:
        """Return whether ``path`` is a directory, caching the result."""
        return self.safe_is_dir(path)

    def read_json(self, path: Path) -> JsonReadResult:
        """Read and parse UTF-8 JSON from ``path``, caching all outcomes."""
        key = self._key(path)
        cached = self._json.get(key)
        if cached is not None:
            return cached
        if self._file_exists.get(key) is False:
            result = JsonReadResult(status="missing", data=None, exists=False)
            self._json[key] = result
            return result
        try:
            with path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            self._file_exists[key] = False
            result = JsonReadResult(status="missing", data=None, exists=False)
        except PermissionError:
            # Windows raises PermissionError when opening a directory.
            if not _safe_is_file(path):
                self._file_exists[key] = False
                result = JsonReadResult(status="missing", data=None, exists=False)
            else:
                self._file_exists[key] = True
                result = JsonReadResult(status="os_error", data=None, exists=True)
        except (OSError, UnicodeError):
            self._file_exists[key] = True
            result = JsonReadResult(status="os_error", data=None, exists=True)
        except json.JSONDecodeError:
            self._file_exists[key] = True
            result = JsonReadResult(status="json_error", data=None, exists=True)
        else:
            self._file_exists[key] = True
            result = JsonReadResult(status="ok", data=data, exists=True)
        self._json[key] = result
        return result


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _atomic_write_text(path: Path, text: str) -> Path:
    """Write UTF-8 text via same-dir ``*.tmp`` then ``os.replace``."""
    ensure_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def write_raw(path: Path, content: str) -> Path:
    return _atomic_write_text(path, content if content is not None else "")


def write_json(path: Path, data: Any, *, indent: int = 2) -> Path:
    payload = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    return _atomic_write_text(path, payload)
