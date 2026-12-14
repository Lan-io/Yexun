"""Fictional configuration backups for demo data roots (LAN-189).

The cloud demo never reads the field ``backups/`` (configurations are not published, even
sanitized), so without this module a demo root has no ``.cfg`` to diff. This module writes
invented, vendor-flavoured configurations into ``<demo root>/backups/<day>/<id>.cfg`` so the
cockpit's config diff view has something to show.

The text is built only from the demo root's own (already sanitized) inventory: the device id,
its sanitized hostname and vendor. Addresses come from ``198.18.0.0/15`` (the demo range the
leak scan accepts). Each file starts with a line saying it is fictional.

The change pattern follows the demo root's own ``analysis.json``: a device's configuration
gets one more revision on every day its ``backup_status`` is ``changed`` and stays identical
on ``unchanged`` days, so the calendar and the diff agree. Configuration download stays off on
demo roots; only the redacted diff is ever served.

Nothing here reads the source data root, ``raw/``, ``backups/`` or ``config/``, or calls a model.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

FICTIONAL_HEADER = "Yexun demo: fictional configuration, not taken from any device"
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_WRITE_STATUSES = {"changed", "unchanged", "present"}


def _octet(device_id: str) -> int:
    return sum(device_id.encode("ascii", errors="ignore")) % 200 + 10


def _huawei_like(hostname: str, device_id: str, version: int, *, h3c: bool) -> list[str]:
    n = _octet(device_id)
    comment = "#"
    lines = [
        f"{comment} {FICTIONAL_HEADER}",
        comment,
        f" sysname {hostname}",
        comment,
        " info-center loghost 198.18.250.10" if not h3c else " info-center loghost 198.18.250.10 facility local6",
        comment,
        f" snmp-agent community read cipher %^%#demo{version:03d}rotated%^%#",
        " snmp-agent sys-info version v3",
        comment,
        " local-user ops password irreversible-cipher $1a$demo$abcdefghij$",
        " local-user ops service-type ssh",
        comment,
        "acl number 3001",
        " rule 5 permit ip source 198.18.10.0 0.0.0.255",
    ]
    for k in range(1, version + 1):
        if k % 3 == 1:
            lines.append(f" rule {5 + 5 * k} permit ip source 198.18.{20 + k}.0 0.0.0.255")
    lines += [" rule 1000 deny ip", comment]
    for port in range(1, 5):
        lines.append(f"interface GigabitEthernet1/0/{port}")
        desc = f"to-SITE-A-acc-{port:02d}"
        if port == 2 and version >= 2:
            desc = f"to-SITE-A-acc-{port:02d}-v{version // 2}"
        lines.append(f" description {desc}")
        if port == 4 and version % 2 == 1:
            lines.append(" shutdown")
        lines.append(comment)
    lines.append(f"interface Vlanif{n}" if not h3c else f"interface Vlan-interface{n}")
    lines.append(f" ip address 198.18.{n}.1 255.255.255.0")
    lines.append(comment)
    lines.append(f"ip route-static 0.0.0.0 0.0.0.0 198.18.{n}.254")
    for k in range(1, version + 1):
        if k % 3 != 1:
            lines.append(f"ip route-static 198.18.{100 + k}.0 255.255.255.0 198.18.{n}.{200 + k}")
    if version >= 3:
        lines.append(comment)
        lines.append(f" local-user audit{version} password irreversible-cipher $1a$demo$v{version}$")
    lines.append(comment)
    lines.append("return")
    return lines


def _dptech_like(hostname: str, device_id: str, version: int) -> list[str]:
    n = _octet(device_id)
    lines = [
        f"! {FICTIONAL_HEADER}",
        f"hostname {hostname}",
        "!",
        "user-manage user ops password %@%@demoXYZ" + f"{version:03d}",
        "!",
        f"interface gige0_1\n ip address 198.18.{n}.1/24",
        "!",
        f"ip route 0.0.0.0/0 198.18.{n}.254",
    ]
    for k in range(1, version + 1):
        lines.append(f"ip route 198.18.{100 + k}.0/24 198.18.{n}.{200 + k}")
        if k % 2 == 0:
            lines.append(f"security-policy rule demo-{k} src-zone trust dst-zone untrust action permit")
    lines += ["!", "end"]
    return "\n".join(lines).splitlines()


def fictional_config(device: dict[str, Any], version: int) -> str:
    """Invented configuration text for one demo device at one revision (0, 1, 2 …)."""
    device_id = str(device.get("id") or "")
    hostname = str(device.get("hostname") or device_id)
    vendor = str(device.get("vendor") or "").lower()
    if "dptech" in vendor:
        lines = _dptech_like(hostname, device_id, version)
    else:
        lines = _huawei_like(hostname, device_id, version, h3c="h3c" in vendor)
    return "\n".join(lines) + "\n"


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_fictional_backups(root: Path) -> int:
    """Write ``backups/<day>/<id>.cfg`` for every analysed day of the demo ``root``.

    ``root`` must be a demo root built by this package (inventory under
    ``docs/device-inventory.json``, analyses under ``reports/<day>/analysis.json``).
    Returns the number of files written.
    """
    inventory = _load(root / "docs" / "device-inventory.json")
    if not isinstance(inventory, list):
        return 0
    devices = {
        str(row["id"]): row
        for row in inventory
        if isinstance(row, dict) and isinstance(row.get("id"), str) and _ID_RE.fullmatch(row["id"])
    }
    reports = root / "reports"
    days = sorted(
        p.name for p in reports.iterdir() if p.is_dir() and _DAY_RE.fullmatch(p.name)
    ) if reports.is_dir() else []
    versions: dict[str, int] = {}
    written = 0
    for day in days:
        analysis = _load(reports / day / "analysis.json")
        rows = analysis.get("inspected") if isinstance(analysis, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            device_id = str(row.get("device_id") or "")
            status = row.get("backup_status")
            if device_id not in devices or status not in _WRITE_STATUSES:
                continue
            if status == "changed":
                versions[device_id] = versions.get(device_id, 0) + 1
            target = root / "backups" / day / f"{device_id}.cfg"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                fictional_config(devices[device_id], versions.get(device_id, 0)),
                encoding="utf-8",
                newline="\n",
            )
            written += 1
    return written
