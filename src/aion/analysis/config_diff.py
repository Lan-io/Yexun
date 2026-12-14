"""Line diff between two config backups, safe to show (LAN-189).

Pure functions, stdlib ``difflib`` only. Lines are matched on the canonical form of
``backup_continuity.normalized_lines`` (the same form ``normalize_backup_text`` compares),
so the diff agrees with the changed / unchanged decision: clock lines, banners and
re-encrypted ciphertext do not show up as changes. What is shown is the stored line with
every cipher masked as ``<CIPHER>``, and every shown line, context included, then passes
``redact_snippet``: a line that may carry a credential is replaced whole by
``SENSITIVE_SNIPPET_PLACEHOLDER``.

Line numbers are line numbers of the stored files.
No model, no device access, no file I/O.
"""

from __future__ import annotations

import difflib
from typing import Any

from aion.analysis.backup_continuity import (
    SENSITIVE_SNIPPET_PLACEHOLDER,
    normalized_lines,
    redact_snippet,
)

DEFAULT_CONTEXT = 3
DEFAULT_MAX_LINES = 400
_MAX_LINE_CHARS = 300


def _safe(line: str) -> tuple[str, bool]:
    """Redacted, length-capped line and whether it was redacted."""
    shown = redact_snippet(line)
    if shown == SENSITIVE_SNIPPET_PLACEHOLDER and line != SENSITIVE_SNIPPET_PLACEHOLDER:
        return shown, True
    if len(shown) > _MAX_LINE_CHARS:
        shown = shown[: _MAX_LINE_CHARS - 1] + "…"
    return shown, False


def diff_config_text(
    prev_text: str,
    curr_text: str,
    *,
    context: int = DEFAULT_CONTEXT,
    max_lines: int = DEFAULT_MAX_LINES,
) -> dict[str, Any]:
    """Hunks of the normalized diff ``prev_text`` -> ``curr_text``.

    Returns ``added`` / ``removed`` (full counts, never truncated), ``hunks`` (each with
    ``old_start`` / ``new_start`` and ``lines`` of ``{"op": " "|"+"|"-", "text",
    "old_no", "new_no"}``), ``shown_lines``, ``total_lines`` (all hunk lines before
    truncation), ``truncated`` and ``redacted_lines`` (shown lines replaced whole).
    """
    prev = normalized_lines(prev_text)
    curr = normalized_lines(curr_text)
    prev_lines = [c for c, _m, _n in prev]
    curr_lines = [c for c, _m, _n in curr]
    matcher = difflib.SequenceMatcher(a=prev_lines, b=curr_lines, autojunk=False)

    added = 0
    removed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1

    hunks: list[dict[str, Any]] = []
    total = 0
    shown = 0
    redacted = 0
    truncated = False
    for group in matcher.get_grouped_opcodes(max(0, context)):
        rows: list[tuple[str, str, int | None, int | None]] = []
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for k in range(i2 - i1):
                    rows.append((" ", curr[j1 + k][1], prev[i1 + k][2], curr[j1 + k][2]))
                continue
            if tag in ("replace", "delete"):
                for k in range(i1, i2):
                    rows.append(("-", prev[k][1], prev[k][2], None))
            if tag in ("replace", "insert"):
                for k in range(j1, j2):
                    rows.append(("+", curr[k][1], None, curr[k][2]))
        total += len(rows)
        if truncated:
            continue
        lines: list[dict[str, Any]] = []
        for op, text, old_no, new_no in rows:
            if shown >= max_lines:
                truncated = True
                break
            safe_text, was_redacted = _safe(text)
            redacted += int(was_redacted)
            lines.append({"op": op, "text": safe_text, "old_no": old_no, "new_no": new_no})
            shown += 1
        if lines:
            hunks.append(
                {
                    "old_start": next((x["old_no"] for x in lines if x["old_no"]), None),
                    "new_start": next((x["new_no"] for x in lines if x["new_no"]), None),
                    "lines": lines,
                }
            )

    return {
        "added": added,
        "removed": removed,
        "hunks": hunks,
        "shown_lines": shown,
        "total_lines": total,
        "truncated": truncated,
        "redacted_lines": redacted,
    }
