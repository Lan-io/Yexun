"""Shared device-CLI reject phrases for collect vs session paging disable.

Collect treats a short body matching these phrases as command failure (ok=false).
Paging disable uses a *superset* of tokens: a harmless ``invalid`` from the
wrong vendor's ``screen-length`` command must only skip that attempt, never
abort the SSH session.
"""

from __future__ import annotations

import re

# Conservative: do not use generic "error" (appears in running-config).
# Bare "invalid" is *not* here — too broad for collect (see paging extras).
CLI_REJECT_PHRASES: tuple[str, ...] = (
    "unrecognized command",
    "unknown command",
    "wrong parameter",
    "incomplete command",
    "ambiguous command",
    "invalid input",
    "invalid command",
    "too many parameters",
    "command not found",
    "无法识别的命令",
    "未知命令",
    "不完整的命令",
    "命令不完整",
    "错误的参数",
    "参数错误",
    "无效的命令",
    "无效命令",
)

CLI_REJECTED_RE = re.compile(
    "|".join(re.escape(p) for p in CLI_REJECT_PHRASES),
    re.IGNORECASE,
)

# Line-anchored CLI reject match: allows optional vendor prompt prefix
# ("%", "Error:", "错误:") followed immediately by a reject phrase, so logs,
# interface tables, and config descriptions containing similar words are not
# misclassified.
_CLI_REJECT_LINE_RE = re.compile(
    r"^(?:%\s*)?(?:(?:error|错误)\s*[:：]\s*)?(?:"
    + "|".join(re.escape(p) for p in CLI_REJECT_PHRASES)
    + r")",
    re.IGNORECASE,
)

# Session-local paging disable only. Broader than collect so Huawei/H3C
# variants can each fail and fall through; More handling remains the backup.
PAGING_DISABLE_EXTRA_TOKENS: tuple[str, ...] = (
    "unrecognized",
    "unknown command",
    "incomplete",
    "invalid",
    "wrong parameter",
    "ambiguous",
    "% error",
    "未知命令",
    "不完整",
    "错误",
)

# Real show/display dumps can mention reject phrases in descriptions.
CLI_REJECT_BODY_MAX = 800
# CLI reject responses are short error notices (optional caret/echo + error line).
CLI_REJECT_MAX_LINES = 6


def cli_rejected_message(output: str) -> str | None:
    """Return a short error if output is a CLI reject, else None."""
    if not output:
        return None
    sample = output.strip()
    if not sample or len(sample) > CLI_REJECT_BODY_MAX:
        return None
    lines = [ln.strip() for ln in sample.splitlines() if ln.strip()]
    if not lines or len(lines) > CLI_REJECT_MAX_LINES:
        return None
    for text in lines:
        if _CLI_REJECT_LINE_RE.search(text):
            return text[:200]
    return None


def is_cli_rejected(output: str) -> bool:
    """True when ``output`` is a recognized device CLI reject response."""
    return cli_rejected_message(output) is not None


def paging_disable_rejected(output: str) -> bool:
    """True when a paging-disable attempt was refused; caller tries the next.

    Must not be treated as a session-killing error. Includes bare ``invalid``.
    """
    lower = (output or "").lower()
    if not lower.strip():
        return False
    if any(phrase in lower for phrase in CLI_REJECT_PHRASES):
        return True
    return any(token in lower for token in PAGING_DISABLE_EXTRA_TOKENS)
