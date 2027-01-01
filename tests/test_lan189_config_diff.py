"""Config diff view (LAN-189): redacted line diff, /api/backups/diff, demo fictional configs.

Temp dirs only; no SSH, no model. Fixtures in tests/fixtures/config_diff/ are hand-written
vendor-syntax snippets, not captured device output.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis.backup_continuity import (  # noqa: E402
    SENSITIVE_SNIPPET_PLACEHOLDER,
    normalize_backup_text,
)
from aion.analysis.config_diff import diff_config_text  # noqa: E402
from aion.cockpit.api import dispatch  # noqa: E402
from aion.demo.configs import FICTIONAL_HEADER, fictional_config, write_fictional_backups  # noqa: E402

_FIX = _ROOT / "tests" / "fixtures" / "config_diff"
TODAY = date(2026, 12, 14)

# Every secret, cipher body and plaintext password in the fixtures.
_SECRETS = {
    "huawei": ("OldCipherAAAA", "NewCipherBBBB", "$1a$Old$Hash$", "$1a$New$Hash$", "Plain0ldSecret", "PlainN3wSecret"),
    "h3c": ("OldH3cCipher", "NewH3cCipher", "OldHash==", "NewHash==", "H3cOldPass", "H3cNewPass"),
    "dptech": ("OldDpCipher", "NewDpCipher", "DpOldPlain", "DpNewPlain"),
}
# (removed, added) lines that must appear, per vendor: one modified, one added, one removed.
_EXPECTED = {
    "huawei": (
        {" description to-SITE-A-ACC-01", "ip route-static 198.51.100.0 255.255.255.0 192.0.2.253"},
        {" description to-SITE-A-ACC-01-uplink", "ip route-static 203.0.113.0 255.255.255.0 192.0.2.252"},
    ),
    "h3c": (
        {" snmp-agent sys-info version v2c v3", "vlan 20", " name PRINTERS"},
        {" snmp-agent sys-info version v3", "vlan 30", " name CAMERAS"},
    ),
    "dptech": (
        {"ip route 198.51.100.0/24 192.0.2.253", "slb virtual-service web ip 192.0.2.80 port 80"},
        {"ip route 203.0.113.0/24 192.0.2.252", "slb virtual-service web ip 192.0.2.80 port 8080"},
    ),
}


def _pair(vendor: str) -> tuple[str, str]:
    return (
        (_FIX / f"{vendor}_prev.cfg").read_text(encoding="utf-8"),
        (_FIX / f"{vendor}_curr.cfg").read_text(encoding="utf-8"),
    )


def _lines(result: dict[str, Any], op: str) -> set[str]:
    return {line["text"] for hunk in result["hunks"] for line in hunk["lines"] if line["op"] == op}


class ConfigDiffTests(unittest.TestCase):
    def test_vendor_add_remove_modify(self) -> None:
        for vendor, (removed, added) in _EXPECTED.items():
            with self.subTest(vendor=vendor):
                result = diff_config_text(*_pair(vendor))
                self.assertTrue(removed <= _lines(result, "-"), _lines(result, "-"))
                self.assertTrue(added <= _lines(result, "+"), _lines(result, "+"))
                self.assertFalse(result["truncated"])

    def test_no_secret_in_output(self) -> None:
        for vendor, secrets in _SECRETS.items():
            with self.subTest(vendor=vendor):
                result = diff_config_text(*_pair(vendor))
                blob = json.dumps(result, ensure_ascii=False)
                for secret in secrets:
                    self.assertNotIn(secret, blob)
                self.assertGreater(result["redacted_lines"], 0)
                # The changed plaintext password shows as one removed + one added placeholder.
                self.assertIn(SENSITIVE_SNIPPET_PLACEHOLDER, _lines(result, "-"))
                self.assertIn(SENSITIVE_SNIPPET_PLACEHOLDER, _lines(result, "+"))

    def test_counts_agree_with_backup_continuity(self) -> None:
        for vendor in _EXPECTED:
            with self.subTest(vendor=vendor):
                prev, curr = _pair(vendor)
                result = diff_config_text(prev, curr)
                self.assertGreater(result["added"] + result["removed"], 0)
                self.assertNotEqual(normalize_backup_text(prev), normalize_backup_text(curr))

    def test_cipher_reencryption_and_clock_are_not_changes(self) -> None:
        prev, curr = _pair("huawei")
        result = diff_config_text(prev, curr)
        changed = _lines(result, "-") | _lines(result, "+")
        self.assertFalse(any("Last configuration" in t for t in changed))
        self.assertFalse(any("snmp-agent" in t for t in changed))
        # Only the clock line differs: no change at all.
        only_clock = prev.replace("2026-12-01 08:10:11", "2026-12-09 23:59:59")
        empty = diff_config_text(prev, only_clock)
        self.assertEqual((empty["added"], empty["removed"], empty["hunks"]), (0, 0, []))

    def test_shown_text_keeps_clock_tokens_and_real_line_numbers(self) -> None:
        result = diff_config_text(*_pair("h3c"))
        context = [ln for h in result["hunks"] for ln in h["lines"] if ln["op"] == " "]
        self.assertIn(" clock timezone BJ add 08:00:00", {ln["text"] for ln in context})
        added = next(ln for h in result["hunks"] for ln in h["lines"] if ln["text"] == "vlan 30")
        curr_lines = _pair("h3c")[1].splitlines()
        self.assertEqual(curr_lines[added["new_no"] - 1], "vlan 30")
        self.assertIsNone(added["old_no"])

    def test_identical_texts(self) -> None:
        prev, _ = _pair("dptech")
        result = diff_config_text(prev, prev)
        self.assertEqual((result["added"], result["removed"], result["hunks"]), (0, 0, []))

    def test_truncation_keeps_full_counts(self) -> None:
        prev = "".join(f"line {n}\n" for n in range(2000))
        curr = "".join(f"line {n} x\n" for n in range(2000))
        result = diff_config_text(prev, curr, max_lines=50)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["shown_lines"], 50)
        self.assertEqual((result["added"], result["removed"]), (2000, 2000))
        self.assertEqual(result["total_lines"], 4000)
        self.assertEqual(sum(len(h["lines"]) for h in result["hunks"]), 50)

    def test_long_line_capped(self) -> None:
        result = diff_config_text("a\n", "a\n" + "x" * 5000 + "\n")
        text = next(iter(_lines(result, "+")))
        self.assertLessEqual(len(text), 300)

    def test_diff_fast_paths_skip_normalization_and_sequence_matcher(self) -> None:
        from unittest import mock

        base_lines = [
            "! Last configuration change at 2026-12-01 08:10:11 CST",
            "header login information # welcome #",
            "snmp-agent community read cipher %^%#OldCipherAAAA%^%#",
        ] + [f"interface GigabitEthernet1/0/{i}\n description port-{i}\n#" for i in range(668)]
        cfg = "\n".join(base_lines) + "\n"
        rotated = (
            cfg.replace("2026-12-01 08:10:11", "2026-12-14 23:59:59")
            .replace("OldCipherAAAA", "NewCipherBBBB")
            .replace("header login information # welcome #", "header login information # hi #")
        )

        with (
            mock.patch("aion.analysis.config_diff.normalized_lines", side_effect=AssertionError("should not normalize")),
            mock.patch("aion.analysis.config_diff.difflib.SequenceMatcher", side_effect=AssertionError("should not diff")),
        ):
            same = diff_config_text(cfg, cfg)
        self.assertEqual(
            same,
            {
                "added": 0,
                "removed": 0,
                "hunks": [],
                "shown_lines": 0,
                "total_lines": 0,
                "truncated": False,
                "redacted_lines": 0,
            },
        )

        with mock.patch(
            "aion.analysis.config_diff.difflib.SequenceMatcher",
            side_effect=AssertionError("should not run SequenceMatcher on equal normalized lines"),
        ):
            noise_only = diff_config_text(cfg, rotated)
        self.assertEqual(noise_only, same)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _inventory() -> list[dict[str, Any]]:
    return [
        {"id": "dev-a", "hostname": "SITE-A-CORE-01", "vendor": "Huawei", "management_ip": "192.0.2.1"},
        {"id": "dev-b", "hostname": "SITE-B-ACC-02", "vendor": "H3C", "management_ip": "192.0.2.2"},
        {"id": "dev-c", "hostname": "SITE-A-ADX-01", "vendor": "DPtech", "management_ip": "192.0.2.3"},
    ]


class BackupDiffApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write_json(self.root / "docs" / "device-inventory.json", _inventory())
        for device_id, vendor in (("dev-a", "huawei"), ("dev-b", "h3c"), ("dev-c", "dptech")):
            prev, curr = _pair(vendor)
            self._cfg("2026-12-01", device_id, prev)
            self._cfg("2026-12-03", device_id, curr)  # 12-02 has no backup: skipped
        self._cfg("2026-12-04", "dev-a", _pair("huawei")[1])

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _cfg(self, day: str, device_id: str, text: str) -> None:
        path = self.root / "backups" / day / f"{device_id}.cfg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _get(self, query: str) -> tuple[int, dict[str, Any]]:
        resp = dispatch(self.root, "GET", f"/api/backups/diff?{query}", today=TODAY)
        return resp.status, json.loads(resp.body.decode("utf-8"))

    def test_changed_day_against_previous_backup_day(self) -> None:
        for device_id, vendor in (("dev-a", "huawei"), ("dev-b", "h3c"), ("dev-c", "dptech")):
            with self.subTest(device=device_id):
                status, body = self._get(f"device={device_id}&date=2026-12-03")
                self.assertEqual(status, 200)
                self.assertEqual(body["status"], "changed")
                self.assertEqual(body["previous_date"], "2026-12-01")
                raw = json.dumps(body, ensure_ascii=False)
                for secret in _SECRETS[vendor]:
                    self.assertNotIn(secret, raw)

    def test_unchanged_first_missing(self) -> None:
        status, body = self._get("device=dev-a&date=2026-12-04")
        self.assertEqual((status, body["status"], body["previous_date"]), (200, "unchanged", "2026-12-03"))
        self.assertEqual(body["diff"]["hunks"], [])
        _, first = self._get("device=dev-a&date=2026-12-01")
        self.assertEqual((first["status"], first["diff"]), ("first", None))
        _, missing = self._get("device=dev-a&date=2026-12-02")
        self.assertEqual((missing["status"], missing["diff"]), ("missing", None))

    def test_rejections(self) -> None:
        for query, code in (
            ("device=dev-a&date=2026-13-01", 400),
            ("device=dev-a&date=bad", 400),
            ("device=dev-a", 400),
            ("device=../etc&date=2026-12-03", 404),
            ("device=dev-z&date=2026-12-03", 404),
            ("date=2026-12-03", 404),
        ):
            with self.subTest(query=query):
                status, _ = self._get(query)
                self.assertEqual(status, code)

    def test_symlinked_backup_is_refused(self) -> None:
        outside = self.root / "outside.cfg"
        outside.write_text("secret-outside\n", encoding="utf-8")
        target = self.root / "backups" / "2026-12-05" / "dev-a.cfg"
        target.parent.mkdir(parents=True)
        try:
            target.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        _, body = self._get("device=dev-a&date=2026-12-05")
        self.assertEqual(body["status"], "missing")
        self.assertNotIn("secret-outside", json.dumps(body))


class DemoFictionalConfigTests(unittest.TestCase):
    def test_follows_analysis_and_diff_shows_on_changed_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "docs" / "device-inventory.json", _inventory())
            _write_json(root / "DEMO_MANIFEST.json", {"dataset": "demo", "sanitized": True})
            statuses = {
                "2026-12-01": "present",
                "2026-12-02": "unchanged",
                "2026-12-03": "changed",
                "2026-12-04": "unchanged",
                "2026-12-05": "changed",
            }
            for day, status in statuses.items():
                _write_json(
                    root / "reports" / day / "analysis.json",
                    {"inspected": [{"device_id": d["id"], "backup_status": status} for d in _inventory()]},
                )
            written = write_fictional_backups(root)
            self.assertEqual(written, 15)
            for device in _inventory():
                for day, status in statuses.items():
                    with self.subTest(device=device["id"], day=day):
                        resp = dispatch(
                            root, "GET", f"/api/backups/diff?device={device['id']}&date={day}", today=TODAY
                        )
                        body = json.loads(resp.body.decode("utf-8"))
                        expected = "first" if status == "present" else status
                        self.assertEqual(body["status"], expected)
                        if status == "changed":
                            self.assertTrue(body["diff"]["hunks"])
            text = (root / "backups" / "2026-12-05" / "dev-a.cfg").read_text(encoding="utf-8")
            self.assertIn(FICTIONAL_HEADER, text)
            # Download stays off on demo roots.
            resp = dispatch(root, "GET", "/export/backup/2026-12-05/dev-a.cfg", today=TODAY)
            self.assertEqual(resp.status, 404)

    def test_addresses_stay_in_demo_range(self) -> None:
        import ipaddress
        import re

        demo = ipaddress.ip_network("198.18.0.0/15")
        for device in _inventory():
            for version in range(6):
                text = fictional_config(device, version)
                for token in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
                    addr = ipaddress.IPv4Address(token)
                    is_mask = "01" not in bin(int(addr))[2:].zfill(32) or "10" not in bin(int(addr))[2:].zfill(32)
                    self.assertTrue(addr in demo or is_mask, token)


if __name__ == "__main__":
    unittest.main()
