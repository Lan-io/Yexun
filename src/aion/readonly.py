"""Shared read-only CLI command policy for Huawei, H3C, and DPtech devices.

Single source of truth imported by:
- ``aion.ssh.client`` (runtime fail-closed guard before bytes reach the PTY);
- model-suggested command validation (``assist/check.py``);
- ``tests/test_readonly_commands.py`` (static profile, capability, and probe guard).

Stdlib-only; must not import any other ``aion.*`` module.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

# Inventory vendor -> the only verb a read-only CLI command may start with.
READ_VERBS: Mapping[str, str] = MappingProxyType(
    {
        "Huawei": "display",
        "H3C": "display",
        "DPtech": "show",
    }
)

# Characters that could chain, pipe, redirect, or trigger interactive help on a device CLI.
FORBIDDEN_CHARS: tuple[str, ...] = ("\n", "\r", ";", "|", ">", "<", "&", "?")


def readonly_violation(vendor: str | None, command: str) -> str | None:
    """Return why ``command`` is not an allowed read-only command for ``vendor``, or None.

    Fail-closed: an omitted, empty, or unregistered vendor is always rejected.
    Session-local paging commands are intentionally excluded here; they are only
    permitted through ``SSHClient``'s private post-login helper.
    """
    verb = READ_VERBS.get(vendor) if isinstance(vendor, str) else None
    if verb is None:
        return f"no read verb registered for vendor {vendor!r}"
    for ch in FORBIDDEN_CHARS:
        if ch in command:
            return f"forbidden character {ch!r}"
    for ch in command:
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            return f"forbidden control character {ch!r}"
    if command != command.strip() or "  " in command:
        return "leading, trailing or double spaces"
    words = command.split(" ")
    if words[0] != verb:
        return f"must start with {verb!r}"
    if len(words) < 2:
        return f"bare {verb!r} with no target"
    return None
