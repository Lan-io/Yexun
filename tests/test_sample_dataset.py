"""LAN-178: sample data root replayed from tests/fixtures."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.deck import dataset_info  # noqa: E402
from aion.collect import _PROFILE_SPECS  # noqa: E402  # pyright: ignore[reportPrivateUsage]
from aion.demo.sample import (  # noqa: E402
    CONFIG_PLACEHOLDER,
    FIXTURES_DIR,
    SAMPLE_DEVICES,
    FixtureReplayClient,
    SampleError,
    _ReplayContext,  # pyright: ignore[reportPrivateUsage]
    build_sample_dataset,
    main,
)
from aion.paths import DEMO_MANIFEST, command_to_filename  # noqa: E402
from aion.ssh.client import SSHError  # noqa: E402

_TODAY = date(2026, 8, 20)


class TestSampleFixtures(unittest.TestCase):
    def test_every_required_basic_command_has_a_fixture(self) -> None:
        spec = _PROFILE_SPECS["basic"]
        for device in SAMPLE_DEVICES:
            commands = spec.get_commands(
                device.vendor, device_type=device.device_type, model=device.model, software=None
            )
            for item in commands:
                if not item.required or item.name == "current_configuration":
                    continue
                path = FIXTURES_DIR / device.fixture / command_to_filename(item.command)
                self.assertTrue(path.is_file(), f"{device.device_id}: {path}")

    def test_sample_addresses_are_documentation_range(self) -> None:
        for device in SAMPLE_DEVICES:
            self.assertTrue(device.management_ip.startswith("192.0.2."), device.management_ip)
            self.assertTrue(device.hostname.startswith("sample-"), device.hostname)


class TestReplayClient(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        device = SAMPLE_DEVICES[0]
        FixtureReplayClient.context = _ReplayContext(
            day=_TODAY, root=self.root, fixtures=FIXTURES_DIR, devices={device.management_ip: device}
        )
        self.addCleanup(setattr, FixtureReplayClient, "context", None)
        self.client = FixtureReplayClient(host=device.management_ip)

    def test_basic_command_returns_the_fixture(self) -> None:
        expected = (FIXTURES_DIR / SAMPLE_DEVICES[0].fixture / "display_version.txt").read_text(encoding="utf-8")
        self.assertEqual(self.client.run("display version"), expected)

    def test_standard_command_returns_the_named_fixture(self) -> None:
        expected = (FIXTURES_DIR / f"{SAMPLE_DEVICES[0].fixture}_standard" / "fan.txt").read_text(encoding="utf-8")
        self.assertEqual(self.client.run("display fan"), expected)

    def test_configuration_is_a_placeholder(self) -> None:
        self.assertEqual(self.client.run("display current-configuration"), CONFIG_PLACEHOLDER)

    def test_command_without_fixture_fails(self) -> None:
        with self.assertRaises(SSHError):
            self.client.run("display css status")

    def test_unknown_host_is_refused(self) -> None:
        with self.assertRaises(SSHError):
            FixtureReplayClient(host="10.0.0.1")


class TestBuildSampleDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp())
        cls.out = cls.tmp / "sample"
        cls.report = build_sample_dataset(cls.out, days=2, today=_TODAY)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_report(self) -> None:
        self.assertEqual(self.report.days, ["2026-08-19", "2026-08-20"])
        self.assertEqual(self.report.device_count, len(SAMPLE_DEVICES))
        self.assertEqual(self.report.failed_devices, [])

    def test_manifest_marks_sample_data(self) -> None:
        manifest = json.loads((self.out / DEMO_MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["dataset"], "sample")
        self.assertFalse(manifest["sanitized"])
        self.assertTrue(manifest["synthetic"])
        self.assertEqual(manifest["last_day"], "2026-08-20")
        info = dataset_info(self.out)
        self.assertEqual(info["mode"], "demo")
        self.assertEqual(info["kind"], "sample")

    def test_inventory_is_the_sample(self) -> None:
        rows = json.loads((self.out / "docs" / "device-inventory.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in rows], [d.device_id for d in SAMPLE_DEVICES])

    def test_collection_files_are_written_by_the_collector(self) -> None:
        for day in self.report.days:
            for device in SAMPLE_DEVICES:
                data = self.out / "data" / day / device.device_id
                meta = json.loads((data / "meta_basic.json").read_text(encoding="utf-8"))
                self.assertTrue(meta["success"], f"{day} {device.device_id}")
                self.assertTrue((data / "identity.json").is_file())
                self.assertTrue((data / "meta_standard.json").is_file())
                backup = self.out / "backups" / day / f"{device.device_id}.cfg"
                self.assertEqual(backup.read_text(encoding="utf-8"), CONFIG_PLACEHOLDER)
            self.assertTrue((self.out / "data" / day / "summary_basic.json").is_file())

    def test_reports_and_index(self) -> None:
        for day in self.report.days:
            reports = self.out / "reports" / day
            for name in ("analysis.json", "daily_inspection.html", "registration.xlsx"):
                self.assertTrue((reports / name).is_file(), f"{day}/{name}")
            analysis = json.loads((reports / "analysis.json").read_text(encoding="utf-8"))
            self.assertEqual(analysis["inspected_count"], len(SAMPLE_DEVICES))
        conn = sqlite3.connect(self.out / "data" / "cockpit.sqlite")
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
        self.assertTrue(tables)

    def test_missing_fixture_is_reported_not_hidden(self) -> None:
        meta = json.loads(
            (self.out / "data" / "2026-08-20" / "dev-01" / "meta_standard.json").read_text(encoding="utf-8")
        )
        failed = {c["name"]: c.get("error", "") for c in meta["commands"] if not c["ok"]}
        self.assertIn("css_status", failed)
        self.assertIn("no fixture", failed["css_status"])


class TestSampleArguments(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_non_empty_out_is_refused(self) -> None:
        (self.tmp / "keep.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(SampleError):
            build_sample_dataset(self.tmp, days=1, today=_TODAY)
        self.assertEqual(main(["--out", str(self.tmp)]), 2)
        self.assertTrue((self.tmp / "keep.txt").is_file())

    def test_days_out_of_range(self) -> None:
        self.assertEqual(main(["--out", str(self.tmp / "a"), "--days", "0"]), 2)
        self.assertEqual(main(["--out", str(self.tmp / "a"), "--days", "32"]), 2)
        self.assertFalse((self.tmp / "a").exists())

    def test_sanitized_manifest_kind_defaults_to_demo(self) -> None:
        (self.tmp / DEMO_MANIFEST).write_text(json.dumps({"sanitized": True}), encoding="utf-8")
        self.assertEqual(dataset_info(self.tmp)["kind"], "demo")


if __name__ == "__main__":
    unittest.main()
