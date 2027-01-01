"""Compare today's device .cfg with the previous backup day.

Statuses: 有备份 / 缺当日 / 与上次相同 / 有变更.
Short summaries only — never store a full unified diff.
Does not change backup-missing risk scores.

Comparison ignores dump noise: inline timestamps, standalone ``!`` / blank
lines, and obvious banner / ciphertext re-encoding. Semantic command
add/remove still counts as changed.
"""

from __future__ import annotations

import difflib
import os
import re
import stat
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from aion.paths import (
    backups_device_file,
    is_within_root,
    safe_is_dir,
    safe_is_symlink,
)

DEFAULT_MAX_BACKUP_BYTES = 4 * 1024 * 1024
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

STATUS_MISSING = "missing_today"
STATUS_PRESENT = "present"
STATUS_UNCHANGED = "unchanged"
STATUS_CHANGED = "changed"
STATUS_NA = "not_applicable"

STATUS_LABELS = {
    STATUS_MISSING: "缺当日",
    STATUS_PRESENT: "有备份",
    STATUS_UNCHANGED: "与上次相同",
    STATUS_CHANGED: "有变更",
    STATUS_NA: "—",
}

_SUMMARY_MAX = 80
_SNIPPET_MAX = 40

# Snippet text placed in analysis.json, the daily report, registration.xlsx and the
# cockpit. A line that may carry a credential is replaced whole. Counts and the
# changed/unchanged decision are untouched (``normalize_backup_text`` is separate).
SENSITIVE_SNIPPET_PLACEHOLDER = "敏感配置行已隐藏"
_SENSITIVE_LINE_RE = re.compile(
    r"(?i)(?:community|password|passwd|secret|pre-shared|\bkey\b|-key\b|\bsimple\b)"
)
_SUMMARY_SNIPPET_RE = re.compile(
    r"(较 \d{4}-\d{2}-\d{2}：\+\d+/-\d+ 行；)([^<\"\n]*)"
)

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_WEEKDAY = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?![a-zA-Z])"

# Wall-clock tokens only. Do not match MAC-style colon groups (lookahead).
_TIMESTAMP_RE = re.compile(
    rf"""
    (?:
        \d{{4}}-\d{{2}}-\d{{2}}[ T]\d{{2}}:\d{{2}}:\d{{2}}(?:\.\d+)?(?:Z|[+-]\d{{2}}:?\d{{2}})?
      | \d{{4}}/\d{{2}}/\d{{2}}[ T]\d{{2}}:\d{{2}}:\d{{2}}(?:\.\d+)?
      | \d{{4}}-\d{{2}}-\d{{2}}
      | \d{{4}}/\d{{2}}/\d{{2}}
      | {_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}(?:\s+\d{{2}}:\d{{2}}:\d{{2}})?
      | \d{{1,2}}\s+{_MONTH}\s+\d{{4}}(?:\s+\d{{2}}:\d{{2}}:\d{{2}})?
      | {_WEEKDAY}
      | \b(?:CST|UTC|GMT|HKT)\b
      | (?<![0-9A-Fa-f:])(?:[01]?\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?![0-9A-Fa-f:])
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

_HUAWEI_CIPHER_RE = re.compile(r"%\^%#.*?%\^%#")
# DPtech re-encrypts one %@%@ token. The token may contain $1$ / $8$ slices.
# Mask it whole, before the dollar rule, or only the inner slice is replaced.
_DPTECH_CIPHER_RE = re.compile(r"%@%@\S+")
_DOLLAR_CIPHER_RE = re.compile(r"\$(?:c|h|[0-9])\$\S+")
_KEYWORD_CIPHER_RE = re.compile(
    r"(?i)(\b(?:irreversible-)?cipher\b|\bencrypted(?:-password)?\b)(\s+)(\S+)"
)
_PASSWORD_TYPE_RE = re.compile(r"(?i)(\bpassword\s+[0-9]\s+)(\S+)")
_BANNER_CMD_RE = re.compile(
    r"(?i)^\s*(?:header\s+(?:login|shell|information|motd)\b|banner\s+\S+|motd\s+\S+)"
)
_PREAMBLE_RE = re.compile(
    r"(?i)^\s*(?:Building configuration\.\.\.|Current configuration:)\s*$"
)
_BANG_ONLY_RE = re.compile(r"^!+$")
_WS_RE = re.compile(r"[ \t]{2,}")


def _strip_timestamps(line: str) -> str:
    stripped_lead = line.lstrip(" \t")
    indent = line[: len(line) - len(stripped_lead)]
    body = _TIMESTAMP_RE.sub(" ", stripped_lead)
    body = _WS_RE.sub(" ", body).strip()
    if not body:
        return ""
    return indent + body


def _normalize_cipher(line: str) -> str:
    line = _DPTECH_CIPHER_RE.sub("<CIPHER>", line)
    line = _HUAWEI_CIPHER_RE.sub("<CIPHER>", line)
    line = _DOLLAR_CIPHER_RE.sub("<CIPHER>", line)
    line = _KEYWORD_CIPHER_RE.sub(r"\1\2<CIPHER>", line)
    line = _PASSWORD_TYPE_RE.sub(r"\1<CIPHER>", line)
    return line


def mask_ciphers(text: str) -> str:
    """Every known ciphertext form in ``text`` as ``<CIPHER>`` (LAN-190 send gate)."""
    return "\n".join(_normalize_cipher(line) for line in text.split("\n"))


def normalized_lines(text: str) -> list[tuple[str, str, int]]:
    """``(canonical, masked, line_no)`` for each kept line of ``text``.

    ``canonical`` is the comparison form (ciphers masked, clock tokens dropped);
    ``masked`` is the stored line with only ciphers masked (for display, LAN-189);
    ``line_no`` is the 1-based line number in the stored file.
    """
    kept: list[tuple[str, str, int]] = []
    for no, raw in enumerate(
        text.replace("\r\n", "\n").replace("\r", "\n").splitlines(), start=1
    ):
        line = raw.rstrip(" \t")
        if _BANNER_CMD_RE.match(line) or _PREAMBLE_RE.match(line):
            continue
        # Mask ciphertext before timestamp stripping. A DPtech %@%@ blob can
        # contain a weekday or a clock token; stripping first splits the blob
        # and the two encodings no longer compare equal.
        masked = _normalize_cipher(line)
        canonical = _strip_timestamps(masked)
        stripped = canonical.strip()
        if not stripped or _BANG_ONLY_RE.match(stripped):
            continue
        kept.append((canonical, masked, no))
    return kept


def normalize_backup_text(text: str) -> str:
    """Canonical form for equality: drop clock/banner/cipher dump noise."""
    kept = [canonical for canonical, _masked, _no in normalized_lines(text)]
    if not kept:
        return ""
    return "\n".join(kept) + "\n"


def _parse_day_dir(name: str) -> date | None:
    try:
        return datetime.strptime(name, "%Y-%m-%d").date()
    except ValueError:
        return None


def list_backup_dates(root: Path) -> list[date]:
    """All valid ISO date dirs under backups/, newest first."""
    base = root / "backups"
    if safe_is_symlink(base) or not safe_is_dir(base) or not is_within_root(base, root):
        return []
    found: list[date] = []
    try:
        entries = list(base.iterdir())
    except OSError:
        return []
    for entry in entries:
        if safe_is_symlink(entry) or not safe_is_dir(entry) or not is_within_root(entry, base):
            continue
        parsed = _parse_day_dir(entry.name)
        if parsed is not None:
            found.append(parsed)
    found.sort(reverse=True)
    return found


def list_backup_dates_before(root: Path, before: date) -> list[date]:
    """ISO date dirs under backups/ strictly older than ``before``, newest first."""
    return [d for d in list_backup_dates(root) if d < before]


def _cfg_nonempty(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _read_cfg_text(path: Path) -> str | None:
    if not _cfg_nonempty(path):
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    text = raw.decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def probe_and_read_safe_backup_bytes(
    root: Path,
    day: date,
    device_id: str,
    *,
    max_bytes: int | None = None,
) -> tuple[str, bytes | None]:
    """Safely read ``backups/<day>/<device_id>.cfg`` with path containment checks.

    Returns ``("ok", data)``, ``("missing", None)`` (file absent or 0-byte empty),
    or ``("invalid", None)`` (bad id, symlink at file/day dir, path escape,
    non-regular file, unreadable ``OSError``, or size exceeding ``max_bytes``).
    """
    if not _DEVICE_ID_RE.fullmatch(device_id):
        return "invalid", None
    candidate = backups_device_file(device_id, day, root)
    try:
        if (
            safe_is_symlink(root / "backups")
            or candidate.is_symlink()
            or candidate.parent.is_symlink()
        ):
            return "invalid", None
        lstat_res = os.lstat(candidate)
    except FileNotFoundError:
        return "missing", None
    except OSError:
        return "invalid", None
    if stat.S_ISLNK(lstat_res.st_mode) or not stat.S_ISREG(lstat_res.st_mode):
        return "invalid", None
    if lstat_res.st_size <= 0:
        return "missing", None
    if max_bytes is not None and lstat_res.st_size > max_bytes:
        return "invalid", None
    try:
        backups_root = (root / "backups").resolve()
        day_dir = candidate.parent.resolve()
        target = candidate.resolve()
        day_dir.relative_to(backups_root)
        target.relative_to(day_dir)
    except (OSError, ValueError):
        return "invalid", None
    if target.name != f"{device_id}.cfg" or day_dir.name != day.isoformat():
        return "invalid", None
    try:
        with target.open("rb") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode):
                return "invalid", None
            if st.st_size <= 0:
                return "missing", None
            if max_bytes is not None and st.st_size > max_bytes:
                return "invalid", None
            data = fh.read(max_bytes + 1) if max_bytes is not None else fh.read()
    except OSError:
        return "invalid", None
    if not data:
        return "missing", None
    if max_bytes is not None and len(data) > max_bytes:
        return "invalid", None
    return "ok", data


def read_safe_backup_bytes(
    root: Path,
    day: date,
    device_id: str,
    *,
    max_bytes: int | None = None,
) -> bytes | None:
    """Bytes of ``backups/<day>/<device_id>.cfg`` if safely readable, else ``None``."""
    status, data = probe_and_read_safe_backup_bytes(
        root, day, device_id, max_bytes=max_bytes
    )
    return data if status == "ok" else None


def _decode_cfg_bytes(raw: bytes) -> str | None:
    if b"\x00" in raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _is_descending_dates(dates: Sequence[date]) -> bool:
    for i in range(1, len(dates)):
        if dates[i - 1] < dates[i]:
            return False
    return True


def probe_and_read_safe_backup_text(
    root: Path,
    day: date,
    device_id: str,
    *,
    max_bytes: int = DEFAULT_MAX_BACKUP_BYTES,
) -> tuple[str, str | None]:
    """Safely read and decode ``backups/<day>/<device_id>.cfg``.

    Returns ``("ok", text)``, ``("missing", None)``, or ``("invalid", None)``.
    Binary files containing NUL bytes fail closed as ``("invalid", None)``.
    """
    status, raw = probe_and_read_safe_backup_bytes(
        root, day, device_id, max_bytes=max_bytes
    )
    if status == "missing":
        return "missing", None
    if status != "ok" or raw is None:
        return "invalid", None
    text = _decode_cfg_bytes(raw)
    if text is None:
        return "invalid", None
    return "ok", text


def load_backup_pair_text(
    root: Path,
    day: date,
    device_id: str,
    *,
    backup_dates: Sequence[date] | None = None,
    max_bytes: int = DEFAULT_MAX_BACKUP_BYTES,
) -> tuple[date, str, str] | None:
    """Load ``(prev_day, prev_text, curr_text)`` for safe offline comparison.

    Fails closed (returns ``None``) if the current backup is missing/empty/invalid,
    contains NUL bytes, has no earlier valid backup, or if the newest older backup
    entry exists but is invalid (symlink, unreadable, oversized, or binary).
    """
    curr_status, curr_text = probe_and_read_safe_backup_text(
        root, day, device_id, max_bytes=max_bytes
    )
    if curr_status != "ok" or curr_text is None:
        return None

    if backup_dates is None:
        candidates: Sequence[date] = list_backup_dates_before(root, day)
    elif _is_descending_dates(backup_dates):
        candidates = backup_dates
    else:
        candidates = sorted((d for d in backup_dates if d < day), reverse=True)

    for prev_day in candidates:
        if prev_day >= day:
            continue
        prev_status, prev_text = probe_and_read_safe_backup_text(
            root, prev_day, device_id, max_bytes=max_bytes
        )
        if prev_status == "missing":
            continue
        if prev_status != "ok" or prev_text is None:
            return None
        return prev_day, prev_text, curr_text
    return None


def find_previous_cfg(
    device_id: str,
    *,
    root: Path,
    dated_dirs: list[date],
) -> tuple[date, Path] | None:
    """First older backup day that has a safe, non-empty ``<id>.cfg``."""
    for prev in dated_dirs:
        status, _raw = probe_and_read_safe_backup_bytes(root, prev, device_id)
        if status == "ok":
            return prev, backups_device_file(device_id, prev, root)
    return None


def _clip(text: str, limit: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def redact_snippet(line: str) -> str:
    """Return ``line``, or a neutral placeholder if it may carry a secret."""
    if _SENSITIVE_LINE_RE.search(line):
        return SENSITIVE_SNIPPET_PLACEHOLDER
    return line


def redact_change_summary(text: str) -> str:
    """Redact the snippet part of every ``较 …：+a/-r 行；<snippet>`` in ``text``.

    Used on stored summaries (and rendered HTML) produced before snippet redaction.
    """
    if not text or "较 " not in text:
        return text
    return _SUMMARY_SNIPPET_RE.sub(
        lambda m: m.group(1)
        + (
            SENSITIVE_SNIPPET_PLACEHOLDER
            if _SENSITIVE_LINE_RE.search(m.group(2))
            else m.group(2)
        ),
        text,
    )


def short_change_summary(prev_text: str, curr_text: str, prev_day: date) -> str:
    prev_lines = prev_text.splitlines()
    curr_lines = curr_text.splitlines()
    added = 0
    removed = 0
    snippet = ""
    matcher = difflib.SequenceMatcher(a=prev_lines, b=curr_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
        if snippet:
            # Keep the first changed block; later blocks must not overwrite it.
            continue
        if tag in ("replace", "insert") and j1 < len(curr_lines):
            snippet = curr_lines[j1]
        elif i1 < len(prev_lines):
            snippet = prev_lines[i1]
    parts = [f"较 {prev_day.isoformat()}：+{added}/-{removed} 行"]
    if snippet.strip():
        parts.append(_clip(redact_snippet(snippet), _SNIPPET_MAX))
    return _clip("；".join(parts), _SUMMARY_MAX)


def assess_device(
    record: Any,
    *,
    day: date,
    root: Path,
    dated_dirs: list[date],
) -> None:
    """Fill ``backup_status`` / previous date / short summary on ``record``."""
    record.backup_previous_date = None
    record.backup_change_summary = ""
    if not record.backup_applicable:
        record.backup_status = STATUS_NA
        return
    if not record.backup_present:
        record.backup_status = STATUS_MISSING
        return

    today_status, today_bytes = probe_and_read_safe_backup_bytes(
        root, day, record.device_id
    )
    if today_status != "ok" or today_bytes is None:
        record.backup_status = STATUS_PRESENT
        return
    today_text = today_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")

    prev_day: date | None = None
    prev_text: str | None = None
    for candidate_day in dated_dirs:
        prev_status, prev_bytes = probe_and_read_safe_backup_bytes(
            root, candidate_day, record.device_id
        )
        if prev_status == "ok" and prev_bytes is not None:
            prev_day = candidate_day
            prev_text = prev_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
            break
    if prev_day is None or prev_text is None:
        record.backup_status = STATUS_PRESENT
        return
    record.backup_previous_date = prev_day.isoformat()
    if prev_text == today_text:
        record.backup_status = STATUS_UNCHANGED
        return
    prev_norm = normalize_backup_text(prev_text)
    today_norm = normalize_backup_text(today_text)
    if prev_norm == today_norm:
        record.backup_status = STATUS_UNCHANGED
        return
    record.backup_status = STATUS_CHANGED
    record.backup_change_summary = short_change_summary(
        prev_norm, today_norm, prev_day
    )


def apply_backup_continuity(
    devices: list[Any], *, day: date, root: Path
) -> None:
    dated_dirs = list_backup_dates_before(root, day)
    for record in devices:
        assess_device(record, day=day, root=root, dated_dirs=dated_dirs)


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status or "—")
