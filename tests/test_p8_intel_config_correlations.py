"""Offline tests for LAN-285: config change domains and temporal risk correlations.

Covers:
1. Huawei, H3C, and DPtech configuration change-domain classification across all
   9 allowed domains (aaa, acl, interface, ntp, other, routing, snmp, stp, vlan),
   including undo/no prefixes, section-header inheritance, and interface Vlanif
   disambiguation.
2. Confirmed unchanged configs (identical text, clock/banner noise, and
   ciphertext re-encoding) serialize as empty JSON array ``[]``.
3. Missing previous backup, missing current backup, 0-byte files, symlinks,
   oversized files, and binary NUL files remain SQL ``NULL`` (never ``[]``).
4. Secrets, passwords, SNMP communities, keys, and raw config text never enter
   SQLite ``device_metrics`` or the ``GET /api/device/<id>/trend`` response.
5. Repeated rebuilds are idempotent.
6. Single-day incremental rebuild matches ``--all-days`` full-history rebuild
   byte-for-row (including v3->v4 backfill).
7. Confirmed new risk onset on ``T``, ``T+1``, ``T+2``, and ``T+3`` emits
   ``temporal_overlap`` with exact ``change_date``, ``domains``, ``risk_code``,
   ``port``, ``onset_date``, ``prior_absent_date``, ``lag_days``, and the
   non-causality disclaimer.
8. Pre-existing continuing risk (including across ``start_30 - 1``) never emits
   a false new-onset correlation; confirmed resolved + recurrent onset does.
9. Unconfirmed / missing / not_collected / not_evaluated dates (including
   dual-source ``prior_unread`` guard) never fabricate recovery or new onset;
   missing history returns ``insufficient_history``.
10. Onsets at ``T+4`` or later (outside the 3-day window) emit no correlation.
11. SQLite v4, hybrid (unindexed disk days), and disk fallback produce
    identical ``config_correlations`` semantics and preserve old API fields.
12. Demo dataset build with fictional configs populates domain tags cleanly and
    passes ``scan_for_leaks()`` with zero leaks.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis.config_diff import (  # noqa: E402
    ALLOWED_CHANGE_DOMAINS,
    classify_config_change_domains,
    compute_day_config_change_domains,
    parse_change_domains,
    serialize_change_domains,
)
from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.backups import open_backup_file  # noqa: E402
from aion.cockpit.index import SCHEMA_VERSION, rebuild_index  # noqa: E402
from aion.demo.sanitize import build_demo_dataset  # noqa: E402
from aion.intelligence import (  # noqa: E402
    CONFIG_CORRELATION_DISCLAIMER,
    RELATION_TEMPORAL_OVERLAP,
    SIGNAL_ATTENTION,
    SIGNAL_INFO,
    analyze_config_risk_correlations,
)
from aion.paths import backups_device_file, cockpit_index_file  # noqa: E402


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _write_cfg(root: Path, day: date, device_id: str, text: str) -> Path:
    path = backups_device_file(device_id, day, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inventory() -> list[dict[str, Any]]:
    return [
        {
            "id": "dev-01",
            "hostname": "SITE-A-CORE-S12700E-01",
            "management_ip": "192.0.2.11",
            "vendor": "Huawei",
            "model": "S12700E-4",
            "device_type": "switch",
            "role": "core",
            "site": "SITE-A",
            "enabled": True,
            "tags": ["critical"],
            "username": "readonly_ops",
            "auth_method": "publickey",
            "ssh_key": "readonly_rsa",
            "ssh_port": 22,
        },
        {
            "id": "dev-02",
            "hostname": "SITE-A-AGG-S10506-02",
            "management_ip": "192.0.2.12",
            "vendor": "H3C",
            "model": "S10506",
            "device_type": "switch",
            "role": "aggregation",
            "site": "SITE-A",
            "enabled": True,
            "tags": [],
            "username": "readonly_ops",
            "auth_method": "publickey",
            "ssh_key": "readonly_rsa",
            "ssh_port": 22,
        },
        {
            "id": "dev-03",
            "hostname": "SITE-A-FW-DP-03",
            "management_ip": "192.0.2.13",
            "vendor": "DPtech",
            "model": "LSW6600",
            "device_type": "switch",
            "role": "border",
            "site": "SITE-A",
            "enabled": True,
            "tags": [],
            "username": "readonly_ops",
            "auth_method": "publickey",
            "ssh_key": "readonly_rsa",
            "ssh_port": 22,
        },
    ]


def _write_device_day(
    root: Path,
    day: date,
    device: dict[str, Any],
    *,
    basic_status: str = "ok",
    standard_status: str = "ok",
    cpu: float | None = 25.0,
    memory: float | None = 45.0,
    temp_max: float | None = 38.0,
) -> None:
    dev_id = str(device["id"])
    base = root / "data" / day.isoformat() / dev_id
    _write_json(
        base / "identity.json",
        {
            "hostname": device["hostname"],
            "model": device["model"],
            "software_version": "V200R021",
            "uptime": "12 days, 3 hours, 15 minutes",
        },
    )
    _write_json(
        base / "resources.json",
        {
            "cpu": {"system_cpu_usage_percent": cpu},
            "memory": {"memory_using_percent": memory},
        },
    )
    _write_json(
        base / "environment.json",
        {"temperature": {"max_c": temp_max, "abnormal": 0}},
    )
    _write_json(
        base / "interfaces.json",
        {
            "total": 4,
            "up": 4,
            "down": 0,
            "admin_down": 0,
            "physical_total": 4,
            "physical_up": 4,
            "error_in_sum": 0,
            "error_out_sum": 0,
            "interfaces_sample": [
                {"name": "GigabitEthernet1/0/1", "state": "up", "line": "GigabitEthernet1/0/1 up up 0% 0% 0 0"},
                {"name": "GigabitEthernet1/0/2", "state": "up", "line": "GigabitEthernet1/0/2 up up 0% 0% 0 0"},
                {"name": "GigabitEthernet1/0/3", "state": "up", "line": "GigabitEthernet1/0/3 up up 0% 0% 0 0"},
                {"name": "GigabitEthernet1/0/4", "state": "up", "line": "GigabitEthernet1/0/4 up up 0% 0% 0 0"},
            ],
        },
    )
    _write_json(
        base / "alarms.json",
        {"active_count": 0, "recent_log_last_24h_count": 0},
    )
    _write_json(base / "clock.json", {"ntp_synchronized": True})
    _write_json(base / "config_backup.json", {"collected": True, "bytes": 1024})
    _write_json(
        base / "meta_basic.json",
        {"profile": "basic", "success": basic_status == "ok", "commands": []},
    )
    _write_json(
        base / "meta_standard.json",
        {"profile": "standard", "success": standard_status == "ok", "commands": []},
    )


def _write_day_analysis(
    root: Path,
    day: date,
    devices: list[dict[str, Any]],
    *,
    statuses: dict[str, tuple[str, str]] | None = None,
    risks: list[dict[str, Any]] | None = None,
    parse_warnings: list[dict[str, Any]] | None = None,
    backup_status: dict[str, str] | None = None,
) -> None:
    st_map = statuses or {}
    bs_map = backup_status or {}
    all_risks = list(risks or [])
    for profile in ("basic", "standard"):
        rows = []
        ok_cnt = 0
        fail_cnt = 0
        for dev in devices:
            dev_id = str(dev["id"])
            bst, sst = st_map.get(dev_id, ("ok", "ok"))
            st = bst if profile == "basic" else sst
            if st == "ok":
                ok_cnt += 1
            elif st == "fail":
                fail_cnt += 1
            rows.append({"device_id": dev_id, "status": st})
        _write_json(
            root / "data" / day.isoformat() / f"summary_{profile}.json",
            {
                "profile": profile,
                "eligible_count": len(devices),
                "attempted_count": ok_cnt + fail_cnt,
                "succeeded_count": ok_cnt,
                "failed_count": fail_cnt,
                "devices": rows,
            },
        )

    sev_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    inspected = []
    for dev in devices:
        dev_id = str(dev["id"])
        bst, sst = st_map.get(dev_id, ("ok", "ok"))
        dev_risks = [r for r in all_risks if r.get("device_id") == dev_id]
        worst = None
        if dev_risks:
            worst = min(
                (str(r["severity"]) for r in dev_risks),
                key=lambda s: sev_rank.get(s, 99),
            )
        score = 100 if not dev_risks else max(0, 100 - 10 * len(dev_risks))
        inspected.append(
            {
                "device_id": dev_id,
                "hostname": dev["hostname"],
                "management_ip": dev["management_ip"],
                "vendor": dev["vendor"],
                "role": dev["role"],
                "basic_status": bst,
                "standard_status": sst,
                "worst_severity": worst,
                "device_score": score,
                "backup_status": bs_map.get(dev_id, "unchanged"),
                "cpu_percent": 25.0,
                "memory_percent": 45.0,
                "ntp_synchronized": True,
            }
        )
    _write_json(
        root / "reports" / day.isoformat() / "analysis.json",
        {
            "date": day.isoformat(),
            "generated_at": f"{day.isoformat()} 04:05:00",
            "inspected_count": len(inspected),
            "inspected": inspected,
            "risks": all_risks,
            "parse_warnings": list(parse_warnings or []),
            "risk_level": "P1" if any(r["severity"] == "P1" for r in all_risks) else "ok",
        },
    )


def _dump_table(db_path: Path, table: str, order_by: str) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(f"SELECT * FROM {table} ORDER BY {order_by}").fetchall()
    finally:
        conn.close()


_HUAWEI_BASE = """\
# Last configuration was updated at 2026-12-01 02:00:00+08:00
 sysname SITE-A-CORE-01
#
 ntp-service unicast-server 192.0.2.50
#
 snmp-agent community read cipher %^%#syntheticCipherA1%^%#
 snmp-agent sys-info version v3
#
 local-user ops password irreversible-cipher $1a$demo$aaa111$
 local-user ops service-type ssh
#
 stp mode rstp
#
 vlan batch 10 20
#
vlan 10
 description Office
#
acl number 3001
 rule 5 permit ip source 192.0.2.0 0.0.0.255
 rule 1000 deny ip
#
interface GigabitEthernet1/0/1
 description uplink
 port link-type access
 port default vlan 10
#
interface Vlanif10
 ip address 192.0.2.1 255.255.255.0
#
ip route-static 0.0.0.0 0.0.0.0 192.0.2.254
#
return
"""

_H3C_BASE = """\
# Last configuration updated 2026-12-01 02:00:00
 sysname SITE-A-AGG-02
#
 ntp-service unicast-server 192.0.2.51
#
 snmp-agent community read cipher $c$3$oldH3cCipher
#
 local-user readonly class manage
  password hash $h$6$oldHash$
  service-type ssh
#
 stp global enable
#
vlan 100
 description Servers
#
acl advanced 3100
 rule 10 permit ip source 192.0.2.0 0.0.0.255
#
interface Ten-GigabitEthernet1/0/1
 port link-mode bridge
 description to-core
 port access vlan 100
#
interface Vlan-interface100
 ip address 192.0.2.2 255.255.255.0
#
ip route-static 198.51.100.0 24 192.0.2.254
#
return
"""

_DPTECH_BASE = """\
! Building configuration...
hostname SITE-A-FW-03
!
ntp server 192.0.2.52
!
snmp-server community read cipher %@%@dpOldCipher123
!
user-manage user ops password %@%@dpUserOld123
!
stp enable
!
vlan 50
!
interface gige0_1
 ip address 192.0.2.3/24
!
ip route 0.0.0.0/0 192.0.2.254
!
security-policy rule allow-web src-zone trust dst-zone untrust action permit
!
end
"""


class TestConfigDomainClassification(unittest.TestCase):
    def test_huawei_all_domains_and_header_inheritance(self) -> None:
        cases: list[tuple[str, str, list[str]]] = [
            (
                "interface GigabitEthernet1/0/1\n description uplink",
                "interface GigabitEthernet1/0/1\n description uplink-new\n shutdown",
                ["interface"],
            ),
            (
                " port default vlan 10",
                " port default vlan 20",
                ["vlan"],
            ),
            (
                "interface Vlanif10\n ip address 192.0.2.1 255.255.255.0",
                "interface Vlanif10\n ip address 192.0.2.9 255.255.255.0",
                ["interface"],
            ),
            (
                "vlan 10\n description Office",
                "vlan 10\n description Office-B",
                ["vlan"],
            ),
            (
                " ntp-service unicast-server 192.0.2.50",
                " ntp-service unicast-server 192.0.2.50\n ntp-service authentication-keyid 1 authentication-mode md5 cipher %^%#k%^%#",
                ["ntp"],
            ),
            (
                " snmp-agent sys-info version v3",
                " snmp-agent sys-info version v2c\n snmp-agent community write simple UltraSecretComm99",
                ["snmp"],
            ),
            (
                "acl number 3001\n rule 5 permit ip source 192.0.2.0 0.0.0.255",
                "acl number 3001\n rule 5 permit ip source 192.0.2.0 0.0.0.255\n rule 10 deny ip source 198.51.100.0 0.0.0.255",
                ["acl"],
            ),
            (
                "ip route-static 0.0.0.0 0.0.0.0 192.0.2.254",
                "ip route-static 0.0.0.0 0.0.0.0 192.0.2.254\nundo ip route-static 203.0.113.0 24 192.0.2.253",
                ["routing"],
            ),
            (
                " local-user ops service-type ssh",
                " local-user ops service-type ssh\n local-user audit password simple TopSecretPass88",
                ["aaa"],
            ),
            (
                " stp mode rstp",
                " stp mode mstp",
                ["stp"],
            ),
            (
                " sysname SITE-A-CORE-01",
                " sysname SITE-A-CORE-01\n info-center loghost 192.0.2.60",
                ["other"],
            ),
        ]
        for old_part, new_part, expected in cases:
            with self.subTest(expected=expected, new_part=new_part):
                prev = _HUAWEI_BASE.replace(old_part, old_part)
                curr = _HUAWEI_BASE.replace(old_part, new_part)
                got = classify_config_change_domains(prev, curr)
                self.assertEqual(got, expected)
                for tag in got:
                    self.assertIn(tag, ALLOWED_CHANGE_DOMAINS)

    def test_h3c_and_dptech_domains_multi_sorted_dedup(self) -> None:
        h3c_curr = _H3C_BASE.replace(
            " description to-core",
            " description to-core-b",
        ).replace(
            "ip route-static 198.51.100.0 24 192.0.2.254",
            "ip route-static 198.51.100.0 24 192.0.2.254\nip route-static 203.0.113.0 24 192.0.2.254",
        ).replace(
            " stp global enable",
            " undo stp global enable",
        ).replace(
            "vlan 100\n description Servers",
            "vlan 100\n description Servers\nvlan 101",
        )
        self.assertEqual(
            classify_config_change_domains(_H3C_BASE, h3c_curr),
            ["interface", "routing", "stp", "vlan"],
        )

        # Verify H3C acl/aaa/ntp/snmp/other
        h3c_sec = _H3C_BASE.replace(
            " rule 10 permit ip source 192.0.2.0 0.0.0.255",
            " rule 10 permit ip source 192.0.2.0 0.0.0.255\n rule 20 deny tcp",
        ).replace(
            " ntp-service unicast-server 192.0.2.51",
            " ntp-service unicast-server 192.0.2.99",
        ).replace(
            " snmp-agent community read cipher $c$3$oldH3cCipher",
            " snmp-agent community read cipher $c$3$oldH3cCipher\n snmp-agent target-host trap address udp-domain 192.0.2.77",
        ).replace(
            "  service-type ssh",
            "  service-type ssh terminal",
        ).replace(
            " sysname SITE-A-AGG-02",
            " sysname SITE-A-AGG-02-NEW",
        )
        self.assertEqual(
            classify_config_change_domains(_H3C_BASE, h3c_sec),
            ["aaa", "acl", "ntp", "other", "snmp"],
        )

        # DPtech style
        dp_curr = _DPTECH_BASE.replace(
            "ntp server 192.0.2.52",
            "ntp server 192.0.2.88",
        ).replace(
            "snmp-server community read cipher %@%@dpOldCipher123",
            "snmp-server community read cipher %@%@dpOldCipher123\nsnmp-server community write simple DpSecretComm77",
        ).replace(
            "user-manage user ops password %@%@dpUserOld123",
            "user-manage user ops password %@%@dpUserOld123\nuser-manage user ops2 password simple DpSecretPass77",
        ).replace(
            "security-policy rule allow-web src-zone trust dst-zone untrust action permit",
            "security-policy rule allow-web src-zone trust dst-zone untrust action permit\nsecurity-policy rule deny-all action deny",
        ).replace(
            "ip route 0.0.0.0/0 192.0.2.254",
            "ip route 0.0.0.0/0 192.0.2.254\nip route 203.0.113.0/24 192.0.2.253",
        ).replace(
            "vlan 50",
            "vlan 50\nvlan 60",
        ).replace(
            "stp enable",
            "no stp enable",
        ).replace(
            "interface gige0_1\n ip address 192.0.2.3/24",
            "interface gige0_1\n ip address 192.0.2.4/24",
        )
        self.assertEqual(
            classify_config_change_domains(_DPTECH_BASE, dp_curr),
            ["aaa", "acl", "interface", "ntp", "routing", "snmp", "stp", "vlan"],
        )

    def test_unchanged_clock_banner_and_cipher_rotation_emit_empty_list(self) -> None:
        rotated_hw = (
            _HUAWEI_BASE.replace("2026-12-01 02:00:00+08:00", "2026-12-02 02:00:00+08:00")
            .replace("%^%#syntheticCipherA1%^%#", "%^%#syntheticCipherB2%^%#")
            .replace("$1a$demo$aaa111$", "$1a$demo$bbb222$")
        )
        rotated_hw = "header login information % Welcome %\n" + rotated_hw
        self.assertEqual(classify_config_change_domains(_HUAWEI_BASE, rotated_hw), [])
        self.assertEqual(serialize_change_domains([]), "[]")
        self.assertEqual(parse_change_domains("[]"), [])
        self.assertIsNone(parse_change_domains(None))
        self.assertIsNone(parse_change_domains("not-json"))
        self.assertIsNone(parse_change_domains('["unknown_domain"]'))
        self.assertEqual(serialize_change_domains(None), None)
        with self.assertRaises(ValueError):
            serialize_change_domains(["invalid"])

    def test_missing_symlink_oversize_binary_stay_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d1 = date(2026, 12, 10)
            d2 = date(2026, 12, 11)
            d3 = date(2026, 12, 12)
            _write_cfg(root, d2, "dev-01", _HUAWEI_BASE)

            # No prior backup -> None (NULL)
            self.assertIsNone(compute_day_config_change_domains(root, d2, "dev-01"))
            # No current backup -> None (NULL)
            self.assertIsNone(compute_day_config_change_domains(root, d3, "dev-01"))

            # Empty 0-byte current file -> None (NULL)
            _write_cfg(root, d3, "dev-01", "")
            self.assertIsNone(compute_day_config_change_domains(root, d3, "dev-01"))

            # Identical previous and current -> []
            _write_cfg(root, d3, "dev-01", _HUAWEI_BASE)
            self.assertEqual(compute_day_config_change_domains(root, d3, "dev-01"), [])

            # Binary NUL byte in current -> None
            p3 = backups_device_file("dev-01", d3, root)
            p3.write_bytes(b"interface GE1/0/1\x00\xff")
            self.assertIsNone(compute_day_config_change_domains(root, d3, "dev-01"))

            # Oversized current -> None
            p3.write_text(_HUAWEI_BASE, encoding="utf-8")
            self.assertIsNone(
                compute_day_config_change_domains(root, d3, "dev-01", max_bytes=32)
            )

            # Symlink at newest older backup must fail closed (must NOT skip past it to d1!)
            _write_cfg(root, d1, "dev-01", _HUAWEI_BASE)
            p2 = backups_device_file("dev-01", d2, root)
            outside = root / "outside.cfg"
            outside.write_text(_HUAWEI_BASE, encoding="utf-8")
            p2.unlink()
            os.symlink(outside, p2)
            self.assertIsNone(open_backup_file(root, d2, "dev-01"))
            self.assertIsNone(compute_day_config_change_domains(root, d3, "dev-01"))

            # Path traversal device_id refused
            self.assertIsNone(open_backup_file(root, d3, "../dev-01"))
            self.assertIsNone(compute_day_config_change_domains(root, d3, "../dev-01"))


class TestConfigIndexAndCorrelations(unittest.TestCase):
    def _build_scenario_root(self, root: Path, end: date) -> dict[str, date]:
        """Build 12-day multi-vendor root covering onset lags, pre-existing, gaps, and secrets."""
        # Use realistic non-placeholder site/hostnames so scan_for_leaks() does not
        # collide with the fictional demo config's hardcoded "SITE-A" string.
        devs = [
            {
                **row,
                "site": "CAMPUS-NORTH",
                "hostname": f"NORTH-SW-{idx:02d}",
            }
            for idx, row in enumerate(_inventory(), start=1)
        ]
        _write_json(root / "docs" / "device-inventory.json", devs)
        # Day 0 = end - 11 ... Day 11 = end
        days = {f"d{i}": end - timedelta(days=11 - i) for i in range(12)}

        # Base configs written on d0 for dev-01 (Huawei), dev-02 (H3C), dev-03 (DPtech)
        _write_cfg(root, days["d0"], "dev-01", _HUAWEI_BASE)
        _write_cfg(root, days["d0"], "dev-02", _H3C_BASE)
        _write_cfg(root, days["d0"], "dev-03", _DPTECH_BASE)

        # dev-01 config timeline:
        # d1: unchanged (cipher rotation + clock noise) -> []
        # d2: sensitive AAA + SNMP + ACL change -> ["aaa","acl","snmp"]
        # d3: unchanged -> []
        # d4: routing change -> ["routing"]
        # d5..d7: missing d5 cfg (NULL), d6 unchanged vs d4 -> [], d7 interface change -> ["interface"]
        # d8..d11: unchanged
        d1_hw = _HUAWEI_BASE.replace(
            "2026-12-01 02:00:00+08:00", "2026-12-02 02:00:00+08:00"
        ).replace("%^%#syntheticCipherA1%^%#", "%^%#syntheticCipherROTATED%^%#")
        d2_hw = (
            d1_hw.replace(
                " rule 1000 deny ip",
                " rule 10 permit ip source 203.0.113.0 0.0.0.255\n rule 1000 deny ip",
            )
            .replace(
                " local-user ops service-type ssh",
                " local-user ops service-type ssh\n local-user secretusr password simple SuperSecretPwdXYZ99",
            )
            .replace(
                " snmp-agent sys-info version v3",
                " snmp-agent sys-info version v3\n snmp-agent community write simple UltraSecretCommXYZ88",
            )
        )
        d4_hw = d2_hw.replace(
            "ip route-static 0.0.0.0 0.0.0.0 192.0.2.254",
            "ip route-static 0.0.0.0 0.0.0.0 192.0.2.254\nip route-static 198.51.100.0 24 192.0.2.253",
        )
        d7_hw = d4_hw.replace(" description uplink", " description uplink-changed")

        for label, cfg in (
            ("d1", d1_hw),
            ("d2", d2_hw),
            ("d3", d2_hw),
            ("d4", d4_hw),
            ("d6", d4_hw),
            ("d7", d7_hw),
            ("d8", d7_hw),
            ("d9", d7_hw),
            ("d10", d7_hw),
            ("d11", d7_hw),
        ):
            _write_cfg(root, days[label], "dev-01", cfg)

        # Risks for dev-01:
        # - env_fan_fault: active on d0..d11 (pre-existing BEFORE d2/d4/d7 -> MUST NOT correlate!)
        # - alarm_port_down (GE1/0/1): absent on d1 (confirmed), active on d2 (lag=0 vs d2)
        # - alarm_cpu_high: absent on d2 (confirmed), active on d3 (lag=1 vs d2)
        # - alarm_memory_high: absent on d4 (confirmed), active on d5 (lag=3 vs d2, lag=1 vs d4; active row is confirmed!)
        # - env_power_fault: active on d6 after d5 standard fail (prev_day d5 not_collected -> EXCLUDED!)
        # - alarm_other: active on d8 (lag=1 vs d7; lag=4 vs d4 -> NOT correlated to d4!)
        # - ntp_unsync: active on d11 (lag=4 vs d7 -> outside window; also d10 ntp unread!)
        for i in range(12):
            day = days[f"d{i}"]
            dev1_bst, dev1_sst = ("ok", "fail") if i == 5 else ("ok", "ok")
            for dev in devs:
                bst, sst = (dev1_bst, dev1_sst) if dev["id"] == "dev-01" else ("ok", "ok")
                _write_device_day(root, day, dev, basic_status=bst, standard_status=sst)

            risks: list[dict[str, Any]] = [
                {"device_id": "dev-01", "code": "env_fan_fault", "severity": "P1", "deduction": 15}
            ]
            warns: list[dict[str, Any]] = []
            if i == 2:
                risks.append(
                    {
                        "device_id": "dev-01",
                        "code": "alarm_port_down",
                        "severity": "P1",
                        "ports": ["GE1/0/1"],
                        "deduction": 10,
                    }
                )
            if i == 3:
                risks.append(
                    {"device_id": "dev-01", "code": "alarm_cpu_high", "severity": "P2", "deduction": 5}
                )
            if i == 5:
                risks.append(
                    {"device_id": "dev-01", "code": "alarm_memory_high", "severity": "P2", "deduction": 5}
                )
            if i == 6:
                risks.append(
                    {"device_id": "dev-01", "code": "env_power_fault", "severity": "P1", "deduction": 15}
                )
            if i == 8:
                risks.append(
                    {"device_id": "dev-01", "code": "alarm_other", "severity": "P3", "deduction": 2}
                )
            if i == 11:
                risks.append(
                    {"device_id": "dev-01", "code": "ntp_unsync", "severity": "P3", "deduction": 2}
                )
            if i == 5:
                # standard failed -> unconfirmed for dev-01
                pass
            if i == 10:
                warns.append({"device_id": "dev-01", "section": "ntp", "message": "时钟未解析"})

            bstatus = {"dev-01": "changed" if i in (2, 4, 7) else ("missing_today" if i == 5 else "unchanged")}
            _write_day_analysis(
                root,
                day,
                devs,
                statuses={"dev-01": (dev1_bst, dev1_sst)},
                risks=risks,
                parse_warnings=warns,
                backup_status=bstatus,
            )
        return days

    def test_incremental_vs_all_days_idempotence_and_secret_zero_leak(self) -> None:
        end = date(2026, 12, 30)
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            root_all = Path(t1)
            root_inc = Path(t2)
            days_all = self._build_scenario_root(root_all, end)
            self._build_scenario_root(root_inc, end)

            rebuild_index(root_all, all_days=True)
            for i in range(12):
                rebuild_index(root_inc, day=days_all[f"d{i}"])

            db_all = cockpit_index_file(root_all)
            db_inc = cockpit_index_file(root_inc)

            self.assertEqual(
                _dump_table(db_all, "device_metrics", "day, device_id"),
                _dump_table(db_inc, "device_metrics", "day, device_id"),
            )
            self.assertEqual(
                _dump_table(db_all, "risk_facts", "day, device_id, code, port"),
                _dump_table(db_inc, "risk_facts", "day, device_id, code, port"),
            )

            # Verify stored domain labels on dev-01
            conn = sqlite3.connect(str(db_all))
            try:
                ver = conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()[0]
                self.assertEqual(ver, SCHEMA_VERSION)
                rows = dict(
                    conn.execute(
                        "SELECT day, config_change_domains FROM device_metrics WHERE device_id='dev-01'"
                    ).fetchall()
                )
            finally:
                conn.close()

            self.assertIsNone(rows[days_all["d0"].isoformat()])  # first backup -> NULL
            self.assertEqual(rows[days_all["d1"].isoformat()], "[]")  # rotated cipher/clock -> []
            self.assertEqual(rows[days_all["d2"].isoformat()], '["aaa","acl","snmp"]')
            self.assertEqual(rows[days_all["d3"].isoformat()], "[]")
            self.assertEqual(rows[days_all["d4"].isoformat()], '["routing"]')
            self.assertIsNone(rows[days_all["d5"].isoformat()])  # missing backup -> NULL
            self.assertEqual(rows[days_all["d6"].isoformat()], "[]")
            self.assertEqual(rows[days_all["d7"].isoformat()], '["interface"]')

            # Secrets / config text zero persistence inside SQLite file bytes
            db_bytes = db_all.read_bytes()
            for forbidden in (
                b"SuperSecretPwdXYZ99",
                b"UltraSecretCommXYZ88",
                b"syntheticCipherA1",
                b"syntheticCipherROTATED",
                b"local-user secretusr",
                b"snmp-agent community",
                b"rule 10 permit ip source",
            ):
                self.assertNotIn(forbidden, db_bytes)

            # Repeated rebuild idempotence
            before = _dump_table(db_inc, "device_metrics", "day, device_id")
            rebuild_index(root_inc, day=days_all["d2"])
            self.assertEqual(before, _dump_table(db_inc, "device_metrics", "day, device_id"))
            rebuild_index(root_all, all_days=True)
            self.assertEqual(before, _dump_table(db_all, "device_metrics", "day, device_id"))

    def test_correlations_sqlite_hybrid_disk_parity_and_boundaries(self) -> None:
        end = date(2026, 12, 30)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            days = self._build_scenario_root(root, end)
            analysis_hashes = {
                p: _sha256(p) for p in sorted((root / "reports").glob("*/analysis.json"))
            }

            # 1) Disk fallback (no SQLite)
            resp_disk = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=12", today=end
            )
            self.assertEqual(resp_disk.status, 200)
            body_disk = json.loads(resp_disk.body)
            self.assertEqual(body_disk["insights"]["source"]["engine"], "disk_fallback")

            # 2) Hybrid SQLite v4 (d11 left unindexed)
            rebuild_index(root, all_days=True)
            db_path = cockpit_index_file(root)
            conn = sqlite3.connect(str(db_path))
            try:
                for tbl in ("day_index", "device_index", "device_metrics", "risk_facts", "port_transitions"):
                    conn.execute(f"DELETE FROM {tbl} WHERE day = ?", (days["d11"].isoformat(),))
                conn.commit()
            finally:
                conn.close()
            resp_hyb = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=12", today=end
            )
            self.assertEqual(resp_hyb.status, 200)
            body_hyb = json.loads(resp_hyb.body)
            self.assertEqual(body_hyb["insights"]["source"]["engine"], "sqlite_v4_with_disk_fallback")

            # 3) Full SQLite v4
            rebuild_index(root, day=days["d11"])
            db_hash = _sha256(db_path)
            resp_sql = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=12", today=end
            )
            self.assertEqual(resp_sql.status, 200)
            body_sql = json.loads(resp_sql.body)
            self.assertEqual(body_sql["insights"]["source"]["engine"], "sqlite_v4")

            # Read-only guarantee
            self.assertEqual(_sha256(db_path), db_hash)
            for p, h in analysis_hashes.items():
                self.assertEqual(_sha256(p), h)

            # Backward-compatible keys remain intact
            self.assertEqual(body_sql["device_id"], "dev-01")
            self.assertEqual(body_sql["end"], end.isoformat())
            self.assertEqual(body_sql["points"], body_disk["points"])
            self.assertIn("health_trends", body_sql["insights"])
            self.assertIn("risk_recurrence", body_sql["insights"])
            self.assertIn("ports", body_sql["insights"])

            # API zero secret/config leak check
            api_text = resp_sql.body.decode("utf-8")
            for forbidden in (
                "SuperSecretPwdXYZ99",
                "UltraSecretCommXYZ88",
                "syntheticCipher",
                "local-user secretusr",
                str(root),
            ):
                self.assertNotIn(forbidden, api_text)

            # Strip provenance source and compare SQLite == Hybrid == Disk Fallback
            def _strip(payload: dict[str, Any]) -> dict[str, Any]:
                out = dict(payload["insights"]["config_correlations"])
                out.pop("source", None)
                out["items"] = [
                    {k: v for k, v in item.items() if k != "source"}
                    for item in out["items"]
                ]
                return out

            cc_sql = _strip(body_sql)
            cc_hyb = _strip(body_hyb)
            cc_disk = _strip(body_disk)
            self.assertEqual(cc_sql, cc_disk)
            self.assertEqual(cc_sql, cc_hyb)

            # Verify exact expected correlations:
            # - (d2, alarm_port_down, ge1/0/1, lag=0)
            # - (d2, alarm_cpu_high, "", lag=1)
            # - (d2, alarm_memory_high, "", lag=3)  [d4 confirmed absent, d5 explicitly active]
            # - (d4, alarm_memory_high, "", lag=1)  [d4 confirmed absent, d5 explicitly active]
            # - (d7, alarm_other, "", lag=1)        [d7 confirmed absent, d8 explicitly active]
            # Excluded:
            # - env_fan_fault (pre-existing since d0)
            # - env_power_fault (d6 after d5 standard fail -> unconfirmed d5)
            # - alarm_other vs d4 (lag=4)
            # - ntp_unsync (d11 after d10 ntp warning -> unconfirmed d10, AND lag=4 vs d7)
            self.assertEqual(cc_sql["status"], "evaluated")
            self.assertEqual(cc_sql["relation_type"], RELATION_TEMPORAL_OVERLAP)
            self.assertEqual(cc_sql["insight_type"], RELATION_TEMPORAL_OVERLAP)
            self.assertEqual(cc_sql["signal_strength"], SIGNAL_ATTENTION)
            self.assertIn("时间关联不代表因果关系", cc_sql["disclaimer"])
            self.assertEqual(cc_sql["disclaimer"], CONFIG_CORRELATION_DISCLAIMER)
            self.assertEqual(cc_sql["change_days"], 3)

            pairs = [
                (item["change_date"], item["domains"], item["risk_code"], item["port"], item["onset_date"], item["lag_days"])
                for item in cc_sql["items"]
            ]
            self.assertEqual(
                pairs,
                [
                    (days["d2"].isoformat(), ["aaa", "acl", "snmp"], "alarm_port_down", "ge1/0/1", days["d2"].isoformat(), 0),
                    (days["d2"].isoformat(), ["aaa", "acl", "snmp"], "alarm_cpu_high", "", days["d3"].isoformat(), 1),
                    (days["d2"].isoformat(), ["aaa", "acl", "snmp"], "alarm_memory_high", "", days["d5"].isoformat(), 3),
                    (days["d4"].isoformat(), ["routing"], "alarm_memory_high", "", days["d5"].isoformat(), 1),
                    (days["d7"].isoformat(), ["interface"], "alarm_other", "", days["d8"].isoformat(), 1),
                ],
            )
            for item in cc_sql["items"]:
                self.assertEqual(item["relation_type"], RELATION_TEMPORAL_OVERLAP)
                self.assertIn("时间关联不代表因果关系", item["disclaimer"])
                self.assertEqual(item["signal_strength"], SIGNAL_ATTENTION)

    def test_exact_lag_3_boundary_resolved_recurrence_and_prior_day_window_edge(self) -> None:
        end = date(2026, 12, 30)
        start_30 = end - timedelta(days=29)
        devs = [_inventory()[0]]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "docs" / "device-inventory.json", devs)

            # Seed base config two days before start_30; risk active on start_30 - 2,
            # resolved on start_30 - 1, then config changes on start_30 (exact window edge!)
            # and risk recurs on start_30 + 3 (exact lag=3 boundary).
            d_m2 = start_30 - timedelta(days=2)
            d_m1 = start_30 - timedelta(days=1)
            d_0 = start_30
            d_1 = start_30 + timedelta(days=1)
            d_2 = start_30 + timedelta(days=2)
            d_3 = start_30 + timedelta(days=3)
            d_4 = start_30 + timedelta(days=4)

            _write_cfg(root, d_m2, "dev-01", _HUAWEI_BASE)
            _write_cfg(root, d_m1, "dev-01", _HUAWEI_BASE)
            _write_cfg(
                root,
                d_0,
                "dev-01",
                _HUAWEI_BASE.replace(" stp mode rstp", " stp mode mstp"),
            )
            for d in (d_1, d_2, d_3, d_4):
                _write_cfg(root, d, "dev-01", _HUAWEI_BASE.replace(" stp mode rstp", " stp mode mstp"))

            # Pre-existing unconfirmed risk at start_30 - 1 (logs newly unread on d_m1,
            # so LAN-279 dual-source exemption does NOT apply) must NOT trigger a new onset on d_0.
            for d, r_list, warns in (
                (
                    d_m2,
                    [
                        {"device_id": "dev-01", "code": "alarm_port_down", "severity": "P1", "ports": ["GE1/0/2"]},
                        {"device_id": "dev-01", "code": "env_fan_fault", "severity": "P1"},
                    ],
                    [],
                ),
                (
                    d_m1,
                    [],  # env_fan_fault resolved; alarm_port_down unconfirmed due to newly unread logs!
                    [{"device_id": "dev-01", "section": "logs", "message": "日志未读"}],
                ),
                (
                    d_0,
                    [
                        {"device_id": "dev-01", "code": "alarm_port_down", "severity": "P1", "ports": ["GE1/0/2"]},
                    ],
                    [],
                ),
                (d_1, [], []),
                (d_2, [], []),
                (
                    d_3,
                    [
                        {"device_id": "dev-01", "code": "env_fan_fault", "severity": "P1"},
                    ],
                    [],
                ),
                (
                    d_4,
                    [
                        {"device_id": "dev-01", "code": "alarm_cpu_high", "severity": "P2"},
                    ],
                    [],
                ),
            ):
                _write_device_day(root, d, devs[0])
                _write_day_analysis(root, d, devs, risks=r_list, parse_warnings=warns)

            # Compare disk fallback vs SQLite v4
            resp_disk = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=30", today=end
            )
            rebuild_index(root, all_days=True)
            resp_sql = dispatch(
                root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=30", today=end
            )
            self.assertEqual(resp_disk.status, 200)
            self.assertEqual(resp_sql.status, 200)
            body_disk = json.loads(resp_disk.body)
            body_sql = json.loads(resp_sql.body)

            cc_disk = dict(body_disk["insights"]["config_correlations"])
            cc_sql = dict(body_sql["insights"]["config_correlations"])
            cc_disk.pop("source", None)
            cc_sql.pop("source", None)
            cc_disk["items"] = [{k: v for k, v in x.items() if k != "source"} for x in cc_disk["items"]]
            cc_sql["items"] = [{k: v for k, v in x.items() if k != "source"} for x in cc_sql["items"]]
            self.assertEqual(cc_sql, cc_disk)

            # ONLY env_fan_fault on d_3 (lag=3, resolved on d_m1, absent on d_2) matches!
            # alarm_port_down on d_0 was preceded by unconfirmed d_m1 (newly unread logs) -> EXCLUDED!
            # alarm_cpu_high on d_4 is lag=4 -> EXCLUDED!
            self.assertEqual(len(cc_sql["items"]), 1)
            item = cc_sql["items"][0]
            self.assertEqual(item["change_date"], d_0.isoformat())
            self.assertEqual(item["domains"], ["stp"])
            self.assertEqual(item["risk_code"], "env_fan_fault")
            self.assertEqual(item["onset_date"], d_3.isoformat())
            self.assertEqual(item["prior_absent_date"], d_2.isoformat())
            self.assertEqual(item["lag_days"], 3)

    def test_insufficient_history_and_no_config_change_and_no_overlap(self) -> None:
        end = date(2026, 12, 30)
        # 1) All config_change_domains NULL -> insufficient_history
        res_null = analyze_config_risk_correlations(
            "dev-01",
            end_day=end,
            metric_rows=[{"day": end.isoformat(), "config_change_domains": None}],
            facts_rows=[],
            day_evaluations={},
        )
        self.assertEqual(res_null["status"], "insufficient_history")
        self.assertEqual(res_null["reason"], "no_comparable_config_backups")
        self.assertEqual(res_null["signal_strength"], SIGNAL_INFO)
        self.assertIn("时间关联不代表因果关系", res_null["disclaimer"])

        # 2) Comparable unchanged backup, no changes -> evaluated / no_config_change
        res_unch = analyze_config_risk_correlations(
            "dev-01",
            end_day=end,
            metric_rows=[{"day": end.isoformat(), "config_change_domains": "[]"}],
            facts_rows=[],
            day_evaluations={},
        )
        self.assertEqual(res_unch["status"], "evaluated")
        self.assertEqual(res_unch["insight_type"], "no_config_change")
        self.assertEqual(res_unch["comparable_backup_days"], 1)
        self.assertEqual(res_unch["signal_strength"], SIGNAL_INFO)

        # 3) Change occurred on end_day with zero confirmed evaluation pairs -> insufficient_history
        res_no_eval = analyze_config_risk_correlations(
            "dev-01",
            end_day=end,
            metric_rows=[{"day": end.isoformat(), "config_change_domains": '["acl"]'}],
            facts_rows=[],
            day_evaluations={},
        )
        self.assertEqual(res_no_eval["status"], "insufficient_history")
        self.assertEqual(res_no_eval["reason"], "no_evaluable_observation_window")
        self.assertEqual(res_no_eval["unconfirmed_change_days"], 1)
        self.assertEqual(res_no_eval["change_events"][0]["evaluation_status"], "insufficient_history")

    def test_demo_sanitizer_zero_leaks_with_config_domains_and_correlations(self) -> None:
        end = date(2026, 12, 30)
        d0 = end - timedelta(days=2)
        d1 = end - timedelta(days=1)
        d2 = end
        # Use realistic non-placeholder site/hostnames so scan_for_leaks() does not
        # collide with the fictional demo config's hardcoded "SITE-A" string.
        devs = [
            {
                **row,
                "site": "CAMPUS-NORTH",
                "hostname": f"NORTH-SW-{idx:02d}",
            }
            for idx, row in enumerate(_inventory(), start=1)
        ]
        with tempfile.TemporaryDirectory() as src_tmp, tempfile.TemporaryDirectory() as out_tmp:
            src = Path(src_tmp)
            out = Path(out_tmp)
            _write_json(src / "config" / "device-inventory.json", devs)
            for idx, d in enumerate((d0, d1, d2)):
                for dev in devs:
                    _write_device_day(src, d, dev)
                risks = (
                    [{"device_id": "dev-01", "code": "alarm_cpu_high", "severity": "P2", "deduction": 5}]
                    if idx == 2
                    else []
                )
                bstat = {"dev-01": "changed" if idx == 1 else ("present" if idx == 0 else "unchanged")}
                _write_day_analysis(src, d, devs, risks=risks, backup_status=bstat)

            report = build_demo_dataset(
                src, out, days=3, salt=b"\x01" * 16, rebuild_index=True
            )
            self.assertEqual(report.leaks, [])

            db_path = cockpit_index_file(out)
            conn = sqlite3.connect(str(db_path))
            try:
                rows = dict(
                    conn.execute(
                        "SELECT day, config_change_domains FROM device_metrics WHERE device_id='dev-01'"
                    ).fetchall()
                )
            finally:
                conn.close()
            # Fictional demo configs changed on d1 -> domain tags populated (non-empty JSON array)
            self.assertIsNone(rows[d0.isoformat()])
            d1_domains = parse_change_domains(rows[d1.isoformat()])
            self.assertIsNotNone(d1_domains)
            assert d1_domains is not None
            self.assertTrue(len(d1_domains) > 0)
            self.assertEqual(rows[d2.isoformat()], "[]")

            # API returns temporal_overlap on demo root cleanly (d1 -> d2 window incomplete)
            resp = dispatch(
                out, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days=3", today=end
            )
            self.assertEqual(resp.status, 200)
            body = json.loads(resp.body)
            cc = body["insights"]["config_correlations"]
            self.assertEqual(cc["status"], "evaluated")
            self.assertEqual(cc["insight_type"], RELATION_TEMPORAL_OVERLAP)
            self.assertEqual(len(cc["items"]), 1)
            self.assertEqual(cc["items"][0]["risk_code"], "alarm_cpu_high")
            self.assertEqual(cc["items"][0]["lag_days"], 1)
            self.assertFalse(cc["items"][0]["window_complete"])
            self.assertFalse(cc["change_events"][0]["window_complete"])

    def _query_all_three_paths(
        self,
        root: Path,
        end: date,
        *,
        days: int = 10,
        hybrid_unindexed_day: date | None = None,
    ) -> dict[str, Any]:
        """Query trend API via disk fallback, hybrid SQLite v4, and full SQLite v4."""
        def _strip(payload: dict[str, Any]) -> dict[str, Any]:
            out = dict(payload["insights"]["config_correlations"])
            out.pop("source", None)
            out["items"] = [
                {k: v for k, v in item.items() if k != "source"}
                for item in out["items"]
            ]
            return out

        resp_disk = dispatch(
            root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days={days}", today=end
        )
        self.assertEqual(resp_disk.status, 200)
        body_disk = json.loads(resp_disk.body)
        self.assertEqual(body_disk["insights"]["source"]["engine"], "disk_fallback")

        rebuild_index(root, all_days=True)
        resp_sql = dispatch(
            root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days={days}", today=end
        )
        self.assertEqual(resp_sql.status, 200)
        body_sql = json.loads(resp_sql.body)
        self.assertEqual(body_sql["insights"]["source"]["engine"], "sqlite_v4")

        cc_disk = _strip(body_disk)
        cc_sql = _strip(body_sql)
        self.assertEqual(cc_sql, cc_disk)

        unidx = hybrid_unindexed_day or end
        db_path = cockpit_index_file(root)
        conn = sqlite3.connect(str(db_path))
        try:
            for tbl in ("day_index", "device_index", "device_metrics", "risk_facts", "port_transitions"):
                conn.execute(f"DELETE FROM {tbl} WHERE day = ?", (unidx.isoformat(),))
            conn.commit()
        finally:
            conn.close()
        resp_hyb = dispatch(
            root, "GET", f"/api/device/dev-01/trend?date={end.isoformat()}&days={days}", today=end
        )
        self.assertEqual(resp_hyb.status, 200)
        body_hyb = json.loads(resp_hyb.body)
        self.assertEqual(body_hyb["insights"]["source"]["engine"], "sqlite_v4_with_disk_fallback")
        self.assertEqual(cc_sql, _strip(body_hyb))
        return cc_sql

    def _seed_change_window_root(
        self,
        root: Path,
        *,
        t_day: date,
        end_day: date,
        collected_offsets: set[int],
        warnings_by_offset: dict[int, list[dict[str, Any]]] | None = None,
        risks_by_offset: dict[int, list[dict[str, Any]]] | None = None,
        extra_change_offsets: set[int] | None = None,
    ) -> None:
        devs = [_inventory()[0]]
        _write_json(root / "docs" / "device-inventory.json", devs)
        warns_map = warnings_by_offset or {}
        risks_map = risks_by_offset or {}
        extra_changes = extra_change_offsets or set()

        base_cfg = _HUAWEI_BASE
        chg_cfg = _HUAWEI_BASE.replace(" stp mode rstp", " stp mode mstp")
        chg_cfg_2 = chg_cfg.replace(" description uplink", " description uplink-2")
        first_offset = -1
        last_offset = (end_day - t_day).days
        curr_cfg = base_cfg
        for off in range(first_offset, last_offset + 1):
            d = t_day + timedelta(days=off)
            if off == 0:
                curr_cfg = chg_cfg
            elif off in extra_changes:
                curr_cfg = chg_cfg_2
            _write_cfg(root, d, "dev-01", curr_cfg)

            if off in collected_offsets:
                _write_device_day(root, d, devs[0])
                _write_day_analysis(
                    root,
                    d,
                    devs,
                    risks=risks_map.get(off, []),
                    parse_warnings=warns_map.get(off, []),
                    backup_status={"dev-01": "changed" if (off == 0 or off in extra_changes) else "unchanged"},
                )

    def test_window_completeness_review_regressions_all_paths(self) -> None:
        # 1) T-1, T collected, T+1..T+3 all missing -> insufficient_history (never no_temporal_overlap)
        t_day = date(2026, 12, 20)
        end_full = t_day + timedelta(days=4)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root, t_day=t_day, end_day=end_full, collected_offsets={-1, 0, 4}
            )
            cc = self._query_all_three_paths(root, end_full, hybrid_unindexed_day=end_full)
            self.assertEqual(cc["status"], "insufficient_history")
            self.assertEqual(cc["insight_type"], "insufficient_history")
            self.assertEqual(cc["reason"], "incomplete_observation_window")
            self.assertEqual(cc["signal_strength"], SIGNAL_INFO)
            self.assertEqual(cc["items"], [])
            ev = cc["change_events"][0]
            self.assertTrue(ev["window_complete"])
            self.assertTrue(ev["prior_day_confirmed"])
            self.assertEqual(ev["unconfirmed_days_in_window"], 3)
            self.assertEqual(ev["evaluation_status"], "insufficient_history")

        # 2) Partial window (T-1, T, T+2 ok; T+1, T+3 missing), no match -> insufficient_history
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root, t_day=t_day, end_day=end_full, collected_offsets={-1, 0, 2, 4}
            )
            cc = self._query_all_three_paths(root, end_full, hybrid_unindexed_day=t_day + timedelta(days=2))
            self.assertEqual(cc["status"], "insufficient_history")
            self.assertEqual(cc["insight_type"], "insufficient_history")
            self.assertEqual(cc["reason"], "incomplete_observation_window")
            self.assertEqual(cc["items"], [])
            self.assertEqual(cc["change_events"][0]["unconfirmed_days_in_window"], 2)

        # 3) Current end day < T+3 (window still open), no match -> insufficient_history + window_complete=False
        end_open = t_day + timedelta(days=1)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root, t_day=t_day, end_day=end_open, collected_offsets={-1, 0, 1}
            )
            cc = self._query_all_three_paths(root, end_open, hybrid_unindexed_day=end_open)
            self.assertEqual(cc["status"], "insufficient_history")
            self.assertEqual(cc["insight_type"], "insufficient_history")
            self.assertEqual(cc["reason"], "observation_window_incomplete")
            self.assertEqual(cc["items"], [])
            ev = cc["change_events"][0]
            self.assertFalse(ev["window_complete"])
            self.assertEqual(ev["observation_end"], end_open.isoformat())
            self.assertEqual(ev["evaluation_status"], "insufficient_history")
            self.assertEqual(ev["reason"], "observation_window_incomplete")

        # 4) T-1..T+3 all fully evaluated with no new risk -> evaluated / no_temporal_overlap
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root, t_day=t_day, end_day=end_full, collected_offsets={-1, 0, 1, 2, 3, 4}
            )
            cc = self._query_all_three_paths(root, end_full, hybrid_unindexed_day=t_day + timedelta(days=3))
            self.assertEqual(cc["status"], "evaluated")
            self.assertEqual(cc["insight_type"], "no_temporal_overlap")
            self.assertIsNone(cc["reason"])
            self.assertEqual(cc["signal_strength"], SIGNAL_INFO)
            self.assertEqual(cc["items"], [])
            ev = cc["change_events"][0]
            self.assertTrue(ev["window_complete"])
            self.assertTrue(ev["prior_day_confirmed"])
            self.assertEqual(ev["unconfirmed_days_in_window"], 0)
            self.assertEqual(ev["evaluation_status"], "evaluated")

        # 5) Confirmed new risk on T+1 while T+2/T+3 not yet present -> keep temporal_overlap with window_complete=False
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root,
                t_day=t_day,
                end_day=end_open,
                collected_offsets={-1, 0, 1},
                risks_by_offset={
                    1: [{"device_id": "dev-01", "code": "alarm_cpu_high", "severity": "P2", "deduction": 5}]
                },
            )
            cc = self._query_all_three_paths(root, end_open, hybrid_unindexed_day=end_open)
            self.assertEqual(cc["status"], "evaluated")
            self.assertEqual(cc["insight_type"], RELATION_TEMPORAL_OVERLAP)
            self.assertEqual(cc["signal_strength"], SIGNAL_ATTENTION)
            self.assertEqual(len(cc["items"]), 1)
            item = cc["items"][0]
            self.assertEqual(item["risk_code"], "alarm_cpu_high")
            self.assertEqual(item["lag_days"], 1)
            self.assertFalse(item["window_complete"])
            self.assertEqual(item["observation_end"], end_open.isoformat())
            self.assertFalse(cc["change_events"][0]["window_complete"])

        # 6) Section-level unevaluated warning inside T..T+3 with no match -> insufficient_history
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root,
                t_day=t_day,
                end_day=end_full,
                collected_offsets={-1, 0, 1, 2, 3, 4},
                warnings_by_offset={
                    2: [{"device_id": "dev-01", "section": "alarms", "message": "告警未解析"}]
                },
            )
            cc = self._query_all_three_paths(root, end_full, hybrid_unindexed_day=t_day + timedelta(days=2))
            self.assertEqual(cc["status"], "insufficient_history")
            self.assertEqual(cc["insight_type"], "insufficient_history")
            self.assertEqual(cc["reason"], "incomplete_observation_window")
            self.assertEqual(cc["items"], [])
            self.assertEqual(cc["change_events"][0]["unconfirmed_days_in_window"], 1)

        # Bonus) Mixed change days: one complete no-match + one still-open no-match -> top-level stays insufficient_history
        end_mixed = t_day + timedelta(days=5)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_change_window_root(
                root,
                t_day=t_day,
                end_day=end_mixed,
                collected_offsets={-1, 0, 1, 2, 3, 4, 5},
                extra_change_offsets={4},
            )
            cc = self._query_all_three_paths(root, end_mixed, hybrid_unindexed_day=end_mixed)
            self.assertEqual(cc["status"], "insufficient_history")
            self.assertEqual(cc["insight_type"], "insufficient_history")
            self.assertEqual(cc["reason"], "observation_window_incomplete")
            self.assertEqual(cc["evaluated_change_days"], 1)
            self.assertEqual(cc["unconfirmed_change_days"], 1)


class TestRollingBackupCacheAndFastPaths(unittest.TestCase):
    def test_classify_fast_paths_skip_normalization_and_sequence_matcher(self) -> None:
        from unittest import mock

        base_lines = [
            "! Last configuration change at 2026-12-01 08:10:11 CST",
            "header login information # welcome #",
            "snmp-agent community read cipher %^%#OldCipherAAAA%^%#",
        ] + [f"interface GigabitEthernet1/0/{i}\n description port-{i}\n#" for i in range(668)]
        cfg = "\n".join(base_lines) + "\n"
        self.assertGreaterEqual(len(cfg.splitlines()), 2007)
        rotated = (
            cfg.replace("2026-12-01 08:10:11", "2026-12-14 23:59:59")
            .replace("OldCipherAAAA", "NewCipherBBBB")
            .replace("header login information # welcome #", "header login information # hi #")
        )

        with (
            mock.patch(
                "aion.analysis.config_diff.normalized_lines",
                side_effect=AssertionError("raw equality should skip normalization"),
            ),
            mock.patch(
                "aion.analysis.config_diff.difflib.SequenceMatcher",
                side_effect=AssertionError("raw equality should skip SequenceMatcher"),
            ),
        ):
            self.assertEqual(classify_config_change_domains(cfg, cfg), [])

        with mock.patch(
            "aion.analysis.config_diff.difflib.SequenceMatcher",
            side_effect=AssertionError("normalized equality should skip SequenceMatcher"),
        ):
            self.assertEqual(classify_config_change_domains(cfg, rotated), [])

    def test_all_days_matches_single_day_and_bounds_disk_probes(self) -> None:
        from unittest import mock

        from aion.analysis import backup_continuity as bc

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            devs = [
                {"id": "dev-01", "hostname": "SW-01", "vendor": "Huawei", "management_ip": "192.0.2.1"},
                {"id": "dev-02", "hostname": "SW-02", "vendor": "H3C", "management_ip": "192.0.2.2"},
                {"id": "dev-03", "hostname": "SW-03", "vendor": "DPtech", "management_ip": "192.0.2.3"},
                {"id": "dev-unbacked", "hostname": "SW-04", "vendor": "Huawei", "management_ip": "192.0.2.4"},
            ]
            _write_json(root / "docs" / "device-inventory.json", devs)

            # Indexed days: d0, d1, d3, d4, d6, d7
            # Backup-only intervening days (not in data/ or reports/): d2 (valid for dev-01), d5 (symlink for dev-01, valid for dev-02)
            base = date(2026, 12, 1)
            d = [base + timedelta(days=i) for i in range(8)]
            indexed_days = [d[0], d[1], d[3], d[4], d[6], d[7]]

            for day in indexed_days:
                _write_json(
                    root / "data" / day.isoformat() / "summary_basic.json",
                    {"devices": [{"device_id": row["id"], "status": "ok"} for row in devs]},
                )

            cfg_v1 = _HUAWEI_BASE
            cfg_v1_rot = _HUAWEI_BASE.replace("2026-12-01 08:10:11", "2026-12-02 09:00:00")
            cfg_v2 = _HUAWEI_BASE + "\nip route-static 198.51.100.0 255.255.255.0 192.0.2.253\n"
            cfg_v3 = cfg_v2 + "\nvlan 99\n"

            # dev-01:
            # d0: v1 -> NULL (first)
            # d1: v1 (raw identical) -> []
            # d2 (backup-only): v2
            # d3: v2 (identical to intervening d2) -> []
            # d4: missing -> NULL
            # d5 (backup-only): symlink -> invalid
            # d6: v3 (prior is invalid symlink at d5 -> fail closed NULL)
            # d7: v3 (identical to valid d6) -> []
            _write_cfg(root, d[0], "dev-01", cfg_v1)
            _write_cfg(root, d[1], "dev-01", cfg_v1)
            _write_cfg(root, d[2], "dev-01", cfg_v2)
            _write_cfg(root, d[3], "dev-01", cfg_v2)
            outside = root / "outside.cfg"
            outside.write_text(cfg_v2, encoding="utf-8")
            p5 = backups_device_file("dev-01", d[5], root)
            p5.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(outside, p5)
            _write_cfg(root, d[6], "dev-01", cfg_v3)
            _write_cfg(root, d[7], "dev-01", cfg_v3)

            # dev-02:
            # d0: base -> NULL
            # d1: rotated timestamp -> []
            # d3: missing -> NULL
            # d4: binary NUL -> NULL
            # d5 (backup-only): valid base
            # d6: changed vlan -> ["vlan"] (intervening d5 is valid and newer than invalid d4!)
            # d7: same -> []
            _write_cfg(root, d[0], "dev-02", _H3C_BASE)
            _write_cfg(root, d[1], "dev-02", _H3C_BASE.replace("2026-12-01", "2026-12-02"))
            p4_d2 = backups_device_file("dev-02", d[4], root)
            p4_d2.parent.mkdir(parents=True, exist_ok=True)
            p4_d2.write_bytes(b"vlan 10\x00\xff")
            _write_cfg(root, d[5], "dev-02", _H3C_BASE)
            h3c_changed = _H3C_BASE + "\nvlan 40\n"
            _write_cfg(root, d[6], "dev-02", h3c_changed)
            _write_cfg(root, d[7], "dev-02", h3c_changed)

            # dev-03:
            # d0: base -> NULL
            # d1: binary NUL -> NULL
            # d3: valid base (prior d1 is binary -> fail closed NULL)
            # d4: missing -> NULL
            # d6: changed routing -> ["routing"] (skips missing d4 to valid d3)
            _write_cfg(root, d[0], "dev-03", _DPTECH_BASE)
            p1_d3 = backups_device_file("dev-03", d[1], root)
            p1_d3.parent.mkdir(parents=True, exist_ok=True)
            p1_d3.write_bytes(b"ip route 0.0.0.0/0\x00")
            _write_cfg(root, d[3], "dev-03", _DPTECH_BASE)
            _write_cfg(root, d[6], "dev-03", _DPTECH_BASE + "\nip route 203.0.113.0/24 192.0.2.1\n")

            # Count existing backup entries (files + symlinks)
            existing_entries = sum(
                1
                for day_dir in (root / "backups").iterdir()
                if day_dir.is_dir()
                for _entry in day_dir.iterdir()
            )

            probe_calls: list[tuple[date, str]] = []
            real_probe = bc.probe_and_read_safe_backup_bytes

            def _counting_probe(
                r: Path,
                day_arg: date,
                dev_id: str,
                *,
                max_bytes: int | None = None,
            ) -> tuple[str, bytes | None]:
                probe_calls.append((day_arg, dev_id))
                return real_probe(r, day_arg, dev_id, max_bytes=max_bytes)

            all_db = root / "all_days.sqlite"
            with mock.patch.object(bc, "probe_and_read_safe_backup_bytes", side_effect=_counting_probe):
                rebuild_index(root, all_days=True, index_path=all_db)

            # Each existing backup file/entry probed at most once, and unbacked device never probed
            self.assertEqual(len(probe_calls), len(set(probe_calls)))
            self.assertLessEqual(len(probe_calls), existing_entries)
            self.assertFalse(any(dev == "dev-unbacked" for _, dev in probe_calls))

            # Compare against single-day incremental rebuilds
            single_db = root / "single_day.sqlite"
            for day in indexed_days:
                rebuild_index(root, day=day, index_path=single_db)

            def _fetch_domains(db_path: Path) -> list[tuple[str, str, str | None]]:
                conn = sqlite3.connect(str(db_path))
                try:
                    return [
                        (str(r[0]), str(r[1]), r[2])
                        for r in conn.execute(
                            "SELECT day, device_id, config_change_domains "
                            "FROM device_metrics ORDER BY day, device_id"
                        ).fetchall()
                    ]
                finally:
                    conn.close()

            all_rows = _fetch_domains(all_db)
            single_rows = _fetch_domains(single_db)
            self.assertEqual(all_rows, single_rows)

            by_key = {(day_s, dev_id): val for day_s, dev_id, val in all_rows}
            # Spot-check key fail-closed and intervening-day expectations
            self.assertIsNone(by_key[(d[0].isoformat(), "dev-01")])
            self.assertEqual(by_key[(d[1].isoformat(), "dev-01")], "[]")
            self.assertEqual(by_key[(d[3].isoformat(), "dev-01")], "[]")
            self.assertIsNone(by_key[(d[6].isoformat(), "dev-01")])  # d5 symlink fail-closed
            self.assertEqual(by_key[(d[7].isoformat(), "dev-01")], "[]")
            self.assertEqual(by_key[(d[6].isoformat(), "dev-02")], '["vlan"]')
            self.assertIsNone(by_key[(d[3].isoformat(), "dev-03")])  # d1 binary fail-closed
            self.assertEqual(by_key[(d[6].isoformat(), "dev-03")], '["routing"]')

    def test_load_backup_pair_text_descending_and_unsorted_dates(self) -> None:
        from aion.analysis.backup_continuity import load_backup_pair_text

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d1 = date(2026, 12, 1)
            d2 = date(2026, 12, 2)
            d3 = date(2026, 12, 3)
            _write_cfg(root, d1, "dev-01", _HUAWEI_BASE)
            _write_cfg(root, d3, "dev-01", _HUAWEI_BASE + "\nvlan 50\n")

            desc = [d3, d2, d1]
            unsorted = [d1, d3, d2]
            pair_desc = load_backup_pair_text(root, d3, "dev-01", backup_dates=desc)
            pair_unsorted = load_backup_pair_text(root, d3, "dev-01", backup_dates=unsorted)
            self.assertIsNotNone(pair_desc)
            self.assertEqual(pair_desc, pair_unsorted)
            assert pair_desc is not None
            self.assertEqual(pair_desc[0], d1)


if __name__ == "__main__":
    unittest.main()
