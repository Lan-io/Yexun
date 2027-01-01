"""Tests for per-day JsonReadCache shared across load_day and evaluate_day (LAN-309)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis import analyze_day, collect_parse_warnings, load_day  # noqa: E402
from aion.quality import evaluate_day  # noqa: E402
from aion.report import generate_daily_report  # noqa: E402
from aion.report.renderer import render_html, render_markdown  # noqa: E402
from aion.storage import JsonReadCache  # noqa: E402

_DAY = date(2026, 2, 15)
_STAMP = datetime(2026, 2, 15, 3, 0, 0)
_SHARED_DEVICE_JSONS = (
    "identity.json",
    "meta_basic.json",
    "meta_standard.json",
    "resources.json",
    "alarms.json",
    "clock.json",
    "environment.json",
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(os.fspath(path))))


def _build_full_day(root: Path, day: date = _DAY, *, device_count: int = 3) -> Path:
    day_str = day.isoformat()
    inventory: list[dict[str, object]] = []
    basic_rows: list[dict[str, object]] = []
    std_rows: list[dict[str, object]] = []

    for idx in range(1, device_count + 1):
        dev_id = f"sw-{idx:02d}"
        hostname = f"SW-{idx:02d}"
        ip = f"192.0.2.{idx}"
        inventory.append(
            {
                "id": dev_id,
                "hostname": hostname,
                "management_ip": ip,
                "vendor": "Huawei",
                "model": "S5735-L",
                "role": "access",
                "device_type": "switch",
                "enabled": True,
                "tags": ["lab"],
            }
        )
        basic_rows.append(
            {
                "device_id": dev_id,
                "hostname": hostname,
                "vendor": "Huawei",
                "management_ip": ip,
                "status": "ok",
                "message": "OK",
            }
        )
        std_rows.append(
            {
                "device_id": dev_id,
                "hostname": hostname,
                "vendor": "Huawei",
                "management_ip": ip,
                "status": "ok",
                "message": "OK",
            }
        )

        dev_dir = root / "data" / day_str / dev_id
        _write_json(
            dev_dir / "identity.json",
            {
                "hostname": hostname,
                "model": "S5735-L",
                "software_version": "V200R021C00",
                "field_sources": {
                    "hostname": "device",
                    "model": "device",
                    "software_version": "device",
                },
            },
        )
        _write_json(
            dev_dir / "meta_basic.json",
            {
                "device_id": dev_id,
                "hostname": hostname,
                "vendor": "Huawei",
                "profile": "basic",
                "success": True,
                "started_at": f"{day_str} 02:00:00",
                "finished_at": f"{day_str} 02:00:10",
                "commands": [
                    {"command": "display version", "ok": True, "bytes": 120, "section": "identity"},
                    {"command": "display cpu-usage", "ok": True, "bytes": 80, "section": "resources"},
                ],
            },
        )
        _write_json(
            dev_dir / "meta_standard.json",
            {
                "device_id": dev_id,
                "hostname": hostname,
                "vendor": "Huawei",
                "profile": "standard",
                "success": True,
                "started_at": f"{day_str} 02:10:00",
                "finished_at": f"{day_str} 02:10:12",
                "commands": [
                    {"command": "display alarm active", "ok": True, "bytes": 64, "section": "alarms"},
                    {"command": "display ntp-service status", "ok": True, "bytes": 50, "section": "clock"},
                    {"command": "display temperature all", "ok": True, "bytes": 90, "section": "environment"},
                ],
            },
        )
        _write_json(
            dev_dir / "resources.json",
            {
                "cpu": {"system_cpu_usage_percent": 15.0 + idx},
                "memory": {"memory_using_percent": 32.0 + idx},
            },
        )
        _write_json(
            dev_dir / "interfaces.json",
            {"total": 24, "physical_total": 24, "up": 12, "down": 12, "items": []},
        )
        _write_json(
            dev_dir / "config_backup.json",
            {"collected": True, "bytes": 4096},
        )
        _write_json(
            dev_dir / "alarms.json",
            {
                "active_count": 0,
                "active_sample": [],
                "log_count": 0,
                "time_filter": "none",
                "recent_log_sample": [],
            },
        )
        _write_json(
            dev_dir / "clock.json",
            {"ntp_synchronized": True, "ntp_detail": "stratum 3"},
        )
        _write_json(
            dev_dir / "environment.json",
            {
                "temperature": {"count": 1, "abnormal": 0, "max_c": 38.0, "source": "display temperature all"},
                "power": {"count": 1, "abnormal": 0, "items": [{"id": "PWR1", "status": "normal"}]},
                "fans": {"count": 1, "abnormal": 0, "items": [{"id": "FAN1", "status": "normal"}]},
            },
        )
        _write_json(
            dev_dir / "parse_diagnostics_basic.json",
            {
                "profile": "basic",
                "sections": [
                    {
                        "section": "identity",
                        "status": "ok",
                        "inputs": ["display_version"],
                        "candidate_lines": 5,
                        "parsed_lines": 5,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                    {
                        "section": "resources",
                        "status": "ok",
                        "inputs": ["display_cpu_usage"],
                        "candidate_lines": 4,
                        "parsed_lines": 4,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                ],
            },
        )
        _write_json(
            dev_dir / "parse_diagnostics_standard.json",
            {
                "profile": "standard",
                "sections": [
                    {
                        "section": "alarms",
                        "status": "ok",
                        "inputs": ["display_alarm_active"],
                        "candidate_lines": 2,
                        "parsed_lines": 2,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": ["empty_confirmed"],
                    },
                    {
                        "section": "clock",
                        "status": "ok",
                        "inputs": ["display_ntp_service_status"],
                        "candidate_lines": 2,
                        "parsed_lines": 2,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                    {
                        "section": "environment",
                        "status": "ok",
                        "inputs": ["display_temperature_all"],
                        "candidate_lines": 3,
                        "parsed_lines": 3,
                        "unknown_lines": 0,
                        "unknown_tokens": [],
                        "fallback_fields": [],
                        "notes": [],
                    },
                ],
            },
        )

    _write_json(root / "docs" / "device-inventory.json", inventory)
    _write_json(
        root / "data" / day_str / "summary_basic.json",
        {
            "profile": "basic",
            "eligible_count": device_count,
            "succeeded_count": device_count,
            "failed_count": 0,
            "skipped_count": 0,
            "started_at": f"{day_str} 02:00:00",
            "finished_at": f"{day_str} 02:01:00",
            "devices": basic_rows,
        },
    )
    _write_json(
        root / "data" / day_str / "summary_standard.json",
        {
            "profile": "standard",
            "eligible_count": device_count,
            "succeeded_count": device_count,
            "failed_count": 0,
            "skipped_count": 0,
            "started_at": f"{day_str} 02:10:00",
            "finished_at": f"{day_str} 02:11:00",
            "devices": std_rows,
        },
    )
    return root / "data" / day_str


class JsonReadCacheUnitTests(unittest.TestCase):
    def test_caches_ok_missing_json_error_os_error_and_normalized_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ok_path = root / "ok.json"
            bad_json = root / "corrupt.json"
            bad_utf8 = root / "bad_utf8.json"
            missing = root / "missing.json"
            subdir = root / "dir.json"
            subdir.mkdir()

            _write_json(ok_path, {"a": 1})
            bad_json.write_text("{not valid json", encoding="utf-8")
            bad_utf8.write_bytes(b"\xff\xfe\x00")

            cache = JsonReadCache()
            orig_open = Path.open
            opens: Counter[str] = Counter()

            def counted_open(path_self: Path, *args: object, **kwargs: object):
                opens[_norm(path_self)] += 1
                return orig_open(path_self, *args, **kwargs)  # type: ignore[arg-type]

            with patch.object(Path, "open", counted_open):
                r1 = cache.read_json(ok_path)
                alt_ok = root / "dir.json" / ".." / "ok.json"
                r2 = cache.read_json(alt_ok)
                self.assertEqual(r1.status, "ok")
                self.assertTrue(r1.exists)
                self.assertEqual(r1.data, {"a": 1})
                self.assertIs(r1, r2)
                self.assertEqual(opens[_norm(ok_path)], 1)
                self.assertTrue(cache.cached_is_file(ok_path))
                self.assertTrue(cache.is_file(alt_ok))

                c1 = cache.read_json(bad_json)
                c2 = cache.read_json(bad_json)
                self.assertEqual(c1.status, "json_error")
                self.assertTrue(c1.exists)
                self.assertIsNone(c1.data)
                self.assertIs(c1, c2)
                self.assertEqual(opens[_norm(bad_json)], 1)

                u1 = cache.read_json(bad_utf8)
                u2 = cache.read_json(bad_utf8)
                self.assertEqual(u1.status, "os_error")
                self.assertTrue(u1.exists)
                self.assertIsNone(u1.data)
                self.assertIs(u1, u2)
                self.assertEqual(opens[_norm(bad_utf8)], 1)

                m1 = cache.read_json(missing)
                m2 = cache.read_json(missing)
                self.assertEqual(m1.status, "missing")
                self.assertFalse(m1.exists)
                self.assertIsNone(m1.data)
                self.assertIs(m1, m2)
                self.assertEqual(opens[_norm(missing)], 1)
                self.assertFalse(cache.is_file(missing))

                d1 = cache.read_json(subdir)
                self.assertEqual(d1.status, "missing")
                self.assertFalse(d1.exists)
                self.assertTrue(cache.is_dir(subdir))
                self.assertTrue(cache.safe_is_dir(subdir))
                self.assertTrue(cache.safe_is_file(ok_path))
                self.assertFalse(cache.safe_is_file(missing))

            err_cache = JsonReadCache()
            with patch.object(Path, "is_file", side_effect=PermissionError("denied")):
                self.assertFalse(err_cache.safe_is_file(ok_path))
            with patch.object(Path, "is_dir", side_effect=PermissionError("denied")):
                self.assertFalse(err_cache.safe_is_dir(subdir))


class SharedCacheRegressionTests(unittest.TestCase):
    def test_generate_daily_report_opens_shared_json_files_at_most_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_dir = _build_full_day(root, _DAY, device_count=4)
            orig_open = Path.open
            read_opens: Counter[str] = Counter()

            def tracked_open(path_self: Path, mode: str = "r", *args: object, **kwargs: object):
                if "r" in mode:
                    read_opens[_norm(path_self)] += 1
                return orig_open(path_self, mode, *args, **kwargs)  # type: ignore[arg-type]

            with patch.object(Path, "open", tracked_open):
                outputs = generate_daily_report(
                    _DAY,
                    root=root,
                    generated_at=_STAMP,
                    settings={},
                )

            self.assertTrue(outputs.analysis.is_file())
            self.assertTrue(outputs.html.is_file())
            self.assertIsNotNone(outputs.quality)
            assert outputs.quality is not None
            self.assertTrue(outputs.quality.is_file())

            # Inventory & profile summaries opened exactly once.
            self.assertEqual(read_opens[_norm(root / "docs" / "device-inventory.json")], 1)
            self.assertEqual(read_opens[_norm(day_dir / "summary_basic.json")], 1)
            self.assertEqual(read_opens[_norm(day_dir / "summary_standard.json")], 1)

            # Shared per-device JSON files opened at most once each.
            for idx in range(1, 5):
                dev_dir = day_dir / f"sw-{idx:02d}"
                for fname in _SHARED_DEVICE_JSONS:
                    fpath = dev_dir / fname
                    self.assertLessEqual(
                        read_opens[_norm(fpath)],
                        1,
                        f"{fpath} opened {read_opens[_norm(fpath)]} times during generate_daily_report",
                    )
                    self.assertEqual(
                        read_opens[_norm(fpath)],
                        1,
                        f"expected {fpath} to be read once",
                    )

    def test_generate_daily_report_no_summary_opens_meta_only_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_dir = _build_full_day(root, _DAY, device_count=2)
            (day_dir / "summary_basic.json").unlink()
            (day_dir / "summary_standard.json").unlink()

            orig_open = Path.open
            read_opens: Counter[str] = Counter()

            def tracked_open(path_self: Path, mode: str = "r", *args: object, **kwargs: object):
                if "r" in mode:
                    read_opens[_norm(path_self)] += 1
                return orig_open(path_self, mode, *args, **kwargs)  # type: ignore[arg-type]

            with patch.object(Path, "open", tracked_open):
                generate_daily_report(_DAY, root=root, generated_at=_STAMP, settings={})

            for idx in range(1, 3):
                dev_dir = day_dir / f"sw-{idx:02d}"
                self.assertEqual(read_opens[_norm(dev_dir / "meta_basic.json")], 1)
                self.assertEqual(read_opens[_norm(dev_dir / "meta_standard.json")], 1)

    def test_outputs_are_byte_for_byte_identical_with_and_without_read_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _build_full_day(root, _DAY, device_count=3)

            snap_uncached = load_day(_DAY, root=root, program_root=root)
            analysis_uncached = analyze_day(snap_uncached, generated_at=_STAMP)
            analysis_uncached.setdefault("parse_warnings", collect_parse_warnings(snap_uncached))
            quality_uncached = evaluate_day(
                _DAY, root=root, program_root=root, generated_at=_STAMP
            )

            cache = JsonReadCache()
            snap_cached = load_day(
                _DAY, root=root, program_root=root, read_cache=cache
            )
            analysis_cached = analyze_day(snap_cached, generated_at=_STAMP)
            analysis_cached.setdefault("parse_warnings", collect_parse_warnings(snap_cached))
            quality_cached = evaluate_day(
                _DAY,
                root=root,
                program_root=root,
                generated_at=_STAMP,
                read_cache=cache,
            )

            self.assertEqual(
                json.dumps(analysis_uncached, ensure_ascii=False, indent=2),
                json.dumps(analysis_cached, ensure_ascii=False, indent=2),
            )
            self.assertEqual(
                render_html(analysis_uncached),
                render_html(analysis_cached),
            )
            self.assertEqual(
                render_markdown(analysis_uncached),
                render_markdown(analysis_cached),
            )
            self.assertEqual(
                json.dumps(quality_uncached, ensure_ascii=False, indent=2),
                json.dumps(quality_cached, ensure_ascii=False, indent=2),
            )

    def test_missing_corrupt_non_object_and_utf8_errors_match_with_and_without_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_dir = _build_full_day(root, _DAY, device_count=4)

            # sw-01: missing resources.json and alarms.json
            (day_dir / "sw-01" / "resources.json").unlink()
            (day_dir / "sw-01" / "alarms.json").unlink()
            # sw-02: corrupt JSON in meta_basic.json and identity.json
            (day_dir / "sw-02" / "meta_basic.json").write_text("{corrupt", encoding="utf-8")
            (day_dir / "sw-02" / "identity.json").write_text("{corrupt", encoding="utf-8")
            # sw-03: non-object JSON in meta_standard.json and clock.json
            _write_json(day_dir / "sw-03" / "meta_standard.json", ["not", "an", "object"])
            _write_json(day_dir / "sw-03" / "clock.json", ["also", "list"])
            # sw-04: invalid UTF-8 in environment.json
            (day_dir / "sw-04" / "environment.json").write_bytes(b"\xff\xfe\x00")

            snap_no_cache = load_day(_DAY, root=root, program_root=root)
            warnings_no_cache = collect_parse_warnings(snap_no_cache)
            quality_no_cache = evaluate_day(
                _DAY, root=root, program_root=root, generated_at=_STAMP
            )

            cache = JsonReadCache()
            snap_cached = load_day(
                _DAY, root=root, program_root=root, read_cache=cache
            )
            warnings_cached = collect_parse_warnings(snap_cached)
            quality_cached = evaluate_day(
                _DAY,
                root=root,
                program_root=root,
                generated_at=_STAMP,
                read_cache=cache,
            )

            self.assertEqual(warnings_no_cache, warnings_cached)
            self.assertGreater(len(warnings_cached), 0)
            self.assertEqual(quality_no_cache, quality_cached)

    def test_demo_root_inventory_isolation_and_invalid_inventory_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            demo_root = base / "demo"
            prog_root = base / "program"

            # Program root has an inventory; demo root has DEMO_MANIFEST.json and NO inventory.
            _write_json(
                prog_root / "config" / "device-inventory.json",
                [
                    {
                        "id": "prod-only-01",
                        "hostname": "PROD-01",
                        "management_ip": "192.0.2.99",
                        "vendor": "Huawei",
                        "enabled": True,
                    }
                ],
            )
            _write_json(demo_root / "DEMO_MANIFEST.json", {"dataset": "demo", "sanitized": True})
            day_dir = demo_root / "data" / _DAY.isoformat()
            _write_json(day_dir / "demo-01" / "identity.json", {"hostname": "DEMO-01"})

            q_no_cache = evaluate_day(
                _DAY, root=demo_root, program_root=prog_root, generated_at=_STAMP
            )
            cache = JsonReadCache()
            load_day(_DAY, root=demo_root, program_root=prog_root, read_cache=cache)
            q_cached = evaluate_day(
                _DAY,
                root=demo_root,
                program_root=prog_root,
                generated_at=_STAMP,
                read_cache=cache,
            )
            self.assertEqual(q_no_cache, q_cached)
            device_ids = {row["device_id"] for row in q_cached["devices"]}
            self.assertNotIn("prod-only-01", device_ids)
            self.assertIn("demo-01", device_ids)

            # Invalid inventory (duplicate case-folded IDs, non-bool enabled, bad ID)
            for bad_inv in (
                [{"id": "dev-1", "enabled": True}, {"id": "DEV-1", "enabled": True}],
                [{"id": "dev-1", "enabled": "yes"}],
                [{"id": "../bad", "enabled": True}],
                {"not": "a list"},
            ):
                inv_root = base / f"inv_{abs(hash(json.dumps(bad_inv, sort_keys=True)))}"
                _write_json(inv_root / "config" / "device-inventory.json", bad_inv)
                _write_json(
                    inv_root / "data" / _DAY.isoformat() / "dev-1" / "identity.json",
                    {"hostname": "DEV-1"},
                )
                q_plain = evaluate_day(
                    _DAY, root=inv_root, program_root=inv_root, generated_at=_STAMP
                )
                c = JsonReadCache()
                load_day(_DAY, root=inv_root, program_root=inv_root, read_cache=c)
                q_with_cache = evaluate_day(
                    _DAY,
                    root=inv_root,
                    program_root=inv_root,
                    generated_at=_STAMP,
                    read_cache=c,
                )
                self.assertEqual(q_plain, q_with_cache)

    def test_cache_does_not_persist_across_generate_daily_report_runs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_dir = _build_full_day(root, _DAY, device_count=1)

            out1 = generate_daily_report(_DAY, root=root, generated_at=_STAMP, settings={})
            a1 = json.loads(out1.analysis.read_text(encoding="utf-8"))
            self.assertEqual(a1["top_cpu"][0]["value"], 16.0)

            # Mutate resources.json on disk and run again; fresh per-run cache must see it.
            _write_json(
                day_dir / "sw-01" / "resources.json",
                {
                    "cpu": {"system_cpu_usage_percent": 88.0},
                    "memory": {"memory_using_percent": 33.0},
                },
            )
            out2 = generate_daily_report(_DAY, root=root, generated_at=_STAMP, settings={})
            a2 = json.loads(out2.analysis.read_text(encoding="utf-8"))
            self.assertEqual(a2["top_cpu"][0]["value"], 88.0)


if __name__ == "__main__":
    unittest.main()
