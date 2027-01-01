"""LAN-302: OSError-safe filesystem probes and symlink/root-containment guards."""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis.backup_continuity import (  # noqa: E402
    STATUS_CHANGED,
    STATUS_PRESENT,
    STATUS_UNCHANGED,
    assess_device,
    list_backup_dates_before,
    probe_and_read_safe_backup_bytes,
)
from aion.cleanup import (  # noqa: E402
    CleanupItem,
    _apply_cleanup,
    apply_cleanup,
    collect_expired,
    iter_candidates,
    run_cleanup,
)
from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.assist_view import assemble_assist  # noqa: E402
from aion.cockpit.read_model import _seen_before  # noqa: E402
from aion.paths import (  # noqa: E402
    is_within_root,
    safe_is_dir,
    safe_is_file,
    safe_is_symlink,
)
from aion.quality.evaluator import evaluate_day  # noqa: E402

DAY = date(2026, 12, 20)
DAY_ISO = DAY.isoformat()
PREV = date(2026, 12, 19)
PREV_ISO = PREV.isoformat()
NOW = datetime(2026, 12, 20, 10, 0, 0)

_AUDITED_FILES: tuple[str, ...] = (
    "src/aion/quality/evaluator.py",
    "src/aion/cockpit/etag.py",
    "src/aion/cockpit/read_model.py",
    "src/aion/cockpit/deck.py",
    "src/aion/cockpit/backups.py",
    "src/aion/cockpit/pipeline.py",
    "src/aion/cockpit/assist_view.py",
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_symlink(
    test: unittest.TestCase, link: Path, target: Path, *, target_is_directory: bool = False
) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError) as exc:
        test.skipTest(f"symlink creation unavailable: {exc}")


@dataclass
class _BackupRecord:
    device_id: str
    backup_applicable: bool = True
    backup_present: bool = True
    backup_status: str = ""
    backup_previous_date: str | None = None
    backup_change_summary: str = ""


class TestAstProbeAudit(unittest.TestCase):
    def test_zero_unguarded_is_dir_and_is_file_probes_in_quality_and_cockpit(self) -> None:
        violations: list[str] = []

        def _visit(node: ast.AST, rel: str, in_try: bool) -> None:
            if isinstance(node, ast.Try):
                for stmt in node.body:
                    _visit(stmt, rel, True)
                for handler in node.handlers:
                    for stmt in handler.body:
                        _visit(stmt, rel, in_try)
                for stmt in node.orelse:
                    _visit(stmt, rel, in_try)
                for stmt in node.finalbody:
                    _visit(stmt, rel, in_try)
                return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("is_dir", "is_file") and not in_try:
                    violations.append(f"{rel}:L{node.lineno}:{ast.unparse(node)}")
            for child in ast.iter_child_nodes(node):
                _visit(child, rel, in_try)

        for rel in _AUDITED_FILES:
            source = (_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
            _visit(tree, rel, False)

        self.assertEqual(violations, [], f"Found unguarded filesystem probes: {violations}")


class TestSafePathHelpers(unittest.TestCase):
    def test_safe_probes_handle_normal_and_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "sub"
            folder.mkdir()
            file_path = folder / "sample.txt"
            file_path.write_text("ok", encoding="utf-8")

            self.assertTrue(safe_is_dir(folder))
            self.assertFalse(safe_is_dir(file_path))
            self.assertFalse(safe_is_dir(root / "missing"))

            self.assertTrue(safe_is_file(file_path))
            self.assertFalse(safe_is_file(folder))
            self.assertFalse(safe_is_file(root / "missing"))

            self.assertFalse(safe_is_symlink(folder))
            self.assertFalse(safe_is_symlink(file_path))

            with mock.patch.object(Path, "is_dir", side_effect=PermissionError("denied")):
                self.assertFalse(safe_is_dir(folder))
            with mock.patch.object(Path, "is_file", side_effect=PermissionError("denied")):
                self.assertFalse(safe_is_file(file_path))
            with mock.patch.object(Path, "is_symlink", side_effect=PermissionError("denied")):
                self.assertTrue(safe_is_symlink(file_path))

    def test_is_within_root_containment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "root"
            outside = base / "outside"
            nested = root / "raw" / "2026-12-20"
            nested.mkdir(parents=True)
            outside.mkdir()

            self.assertTrue(is_within_root(nested, root))
            self.assertFalse(is_within_root(root, root))
            self.assertTrue(is_within_root(root, root, allow_root=True))
            self.assertFalse(is_within_root(outside, root))
            self.assertFalse(is_within_root(root / ".." / "outside", root))

            with mock.patch.object(Path, "resolve", side_effect=OSError("stat failed")):
                self.assertFalse(is_within_root(nested, root))


class TestPermissionErrorResilience(unittest.TestCase):
    def _seed_quality_day(self, root: Path) -> None:
        _write_json(
            root / "docs" / "device-inventory.json",
            [
                {
                    "id": "dev-01",
                    "hostname": "CORE-01",
                    "management_ip": "192.0.2.10",
                    "vendor": "Huawei",
                    "model": "S12700E",
                    "device_type": "switch",
                    "role": "core",
                    "enabled": True,
                }
            ],
        )
        base = root / "data" / DAY_ISO / "dev-01"
        _write_json(
            root / "data" / DAY_ISO / "summary_basic.json",
            {
                "profile": "basic",
                "collection_date": DAY_ISO,
                "devices": [{"device_id": "dev-01", "status": "ok"}],
            },
        )
        _write_json(
            base / "meta_basic.json",
            {
                "profile": "basic",
                "collection_date": DAY_ISO,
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
        _write_json(base / "identity.json", {"hostname": "CORE-01", "model": "S12700E"})
        _write_text(root / "raw" / DAY_ISO / "dev-01" / "display_version.txt", "version-test")
        _write_json(
            root / "reports" / DAY_ISO / "analysis.json",
            {
                "date": DAY_ISO,
                "generated_at": f"{DAY_ISO} 04:01:00",
                "inventory_total": 1,
                "inspected_count": 1,
                "healthy_devices": 1,
                "healthy_rate": 100,
                "risk_level": "NORMAL",
                "inspected": [{"device_id": "dev-01", "basic_status": "ok"}],
                "risks": [],
                "parse_warnings": [],
                "alarm_lines": [],
            },
        )

    def test_evaluator_handles_permission_error_on_raw_dir_and_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_quality_day(root)

            orig_is_dir = Path.is_dir

            def deny_raw_dir(self_path: Path) -> bool:
                if "raw" in self_path.parts:
                    raise PermissionError("Access denied: raw/")
                return orig_is_dir(self_path)

            with mock.patch.object(Path, "is_dir", deny_raw_dir):
                report = evaluate_day(DAY, root=root, generated_at=NOW)
            out_dim = report["profiles"]["basic"]["dimensions"]["output_completeness"]
            self.assertEqual(out_dim["status"], "not_evaluated")
            self.assertEqual(out_dim["not_evaluated_reason"], "raw_expired")

            orig_is_file = Path.is_file

            def deny_raw_file(self_path: Path) -> bool:
                if "raw" in self_path.parts:
                    raise PermissionError("Access denied: raw file")
                return orig_is_file(self_path)

            with mock.patch.object(Path, "is_file", deny_raw_file):
                report_file = evaluate_day(DAY, root=root, generated_at=NOW)
            out_dim_file = report_file["profiles"]["basic"]["dimensions"]["output_completeness"]
            self.assertEqual(out_dim_file["raw_file_missing_count"], 1)

    def test_cockpit_endpoints_survive_permission_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_quality_day(root)
            (root / "logs").mkdir(parents=True, exist_ok=True)
            (root / "reports" / DAY_ISO / "assist").mkdir(parents=True, exist_ok=True)

            restricted = {"raw", "data", "reports", "logs", "backups", "assist"}
            orig_is_dir = Path.is_dir
            orig_is_file = Path.is_file

            def deny_dir(self_path: Path) -> bool:
                if restricted.intersection(self_path.parts):
                    raise PermissionError(f"denied dir: {self_path}")
                return orig_is_dir(self_path)

            def deny_file(self_path: Path) -> bool:
                if self_path.name == "cockpit.sqlite":
                    return orig_is_file(self_path)
                if restricted.intersection(self_path.parts):
                    raise PermissionError(f"denied file: {self_path}")
                return orig_is_file(self_path)

            with (
                mock.patch.object(Path, "is_dir", deny_dir),
                mock.patch.object(Path, "is_file", deny_file),
            ):
                for route in (
                    "/api/days",
                    f"/api/fleet?date={DAY_ISO}",
                    f"/api/quality?date={DAY_ISO}",
                    f"/api/timeline?date={DAY_ISO}&days=7",
                    "/api/backups?month=2026-12",
                    f"/api/assist?date={DAY_ISO}",
                    "/api/pipeline",
                ):
                    resp = dispatch(root, "GET", route, today=DAY, now=NOW)
                    self.assertEqual(resp.status, 200, f"{route} failed with {resp.status}")

    def test_assist_view_glob_and_read_model_iterdir_survive_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assist_dir = root / "reports" / DAY_ISO / "assist"
            assist_dir.mkdir(parents=True, exist_ok=True)
            (root / "data").mkdir(parents=True, exist_ok=True)

            with mock.patch.object(Path, "glob", side_effect=PermissionError("glob denied")):
                payload = assemble_assist(root, DAY_ISO)
            self.assertEqual(payload["config_changes"], {})

            with mock.patch.object(Path, "iterdir", side_effect=PermissionError("iterdir denied")):
                seen = _seen_before(root, None, DAY, {"dev-01"})
            self.assertEqual(seen, set())


class TestCleanupSymlinkAndContainmentGuards(unittest.TestCase):
    def test_iter_candidates_and_run_cleanup_skip_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "data_root"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()

            # 1. Symlinked target root: root/raw -> outside/raw_target
            ext_raw = outside / "raw_target"
            (ext_raw / "2020-01-01").mkdir(parents=True)
            _write_text(ext_raw / "2020-01-01" / "keep.txt", "do-not-delete")
            _make_symlink(self, root / "raw", ext_raw, target_is_directory=True)

            # 2. Symlinked dated subdirectory under data/ + valid expired sibling
            ext_day = outside / "day_target"
            ext_day.mkdir()
            _write_text(ext_day / "secret.txt", "keep")
            (root / "data" / "2020-01-02").mkdir(parents=True)
            _write_text(root / "data" / "2020-01-02" / "old.json", "{}")
            _make_symlink(self, root / "data" / "2020-01-01", ext_day, target_is_directory=True)

            # 3. Symlinked log file under logs/ + valid expired log
            ext_log = outside / "external.log"
            _write_text(ext_log, "keep-log")
            (root / "logs").mkdir(parents=True, exist_ok=True)
            _write_text(root / "logs" / "collect-2020-01-02.log", "old-log")
            _make_symlink(self, root / "logs" / "collect-2020-01-01.log", ext_log)

            self.assertEqual(list(iter_candidates(root, "raw")), [])
            data_candidates = [p.name for p, _ in iter_candidates(root, "data")]
            self.assertEqual(data_candidates, ["2020-01-02"])
            log_candidates = [p.name for p, _ in iter_candidates(root, "logs")]
            self.assertEqual(log_candidates, ["collect-2020-01-02.log"])

            retention = {"raw": 1, "data": 1, "backups": 1, "logs": 1, "reports": 1}
            expired = collect_expired(root, date_ref=DAY, retention=retention)
            self.assertEqual(
                sorted(item.path.name for item in expired),
                ["2020-01-02", "collect-2020-01-02.log"],
            )

            result = run_cleanup(root=root, date_ref=DAY, retention=retention, dry_run=False)
            self.assertEqual(result["failed"], [])
            # Valid expired entries were deleted
            self.assertFalse((root / "data" / "2020-01-02").exists())
            self.assertFalse((root / "logs" / "collect-2020-01-02.log").exists())
            # Symlink targets remain completely untouched
            self.assertTrue((ext_raw / "2020-01-01" / "keep.txt").is_file())
            self.assertTrue((ext_day / "secret.txt").is_file())
            self.assertTrue(ext_log.is_file())

    def test_apply_cleanup_refuses_symlinks_and_out_of_root_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "data_root"
            outside = base / "outside"
            (root / "data").mkdir(parents=True)
            ext_dir = outside / "2020-01-01"
            ext_dir.mkdir(parents=True)
            _write_text(ext_dir / "keep.txt", "keep")
            ext_file = outside / "collect-2020-01-01.log"
            _write_text(ext_file, "keep")

            symlink_dir = root / "data" / "2020-01-01"
            _make_symlink(self, symlink_dir, ext_dir, target_is_directory=True)

            symlink_root = root / "raw"
            _make_symlink(self, symlink_root, outside, target_is_directory=True)

            unsafe_items = [
                CleanupItem(path=ext_dir, target="data", item_date=date(2020, 1, 1), age_days=100, retain_days=1),
                CleanupItem(path=ext_file, target="logs", item_date=date(2020, 1, 1), age_days=100, retain_days=1),
                CleanupItem(path=root, target="data", item_date=date(2020, 1, 1), age_days=100, retain_days=1),
                CleanupItem(path=symlink_dir, target="data", item_date=date(2020, 1, 1), age_days=100, retain_days=1),
                CleanupItem(path=symlink_root / "2020-01-01", target="raw", item_date=date(2020, 1, 1), age_days=100, retain_days=1),
            ]

            removed = apply_cleanup(unsafe_items, root=root, dry_run=False)
            self.assertEqual(removed, [])
            removed2, failed2 = _apply_cleanup(unsafe_items, root=root, dry_run=False)
            self.assertEqual(removed2, [])
            self.assertEqual(failed2, [])
            self.assertTrue((ext_dir / "keep.txt").is_file())
            self.assertTrue(ext_file.is_file())
            self.assertTrue(root.is_dir())


class TestBackupContinuitySymlinkGuards(unittest.TestCase):
    def test_list_backup_dates_before_skips_symlinked_dirs_and_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "data_root"
            outside = base / "outside"
            outside.mkdir()
            (root / "backups" / "2026-12-18").mkdir(parents=True)
            ext_day = outside / "2026-12-19"
            ext_day.mkdir()
            _make_symlink(
                self,
                root / "backups" / "2026-12-19",
                ext_day,
                target_is_directory=True,
            )

            self.assertEqual(list_backup_dates_before(root, DAY), [date(2026, 12, 18)])

            # Symlinked backups/ root itself must return empty.
            root2 = base / "data_root_2"
            root2.mkdir()
            _make_symlink(self, root2 / "backups", root / "backups", target_is_directory=True)
            self.assertEqual(list_backup_dates_before(root2, DAY), [])
            self.assertEqual(
                probe_and_read_safe_backup_bytes(root2, date(2026, 12, 18), "dev-01"),
                ("invalid", None),
            )

    def test_assess_device_refuses_symlinked_cfg_and_symlinked_day_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "data_root"
            outside = base / "outside"
            outside.mkdir()
            ext_secret = outside / "secret.cfg"
            _write_text(ext_secret, "sysname SECRET-LEAK\n")

            # 1. Symlinked today .cfg -> refused, stays STATUS_PRESENT
            (root / "backups" / DAY_ISO).mkdir(parents=True)
            _make_symlink(self, root / "backups" / DAY_ISO / "dev-01.cfg", ext_secret)
            _write_text(root / "backups" / PREV_ISO / "dev-01.cfg", "sysname CORE-01\n")

            rec1 = _BackupRecord(device_id="dev-01")
            assess_device(rec1, day=DAY, root=root, dated_dirs=[PREV])
            self.assertEqual(rec1.backup_status, STATUS_PRESENT)
            self.assertIsNone(rec1.backup_previous_date)
            self.assertEqual(rec1.backup_change_summary, "")

            # 2. Valid today .cfg, symlinked previous .cfg -> skips symlink, uses older valid day
            (root / "backups" / DAY_ISO / "dev-01.cfg").unlink()
            _write_text(root / "backups" / DAY_ISO / "dev-01.cfg", "sysname CORE-01\n")
            (root / "backups" / PREV_ISO / "dev-01.cfg").unlink()
            _make_symlink(self, root / "backups" / PREV_ISO / "dev-01.cfg", ext_secret)
            older = date(2026, 12, 18)
            _write_text(root / "backups" / older.isoformat() / "dev-01.cfg", "sysname CORE-01\n")

            rec2 = _BackupRecord(device_id="dev-01")
            assess_device(rec2, day=DAY, root=root, dated_dirs=[PREV, older])
            self.assertEqual(rec2.backup_status, STATUS_UNCHANGED)
            self.assertEqual(rec2.backup_previous_date, older.isoformat())
            self.assertNotIn("SECRET-LEAK", rec2.backup_change_summary)

            # 3. Valid today .cfg and valid previous .cfg with semantic diff -> STATUS_CHANGED
            _write_text(
                root / "backups" / DAY_ISO / "dev-01.cfg",
                "sysname CORE-01\nvlan 100\n",
            )
            rec3 = _BackupRecord(device_id="dev-01")
            assess_device(rec3, day=DAY, root=root, dated_dirs=[older])
            self.assertEqual(rec3.backup_status, STATUS_CHANGED)
            self.assertEqual(rec3.backup_previous_date, older.isoformat())
            self.assertIn("vlan 100", rec3.backup_change_summary)


if __name__ == "__main__":
    unittest.main()
