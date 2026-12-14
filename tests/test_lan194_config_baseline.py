"""Configuration baseline check (LAN-194): rules file, engine, /api/backups/baseline.

Fixtures under ``tests/fixtures/config_baseline/`` are fictional (RFC 5737 addresses,
fake ciphertext). Each rule is covered both ways: a single mutation of a clean config
makes exactly that rule hit, and the clean config hits nothing.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aion.analysis.config_baseline import (  # noqa: E402
    check_config,
    load_rules,
    parse_rules,
)
from aion.analysis.backup_continuity import SENSITIVE_SNIPPET_PLACEHOLDER  # noqa: E402
from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.baseline import assemble_baseline  # noqa: E402
from aion.config import ConfigError  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "config_baseline"
TODAY = date(2026, 12, 14)
RULES = load_rules(ROOT)
RULE_IDS = [r.id for r in RULES]


def _fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _ids(text: str, vendor: str) -> list[str]:
    return [h.rule_id for h in check_config(text, vendor, RULES)]


def _swap(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


# One mutation of the clean fixture per rule: (old, new); new "" removes the line.
HUAWEI_MUTATIONS: dict[str, tuple[str, str]] = {
    "telnet_enabled": (" undo telnet server enable\n", " telnet server enable\n"),
    "ssh_disabled": (" stelnet server enable\n", ""),
    "vty_not_ssh_only": (" protocol inbound ssh\n", " protocol inbound all\n"),
    "vty_no_acl": (" ssh server acl 2001\n", ""),
    "plain_password": (
        " local-user admin password irreversible-cipher $1a$fake$fakefakefake$\n",
        " local-user admin password simple Fake-Plain-Pass9\n",
    ),
    "idle_timeout_zero": (" idle-timeout 10 0\n", " idle-timeout 0 0\n"),
    "http_enabled": (" undo http server enable\n", " http server enable\n"),
    "ftp_enabled": (" undo ftp server enable\n", " ftp server enable\n"),
    "ntp_missing": (" ntp-service unicast-server 198.51.100.20\n", ""),
    "loghost_missing": (" info-center loghost 198.51.100.10\n", ""),
    "snmp_v1v2c": ("snmp-agent sys-info version v3\n", "snmp-agent sys-info version v2c v3\n"),
}

H3C_MUTATIONS: dict[str, tuple[str, str]] = {
    "telnet_enabled": (" ssh server enable\n", " ssh server enable\n telnet server enable\n"),
    "ssh_disabled": (" ssh server enable\n", ""),
    "vty_not_ssh_only": (" protocol inbound ssh\n", " protocol inbound all\n"),
    "vty_no_acl": (" acl 2001 inbound\n", ""),
    "plain_password": (" password hash $h$6$fakefakefake\n", " password simple Fake-Plain-Pass9\n"),
    "idle_timeout_zero": (" idle-timeout 15 0\n", " idle-timeout 0 0\n"),
    "http_enabled": (" ip https enable\n", " ip https enable\n ip http enable\n"),
    "ftp_enabled": (" ip https enable\n", " ip https enable\n ftp server enable\n"),
    "ntp_missing": (" ntp-service unicast-server 198.51.100.20\n", ""),
    "loghost_missing": (" info-center loghost 198.51.100.10 facility local6\n", ""),
    "snmp_v1v2c": (" snmp-agent sys-info version v3\n", " snmp-agent sys-info version v3\n snmp-agent community read simple fakecomm\n"),
}


class RulesFileTests(unittest.TestCase):
    def test_first_batch_is_the_eleven_rules_the_owner_chose(self) -> None:
        self.assertEqual(
            RULE_IDS,
            [
                "telnet_enabled", "ssh_disabled", "vty_not_ssh_only", "vty_no_acl",
                "plain_password", "idle_timeout_zero", "http_enabled", "ftp_enabled",
                "ntp_missing", "loghost_missing", "snmp_v1v2c",
            ],
        )

    def test_huawei_and_h3c_only_for_now(self) -> None:
        for rule in RULES:
            with self.subTest(rule=rule.id):
                self.assertEqual(set(rule.checks), {"Huawei", "H3C"})

    def test_every_rule_has_a_mutation_for_each_vendor(self) -> None:
        self.assertEqual(set(HUAWEI_MUTATIONS), set(RULE_IDS))
        self.assertEqual(set(H3C_MUTATIONS), set(RULE_IDS))

    def test_bad_rules_are_refused(self) -> None:
        good = {"id": "x_rule", "title": "t", "category": "c", "why": "w", "vendors": {"Huawei": {"present": ["^a"]}}}
        cases: list[Any] = [
            None,
            {"version": 2, "rules": [good]},
            {"version": 1, "rules": [{**good, "extra": 1}]},
            {"version": 1, "rules": [good, good]},
            {"version": 1, "rules": [{**good, "vendors": {"Huawei": {"present": ["("]}}}]},
            {"version": 1, "rules": [{**good, "vendors": {"Huawei": {"sometimes": ["^a"]}}}]},
            {"version": 1, "rules": [{**good, "vendors": {"Huawei": {"present": []}}}]},
            {"version": 1, "rules": [{**good, "vendors": {"Huawei": {"section_present": {"section": "^a", "patterns": ["^b"], "global_ok": ["^c"]}}}}]},
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                with self.assertRaises(ConfigError):
                    parse_rules(raw)
        self.assertEqual(len(parse_rules({"version": 1, "rules": [good]})), 1)


class EngineTests(unittest.TestCase):
    def test_clean_configs_hit_nothing(self) -> None:
        self.assertEqual(_ids(_fixture("huawei_clean.cfg"), "Huawei"), [])
        self.assertEqual(_ids(_fixture("h3c_clean.cfg"), "H3C"), [])

    def test_hit_configs_hit_every_rule(self) -> None:
        self.assertEqual(_ids(_fixture("huawei_hit.cfg"), "Huawei"), RULE_IDS)
        self.assertEqual(_ids(_fixture("h3c_hit.cfg"), "H3C"), RULE_IDS)

    def test_each_rule_hits_alone_on_one_mutation(self) -> None:
        for vendor, name, mutations in (
            ("Huawei", "huawei_clean.cfg", HUAWEI_MUTATIONS),
            ("H3C", "h3c_clean.cfg", H3C_MUTATIONS),
        ):
            clean = _fixture(name)
            for rule_id, (old, new) in mutations.items():
                with self.subTest(vendor=vendor, rule=rule_id):
                    self.assertEqual(_ids(_swap(clean, old, new), vendor), [rule_id])

    def test_undo_lines_never_hit(self) -> None:
        text = _fixture("huawei_clean.cfg")
        self.assertIn("undo telnet server enable", text)
        self.assertNotIn("telnet_enabled", _ids(text, "Huawei"))

    def test_https_is_not_http(self) -> None:
        self.assertNotIn("http_enabled", _ids(_fixture("h3c_clean.cfg"), "H3C"))
        self.assertNotIn("http_enabled", _ids(_fixture("huawei_clean.cfg"), "Huawei"))

    def test_vty_acl_counts_per_section(self) -> None:
        # A second vty range without an ACL is reported even when the first has one.
        text = _swap(_fixture("h3c_clean.cfg"), "#\nreturn", "line vty 64 127\n authentication-mode scheme\n#\nreturn")
        hits = check_config(text, "H3C", RULES)
        self.assertEqual([h.rule_id for h in hits], ["vty_no_acl"])
        self.assertEqual(hits[0].lines, ["line vty 64 127"])

    def test_absent_rule_has_no_lines_and_present_rule_has_line_numbers(self) -> None:
        hits = {h.rule_id: h for h in check_config(_fixture("huawei_hit.cfg"), "Huawei", RULES)}
        self.assertEqual(hits["ntp_missing"].line_nos, [])
        lines = _fixture("huawei_hit.cfg").splitlines()
        no = hits["telnet_enabled"].line_nos[0]
        self.assertEqual(lines[no - 1].strip(), "telnet server enable")

    def test_secret_lines_are_never_shown(self) -> None:
        for vendor, name in (("Huawei", "huawei_hit.cfg"), ("H3C", "h3c_hit.cfg")):
            with self.subTest(vendor=vendor):
                hits = check_config(_fixture(name), vendor, RULES)
                shown = "\n".join(line for h in hits for line in h.lines)
                self.assertNotIn("Fake-Plain-Pass", shown)
                self.assertNotIn("fakecommunity", shown)
                self.assertNotIn("fakefake", shown)
                plain = next(h for h in hits if h.rule_id == "plain_password")
                self.assertEqual(plain.lines, [SENSITIVE_SNIPPET_PLACEHOLDER])

    def test_other_vendors_are_not_checked(self) -> None:
        self.assertEqual(_ids(_fixture("huawei_hit.cfg"), "DPtech"), [])


def _inventory() -> list[dict[str, Any]]:
    return [
        {"id": "dev-a", "hostname": "SITE-A-CORE-01", "vendor": "Huawei", "management_ip": "192.0.2.1"},
        {"id": "dev-b", "hostname": "SITE-B-AGG-02", "vendor": "H3C", "management_ip": "192.0.2.2"},
        {"id": "dev-c", "hostname": "SITE-A-ADX-01", "vendor": "DPtech", "management_ip": "192.0.2.3"},
        {"id": "dev-d", "hostname": "SITE-C-ACC-04", "vendor": "Huawei", "management_ip": "192.0.2.4"},
    ]


class BaselineApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        path = self.root / "docs" / "device-inventory.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(_inventory()), encoding="utf-8")
        self._cfg("2026-12-10", "dev-a", _fixture("huawei_hit.cfg"))
        self._cfg("2026-12-14", "dev-b", _fixture("h3c_clean.cfg"))
        self._cfg("2026-12-14", "dev-c", "sysname SITE-A-ADX-01\n")
        # dev-d: no backup at all

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _cfg(self, day: str, device_id: str, text: str) -> None:
        path = self.root / "backups" / day / f"{device_id}.cfg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _get(self, query: str) -> tuple[int, dict[str, Any]]:
        resp = dispatch(self.root, "GET", f"/api/backups/baseline?{query}", today=TODAY)
        return resp.status, json.loads(resp.body.decode("utf-8"))

    def test_payload_per_device(self) -> None:
        status, body = self._get("date=2026-12-14")
        self.assertEqual(status, 200)
        rows = {d["device_id"]: d for d in body["devices"]}
        a = rows["dev-a"]
        self.assertEqual((a["status"], a["backup_date"]), ("checked", "2026-12-10"))
        self.assertEqual((a["hostname"], a["management_ip"]), ("SITE-A-CORE-01", "192.0.2.1"))
        self.assertEqual([h["rule_id"] for h in a["hits"]], RULE_IDS)
        self.assertEqual(a["hits"][0]["title"], "Telnet 服务开着")
        self.assertEqual((rows["dev-b"]["status"], rows["dev-b"]["hits"]), ("checked", []))
        self.assertEqual(rows["dev-c"]["status"], "not_covered")
        self.assertEqual(rows["dev-d"]["status"], "no_backup")
        self.assertEqual(
            body["summary"], {"checked": 2, "with_hits": 1, "hits": 11, "no_backup": 1, "not_covered": 1}
        )
        self.assertEqual(len(body["rules"]), 11)
        self.assertIsNone(body["error"])

    def test_body_never_leaves_the_server(self) -> None:
        _status, body = self._get("date=2026-12-14")
        text = json.dumps(body, ensure_ascii=False)
        for secret in ("Fake-Plain-Pass", "fakecommunity", "fakefake", "sysname"):
            self.assertNotIn(secret, text)

    def test_selected_day_picks_the_newest_backup_on_or_before_it(self) -> None:
        self._cfg("2026-12-12", "dev-a", _fixture("huawei_clean.cfg"))
        _s, body = self._get("date=2026-12-11")
        a = next(d for d in body["devices"] if d["device_id"] == "dev-a")
        self.assertEqual((a["backup_date"], len(a["hits"])), ("2026-12-10", 11))
        _s, body = self._get("date=2026-12-14")
        a = next(d for d in body["devices"] if d["device_id"] == "dev-a")
        self.assertEqual((a["backup_date"], a["hits"]), ("2026-12-12", []))
        _s, body = self._get("date=2026-12-09")
        a = next(d for d in body["devices"] if d["device_id"] == "dev-a")
        self.assertEqual(a["status"], "no_backup")

    def test_bad_date_is_refused(self) -> None:
        status, body = self._get("date=2026-13-01")
        self.assertEqual(status, 400)

    def test_broken_rules_file_is_reported_not_raised(self) -> None:
        with tempfile.TemporaryDirectory() as prog:
            rules = Path(prog) / "config" / "baseline-rules.yaml"
            rules.parent.mkdir()
            rules.write_text("version: 1\nrules: [oops]\n", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_rules(Path(prog))
        body = assemble_baseline(self.root, TODAY, rules=[])
        self.assertEqual(body["summary"]["not_covered"], 4)


class BoundaryTests(unittest.TestCase):
    def test_risk_report_and_nightly_never_read_baseline_results(self) -> None:
        src = ROOT / "src" / "aion"
        allowed = {src / "analysis" / "config_baseline.py", src / "cockpit" / "baseline.py", src / "cockpit" / "api.py"}
        for path in src.rglob("*.py"):
            # LAN-195: the daytime model side task explains hits; it is not the nightly path.
            if path in allowed or (src / "assist") in path.parents:
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertNotIn("config_baseline", text)
                self.assertNotIn("cockpit.baseline", text)

    def test_engine_has_no_device_or_model_access(self) -> None:
        text = (ROOT / "src" / "aion" / "analysis" / "config_baseline.py").read_text(encoding="utf-8")
        for banned in ("paramiko", "aion.ssh", "aion.assist", "urllib", "socket"):
            self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
