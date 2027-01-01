"""LAN-288: Read-only Quality API, weak ETag / 304 conditional requests, and auth isolation."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit import api as cockpit_api  # noqa: E402
from aion.cockpit.api import ApiResponse, dispatch, make_handler, serve  # noqa: E402
from aion.cockpit.etag import compute_api_etag, etag_matches, parse_if_none_match  # noqa: E402
from aion.cockpit.index import rebuild_index  # noqa: E402
from aion.demo.sanitize import build_demo_dataset  # noqa: E402
from aion.quality import write_day_quality  # noqa: E402

DAY = date(2026, 12, 20)
DAY_ISO = DAY.isoformat()
PREV = date(2026, 12, 19)
PREV_ISO = PREV.isoformat()
NOW = datetime(2026, 12, 20, 10, 0, 0)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _seed_root(root: Path) -> None:
    _write_json(
        root / "docs" / "device-inventory.json",
        [
            {
                "id": "dev-01",
                "hostname": "CORE-NORTH-01",
                "management_ip": "192.0.2.11",
                "vendor": "Huawei",
                "model": "S12700E",
                "device_type": "switch",
                "role": "core",
                "site": "Campus-North",
                "enabled": True,
                "username": "nmclaw",
                "ssh_key": "nmclaw_rsa",
                "ssh_port": 22,
            }
        ],
    )
    for d_iso in (PREV_ISO, DAY_ISO):
        base = root / "data" / d_iso / "dev-01"
        _write_json(
            root / "data" / d_iso / "summary_basic.json",
            {
                "profile": "basic",
                "collection_date": d_iso,
                "started_at": f"{d_iso} 02:30:00",
                "finished_at": f"{d_iso} 02:31:00",
                "eligible_count": 1,
                "attempted_count": 1,
                "succeeded_count": 1,
                "failed_count": 0,
                "success": True,
                "devices": [{"device_id": "dev-01", "status": "ok"}],
            },
        )
        _write_json(
            root / "data" / d_iso / "summary_standard.json",
            {
                "profile": "standard",
                "collection_date": d_iso,
                "started_at": f"{d_iso} 03:30:00",
                "finished_at": f"{d_iso} 03:31:00",
                "eligible_count": 1,
                "attempted_count": 1,
                "succeeded_count": 1,
                "failed_count": 0,
                "success": True,
                "devices": [{"device_id": "dev-01", "status": "ok"}],
            },
        )
        _write_json(
            base / "identity.json",
            {
                "hostname": "CORE-NORTH-01",
                "model": "S12700E",
                "software_version": "V200R021C00",
                "uptime": "10 days, 1 hour",
                "serial_number": "SN-TEST-01",
                "field_sources": {
                    "hostname": "inventory",
                    "model": "device",
                    "software_version": "device",
                },
            },
        )
        _write_json(
            base / "resources.json",
            {
                "cpu": {"system_cpu_usage_percent": 18.0},
                "memory": {
                    "memory_using_percent": 42.0,
                    "total": "4096M",
                    "used": "1720M",
                },
            },
        )
        _write_json(
            base / "interfaces.json",
            {
                "total": 2,
                "up": 2,
                "down": 0,
                "admin_down": 0,
                "physical_total": 2,
                "physical_up": 2,
                "interfaces_sample": [
                    {"name": "GE1/0/1", "state": "up", "line": "GE1/0/1 up up 1% 1% 0 0"},
                    {"name": "GE1/0/2", "state": "up", "line": "GE1/0/2 up up 1% 1% 0 0"},
                ],
            },
        )
        _write_json(base / "config_backup.json", {"collected": True, "bytes": 120})
        _write_json(
            base / "meta_basic.json",
            {
                "profile": "basic",
                "collection_date": d_iso,
                "success": True,
                "commands": [
                    {
                        "name": "version",
                        "command": "display version",
                        "ok": True,
                        "required": True,
                        "bytes": 12,
                        "nonblank": True,
                    }
                ],
            },
        )
        _write_json(
            base / "meta_standard.json",
            {
                "profile": "standard",
                "collection_date": d_iso,
                "success": True,
                "commands": [
                    {
                        "name": "clock",
                        "command": "display clock",
                        "ok": True,
                        "required": True,
                        "bytes": 10,
                        "nonblank": True,
                    }
                ],
            },
        )
        _write_json(
            base / "parse_diagnostics_basic.json",
            {
                "schema_version": 1,
                "profile": "basic",
                "sections": [
                    {
                        "section": "identity",
                        "status": "ok",
                        "candidate_lines": 5,
                        "parsed_lines": 5,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                    {
                        "section": "cpu",
                        "status": "ok",
                        "candidate_lines": 2,
                        "parsed_lines": 2,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                    {
                        "section": "memory",
                        "status": "ok",
                        "candidate_lines": 2,
                        "parsed_lines": 2,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                    {
                        "section": "interfaces",
                        "status": "ok",
                        "candidate_lines": 2,
                        "parsed_lines": 2,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                ],
            },
        )
        _write_json(
            base / "parse_diagnostics_standard.json",
            {
                "schema_version": 1,
                "profile": "standard",
                "sections": [
                    {
                        "section": "clock",
                        "status": "ok",
                        "candidate_lines": 1,
                        "parsed_lines": 1,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                    {
                        "section": "ntp",
                        "status": "not_evaluated",
                        "candidate_lines": 0,
                        "parsed_lines": 0,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": ["confirmed_unsupported"],
                    },
                ],
            },
        )
        _write_json(
            base / "clock.json",
            {"device_time": f"{d_iso} 03:30:10", "timezone": "UTC+08:00", "ntp_synchronized": True},
        )
        _write_text(root / "raw" / d_iso / "dev-01" / "display_version.txt", "version-test")
        _write_text(root / "raw" / d_iso / "dev-01" / "display_clock.txt", "clock-test")
        _write_text(root / "backups" / d_iso / "dev-01.cfg", "sysname CORE-NORTH-01\n#\nreturn\n")
        _write_json(
            root / "reports" / d_iso / "analysis.json",
            {
                "date": d_iso,
                "generated_at": f"{d_iso} 04:01:00",
                "inventory_total": 1,
                "inspected_count": 1,
                "healthy_devices": 1,
                "healthy_rate": 100,
                "risk_level": "NORMAL",
                "inspected": [
                    {
                        "device_id": "dev-01",
                        "hostname": "CORE-NORTH-01",
                        "management_ip": "192.0.2.11",
                        "vendor": "Huawei",
                        "role": "core",
                        "basic_status": "ok",
                        "standard_status": "ok",
                        "worst_severity": None,
                        "device_score": 100,
                        "cpu_percent": 18.0,
                        "memory_percent": 42.0,
                        "backup_status": "unchanged",
                    }
                ],
                "risks": [],
                "parse_warnings": [],
                "alarm_lines": [],
                "trend": {"available": True, "new": [], "continuing": [], "resolved": [], "unconfirmed": [], "counts": {}},
            },
        )
        write_day_quality(date.fromisoformat(d_iso), root=root, generated_at=NOW)
    rebuild_index(root, all_days=True)


def _headers_map(resp: ApiResponse) -> dict[str, str]:
    return {k.lower(): v for k, v in resp.extra_headers}


class TestEtagHelpers(unittest.TestCase):
    def test_weak_etag_matching_and_lists(self) -> None:
        tag = 'W/"abcdef0123456789abcdef01"'
        self.assertEqual(parse_if_none_match(None), [])
        self.assertTrue(etag_matches(tag, tag))
        self.assertTrue(etag_matches('"abcdef0123456789abcdef01"', tag))
        self.assertTrue(etag_matches('W/"other", W/"abcdef0123456789abcdef01"', tag))
        self.assertTrue(etag_matches("*", tag))
        self.assertFalse(etag_matches('W/"different"', tag))
        self.assertEqual(
            parse_if_none_match(r'W/"a\"b", "c", *'),
            [r'W/"a\"b"', '"c"', "*"],
        )
        # Unclosed quote with many escaped quotes must parse linearly without backtracking.
        self.assertEqual(parse_if_none_match('"' + r'\"' * 5000), [])


class TestQualityApi(unittest.TestCase):
    def test_quality_json_sqlite_fallback_and_empty_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)

            # 1. Reads reports/<day>/quality.json directly.
            resp = dispatch(root, "GET", f"/api/quality?date={DAY_ISO}", today=DAY, now=NOW)
            self.assertEqual(resp.status, 200)
            body = json.loads(resp.body)
            self.assertTrue(body["available"])
            self.assertEqual(body["source"]["engine"], "quality_json")
            self.assertIn("basic", body["profiles"])
            self.assertIn("standard", body["profiles"])
            self.assertTrue(body["freshness"]["raw_present"])
            # Privacy check: never exposes hostname or management IP in quality payload.
            raw_text = resp.body.decode("utf-8")
            self.assertNotIn("CORE-NORTH-01", raw_text)
            self.assertNotIn("192.0.2.11", raw_text)

            # 2. Removing quality.json falls back cleanly to SQLite v4 quality_day/quality_device.
            (root / "reports" / DAY_ISO / "quality.json").unlink()
            resp_sql = dispatch(root, "GET", f"/api/quality?date={DAY_ISO}", today=DAY, now=NOW)
            self.assertEqual(resp_sql.status, 200)
            body_sql = json.loads(resp_sql.body)
            self.assertTrue(body_sql["available"])
            self.assertEqual(body_sql["source"]["engine"], "sqlite_v4")
            self.assertEqual(
                body_sql["profiles"]["basic"]["dimensions"]["collection_success"]["rate"],
                body["profiles"]["basic"]["dimensions"]["collection_success"]["rate"],
            )
            self.assertEqual(len(body_sql["devices"]), len(body["devices"]))

            # 3. Missing day returns explicit empty state, never 500 or fake 100%/0%.
            resp_miss = dispatch(root, "GET", "/api/quality?date=2026-01-01", today=DAY, now=NOW)
            self.assertEqual(resp_miss.status, 200)
            body_miss = json.loads(resp_miss.body)
            self.assertFalse(body_miss["available"])
            self.assertEqual(body_miss["reason"], "quality_missing")
            self.assertIsNone(body_miss["profiles"])
            self.assertEqual(body_miss["devices"], [])

    def test_raw_expired_stays_not_evaluated_and_demo_leak_free(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            demo_out = Path(tmp) / "demo"
            _seed_root(root)
            # Expire raw/ and regenerate quality.json -> output_completeness must be raw_expired.
            for p in (root / "raw" / DAY_ISO / "dev-01").iterdir():
                p.unlink()
            (root / "raw" / DAY_ISO / "dev-01").rmdir()
            (root / "raw" / DAY_ISO).rmdir()
            write_day_quality(DAY, root=root, generated_at=NOW)

            resp = dispatch(root, "GET", f"/api/quality?date={DAY_ISO}", today=DAY, now=NOW)
            body = json.loads(resp.body)
            out_dim = body["profiles"]["basic"]["dimensions"]["output_completeness"]
            self.assertEqual(out_dim["status"], "not_evaluated")
            self.assertEqual(out_dim["not_evaluated_reason"], "raw_expired")
            self.assertIsNone(out_dim["rate"])
            self.assertFalse(body["freshness"]["raw_present"])

            # Sanitize into demo root (runs scan_for_leaks internally) and verify /api/quality works cleanly.
            report = build_demo_dataset(root, demo_out, days=2)
            self.assertEqual(report.leaks, [])
            self.assertTrue((demo_out / "DEMO_MANIFEST.json").is_file())
            demo_resp = dispatch(demo_out, "GET", f"/api/quality?date={DAY_ISO}", today=DAY, now=NOW)
            self.assertEqual(demo_resp.status, 200)
            demo_body = json.loads(demo_resp.body)
            self.assertTrue(demo_body["available"])
            self.assertNotIn("CORE-NORTH-01", demo_resp.body.decode("utf-8"))
            self.assertNotIn("192.0.2.11", demo_resp.body.decode("utf-8"))


class TestEtagConditionalRequests(unittest.TestCase):
    def test_etag_hit_returns_304_and_pipeline_never_caches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)

            for path in (
                "/api/days",
                f"/api/fleet?date={DAY_ISO}",
                f"/api/quality?date={DAY_ISO}",
                f"/api/timeline?date={DAY_ISO}&days=7",
                f"/api/device/dev-01?date={DAY_ISO}",
                f"/api/device/dev-01/trend?date={DAY_ISO}&days=30",
                f"/api/device/dev-01/risks?date={DAY_ISO}&days=30",
                f"/api/assist?date={DAY_ISO}",
                "/api/backups?month=2026-12",
                f"/api/backups/baseline?date={DAY_ISO}",
                f"/api/backups/diff?device=dev-01&date={DAY_ISO}",
            ):
                first = dispatch(root, "GET", path, today=DAY, now=NOW)
                self.assertEqual(first.status, 200, path)
                headers = _headers_map(first)
                etag = headers.get("etag")
                self.assertIsNotNone(etag, path)
                assert etag is not None
                self.assertTrue(etag.startswith('W/"'), (path, etag))
                self.assertEqual(headers.get("cache-control"), "private, no-store", path)
                self.assertIn("X-Aion-User", headers.get("vary", ""), path)

                second = dispatch(root, "GET", path, today=DAY, now=NOW, if_none_match=etag)
                self.assertEqual(second.status, 304, path)
                self.assertEqual(second.body, b"", path)
                h2 = _headers_map(second)
                self.assertEqual(h2.get("etag"), etag, path)
                self.assertEqual(h2.get("cache-control"), "private, no-store", path)

            # /api/pipeline depends on wall-clock now: must never emit ETag or 304.
            pipe1 = dispatch(root, "GET", "/api/pipeline", today=DAY, now=NOW)
            self.assertEqual(pipe1.status, 200)
            self.assertIsNone(_headers_map(pipe1).get("etag"))
            self.assertEqual(_headers_map(pipe1).get("cache-control"), "private, no-store")
            pipe2 = dispatch(root, "GET", "/api/pipeline", today=DAY, now=NOW, if_none_match="*")
            self.assertEqual(pipe2.status, 200)

            # Unknown device must return 404, never 304 even with If-None-Match: *.
            unk = dispatch(root, "GET", f"/api/device/no-such-dev?date={DAY_ISO}", today=DAY, now=NOW, if_none_match="*")
            self.assertEqual(unk.status, 404)

    def test_multi_source_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)

            def get_etag(path: str) -> str:
                r = dispatch(root, "GET", path, today=DAY, now=NOW)
                self.assertEqual(r.status, 200, path)
                etag = _headers_map(r).get("etag")
                assert etag is not None
                return etag

            # 1. /api/fleet invalidates on holds, inventory, device JSON, analysis, and prior-day analysis.
            fleet_path = f"/api/fleet?date={DAY_ISO}"
            e0 = get_etag(fleet_path)

            # Change risk-holds.yaml (different dependency from analysis.json).
            _write_text(
                root / "config" / "holds" / "risk-holds.yaml",
                "holds:\n  - device_id: dev-01\n    code: cpu_high\n    reason: 等备件\n"
                "    note: test\n    since: 2026-12-19\n    until: 2026-12-30\n    by: boss\n",
            )
            e1 = get_etag(fleet_path)
            self.assertNotEqual(e0, e1)

            # Change prior-day analysis.json (affects holds history / trend lookback).
            prev_analysis = json.loads((root / "reports" / PREV_ISO / "analysis.json").read_text(encoding="utf-8"))
            prev_analysis["risks"] = [{"device_id": "dev-01", "severity": "P2", "code": "cpu_high", "problem": "CPU 偏高"}]
            _write_json(root / "reports" / PREV_ISO / "analysis.json", prev_analysis)
            e2 = get_etag(fleet_path)
            self.assertNotEqual(e1, e2)

            # Change inventory.
            inv = json.loads((root / "docs" / "device-inventory.json").read_text(encoding="utf-8"))
            inv[0]["notes"] = "updated-note"
            _write_json(root / "docs" / "device-inventory.json", inv)
            e3 = get_etag(fleet_path)
            self.assertNotEqual(e2, e3)

            # Change device resources.json.
            res_path = root / "data" / DAY_ISO / "dev-01" / "resources.json"
            res_obj = json.loads(res_path.read_text(encoding="utf-8"))
            res_obj["cpu"]["system_cpu_usage_percent"] = 33.0
            _write_json(res_path, res_obj)
            e4 = get_etag(fleet_path)
            self.assertNotEqual(e3, e4)

            # 2. /api/device/dev-01/trend invalidates on query param, backup change, and SQLite rebuild.
            t30 = get_etag(f"/api/device/dev-01/trend?date={DAY_ISO}&days=30")
            t90 = get_etag(f"/api/device/dev-01/trend?date={DAY_ISO}&days=90")
            self.assertNotEqual(t30, t90)

            _write_text(
                root / "backups" / DAY_ISO / "dev-01.cfg",
                "sysname CORE-NORTH-01\nacl number 3000\n rule 5 permit ip\n#\nreturn\n",
            )
            t30_bk = get_etag(f"/api/device/dev-01/trend?date={DAY_ISO}&days=30")
            self.assertNotEqual(t30, t30_bk)

            rebuild_index(root, all_days=True)
            t30_sql = get_etag(f"/api/device/dev-01/trend?date={DAY_ISO}&days=30")
            self.assertNotEqual(t30_bk, t30_sql)

            # 3. /api/quality invalidates when quality.json or raw/ changes.
            q0 = get_etag(f"/api/quality?date={DAY_ISO}")
            write_day_quality(DAY, root=root, generated_at=datetime(2026, 12, 20, 11, 0, 0))
            q1 = get_etag(f"/api/quality?date={DAY_ISO}")
            self.assertNotEqual(q0, q1)

            # 4. /api/days invalidates when a new export file appears.
            d0 = get_etag("/api/days")
            _write_text(root / "reports" / DAY_ISO / "daily_inspection.html", "<html></html>")
            d1 = get_etag("/api/days")
            self.assertNotEqual(d0, d1)

            # 5. /api/assist invalidates when assist/status.json changes.
            a0 = get_etag(f"/api/assist?date={DAY_ISO}")
            _write_json(root / "assist" / "status.json", {"items": []})
            a1 = get_etag(f"/api/assist?date={DAY_ISO}")
            self.assertNotEqual(a0, a1)

    def test_auth_runs_before_304_and_users_do_not_share_etags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            path = f"/api/fleet?date={DAY_ISO}"

            r_boss = dispatch(root, "GET", path, today=DAY, now=NOW, user="boss")
            r_ann = dispatch(root, "GET", path, today=DAY, now=NOW, user="ann")
            etag_boss = _headers_map(r_boss)["etag"]
            etag_ann = _headers_map(r_ann)["etag"]
            # Distinct user identities produce distinct ETags.
            self.assertNotEqual(etag_boss, etag_ann)
            # Ann cannot reuse Boss's ETag to obtain a 304.
            cross = dispatch(root, "GET", path, today=DAY, now=NOW, if_none_match=etag_boss, user="ann")
            self.assertEqual(cross.status, 200)

            # Unauthenticated request carrying a valid ETag MUST fail auth before 304.
            denied_401 = dispatch(
                root,
                "GET",
                path,
                today=DAY,
                now=NOW,
                if_none_match=etag_boss,
                user="boss",
                auth_checker=lambda: ApiResponse(
                    status=401, body=b'{"error":"unauthorized"}'
                ),
            )
            self.assertEqual(denied_401.status, 401)
            self.assertEqual(_headers_map(denied_401).get("cache-control"), "private, no-store")

            # Forbidden request carrying a valid ETag MUST return 403, never 304.
            denied_403 = dispatch(
                root,
                "GET",
                path,
                today=DAY,
                now=NOW,
                if_none_match=etag_boss,
                user="ann",
                auth_checker=lambda: ApiResponse(
                    status=403, body=b'{"error":"forbidden"}'
                ),
            )
            self.assertEqual(denied_403.status, 403)

    def test_http_server_304_skips_assembly_and_sends_empty_body(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            httpd = serve(root, port=0, program_root=root)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", f"/api/fleet?date={DAY_ISO}")
                r1 = conn.getresponse()
                body1 = r1.read()
                self.assertEqual(r1.status, 200)
                etag = r1.getheader("ETag")
                self.assertIsNotNone(etag)
                self.assertEqual(r1.getheader("Cache-Control"), "private, no-store")
                self.assertGreater(len(body1), 10)
                conn.close()

                # On 304, assemble_fleet must NOT be called at all.
                with mock.patch.object(
                    cockpit_api,
                    "assemble_fleet",
                    side_effect=AssertionError("assemble_fleet should not run on 304"),
                ):
                    conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn2.request("GET", f"/api/fleet?date={DAY_ISO}", headers={"If-None-Match": str(etag)})
                    r2 = conn2.getresponse()
                    body2 = r2.read()
                    self.assertEqual(r2.status, 304)
                    self.assertEqual(body2, b"")
                    self.assertEqual(r2.getheader("ETag"), etag)
                    self.assertEqual(r2.getheader("Cache-Control"), "private, no-store")
                    conn2.close()
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_handler_auth_checker_blocks_304_over_http(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            first = dispatch(root, "GET", f"/api/quality?date={DAY_ISO}", today=DAY, now=NOW)
            etag = _headers_map(first)["etag"]

            def require_header(headers: Any) -> ApiResponse | None:
                if headers.get("X-Test-Auth") != "ok":
                    return ApiResponse(status=401, body=b'{"error":"unauthorized"}')
                return None

            handler = make_handler(root, program_root=root, auth_checker=require_header)
            httpd = cockpit_api.CockpitServer(("127.0.0.1", 0), handler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", f"/api/quality?date={DAY_ISO}", headers={"If-None-Match": etag})
                r_unauth = conn.getresponse()
                r_unauth.read()
                self.assertEqual(r_unauth.status, 401)
                conn.close()

                conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn2.request(
                    "GET",
                    f"/api/quality?date={DAY_ISO}",
                    headers={"If-None-Match": etag, "X-Test-Auth": "ok"},
                )
                r_auth = conn2.getresponse()
                self.assertEqual(r_auth.status, 304)
                self.assertEqual(r_auth.read(), b"")
                conn2.close()
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_quality_survives_raw_permission_error_under_aionweb(self) -> None:
        """Production aiom denies aionweb access to raw/; /api/quality must degrade raw_present to None."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            orig_is_dir = Path.is_dir

            def deny_raw(self_path: Path) -> bool:
                if "raw" in self_path.parts:
                    raise PermissionError("Access is denied: raw/")
                return orig_is_dir(self_path)

            with mock.patch.object(Path, "is_dir", deny_raw):
                resp = dispatch(root, "GET", f"/api/quality?date={DAY_ISO}", today=DAY, now=NOW)
                self.assertEqual(resp.status, 200)
                payload = json.loads(resp.body)
                self.assertTrue(payload["available"])
                self.assertIsNone(payload["freshness"]["raw_present"])
                etag = _headers_map(resp)["etag"]
                self.assertTrue(etag.startswith('W/"'))

                reval = dispatch(
                    root,
                    "GET",
                    f"/api/quality?date={DAY_ISO}",
                    if_none_match=etag,
                    today=DAY,
                    now=NOW,
                )
                self.assertEqual(reval.status, 304)
                self.assertEqual(reval.body, b"")

    def test_http_per_user_etag_isolation_and_auth_bypasses_turns(self) -> None:
        """LAN-299: per-user ETags stay isolated over HTTP and 401/403 fail before 304 and Turns."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            path = f"/api/fleet?date={DAY_ISO}"

            def check_auth(headers: Any) -> ApiResponse | None:
                token = headers.get("X-Test-Auth")
                if token == "ok":
                    return None
                if token == "forbid":
                    return ApiResponse(status=403, body=b'{"error":"forbidden"}')
                return ApiResponse(status=401, body=b'{"error":"unauthorized"}')

            handler = make_handler(root, program_root=root, auth_checker=check_auth)
            httpd = cockpit_api.CockpitServer(("127.0.0.1", 0), handler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            thread.start()

            def request(req_path: str, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("GET", req_path, headers=headers)
                    resp = conn.getresponse()
                    body = resp.read()
                    return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body
                finally:
                    conn.close()

            hold_started = threading.Event()
            release_hold = threading.Event()
            blocker: threading.Thread | None = None
            try:
                s_boss, h_boss, _ = request(path, {"X-Test-Auth": "ok", "X-Aion-User": "boss"})
                s_ann, h_ann, _ = request(path, {"X-Test-Auth": "ok", "X-Aion-User": "ann"})
                self.assertEqual(s_boss, 200)
                self.assertEqual(s_ann, 200)
                etag_boss = h_boss["etag"]
                etag_ann = h_ann["etag"]
                self.assertNotEqual(etag_boss, etag_ann)
                self.assertEqual(h_boss.get("cache-control"), "private, no-store")
                self.assertEqual(h_boss.get("vary"), "Cookie, Authorization, X-Aion-User")

                # Ann cannot reuse Boss's ETag to obtain 304 over HTTP.
                s_cross, _, _ = request(
                    path,
                    {"X-Test-Auth": "ok", "X-Aion-User": "ann", "If-None-Match": etag_boss},
                )
                self.assertEqual(s_cross, 200)

                # Hold Turns with a blocked /api/days request, then confirm 401 and 403 fail immediately.
                orig_days = cockpit_api.list_available_days

                def slow_days(*args: Any, **kwargs: Any) -> Any:
                    hold_started.set()
                    self.assertTrue(release_hold.wait(5))
                    return orig_days(*args, **kwargs)

                with (
                    mock.patch.object(cockpit_api, "list_available_days", side_effect=slow_days),
                    mock.patch.object(
                        cockpit_api,
                        "assemble_fleet",
                        side_effect=AssertionError("assemble_fleet must not run on 401/403"),
                    ),
                ):
                    blocker = threading.Thread(
                        target=request,
                        args=("/api/days", {"X-Test-Auth": "ok", "X-Aion-User": "boss"}),
                        daemon=True,
                    )
                    blocker.start()
                    self.assertTrue(hold_started.wait(5))

                    s_401, h_401, _ = request(
                        path,
                        {"X-Aion-User": "boss", "If-None-Match": etag_boss},
                    )
                    self.assertEqual(s_401, 401)
                    self.assertEqual(h_401.get("cache-control"), "private, no-store")
                    self.assertEqual(h_401.get("vary"), "Cookie, Authorization, X-Aion-User")

                    s_403, h_403, _ = request(
                        path,
                        {"X-Test-Auth": "forbid", "X-Aion-User": "boss", "If-None-Match": etag_boss},
                    )
                    self.assertEqual(s_403, 403)
                    self.assertEqual(h_403.get("cache-control"), "private, no-store")
                    self.assertEqual(h_403.get("vary"), "Cookie, Authorization, X-Aion-User")

                    release_hold.set()
                    blocker.join(5)
            finally:
                release_hold.set()
                if blocker is not None:
                    blocker.join(5)
                httpd.shutdown()
                httpd.server_close()
                thread.join(5)


class TestLan313ScanPerf(unittest.TestCase):
    def test_api_days_scans_once_and_invalidates_on_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            with mock.patch.object(
                cockpit_api, "scan_available_days", wraps=cockpit_api.scan_available_days
            ) as scan_spy:
                resp = dispatch(root, "GET", "/api/days", today=DAY, now=NOW)
                self.assertEqual(resp.status, 200)
                self.assertEqual(scan_spy.call_count, 1)
                etag0 = _headers_map(resp)["etag"]

            # Adding a new device directory invalidates /api/days ETag.
            (root / "data" / DAY_ISO / "dev-02").mkdir(parents=True)
            resp1 = dispatch(root, "GET", "/api/days", today=DAY, now=NOW)
            self.assertNotEqual(etag0, _headers_map(resp1)["etag"])

            # Adding registration.xlsx invalidates /api/days ETag.
            etag1 = _headers_map(resp1)["etag"]
            _write_text(root / "reports" / DAY_ISO / "registration.xlsx", "xlsx")
            resp2 = dispatch(root, "GET", "/api/days", today=DAY, now=NOW)
            self.assertNotEqual(etag1, _headers_map(resp2)["etag"])

    def test_api_timeline_seen_before_invalidates_without_per_entry_stat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            early = "2026-11-01"
            (root / "data" / early / "dev-01").mkdir(parents=True)
            path = f"/api/timeline?date={DAY_ISO}&days=7"

            r0 = dispatch(root, "GET", path, today=DAY, now=NOW)
            self.assertEqual(r0.status, 200)
            e0 = _headers_map(r0)["etag"]

            # Adding a device directory in an earlier day invalidates /api/timeline ETag.
            (root / "data" / early / "dev-02").mkdir(parents=True)
            r1 = dispatch(root, "GET", path, today=DAY, now=NOW)
            self.assertNotEqual(e0, _headers_map(r1)["etag"])

            # Ensure 304 matches unchanged state.
            e1 = _headers_map(r1)["etag"]
            r2 = dispatch(root, "GET", path, today=DAY, now=NOW, if_none_match=e1)
            self.assertEqual(r2.status, 304)

    def test_api_days_handles_unreadable_day_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            orig_scandir = os.scandir

            def guarded_scandir(target: Any) -> Any:
                if Path(target) == root / "data" / DAY_ISO:
                    raise PermissionError("access denied")
                return orig_scandir(target)

            with mock.patch("aion.cockpit.deck.os.scandir", side_effect=guarded_scandir):
                resp = dispatch(root, "GET", "/api/days", today=DAY, now=NOW)
            self.assertEqual(resp.status, 200)
            body = json.loads(resp.body)
            day_row = next(row for row in body["days"] if row["date"] == DAY_ISO)
            self.assertEqual(day_row["device_count"], 0)


def _bump_file(path: Path, extra: bytes) -> None:
    """Append bytes and advance mtime_ns so size/mtime change reliably on APFS and NTFS."""
    prev = path.read_bytes()
    prev_st = path.stat()
    path.write_bytes(prev + extra)
    os.utime(path, ns=(prev_st.st_atime_ns, prev_st.st_mtime_ns + 2_000_000_000))


class _CountingDirEntry:
    """Proxy around ``os.DirEntry`` that records ``stat()`` calls."""

    def __init__(self, inner: os.DirEntry[str], counter: list[str]) -> None:
        self._inner = inner
        self._counter = counter

    @property
    def name(self) -> str:
        return self._inner.name

    @property
    def path(self) -> str:
        return self._inner.path

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._inner.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return self._inner.is_file(follow_symlinks=follow_symlinks)

    def is_symlink(self) -> bool:
        return self._inner.is_symlink()

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        self._counter.append(self._inner.path)
        return self._inner.stat(follow_symlinks=follow_symlinks)


class _CountingScandir:
    """Context manager wrapping ``os.scandir`` to count ``DirEntry.stat()`` calls."""

    def __init__(self, inner: Any, counter: list[str]) -> None:
        self._inner = inner
        self._counter = counter

    def __enter__(self) -> _CountingScandir:
        self._inner.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._inner.__exit__(exc_type, exc, tb)

    def __iter__(self) -> _CountingScandir:
        return self

    def __next__(self) -> _CountingDirEntry:
        return _CountingDirEntry(next(self._inner), self._counter)


class TestLan315EtagBoundaries(unittest.TestCase):
    """LAN-315: Complete ETag invalidation boundaries for LAN-313 (/api/days, /api/timeline).

    Complements existing coverage without duplicating it:
    - ``TestEtagConditionalRequests`` already covers initial 304 on all endpoints,
      ``/api/days`` adding ``daily_inspection.html``, and ``/api/fleet`` + ``/api/quality``
      auth-before-304 / per-user isolation / Turns bypass.
    - ``TestLan313ScanPerf`` already covers ``/api/days`` single scan, adding ``dev-02``,
      adding ``registration.xlsx``, ``PermissionError`` fallback, and ``/api/timeline``
      adding an earlier ``seen_before`` device dir.
    """

    def _get_json(
        self, root: Path, path: str, *, user: str | None = None
    ) -> tuple[str, dict[str, Any]]:
        resp = dispatch(root, "GET", path, today=DAY, now=NOW, user=user)
        self.assertEqual(resp.status, 200, path)
        etag = _headers_map(resp)["etag"]
        return etag, json.loads(resp.body)

    def _assert_304(
        self, root: Path, path: str, etag: str, *, user: str | None = None
    ) -> None:
        resp = dispatch(
            root, "GET", path, today=DAY, now=NOW, if_none_match=etag, user=user
        )
        self.assertEqual(resp.status, 304, path)
        self.assertEqual(resp.body, b"", path)
        self.assertEqual(_headers_map(resp).get("etag"), etag, path)

    def test_api_days_dir_device_and_marker_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            e0, b0 = self._get_json(root, "/api/days")
            self._assert_304(root, "/api/days", e0)

            # Data-only date directory add & remove.
            data_only = root / "data" / "2026-12-21"
            data_only.mkdir(parents=True)
            e_add_data, b_add_data = self._get_json(root, "/api/days")
            self.assertNotEqual(e0, e_add_data)
            row = next(r for r in b_add_data["days"] if r["date"] == "2026-12-21")
            self.assertTrue(row["data_present"])
            self.assertFalse(row["reports_present"])
            data_only.rmdir()
            e_del_data, b_del_data = self._get_json(root, "/api/days")
            self.assertEqual(e0, e_del_data)
            self.assertEqual(b0, b_del_data)

            # Reports-only date directory add & remove.
            rep_only = root / "reports" / "2026-12-22"
            rep_only.mkdir(parents=True)
            e_add_rep, b_add_rep = self._get_json(root, "/api/days")
            self.assertNotEqual(e0, e_add_rep)
            row_rep = next(r for r in b_add_rep["days"] if r["date"] == "2026-12-22")
            self.assertFalse(row_rep["data_present"])
            self.assertTrue(row_rep["reports_present"])
            rep_only.rmdir()
            e_del_rep, b_del_rep = self._get_json(root, "/api/days")
            self.assertEqual(e0, e_del_rep)
            self.assertEqual(b0, b_del_rep)

            # Device subdirectory add & remove.
            dev2 = root / "data" / DAY_ISO / "dev-02"
            dev2.mkdir(parents=True)
            e_add_dev, b_add_dev = self._get_json(root, "/api/days")
            self.assertNotEqual(e0, e_add_dev)
            day_row = next(r for r in b_add_dev["days"] if r["date"] == DAY_ISO)
            self.assertEqual(day_row["device_count"], 2)
            dev2.rmdir()
            e_del_dev, b_del_dev = self._get_json(root, "/api/days")
            self.assertEqual(e0, e_del_dev)
            self.assertEqual(b0, b_del_dev)

            # Report marker files: add & remove, plus file <-> directory toggle.
            rep_day = root / "reports" / DAY_ISO
            for filename, field in (
                ("daily_inspection.html", "has_daily_inspection_html"),
                ("registration.xlsx", "has_registration_xlsx"),
            ):
                target = rep_day / filename
                _write_text(target, "marker")
                e_on, b_on = self._get_json(root, "/api/days")
                self.assertNotEqual(e0, e_on, filename)
                self.assertTrue(
                    next(r for r in b_on["days"] if r["date"] == DAY_ISO)[field],
                    filename,
                )
                target.unlink()
                e_off, b_off = self._get_json(root, "/api/days")
                self.assertEqual(e0, e_off, filename)
                self.assertEqual(b0, b_off, filename)

            analysis_path = rep_day / "analysis.json"
            orig_analysis = analysis_path.read_bytes()
            analysis_path.unlink()
            e_no_an, b_no_an = self._get_json(root, "/api/days")
            self.assertNotEqual(e0, e_no_an)
            self.assertFalse(
                next(r for r in b_no_an["days"] if r["date"] == DAY_ISO)["has_analysis"]
            )
            # Same name as a directory must still count as has_analysis=False.
            analysis_path.mkdir()
            e_dir_an, b_dir_an = self._get_json(root, "/api/days")
            self.assertEqual(e_no_an, e_dir_an)
            self.assertFalse(
                next(r for r in b_dir_an["days"] if r["date"] == DAY_ISO)["has_analysis"]
            )
            analysis_path.rmdir()
            analysis_path.write_bytes(orig_analysis)
            e_restored, b_restored = self._get_json(root, "/api/days")
            self.assertEqual(e0, e_restored)
            self.assertEqual(b0, b_restored)

    def test_api_days_presence_only_vs_timeline_file_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            rep_day = root / "reports" / DAY_ISO
            _write_text(rep_day / "daily_inspection.html", "<html>v1</html>")
            _write_text(rep_day / "registration.xlsx", "xlsx-v1")
            timeline_path = f"/api/timeline?date={DAY_ISO}&days=7"

            days_etag, days_body = self._get_json(root, "/api/days")
            tl_etag, _ = self._get_json(root, timeline_path)

            # Inner device JSON mutations do not touch the parent day dir mtime, so both
            # /api/days and /api/timeline stay at 304.
            _bump_file(root / "data" / DAY_ISO / "dev-01" / "resources.json", b"\n")
            _write_json(root / "data" / DAY_ISO / "dev-01" / "extra.json", {"ok": True})
            self._assert_304(root, "/api/days", days_etag)
            self._assert_304(root, timeline_path, tl_etag)

            # Non-device entries in data/<day>/ and non-marker files in reports/<day>/
            # keep /api/days at 304 (presence-only semantics). /api/timeline uses
            # dir_exists() (ino/mtime_ns/ctime_ns), so directory mutations refresh its ETag.
            (root / "data" / DAY_ISO / "tmp.dir").mkdir()
            _write_text(root / "data" / DAY_ISO / "note.txt", "ignored")
            _write_text(rep_day / "daily_inspection.md", "# ignored")
            self._assert_304(root, "/api/days", days_etag)
            tl_after_dir_noise, _ = self._get_json(root, timeline_path)
            self.assertNotEqual(tl_etag, tl_after_dir_noise)

            # Editing existing report marker metadata: /api/days stays 304 (presence-only),
            # while /api/timeline invalidates (stat-based dependency).
            prev_tl = tl_after_dir_noise
            for target in (
                rep_day / "analysis.json",
                rep_day / "daily_inspection.html",
                rep_day / "registration.xlsx",
            ):
                _bump_file(target, b" ")
                self._assert_304(root, "/api/days", days_etag)
                _, cur_days_body = self._get_json(root, "/api/days")
                self.assertEqual(days_body, cur_days_body, target.name)
                cur_tl, _ = self._get_json(root, timeline_path)
                self.assertNotEqual(prev_tl, cur_tl, target.name)
                prev_tl = cur_tl

            # Editing window summary files invalidates /api/timeline while /api/days stays 304.
            data_day = root / "data" / DAY_ISO
            for target in (
                data_day / "summary_basic.json",
                data_day / "summary_standard.json",
            ):
                _bump_file(target, b"\n")
                self._assert_304(root, "/api/days", days_etag)
                cur_tl, _ = self._get_json(root, timeline_path)
                self.assertNotEqual(prev_tl, cur_tl, target.name)
                prev_tl = cur_tl

            # Deleting and recreating each timeline window file invalidates /api/timeline.
            for target in (
                data_day / "summary_basic.json",
                data_day / "summary_standard.json",
                rep_day / "analysis.json",
                rep_day / "daily_inspection.html",
                rep_day / "registration.xlsx",
            ):
                saved = target.read_bytes()
                target.unlink()
                e_deleted, _ = self._get_json(root, timeline_path)
                self.assertNotEqual(prev_tl, e_deleted, f"delete:{target.name}")
                target.write_bytes(saved)
                e_recreated, _ = self._get_json(root, timeline_path)
                self.assertNotEqual(e_deleted, e_recreated, f"recreate:{target.name}")
                prev_tl = e_recreated

    def test_api_timeline_window_dirs_missing_skip_stat_and_seen_before(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            # Window for date=2026-12-20, days=7 is 2026-12-14..2026-12-20;
            # report lookback is 2026-11-14..2026-12-13; seen_before is < 2026-12-14.
            path = f"/api/timeline?date={DAY_ISO}&days=7"
            missing_day = "2026-12-15"
            missing_data_dir = root / "data" / missing_day
            missing_rep_dir = root / "reports" / missing_day
            forbidden_stats = {
                missing_data_dir / "summary_basic.json",
                missing_data_dir / "summary_standard.json",
                missing_rep_dir / "analysis.json",
                missing_rep_dir / "daily_inspection.html",
                missing_rep_dir / "registration.xlsx",
            }
            orig_stat = os.stat
            seen_stats: list[Path] = []

            def spy_stat(target: Any, *args: Any, **kwargs: Any) -> os.stat_result:
                try:
                    seen_stats.append(Path(target))
                except TypeError:
                    pass
                return orig_stat(target, *args, **kwargs)

            with mock.patch("aion.cockpit.etag.os.stat", side_effect=spy_stat):
                etag_only = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
            e0, _ = self._get_json(root, path)
            self.assertEqual(etag_only, e0)
            self.assertIn(missing_data_dir, seen_stats)
            self.assertIn(missing_rep_dir, seen_stats)
            for inner in forbidden_stats:
                self.assertNotIn(inner, seen_stats)

            # Replacing missing data day dir with a regular file takes the not_dir path
            # and still skips inner summary stats.
            missing_data_dir.parent.mkdir(parents=True, exist_ok=True)
            _write_text(missing_data_dir, "not-a-dir")
            seen_stats.clear()
            with mock.patch("aion.cockpit.etag.os.stat", side_effect=spy_stat):
                e_not_dir = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
            self.assertNotEqual(e0, e_not_dir)
            self.assertNotIn(missing_data_dir / "summary_basic.json", seen_stats)
            self.assertNotIn(missing_data_dir / "summary_standard.json", seen_stats)
            missing_data_dir.unlink()

            # Creating empty window day dirs invalidates; removing restores e0.
            missing_data_dir.mkdir(parents=True)
            missing_rep_dir.mkdir(parents=True)
            e_empty_dirs, _ = self._get_json(root, path)
            self.assertNotEqual(e0, e_empty_dirs)
            missing_data_dir.rmdir()
            missing_rep_dir.rmdir()
            e_back, _ = self._get_json(root, path)
            self.assertEqual(e0, e_back)

            # seen_before: historical dirs use dir_names without DirEntry.stat() or os.stat().
            early_dir = root / "data" / "2026-11-01"
            (early_dir / "dev-01").mkdir(parents=True)
            orig_scandir = os.scandir
            entry_stats: list[str] = []
            seen_stats.clear()

            def spy_scandir(target: Any) -> Any:
                it = orig_scandir(target)
                if Path(target) == early_dir:
                    return _CountingScandir(it, entry_stats)
                return it

            with (
                mock.patch("aion.cockpit.etag.os.scandir", side_effect=spy_scandir),
                mock.patch("aion.cockpit.etag.os.stat", side_effect=spy_stat),
            ):
                e_early_only = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
            e_early, _ = self._get_json(root, path)
            self.assertEqual(e_early_only, e_early)
            self.assertNotEqual(e0, e_early)
            self.assertEqual(entry_stats, [])
            self.assertNotIn(early_dir / "dev-01", seen_stats)

            # Inner file mutations inside a historical seen_before device dir stay 304.
            early_res = early_dir / "dev-01" / "resources.json"
            _write_json(early_res, {"cpu": {"system_cpu_usage_percent": 10.0}})
            self._assert_304(root, path, e_early)
            _bump_file(early_res, b"\n")
            self._assert_304(root, path, e_early)
            early_res.unlink()
            self._assert_304(root, path, e_early)

            # Adding and deleting a historical device dir invalidates and restores.
            (early_dir / "dev-02").mkdir()
            e_early_2, _ = self._get_json(root, path)
            self.assertNotEqual(e_early, e_early_2)
            (early_dir / "dev-02").rmdir()
            self.assertEqual(self._get_json(root, path)[0], e_early)

            # Removing the entire historical date dir invalidates and restores e0.
            shutil.rmtree(early_dir)
            self.assertEqual(self._get_json(root, path)[0], e0)

            # Report lookback boundary: 2026-11-13 (31d before start) is outside;
            # 2026-11-14 (30d before start) is inside.
            out_rep = root / "reports" / "2026-11-13" / "analysis.json"
            _write_json(out_rep, {"date": "2026-11-13", "risks": []})
            self._assert_304(root, path, e0)
            _bump_file(out_rep, b"\n")
            self._assert_304(root, path, e0)
            shutil.rmtree(out_rep.parent)
            self._assert_304(root, path, e0)

            in_rep = root / "reports" / "2026-11-14" / "analysis.json"
            _write_json(in_rep, {"date": "2026-11-14", "risks": []})
            e_lb_add, _ = self._get_json(root, path)
            self.assertNotEqual(e0, e_lb_add)
            _bump_file(in_rep, b"\n")
            e_lb_edit, _ = self._get_json(root, path)
            self.assertNotEqual(e_lb_add, e_lb_edit)
            shutil.rmtree(in_rep.parent)
            self.assertEqual(self._get_json(root, path)[0], e0)

    def test_api_timeline_sqlite_main_header_wal_and_shm_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            path = f"/api/timeline?date={DAY_ISO}&days=7"
            db_path = root / "data" / "cockpit.sqlite"
            wal_path = Path(f"{db_path}-wal")
            shm_path = Path(f"{db_path}-shm")

            e0, _ = self._get_json(root, path)
            self._assert_304(root, path, e0)

            # Pin os.stat metadata on the main SQLite file so only the 100-byte header
            # digest (bytes 24..28 change counter) can invalidate the ETag.
            orig_bytes = db_path.read_bytes()
            orig_stat = os.stat
            fixed_st = orig_stat(db_path)

            def pinned_stat(target: Any, *args: Any, **kwargs: Any) -> os.stat_result:
                try:
                    if Path(target) == db_path:
                        return fixed_st
                except TypeError:
                    pass
                return orig_stat(target, *args, **kwargs)

            mutated = bytearray(orig_bytes)
            counter = struct.unpack(">I", mutated[24:28])[0]
            mutated[24:28] = struct.pack(">I", counter + 1)
            db_path.write_bytes(bytes(mutated))
            with mock.patch("aion.cockpit.etag.os.stat", side_effect=pinned_stat):
                e_hdr, _ = self._get_json(root, path)
            self.assertNotEqual(e0, e_hdr)
            db_path.write_bytes(orig_bytes)

            # Deleting and rebuilding the main SQLite DB invalidates ETag.
            db_path.unlink()
            e_missing_db, _ = self._get_json(root, path)
            self.assertNotEqual(e0, e_missing_db)
            rebuild_index(root, all_days=True)
            e_rebuilt, _ = self._get_json(root, path)
            self.assertNotEqual(e_missing_db, e_rebuilt)

            # Synthetic -wal and -shm add, metadata edit, and delete (via compute_api_etag
            # so sqlite3 opening the DB does not leave a generated -shm beside a fake -wal).
            for sidecar in (wal_path, shm_path):
                sidecar.write_bytes(b"sidecar-v1")
                e_added = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
                self.assertNotEqual(e_rebuilt, e_added, sidecar.name)
                _bump_file(sidecar, b"-more")
                e_edited = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
                self.assertNotEqual(e_added, e_edited, sidecar.name)
                sidecar.unlink()
                e_removed = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
                self.assertEqual(e_rebuilt, e_removed, sidecar.name)

            # Real SQLite WAL transaction (uncheckpointed) invalidates /api/timeline ETag.
            conn = sqlite3.connect(str(db_path))
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA wal_autocheckpoint=0")
                conn.commit()
                # Warm up the readonly open once so SQLite creates its initial -wal/-shm files.
                # Note: on WAL DBs, each sqlite3 readonly open (200 path) updates -shm mtime_ns;
                # compute_api_etag() itself and 304 fast-path hits do not open the DB.
                self._get_json(root, path)
                e_wal0 = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
                assert e_wal0 is not None
                self._assert_304(root, path, e_wal0)
                conn.execute(
                    "UPDATE day_index SET inspected_count = COALESCE(inspected_count, 0) + 1 "
                    "WHERE day = ?",
                    (DAY_ISO,),
                )
                conn.commit()
                e_wal1 = compute_api_etag(
                    root,
                    "/api/timeline",
                    {"date": [DAY_ISO], "days": ["7"]},
                    today=DAY,
                    program_root=root,
                )
                self.assertNotEqual(e_wal0, e_wal1)
                stale_resp = dispatch(
                    root, "GET", path, today=DAY, now=NOW, if_none_match=e_wal0
                )
                self.assertEqual(stale_resp.status, 200)
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.execute("PRAGMA journal_mode=DELETE")
                conn.commit()
            finally:
                conn.close()

    def test_days_and_timeline_auth_before_304_user_isolation_and_skip_assembly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_root(root)
            orig_scan = cockpit_api.scan_available_days
            targets = (
                ("/api/days", "list_available_days"),
                (f"/api/timeline?date={DAY_ISO}&days=7", "assemble_timeline"),
            )
            for path, fn_name in targets:
                r_boss = dispatch(root, "GET", path, today=DAY, now=NOW, user="boss")
                r_ann = dispatch(root, "GET", path, today=DAY, now=NOW, user="ann")
                etag_boss = _headers_map(r_boss)["etag"]
                etag_ann = _headers_map(r_ann)["etag"]
                self.assertNotEqual(etag_boss, etag_ann, path)
                # Cross-user ETag reuse must return 200, never 304.
                cross = dispatch(
                    root, "GET", path, today=DAY, now=NOW, if_none_match=etag_boss, user="ann"
                )
                self.assertEqual(cross.status, 200, path)

                # dispatch() calls aion.cockpit.api.scan_available_days once for /api/days
                # and passes days_scan into compute_api_etag(), skipping etag/deck fallbacks.
                with (
                    mock.patch.object(
                        cockpit_api,
                        fn_name,
                        side_effect=AssertionError(f"{fn_name} must not run on 304/401/403"),
                    ),
                    mock.patch.object(
                        cockpit_api, "scan_available_days", wraps=orig_scan
                    ) as api_scan_spy,
                    mock.patch(
                        "aion.cockpit.etag.scan_available_days", wraps=orig_scan
                    ) as etag_scan_spy,
                    mock.patch(
                        "aion.cockpit.deck.scan_available_days", wraps=orig_scan
                    ) as deck_scan_spy,
                ):
                    # 401 and 403 must run before directory scans and 304 even with a valid ETag.
                    for status_code, err in ((401, "unauthorized"), (403, "forbidden")):
                        denied = dispatch(
                            root,
                            "GET",
                            path,
                            today=DAY,
                            now=NOW,
                            if_none_match=etag_boss,
                            user="boss",
                            auth_checker=lambda code=status_code, msg=err: ApiResponse(
                                status=code, body=f'{{"error":"{msg}"}}'.encode("utf-8")
                            ),
                        )
                        self.assertEqual(denied.status, status_code, path)
                        dh = _headers_map(denied)
                        self.assertEqual(dh.get("cache-control"), "private, no-store", path)
                        self.assertIn("X-Aion-User", dh.get("vary", ""), path)
                    self.assertEqual(api_scan_spy.call_count, 0, path)
                    self.assertEqual(etag_scan_spy.call_count, 0, path)
                    self.assertEqual(deck_scan_spy.call_count, 0, path)

                    # Same user with unchanged state returns 304 without response assembly.
                    self._assert_304(root, path, etag_boss, user="boss")
                    expected_api_scans = 1 if path == "/api/days" else 0
                    self.assertEqual(api_scan_spy.call_count, expected_api_scans, path)
                    self.assertEqual(etag_scan_spy.call_count, 0, path)
                    self.assertEqual(deck_scan_spy.call_count, 0, path)

            # Verify HTTP fast 304 skips response assembly, 401/403 do not scan, and
            # /api/days scans exactly once (via etag.scan_available_days because
            # make_handler() calls compute_api_etag() without days_scan).
            def check_auth(headers: Any) -> ApiResponse | None:
                mode = headers.get("X-Test-Auth")
                if mode == "ok":
                    return None
                if mode == "forbid":
                    return ApiResponse(status=403, body=b'{"error":"forbidden"}')
                return ApiResponse(status=401, body=b'{"error":"unauthorized"}')

            handler = make_handler(root, program_root=root, auth_checker=check_auth)
            httpd = cockpit_api.CockpitServer(("127.0.0.1", 0), handler)
            port = httpd.server_address[1]
            thread = threading.Thread(
                target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
            )
            thread.start()
            try:
                for path, fn_name in targets:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request("GET", path, headers={"X-Test-Auth": "ok", "X-Aion-User": "boss"})
                        r1 = conn.getresponse()
                        r1.read()
                        self.assertEqual(r1.status, 200, path)
                        etag = str(r1.getheader("ETag"))
                    finally:
                        conn.close()

                    with (
                        mock.patch.object(
                            cockpit_api,
                            fn_name,
                            side_effect=AssertionError(f"{fn_name} must not run on 304/401/403"),
                        ),
                        mock.patch.object(
                            cockpit_api, "scan_available_days", wraps=orig_scan
                        ) as api_scan_spy,
                        mock.patch(
                            "aion.cockpit.etag.scan_available_days", wraps=orig_scan
                        ) as etag_scan_spy,
                        mock.patch(
                            "aion.cockpit.deck.scan_available_days", wraps=orig_scan
                        ) as deck_scan_spy,
                    ):
                        for mode, expected in (("", 401), ("forbid", 403)):
                            hdrs: dict[str, str] = {"X-Aion-User": "boss", "If-None-Match": etag}
                            if mode:
                                hdrs["X-Test-Auth"] = mode
                            conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                            try:
                                conn2.request("GET", path, headers=hdrs)
                                r2 = conn2.getresponse()
                                r2.read()
                                self.assertEqual(r2.status, expected, (path, mode))
                                self.assertEqual(r2.getheader("Cache-Control"), "private, no-store", path)
                                self.assertIn("X-Aion-User", r2.getheader("Vary") or "", path)
                            finally:
                                conn2.close()
                        self.assertEqual(api_scan_spy.call_count, 0, path)
                        self.assertEqual(etag_scan_spy.call_count, 0, path)
                        self.assertEqual(deck_scan_spy.call_count, 0, path)

                        conn3 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        try:
                            conn3.request(
                                "GET",
                                path,
                                headers={"X-Test-Auth": "ok", "X-Aion-User": "boss", "If-None-Match": etag},
                            )
                            r3 = conn3.getresponse()
                            body3 = r3.read()
                            self.assertEqual(r3.status, 304, path)
                            self.assertEqual(body3, b"", path)
                            self.assertEqual(r3.getheader("ETag"), etag, path)
                            self.assertEqual(r3.getheader("Cache-Control"), "private, no-store", path)
                            self.assertIn("X-Aion-User", r3.getheader("Vary") or "", path)
                        finally:
                            conn3.close()
                        expected_etag_scans = 1 if path == "/api/days" else 0
                        self.assertEqual(api_scan_spy.call_count, 0, path)
                        self.assertEqual(etag_scan_spy.call_count, expected_etag_scans, path)
                        self.assertEqual(deck_scan_spy.call_count, 0, path)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(5)


if __name__ == "__main__":
    unittest.main()
