"""``GET /api/backups/baseline``: configuration baseline hits per device (LAN-194).

Read only. For each inventory device, the newest stored backup on or before the
selected day (looking back at most ``LOOKBACK_DAYS``) is read through
``open_backup_file`` (same containment checks as the download) and checked against
``config/baseline-rules.yaml`` by ``aion.analysis.config_baseline``. Only rule ids,
line numbers and redacted lines leave this module, never the file body. Hits are for
display: they do not enter P0–P3, the health rate or the report. Works on demo roots
too (their configs are fictional).
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from aion.analysis.config_baseline import Rule, check_config, covered_vendors, load_rules
from aion.cockpit.backups import DEVICE_ID_RE, open_backup_file
from aion.cockpit.deck import dataset_info, load_inventory_full
from aion.config import PROJECT_ROOT, ConfigError

LOOKBACK_DAYS = 31


def latest_backup(root: Path, day: date, device_id: str) -> tuple[date, bytes] | None:
    for back in range(LOOKBACK_DAYS + 1):
        when = day - timedelta(days=back)
        body = open_backup_file(root, when, device_id)
        if body is not None:
            return when, body
    return None


def assemble_baseline(
    root: Path,
    day: date,
    *,
    program_root: Path | None = None,
    rules: list[Rule] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "date": day.isoformat(),
        "dataset": dataset_info(root),
        "rules": [],
        "devices": [],
        "summary": {"checked": 0, "with_hits": 0, "hits": 0, "no_backup": 0, "not_covered": 0},
        "error": None,
    }
    try:
        active = rules if rules is not None else load_rules(PROJECT_ROOT)
    except ConfigError as exc:
        payload["error"] = f"rules_invalid: {exc}"[:300]
        return payload
    covered = covered_vendors(active)
    payload["rules"] = [
        {"id": r.id, "title": r.title, "category": r.category, "why": r.why, "vendors": sorted(r.checks)}
        for r in active
    ]
    by_id = {r.id: r for r in active}
    summary = payload["summary"]
    for dev in load_inventory_full(root, program_root=program_root):
        device_id = str(dev.get("id") or "")
        if not DEVICE_ID_RE.fullmatch(device_id):
            continue
        vendor = str(dev.get("vendor") or "")
        row: dict[str, Any] = {
            "device_id": device_id,
            "hostname": dev.get("hostname") or device_id,
            "management_ip": dev.get("management_ip") or "",
            "vendor": vendor,
            "status": "checked",
            "backup_date": None,
            "hits": [],
        }
        if vendor not in covered:
            row["status"] = "not_covered"
            summary["not_covered"] += 1
        else:
            found = latest_backup(root, day, device_id)
            if found is None:
                row["status"] = "no_backup"
                summary["no_backup"] += 1
            else:
                when, body = found
                row["backup_date"] = when.isoformat()
                hits = check_config(body.decode("utf-8", errors="replace"), vendor, active)
                row["hits"] = [
                    {**h.to_json(), "title": by_id[h.rule_id].title, "category": by_id[h.rule_id].category}
                    for h in hits
                ]
                summary["checked"] += 1
                summary["hits"] += len(hits)
                summary["with_hits"] += 1 if hits else 0
        payload["devices"].append(row)
    return payload
