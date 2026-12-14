"""Read stored config backups for the config-level use cases (LAN-195). Read only.

Only ``backups/<day>/<id>.cfg`` of inventory devices is read (regular files, size
capped); nothing here is sent anywhere. The builders turn what they read into masked,
redacted fragments (``config_diff`` / ``config_baseline``) before anything is queued.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

from aion.analysis.backup_continuity import (
    SENSITIVE_SNIPPET_PLACEHOLDER,
    normalized_lines,
    redact_snippet,
)
from aion.paths import backups_device_file

LOOKBACK_DAYS = 31
MAX_BYTES = 4 * 1024 * 1024
HEADER_MAX = 120
_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
GLOBAL_SECTION = "（全局）"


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


def section_headers(text: str) -> dict[int, str]:
    """Stored line number -> the section header line it sits under (redacted, capped).

    VRP / Comware / DPtech configs open a section with an unindented line followed by
    indented lines (``interface X``, ``user-interface vty 0 4``, ``acl number 3001``) and
    close it with ``#`` / ``!``. An unindented line with nothing indented under it
    (``ip route-static …``) is a global command, not a header: it maps to ``GLOBAL_SECTION``.
    """
    rows = [(masked, no) for _canonical, masked, no in normalized_lines(text)]
    out: dict[int, str] = {}
    current = ""
    for i, (masked, no) in enumerate(rows):
        stripped = masked.strip()
        if not masked[:1].isspace():
            nxt = rows[i + 1][0] if i + 1 < len(rows) else ""
            opens = nxt[:1].isspace() and nxt.strip() not in ("#", "!")
            if stripped.startswith(("#", "!")) or not opens:
                current = ""
            else:
                shown = redact_snippet(stripped)
                current = "" if shown == SENSITIVE_SNIPPET_PLACEHOLDER else shown[:HEADER_MAX]
        out[no] = current or GLOBAL_SECTION
    return out
