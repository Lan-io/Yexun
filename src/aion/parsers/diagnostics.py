"""Lightweight SectionDiag contract and upstream reconciliation (LAN-281).

Stdlib-only module so ``aion.parsers.*`` never imports ``profiles``,
``vendors``, ``collect``, or ``ssh`` (enforced by
``tests/test_import_boundaries.py``).

Privacy is enforced by construction: ``unknown_tokens`` and ``notes`` accept
only finite controlled enum tags, and ``fallback_fields`` / ``inputs`` /
``section`` accept only snake_case identifiers. Raw CLI lines, IPs, hostnames,
MACs, serials, port descriptions, credentials, and exception text can never
enter a ``SectionDiag`` instance.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

DIAG_SCHEMA_VERSION = 1

DIAG_STATUS_OK = "ok"
DIAG_STATUS_FIELD_MISSING = "field_missing"
DIAG_STATUS_PARSE_PARTIAL = "parse_partial"
DIAG_STATUS_PARSE_FAILED = "parse_failed"
DIAG_STATUS_NOT_EVALUATED = "not_evaluated"

DiagStatus = Literal[
    "ok",
    "field_missing",
    "parse_partial",
    "parse_failed",
    "not_evaluated",
]

VALID_DIAG_STATUSES: frozenset[str] = frozenset(
    {
        DIAG_STATUS_OK,
        DIAG_STATUS_FIELD_MISSING,
        DIAG_STATUS_PARSE_PARTIAL,
        DIAG_STATUS_PARSE_FAILED,
        DIAG_STATUS_NOT_EVALUATED,
    }
)

MAX_UNKNOWN_TOKENS = 16
MAX_NOTES = 16

CONTROLLED_UNKNOWN_TOKENS: frozenset[str] = frozenset(
    {
        "unrecognized_interface_row",
        "unknown_interface_state",
        "backspace_residual",
        "unrecognized_cpu_line",
        "unrecognized_memory_line",
        "unrecognized_identity_line",
        "unrecognized_stack_line",
        "unrecognized_power_line",
        "unrecognized_fan_line",
        "unrecognized_temp_line",
        "unrecognized_alarm_line",
        "unrecognized_alarm_severity",
        "unrecognized_log_line",
        "unrecognized_trap_line",
        "invalid_log_timestamp",
        "invalid_trap_timestamp",
        "unrecognized_clock_line",
        "unrecognized_ntp_state",
        "non_table_output",
        "unparsed_table_rows",
        "declared_count_mismatch",
        "truncated_block",
    }
)

CONTROLLED_DIAG_NOTES: frozenset[str] = frozenset(
    {
        # Upstream command-layer attribution (reconciled against meta_<profile>.json)
        "upstream_not_collected",
        "upstream_command_failed",
        "upstream_confirmed_unsupported",
        "upstream_rejected_unconfirmed",
        "upstream_truncated",
        "upstream_blank_output",
        "upstream_partial_inputs",
        # Parser-level attribution
        "valid_empty_response",
        "explicit_no_alarm",
        "explicit_no_info",
        "no_alarm_command_for_vendor",
        "optional_field_missing",
        "required_structure_missing",
        "declared_count_mismatch",
        "backspace_residual_dropped",
        "partial_timestamp_parse",
        "timestamps_unparseable",
        "unrecognized_lines_present",
        "fallback_source_used",
        "inventory_fallback",
        "non_table_output",
        "unparsed_table_rows",
        "cli_reject_in_raw",
        "standalone_no_stack",
    }
)

_SAFE_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_SUPERSEDED_OK_NOTES = frozenset({"upstream_not_collected", "cli_reject_in_raw"})


def is_safe_field_name(value: object) -> bool:
    """True when ``value`` is a short snake_case identifier (never free text)."""
    return isinstance(value, str) and _SAFE_FIELD_RE.fullmatch(value) is not None


def _is_non_negative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _dedupe_capped(items: Sequence[str], limit: int | None = None) -> tuple[str, ...]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
        if limit is not None and len(out) >= limit:
            break
    return tuple(out)


@dataclass(frozen=True)
class SectionDiag:
    """Per-section parse diagnostic record (privacy-safe by construction)."""

    section: str
    status: DiagStatus
    inputs: tuple[str, ...] = ()
    candidate_lines: int = 0
    parsed_lines: int = 0
    unknown_lines: int = 0
    unknown_tokens: tuple[str, ...] = ()
    declared_count: int | None = None
    parsed_count: int | None = None
    fallback_fields: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not is_safe_field_name(self.section):
            raise ValueError(f"invalid section name: {self.section!r}")
        if self.status not in VALID_DIAG_STATUSES:
            raise ValueError(f"invalid diag status: {self.status!r}")
        for name, val in (
            ("candidate_lines", self.candidate_lines),
            ("parsed_lines", self.parsed_lines),
            ("unknown_lines", self.unknown_lines),
        ):
            if not _is_non_negative_int(val):
                raise ValueError(f"{name} must be a non-negative int, got {val!r}")
        if self.parsed_lines > self.candidate_lines:
            raise ValueError(
                f"parsed_lines ({self.parsed_lines}) exceeds candidate_lines ({self.candidate_lines})"
            )
        if self.unknown_lines > self.candidate_lines:
            raise ValueError(
                f"unknown_lines ({self.unknown_lines}) exceeds candidate_lines ({self.candidate_lines})"
            )
        for name, opt in (
            ("declared_count", self.declared_count),
            ("parsed_count", self.parsed_count),
        ):
            if opt is not None and not _is_non_negative_int(opt):
                raise ValueError(f"{name} must be None or a non-negative int, got {opt!r}")
        for item in self.inputs:
            if not is_safe_field_name(item):
                raise ValueError(f"invalid input command name: {item!r}")
        for item in self.fallback_fields:
            if not is_safe_field_name(item):
                raise ValueError(f"invalid fallback field name: {item!r}")
        if len(self.unknown_tokens) > MAX_UNKNOWN_TOKENS:
            raise ValueError(
                f"unknown_tokens exceeds limit {MAX_UNKNOWN_TOKENS}: {len(self.unknown_tokens)}"
            )
        for token in self.unknown_tokens:
            if token not in CONTROLLED_UNKNOWN_TOKENS:
                raise ValueError(f"uncontrolled unknown_token rejected: {token!r}")
        if len(self.notes) > MAX_NOTES:
            raise ValueError(f"notes exceeds limit {MAX_NOTES}: {len(self.notes)}")
        for note in self.notes:
            if note not in CONTROLLED_DIAG_NOTES:
                raise ValueError(f"uncontrolled diag note rejected: {note!r}")

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-ready dict with all 11 contract fields."""
        return {
            "section": self.section,
            "status": self.status,
            "inputs": list(self.inputs),
            "candidate_lines": self.candidate_lines,
            "parsed_lines": self.parsed_lines,
            "unknown_lines": self.unknown_lines,
            "unknown_tokens": list(self.unknown_tokens),
            "declared_count": self.declared_count,
            "parsed_count": self.parsed_count,
            "fallback_fields": list(self.fallback_fields),
            "notes": list(self.notes),
        }


def build_section_diag(
    *,
    section: str,
    status: DiagStatus,
    inputs: Sequence[str] = (),
    candidate_lines: int = 0,
    parsed_lines: int = 0,
    unknown_lines: int = 0,
    unknown_tokens: Sequence[str] = (),
    declared_count: int | None = None,
    parsed_count: int | None = None,
    fallback_fields: Sequence[str] = (),
    notes: Sequence[str] = (),
) -> SectionDiag:
    """Build a ``SectionDiag`` with order-preserving dedup and hard list caps."""
    return SectionDiag(
        section=section,
        status=status,
        inputs=_dedupe_capped(inputs),
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=_dedupe_capped(unknown_tokens, MAX_UNKNOWN_TOKENS),
        declared_count=declared_count,
        parsed_count=parsed_count,
        fallback_fields=_dedupe_capped(fallback_fields),
        notes=_dedupe_capped(notes, MAX_NOTES),
    )


def _command_section_index(
    command_metas: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Mapping[str, Any]], dict[str, tuple[str, ...]]]:
    by_name: dict[str, Mapping[str, Any]] = {}
    by_section: dict[str, list[str]] = {}
    for cmd in command_metas:
        name = cmd.get("name")
        if not isinstance(name, str) or not is_safe_field_name(name):
            continue
        by_name[name] = cmd
        sections_raw = cmd.get("sections")
        section_names: list[str] = []
        if isinstance(sections_raw, (list, tuple)):
            for sec in sections_raw:
                if isinstance(sec, str) and sec.strip() and sec.strip() not in section_names:
                    section_names.append(sec.strip())
        single = cmd.get("section")
        if isinstance(single, str) and single.strip() and single.strip() not in section_names:
            section_names.append(single.strip())
        for sec in section_names:
            bucket = by_section.setdefault(sec, [])
            if name not in bucket:
                bucket.append(name)
    return by_name, {sec: tuple(names) for sec, names in by_section.items()}


def _upstream_failure_notes(relevant: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    notes: list[str] = []
    if any(
        cmd.get("reject_status") == "confirmed_unsupported" or cmd.get("unsupported") is True
        for cmd in relevant
    ):
        notes.append("upstream_confirmed_unsupported")
    if any(
        cmd.get("reject_status") == "rejected_unconfirmed"
        or (cmd.get("rejected") is True and cmd.get("unsupported") is not True and cmd.get("reject_status") != "confirmed_unsupported")
        for cmd in relevant
    ):
        notes.append("upstream_rejected_unconfirmed")
    if any(not cmd.get("ok") and not cmd.get("rejected") for cmd in relevant):
        notes.append("upstream_command_failed")
    if any(cmd.get("truncated") is True for cmd in relevant):
        notes.append("upstream_truncated")
    if not notes:
        notes.append("upstream_command_failed")
    return _dedupe_capped(notes, MAX_NOTES)


def reconcile_section_diagnostics(
    section_diags: Sequence[SectionDiag],
    command_metas: Sequence[Mapping[str, Any]],
    *,
    identity_field_sources: Mapping[str, Any] | None = None,
) -> list[SectionDiag]:
    """Reconcile parser-layer diagnostics with LAN-280 command-layer metadata.

    Keeps command-layer failures strictly out of ``parse_failed``:
    - no matching collected command -> ``not_evaluated`` (``upstream_not_collected``)
    - no matching command succeeded -> ``not_evaluated`` with explicit upstream note
    - truncated successful command -> ``parse_partial`` (when otherwise ``ok``/``field_missing``)
    - inventory fallback on ``identity`` -> adds field name to ``fallback_fields``
      and ``inventory_fallback`` to ``notes`` without downgrading ``status``.
    """
    cmd_by_name, cmd_names_by_section = _command_section_index(command_metas)
    reconciled: list[SectionDiag] = []

    for diag in section_diags:
        effective_inputs = diag.inputs
        if diag.inputs and cmd_by_name:
            matched = tuple(n for n in diag.inputs if n in cmd_by_name)
            if matched:
                effective_inputs = matched
        elif not diag.inputs and "no_alarm_command_for_vendor" not in diag.notes:
            tagged = cmd_names_by_section.get(diag.section, ())
            if tagged:
                effective_inputs = tagged

        relevant = [cmd_by_name[n] for n in effective_inputs if n in cmd_by_name]

        if not relevant:
            if "no_alarm_command_for_vendor" in diag.notes:
                reconciled.append(
                    build_section_diag(
                        section=diag.section,
                        status=DIAG_STATUS_NOT_EVALUATED,
                        inputs=effective_inputs,
                        parsed_count=0,
                        notes=("no_alarm_command_for_vendor",),
                    )
                )
            else:
                reconciled.append(
                    build_section_diag(
                        section=diag.section,
                        status=DIAG_STATUS_NOT_EVALUATED,
                        inputs=effective_inputs,
                        notes=("upstream_not_collected",),
                    )
                )
            continue

        ok_cmds = [cmd for cmd in relevant if cmd.get("ok") is True]
        if not ok_cmds:
            reconciled.append(
                build_section_diag(
                    section=diag.section,
                    status=DIAG_STATUS_NOT_EVALUATED,
                    inputs=effective_inputs,
                    notes=_upstream_failure_notes(relevant),
                )
            )
            continue

        status: DiagStatus = diag.status
        notes = [n for n in diag.notes if n not in _SUPERSEDED_OK_NOTES]
        fallbacks = list(diag.fallback_fields)

        if len(ok_cmds) < len(relevant):
            notes.append("upstream_partial_inputs")

        if any(cmd.get("truncated") is True for cmd in ok_cmds):
            notes.append("upstream_truncated")
            if status in (DIAG_STATUS_OK, DIAG_STATUS_FIELD_MISSING):
                status = DIAG_STATUS_PARSE_PARTIAL

        if all(not cmd.get("nonblank", False) for cmd in ok_cmds) and status == DIAG_STATUS_NOT_EVALUATED:
            notes.append("upstream_blank_output")

        if diag.section == "identity" and isinstance(identity_field_sources, Mapping):
            for field_name in ("hostname", "model", "software_version"):
                if identity_field_sources.get(field_name) == "inventory":
                    fallbacks.append(field_name)
                    notes.append("inventory_fallback")

        reconciled.append(
            build_section_diag(
                section=diag.section,
                status=status,
                inputs=effective_inputs,
                candidate_lines=diag.candidate_lines,
                parsed_lines=diag.parsed_lines,
                unknown_lines=diag.unknown_lines,
                unknown_tokens=diag.unknown_tokens,
                declared_count=diag.declared_count,
                parsed_count=diag.parsed_count,
                fallback_fields=fallbacks,
                notes=notes,
            )
        )

    return reconciled


def build_diagnostics_document(
    *,
    device_id: str,
    vendor: str,
    profile: str,
    collection_date: str,
    sections: Sequence[SectionDiag],
) -> dict[str, Any]:
    """Build the top-level ``parse_diagnostics_<profile>.json`` payload."""
    return {
        "schema_version": DIAG_SCHEMA_VERSION,
        "device_id": device_id,
        "vendor": vendor,
        "profile": profile,
        "collection_date": collection_date,
        "sections": [item.to_dict() for item in sections],
    }
