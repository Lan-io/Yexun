"""Line diff and deterministic change-domain classification for config backups.

Pure functions, stdlib ``difflib`` / ``json`` / ``re`` only. Lines are matched on the
canonical form of ``backup_continuity.normalized_lines`` (the same form
``normalize_backup_text`` compares), so both line diffs and domain labels agree with the
changed / unchanged decision: clock lines, banners and re-encrypted ciphertext do not
show up as changes.

For line diff display (LAN-189), shown lines have ciphers masked as ``<CIPHER>`` and
pass ``redact_snippet`` so credential-bearing lines are replaced whole by
``SENSITIVE_SNIPPET_PLACEHOLDER``.

For change-domain indexing (LAN-285), ``classify_config_change_domains`` inspects
masked changed lines and their enclosing section headers strictly in memory and returns
only sorted, deduplicated tags from ``ALLOWED_CHANGE_DOMAINS``. No config text, diff
hunk, ciphertext, password, or SNMP community ever leaves the classifier.

Line numbers are line numbers of the stored files. No model, no device access.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from aion.analysis.backup_continuity import (
    DEFAULT_MAX_BACKUP_BYTES,
    SENSITIVE_SNIPPET_PLACEHOLDER,
    load_backup_pair_text,
    normalized_lines,
    redact_snippet,
)

DEFAULT_CONTEXT = 3
DEFAULT_MAX_LINES = 400
_MAX_LINE_CHARS = 300
HEADER_MAX = 120
GLOBAL_SECTION = "（全局）"

ALLOWED_CHANGE_DOMAINS: tuple[str, ...] = (
    "aaa",
    "acl",
    "interface",
    "ntp",
    "other",
    "routing",
    "snmp",
    "stp",
    "vlan",
)
_ALLOWED_CHANGE_DOMAINS_SET = frozenset(ALLOWED_CHANGE_DOMAINS)

_NEGATION_RE = re.compile(r"^(?:undo|no)\s+")

# Ordered feature matchers applied to each changed line (normalized lowercase,
# leading negation removed). Generic subcommands such as ``description`` are
# intentionally omitted here so they inherit their enclosing section header
# (e.g. ``vlan 10`` vs ``acl number 3001`` vs ``interface GigabitEthernet1/0/1``).
_LINE_DOMAIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "aaa",
        re.compile(
            r"^(?:"
            r"aaa\b|local-user\b|user-manage\b|local-aaa-server\b|"
            r"authentication-scheme\b|authorization-scheme\b|accounting-scheme\b|"
            r"radius-server\b|hwtacacs-server\b|tacacs(?:-server|\s)|"
            r"domain\s+\S+|super\s+password\b|user-interface\b|"
            r"ssh\s+(?:user|server|authorization-type)\b|stelnet\b|sftp\b|"
            r"user-role\b|privilege\s+level\b|role\s+name\b|password-control\b"
            r")"
        ),
    ),
    (
        "snmp",
        re.compile(r"^(?:snmp-agent\b|snmp-server\b|snmp\s)"),
    ),
    (
        "ntp",
        re.compile(r"^(?:ntp-service\b|ntp-server\b|ntp\s|sntp\b)"),
    ),
    (
        "acl",
        re.compile(
            r"^(?:"
            r"acl(?:\s|$)|ip\s+access-list\b|ipv6\s+access-list\b|access-list\b|"
            r"packet-filter\b|traffic\s+(?:classifier|filter)\b|security-policy\b|"
            r"firewall\s+packet-filter\b|rule\s+\d+\s+(?:permit|deny)\b"
            r")"
        ),
    ),
    (
        "stp",
        re.compile(r"^(?:stp(?:\s|$)|spanning-tree\b|bpdu\b)"),
    ),
    (
        "routing",
        re.compile(
            r"^(?:"
            r"ip\s+route-static\b|ipv6\s+route-static\b|ip\s+route\b|ipv6\s+route\b|"
            r"router\b|ospf(?:v3)?(?:\s|$)|bgp(?:\s|$)|isis(?:\s|$)|"
            r"rip(?:\s|$)|ripng(?:\s|$)|route-policy\b|"
            r"ip\s+ip-prefix\b|ip\s+prefix-list\b|ipv6\s+ipv6-prefix\b|"
            r"policy-route\b|vrrp\b|bfd(?:\s|$)|next-hop\b|"
            r"network\s+\d|peer\s+\d|import-route\b|default-route-advertise\b"
            r")"
        ),
    ),
    (
        "vlan",
        re.compile(
            r"^(?:"
            r"vlan(?:\s|$)|vlan-batch\b|"
            r"port\s+(?:default|access)\s+vlan\b|"
            r"port\s+trunk\s+(?:allow-pass|permit)\s+vlan\b|"
            r"port\s+hybrid\s+(?:pvid|tagged|untagged)\s+vlan\b|"
            r"switchport\s+(?:access|trunk|native)\s+vlan\b|"
            r"switchport\s+trunk\s+allowed\s+vlan\b"
            r")"
        ),
    ),
    (
        "interface",
        re.compile(
            r"^(?:"
            r"interface\s+|shutdown$|speed\s+|duplex\s+|negotiation\s+|mtu\s+|"
            r"ip\s+address\b|ipv6\s+address\b|"
            r"port\s+link-type\b|port\s+link-mode\b|port\s+mode\b|"
            r"eth-trunk\b|link-aggregation\b|channel-group\b|"
            r"bandwidth\s+|flow-control\b|trunkport\b|port-group\b"
            r")"
        ),
    ),
)

# Section-header matchers check ``interface`` before ``vlan`` so headers such as
# ``interface Vlanif10`` / ``interface Vlan-interface10`` stay in ``interface``.
_HEADER_DOMAIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("interface", re.compile(r"^interface\s+")),
    *(pair for pair in _LINE_DOMAIN_PATTERNS if pair[0] != "interface"),
)


def _safe(line: str) -> tuple[str, bool]:
    """Redacted, length-capped line and whether it was redacted."""
    shown = redact_snippet(line)
    if shown == SENSITIVE_SNIPPET_PLACEHOLDER and line != SENSITIVE_SNIPPET_PLACEHOLDER:
        return shown, True
    if len(shown) > _MAX_LINE_CHARS:
        shown = shown[: _MAX_LINE_CHARS - 1] + "…"
    return shown, False


def _masked_section_headers(rows: Sequence[tuple[str, str, int]]) -> dict[int, str]:
    """Stored line number -> enclosing unredacted masked header (internal only).

    Tracks indentation depth so both column-0 headers (``interface X``) and
    1-space-indented VRP/Comware blocks (e.g. `` local-user ...`` followed by
    2-space subcommands) resolve to their enclosing block header.
    """
    out: dict[int, str] = {}
    stack: list[tuple[int, str]] = []
    for i, (_canonical, masked, no) in enumerate(rows):
        stripped = masked.strip()
        if stripped.startswith(("#", "!")):
            stack.clear()
            out[no] = ""
            continue
        indent = len(masked) - len(masked.lstrip(" \t"))
        while stack and stack[-1][0] >= indent:
            stack.pop()
        out[no] = stack[-1][1] if stack else ""
        if i + 1 < len(rows):
            nxt = rows[i + 1][1]
            nxt_stripped = nxt.strip()
            nxt_indent = len(nxt) - len(nxt.lstrip(" \t"))
            if nxt_stripped and not nxt_stripped.startswith(("#", "!")) and nxt_indent > indent:
                stack.append((indent, stripped))
    return out


def section_headers(text: str) -> dict[int, str]:
    """Stored line number -> the section header line it sits under (redacted, capped).

    VRP / Comware / DPtech configs open a section with an unindented line followed by
    indented lines (``interface X``, ``user-interface vty 0 4``, ``acl number 3001``) and
    close it with ``#`` / ``!``. An unindented line with nothing indented under it
    (``ip route-static …``) is a global command, not a header: it maps to ``GLOBAL_SECTION``.
    """
    rows = normalized_lines(text)
    raw_headers = _masked_section_headers(rows)
    out: dict[int, str] = {}
    for _canonical, _masked, no in rows:
        header = raw_headers.get(no, "")
        if not header:
            out[no] = GLOBAL_SECTION
            continue
        shown = redact_snippet(header)
        out[no] = GLOBAL_SECTION if shown == SENSITIVE_SNIPPET_PLACEHOLDER else shown[:HEADER_MAX]
    return out


def _normalized_diff_matcher(
    prev_text: str, curr_text: str
) -> tuple[
    list[tuple[str, str, int]],
    list[tuple[str, str, int]],
    difflib.SequenceMatcher[str],
]:
    prev = normalized_lines(prev_text)
    curr = normalized_lines(curr_text)
    prev_lines = [c for c, _m, _n in prev]
    curr_lines = [c for c, _m, _n in curr]
    matcher = difflib.SequenceMatcher(a=prev_lines, b=curr_lines, autojunk=False)
    return prev, curr, matcher


def _match_domain(
    text: str,
    patterns: tuple[tuple[str, re.Pattern[str]], ...],
) -> str | None:
    cleaned = _NEGATION_RE.sub("", text.strip().lower(), count=1)
    if not cleaned:
        return None
    for domain, pattern in patterns:
        if pattern.search(cleaned):
            return domain
    return None


def _classify_changed_line(masked_line: str, header: str) -> str:
    line_domain = _match_domain(masked_line, _LINE_DOMAIN_PATTERNS)
    if line_domain is not None:
        return line_domain
    if header:
        header_domain = _match_domain(header, _HEADER_DOMAIN_PATTERNS)
        if header_domain is not None:
            return header_domain
    return "other"


def _empty_diff() -> dict[str, Any]:
    return {
        "added": 0,
        "removed": 0,
        "hunks": [],
        "shown_lines": 0,
        "total_lines": 0,
        "truncated": False,
        "redacted_lines": 0,
    }


def classify_normalized_config_change_domains(
    prev_rows: Sequence[tuple[str, str, int]],
    curr_rows: Sequence[tuple[str, str, int]],
) -> list[str]:
    """Classify change domains from pre-normalized ``normalized_lines`` outputs."""
    prev_lines = [c for c, _m, _n in prev_rows]
    curr_lines = [c for c, _m, _n in curr_rows]
    if prev_lines == curr_lines:
        return []
    matcher = difflib.SequenceMatcher(a=prev_lines, b=curr_lines, autojunk=False)
    opcodes = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    if not opcodes:
        return []
    prev_headers = _masked_section_headers(prev_rows)
    curr_headers = _masked_section_headers(curr_rows)
    domains: set[str] = set()
    for tag, i1, i2, j1, j2 in opcodes:
        if tag in ("replace", "delete"):
            for k in range(i1, i2):
                _canon, masked, line_no = prev_rows[k]
                domains.add(_classify_changed_line(masked, prev_headers.get(line_no, "")))
        if tag in ("replace", "insert"):
            for k in range(j1, j2):
                _canon, masked, line_no = curr_rows[k]
                domains.add(_classify_changed_line(masked, curr_headers.get(line_no, "")))
    return sorted(domains)


def classify_config_change_domains(prev_text: str, curr_text: str) -> list[str]:
    """Return sorted, deduplicated change domains between ``prev_text`` and ``curr_text``.

    Uses the exact same normalization and opcode matching as ``diff_config_text``.
    Returns ``[]`` when the normalized configs are identical. Inspects masked text
    only in memory and never returns config lines, diffs, or secrets.
    """
    if prev_text == curr_text:
        return []
    return classify_normalized_config_change_domains(
        normalized_lines(prev_text),
        normalized_lines(curr_text),
    )


def serialize_change_domains(domains: Sequence[str] | None) -> str | None:
    """Serialize validated domain tags deterministically for SQLite, or ``None``."""
    if domains is None:
        return None
    cleaned: set[str] = set()
    for item in domains:
        if not isinstance(item, str) or item not in _ALLOWED_CHANGE_DOMAINS_SET:
            raise ValueError(f"unsupported config change domain: {item!r}")
        cleaned.add(item)
    return json.dumps(sorted(cleaned), separators=(",", ":"))


def parse_change_domains(raw: Any) -> list[str] | None:
    """Parse stored ``config_change_domains`` (JSON array or list), failing closed to ``None``."""
    if raw is None:
        return None
    if isinstance(raw, str):
        try:
            decoded = json.loads(raw)
        except ValueError:
            return None
    elif isinstance(raw, list):
        decoded = raw
    else:
        return None
    if not isinstance(decoded, list):
        return None
    cleaned: set[str] = set()
    for item in decoded:
        if not isinstance(item, str) or item not in _ALLOWED_CHANGE_DOMAINS_SET:
            return None
        cleaned.add(item)
    return sorted(cleaned)


def compute_day_config_change_domains(
    root: Path,
    day: date,
    device_id: str,
    *,
    backup_dates: Sequence[date] | None = None,
    max_bytes: int = DEFAULT_MAX_BACKUP_BYTES,
) -> list[str] | None:
    """Compare ``backups/<day>/<id>.cfg`` with its prior valid backup and return domain tags.

    Returns ``[]`` for confirmed unchanged backups, sorted unique tags for changes,
    and ``None`` when no current backup, no previous valid backup, or either file
    cannot be safely read/decoded.
    """
    pair = load_backup_pair_text(
        root, day, device_id, backup_dates=backup_dates, max_bytes=max_bytes
    )
    if pair is None:
        return None
    _prev_day, prev_text, curr_text = pair
    return classify_config_change_domains(prev_text, curr_text)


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
    if prev_text == curr_text:
        return _empty_diff()
    prev = normalized_lines(prev_text)
    curr = normalized_lines(curr_text)
    prev_lines = [c for c, _m, _n in prev]
    curr_lines = [c for c, _m, _n in curr]
    if prev_lines == curr_lines:
        return _empty_diff()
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
