"""Huawei VRP parsers for the standard profile (self-written, no ntc)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from aion.cli_reject import is_cli_rejected
from aion.parsers._common import (
    DEFAULT_TZ,
    alarms_payload,
    count_timestamp_outcomes,
    env_source,
    filter_recent_lines,
    has_no_info_notice,
    is_separator_line,
    kv_line as _kv_line,
    matching_lines,
    month_number,
    output_text as _text,
    parse_tz_offset,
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

_HW_TS_LINE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}")
_HW_STACK_HDR_RE = re.compile(
    r"^(?:"
    r"CSS\s+Enable\b|CSS\s+Merging-suppress\b|Chassis\s+Id\b|"
    r"Stack\s+mode\b|Stack\s+topology\b|Stack\s+system\s+MAC\b|"
    r"MAC\s+switch\s+delay\b|Stack\s+reserved\s+VLAN\b|"
    r"Slot\s+of\s+the\s+active\b|Slot\s+Role\b|Member\b|"
    r"Info\s*:|Note\s*:"
    r")",
    re.IGNORECASE,
)
_HW_PWR_HDR_RE = re.compile(
    r"^(?:"
    r"M\s*-\s*Master\b|Chassis\s+\d+|PowerID\b|No\s+Present\b|PowerNo\b|"
    r"Power\s+monitor\s+cable\s+state\b|Plug\s*$|Unplug\s*$"
    r")",
    re.IGNORECASE,
)
_HW_FAN_HDR_RE = re.compile(
    r"^(?:"
    r"Chassis\s+\d+|FanID\b|Slot\s+FanID\b|Slotid\s*:|Present\s*:|"
    r"Registered\s*:|Status\s*:|FanSpeed\s*:"
    r")",
    re.IGNORECASE,
)
_HW_FAN_SUB_RE = re.compile(r"^\d+\s+\d+\s*$")
_HW_TEMP_HDR_RE = re.compile(
    r"^(?:"
    r"Chassis\s+\d+|SlotID\s*\d+|Base-Board\b|PCB\s+I2C\b|"
    r"TMin\s+Tmax\b|Slot\s+Card\b|Resume\(C\)"
    r")",
    re.IGNORECASE,
)
_HW_BUF_HDR_RE = re.compile(
    r"^(?:"
    r"Logging\s+buffer\b|Trapping\s+buffer\b|Allowed\s+max\b|"
    r"Actual\s+buffer\b|Channel\s+number\b|Dropped\s+messages\b|"
    r"Overwritten\s+messages\b|Current\s+messages\b"
    r")",
    re.IGNORECASE,
)

_ENV_INPUTS = {
    "power": ("power",),
    "fans": ("fan",),
    "temperature": ("temperature", "health"),
}
# trapbuffer is its own read (trap_count). It is not a logbuffer fallback:
# a successful alarm_active or logbuffer must not hide a failed trapbuffer.
_ALARM_INPUTS = {
    "alarms": ("alarm_active",),
    "traps": ("trapbuffer",),
    "logs": ("logbuffer",),
}
_CLOCK_INPUTS = {"ntp": ("ntp", "ntp_service")}


def standard_section_inputs() -> dict[str, tuple[str, ...]]:
    """Declared standard section -> candidate command names (single source of truth)."""
    return {**_ENV_INPUTS, **_ALARM_INPUTS, **_CLOCK_INPUTS}

# #Aug 15 2025 22:41:27+08:00  or  Aug 14 2026 14:31:23+08:00
_LOG_TS_RE = re.compile(
    r"(?:^|#)"
    r"(?P<mon>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
    r"(?P<day>\d{1,2})\s+(?P<year>\d{4})\s+"
    r"(?P<hh>\d{2}):(?P<mm>\d{2}):(?P<ss>\d{2})"
    r"(?P<tz>[+-]\d{2}:\d{2})?",
    re.IGNORECASE,
)

_ISO_TS_RE = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<time>\d{2}:\d{2}:\d{2})"
    r"(?P<tz>[+-]\d{2}:\d{2})?"
)

_CHASSIS_RE = re.compile(r"Chassis\s+(\d+)", re.IGNORECASE)

_CSS_MEMBER_RE = re.compile(
    r"^(?P<id>\d+)\s+(?P<enable>On|Off)\s+"
    r"(?P<role>Master|Standby|Slave)\s+(?P<mode>\S+)\s+"
    r"(?P<priority>\d+)\s+(?P<force>On|Off)\s*$",
    re.IGNORECASE,
)

_STACK_MEMBER_RE = re.compile(
    r"^(?P<id>\d+)\s+(?P<role>Master|Standby|Slave|Member)\b",
    re.IGNORECASE,
)

_PWR_RE = re.compile(
    r"^(?P<id>PWR\d+)\s+(?P<online>Present|Absent)\s+"
    r"(?P<mode>\S+)\s+(?P<state>\S+)",
    re.IGNORECASE,
)

# "No Present mode State Num": 16 Yes DC Normal Abnormal(0)/Normal(2)
# The last column is kept verbatim. It is not a fault/normal judgement.
_USG_PWR_RE = re.compile(
    r"^(?P<id>\d+)\s+(?P<online>Yes|No)\s+(?P<mode>\S+)\s+"
    r"(?P<state>\S+)\s+(?P<composite>\S+)\s*$",
    re.IGNORECASE,
)

# PowerNo may be PWRI rather than PWR<digits>.
_AC_PWR_RE = re.compile(
    r"^(?P<id>PWR[A-Za-z0-9]+)\s+"
    r"(?P<online>Yes|No|Present|Absent)\s+"
    r"(?P<mode>\S+)\s+(?P<state>\S+)\b",
    re.IGNORECASE,
)

_FAN_RE = re.compile(
    r"^(?P<id>FAN\d+)\s+\S+\s+(?P<online>Present|Absent)\s+"
    r"(?P<register>\S+)\s+(?P<speed>\d+%)",
    re.IGNORECASE,
)

_FAN_SLOTID_RE = re.compile(r"^Slotid\s*:\s*(?P<slot>\d+)\s*$", re.IGNORECASE)
_FAN_PRESENT_RE = re.compile(r"^Present\s*:\s*(?P<value>\S+)\s*$", re.IGNORECASE)
_FAN_BLOCK_STATUS_RE = re.compile(r"^Status\s*:\s*(?P<value>\S+)\s*$", re.IGNORECASE)
_FAN_SPEED_RE = re.compile(r"^\[(?P<fanid>\d+)\]\s*(?P<speed>\d+)\s*%\s*$")
_FAN_SENTENCE_RE = re.compile(
    r"^Slot\s+(?P<slot>\d+)\s*:\s*Fan\s+(?P<fanid>\d+)\s+is\s+"
    r"(?P<status>[A-Za-z]+)\.?\s*$",
    re.IGNORECASE,
)

# S5720 box: "0     1       Present   Normal    30%       Auto"
_FAN_SLOT_RE = re.compile(
    r"^(?P<slot>\d+)\s+(?P<fanid>\d+)\s+(?P<online>Present|Absent)\s+"
    r"(?P<status>\S+)\s+(?P<speed>\d+%)",
    re.IGNORECASE,
)

# Sensor may be a number (S12700E) or NA (S5720). Status must be a health word
# so health voltage rows (V09_A 0.9016) are not treated as °C.
_TEMP_RE = re.compile(
    r"^(?P<slot>\d+)\s+(?P<card>\S+)\s+(?P<sensor>\S+)\s+"
    r"(?P<status>Normal|Abnormal|Minor|Major|Fatal)\s+"
    r"(?P<current>-?\d+)(?:\s|$)",
    re.IGNORECASE,
)

# Slot Card SensorNo SensorName Status Upper Lower Temperature.(C)
# Name is one or more tokens, so the status word is not read as the sensor.
_AC_TEMP_RE = re.compile(
    r"^(?P<slot>\d+)\s+(?P<card>\S+)\s+(?P<sensor_no>\d+)\s+"
    r"(?P<name>.+?)\s+"
    r"(?P<status>Normal|Abnormal|Minor|Major|Fatal)\s+"
    r"(?P<upper>-?\d+)\s+(?P<lower>-?\d+)\s+(?P<current>-?\d+)\s*$",
    re.IGNORECASE,
)
# USG9560 ``display temperature`` (no ``all``). PCB starts with a letter, so
# slot-leading S-series and AC rows do not match. Six integers follow the
# status word: Minor, Major, Fatal, Adj_speed, an unlabeled mid value, Temp.
# current_c is Temp. upper_c stores Fatal only. The mid value is not a limit.
_USG_SLOT_RE = re.compile(r"^SlotID\s*(?P<slot>\d+)\s*:?\s*$", re.IGNORECASE)
_USG_TEMP_RE = re.compile(
    r"^(?P<pcb>[A-Za-z][A-Za-z0-9]*)\s+"
    r"(?P<i2c>\d+)\s+(?P<addr>\d+)\s+(?P<chl>\d+)\s+"
    r"(?P<status>Normal|Abnormal|Minor|Major|Fatal)\s+"
    r"\d+\s+\d+\s+(?P<fatal>\d+)\s+"
    r"\d+\s+\d+\s+(?P<current>-?\d+)\s*$",
    re.IGNORECASE,
)

_ALARM_ROW_RE = re.compile(
    r"^\d+/(Independent|RootCause|nonRootCause)/",
    re.IGNORECASE,
)
# Column G on a structured active-alarm row (after the alarm name).
_ALARM_LEVELS = ("CRITICAL", "MAJOR", "MINOR", "WARNING", "INFO")

_TZ_LINE_RE = re.compile(
    r"Time\s*Zone[^:]*:\s*(\S+)",
    re.IGNORECASE,
)


def parse_huawei_standard(
    raw_outputs: dict[str, str],
    *,
    now: datetime | None = None,
    diagnostics: list[SectionDiag] | None = None,
) -> dict[str, Any]:
    """
    Parse standard-profile raw outputs into stack / environment / alarms / clock.

    Missing or unparseable fields become null / [] / 0; never raises on mismatch.
    Empty ``alarm_active`` is success with ``active_count=0``.
    ``now`` overrides the 24h filter reference (tests); otherwise device clock,
    then local time.
    When ``diagnostics`` is provided, appends one ``SectionDiag`` per section
    without altering the returned business payload.
    """
    outputs = raw_outputs or {}
    stack, stack_diag = _parse_stack_with_diag(outputs)
    environment, env_diags = _parse_environment_with_diag(outputs)
    clock, clock_diag, ntp_diag = _parse_clock_with_diag(outputs)
    ref = resolve_reference(now, clock.get("device_time"))
    alarms, alarm_diags = _parse_alarms_with_diag(outputs, ref=ref)
    if diagnostics is not None:
        diagnostics.extend(
            (stack_diag, *env_diags, *alarm_diags, clock_diag, ntp_diag)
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
    css_text = _text(outputs, "css_status")
    stack_text = _text(outputs, "stack")
    css_members = _parse_css_members(css_text)
    stack_members = _parse_istack_members(stack_text)
    css_on = bool(re.search(r"CSS\s+Enable\s+switch\s+On", css_text, re.I))

    if css_members or css_on:
        stack_result: dict[str, Any] = {
            "stack_type": "css",
            "members": css_members,
            "raw_source": "css_status",
        }
    elif stack_members:
        stack_result = {
            "stack_type": "stack",
            "members": stack_members,
            "raw_source": "stack",
        }
    elif css_text.strip() or stack_text.strip():
        stack_result = {"stack_type": "none", "members": [], "raw_source": None}
    else:
        stack_result = {"stack_type": None, "members": [], "raw_source": None}

    inputs = ("css_status", "stack")
    css_usable = bool(css_text.strip()) and not is_cli_rejected(css_text)
    stack_usable = bool(stack_text.strip()) and not is_cli_rejected(stack_text)
    if not css_usable and not stack_usable:
        any_rej = (
            (bool(css_text.strip()) and is_cli_rejected(css_text))
            or (bool(stack_text.strip()) and is_cli_rejected(stack_text))
        )
        return stack_result, build_section_diag(
            section="stack",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=("cli_reject_in_raw",) if any_rej else (),
        )

    members = stack_result["members"]
    chosen_text = (
        css_text
        if stack_result["raw_source"] == "css_status"
        else stack_text
        if stack_result["raw_source"] == "stack"
        else (css_text if css_usable else stack_text)
    )
    unknown_lines = 0
    for raw in chosen_text.splitlines():
        line = raw.strip()
        if (
            not line
            or is_separator_line(line)
            or _HW_TS_LINE_RE.match(line)
            or _HW_STACK_HDR_RE.match(line)
            or _CSS_MEMBER_RE.match(line)
            or _STACK_MEMBER_RE.match(line)
        ):
            continue
        unknown_lines += 1

    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    parsed_lines = len(members)
    candidate_lines = parsed_lines + unknown_lines
    if unknown_lines > 0:
        unknown_tokens.append("unrecognized_stack_line")
        notes_list.append("unrecognized_lines_present")

    standalone = bool(
        re.search(r"CSS\s+Enable\s+switch\s+Off|not\s+enabled", chosen_text, re.I)
    )
    if members:
        status = DIAG_STATUS_PARSE_PARTIAL if unknown_lines > 0 else DIAG_STATUS_OK
    elif css_on:
        status = DIAG_STATUS_PARSE_PARTIAL if unknown_lines > 0 else DIAG_STATUS_FIELD_MISSING
        if unknown_lines == 0:
            notes_list.append("optional_field_missing")
    elif standalone:
        status = DIAG_STATUS_FIELD_MISSING
        notes_list.append("standalone_no_stack")
    else:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens.append("unrecognized_stack_line")
        notes_list.append("required_structure_missing")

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


def _parse_css_members(text: str) -> list[dict[str, Any]]:
    members: list[dict[str, Any]] = []
    for raw in text.splitlines():
        m = _CSS_MEMBER_RE.match(raw.strip())
        if not m:
            continue
        members.append(
            {
                "chassis_id": int(m.group("id")),
                "role": m.group("role").capitalize(),
                "priority": int(m.group("priority")),
                "css_enable": m.group("enable").capitalize(),
                "css_mode": m.group("mode"),
                "master_force": m.group("force").capitalize(),
            }
        )
    return members


def _parse_istack_members(text: str) -> list[dict[str, Any]]:
    members: list[dict[str, Any]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("member"):
            continue
        m = _STACK_MEMBER_RE.match(line)
        if not m:
            continue
        priority = None
        pri_m = re.search(
            r"\b(?:[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4})\s+(\d+)\b",
            line,
            re.I,
        )
        if pri_m:
            priority = int(pri_m.group(1))
        members.append(
            {
                "chassis_id": int(m.group("id")),
                "role": m.group("role").capitalize(),
                "priority": priority,
            }
        )
    return members


def _parse_environment(outputs: dict[str, str]) -> dict[str, Any]:
    env, _diags = _parse_environment_with_diag(outputs)
    return env


def _parse_environment_with_diag(
    outputs: dict[str, str],
) -> tuple[dict[str, Any], tuple[SectionDiag, SectionDiag, SectionDiag]]:
    power_text = _text(outputs, "power")
    fan_text = _text(outputs, "fan")
    temp_text = _text(outputs, "temperature")
    health_text = _text(outputs, "health")
    chosen_text, temp_source, temp_inputs = _select_temperature(temp_text, health_text)
    power = _parse_power(power_text)
    power["source"] = env_source(power_text, "power", kind="power")
    fans = _parse_fans(fan_text)
    fans["source"] = env_source(fan_text, "fan", kind="fan")
    env_inputs = dict(_ENV_INPUTS)
    env_inputs["temperature"] = temp_inputs
    temp = _parse_temperature(
        chosen_text,
        source=env_source(chosen_text, temp_source, kind="temperature"),
    )

    power_diag = _diag_huawei_power(power_text, power)
    fan_diag = _diag_huawei_fans(fan_text, fans)
    temp_diag = _diag_huawei_temperature(
        temp_text,
        chosen_text,
        temp_source,
        temp_inputs,
        temp,
    )
    return (
        {
            "power": power,
            "fans": fans,
            "temperature": temp,
            "inputs": section_inputs(env_inputs),
        },
        (power_diag, fan_diag, temp_diag),
    )


def _diag_huawei_power(text: str, parsed: dict[str, Any]) -> SectionDiag:
    if not text.strip() or is_cli_rejected(text):
        return build_section_diag(
            section="power",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_ENV_INPUTS["power"],
            notes=("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else (),
        )
    if has_no_info_notice(text, kind="power"):
        return build_section_diag(
            section="power",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=_ENV_INPUTS["power"],
            parsed_count=0,
            notes=("explicit_no_info",),
        )
    unknown_lines = 0
    for raw in text.splitlines():
        line = raw.strip()
        if (
            not line
            or is_separator_line(line)
            or _HW_TS_LINE_RE.match(line)
            or _HW_PWR_HDR_RE.match(line)
            or _PWR_RE.match(line)
            or _USG_PWR_RE.match(line)
            or _AC_PWR_RE.match(line)
        ):
            continue
        unknown_lines += 1
    count = int(parsed["count"])
    parsed_lines = count
    candidate_lines = parsed_lines + unknown_lines
    unknown_tokens = ("unrecognized_power_line",) if unknown_lines > 0 else ()
    notes_list = ["unrecognized_lines_present"] if unknown_lines > 0 else []
    if count == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens = ("unrecognized_power_line",)
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="power",
        status=status,
        inputs=_ENV_INPUTS["power"],
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=count,
        notes=notes_list,
    )


def _diag_huawei_fans(text: str, parsed: dict[str, Any]) -> SectionDiag:
    if not text.strip() or is_cli_rejected(text):
        return build_section_diag(
            section="fans",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_ENV_INPUTS["fans"],
            notes=("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else (),
        )
    if has_no_info_notice(text, kind="fan"):
        return build_section_diag(
            section="fans",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=_ENV_INPUTS["fans"],
            parsed_count=0,
            notes=("explicit_no_info",),
        )
    unknown_lines = 0
    for raw in text.splitlines():
        line = raw.strip()
        if (
            not line
            or is_separator_line(line)
            or _HW_TS_LINE_RE.match(line)
            or _HW_FAN_HDR_RE.match(line)
            or _HW_FAN_SUB_RE.match(line)
            or _FAN_RE.match(line)
            or _FAN_SLOT_RE.match(line)
            or _FAN_SENTENCE_RE.match(line)
            or _FAN_PRESENT_RE.match(line)
            or _FAN_BLOCK_STATUS_RE.match(line)
            or _FAN_SPEED_RE.match(line)
            or _FAN_SLOTID_RE.match(line)
        ):
            continue
        unknown_lines += 1
    count = int(parsed["count"])
    parsed_lines = count
    candidate_lines = parsed_lines + unknown_lines
    unknown_tokens = ("unrecognized_fan_line",) if unknown_lines > 0 else ()
    notes_list = ["unrecognized_lines_present"] if unknown_lines > 0 else []
    if count == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens = ("unrecognized_fan_line",)
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="fans",
        status=status,
        inputs=_ENV_INPUTS["fans"],
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=count,
        notes=notes_list,
    )


def _diag_huawei_temperature(
    temp_text: str,
    chosen_text: str,
    temp_source: str,
    temp_inputs: tuple[str, ...],
    parsed: dict[str, Any],
) -> SectionDiag:
    count = int(parsed["count"])
    if temp_source == "health" and count > 0:
        return build_section_diag(
            section="temperature",
            status=DIAG_STATUS_OK,
            inputs=temp_inputs,
            candidate_lines=count,
            parsed_lines=count,
            parsed_count=count,
            fallback_fields=("temperature",),
            notes=("fallback_source_used",),
        )
    if not temp_text.strip() or is_cli_rejected(temp_text):
        return build_section_diag(
            section="temperature",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=temp_inputs,
            notes=("cli_reject_in_raw",) if temp_text.strip() and is_cli_rejected(temp_text) else (),
        )
    if has_no_info_notice(chosen_text, kind="temperature"):
        return build_section_diag(
            section="temperature",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=temp_inputs,
            parsed_count=0,
            notes=("explicit_no_info",),
        )
    unknown_lines = 0
    for raw in chosen_text.splitlines():
        line = raw.strip()
        if (
            not line
            or is_separator_line(line)
            or _HW_TS_LINE_RE.match(line)
            or _HW_TEMP_HDR_RE.match(line)
            or _USG_SLOT_RE.match(line)
            or _USG_TEMP_RE.match(line)
            or _AC_TEMP_RE.match(line)
            or _TEMP_RE.match(line)
            or "Current(C)" in line
            or "Temperature.(C)" in line
            or line.startswith("Slot")
        ):
            continue
        unknown_lines += 1
    parsed_lines = count
    candidate_lines = parsed_lines + unknown_lines
    unknown_tokens = ("unrecognized_temp_line",) if unknown_lines > 0 else ()
    notes_list = ["unrecognized_lines_present"] if unknown_lines > 0 else []
    if count == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens = ("unrecognized_temp_line",)
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="temperature",
        status=status,
        inputs=temp_inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=count,
        notes=notes_list,
    )


def _select_temperature(temp_text: str, health_text: str) -> tuple[str, str, tuple[str, ...]]:
    """Return the temperature text, its source name, and the inputs to declare.

    ``health`` is a fallback only when ``temperature`` is blank and ``health``
    itself contains temperature rows. A CPU/memory table is not a temperature
    source and is not listed in ``inputs``, so its success cannot hide a
    failed ``temperature`` command.
    """
    chain = _ENV_INPUTS["temperature"]
    if temp_text.strip() and not is_cli_rejected(temp_text):
        return temp_text, "temperature", chain
    if _parse_temperature(health_text, source=None)["count"] > 0:
        return health_text, "health", chain
    if health_text.strip():
        return "", "temperature", ("temperature",)
    return health_text, "health", chain


def _online_present(online: str) -> bool:
    return online.lower() in {"present", "yes"}


def _iter_chassis_lines(text: str):
    chassis: int | None = None
    for raw in text.splitlines():
        header = _CHASSIS_RE.search(raw)
        if header:
            try:
                chassis = int(header.group(1))
            except ValueError:
                chassis = None
        yield chassis, raw.strip()


def _parse_power(text: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for chassis, line in _iter_chassis_lines(text):
        m = _PWR_RE.match(line)
        if m:
            role = None
            role_m = re.search(r"\b([MSA])\s*$", line)
            if role_m:
                role = role_m.group(1)
            items.append(
                {
                    "chassis": chassis,
                    "id": m.group("id").upper(),
                    "online": m.group("online").capitalize(),
                    "mode": m.group("mode"),
                    "state": m.group("state"),
                    "role": role,
                }
            )
            continue
        usg = _USG_PWR_RE.match(line)
        if usg:
            items.append(
                {
                    "chassis": chassis,
                    "id": usg.group("id"),
                    "online": usg.group("online").capitalize(),
                    "mode": usg.group("mode"),
                    "state": usg.group("state"),
                    "role": None,
                    "composite": usg.group("composite"),
                }
            )
            continue
        ac = _AC_PWR_RE.match(line)
        if not ac:
            continue
        items.append(
            {
                "chassis": chassis,
                "id": ac.group("id").upper(),
                "online": ac.group("online").capitalize(),
                "mode": ac.group("mode"),
                "state": ac.group("state"),
                "role": None,
            }
        )
    present = sum(1 for i in items if _online_present(str(i["online"])))
    supplying = sum(1 for i in items if i["state"].lower() == "supply")
    return {
        "present": present,
        "supplying": supplying,
        "count": len(items),
        "items": items,
    }


def _parse_fans(text: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    block_slot: int | None = None
    block_online: str | None = None
    block_mode: str | None = None
    for chassis, line in _iter_chassis_lines(text):
        slotid = _FAN_SLOTID_RE.match(line)
        if slotid:
            block_slot = int(slotid.group("slot"))
            block_online = None
            block_mode = None
            continue
        if block_slot is not None:
            present = _FAN_PRESENT_RE.match(line)
            if present:
                block_online = present.group("value").capitalize()
                continue
            block_status = _FAN_BLOCK_STATUS_RE.match(line)
            if block_status:
                block_mode = block_status.group("value").upper()
                continue
            speed = _FAN_SPEED_RE.match(line)
            if speed:
                items.append(
                    {
                        "chassis": block_slot,
                        "id": speed.group("fanid"),
                        "online": block_online or "",
                        "speed": f"{speed.group('speed')}%",
                        "mode": block_mode,
                        "state": None,
                    }
                )
                continue
        sentence = _FAN_SENTENCE_RE.match(line)
        if sentence:
            status_word = sentence.group("status").capitalize()
            absent = status_word.lower() == "absent"
            items.append(
                {
                    "chassis": int(sentence.group("slot")),
                    "id": f"FAN{sentence.group('fanid')}",
                    "online": "Absent" if absent else "Present",
                    "speed": None,
                    "mode": None,
                    "state": status_word,
                }
            )
            continue
        m = _FAN_RE.match(line)
        slot_m = None if m else _FAN_SLOT_RE.match(line)
        if not m and not slot_m:
            continue
        mode = None
        mode_m = re.search(r"\b(AUTO|MANUAL)\b", line, re.I)
        if mode_m:
            mode = mode_m.group(1).upper()
        state: str | None = None
        if m:
            fan_id = m.group("id").upper()
            online = m.group("online").capitalize()
            speed = m.group("speed")
            fan_chassis = chassis
        else:
            assert slot_m is not None
            fan_id = f"FAN{slot_m.group('fanid')}"
            online = slot_m.group("online").capitalize()
            speed = slot_m.group("speed")
            fan_chassis = int(slot_m.group("slot"))
            state = slot_m.group("status")
        items.append(
            {
                "chassis": fan_chassis,
                "id": fan_id,
                "online": online,
                "speed": speed,
                "mode": mode,
                "state": state,
            }
        )
    present = sum(1 for i in items if _online_present(str(i["online"])))
    return {
        "present": present,
        "count": len(items),
        "items": items,
    }


def _usg_temperature_item(line: str, slot: int | None, chassis: int | None) -> dict[str, Any] | None:
    """One USG sensor row, or None when the line is a header or another layout."""
    m = _USG_TEMP_RE.match(line)
    if not m:
        return None
    return {
        "chassis": chassis,
        "slot": slot,
        "sensor": f"{m.group('pcb')}:{m.group('i2c')}/{m.group('addr')}/{m.group('chl')}",
        "status": m.group("status"),
        "current_c": int(m.group("current")),
        "upper_c": int(m.group("fatal")),
    }


def _temperature_item(chassis: int | None, line: str) -> dict[str, Any] | None:
    ac = _AC_TEMP_RE.match(line)
    if ac:
        name = ac.group("name").strip()
        category = name.split()[-1] if name else ""
        return {
            "chassis": chassis,
            "slot": int(ac.group("slot")),
            "sensor": category,
            "status": ac.group("status"),
            "current_c": int(ac.group("current")),
            "lower_c": int(ac.group("lower")),
            "upper_c": int(ac.group("upper")),
        }
    m = _TEMP_RE.match(line)
    if not m:
        return None
    current = int(m.group("current"))
    upper = None
    # Columns after Current(C): lower, lower-resume, upper, upper-resume.
    # Count from the match end: Sensor may be NA (S5720), so a fixed
    # index over the whole line would land on upper-resume.
    tail = re.findall(r"-?\d+", line[m.end("current") :])
    if len(tail) >= 3:
        upper = int(tail[2])
    return {
        "chassis": chassis,
        "slot": int(m.group("slot")),
        "status": m.group("status"),
        "current_c": current,
        "upper_c": upper,
    }


def _parse_temperature(text: str, *, source: str | None) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    slot_id: int | None = None
    for chassis, line in _iter_chassis_lines(text):
        slot_header = _USG_SLOT_RE.match(line)
        if slot_header:
            slot_id = int(slot_header.group("slot"))
            continue
        usg = _usg_temperature_item(line, slot_id, chassis)
        if usg is not None:
            items.append(usg)
            continue
        if "Current(C)" in line or "Temperature.(C)" in line or line.startswith("Slot"):
            continue
        item = _temperature_item(chassis, line)
        if item is None:
            continue
        items.append(item)
    currents = [i["current_c"] for i in items if isinstance(i["current_c"], int)]
    abnormal = sum(1 for i in items if str(i["status"]).lower() != "normal")
    return {
        "source": source,
        "count": len(items),
        "abnormal": abnormal,
        "max_c": max(currents) if currents else None,
        "items": items,
    }


def _parse_alarms(outputs: dict[str, str], *, ref: datetime) -> dict[str, Any]:
    alarms, _diags = _parse_alarms_with_diag(outputs, ref=ref)
    return alarms


def _diag_huawei_buffer(
    outputs: dict[str, str],
    *,
    section: str,
    input_name: str,
    matched_lines: list[str],
    default_tz: Any,
    invalid_ts_token: str,
    unknown_line_token: str,
) -> SectionDiag:
    if input_name not in outputs:
        return build_section_diag(
            section=section,
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=(input_name,),
            notes=("upstream_not_collected",),
        )
    text = _text(outputs, input_name)
    if text.strip() and is_cli_rejected(text):
        return build_section_diag(
            section=section,
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=(input_name,),
            notes=("cli_reject_in_raw",),
        )
    if not text.strip():
        return build_section_diag(
            section=section,
            status=DIAG_STATUS_OK,
            inputs=(input_name,),
            parsed_count=0,
            notes=("valid_empty_response",),
        )
    valid_ts, invalid_ts = count_timestamp_outcomes(
        matched_lines,
        lambda line: _parse_log_timestamp(line, default_tz),
    )
    unmatched_body = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or is_separator_line(line) or _HW_BUF_HDR_RE.match(line):
            continue
        if _LOG_TS_RE.search(line):
            continue
        unmatched_body += 1

    unknown_lines = invalid_ts + unmatched_body
    candidate_lines = valid_ts + unknown_lines
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    if invalid_ts > 0:
        unknown_tokens.append(invalid_ts_token)
        notes_list.append("partial_timestamp_parse" if valid_ts > 0 else "timestamps_unparseable")
    if unmatched_body > 0:
        unknown_tokens.append(unknown_line_token)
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

    return build_section_diag(
        section=section,
        status=status,
        inputs=(input_name,),
        candidate_lines=candidate_lines,
        parsed_lines=valid_ts,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=valid_ts,
        notes=notes_list,
    )


def _diag_huawei_active_alarms(outputs: dict[str, str], active_lines: list[str]) -> SectionDiag:
    if "alarm_active" not in outputs:
        return build_section_diag(
            section="alarms",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_ALARM_INPUTS["alarms"],
            notes=("upstream_not_collected",),
        )
    text = _text(outputs, "alarm_active")
    if text.strip() and is_cli_rejected(text):
        return build_section_diag(
            section="alarms",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_ALARM_INPUTS["alarms"],
            notes=("cli_reject_in_raw",),
        )
    if not text.strip():
        return build_section_diag(
            section="alarms",
            status=DIAG_STATUS_OK,
            inputs=_ALARM_INPUTS["alarms"],
            parsed_count=0,
            notes=("valid_empty_response",),
        )
    structured_count = 0
    unknown_lines = 0
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    has_no_alarm_notice = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or set(line) <= set("-*="):
            continue
        if is_cli_rejected(line) or re.match(r"^[A-J](=/|[A-J/=])", line):
            continue
        if _ALARM_ROW_RE.match(line):
            structured_count += 1
            if _alarm_level(line) is None:
                unknown_tokens.append("unrecognized_alarm_severity")
        elif re.search(r"\bNO\s+alarm\b", line, re.I):
            has_no_alarm_notice = True
        else:
            unknown_lines += 1
            unknown_tokens.append("unrecognized_alarm_line")
            notes_list.append("unrecognized_lines_present")
    if structured_count == 0 and has_no_alarm_notice:
        return build_section_diag(
            section="alarms",
            status=DIAG_STATUS_OK,
            inputs=_ALARM_INPUTS["alarms"],
            parsed_count=0,
            notes=("explicit_no_alarm",),
        )
    candidate_lines = structured_count + unknown_lines
    if unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    elif unknown_tokens:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return build_section_diag(
        section="alarms",
        status=status,
        inputs=_ALARM_INPUTS["alarms"],
        candidate_lines=candidate_lines,
        parsed_lines=structured_count,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=len(active_lines),
        notes=notes_list,
    )


def _parse_alarms_with_diag(
    outputs: dict[str, str],
    *,
    ref: datetime,
) -> tuple[dict[str, Any], tuple[SectionDiag, SectionDiag, SectionDiag]]:
    active_lines = _active_alarm_lines(_text(outputs, "alarm_active"))
    trap_lines = matching_lines(_text(outputs, "trapbuffer"), _LOG_TS_RE)
    log_lines = matching_lines(_text(outputs, "logbuffer"), _LOG_TS_RE)
    default_tz = ref.tzinfo or DEFAULT_TZ
    recent = filter_recent_lines(
        log_lines,
        lambda line: _parse_log_timestamp(line, default_tz),
        ref,
    )
    payload = alarms_payload(
        active_lines=active_lines,
        trap_count=len(trap_lines),
        log_lines=log_lines,
        time_filter=recent.time_filter,
        recent_count=recent.count,
        sample=recent.sample,
        max_severity=_max_alarm_severity(active_lines),
        events=recent.events,
        inputs=_ALARM_INPUTS,
    )
    alarms_diag = _diag_huawei_active_alarms(outputs, active_lines)
    traps_diag = _diag_huawei_buffer(
        outputs,
        section="traps",
        input_name="trapbuffer",
        matched_lines=trap_lines,
        default_tz=default_tz,
        invalid_ts_token="invalid_trap_timestamp",
        unknown_line_token="unrecognized_trap_line",
    )
    logs_diag = _diag_huawei_buffer(
        outputs,
        section="logs",
        input_name="logbuffer",
        matched_lines=log_lines,
        default_tz=default_tz,
        invalid_ts_token="invalid_log_timestamp",
        unknown_line_token="unrecognized_log_line",
    )
    return payload, (alarms_diag, traps_diag, logs_diag)


def _alarm_level(line: str) -> str | None:
    """Level token on a structured ``display alarm active`` row, if present."""
    if not _ALARM_ROW_RE.match(line):
        return None
    parts = line.split("/")
    if len(parts) < 7:
        return None
    level = parts[6].strip().upper()
    if level in _ALARM_LEVELS:
        return level
    return None


def _max_alarm_severity(lines: list[str]) -> str | None:
    found = {level for line in lines if (level := _alarm_level(line))}
    for level in _ALARM_LEVELS:
        if level in found:
            return level
    return None


def _active_alarm_lines(text: str) -> list[str]:
    if not text or not text.strip():
        return []
    if is_cli_rejected(text):
        return []
    structured: list[str] = []
    generic: list[str] = []
    has_no_alarm_notice = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or set(line) <= set("-*="):
            continue
        if is_cli_rejected(line):
            continue
        if _ALARM_ROW_RE.match(line):
            structured.append(line)
            continue
        if re.match(r"^[A-J](=/|[A-J/=])", line):
            continue
        if re.search(r"\bNO\s+alarm\b", line, re.I):
            has_no_alarm_notice = True
            continue
        generic.append(line)
    if structured:
        return structured
    if has_no_alarm_notice:
        return []
    return generic


def _parse_log_timestamp(line: str, default_tz: Any) -> datetime | None:
    m = _LOG_TS_RE.search(line)
    if not m:
        return None
    mon = month_number(m.group("mon"))
    if mon is None:
        return None
    tz = parse_tz_offset(m.group("tz")) or default_tz
    try:
        return datetime(
            int(m.group("year")),
            mon,
            int(m.group("day")),
            int(m.group("hh")),
            int(m.group("mm")),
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
    ntp_svc_text = _text(outputs, "ntp_service")
    ntp_used_primary = bool(ntp_text.strip()) and not is_cli_rejected(ntp_text)
    ntp_used_fallback = (
        not ntp_used_primary
        and bool(ntp_svc_text.strip())
        and not is_cli_rejected(ntp_svc_text)
    )
    ntp_used = (
        ntp_text.strip()
        if ntp_used_primary
        else (ntp_svc_text.strip() if ntp_used_fallback else "")
    )

    device_time = None
    timezone_name = None
    for raw in clock_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if device_time is None and _ISO_TS_RE.search(line):
            device_time = line
        tz_m = _TZ_LINE_RE.search(line)
        if tz_m:
            timezone_name = tz_m.group(1)

    synced: bool | None = None
    if ntp_used:
        lower = ntp_used.lower()
        if re.search(r"unsynchron", lower):
            synced = False
        elif re.search(r"\bsynchron", lower):
            synced = True

    detail = None
    if ntp_used:
        status = _kv_line(ntp_used, r"clock status")
        stratum = _kv_line(ntp_used, r"clock stratum")
        ref = _kv_line(ntp_used, r"reference clock ID")
        bits: list[str] = []
        if status:
            bits.append(status)
        if stratum:
            bits.append(f"stratum={stratum}")
        if ref:
            bits.append(f"ref={ref}")
        detail = "; ".join(bits) if bits else ntp_used.strip().splitlines()[0][:200]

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
    elif device_time is None:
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
    elif timezone_name is None:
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

    if not ntp_used_primary and not ntp_used_fallback:
        any_rej = (
            (bool(ntp_text.strip()) and is_cli_rejected(ntp_text))
            or (bool(ntp_svc_text.strip()) and is_cli_rejected(ntp_svc_text))
        )
        ntp_diag = build_section_diag(
            section="ntp",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=_CLOCK_INPUTS["ntp"],
            notes=("cli_reject_in_raw",) if any_rej else (),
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
            fallback_fields=("ntp",) if ntp_used_fallback else (),
            notes=("required_structure_missing", *(["fallback_source_used"] if ntp_used_fallback else [])),
        )
    else:
        ntp_diag = build_section_diag(
            section="ntp",
            status=DIAG_STATUS_OK,
            inputs=_CLOCK_INPUTS["ntp"],
            candidate_lines=1,
            parsed_lines=1,
            parsed_count=1,
            fallback_fields=("ntp",) if ntp_used_fallback else (),
            notes=("fallback_source_used",) if ntp_used_fallback else (),
        )

    return clock_result, clock_diag, ntp_diag
