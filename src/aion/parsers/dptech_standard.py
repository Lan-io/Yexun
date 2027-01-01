"""DPtech LSW + ADX parsers for the standard profile (self-written, no ntc)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from aion.cli_reject import is_cli_rejected
from aion.parsers._common import (
    DEFAULT_TZ,
    alarms_payload,
    count_timestamp_outcomes,
    env_source,
    filter_recent_lines,
    has_no_info_notice,
    is_backspace_garbage,
    is_separator_line,
    iso_offset_colon,
    matching_lines,
    month_number,
    output_text as _text,
    resolve_reference,
    section_inputs,
)
from aion.parsers.diagnostics import (
    DIAG_STATUS_FIELD_MISSING,
    DIAG_STATUS_NOT_EVALUATED,
    DIAG_STATUS_OK,
    DIAG_STATUS_PARSE_FAILED,
    DIAG_STATUS_PARSE_PARTIAL,
    SectionDiag,
    build_section_diag,
)
from aion.thresholds import DEFAULT_THRESHOLDS

_DP_ENV_SECTION_HDR_RE = re.compile(r"^(Temperature|Fan|Power|CF-card)\b.*:\s*$", re.IGNORECASE)
_DP_TEMP_COL_HDR_RE = re.compile(r"^Slot\s+ID\b.*\bTemperature\b", re.IGNORECASE)
_DP_VSM_BOILERPLATE_RE = re.compile(
    r"^(?:The\s+current\s+status\s*:|The\s+VSM\b|There\s+is\s+no\s+VSM\b)",
    re.IGNORECASE,
)


def _dptech_env_subsection_lines(text: str, heading_prefix: str) -> list[str]:
    """Extract raw lines belonging to one ``show environment`` subsection.

    Prevents Temperature / Fan / CF-card rows from being counted as unknown
    lines when diagnosing another subsection.
    """
    selected: list[str] = []
    active = False
    prefix_low = heading_prefix.lower()
    for raw in text.splitlines():
        stripped = raw.strip()
        hdr = _DP_ENV_SECTION_HDR_RE.match(stripped)
        if hdr:
            active = hdr.group(1).lower() == prefix_low
            continue
        if active:
            selected.append(raw)
    return selected

_ENV_INPUTS = {
    "power": ("power", "environment"),
    "fans": ("fan", "environment"),
    "temperature": ("environment",),
}
_ALARM_INPUTS = {"alarms": (), "logs": ("log",)}
_CLOCK_INPUTS = {"ntp": ("ntp",)}


def standard_section_inputs() -> dict[str, tuple[str, ...]]:
    """Declared standard section -> candidate command names (single source of truth)."""
    return {**_ENV_INPUTS, **_ALARM_INPUTS, **_CLOCK_INPUTS}

# | 2026-08-15 00:04:01  | Notifications | SYSM | ...
_LOG_TS_RE = re.compile(
    r"\|?\s*(?P<date>\d{4}-\d{2}-\d{2})\s+(?P<time>\d{2}:\d{2}:\d{2})"
)

# Sun Aug 16 20:52:44 2026 GMT +8:00
_CLOCK_RE = re.compile(
    r"(?P<dow>[A-Za-z]{3})\s+(?P<mon>[A-Za-z]{3})\s+(?P<day>\d{1,2})\s+"
    r"(?P<hh>\d{2}):(?P<mi>\d{2}):(?P<ss>\d{2})\s+(?P<year>\d{4})"
    r"(?:\s+GMT\s*(?P<tzh>[+-]\d{1,2}):(?P<tzm>\d{2}))?"
)

_VSM_ID_RE = re.compile(r"VSM ID is:\s*(\d+)", re.IGNORECASE)
_VSM_MODE_RE = re.compile(r"VSM mode is:\s*(\S+)", re.IGNORECASE)
_SEP_RE = re.compile(r"^[\-+]{8,}\s*$")

_PWR_RE = re.compile(
    r"Frame\[(?P<frame>\d+)\]\s*power\[(?P<id>\d+)\]\s*status:\s*(?P<state>\S+)",
    re.IGNORECASE,
)
_PWR_BOX_RE = re.compile(
    r"Power\[(?P<id>\d+)\]\s*status:\s*(?P<state>\S+)",
    re.IGNORECASE,
)
_FAN_RE = re.compile(
    r"Frame\[(?P<frame>\d+)\]\s*fan\[(?P<id>\d+)\]\s*status:\s*(?P<state>\S+)",
    re.IGNORECASE,
)
_FAN_BOX_RE = re.compile(
    r"Fan\[(?P<id>\d+)\]\s*status:\s*(?P<state>\S+)",
    re.IGNORECASE,
)
_TEMP_RE = re.compile(
    r"^(?P<slot>\d+)\s+(?P<board>\S+)\s+"
    r"(?P<board_t>-?\d+)\s+(?P<cpu_t>-?\d+)\s+(?P<sw_t>-?\d+)\s*$"
)

# DPtech environment table has no per-sensor Normal/Abnormal column.
# The cutoff is the shared default ``thresholds.temp_abnormal_c`` (70).
# Parsing does not read settings.yaml, so a non-default value does not
# regrade JSON that was already written.
TEMP_ABNORMAL_C = int(DEFAULT_THRESHOLDS.temp_abnormal_c)

_FAN_GEAR_RE = re.compile(r"Fan gear:\s*(\S+)", re.IGNORECASE)
_FAN_SPEED_RE = re.compile(r"Fan speed\(R/min\):\s*(\S+)", re.IGNORECASE)


def parse_dptech_standard(
    raw_outputs: dict[str, str],
    *,
    now: datetime | None = None,
    diagnostics: list[SectionDiag] | None = None,
) -> dict[str, Any]:
    """
    Parse DPtech LSW / ADX standard outputs into stack / environment / alarms / clock.

    Missing or unparseable fields become null / [] / 0; never raises.
    Raw keys ``ha`` / ``ha_config`` → stack_type='hotbackup'.
    Raw key ``stack`` (VSM) → stack_type='vsm'.
    No independent alarm command: active_count=0.
    When ``diagnostics`` is provided, appends one ``SectionDiag`` per section
    without altering the returned business payload.
    """
    outputs = raw_outputs or {}
    stack, stack_diag = _parse_stack_with_diag(outputs)
    environment, env_diags = _parse_environment_with_diag(outputs)
    clock, clock_diag, ntp_diag = _parse_clock_with_diag(outputs)
    ref = resolve_reference(now, clock.get("device_time"))
    alarms, alarms_diag, logs_diag = _parse_alarms_with_diag(outputs, ref=ref)
    if diagnostics is not None:
        diagnostics.extend(
            (stack_diag, *env_diags, alarms_diag, logs_diag, clock_diag, ntp_diag)
        )
    return {
        "stack": stack,
        "environment": environment,
        "alarms": alarms,
        "clock": clock,
    }


def _parse_stack(outputs: dict[str, str]) -> dict[str, Any]:
    stack, _diag = _parse_stack_with_diag(outputs)
    return stack


def _parse_stack_with_diag(outputs: dict[str, str]) -> tuple[dict[str, Any], SectionDiag]:
    ha = _text(outputs, "ha")
    ha_cfg = _text(outputs, "ha_config")
    if ha.strip() or ha_cfg.strip():
        stack_result = _parse_hotbackup(ha, ha_cfg)
        ha_usable = bool(ha.strip()) and not is_cli_rejected(ha)
        cfg_usable = bool(ha_cfg.strip()) and not is_cli_rejected(ha_cfg)
        inputs: tuple[str, ...] = ("ha", "ha_config")
        if not ha_usable and not cfg_usable:
            return stack_result, build_section_diag(
                section="stack",
                status=DIAG_STATUS_NOT_EVALUATED,
                inputs=inputs,
                notes=("cli_reject_in_raw",),
            )
        state_kv = _kv_lines(ha)
        cfg_kv = _kv_lines(ha_cfg)
        fallbacks: list[str] = []
        if not state_kv.get("local priority") and cfg_kv.get("init priority"):
            fallbacks.append("priority")
        if not state_kv.get("hotbackup mode") and cfg_kv.get("hotb type"):
            fallbacks.append("mode")
        unknown_lines = 0
        backspace_found = False
        parsed_kv = 0
        for block in (ha, ha_cfg):
            if not block.strip() or is_cli_rejected(block):
                continue
            for raw in block.splitlines():
                if not raw.strip():
                    continue
                if is_backspace_garbage(raw):
                    unknown_lines += 1
                    backspace_found = True
                    continue
                stripped = raw.strip()
                if is_separator_line(stripped):
                    continue
                if ":" in stripped:
                    parsed_kv += 1
                else:
                    unknown_lines += 1
        unknown_tokens: list[str] = []
        notes_list: list[str] = []
        if fallbacks:
            notes_list.append("fallback_source_used")
        if backspace_found:
            unknown_tokens.append("backspace_residual")
            notes_list.append("backspace_residual_dropped")
        if unknown_lines > (1 if backspace_found else 0) or (unknown_lines > 0 and not backspace_found):
            unknown_tokens.append("unrecognized_stack_line")
            notes_list.append("unrecognized_lines_present")
        members = stack_result["members"]
        candidate_lines = parsed_kv + unknown_lines
        if not members:
            status = DIAG_STATUS_PARSE_FAILED
            candidate_lines = max(candidate_lines, 1)
            unknown_lines = max(unknown_lines, 1)
            unknown_tokens.append("unrecognized_stack_line")
            notes_list.append("required_structure_missing")
        elif unknown_lines > 0:
            status = DIAG_STATUS_PARSE_PARTIAL
        elif members[0].get("role") is None:
            status = DIAG_STATUS_FIELD_MISSING
            notes_list.append("optional_field_missing")
        else:
            status = DIAG_STATUS_OK
        return stack_result, build_section_diag(
            section="stack",
            status=status,
            inputs=inputs,
            candidate_lines=candidate_lines,
            parsed_lines=parsed_kv,
            unknown_lines=unknown_lines,
            unknown_tokens=unknown_tokens,
            parsed_count=len(members),
            fallback_fields=fallbacks,
            notes=notes_list,
        )

    text = _text(outputs, "stack")
    members = _parse_vsm_members(text)
    if members:
        stack_result = {"stack_type": "vsm", "members": members, "raw_source": "stack"}
    elif text.strip():
        stack_result = {"stack_type": "vsm", "members": [], "raw_source": "stack"}
    else:
        stack_result = {"stack_type": None, "members": [], "raw_source": None}

    if "ha" in outputs or "ha_config" in outputs:
        inputs = ("ha", "ha_config")
    elif "stack" in outputs:
        inputs = ("stack",)
    else:
        inputs = ()

    if not text.strip() or is_cli_rejected(text):
        return stack_result, build_section_diag(
            section="stack",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else (),
        )

    unknown_lines = 0
    backspace_found = False
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if is_backspace_garbage(raw):
            unknown_lines += 1
            backspace_found = True
            continue
        stripped = raw.strip()
        if is_separator_line(stripped) or _SEP_RE.match(stripped) or _DP_VSM_BOILERPLATE_RE.match(stripped):
            continue
        if _VSM_ID_RE.search(stripped) or _VSM_MODE_RE.search(stripped):
            continue
        unknown_lines += 1

    unknown_tokens = []
    notes_list = []
    if backspace_found:
        unknown_tokens.append("backspace_residual")
        notes_list.append("backspace_residual_dropped")
    if unknown_lines > 0 and not (backspace_found and unknown_lines == 1):
        unknown_tokens.append("unrecognized_stack_line")
        notes_list.append("unrecognized_lines_present")
    parsed_lines = len(members)
    candidate_lines = parsed_lines + unknown_lines
    if not members:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens.append("unrecognized_stack_line")
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return stack_result, build_section_diag(
        section="stack",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=len(members),
        notes=notes_list,
    )


def _kv_lines(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        if ":" not in raw:
            continue
        key, _, value = raw.partition(":")
        norm = re.sub(r"\s+", " ", key.strip().lower())
        if not norm:
            continue
        out[norm] = value.strip()
    return out


def _int_or_none(value: str | None) -> int | None:
    if value is None:
        return None
    m = re.search(r"-?\d+", value)
    if not m:
        return None
    try:
        return int(m.group(0))
    except ValueError:
        return None


def _parse_hotbackup(ha: str, ha_cfg: str) -> dict[str, Any]:
    state = _kv_lines(ha)
    cfg = _kv_lines(ha_cfg)
    role_raw = (state.get("state") or "").strip()
    role = role_raw.capitalize() if role_raw else None
    priority = _int_or_none(
        state.get("local priority") or cfg.get("init priority")
    )
    mode = (state.get("hotbackup mode") or cfg.get("hotb type") or "").strip() or None
    enabled_raw = (state.get("hotbackup") or cfg.get("hotbackup") or "").strip().lower()
    enabled: bool | None
    if enabled_raw in ("enable", "enabled"):
        enabled = True
    elif enabled_raw in ("disable", "disabled"):
        enabled = False
    else:
        enabled = None
    member: dict[str, Any] = {
        "chassis_id": None,
        "role": role,
        "priority": priority,
        "mode": mode,
        "enabled": enabled,
        "neighbor_priority": _int_or_none(state.get("neighbor priority")),
        "heartbeat_if": cfg.get("heartbeat ifname") or None,
        "sync_port": cfg.get("sync port") or None,
    }
    members = (
        [member]
        if any(
            member[k] is not None
            for k in ("role", "priority", "mode", "enabled")
        )
        else []
    )
    sources: list[str] = []
    if ha.strip():
        sources.append("ha")
    if ha_cfg.strip():
        sources.append("ha_config")
    return {
        "stack_type": "hotbackup",
        "members": members,
        "raw_source": "+".join(sources) if sources else "ha",
    }


def _parse_vsm_members(text: str) -> list[dict[str, Any]]:
    members: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    in_list = False
    for raw in text.splitlines():
        line = raw.strip()
        if _SEP_RE.match(line):
            if current.get("chassis_id") is not None:
                members.append(current)
                current = {}
            in_list = True
            continue
        if not in_list:
            continue
        mid = _VSM_ID_RE.search(line)
        if mid:
            current["chassis_id"] = int(mid.group(1))
        mode = _VSM_MODE_RE.search(line)
        if mode:
            current["role"] = mode.group(1).rstrip(".").capitalize()
            current["priority"] = None
    if current.get("chassis_id") is not None:
        members.append(current)
    return members


def _parse_environment(outputs: dict[str, str]) -> dict[str, Any]:
    env, _diags = _parse_environment_with_diag(outputs)
    return env


def _parse_environment_with_diag(
    outputs: dict[str, str],
) -> tuple[dict[str, Any], tuple[SectionDiag, SectionDiag, SectionDiag]]:
    env_text = _text(outputs, "environment")
    env_usable = bool(env_text.strip()) and not is_cli_rejected(env_text)
    primary_power = _text(outputs, "power")
    power_primary_usable = bool(primary_power.strip()) and not is_cli_rejected(primary_power)
    if power_primary_usable:
        power_text = primary_power
        power_name = "power"
        power_fallback = False
    elif env_usable:
        power_text = env_text
        power_name = "environment"
        power_fallback = True
    else:
        power_text = primary_power if primary_power.strip() else env_text
        power_name = "power" if primary_power.strip() else "environment"
        power_fallback = False
    primary_fan = _text(outputs, "fan")
    fan_primary_usable = bool(primary_fan.strip()) and not is_cli_rejected(primary_fan)
    if fan_primary_usable:
        fan_text = primary_fan
        fan_name = "fan"
        fan_fallback = False
    elif env_usable:
        fan_text = env_text
        fan_name = "environment"
        fan_fallback = True
    else:
        fan_text = primary_fan if primary_fan.strip() else env_text
        fan_name = "fan" if primary_fan.strip() else "environment"
        fan_fallback = False
    power = _parse_power(power_text)
    power["source"] = env_source(power_text, power_name, kind="power")
    fans = _parse_fans(fan_text)
    fans["source"] = env_source(fan_text, fan_name, kind="fan")
    temp = _parse_temperature(
        env_text,
        source=env_source(env_text, "environment", kind="temperature"),
    )
    power_diag = _diag_dptech_power(
        power_text, power, used_fallback=power_fallback
    )
    fan_diag = _diag_dptech_fans(
        fan_text, fans, used_fallback=fan_fallback
    )
    temp_diag = _diag_dptech_temperature(env_text, temp)
    return (
        {
            "power": power,
            "fans": fans,
            "temperature": temp,
            "inputs": section_inputs(_ENV_INPUTS),
        },
        (power_diag, fan_diag, temp_diag),
    )


def _diag_dptech_power(text: str, parsed: dict[str, Any], *, used_fallback: bool) -> SectionDiag:
    inputs = _ENV_INPUTS["power"]
    if not text.strip() or is_cli_rejected(text):
        return build_section_diag(
            section="power",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else (),
        )
    if has_no_info_notice(text, kind="power"):
        return build_section_diag(
            section="power",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=inputs,
            parsed_count=0,
            fallback_fields=("power",) if used_fallback else (),
            notes=("explicit_no_info", *(["fallback_source_used"] if used_fallback else [])),
        )
    lines = _dptech_env_subsection_lines(text, "Power") if used_fallback else text.splitlines()
    unknown_lines = 0
    backspace_found = False
    other_unknown = False
    for raw in lines:
        if not raw.strip():
            continue
        if is_backspace_garbage(raw):
            unknown_lines += 1
            backspace_found = True
            continue
        stripped = raw.strip()
        if is_separator_line(stripped) or _DP_ENV_SECTION_HDR_RE.match(stripped):
            continue
        if _PWR_RE.search(stripped) or ("frame[" not in stripped.lower() and _PWR_BOX_RE.search(stripped)):
            continue
        unknown_lines += 1
        other_unknown = True

    count = int(parsed["count"])
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    if used_fallback:
        notes_list.append("fallback_source_used")
    if backspace_found:
        unknown_tokens.append("backspace_residual")
        notes_list.append("backspace_residual_dropped")
    if other_unknown:
        unknown_tokens.append("unrecognized_power_line")
        notes_list.append("unrecognized_lines_present")
    parsed_lines = count
    candidate_lines = parsed_lines + unknown_lines
    if count == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens.append("unrecognized_power_line")
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="power",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=count,
        fallback_fields=("power",) if used_fallback else (),
        notes=notes_list,
    )


def _diag_dptech_fans(text: str, parsed: dict[str, Any], *, used_fallback: bool) -> SectionDiag:
    inputs = _ENV_INPUTS["fans"]
    if not text.strip() or is_cli_rejected(text):
        return build_section_diag(
            section="fans",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else (),
        )
    if has_no_info_notice(text, kind="fan"):
        return build_section_diag(
            section="fans",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=inputs,
            parsed_count=0,
            fallback_fields=("fans",) if used_fallback else (),
            notes=("explicit_no_info", *(["fallback_source_used"] if used_fallback else [])),
        )
    lines = _dptech_env_subsection_lines(text, "Fan") if used_fallback else text.splitlines()
    unknown_lines = 0
    backspace_found = False
    other_unknown = False
    for raw in lines:
        if not raw.strip():
            continue
        if is_backspace_garbage(raw):
            unknown_lines += 1
            backspace_found = True
            continue
        stripped = raw.strip()
        if is_separator_line(stripped) or _DP_ENV_SECTION_HDR_RE.match(stripped):
            continue
        if _FAN_RE.search(stripped) or ("frame[" not in stripped.lower() and _FAN_BOX_RE.search(stripped)):
            continue
        unknown_lines += 1
        other_unknown = True

    count = int(parsed["count"])
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    if used_fallback:
        notes_list.append("fallback_source_used")
    if backspace_found:
        unknown_tokens.append("backspace_residual")
        notes_list.append("backspace_residual_dropped")
    if other_unknown:
        unknown_tokens.append("unrecognized_fan_line")
        notes_list.append("unrecognized_lines_present")
    parsed_lines = count
    candidate_lines = parsed_lines + unknown_lines
    if count == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens.append("unrecognized_fan_line")
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="fans",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=count,
        fallback_fields=("fans",) if used_fallback else (),
        notes=notes_list,
    )


def _diag_dptech_temperature(text: str, parsed: dict[str, Any]) -> SectionDiag:
    inputs = _ENV_INPUTS["temperature"]
    if not text.strip() or is_cli_rejected(text):
        return build_section_diag(
            section="temperature",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else (),
        )
    if has_no_info_notice(text, kind="temperature"):
        return build_section_diag(
            section="temperature",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=inputs,
            parsed_count=0,
            notes=("explicit_no_info",),
        )
    sub_lines = _dptech_env_subsection_lines(text, "Temperature")
    lines = sub_lines if sub_lines else text.splitlines()
    matched_rows = 0
    unknown_lines = 0
    backspace_found = False
    other_unknown = False
    for raw in lines:
        if not raw.strip():
            continue
        if is_backspace_garbage(raw):
            unknown_lines += 1
            backspace_found = True
            continue
        stripped = raw.strip()
        if (
            is_separator_line(stripped)
            or _DP_TEMP_COL_HDR_RE.match(stripped)
            or _DP_ENV_SECTION_HDR_RE.match(stripped)
        ):
            continue
        if _TEMP_RE.match(stripped):
            matched_rows += 1
            continue
        unknown_lines += 1
        other_unknown = True

    count = int(parsed["count"])
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    if backspace_found:
        unknown_tokens.append("backspace_residual")
        notes_list.append("backspace_residual_dropped")
    if other_unknown:
        unknown_tokens.append("unrecognized_temp_line")
        notes_list.append("unrecognized_lines_present")
    candidate_lines = matched_rows + unknown_lines
    if count == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens.append("unrecognized_temp_line")
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="temperature",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=matched_rows,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=count,
        notes=notes_list,
    )


def _parse_power(text: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for raw in text.splitlines():
        m = _PWR_RE.search(raw)
        chassis: int | None
        pwr_id: str | None = None
        state: str | None = None
        if m:
            chassis = int(m.group("frame"))
            pwr_id = m.group("id")
            state = m.group("state").rstrip(".")
        elif "frame[" not in raw.lower():
            box = _PWR_BOX_RE.search(raw)
            if not box:
                continue
            chassis = None
            pwr_id = box.group("id")
            state = box.group("state").rstrip(".")
        else:
            continue
        if pwr_id is None or state is None:
            continue
        state_key = state.lower()
        if state_key == "absent":
            online = "Absent"
        elif state_key == "normal":
            online = "Present"
        else:
            # Keep Abnormal (and any other non-absent word) visible. Mapping
            # it to Absent made the registration sheet treat a fault as an
            # empty slot.
            online = state
        items.append(
            {
                "chassis": chassis,
                "id": f"PWR{pwr_id}",
                "online": online,
                "mode": None,
                "state": state,
                "role": None,
            }
        )
    present = sum(1 for i in items if str(i["state"]).lower() != "absent")
    supplying = sum(1 for i in items if str(i["state"]).lower() == "normal")
    return {
        "present": present,
        "supplying": supplying,
        "count": len(items),
        "items": items,
    }


def _parse_fans(text: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for raw in text.splitlines():
        m = _FAN_RE.search(raw)
        chassis: int | None
        fan_id: str | None = None
        state: str | None = None
        if m:
            chassis = int(m.group("frame"))
            fan_id = m.group("id")
            state = m.group("state").rstrip(".")
        elif "frame[" not in raw.lower():
            box = _FAN_BOX_RE.search(raw)
            if not box:
                continue
            chassis = None
            fan_id = box.group("id")
            state = box.group("state").rstrip(".")
        else:
            continue
        if fan_id is None or state is None:
            continue
        gear = None
        speed = None
        g = _FAN_GEAR_RE.search(raw)
        if g:
            gear = g.group(1).rstrip(".")
        s = _FAN_SPEED_RE.search(raw)
        if s:
            speed = s.group(1).rstrip(".")
        items.append(
            {
                "chassis": chassis,
                "id": f"FAN{fan_id}",
                "online": "Present" if state.lower() == "normal" else state,
                "speed": speed,
                "mode": gear,
                "state": state,
            }
        )
    present = sum(1 for i in items if str(i["state"]).lower() != "absent")
    return {"present": present, "count": len(items), "items": items}


def _parse_temperature(text: str, *, source: str | None) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for raw in text.splitlines():
        m = _TEMP_RE.match(raw.strip())
        if not m:
            continue
        slot = int(m.group("slot"))
        for name, val in (
            ("board", int(m.group("board_t"))),
            ("cpu", int(m.group("cpu_t"))),
            ("switch-chip", int(m.group("sw_t"))),
        ):
            abnormal_item = val >= TEMP_ABNORMAL_C
            items.append(
                {
                    "chassis": None,
                    "slot": slot,
                    "sensor": name,
                    "status": "Abnormal" if abnormal_item else "Normal",
                    "current_c": val,
                    "upper_c": None,
                }
            )
    currents = [i["current_c"] for i in items]
    abnormal = sum(1 for i in items if str(i["status"]).lower() != "normal")
    return {
        "source": source,
        "count": len(items),
        "abnormal": abnormal,
        "max_c": max(currents) if currents else None,
        "items": items,
    }


def _parse_alarms(outputs: dict[str, str], *, ref: datetime) -> dict[str, Any]:
    payload, _alarms_diag, _logs_diag = _parse_alarms_with_diag(outputs, ref=ref)
    return payload


def _parse_alarms_with_diag(
    outputs: dict[str, str],
    *,
    ref: datetime,
) -> tuple[dict[str, Any], SectionDiag, SectionDiag]:
    # No independent alarm command; do not invent active rows from syslog.
    log_text = _text(outputs, "log")
    log_lines = matching_lines(log_text, _LOG_TS_RE)
    default_tz = ref.tzinfo or DEFAULT_TZ

    def _ts(line: str) -> datetime | None:
        return parse_dptech_log_timestamp(line, default_tz)

    recent = filter_recent_lines(log_lines, _ts, ref)
    payload = alarms_payload(
        active_lines=[],
        trap_count=0,
        log_lines=log_lines,
        time_filter=recent.time_filter,
        recent_count=recent.count,
        sample=recent.sample,
        max_severity=None,
        events=recent.events,
        inputs=_ALARM_INPUTS,
    )
    alarms_diag = build_section_diag(
        section="alarms",
        status=DIAG_STATUS_NOT_EVALUATED,
        inputs=(),
        parsed_count=0,
        notes=("no_alarm_command_for_vendor",),
    )
    if "log" not in outputs:
        logs_diag = build_section_diag(
            section="logs",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_ALARM_INPUTS["logs"],
            notes=("upstream_not_collected",),
        )
    elif log_text.strip() and is_cli_rejected(log_text):
        logs_diag = build_section_diag(
            section="logs",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_ALARM_INPUTS["logs"],
            notes=("cli_reject_in_raw",),
        )
    elif not log_text.strip():
        logs_diag = build_section_diag(
            section="logs",
            status=DIAG_STATUS_OK,
            inputs=_ALARM_INPUTS["logs"],
            parsed_count=0,
            notes=("valid_empty_response",),
        )
    else:
        valid_ts, invalid_ts = count_timestamp_outcomes(log_lines, _ts)
        unmatched_body = 0
        backspace_found = False
        other_unknown = False
        for raw in log_text.splitlines():
            if not raw.strip():
                continue
            if is_backspace_garbage(raw):
                unmatched_body += 1
                backspace_found = True
                continue
            line = raw.strip()
            if is_separator_line(line) or _LOG_TS_RE.search(line):
                continue
            unmatched_body += 1
            other_unknown = True
        unknown_lines = invalid_ts + unmatched_body
        candidate_lines = valid_ts + unknown_lines
        unknown_tokens: list[str] = []
        notes_list: list[str] = []
        if backspace_found:
            unknown_tokens.append("backspace_residual")
            notes_list.append("backspace_residual_dropped")
        if invalid_ts > 0:
            unknown_tokens.append("invalid_log_timestamp")
            notes_list.append("partial_timestamp_parse" if valid_ts > 0 else "timestamps_unparseable")
        if other_unknown:
            unknown_tokens.append("unrecognized_log_line")
            notes_list.append("unrecognized_lines_present")
        if candidate_lines == 0:
            status = DIAG_STATUS_OK
            notes_list.append("valid_empty_response")
        elif valid_ts == 0 and unmatched_body > 0 and invalid_ts == 0:
            status = DIAG_STATUS_PARSE_FAILED
            notes_list.append("required_structure_missing")
        elif unknown_lines > 0:
            status = DIAG_STATUS_PARSE_PARTIAL
        else:
            status = DIAG_STATUS_OK
        logs_diag = build_section_diag(
            section="logs",
            status=status,
            inputs=_ALARM_INPUTS["logs"],
            candidate_lines=candidate_lines,
            parsed_lines=valid_ts,
            unknown_lines=unknown_lines,
            unknown_tokens=unknown_tokens,
            parsed_count=valid_ts,
            notes=notes_list,
        )
    return payload, alarms_diag, logs_diag


def parse_dptech_log_timestamp(
    line: str, default_tz: Any = None
) -> datetime | None:
    """Parse DPtech syslog-recent timestamps. Public for unit tests."""
    m = _LOG_TS_RE.search(line)
    if not m:
        return None
    tz = default_tz or DEFAULT_TZ
    try:
        dt = datetime.strptime(
            f"{m.group('date')} {m.group('time')}",
            "%Y-%m-%d %H:%M:%S",
        )
    except ValueError:
        return None
    return dt.replace(tzinfo=tz)


def parse_dptech_clock_line(text: str) -> datetime | None:
    """Parse DPtech ``show clock``. Public for unit tests."""
    m = _CLOCK_RE.search(text or "")
    if not m:
        return None
    mon = month_number(m.group("mon"))
    if mon is None:
        return None
    tzh = m.group("tzh")
    tzm = m.group("tzm")
    if tzh is not None:
        sign = 1 if str(tzh).startswith("+") or not str(tzh).startswith("-") else -1
        hh = abs(int(tzh))
        mm = int(tzm or 0)
        if str(tzh).startswith("-"):
            sign = -1
        tz = timezone(sign * timedelta(hours=hh, minutes=mm))
    else:
        tz = DEFAULT_TZ
    try:
        return datetime(
            int(m.group("year")),
            mon,
            int(m.group("day")),
            int(m.group("hh")),
            int(m.group("mi")),
            int(m.group("ss")),
            tzinfo=tz,
        )
    except ValueError:
        return None


def _parse_clock(outputs: dict[str, str]) -> dict[str, Any]:
    clock, _clock_diag, _ntp_diag = _parse_clock_with_diag(outputs)
    return clock


def _parse_clock_with_diag(
    outputs: dict[str, str],
) -> tuple[dict[str, Any], SectionDiag, SectionDiag]:
    clock_text = _text(outputs, "clock")
    ntp_text = _text(outputs, "ntp")
    parsed = parse_dptech_clock_line(clock_text)
    device_time = None
    timezone_name = None
    if parsed is not None:
        device_time = iso_offset_colon(parsed)
        timezone_name = "UTC+08:00" if parsed.utcoffset() else None
        if parsed.tzinfo is not None:
            off = parsed.utcoffset()
            if off is not None:
                total_seconds = int(off.total_seconds())
                sign = "-" if total_seconds < 0 else "+"
                hours, rem = divmod(abs(total_seconds), 3600)
                mins = rem // 60
                timezone_name = f"UTC{sign}{hours:02d}:{mins:02d}"

    synced: bool | None = None
    detail = None
    if ntp_text.strip():
        lower = ntp_text.lower()
        if re.search(r"unsynchron", lower):
            synced = False
        elif re.search(r"\bsynchron", lower):
            synced = True
        status = "synchronized" if synced else ("unsynchronized" if synced is False else None)
        stratum = None
        sm = re.search(r"stratum\s+(\d+)", ntp_text, re.I)
        if sm:
            stratum = sm.group(1)
        ref = None
        rm = re.search(r"reference clock is\s+(\S+)", ntp_text, re.I)
        if rm:
            ref = rm.group(1)
        bits: list[str] = []
        if status:
            bits.append(status)
        if stratum:
            bits.append(f"stratum={stratum}")
        if ref:
            bits.append(f"ref={ref}")
        detail = "; ".join(bits) if bits else ntp_text.strip().splitlines()[0][:200]

    clock_result = {
        "device_time": device_time,
        "timezone": timezone_name,
        "ntp_synchronized": synced,
        "ntp_detail": detail,
        "inputs": section_inputs(_CLOCK_INPUTS),
    }

    if not clock_text.strip() or is_cli_rejected(clock_text):
        clock_diag = build_section_diag(
            section="clock",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=("clock",),
            notes=("cli_reject_in_raw",) if clock_text.strip() and is_cli_rejected(clock_text) else (),
        )
    elif parsed is None:
        clock_diag = build_section_diag(
            section="clock",
            status=DIAG_STATUS_PARSE_FAILED,
            inputs=("clock",),
            candidate_lines=1,
            parsed_lines=0,
            unknown_lines=1,
            unknown_tokens=("unrecognized_clock_line",),
            parsed_count=0,
            notes=("required_structure_missing",),
        )
    elif not re.search(r"\bGMT\s*[+-]\d{1,2}:\d{2}", clock_text, re.IGNORECASE):
        clock_diag = build_section_diag(
            section="clock",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=("clock",),
            candidate_lines=1,
            parsed_lines=1,
            parsed_count=1,
            notes=("optional_field_missing",),
        )
    else:
        clock_diag = build_section_diag(
            section="clock",
            status=DIAG_STATUS_OK,
            inputs=("clock",),
            candidate_lines=1,
            parsed_lines=1,
            parsed_count=1,
        )

    if not ntp_text.strip() or is_cli_rejected(ntp_text):
        ntp_diag = build_section_diag(
            section="ntp",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_CLOCK_INPUTS["ntp"],
            notes=("cli_reject_in_raw",) if ntp_text.strip() and is_cli_rejected(ntp_text) else (),
        )
    elif synced is None:
        ntp_diag = build_section_diag(
            section="ntp",
            status=DIAG_STATUS_PARSE_FAILED,
            inputs=_CLOCK_INPUTS["ntp"],
            candidate_lines=1,
            parsed_lines=0,
            unknown_lines=1,
            unknown_tokens=("unrecognized_ntp_state",),
            parsed_count=0,
            notes=("required_structure_missing",),
        )
    else:
        ntp_diag = build_section_diag(
            section="ntp",
            status=DIAG_STATUS_OK,
            inputs=_CLOCK_INPUTS["ntp"],
            candidate_lines=1,
            parsed_lines=1,
            parsed_count=1,
        )

    return clock_result, clock_diag, ntp_diag
