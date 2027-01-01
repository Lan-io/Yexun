"""Deterministic offline 7-dimension quality evaluator (LAN-282).

Minimal observation unit: ``(collection_date, device_id, profile)``.
``basic`` and ``standard`` are strictly separated at device, group, and day
levels; group and day rates are pooled (sum numerator / sum denominator), never
simple averages of percentages.

Privacy boundary: outputs contain only ``device_id``, vendor/model/software
grouping keys (or ``"unknown"``), controlled status/reason/token enums, safe
snake_case section/field identifiers, and numeric counts/rates. Never writes
raw output, hostnames, IPs, MACs, serial numbers, port descriptions, accounts,
credentials, or local filesystem paths.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from aion.inventory import (
    INVENTORY_REL,
    LEGACY_INVENTORY_REL,
    InventoryError,
    inventory_file,
    load_inventory,
)
from aion.parsers.diagnostics import (
    CONTROLLED_DIAG_NOTES,
    CONTROLLED_UNKNOWN_TOKENS,
    DIAG_STATUS_FIELD_MISSING,
    DIAG_STATUS_NOT_EVALUATED,
    DIAG_STATUS_OK,
    DIAG_STATUS_PARSE_FAILED,
    DIAG_STATUS_PARSE_PARTIAL,
    VALID_DIAG_STATUSES,
    is_safe_field_name,
)
from aion.paths import (
    command_to_filename,
    daily_quality_file,
    data_day_dir,
    data_device_dir,
    is_demo_root,
    meta_profile_file,
    parse_diagnostics_file,
    raw_device_dir,
    safe_is_dir,
    safe_is_file,
    summary_profile_file,
)
from aion.quality.contracts import (
    CONTROLLED_QUALITY_REASONS,
    CONTROLLED_QUALITY_STATUSES,
    PROFILES,
    QUALITY_SCHEMA_VERSION,
    STATUS_EVALUATED,
    STATUS_NOT_EVALUATED,
    UNKNOWN_BUCKET,
    FieldSpec,
    capability_contract,
    is_known_profile_inapplicable,
    section_field_contract,
)
from aion.storage import JsonReadCache, write_json

_INVENTORY_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_IDENTITY_SOURCE_KEYS: tuple[str, ...] = ("hostname", "model", "software_version")
_PROFILE_DATA_FILES: dict[str, tuple[str, ...]] = {
    "basic": ("identity.json", "resources.json", "interfaces.json", "config_backup.json"),
    "standard": ("stack.json", "environment.json", "alarms.json", "clock.json"),
}
_DIMENSION_KEYS: tuple[str, ...] = (
    "collection_success",
    "command_success",
    "output_completeness",
    "parse_success",
    "field_coverage",
    "unknown_content",
    "capability_coverage",
)


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 6)


def _non_neg_int(value: Any) -> int | None:
    if type(value) is int and value >= 0:
        return value
    return None


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _load_json_checked(
    path: Path,
    *,
    read_cache: JsonReadCache | None = None,
) -> tuple[bool, Any | None]:
    """Return ``(file_exists, parsed_json_or_None)`` without raising on bad JSON."""
    if read_cache is not None:
        result = read_cache.read_json(path)
        if result.status == "ok":
            return True, result.data
        return result.exists, None
    if not safe_is_file(path):
        return False, None
    try:
        with path.open("r", encoding="utf-8") as fh:
            return True, json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeError):
        return True, None


def _resolve_inventory_path(
    root: Path, *, read_cache: JsonReadCache | None = None
) -> Path:
    if read_cache is None:
        return inventory_file(root)
    primary = Path(root) / INVENTORY_REL
    if read_cache.safe_is_file(primary):
        return primary
    legacy = Path(root) / LEGACY_INVENTORY_REL
    return legacy if read_cache.safe_is_file(legacy) else primary


def _validate_inventory_data(data: Any) -> list[dict[str, Any]] | None:
    """Apply the same structural validation as ``aion.inventory.load_inventory``."""
    if not isinstance(data, list):
        return None
    seen: set[str] = set()
    devices: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            return None
        raw_id = item.get("id")
        if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
            return None
        device_id = str(raw_id).strip()
        if not isinstance(raw_id, str) or raw_id != device_id:
            return None
        if not _INVENTORY_ID_RE.fullmatch(device_id):
            return None
        folded = device_id.casefold()
        if folded in seen:
            return None
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            return None
        seen.add(folded)
        devices.append(item)
    return devices


def _load_inventory_rows(
    root: Path,
    program_root: Path | None = None,
    *,
    read_cache: JsonReadCache | None = None,
) -> list[dict[str, Any]]:
    path = _resolve_inventory_path(root, read_cache=read_cache)
    exists = read_cache.safe_is_file(path) if read_cache is not None else safe_is_file(path)
    if not exists and program_root is not None and not is_demo_root(root):
        alt = _resolve_inventory_path(Path(program_root), read_cache=read_cache)
        alt_exists = read_cache.safe_is_file(alt) if read_cache is not None else safe_is_file(alt)
        if alt_exists:
            path = alt
            exists = True
    if not exists:
        return []
    if read_cache is not None:
        result = read_cache.read_json(path)
        if result.status != "ok":
            return []
        rows = _validate_inventory_data(result.data)
        if rows is None:
            return []
    else:
        try:
            rows = load_inventory(path)
        except InventoryError:
            return []
    return [row for row in rows if isinstance(row, dict) and _clean_text(row.get("id"))]


def _load_profile_summary(
    day: date,
    root: Path,
    profile: str,
    *,
    read_cache: JsonReadCache | None = None,
) -> dict[str, dict[str, Any]]:
    """Return ``device_id -> summary row`` for ``profile``."""
    _exists, payload = _load_json_checked(
        summary_profile_file(profile, day, root), read_cache=read_cache
    )
    if not isinstance(payload, dict):
        _c_exists, compat = _load_json_checked(
            data_day_dir(day, root) / "summary.json", read_cache=read_cache
        )
        if isinstance(compat, dict) and compat.get("profile") == profile:
            payload = compat
        else:
            return {}
    devices = payload.get("devices")
    if not isinstance(devices, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in devices:
        if not isinstance(row, dict):
            continue
        dev_id = _clean_text(row.get("device_id"))
        if dev_id and dev_id not in out:
            out[dev_id] = row
    return out


def _load_device_meta(
    device_id: str,
    profile: str,
    day: date,
    root: Path,
    *,
    read_cache: JsonReadCache | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Return ``(state, meta_dict)`` where state is ``'ok' | 'missing' | 'corrupt'``."""
    path = meta_profile_file(device_id, profile, day, root)
    exists, payload = _load_json_checked(path, read_cache=read_cache)
    if exists:
        if not isinstance(payload, dict):
            return "corrupt", None
        stated = _clean_text(payload.get("profile"))
        if stated is not None and stated != profile:
            return "missing", None
        return "ok", payload
    compat_path = data_device_dir(device_id, day, root) / "meta.json"
    c_exists, compat = _load_json_checked(compat_path, read_cache=read_cache)
    if c_exists and isinstance(compat, dict) and _clean_text(compat.get("profile")) == profile:
        return "ok", compat
    return "missing", None


@dataclass(frozen=True)
class _ParsedDiag:
    section: str
    status: str
    inputs: tuple[str, ...]
    candidate_lines: int
    parsed_lines: int
    unknown_lines: int
    unknown_tokens: tuple[str, ...]
    fallback_fields: tuple[str, ...]
    notes: tuple[str, ...]


def _load_device_diagnostics(
    device_id: str,
    profile: str,
    day: date,
    root: Path,
    *,
    read_cache: JsonReadCache | None = None,
) -> tuple[str, list[_ParsedDiag]]:
    """Return ``(state, parsed_diags)`` where state is ``'ok' | 'missing' | 'corrupt'``.

    Enforces the invariant that unknown lines or unknown tokens can never be
    scored as ``ok``: any ``ok`` record carrying unknown content is downgraded
    to ``parse_partial``. Uncontrolled strings are dropped.
    """
    path = parse_diagnostics_file(device_id, profile, day, root)
    exists, payload = _load_json_checked(path, read_cache=read_cache)
    if not exists:
        return "missing", []
    if not isinstance(payload, dict):
        return "corrupt", []
    raw_sections = payload.get("sections")
    if not isinstance(raw_sections, list):
        return "corrupt", []
    diags: list[_ParsedDiag] = []
    for item in raw_sections:
        if not isinstance(item, dict):
            return "corrupt", []
        section = item.get("section")
        status = item.get("status")
        if not is_safe_field_name(section) or status not in VALID_DIAG_STATUSES:
            return "corrupt", []
        assert isinstance(section, str) and isinstance(status, str)
        cand = _non_neg_int(item.get("candidate_lines"))
        parsed = _non_neg_int(item.get("parsed_lines"))
        unk = _non_neg_int(item.get("unknown_lines"))
        if cand is None or parsed is None or unk is None:
            return "corrupt", []
        if parsed > cand or unk > cand:
            return "corrupt", []
        raw_inputs = item.get("inputs") or []
        if not isinstance(raw_inputs, list):
            return "corrupt", []
        inputs = tuple(x for x in raw_inputs if is_safe_field_name(x))
        raw_tokens = item.get("unknown_tokens") or []
        if not isinstance(raw_tokens, list):
            return "corrupt", []
        has_any_raw_token = any(isinstance(t, str) and t.strip() for t in raw_tokens)
        tokens = tuple(
            dict.fromkeys(
                t for t in raw_tokens if isinstance(t, str) and t in CONTROLLED_UNKNOWN_TOKENS
            )
        )
        raw_fallbacks = item.get("fallback_fields") or []
        if not isinstance(raw_fallbacks, list):
            return "corrupt", []
        fallbacks = tuple(
            dict.fromkeys(f for f in raw_fallbacks if is_safe_field_name(f))
        )
        raw_notes = item.get("notes") or []
        if not isinstance(raw_notes, list):
            return "corrupt", []
        notes = tuple(
            dict.fromkeys(
                n for n in raw_notes if isinstance(n, str) and n in CONTROLLED_DIAG_NOTES
            )
        )
        effective_status = status
        # Unknown content must never be counted as "ok" (or accepted "field_missing").
        if effective_status in (DIAG_STATUS_OK, DIAG_STATUS_FIELD_MISSING) and (
            unk > 0 or tokens or has_any_raw_token
        ):
            effective_status = DIAG_STATUS_PARSE_PARTIAL
        diags.append(
            _ParsedDiag(
                section=section,
                status=effective_status,
                inputs=inputs,
                candidate_lines=cand,
                parsed_lines=parsed,
                unknown_lines=unk,
                unknown_tokens=tokens,
                fallback_fields=fallbacks,
                notes=notes,
            )
        )
    return "ok", diags


def _is_confirmed_unsupported_cmd(cmd: Mapping[str, Any]) -> bool:
    return (
        cmd.get("reject_status") == "confirmed_unsupported"
        or cmd.get("unsupported") is True
    )


def _is_rejected_unconfirmed_cmd(cmd: Mapping[str, Any]) -> bool:
    if _is_confirmed_unsupported_cmd(cmd):
        return False
    return (
        cmd.get("reject_status") == "rejected_unconfirmed"
        or cmd.get("rejected") is True
    )


def _not_evaluated_section_reason(diag: _ParsedDiag) -> str:
    notes = set(diag.notes)
    if "no_alarm_command_for_vendor" in notes:
        return "no_alarm_command_for_vendor"
    if (
        "upstream_confirmed_unsupported" in notes
        and "upstream_command_failed" not in notes
        and "upstream_rejected_unconfirmed" not in notes
    ):
        return "confirmed_unsupported"
    if "upstream_rejected_unconfirmed" in notes:
        return "rejected_unconfirmed"
    if "upstream_command_failed" in notes:
        return "command_failed"
    if "upstream_not_collected" in notes:
        return "not_collected"
    if "upstream_blank_output" in notes:
        return "blank_output"
    if "cli_reject_in_raw" in notes:
        return "rejected_unconfirmed"
    return "other_not_evaluated"


def _dim_base(
    *,
    numerator: int,
    denominator: int,
    excluded_reasons: Mapping[str, int] | None = None,
    not_evaluated_reason: str | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    excl = {
        k: int(v)
        for k, v in sorted((excluded_reasons or {}).items())
        if k in CONTROLLED_QUALITY_REASONS and int(v) > 0
    }
    excluded_count = sum(excl.values())
    status = STATUS_EVALUATED if denominator > 0 else STATUS_NOT_EVALUATED
    reason = None if status == STATUS_EVALUATED else not_evaluated_reason
    if reason is not None and reason not in CONTROLLED_QUALITY_REASONS:
        reason = "other_not_evaluated"
    out: dict[str, Any] = {
        "status": status,
        "numerator": numerator,
        "denominator": denominator,
        "rate": _rate(numerator, denominator),
        "excluded_count": excluded_count,
        "excluded_reasons": excl,
        "not_evaluated_reason": reason,
    }
    if extra:
        out.update(extra)
    return out


def _eval_collection_success(
    *,
    summary_row: Mapping[str, Any] | None,
    meta_state: str,
    meta: Mapping[str, Any] | None,
    disabled_unattempted: bool,
    inapplicable: bool,
) -> dict[str, Any]:
    if summary_row is not None:
        st = _clean_text(summary_row.get("status"))
        if st == "ok":
            return _dim_base(numerator=1, denominator=1)
        if st == "fail":
            return _dim_base(numerator=0, denominator=1)
        if st == "skipped":
            return _dim_base(
                numerator=0,
                denominator=0,
                excluded_reasons={"skipped": 1},
                not_evaluated_reason="skipped",
            )
        if st == "not_attempted":
            return _dim_base(
                numerator=0,
                denominator=0,
                excluded_reasons={"not_attempted": 1},
                not_evaluated_reason="not_attempted",
            )
    if meta_state == "ok" and meta is not None:
        ok = meta.get("success") is True
        return _dim_base(numerator=1 if ok else 0, denominator=1)
    if meta_state == "corrupt":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="meta_corrupt",
        )
    if disabled_unattempted:
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={"disabled": 1},
            not_evaluated_reason="disabled",
        )
    if inapplicable:
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={"profile_not_applicable": 1},
            not_evaluated_reason="profile_not_applicable",
        )
    return _dim_base(
        numerator=0,
        denominator=0,
        not_evaluated_reason="no_collection_evidence",
    )


def _eval_command_success(
    *,
    meta_state: str,
    meta: Mapping[str, Any] | None,
    skip_reason: str | None,
) -> dict[str, Any]:
    if skip_reason is not None and meta_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={skip_reason: 1},
            not_evaluated_reason=skip_reason,
            extra={"rejected_unconfirmed_count": 0, "failed_other_count": 0},
        )
    if meta_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="meta_missing",
            extra={"rejected_unconfirmed_count": 0, "failed_other_count": 0},
        )
    if meta_state == "corrupt" or meta is None:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="meta_corrupt",
            extra={"rejected_unconfirmed_count": 0, "failed_other_count": 0},
        )
    commands = meta.get("commands")
    if not isinstance(commands, list) or not commands:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="no_command_records",
            extra={"rejected_unconfirmed_count": 0, "failed_other_count": 0},
        )
    ok_count = 0
    applicable = 0
    excluded_unsupported = 0
    rejected_unconfirmed = 0
    failed_other = 0
    for cmd in commands:
        if not isinstance(cmd, dict):
            continue
        if cmd.get("ok") is True:
            ok_count += 1
            applicable += 1
        elif _is_confirmed_unsupported_cmd(cmd):
            excluded_unsupported += 1
        else:
            applicable += 1
            if _is_rejected_unconfirmed_cmd(cmd):
                rejected_unconfirmed += 1
            else:
                failed_other += 1
    excl: dict[str, int] = {}
    if excluded_unsupported > 0:
        excl["confirmed_unsupported"] = excluded_unsupported
    not_eval = "all_commands_excluded" if applicable == 0 else None
    if applicable == 0 and excluded_unsupported == 0:
        not_eval = "no_command_records"
    return _dim_base(
        numerator=ok_count,
        denominator=applicable,
        excluded_reasons=excl,
        not_evaluated_reason=not_eval,
        extra={
            "rejected_unconfirmed_count": rejected_unconfirmed,
            "failed_other_count": failed_other,
        },
    )


def _eval_output_completeness(
    *,
    device_id: str,
    day: date,
    root: Path,
    meta_state: str,
    meta: Mapping[str, Any] | None,
    skip_reason: str | None,
) -> dict[str, Any]:
    empty_extra = {
        "raw_expired_count": 0,
        "raw_file_missing_count": 0,
        "size_mismatch_count": 0,
        "truncated_count": 0,
    }
    if skip_reason is not None and meta_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={skip_reason: 1},
            not_evaluated_reason=skip_reason,
            extra=empty_extra,
        )
    if meta_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="meta_missing",
            extra=empty_extra,
        )
    if meta_state == "corrupt" or meta is None:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="meta_corrupt",
            extra=empty_extra,
        )
    commands = meta.get("commands")
    if not isinstance(commands, list) or not commands:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="no_successful_commands",
            extra=empty_extra,
        )
    ok_cmds = [
        cmd
        for cmd in commands
        if isinstance(cmd, dict)
        and cmd.get("ok") is True
        and not _is_confirmed_unsupported_cmd(cmd)
    ]
    if not ok_cmds:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="no_successful_commands",
            extra=empty_extra,
        )

    raw_dir = raw_device_dir(device_id, day, root)
    if not safe_is_dir(raw_dir):
        n = len(ok_cmds)
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={"raw_expired": n},
            not_evaluated_reason="raw_expired",
            extra={
                "raw_expired_count": n,
                "raw_file_missing_count": 0,
                "size_mismatch_count": 0,
                "truncated_count": 0,
            },
        )

    complete = 0
    verifiable = 0
    excl: Counter[str] = Counter()
    missing_files = 0
    size_mismatches = 0
    truncated_cnt = 0

    for cmd in ok_cmds:
        meta_bytes = _non_neg_int(cmd.get("bytes"))
        if meta_bytes is None:
            excl["meta_bytes_missing"] += 1
            continue
        cmd_text = _clean_text(cmd.get("command"))
        if cmd_text is None:
            excl["command_name_missing"] += 1
            continue
        verifiable += 1
        truncated = cmd.get("truncated") is True
        raw_file = raw_dir / command_to_filename(cmd_text)
        file_size: int | None = None
        if safe_is_file(raw_file):
            try:
                file_size = raw_file.stat().st_size
            except OSError:
                file_size = None
        if file_size is None:
            missing_files += 1
            if truncated:
                truncated_cnt += 1
            continue
        if truncated:
            truncated_cnt += 1
            if file_size != meta_bytes:
                size_mismatches += 1
            continue
        if file_size != meta_bytes:
            size_mismatches += 1
            continue
        complete += 1

    not_eval: str | None = None
    if verifiable == 0:
        not_eval = "meta_bytes_missing" if excl.get("meta_bytes_missing") else "command_name_missing"
    return _dim_base(
        numerator=complete,
        denominator=verifiable,
        excluded_reasons=dict(excl),
        not_evaluated_reason=not_eval,
        extra={
            "raw_expired_count": 0,
            "raw_file_missing_count": missing_files,
            "size_mismatch_count": size_mismatches,
            "truncated_count": truncated_cnt,
        },
    )


def _has_profile_data_files(
    device_dir: Path,
    profile: str,
    *,
    read_cache: JsonReadCache | None = None,
) -> bool:
    if read_cache is not None:
        if not read_cache.safe_is_dir(device_dir):
            return False
        paths = [device_dir / fname for fname in _PROFILE_DATA_FILES.get(profile, ())]
        if any(read_cache.cached_is_file(p) is True for p in paths):
            return True
        return any(read_cache.safe_is_file(p) for p in paths)
    if not safe_is_dir(device_dir):
        return False
    return any(safe_is_file(device_dir / fname) for fname in _PROFILE_DATA_FILES.get(profile, ()))


def _meta_has_ok_command(meta: Mapping[str, Any] | None) -> bool:
    if not isinstance(meta, Mapping):
        return False
    commands = meta.get("commands")
    if not isinstance(commands, list):
        return False
    return any(isinstance(c, dict) and c.get("ok") is True for c in commands)


def _meta_section_all_confirmed_unsupported(
    meta: Mapping[str, Any] | None, section: str
) -> bool:
    if not isinstance(meta, Mapping):
        return False
    commands = meta.get("commands")
    if not isinstance(commands, list):
        return False
    matched: list[dict[str, Any]] = []
    for cmd in commands:
        if not isinstance(cmd, dict):
            continue
        sec_list = cmd.get("sections")
        secs: set[str] = set()
        if isinstance(sec_list, list):
            secs.update(str(s).strip() for s in sec_list if isinstance(s, str) and s.strip())
        single = _clean_text(cmd.get("section"))
        if single:
            secs.add(single)
        if section in secs:
            matched.append(cmd)
    if not matched:
        return False
    return all(
        cmd.get("ok") is not True and _is_confirmed_unsupported_cmd(cmd)
        for cmd in matched
    )


def _eval_parse_success(
    *,
    diag_state: str,
    diags: Sequence[_ParsedDiag],
    skip_reason: str | None,
    uncollected_or_failed: bool,
) -> dict[str, Any]:
    empty_extra = {
        "ok_count": 0,
        "field_missing_count": 0,
        "parse_partial_count": 0,
        "parse_failed_count": 0,
        "not_evaluated_count": 0,
        "partial_sections": [],
        "failed_sections": [],
    }
    if skip_reason is not None and diag_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={skip_reason: 1},
            not_evaluated_reason=skip_reason,
            extra=empty_extra,
        )
    if diag_state == "corrupt":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="diagnostics_corrupt",
            extra=empty_extra,
        )
    if diag_state == "missing":
        reason = "upstream_not_collected" if uncollected_or_failed else "diagnostics_missing"
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason=reason,
            extra=empty_extra,
        )

    ok_cnt = 0
    fm_cnt = 0
    partial_cnt = 0
    failed_cnt = 0
    not_eval_cnt = 0
    excl: Counter[str] = Counter()
    partial_sections: list[str] = []
    failed_sections: list[str] = []

    for d in diags:
        if d.status == DIAG_STATUS_NOT_EVALUATED:
            not_eval_cnt += 1
            excl[_not_evaluated_section_reason(d)] += 1
        elif d.status == DIAG_STATUS_OK:
            ok_cnt += 1
        elif d.status == DIAG_STATUS_FIELD_MISSING:
            fm_cnt += 1
        elif d.status == DIAG_STATUS_PARSE_PARTIAL:
            partial_cnt += 1
            partial_sections.append(d.section)
        elif d.status == DIAG_STATUS_PARSE_FAILED:
            failed_cnt += 1
            failed_sections.append(d.section)

    accepted = ok_cnt + fm_cnt
    evaluated = accepted + partial_cnt + failed_cnt
    not_eval = "all_sections_not_evaluated" if evaluated == 0 else None
    return _dim_base(
        numerator=accepted,
        denominator=evaluated,
        excluded_reasons=dict(excl),
        not_evaluated_reason=not_eval,
        extra={
            "ok_count": ok_cnt,
            "field_missing_count": fm_cnt,
            "parse_partial_count": partial_cnt,
            "parse_failed_count": failed_cnt,
            "not_evaluated_count": not_eval_cnt,
            "partial_sections": partial_sections,
            "failed_sections": failed_sections,
        },
    )


def _eval_field_spec(
    spec: FieldSpec,
    payload: Mapping[str, Any] | None,
    diag: _ParsedDiag,
    identity_sources: Mapping[str, Any] | None,
) -> tuple[bool, bool]:
    """Return ``(is_present, is_inventory_fallback)`` for one core field."""
    if payload is None:
        return False, False
    container: Mapping[str, Any] | None = payload
    if spec.subkey is not None:
        sub = payload.get(spec.subkey)
        container = sub if isinstance(sub, Mapping) else None
    if container is None:
        return False, False

    if spec.check_identity_source:
        if isinstance(identity_sources, Mapping):
            if identity_sources.get(spec.name) == "inventory":
                return False, True
        elif "inventory_fallback" in diag.notes and spec.name in diag.fallback_fields:
            return False, True

    if spec.reject_on_parse_failed and diag.status == DIAG_STATUS_PARSE_FAILED:
        return False, False

    val = container.get(spec.name)
    diag_notes = set(diag.notes)
    valid_empty = bool(spec.allow_empty_notes) and bool(diag_notes & set(spec.allow_empty_notes))

    if spec.kind == "non_empty_str":
        return _clean_text(val) is not None, False
    if spec.kind == "non_empty_str_or_num":
        if isinstance(val, bool) or val is None:
            return False, False
        if isinstance(val, (int, float)):
            return True, False
        return _clean_text(val) is not None, False
    if spec.kind == "number":
        return not isinstance(val, bool) and isinstance(val, (int, float)), False
    if spec.kind == "bool":
        return isinstance(val, bool), False
    if spec.kind == "count_ge_0":
        cnt = _non_neg_int(val)
        if cnt is None:
            return False, False
        if cnt > 0:
            return True, False
        return valid_empty, False
    if spec.kind == "interfaces_physical_total":
        cnt = _non_neg_int(val)
        if cnt is None:
            return False, False
        if cnt > 0:
            return True, False
        total = _non_neg_int(container.get("total"))
        return bool((total is not None and total > 0) or valid_empty), False
    if spec.kind == "count_with_items":
        cnt = _non_neg_int(val)
        items = container.get("items")
        if cnt is None or not isinstance(items, list) or len(items) == 0:
            return False, False
        return True, False
    if spec.kind == "list":
        if not isinstance(val, list):
            return False, False
        if len(val) > 0:
            return True, False
        return valid_empty, False
    if spec.kind == "non_empty_list":
        return isinstance(val, list) and len(val) > 0, False
    if spec.kind == "log_count":
        cnt = _non_neg_int(val)
        if cnt is None:
            return False, False
        if cnt > 0:
            return True, False
        tf = _clean_text(container.get("time_filter"))
        if tf == "parsed":
            return True, False
        return bool(valid_empty and "timestamps_unparseable" not in diag_notes), False
    if spec.kind == "log_time_filter":
        tf = _clean_text(val)
        if tf == "parsed":
            return True, False
        if tf == "none":
            log_cnt = _non_neg_int(container.get("log_count"))
            return bool(log_cnt == 0 and valid_empty and "timestamps_unparseable" not in diag_notes), False
        return False, False
    return False, False


def _eval_field_coverage(
    *,
    vendor: str,
    profile: str,
    device_type: str,
    diag_state: str,
    diags: Sequence[_ParsedDiag],
    skip_reason: str | None,
    uncollected_or_failed: bool,
    json_cache: dict[str, dict[str, Any] | None],
    device_dir: Path,
    read_cache: JsonReadCache | None = None,
) -> dict[str, Any]:
    empty_extra = {
        "missing_fields": [],
        "inventory_fallback_fields": [],
        "command_fallback_fields": [],
    }
    if skip_reason is not None and diag_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={skip_reason: 1},
            not_evaluated_reason=skip_reason,
            extra=empty_extra,
        )
    cap = capability_contract(vendor, profile, device_type)
    if cap is None:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="field_contract_unavailable",
            extra=empty_extra,
        )
    if diag_state == "corrupt":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="diagnostics_corrupt",
            extra=empty_extra,
        )
    if diag_state == "missing":
        reason = "upstream_not_collected" if uncollected_or_failed else "diagnostics_missing"
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason=reason,
            extra=empty_extra,
        )

    def _get_json(filename: str) -> dict[str, Any] | None:
        if filename not in json_cache:
            _exists, loaded = _load_json_checked(
                device_dir / filename, read_cache=read_cache
            )
            json_cache[filename] = loaded if isinstance(loaded, dict) else None
        return json_cache[filename]

    present_total = 0
    applicable_total = 0
    excl: Counter[str] = Counter()
    missing_fields: list[str] = []
    inv_fallbacks: list[str] = []
    cmd_fallbacks: list[str] = []

    diag_by_section = {d.section: d for d in diags}
    for section in cap.sections:
        specs = section_field_contract(vendor, profile, section, device_type)
        if not specs:
            continue
        diag = diag_by_section.get(section)
        if diag is None or diag.status == DIAG_STATUS_NOT_EVALUATED:
            excl["section_not_evaluated"] += len(specs)
            continue

        identity_sources: Mapping[str, Any] | None = None
        if section == "identity":
            ident = _get_json("identity.json")
            raw_sources = ident.get("field_sources") if isinstance(ident, dict) else None
            if isinstance(raw_sources, Mapping):
                identity_sources = raw_sources
                if raw_sources.get("hostname") == "inventory":
                    inv_fallbacks.append("identity.hostname")

        inv_names_in_section: set[str] = set()
        if isinstance(identity_sources, Mapping):
            inv_names_in_section = {
                k for k in _IDENTITY_SOURCE_KEYS if identity_sources.get(k) == "inventory"
            }

        for fb in diag.fallback_fields:
            if section == "identity" and fb in inv_names_in_section:
                continue
            tag = fb if fb == section else f"{section}.{fb}"
            if tag not in cmd_fallbacks:
                cmd_fallbacks.append(tag)

        for spec in specs:
            applicable_total += 1
            payload = _get_json(spec.file)
            is_present, is_inv_fb = _eval_field_spec(spec, payload, diag, identity_sources)
            if is_inv_fb:
                tag = f"{section}.{spec.name}"
                if tag not in inv_fallbacks:
                    inv_fallbacks.append(tag)
            if is_present:
                present_total += 1
            else:
                missing_fields.append(f"{section}.{spec.name}")

    not_eval = "no_evaluated_sections" if applicable_total == 0 else None
    return _dim_base(
        numerator=present_total,
        denominator=applicable_total,
        excluded_reasons=dict(excl),
        not_evaluated_reason=not_eval,
        extra={
            "missing_fields": missing_fields,
            "inventory_fallback_fields": inv_fallbacks,
            "command_fallback_fields": cmd_fallbacks,
        },
    )


def _eval_unknown_content(
    *,
    diag_state: str,
    diags: Sequence[_ParsedDiag],
    skip_reason: str | None,
    uncollected_or_failed: bool,
) -> dict[str, Any]:
    empty_extra: dict[str, Any] = {
        "candidate_line_count": 0,
        "unknown_line_count": 0,
        "unknown_line_rate": None,
        "unknown_tokens": [],
        "unknown_tokens_by_section": {},
    }
    if skip_reason is not None and diag_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={skip_reason: 1},
            not_evaluated_reason=skip_reason,
            extra=empty_extra,
        )
    if diag_state == "corrupt":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="diagnostics_corrupt",
            extra=empty_extra,
        )
    if diag_state == "missing":
        reason = "upstream_not_collected" if uncollected_or_failed else "diagnostics_missing"
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason=reason,
            extra=empty_extra,
        )

    cand_total = 0
    unk_total = 0
    excl: Counter[str] = Counter()
    all_tokens: set[str] = set()
    by_section: dict[str, list[str]] = {}

    for d in diags:
        if d.status == DIAG_STATUS_NOT_EVALUATED:
            excl["section_not_evaluated"] += 1
            continue
        if d.unknown_tokens:
            all_tokens.update(d.unknown_tokens)
            by_section[d.section] = sorted(set(d.unknown_tokens))
        if d.candidate_lines <= 0:
            excl["no_candidate_lines"] += 1
            continue
        cand_total += d.candidate_lines
        unk_total += d.unknown_lines

    rate = _rate(unk_total, cand_total)
    not_eval = "no_candidate_lines" if cand_total == 0 else None
    return _dim_base(
        numerator=unk_total,
        denominator=cand_total,
        excluded_reasons=dict(excl),
        not_evaluated_reason=not_eval,
        extra={
            "candidate_line_count": cand_total,
            "unknown_line_count": unk_total,
            "unknown_line_rate": rate,
            "unknown_tokens": sorted(all_tokens),
            "unknown_tokens_by_section": {
                sec: by_section[sec] for sec in sorted(by_section)
            },
        },
    )


def _eval_capability_coverage(
    *,
    vendor: str,
    profile: str,
    device_type: str,
    diag_state: str,
    diags: Sequence[_ParsedDiag],
    meta: Mapping[str, Any] | None,
    skip_reason: str | None,
    uncollected_or_failed: bool,
) -> dict[str, Any]:
    empty_extra: dict[str, Any] = {"uncovered_sections": []}
    if skip_reason is not None and diag_state == "missing":
        return _dim_base(
            numerator=0,
            denominator=0,
            excluded_reasons={skip_reason: 1},
            not_evaluated_reason=skip_reason,
            extra=empty_extra,
        )
    cap = capability_contract(vendor, profile, device_type)
    if cap is None:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="capability_contract_unavailable",
            extra=empty_extra,
        )
    if diag_state == "corrupt":
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="diagnostics_corrupt",
            extra=empty_extra,
        )
    # Legacy pre-LAN-281 collected day (data/meta ok, no parse_diagnostics):
    # cannot determine per-section evaluation without fabricating 0%.
    if diag_state == "missing" and not uncollected_or_failed:
        return _dim_base(
            numerator=0,
            denominator=0,
            not_evaluated_reason="diagnostics_missing",
            extra=empty_extra,
        )

    diag_by_section = {d.section: d for d in diags}
    evaluated = 0
    applicable = 0
    excl: Counter[str] = Counter()
    uncovered: list[str] = []

    for section in cap.sections:
        vendor_excl_reason = cap.vendor_excluded.get(section)
        if vendor_excl_reason is not None:
            excl[vendor_excl_reason] += 1
            continue
        diag = diag_by_section.get(section)
        if diag is not None and diag.status == DIAG_STATUS_NOT_EVALUATED:
            reason = _not_evaluated_section_reason(diag)
            if reason == "no_alarm_command_for_vendor":
                excl["no_alarm_command_for_vendor"] += 1
                continue
            if reason == "confirmed_unsupported":
                excl["confirmed_unsupported"] += 1
                continue
        elif diag is None and _meta_section_all_confirmed_unsupported(meta, section):
            excl["confirmed_unsupported"] += 1
            continue

        applicable += 1
        if diag is not None and diag.status in (
            DIAG_STATUS_OK,
            DIAG_STATUS_FIELD_MISSING,
            DIAG_STATUS_PARSE_PARTIAL,
            DIAG_STATUS_PARSE_FAILED,
        ):
            evaluated += 1
        else:
            uncovered.append(section)

    not_eval = "all_capabilities_excluded" if applicable == 0 else None
    return _dim_base(
        numerator=evaluated,
        denominator=applicable,
        excluded_reasons=dict(excl),
        not_evaluated_reason=not_eval,
        extra={"uncovered_sections": uncovered},
    )


def _dominant_reason(reasons: Sequence[str]) -> str | None:
    if not reasons:
        return None
    counts = Counter(r for r in reasons if r in CONTROLLED_QUALITY_REASONS)
    if not counts:
        return None
    # Highest frequency first, tie-break alphabetically for determinism.
    return min(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]


def _pool_dimensions(records: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Pool 7 dimensions across ``records`` (sum numerators & denominators, never average rates)."""
    pooled: dict[str, dict[str, Any]] = {}
    for key in _DIMENSION_KEYS:
        num = 0
        den = 0
        excl: Counter[str] = Counter()
        not_eval_reasons: list[str] = []
        extra: dict[str, Any] = {}

        if key == "command_success":
            rej_unconf = 0
            fail_other = 0
        elif key == "output_completeness":
            raw_exp = 0
            raw_miss = 0
            size_mis = 0
            trunc = 0
        elif key == "parse_success":
            ok_c = fm_c = part_c = fail_c = ne_c = 0
        elif key == "unknown_content":
            tokens: set[str] = set()
            by_sec: dict[str, set[str]] = {}

        for rec in records:
            dim = rec["dimensions"][key]
            num += int(dim["numerator"])
            den += int(dim["denominator"])
            for rk, rv in (dim.get("excluded_reasons") or {}).items():
                excl[rk] += int(rv)
            r = dim.get("not_evaluated_reason")
            if isinstance(r, str) and r:
                not_eval_reasons.append(r)

            if key == "command_success":
                rej_unconf += int(dim.get("rejected_unconfirmed_count") or 0)
                fail_other += int(dim.get("failed_other_count") or 0)
            elif key == "output_completeness":
                raw_exp += int(dim.get("raw_expired_count") or 0)
                raw_miss += int(dim.get("raw_file_missing_count") or 0)
                size_mis += int(dim.get("size_mismatch_count") or 0)
                trunc += int(dim.get("truncated_count") or 0)
            elif key == "parse_success":
                ok_c += int(dim.get("ok_count") or 0)
                fm_c += int(dim.get("field_missing_count") or 0)
                part_c += int(dim.get("parse_partial_count") or 0)
                fail_c += int(dim.get("parse_failed_count") or 0)
                ne_c += int(dim.get("not_evaluated_count") or 0)
            elif key == "unknown_content":
                for tok in dim.get("unknown_tokens") or ():
                    if isinstance(tok, str) and tok in CONTROLLED_UNKNOWN_TOKENS:
                        tokens.add(tok)
                for sec, sec_toks in (dim.get("unknown_tokens_by_section") or {}).items():
                    if not is_safe_field_name(sec) or not isinstance(sec_toks, list):
                        continue
                    bucket = by_sec.setdefault(sec, set())
                    for tok in sec_toks:
                        if isinstance(tok, str) and tok in CONTROLLED_UNKNOWN_TOKENS:
                            bucket.add(tok)

        if key == "command_success":
            extra = {
                "rejected_unconfirmed_count": rej_unconf,
                "failed_other_count": fail_other,
            }
        elif key == "output_completeness":
            extra = {
                "raw_expired_count": raw_exp,
                "raw_file_missing_count": raw_miss,
                "size_mismatch_count": size_mis,
                "truncated_count": trunc,
            }
        elif key == "parse_success":
            extra = {
                "ok_count": ok_c,
                "field_missing_count": fm_c,
                "parse_partial_count": part_c,
                "parse_failed_count": fail_c,
                "not_evaluated_count": ne_c,
            }
        elif key == "unknown_content":
            extra = {
                "candidate_line_count": den,
                "unknown_line_count": num,
                "unknown_line_rate": _rate(num, den),
                "unknown_tokens": sorted(tokens),
                "unknown_tokens_by_section": {
                    sec: sorted(by_sec[sec]) for sec in sorted(by_sec)
                },
            }

        reason = (
            None
            if den > 0
            else (_dominant_reason(not_eval_reasons) or "no_collection_evidence")
        )
        pooled[key] = _dim_base(
            numerator=num,
            denominator=den,
            excluded_reasons=dict(excl),
            not_evaluated_reason=reason,
            extra=extra,
        )
    return pooled


def _ordered_device_ids(
    inventory: Sequence[Mapping[str, Any]],
    summaries: Mapping[str, Mapping[str, Any]],
    day_dir: Path,
    *,
    read_cache: JsonReadCache | None = None,
) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(raw_id: Any) -> None:
        dev_id = _clean_text(raw_id)
        if dev_id and dev_id not in seen:
            seen.add(dev_id)
            ordered.append(dev_id)

    for row in inventory:
        _add(row.get("id"))
    for profile in PROFILES:
        for dev_id in sorted(summaries.get(profile, {})):
            _add(dev_id)
    has_day_dir = read_cache.safe_is_dir(day_dir) if read_cache is not None else safe_is_dir(day_dir)
    if has_day_dir:
        try:
            children = sorted(
                (p.name for p in day_dir.iterdir() if safe_is_dir(p) and not p.name.startswith(".")),
            )
        except OSError:
            children = []
        for name in children:
            _add(name)
    return ordered


def _resolve_device_group_fields(
    *,
    inv_row: Mapping[str, Any] | None,
    identity: Mapping[str, Any] | None,
    meta_basic: Mapping[str, Any] | None,
    meta_standard: Mapping[str, Any] | None,
    summary_basic: Mapping[str, Any] | None,
    summary_standard: Mapping[str, Any] | None,
) -> tuple[str, str, str, str]:
    """Resolve ``(vendor, model, software_version, device_type)`` without guessing.

    Unknown fields go into the explicit ``"unknown"`` bucket. ``software_version``
    is read strictly from ``identity.json`` (only when ``field_sources`` is absent
    or marks ``software_version == "device"``).
    """
    vendor = (
        _clean_text((inv_row or {}).get("vendor"))
        or _clean_text((meta_basic or {}).get("vendor"))
        or _clean_text((meta_standard or {}).get("vendor"))
        or _clean_text((summary_basic or {}).get("vendor"))
        or _clean_text((summary_standard or {}).get("vendor"))
        or UNKNOWN_BUCKET
    )
    model = (
        _clean_text((inv_row or {}).get("model"))
        or _clean_text((identity or {}).get("model"))
        or _clean_text((meta_basic or {}).get("model"))
        or _clean_text((meta_standard or {}).get("model"))
        or UNKNOWN_BUCKET
    )
    sw: str | None = None
    if isinstance(identity, Mapping):
        sources = identity.get("field_sources")
        if sources is None or (
            isinstance(sources, Mapping) and sources.get("software_version") == "device"
        ):
            sw = _clean_text(identity.get("software_version"))
    software_version = sw or UNKNOWN_BUCKET
    raw_dtype = _clean_text((inv_row or {}).get("device_type"))
    device_type = raw_dtype.lower() if raw_dtype else UNKNOWN_BUCKET
    return vendor, model, software_version, device_type


def evaluate_day(
    day: date,
    *,
    root: Path,
    program_root: Path | None = None,
    generated_at: datetime | None = None,
    read_cache: JsonReadCache | None = None,
) -> dict[str, Any]:
    """Evaluate 7-dimension parse & collection quality for one business day.

    Reads only ``data/<day>/``, inventory, and (when retained) ``raw/<day>/``.
    Never mutates disk, never connects to devices, never calls a model.
    """
    stamp = (generated_at or datetime.now()).replace(microsecond=0).isoformat(sep=" ")
    day_dir = data_day_dir(day, root)
    inventory = _load_inventory_rows(root, program_root=program_root, read_cache=read_cache)
    inv_by_id = {str(r["id"]).strip(): r for r in inventory}
    summaries = {
        p: _load_profile_summary(day, root, p, read_cache=read_cache) for p in PROFILES
    }
    device_ids = _ordered_device_ids(inventory, summaries, day_dir, read_cache=read_cache)

    device_records: list[dict[str, Any]] = []
    by_profile: dict[str, list[dict[str, Any]]] = {p: [] for p in PROFILES}
    by_group: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}

    for device_id in device_ids:
        inv_row = inv_by_id.get(device_id)
        dev_dir = data_device_dir(device_id, day, root)
        json_cache: dict[str, dict[str, Any] | None] = {}
        _id_exists, raw_ident = _load_json_checked(
            dev_dir / "identity.json", read_cache=read_cache
        )
        identity = raw_ident if isinstance(raw_ident, dict) else None
        json_cache["identity.json"] = identity

        metas: dict[str, tuple[str, dict[str, Any] | None]] = {
            p: _load_device_meta(device_id, p, day, root, read_cache=read_cache)
            for p in PROFILES
        }
        vendor, model, software_version, device_type = _resolve_device_group_fields(
            inv_row=inv_row,
            identity=identity,
            meta_basic=metas["basic"][1],
            meta_standard=metas["standard"][1],
            summary_basic=summaries["basic"].get(device_id),
            summary_standard=summaries["standard"].get(device_id),
        )
        inv_disabled = inv_row is not None and inv_row.get("enabled") is False

        for profile in PROFILES:
            summary_row = summaries[profile].get(device_id)
            meta_state, meta = metas[profile]
            diag_state, diags = _load_device_diagnostics(
                device_id, profile, day, root, read_cache=read_cache
            )

            summary_status = _clean_text(summary_row.get("status")) if summary_row else None
            inapplicable = is_known_profile_inapplicable(vendor, profile, device_type)
            disabled_unattempted = inv_disabled and summary_status not in ("ok", "fail") and meta_state == "missing"

            skip_reason: str | None = None
            if summary_status == "skipped":
                skip_reason = "skipped"
            elif disabled_unattempted:
                skip_reason = "disabled"
            elif inapplicable and summary_status not in ("ok", "fail") and meta_state == "missing":
                skip_reason = "profile_not_applicable"

            has_data_files = _has_profile_data_files(dev_dir, profile, read_cache=read_cache)
            meta_has_ok = _meta_has_ok_command(meta)
            # True when we know no evaluable output reached the parser (not collected,
            # not_attempted, SSH connect failure, or every command failed/rejected).
            uncollected_or_failed = (
                (summary_status != "ok" and meta_state == "missing" and not has_data_files)
                or (meta_state == "ok" and not meta_has_ok)
            )

            dims = {
                "collection_success": _eval_collection_success(
                    summary_row=summary_row,
                    meta_state=meta_state,
                    meta=meta,
                    disabled_unattempted=disabled_unattempted,
                    inapplicable=inapplicable,
                ),
                "command_success": _eval_command_success(
                    meta_state=meta_state,
                    meta=meta,
                    skip_reason=skip_reason,
                ),
                "output_completeness": _eval_output_completeness(
                    device_id=device_id,
                    day=day,
                    root=root,
                    meta_state=meta_state,
                    meta=meta,
                    skip_reason=skip_reason,
                ),
                "parse_success": _eval_parse_success(
                    diag_state=diag_state,
                    diags=diags,
                    skip_reason=skip_reason,
                    uncollected_or_failed=uncollected_or_failed,
                ),
                "field_coverage": _eval_field_coverage(
                    vendor=vendor,
                    profile=profile,
                    device_type=device_type,
                    diag_state=diag_state,
                    diags=diags,
                    skip_reason=skip_reason,
                    uncollected_or_failed=uncollected_or_failed,
                    json_cache=json_cache,
                    device_dir=dev_dir,
                    read_cache=read_cache,
                ),
                "unknown_content": _eval_unknown_content(
                    diag_state=diag_state,
                    diags=diags,
                    skip_reason=skip_reason,
                    uncollected_or_failed=uncollected_or_failed,
                ),
                "capability_coverage": _eval_capability_coverage(
                    vendor=vendor,
                    profile=profile,
                    device_type=device_type,
                    diag_state=diag_state,
                    diags=diags,
                    meta=meta,
                    skip_reason=skip_reason,
                    uncollected_or_failed=uncollected_or_failed,
                ),
            }

            record = {
                "device_id": device_id,
                "profile": profile,
                "vendor": vendor,
                "model": model,
                "software_version": software_version,
                "device_type": device_type,
                "dimensions": dims,
            }
            device_records.append(record)
            by_profile[profile].append(record)
            group_key = (profile, vendor, model, software_version)
            by_group.setdefault(group_key, []).append(record)

    profiles_summary: dict[str, Any] = {}
    for profile in PROFILES:
        recs = by_profile[profile]
        profiles_summary[profile] = {
            "device_count": len(recs),
            "dimensions": _pool_dimensions(recs),
        }

    groups_list: list[dict[str, Any]] = []
    for (profile, vendor, model, sw) in sorted(by_group):
        recs = by_group[(profile, vendor, model, sw)]
        groups_list.append(
            {
                "profile": profile,
                "vendor": vendor,
                "model": model,
                "software_version": sw,
                "device_count": len(recs),
                "dimensions": _pool_dimensions(recs),
            }
        )

    return {
        "schema_version": QUALITY_SCHEMA_VERSION,
        "date": day.isoformat(),
        "generated_at": stamp,
        "profiles": profiles_summary,
        "groups": groups_list,
        "devices": device_records,
    }


def _is_valid_dim_dict(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    if obj.get("status") not in CONTROLLED_QUALITY_STATUSES:
        return False
    if _non_neg_int(obj.get("numerator")) is None:
        return False
    if _non_neg_int(obj.get("denominator")) is None:
        return False
    rate = obj.get("rate")
    if rate is not None and (isinstance(rate, bool) or not isinstance(rate, (int, float))):
        return False
    return True


def is_valid_quality(
    payload: Any,
    *,
    expected_day: date | str | None = None,
) -> bool:
    """Strict structural check for a ``reports/<day>/quality.json`` document."""
    if not isinstance(payload, dict):
        return False
    if _non_neg_int(payload.get("schema_version")) != QUALITY_SCHEMA_VERSION:
        return False
    raw_date = _clean_text(payload.get("date"))
    if raw_date is None or len(raw_date) != 10:
        return False
    try:
        date.fromisoformat(raw_date)
    except ValueError:
        return False
    if expected_day is not None:
        expected_str = (
            expected_day.isoformat()
            if isinstance(expected_day, date)
            else expected_day.strip()
        )
        if raw_date != expected_str:
            return False
    profiles = payload.get("profiles")
    if not isinstance(profiles, dict):
        return False
    for profile in PROFILES:
        block = profiles.get(profile)
        if not isinstance(block, dict):
            return False
        dims = block.get("dimensions")
        if not isinstance(dims, dict):
            return False
        for key in _DIMENSION_KEYS:
            if not _is_valid_dim_dict(dims.get(key)):
                return False
    devices = payload.get("devices")
    if not isinstance(devices, list):
        return False
    for row in devices:
        if not isinstance(row, dict):
            return False
        if _clean_text(row.get("device_id")) is None:
            return False
        if row.get("profile") not in PROFILES:
            return False
        dims = row.get("dimensions")
        if not isinstance(dims, dict):
            return False
        for key in _DIMENSION_KEYS:
            if not _is_valid_dim_dict(dims.get(key)):
                return False
    groups = payload.get("groups")
    if not isinstance(groups, list):
        return False
    for grp in groups:
        if not isinstance(grp, dict) or grp.get("profile") not in PROFILES:
            return False
        dims = grp.get("dimensions")
        if not isinstance(dims, dict):
            return False
        for key in _DIMENSION_KEYS:
            if not _is_valid_dim_dict(dims.get(key)):
                return False
    return True


def load_day_quality(day: date, *, root: Path) -> dict[str, Any] | None:
    """Load and validate ``reports/<day>/quality.json`` for ``day``, or return ``None``."""
    _exists, payload = _load_json_checked(daily_quality_file(day, root))
    if payload is not None and is_valid_quality(payload, expected_day=day):
        return payload
    return None


def write_day_quality(
    day: date,
    *,
    root: Path,
    program_root: Path | None = None,
    generated_at: datetime | None = None,
    read_cache: JsonReadCache | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Evaluate and atomically write ``reports/<day>/quality.json``."""
    payload = evaluate_day(
        day,
        root=root,
        program_root=program_root,
        generated_at=generated_at,
        read_cache=read_cache,
    )
    path = daily_quality_file(day, root)
    write_json(path, payload)
    return path, payload
