"""Lightweight DPtech Conplat parsers for basic profile (stage 1)."""

from __future__ import annotations

import re
from typing import Any

from aion.cli_reject import is_cli_rejected
from aion.parsers._common import (
    count_nonblank_data_lines,
    is_backspace_garbage,
    is_separator_line,
    match_line_index,
)
from aion.parsers._ports import physical_port_counts
from aion.parsers.diagnostics import (
    DIAG_STATUS_FIELD_MISSING,
    DIAG_STATUS_NOT_EVALUATED,
    DIAG_STATUS_OK,
    DIAG_STATUS_PARSE_FAILED,
    DIAG_STATUS_PARSE_PARTIAL,
    SectionDiag,
    build_section_diag,
)

_DECLARED_PORTS_RE = re.compile(r"^The\s+number\s+of\s+ports\s*:\s*(\d+)\b", re.IGNORECASE | re.MULTILINE)


def parse_dptech_basic(
    raw_outputs: dict[str, str],
    *,
    diagnostics: list[SectionDiag] | None = None,
) -> dict[str, Any]:
    """
    Parse raw command outputs into structured identity / resources / interfaces.

    Missing or unparseable fields become null; never raises on format mismatch.
    When ``diagnostics`` is provided, appends one ``SectionDiag`` per section
    without altering the returned business payload.
    """
    version_text = raw_outputs.get("version", "") or ""
    manuinfo_text = raw_outputs.get("device_manuinfo", "") or ""
    cpu_text = raw_outputs.get("cpu", "") or ""
    mem_text = raw_outputs.get("memory", "") or ""
    # Prefer L2/physical status table on switches; fall back to IP brief (LB).
    if_status = raw_outputs.get("interface_status", "") or ""
    if_brief = raw_outputs.get("interface_brief", "") or ""
    has_status_cmd = "interface_status" in raw_outputs
    if_inputs = ("interface_status", "interface_brief") if has_status_cmd else ("interface_brief",)
    if_text = _pick_interface_text(if_status, if_brief)
    if_used_fallback = (
        has_status_cmd
        and bool(if_brief.strip())
        and not is_cli_rejected(if_brief)
        and not _is_interface_status_table(if_status)
        and if_text is if_brief
    )

    identity, id_diag = _parse_identity_with_diag(version_text, manuinfo_text)
    cpu, cpu_diag = _parse_cpu_with_diag(cpu_text)
    memory, mem_diag = _parse_memory_with_diag(mem_text)
    interfaces, if_diag = _parse_interfaces_with_diag(
        if_text,
        inputs=if_inputs,
        used_fallback=if_used_fallback,
        any_rejected=(
            (bool(if_status.strip()) and is_cli_rejected(if_status))
            or (bool(if_brief.strip()) and is_cli_rejected(if_brief))
        ),
    )

    if diagnostics is not None:
        diagnostics.extend((id_diag, cpu_diag, mem_diag, if_diag))

    resources = {
        "cpu": cpu,
        "memory": memory,
    }

    return {
        "identity": identity,
        "resources": resources,
        "interfaces": interfaces,
    }


def _is_interface_status_table(text: str) -> bool:
    if not text or not text.strip():
        return False
    return bool(
        re.search(r"^The number of ports\s*:", text, re.IGNORECASE | re.MULTILINE)
        or re.search(r"^port-name\b.*\bstate\b", text, re.IGNORECASE | re.MULTILINE)
    )


def _pick_interface_text(*candidates: str) -> str:
    """Prefer ``show interface status`` when it returned a port table."""
    usable: list[str] = []
    for text in candidates:
        if not text or not text.strip():
            continue
        if is_cli_rejected(text):
            continue
        usable.append(text)
    if not usable:
        return candidates[0] if candidates else ""
    for text in usable:
        if _is_interface_status_table(text):
            return text
    return usable[0]


def _parse_interfaces(text: str) -> dict[str, Any]:
    result, _diag = _parse_interfaces_with_diag(text)
    return result


def _parse_interfaces_with_diag(
    text: str,
    *,
    inputs: tuple[str, ...] = ("interface_status", "interface_brief"),
    used_fallback: bool = False,
    any_rejected: bool = False,
) -> tuple[dict[str, Any], SectionDiag]:
    if _is_interface_status_table(text):
        return _parse_interface_status_with_diag(
            text,
            inputs=inputs,
            used_fallback=used_fallback,
        )
    return _parse_interface_brief_with_diag(
        text,
        inputs=inputs,
        used_fallback=used_fallback,
        any_rejected=any_rejected,
    )


def _parse_identity(version_text: str, manuinfo_text: str) -> dict[str, Any]:
    identity, _diag = _parse_identity_with_diag(version_text, manuinfo_text)
    return identity


def _parse_identity_with_diag(version_text: str, manuinfo_text: str) -> tuple[dict[str, Any], SectionDiag]:
    identity: dict[str, Any] = {
        "hostname": None,
        "model": None,
        "software_version": None,
        "conplat_version": None,
        "software_release": None,
        "uptime": None,
        "serial_number": None,
        "serial_numbers": [],
    }
    fallbacks: list[str] = []
    version_matched_lines: set[int] = set()

    # Software Release B311CM006D010P25PATCH34
    m = re.search(
        r"Software\s+Release\s+(\S+)",
        version_text,
        re.IGNORECASE,
    )
    if m:
        identity["software_release"] = m.group(1).strip()
        identity["software_version"] = m.group(1).strip()
        version_matched_lines.add(match_line_index(version_text, m))

    # Conplat Version is V100R007B00D010P25PATCH34
    m = re.search(
        r"Conplat\s+Version\s+is\s+(\S+)",
        version_text,
        re.IGNORECASE,
    )
    if m:
        identity["conplat_version"] = m.group(1).strip()
        version_matched_lines.add(match_line_index(version_text, m))
        if not identity["software_version"]:
            identity["software_version"] = m.group(1).strip()
            fallbacks.append("software_version")

    # ADX3000-TS-XI Uptime is 51 week(s), 4 day(s), ...
    m = re.search(
        r"^(\S.+?)\s+Uptime is\s+(.+)$",
        version_text,
        re.IGNORECASE | re.MULTILINE,
    )
    if m:
        left = m.group(1).strip()
        identity["uptime"] = m.group(2).strip()
        # left is typically model, e.g. ADX3000-TS-XI / ADX3000-GA-E
        if re.search(r"ADX|DPX|FW|LSW|DPtech", left, re.IGNORECASE):
            identity["model"] = left
        elif not identity["model"]:
            identity["model"] = left
        version_matched_lines.add(match_line_index(version_text, m))

    if not identity["uptime"]:
        m = re.search(
            r"Uptime is\s+(.+)$",
            version_text,
            re.IGNORECASE | re.MULTILINE,
        )
        if m:
            identity["uptime"] = m.group(1).strip()
            fallbacks.append("uptime")
            version_matched_lines.add(match_line_index(version_text, m))

    # Model fallback from manuinfo device_name
    if not identity["model"]:
        m = re.search(
            r"device_name\s*[:：]\s*(\S+)",
            manuinfo_text,
            re.IGNORECASE,
        )
        if m:
            identity["model"] = m.group(1).strip()
            fallbacks.append("model")

    # Serial numbers: version "Serial Number:" and manuinfo device_serial_number.
    # Use [ \t]* (not \s*) after ':' so empty values do not capture the next line
    # (e.g. manu_serial_number:\nproduct_oid:...).
    serials: list[str] = []
    for pattern, text, is_version in (
        (r"Serial[ \t]+Number[ \t]*[:：][ \t]*(\S+)", version_text, True),
        (r"device_serial_number[ \t]*[:：][ \t]*(\S+)", manuinfo_text, False),
        (r"manu_serial_number[ \t]*[:：][ \t]*(\S+)", manuinfo_text, False),
        (r"\(SERIAL\)(\S+)", version_text, True),
    ):
        for m in re.finditer(pattern, text, re.IGNORECASE):
            cleaned = m.group(1).strip().rstrip(",")
            if (
                cleaned
                and cleaned.upper() not in ("N/A", "NONE", "NULL", "-")
                and ":" not in cleaned
            ):
                if cleaned not in serials:
                    serials.append(cleaned)
                if is_version:
                    version_matched_lines.add(match_line_index(version_text, m))

    identity["serial_numbers"] = serials
    if serials:
        identity["serial_number"] = serials[0]

    # Diagnostics
    ver_blank = not version_text.strip()
    ver_rejected = not ver_blank and is_cli_rejected(version_text)
    manu_blank = not manuinfo_text.strip()
    manu_rejected = not manu_blank and is_cli_rejected(manuinfo_text)
    inputs = ("version", "device_manuinfo")
    field_count = sum(
        1 for k in ("model", "software_version", "uptime", "serial_number") if identity.get(k)
    )

    if (ver_blank or ver_rejected) and (manu_blank or manu_rejected):
        notes = ("cli_reject_in_raw",) if (ver_rejected or manu_rejected) else ()
        return identity, build_section_diag(
            section="identity",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=notes,
        )

    manu_matched = 0
    manu_unknown = 0
    if not manu_blank and not manu_rejected:
        for raw in manuinfo_text.splitlines():
            line = raw.strip()
            if not line or is_separator_line(line):
                continue
            if ":" in line or "：" in line:
                manu_matched += 1
            else:
                manu_unknown += 1

    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    if manu_unknown > 0:
        unknown_tokens.append("unrecognized_identity_line")
        notes_list.append("unrecognized_lines_present")
    if fallbacks:
        notes_list.append("fallback_source_used")

    ver_matched = 0 if (ver_blank or ver_rejected) else len(version_matched_lines)
    parsed_lines = ver_matched + manu_matched
    unknown_lines = manu_unknown

    if ver_blank or ver_rejected:
        if ver_rejected:
            notes_list.append("cli_reject_in_raw")
        if manu_unknown > 0:
            status = DIAG_STATUS_PARSE_PARTIAL
        else:
            status = DIAG_STATUS_FIELD_MISSING
            notes_list.append("optional_field_missing")
    elif not identity["software_version"]:
        if not identity["model"] and not identity["uptime"]:
            status = DIAG_STATUS_PARSE_FAILED
            ver_unknown = max(count_nonblank_data_lines(version_text) - ver_matched, 1)
            unknown_lines += ver_unknown
            unknown_tokens.append("unrecognized_identity_line")
            notes_list.append("required_structure_missing")
        else:
            status = DIAG_STATUS_PARSE_PARTIAL
            notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    elif not identity["model"] or not identity["uptime"] or not identity["serial_number"]:
        status = DIAG_STATUS_FIELD_MISSING
        notes_list.append("optional_field_missing")
    else:
        status = DIAG_STATUS_OK

    candidate_lines = parsed_lines + unknown_lines

    return identity, build_section_diag(
        section="identity",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=field_count,
        fallback_fields=fallbacks,
        notes=notes_list,
    )


def _parse_cpu(text: str) -> dict[str, Any]:
    result, _diag = _parse_cpu_with_diag(text)
    return result


def _parse_cpu_with_diag(text: str) -> tuple[dict[str, Any], SectionDiag]:
    result: dict[str, Any] = {
        "system_cpu_usage_percent": None,
        "details": [],
        "raw_summary": None,
    }
    if not text.strip() or is_cli_rejected(text):
        notes = ("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else ()
        return result, build_section_diag(
            section="cpu",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=("cpu",),
            notes=notes,
        )

    fallbacks: list[str] = []

    # Prefer "N% in last 30 seconds" (box and multi-slot Conplat)
    thirty_sec = re.findall(
        r"(\d+(?:\.\d+)?)\s*%\s+in\s+last\s+30\s+seconds",
        text,
        re.IGNORECASE,
    )
    if thirty_sec:
        values = [float(v) for v in thirty_sec]
        result["system_cpu_usage_percent"] = max(values)
        result["raw_summary"] = (
            f"max 30s across slots: {result['system_cpu_usage_percent']}%"
        )

    if result["system_cpu_usage_percent"] is None:
        one_min = re.findall(
            r"(\d+(?:\.\d+)?)\s*%\s+in\s+last\s+1\s+minute",
            text,
            re.IGNORECASE,
        )
        if one_min:
            values = [float(v) for v in one_min]
            result["system_cpu_usage_percent"] = max(values)
            result["raw_summary"] = (
                f"max 1m across slots: {result['system_cpu_usage_percent']}%"
            )
            fallbacks.append("system_cpu_usage_percent")

    if result["system_cpu_usage_percent"] is None:
        for pat in (
            # LSW6600: "The CPU usage is 1(%)."
            r"(?:The\s+)?CPU\s+usage\s+is\s+(\d+(?:\.\d+)?)\s*(?:\(%\)|%)",
            r"CPU\s+usage\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
            r"CpuUtil\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
        ):
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                result["system_cpu_usage_percent"] = float(m.group(1))
                result["raw_summary"] = m.group(0).strip()
                break

    # Per-slot details: "Slot 1(MAIN) CPU usage:"
    for m in re.finditer(
        r"Slot\s+(\d+)(?:\(([^)]+)\))?\s+CPU\s+usage\s*:",
        text,
        re.IGNORECASE,
    ):
        nearby = text[m.end() : m.end() + 200]
        m30 = re.search(
            r"(\d+(?:\.\d+)?)\s*%\s+in\s+last\s+30\s+seconds",
            nearby,
            re.IGNORECASE,
        )
        role = m.group(2) or ""
        label = f"Slot {m.group(1)}" + (f"({role})" if role else "")
        if m30:
            result["details"].append(f"{label}: {m30.group(1)}% (30s)")
        else:
            result["details"].append(m.group(0).strip())
        if len(result["details"]) >= 20:
            break

    # Single-box: no Slot headers — record first 30s line if no details yet
    if not result["details"] and thirty_sec:
        result["details"].append(f"30s: {thirty_sec[0]}%")
    elif not result["details"] and result["raw_summary"]:
        result["details"].append(result["raw_summary"])

    notes_list = ["fallback_source_used"] if fallbacks else []
    if result["system_cpu_usage_percent"] is None:
        return result, build_section_diag(
            section="cpu",
            status=DIAG_STATUS_PARSE_FAILED,
            inputs=("cpu",),
            candidate_lines=1,
            parsed_lines=0,
            unknown_lines=1,
            unknown_tokens=("unrecognized_cpu_line",),
            parsed_count=0,
            notes=("required_structure_missing",),
        )
    matched = max(1, len(result["details"]))
    return result, build_section_diag(
        section="cpu",
        status=DIAG_STATUS_OK,
        inputs=("cpu",),
        candidate_lines=matched,
        parsed_lines=matched,
        parsed_count=1,
        fallback_fields=fallbacks,
        notes=notes_list,
    )


def _parse_memory(text: str) -> dict[str, Any]:
    result, _diag = _parse_memory_with_diag(text)
    return result


def _parse_memory_with_diag(text: str) -> tuple[dict[str, Any], SectionDiag]:
    result: dict[str, Any] = {
        "memory_using_percent": None,
        "total": None,
        "used": None,
        "free": None,
        "raw_summary": None,
    }
    if not text.strip() or is_cli_rejected(text):
        notes = ("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else ()
        return result, build_section_diag(
            section="memory",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=("memory",),
            notes=notes,
        )

    fallbacks: list[str] = []

    # Usage : 12%
    m = re.search(
        r"Usage\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
        text,
        re.IGNORECASE,
    )
    if m:
        result["memory_using_percent"] = float(m.group(1))
        result["raw_summary"] = m.group(0).strip()

    # Total / Used / Available Memory : N KB
    for key, pat in (
        (
            "total",
            r"Total\s+Memory\s*[:：]\s*(\d+)\s*([A-Za-z]+)?",
        ),
        (
            "used",
            r"Total\s+Used\s+Memory\s*[:：]\s*(\d+)\s*([A-Za-z]+)?",
        ),
        (
            "free",
            r"Available\s+Memory\s*[:：]\s*(\d+)\s*([A-Za-z]+)?",
        ),
    ):
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            unit = (m.group(2) or "KB").strip()
            result[key] = f"{m.group(1)} {unit}"

    if (
        result["memory_using_percent"] is None
        and result["total"]
        and result["used"]
    ):
        try:
            total_n = float(re.match(r"[\d.]+", str(result["total"])).group(0))  # type: ignore[union-attr]
            used_n = float(re.match(r"[\d.]+", str(result["used"])).group(0))  # type: ignore[union-attr]
            if total_n > 0:
                result["memory_using_percent"] = round(used_n / total_n * 100.0, 2)
                fallbacks.append("memory_using_percent")
        except (AttributeError, ValueError, ZeroDivisionError):
            pass

    notes_list = ["fallback_source_used"] if fallbacks else []
    if result["memory_using_percent"] is None:
        return result, build_section_diag(
            section="memory",
            status=DIAG_STATUS_PARSE_FAILED,
            inputs=("memory",),
            candidate_lines=1,
            parsed_lines=0,
            unknown_lines=1,
            unknown_tokens=("unrecognized_memory_line",),
            parsed_count=0,
            notes=("required_structure_missing",),
        )
    if result["total"] is None or result["used"] is None:
        notes_list.append("optional_field_missing")
        return result, build_section_diag(
            section="memory",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=("memory",),
            candidate_lines=1,
            parsed_lines=1,
            parsed_count=1,
            fallback_fields=fallbacks,
            notes=notes_list,
        )
    return result, build_section_diag(
        section="memory",
        status=DIAG_STATUS_OK,
        inputs=("memory",),
        candidate_lines=1,
        parsed_lines=1,
        parsed_count=1,
        fallback_fields=fallbacks,
        notes=notes_list,
    )


def _empty_interface_result() -> dict[str, Any]:
    return {
        "total": 0,
        "up": 0,
        "down": 0,
        "admin_down": 0,
        "other": 0,
        "error_in_sum": None,
        "error_out_sum": None,
        "physical_total": 0,
        "physical_up": 0,
        "interfaces_sample": [],
    }


def _classify_if_state(physical: str, protocol: str = "") -> str:
    tokens = {
        physical.replace("*", ""),
        protocol.replace("*", ""),
    }
    joined = f"{physical} {protocol}"
    if any(
        t in ("adm", "a-down", "administratively", "admin") for t in tokens
    ) or "adm" in joined:
        return "admin_down"
    if physical in ("up",) or (
        physical.startswith("up") and "down" not in physical
    ):
        return "up"
    if physical in ("down",) or physical.startswith("down"):
        return "down"
    if "up" in tokens and "down" not in tokens:
        return "up"
    if "down" in tokens:
        return "down"
    return "other"


def _parse_interface_status(text: str) -> dict[str, Any]:
    result, _diag = _parse_interface_status_with_diag(text)
    return result


def _parse_interface_status_with_diag(
    text: str,
    *,
    inputs: tuple[str, ...] = ("interface_status", "interface_brief"),
    used_fallback: bool = False,
) -> tuple[dict[str, Any], SectionDiag]:
    """
    Parse ``show interface status`` (LSW switch L2/physical table)::

      The number of ports: 54
      port-name speed inuti oututi duplex auto state VLAN description
      tengige0_0_0 1000M 4.74% 3.45% full disable up 10 CMCC1
      hundredgige0_0_24 100000M 0% 0% unknown unknown down 1 ...
    """
    result = _empty_interface_result()
    if not text.strip() or is_cli_rejected(text):
        notes = ("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else ()
        return result, build_section_diag(
            section="interfaces",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=notes,
        )

    declared_m = _DECLARED_PORTS_RE.search(text)
    declared_count = int(declared_m.group(1)) if declared_m else None

    up = down = admin_down = other = 0
    sample: list[dict[str, Any]] = []
    started = False
    parsed_lines = 0
    unknown_lines = 0
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    fallbacks = ("interfaces",) if used_fallback else ()
    if used_fallback:
        notes_list.append("fallback_source_used")

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.search(r"^port-name\b", stripped, re.IGNORECASE):
            started = True
            continue
        if re.match(
            r"^(The number of ports|port information|auto\b|Note|Legend|\*)",
            stripped,
            re.IGNORECASE,
        ):
            continue
        if not started:
            continue
        if is_backspace_garbage(line):
            unknown_lines += 1
            unknown_tokens.append("backspace_residual")
            notes_list.append("backspace_residual_dropped")
            continue
        if is_separator_line(stripped):
            continue
        parts = stripped.split()
        if not parts:
            continue
        name = parts[0]
        state_token = ""
        for tok in parts[1:]:
            low = tok.lower().replace("*", "")
            if low in ("up", "down", "adm", "a-down"):
                state_token = low
                break
        state = _classify_if_state(state_token)
        if state == "up":
            up += 1
        elif state == "down":
            down += 1
        elif state == "admin_down":
            admin_down += 1
        else:
            other += 1
        if len(parts) < 2:
            unknown_lines += 1
            unknown_tokens.append("unrecognized_interface_row")
            notes_list.append("unrecognized_lines_present")
        elif state == "other":
            unknown_lines += 1
            unknown_tokens.append("unknown_interface_state")
            notes_list.append("unrecognized_lines_present")
        else:
            parsed_lines += 1
        sample.append({"name": name, "state": state, "line": stripped})

    total = up + down + admin_down + other
    result.update(
        {
            "total": total,
            "up": up,
            "down": down,
            "admin_down": admin_down,
            "other": other,
            **physical_port_counts(sample),
            "interfaces_sample": sample,
        }
    )
    count_mismatch = declared_count is not None and declared_count != total
    if count_mismatch:
        unknown_tokens.append("declared_count_mismatch")
        notes_list.append("declared_count_mismatch")

    candidate_lines = parsed_lines + unknown_lines
    if total == 0:
        if declared_count == 0 and unknown_lines == 0:
            status = DIAG_STATUS_OK
            notes_list.append("valid_empty_response")
        else:
            status = DIAG_STATUS_PARSE_FAILED
            candidate_lines = max(candidate_lines, 1)
            unknown_lines = max(unknown_lines, 1)
            unknown_tokens.append("unrecognized_interface_row")
            notes_list.append("required_structure_missing")
    elif unknown_lines > 0 or count_mismatch:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return result, build_section_diag(
        section="interfaces",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        declared_count=declared_count,
        parsed_count=total,
        fallback_fields=fallbacks,
        notes=notes_list,
    )


def _parse_interface_brief(text: str) -> dict[str, Any]:
    result, _diag = _parse_interface_brief_with_diag(text)
    return result


def _parse_interface_brief_with_diag(
    text: str,
    *,
    inputs: tuple[str, ...] = ("interface_brief",),
    used_fallback: bool = False,
    any_rejected: bool = False,
) -> tuple[dict[str, Any], SectionDiag]:
    """
    Parse ``show ip interface brief`` table:

      Interface     Physical   Protocol     IP Address           Description
      bond0         up         up           1.1.1.1/30           心跳接口
      vlan-if1      down       down         --                   vlan-if1
    """
    result = _empty_interface_result()
    if not text.strip() or is_cli_rejected(text):
        notes = ("cli_reject_in_raw",) if (any_rejected or (text.strip() and is_cli_rejected(text))) else ()
        return result, build_section_diag(
            section="interfaces",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=notes,
        )

    lines = text.splitlines()
    data_lines: list[str] = []
    started = False
    unknown_lines = 0
    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    fallbacks = ("interfaces",) if used_fallback else ()
    if used_fallback:
        notes_list.append("fallback_source_used")

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # Header
        if re.search(
            r"^Interface\b.*(?:Physical|Protocol|IP\s+Address)",
            stripped,
            re.IGNORECASE,
        ):
            started = True
            continue
        if re.match(r"^(Note|Legend|\*)", stripped, re.IGNORECASE):
            continue
        # Interface names: bondN, vlan-ifN, tengigeN_M, gigeN_M, methN_M, pppN, ...
        if started or re.match(
            r"^(bond|vlan-if|tengige|hundredgige|fortygige|gige|meth|ppp|"
            r"xge|ge|eth|loopback|null|tunnel|veth)\S*",
            stripped,
            re.IGNORECASE,
        ):
            started = True
            # Skip residual backspace/clear garbage lines from paging
            if is_backspace_garbage(line):
                unknown_lines += 1
                unknown_tokens.append("backspace_residual")
                notes_list.append("backspace_residual_dropped")
                continue
            data_lines.append(stripped)

    up = down = admin_down = other = 0
    sample: list[dict[str, Any]] = []
    parsed_lines = 0

    for line in data_lines:
        parts = line.split()
        if not parts:
            continue
        name = parts[0]
        # Physical / Protocol are typically columns 1 and 2
        physical = parts[1].lower() if len(parts) > 1 else ""
        protocol = parts[2].lower() if len(parts) > 2 else ""
        state = _classify_if_state(physical, protocol)
        if state == "up":
            up += 1
        elif state == "down":
            down += 1
        elif state == "admin_down":
            admin_down += 1
        else:
            other += 1

        if not is_separator_line(line):
            if len(parts) < 2:
                unknown_lines += 1
                unknown_tokens.append("unrecognized_interface_row")
                notes_list.append("unrecognized_lines_present")
            elif state == "other":
                unknown_lines += 1
                unknown_tokens.append("unknown_interface_state")
                notes_list.append("unrecognized_lines_present")
            else:
                parsed_lines += 1

        sample.append({"name": name, "state": state, "line": line})

    total = up + down + admin_down + other
    result.update(
        {
            "total": total,
            "up": up,
            "down": down,
            "admin_down": admin_down,
            "other": other,
            **physical_port_counts(sample),
            "interfaces_sample": sample,
        }
    )
    candidate_lines = parsed_lines + unknown_lines
    if total == 0:
        status = DIAG_STATUS_PARSE_FAILED
        candidate_lines = max(candidate_lines, 1)
        unknown_lines = max(unknown_lines, 1)
        unknown_tokens.append("unrecognized_interface_row")
        notes_list.append("required_structure_missing")
    elif unknown_lines > 0:
        status = DIAG_STATUS_PARSE_PARTIAL
    else:
        status = DIAG_STATUS_OK
    return result, build_section_diag(
        section="interfaces",
        status=status,
        inputs=inputs,
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=total,
        fallback_fields=fallbacks,
        notes=notes_list,
    )
