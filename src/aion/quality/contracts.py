"""Minimal declarative contracts and controlled enums for ``aion.quality`` (LAN-282).

Keeps capability and field contracts compact and aligned with the six existing
parsers (Huawei / H3C / DPtech x basic / standard). Never infers that a device
lacks support when a contract is absent; missing contracts fail closed to
``not_evaluated`` with an explicit reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

QUALITY_SCHEMA_VERSION = 1

PROFILES: tuple[str, ...] = ("basic", "standard")

STATUS_EVALUATED = "evaluated"
STATUS_NOT_EVALUATED = "not_evaluated"

QualityStatus = Literal["evaluated", "not_evaluated"]

CONTROLLED_QUALITY_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_EVALUATED,
        STATUS_NOT_EVALUATED,
    }
)

UNKNOWN_BUCKET = "unknown"

# Controlled reason tags allowed in ``excluded_reasons`` and ``not_evaluated_reason``.
# No free text, paths, hostnames, IPs, or raw CLI snippets may appear here.
CONTROLLED_QUALITY_REASONS: frozenset[str] = frozenset(
    {
        # Collection / profile applicability
        "skipped",
        "not_attempted",
        "disabled",
        "profile_not_applicable",
        "no_collection_evidence",
        "meta_corrupt",
        # Commands
        "confirmed_unsupported",
        "no_command_records",
        "meta_missing",
        "all_commands_excluded",
        # Output completeness (raw verification)
        "raw_expired",
        "no_successful_commands",
        "meta_bytes_missing",
        "command_name_missing",
        "raw_file_missing",
        "size_mismatch",
        "truncated",
        "command_failed",
        # Section parsing & upstream attribution
        "diagnostics_missing",
        "diagnostics_corrupt",
        "all_sections_not_evaluated",
        "section_not_evaluated",
        "upstream_not_collected",
        "not_collected",
        "rejected_unconfirmed",
        "blank_output",
        "no_alarm_command_for_vendor",
        "other_not_evaluated",
        # Field coverage
        "field_contract_unavailable",
        "no_evaluated_sections",
        # Unknown line density
        "no_candidate_lines",
        # Capability coverage
        "capability_contract_unavailable",
        "all_capabilities_excluded",
    }
)

_SAFE_QUAL_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}(?:\.[a-z][a-z0-9_]{0,63})?$")


def is_safe_quality_identifier(value: object) -> bool:
    """True when ``value`` is a short snake_case section or ``section.field`` tag."""
    return isinstance(value, str) and _SAFE_QUAL_ID_RE.fullmatch(value) is not None


@dataclass(frozen=True)
class CapabilityContract:
    """Declared parser section capabilities for one ``(vendor, profile, device_type)``."""

    sections: tuple[str, ...]
    vendor_excluded: dict[str, str] = field(default_factory=dict)


_BASIC_SECTIONS: tuple[str, ...] = ("identity", "cpu", "memory", "interfaces")
_HUAWEI_STANDARD_SECTIONS: tuple[str, ...] = (
    "stack",
    "power",
    "fans",
    "temperature",
    "alarms",
    "traps",
    "logs",
    "clock",
    "ntp",
)
_H3C_STANDARD_SECTIONS: tuple[str, ...] = (
    "stack",
    "power",
    "fans",
    "temperature",
    "alarms",
    "logs",
    "clock",
    "ntp",
)
_DPTECH_STANDARD_SECTIONS: tuple[str, ...] = (
    "stack",
    "power",
    "fans",
    "temperature",
    "alarms",
    "logs",
    "clock",
    "ntp",
)
_DPTECH_STANDARD_TYPES: frozenset[str] = frozenset({"switch", "loadbalancer"})
_KNOWN_VENDORS: frozenset[str] = frozenset({"Huawei", "H3C", "DPtech"})


def capability_contract(
    vendor: str | None,
    profile: str,
    device_type: str | None = None,
) -> CapabilityContract | None:
    """Return declared parser sections for ``(vendor, profile, device_type)``, or ``None``.

    Returns ``None`` whenever no explicit contract exists (unknown vendor,
    unknown profile, or DPtech standard with unknown/unsupported ``device_type``).
    Callers must treat ``None`` as ``capability_contract_unavailable`` and never
    infer unsupported or 100% coverage.
    """
    v = (vendor or "").strip()
    p = (profile or "").strip().lower()
    dtype = (device_type or "").strip().lower()
    if v not in _KNOWN_VENDORS:
        return None
    if p == "basic":
        return CapabilityContract(sections=_BASIC_SECTIONS)
    if p == "standard":
        if v == "Huawei":
            return CapabilityContract(sections=_HUAWEI_STANDARD_SECTIONS)
        if v == "H3C":
            return CapabilityContract(sections=_H3C_STANDARD_SECTIONS)
        if v == "DPtech":
            if dtype in _DPTECH_STANDARD_TYPES:
                return CapabilityContract(
                    sections=_DPTECH_STANDARD_SECTIONS,
                    vendor_excluded={"alarms": "no_alarm_command_for_vendor"},
                )
            return None
    return None


def is_known_profile_inapplicable(
    vendor: str | None,
    profile: str,
    device_type: str | None = None,
) -> bool:
    """True only when the codebase explicitly does not implement ``profile`` for this type.

    Unknown vendor or unknown ``device_type`` returns ``False`` so missing
    contracts stay ``not_evaluated/capability_contract_unavailable`` instead of
    being silently dropped as inapplicable.
    """
    v = (vendor or "").strip()
    p = (profile or "").strip().lower()
    dtype = (device_type or "").strip().lower()
    if p == "standard" and v == "DPtech":
        return bool(dtype) and dtype != UNKNOWN_BUCKET and dtype not in _DPTECH_STANDARD_TYPES
    return False


FieldKind = Literal[
    "non_empty_str",
    "non_empty_str_or_num",
    "number",
    "bool",
    "count_ge_0",
    "count_with_items",
    "interfaces_physical_total",
    "list",
    "non_empty_list",
    "log_count",
    "log_time_filter",
]


@dataclass(frozen=True)
class FieldSpec:
    """One core structured field evaluated in Dimension 5 (field coverage)."""

    name: str
    file: str
    kind: FieldKind
    subkey: str | None = None
    allow_empty_notes: tuple[str, ...] = ()
    check_identity_source: bool = False
    reject_on_parse_failed: bool = True


# Core fields consumed by daily reports, risk_engine, registration, and cockpit.
# Basic ``identity.hostname`` is intentionally excluded from the device-parsed
# field denominator because none of the three basic parsers extract ``hostname``
# from ``display/show version`` (it is always enriched from inventory); inventory
# provenance for hostname/model/software_version is still surfaced in
# ``inventory_fallback_fields``.
_SECTION_FIELD_CONTRACTS: dict[tuple[str, str], tuple[FieldSpec, ...]] = {
    ("basic", "identity"): (
        FieldSpec(
            name="model",
            file="identity.json",
            kind="non_empty_str",
            check_identity_source=True,
            reject_on_parse_failed=False,
        ),
        FieldSpec(
            name="software_version",
            file="identity.json",
            kind="non_empty_str",
            check_identity_source=True,
            reject_on_parse_failed=False,
        ),
        FieldSpec(
            name="uptime",
            file="identity.json",
            kind="non_empty_str",
            reject_on_parse_failed=False,
        ),
        FieldSpec(
            name="serial_number",
            file="identity.json",
            kind="non_empty_str",
            reject_on_parse_failed=False,
        ),
    ),
    ("basic", "cpu"): (
        FieldSpec(
            name="system_cpu_usage_percent",
            file="resources.json",
            subkey="cpu",
            kind="number",
        ),
    ),
    ("basic", "memory"): (
        FieldSpec(
            name="memory_using_percent",
            file="resources.json",
            subkey="memory",
            kind="number",
        ),
        FieldSpec(
            name="total",
            file="resources.json",
            subkey="memory",
            kind="non_empty_str_or_num",
            reject_on_parse_failed=False,
        ),
        FieldSpec(
            name="used",
            file="resources.json",
            subkey="memory",
            kind="non_empty_str_or_num",
            reject_on_parse_failed=False,
        ),
    ),
    ("basic", "interfaces"): (
        FieldSpec(
            name="total",
            file="interfaces.json",
            kind="count_ge_0",
            allow_empty_notes=("valid_empty_response",),
        ),
        FieldSpec(
            name="physical_total",
            file="interfaces.json",
            kind="interfaces_physical_total",
            allow_empty_notes=("valid_empty_response",),
        ),
        FieldSpec(
            name="interfaces_sample",
            file="interfaces.json",
            kind="list",
            allow_empty_notes=("valid_empty_response",),
        ),
    ),
    ("standard", "stack"): (
        FieldSpec(
            name="stack_type",
            file="stack.json",
            kind="non_empty_str",
        ),
        FieldSpec(
            name="members",
            file="stack.json",
            kind="list",
            allow_empty_notes=("standalone_no_stack",),
        ),
    ),
    ("standard", "power"): (
        FieldSpec(
            name="items",
            file="environment.json",
            subkey="power",
            kind="non_empty_list",
        ),
        FieldSpec(
            name="present",
            file="environment.json",
            subkey="power",
            kind="count_with_items",
        ),
    ),
    ("standard", "fans"): (
        FieldSpec(
            name="items",
            file="environment.json",
            subkey="fans",
            kind="non_empty_list",
        ),
        FieldSpec(
            name="present",
            file="environment.json",
            subkey="fans",
            kind="count_with_items",
        ),
    ),
    ("standard", "temperature"): (
        FieldSpec(
            name="items",
            file="environment.json",
            subkey="temperature",
            kind="non_empty_list",
        ),
        FieldSpec(
            name="max_c",
            file="environment.json",
            subkey="temperature",
            kind="number",
        ),
        FieldSpec(
            name="abnormal",
            file="environment.json",
            subkey="temperature",
            kind="count_with_items",
        ),
    ),
    ("standard", "alarms"): (
        FieldSpec(
            name="active_count",
            file="alarms.json",
            kind="count_ge_0",
            allow_empty_notes=("valid_empty_response", "explicit_no_alarm"),
        ),
        FieldSpec(
            name="active_sample",
            file="alarms.json",
            kind="list",
            allow_empty_notes=("valid_empty_response", "explicit_no_alarm"),
        ),
    ),
    ("standard", "traps"): (
        FieldSpec(
            name="trap_count",
            file="alarms.json",
            kind="count_ge_0",
            allow_empty_notes=("valid_empty_response",),
        ),
    ),
    ("standard", "logs"): (
        FieldSpec(
            name="log_count",
            file="alarms.json",
            kind="log_count",
            allow_empty_notes=("valid_empty_response",),
        ),
        FieldSpec(
            name="time_filter",
            file="alarms.json",
            kind="log_time_filter",
            allow_empty_notes=("valid_empty_response",),
        ),
    ),
    ("standard", "clock"): (
        FieldSpec(
            name="device_time",
            file="clock.json",
            kind="non_empty_str",
        ),
        FieldSpec(
            name="timezone",
            file="clock.json",
            kind="non_empty_str",
            reject_on_parse_failed=False,
        ),
    ),
    ("standard", "ntp"): (
        FieldSpec(
            name="ntp_synchronized",
            file="clock.json",
            kind="bool",
        ),
        FieldSpec(
            name="ntp_detail",
            file="clock.json",
            kind="non_empty_str",
        ),
    ),
}


def section_field_contract(
    vendor: str | None,
    profile: str,
    section: str,
    device_type: str | None = None,
) -> tuple[FieldSpec, ...] | None:
    """Return applicable ``FieldSpec`` tuple for ``(vendor, profile, section)``, or ``None``."""
    cap = capability_contract(vendor, profile, device_type)
    if cap is None:
        return None
    if section not in cap.sections or section in cap.vendor_excluded:
        return None
    return _SECTION_FIELD_CONTRACTS.get((profile.strip().lower(), section))
