"""Lightweight Huawei VRP parsers for basic profile (stage 1 only)."""

from __future__ import annotations

import re
from typing import Any

from aion.cli_reject import is_cli_rejected
from aion.parsers._common import (
    count_nonblank_data_lines,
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

_TIMESTAMP_LINE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}")
_ESN_PATTERNS = (
    r"ESN\s+of\s+[^:：\r\n]+[:：]\s*(\S+)",
    r"ESN\s*[:：]\s*(\S+)",
    r"Bar\s*code\s*[:：]\s*(\S+)",
    r"Serial\s*Number\s*[:：]\s*(\S+)",
)


def parse_huawei_basic(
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
    esn_text = raw_outputs.get("esn", "") or ""
    cpu_text = raw_outputs.get("cpu", "") or ""
    mem_text = raw_outputs.get("memory", "") or ""
    if_text = raw_outputs.get("interface_brief", "") or ""

    identity, id_diag = _parse_identity_with_diag(version_text, esn_text)
    cpu, cpu_diag = _parse_cpu_with_diag(cpu_text)
    memory, mem_diag = _parse_memory_with_diag(mem_text)
    interfaces, if_diag = _parse_interface_brief_with_diag(if_text)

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


def _parse_identity(version_text: str, esn_text: str) -> dict[str, Any]:
    identity, _diag = _parse_identity_with_diag(version_text, esn_text)
    return identity


def _parse_identity_with_diag(version_text: str, esn_text: str) -> tuple[dict[str, Any], SectionDiag]:
    identity: dict[str, Any] = {
        "hostname": None,
        "model": None,
        "software_version": None,
        "vrp_version": None,
        "uptime": None,
        "serial_number": None,
        "esns": [],
    }
    fallbacks: list[str] = []
    version_matched_lines: set[int] = set()

    # VRP (R) software, Version 5.170 (S12700E V200R019C10SPC500)
    m = re.search(
        r"VRP(?:\s*\(R\))?\s*software,\s*Version\s+([^\r\n]+)",
        version_text,
        re.IGNORECASE,
    )
    if m:
        identity["vrp_version"] = m.group(1).strip()
        identity["software_version"] = m.group(1).strip()
        version_matched_lines.add(match_line_index(version_text, m))

    # Huawei Versatile Routing Platform Software
    # Often: "S12700E-8 Routing Switch uptime is ..."
    m = re.search(
        r"^(\S.+?)\s+uptime is\s+(.+)$",
        version_text,
        re.IGNORECASE | re.MULTILINE,
    )
    if m:
        left = m.group(1).strip()
        identity["uptime"] = m.group(2).strip()
        # left may be "S12700E-8 Routing Switch" or hostname-like
        identity["model"] = left
        version_matched_lines.add(match_line_index(version_text, m))

    # Alternative uptime forms
    if not identity["uptime"]:
        m = re.search(r"uptime is\s+(.+)$", version_text, re.IGNORECASE | re.MULTILINE)
        if m:
            identity["uptime"] = m.group(1).strip()
            fallbacks.append("uptime")
            version_matched_lines.add(match_line_index(version_text, m))

    # SoftWare Version / product version lines.
    # Switches (e.g. S5720) often have a useful product SoftWare line with VRP/VxxxR.
    # USG firewall MPUs may emit board-level "Software Version : Version 5.160 RELEASE ..."
    # which is less informative than the VRP product line already captured above — skip those.
    m = re.search(
        r"(?:SoftWare|Software)\s+Version\s*[:：]\s*(.+)$",
        version_text,
        re.IGNORECASE | re.MULTILINE,
    )
    if m:
        sw = m.group(1).strip()
        if (
            re.search(r"VRP|V\d{3}R", sw, re.IGNORECASE)
            or not identity["software_version"]
        ):
            if not identity["software_version"]:
                fallbacks.append("software_version")
            identity["software_version"] = sw
            version_matched_lines.add(match_line_index(version_text, m))

    # display esn examples:
    #   ESN of chassis 1: N023C1009567
    #   ESN of master: xxxx
    esns: list[str] = []
    for pattern in _ESN_PATTERNS:
        for found in re.findall(pattern, esn_text, re.IGNORECASE):
            if found and found not in esns:
                esns.append(found)
    esn_from_esn_cmd = bool(esns)

    # Also try version text for ESN
    for m in re.finditer(r"ESN\s*[:：]\s*(\S+)", version_text, re.IGNORECASE):
        found = m.group(1)
        if found and found not in esns:
            esns.append(found)
        if found:
            version_matched_lines.add(match_line_index(version_text, m))
    if esns and not esn_from_esn_cmd:
        fallbacks.append("serial_number")

    identity["esns"] = esns
    if esns:
        identity["serial_number"] = esns[0]

    # Diagnostics
    ver_blank = not version_text.strip()
    ver_rejected = not ver_blank and is_cli_rejected(version_text)
    esn_blank = not esn_text.strip()
    esn_rejected = not esn_blank and is_cli_rejected(esn_text)
    inputs = ("version", "esn")
    field_count = sum(
        1 for k in ("model", "software_version", "uptime", "serial_number") if identity.get(k)
    )

    if (ver_blank or ver_rejected) and (esn_blank or esn_rejected):
        notes = ("cli_reject_in_raw",) if (ver_rejected or esn_rejected) else ()
        return identity, build_section_diag(
            section="identity",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=inputs,
            notes=notes,
        )

    esn_matched_lines = 0
    esn_unknown_lines = 0
    if not esn_blank and not esn_rejected:
        for raw in esn_text.splitlines():
            line = raw.strip()
            if not line or is_separator_line(line) or _TIMESTAMP_LINE_RE.match(line):
                continue
            if any(re.search(pat, line, re.IGNORECASE) for pat in _ESN_PATTERNS):
                esn_matched_lines += 1
            else:
                esn_unknown_lines += 1

    unknown_tokens: list[str] = []
    notes_list: list[str] = []
    if esn_unknown_lines > 0:
        unknown_tokens.append("unrecognized_identity_line")
        notes_list.append("unrecognized_lines_present")
    if fallbacks:
        notes_list.append("fallback_source_used")

    ver_matched = 0 if (ver_blank or ver_rejected) else len(version_matched_lines)
    parsed_lines = ver_matched + esn_matched_lines
    unknown_lines = esn_unknown_lines

    if ver_blank or ver_rejected:
        if ver_rejected:
            notes_list.append("cli_reject_in_raw")
        if esn_unknown_lines > 0:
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

    # Common: "CPU usage: 5% ..." or "System cpu use rate is : 3%"
    patterns = [
        r"System\s+cpu\s+use\s+rate\s+is\s*[:：]?\s*(\d+(?:\.\d+)?)\s*%",
        r"CPU\s+usage\s*(?:in\s+\d+\s+seconds)?\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
        r"CPU\s+Using Percentage\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
        r"CpuUtil\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
    ]
    
    max_val = -1.0
    best_raw = None
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            val = float(m.group(1))
            if val > max_val:
                max_val = val
                best_raw = m.group(0).strip()
    
    if max_val >= 0:
        result["system_cpu_usage_percent"] = max_val
        result["raw_summary"] = best_raw

    # Per-slot / per-CPU lines (best effort)
    for m in re.finditer(
        r"(?:CPU|Slot|MPU)\s*[^\r\n]{0,40}?(\d+(?:\.\d+)?)\s*%",
        text,
        re.IGNORECASE,
    ):
        result["details"].append(m.group(0).strip())
        if len(result["details"]) >= 20:
            break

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

    patterns = [
        # "Memory Using Percentage Is: 14%"
        r"Memory\s+Using\s+Percentage\s*(?:Is\s*)?[:：]\s*(\d+(?:\.\d+)?)\s*%",
        r"System\s+memory\s+use\s+rate\s+is\s*[:：]?\s*(\d+(?:\.\d+)?)\s*%",
        r"Memory\s+usage\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
        r"UsedRate\s*[:：]\s*(\d+(?:\.\d+)?)\s*%",
    ]
    max_val = -1.0
    best_raw = None
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            val = float(m.group(1))
            if val > max_val:
                max_val = val
                best_raw = m.group(0).strip()
                
    if max_val >= 0:
        result["memory_using_percent"] = max_val
        result["raw_summary"] = best_raw

    # Total/Used/Free — S12700 style:
    #   System Total Memory Is: 2470445056 bytes
    #   Total Memory Used Is: 356011096 bytes
    for key, pat in (
        ("total", r"System\s+Total\s+Memory\s+Is\s*[:：]\s*(\d+\s*\w*)"),
        ("used", r"Total\s+Memory\s+Used\s+Is\s*[:：]\s*(\d+\s*\w*)"),
        ("total_alt", r"Total\s+Memory\s*[:：]\s*(\d+\s*\w+)"),
        ("used_alt", r"Used\s+Memory\s*[:：]\s*(\d+\s*\w+)"),
        ("free", r"Free\s+Memory\s*[:：]\s*(\d+\s*\w+)"),
    ):
        m = re.search(pat, text, re.IGNORECASE)
        if not m:
            continue
        value = m.group(1).strip()
        if key in ("total", "total_alt") and result["total"] is None:
            result["total"] = value
        elif key in ("used", "used_alt") and result["used"] is None:
            result["used"] = value
        elif key == "free":
            result["free"] = value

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
        return result, build_section_diag(
            section="memory",
            status=DIAG_STATUS_FIELD_MISSING,
            inputs=("memory",),
            candidate_lines=1,
            parsed_lines=1,
            parsed_count=1,
            notes=("optional_field_missing",),
        )
    return result, build_section_diag(
        section="memory",
        status=DIAG_STATUS_OK,
        inputs=("memory",),
        candidate_lines=1,
        parsed_lines=1,
        parsed_count=1,
    )


def _brief_error_cell(parts: list[str], index: int) -> int | None:
    if index >= len(parts):
        return None
    token = parts[index]
    if re.fullmatch(r"-?\d+", token):
        return int(token)
    return None


def _parse_interface_brief(text: str) -> dict[str, Any]:
    result, _diag = _parse_interface_brief_with_diag(text)
    return result


def _parse_interface_brief_with_diag(text: str) -> tuple[dict[str, Any], SectionDiag]:
    result: dict[str, Any] = {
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
    if not text.strip() or is_cli_rejected(text):
        notes = ("cli_reject_in_raw",) if text.strip() and is_cli_rejected(text) else ()
        return result, build_section_diag(
            section="interfaces",
            status=DIAG_STATUS_NOT_EVALUATED,
            inputs=("interface_brief",),
            notes=notes,
        )

    lines = text.splitlines()
    # Skip header lines until we see interface-like rows.
    # inErrors/outErrors are summed only when that header names the columns.
    data_lines: list[str] = []
    started = False
    err_in_idx: int | None = None
    err_out_idx: int | None = None
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # Header indicators
        if re.search(r"Interface\s+.*PHY|^Interface\b", stripped, re.IGNORECASE):
            header = [part.lower() for part in stripped.split()]
            if "inerrors" in header and "outerrors" in header:
                err_in_idx = header.index("inerrors")
                err_out_idx = header.index("outerrors")
            started = True
            continue
        if re.match(r"^(InUti|OutUti|Legend|Note|\*)", stripped, re.IGNORECASE):
            continue
        # Include common switch + firewall interface names (USG: Aux, Virtual-if, 40GE, …)
        if started or re.match(
            r"^(GE|GigabitEthernet|XGE|10GE|25GE|40GE|100GE|Eth-Trunk|"
            r"MEth|Vlanif|LoopBack|NULL|Stack-Port|Ethernet|Aux|"
            r"Virtual-if|Virtual-Template|Tunnel|Cellular)",
            stripped,
            re.IGNORECASE,
        ):
            started = True
            data_lines.append(stripped)

    up = down = admin_down = other = 0
    err_in_sum = 0
    err_out_sum = 0
    err_found = err_in_idx is not None and err_out_idx is not None
    sample: list[dict[str, Any]] = []
    parsed_lines = 0
    unknown_lines = 0
    unknown_tokens: list[str] = []
    notes_list: list[str] = []

    for line in data_lines:
        parts = line.split()
        if not parts:
            continue
        name = parts[0]
        # Heuristic: PHY / protocol status often columns 1-2 after name
        # e.g. "GE1/0/1  up  up  ..." or "GE1/0/1  *down  down ..."
        phy = parts[1].lower() if len(parts) > 1 else ""
        protocol = parts[2].lower() if len(parts) > 2 else ""

        status_tokens = {phy.replace("*", ""), protocol.replace("*", "")}
        if "up" in status_tokens and "down" not in status_tokens:
            up += 1
            state = "up"
        elif "*down" in phy or phy == "*down" or "administratively" in line.lower():
            admin_down += 1
            state = "admin_down"
        elif "down" in status_tokens:
            down += 1
            state = "down"
        else:
            other += 1
            state = "other"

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

        if (
            err_found
            and err_in_idx is not None
            and err_out_idx is not None
            and not name.lower().startswith("eth-trunk")
        ):
            err_in = _brief_error_cell(parts, err_in_idx)
            err_out = _brief_error_cell(parts, err_out_idx)
            if err_in is not None:
                err_in_sum += err_in
            if err_out is not None:
                err_out_sum += err_out

        sample.append({"name": name, "state": state, "line": line})

    total = up + down + admin_down + other
    result.update(
        {
            "total": total,
            "up": up,
            "down": down,
            "admin_down": admin_down,
            "other": other,
            "error_in_sum": err_in_sum if err_found else None,
            "error_out_sum": err_out_sum if err_found else None,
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
        inputs=("interface_brief",),
        candidate_lines=candidate_lines,
        parsed_lines=parsed_lines,
        unknown_lines=unknown_lines,
        unknown_tokens=unknown_tokens,
        parsed_count=total,
        notes=notes_list,
    )
