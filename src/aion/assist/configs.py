"""Read stored config backups for the config-level use cases (LAN-195). Read only.

Only ``backups/<day>/<id>.cfg`` of inventory devices is read (regular files, size
capped); nothing here is sent anywhere. The builders turn what they read into masked,
redacted fragments (``config_diff`` / ``config_baseline``) before anything is queued.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

from aion.analysis.config_diff import GLOBAL_SECTION, HEADER_MAX, section_headers
from aion.paths import backups_device_file

LOOKBACK_DAYS = 31
MAX_BYTES = 4 * 1024 * 1024
_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def backup_text(root: Path, day: date, device_id: str) -> str | None:
    if not _ID_RE.fullmatch(device_id):
        return None
    path = backups_device_file(device_id, day, Path(root))
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        return path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None


def latest_backup(root: Path, day: date, device_id: str) -> tuple[date, str] | None:
    """Newest backup on or before ``day`` (at most ``LOOKBACK_DAYS`` back)."""
    for back in range(LOOKBACK_DAYS + 1):
        when = day - timedelta(days=back)
        text = backup_text(root, when, device_id)
        if text is not None:
            return when, text
    return None


def previous_backup(root: Path, day: date, device_id: str) -> tuple[date, str] | None:
    """Newest backup strictly before ``day``."""
    return latest_backup(root, day - timedelta(days=1), device_id)


__all__ = [
    "GLOBAL_SECTION",
    "HEADER_MAX",
    "LOOKBACK_DAYS",
    "MAX_BYTES",
    "backup_text",
    "latest_backup",
    "previous_backup",
    "section_headers",
]
