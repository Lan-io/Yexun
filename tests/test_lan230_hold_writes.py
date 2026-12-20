"""Administrators change the hold list from the cockpit (LAN-230).

Writes go to ``config/holds/risk-holds.yaml``. ``config/risk-holds.yaml`` is read
only when the new file is absent, and it is not deleted. A file that does not
parse, or that still needs a person, is left byte for byte.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import urlencode

import yaml

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
_TESTS = _ROOT / "tests"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

from aion.auth import passwords, service  # noqa: E402
from aion.auth.store import Store  # noqa: E402
from aion.cockpit.holds import (  # noqa: E402
    HOLDS_REL,
    LEGACY_HOLDS_REL,
    _REPLACE_RETRIES,
    _has_comment,
    apply_hold,
    catalog_holds,
    inventory_device_ids,
    latest_review_day,
    parse_holds,
)

BOSS_PW = "correct-horse-9"
ANN_PW = "battery-staple-7"
TODAY = date.today()
UNTIL = TODAY + timedelta(days=26)
LATER = TODAY + timedelta(days=40)
YEAR_AGO = TODAY - timedelta(days=10)
BROKEN = ["holds: [", "- a\n- b\n", "holds: 3\n", "holds:\n  - since: 2026-02-30\n"]


def _ready(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    (root / "config").mkdir(parents=True)
    (root / "config" / "device-inventory.json").write_text(
        json.dumps([{"id": "dev-01", "hostname": "core-1"}]), encoding="utf-8"
    )
    return root


def _row(value: dict[str, str] | None) -> dict[str, str]:
    assert value is not None
    return value


def _suspend(root: Path, **over: Any):
    return apply_hold(
        root,
        action=over.get("action", "suspend"),
        device_id=over.get("device_id", "dev-01"),
        code=over.get("code", "env_fan_fault"),
        program_root=over.get("program_root"),
        known_devices=over.get("known_devices", {"dev-01"}),
        reason=over.get("reason", "等备件"),
        note=over.get("note", "风扇模块已下单"),
        since=over.get("since", YEAR_AGO),
        until=over.get("until", UNTIL),
        by=over.get("by", "boss"),
        today=over.get("today", TODAY),
    )


def _file(root: Path) -> Path:
    path = root / HOLDS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _row_text(since: date, until: date, device: str = "dev-01", code: str = "env_fan_fault", reason: str = "等备件", note: str = "", by: str = "boss") -> str:
    return (
        "holds:\n"
        f"  - device_id: {device}\n"
        f"    code: {code}\n"
        f"    reason: {reason}\n"
        f"    note: {note}\n"
        f"    since: {since.isoformat()}\n"
        f"    until: {until.isoformat()}\n"
        f"    by: {by}\n"
    )


class WriterTests(unittest.TestCase):
    def test_create_then_edit_then_restore(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        created = _suspend(root)
        self.assertEqual(created.status, 200)
        self.assertEqual(created.kind, "hold_created")
        self.assertIsNone(created.before)
        self.assertEqual(_row(created.after)["by"], "boss")
        self.assertEqual(_row(created.after)["since"], TODAY.isoformat())
        path = _file(root)
        self.assertEqual(path.relative_to(root).as_posix(), "config/holds/risk-holds.yaml")
        self.assertEqual(list(path.parent.glob("risk-holds.yaml.bak*")), [])
        text = path.read_text(encoding="utf-8")
        self.assertIn("等备件", text)
        self.assertFalse(any(line.lstrip().startswith("#") for line in text.splitlines()))
        self.assertRegex(text, rf"(?m)^    since: {TODAY.isoformat()}$")
        self.assertIn("\n  - device_id: dev-01\n    code: env_fan_fault\n", text)
        holds, errors = parse_holds(yaml.safe_load(text))
        self.assertEqual(errors, [])
        self.assertEqual(holds[0].note, "风扇模块已下单")

        updated = apply_hold(
            root, action="update", device_id="dev-01", code="env_fan_fault", note="改期\n到货", until=LATER, by="other", today=TODAY
        )
        self.assertEqual((updated.status, updated.kind), (200, "hold_updated"))
        after = _row(updated.after)
        self.assertEqual(after["reason"], "等备件")
        self.assertEqual(after["since"], TODAY.isoformat())
        self.assertEqual(after["by"], "boss")
        self.assertEqual(after["note"], "改期 到货")
        self.assertEqual(len(list(path.parent.glob("risk-holds.yaml.bak*"))), 1)
        backup = next(path.parent.glob("risk-holds.yaml.bak*"))
        again, backup_errors = parse_holds(yaml.safe_load(backup.read_text(encoding="utf-8")))
        self.assertEqual(backup_errors, [])
        self.assertEqual(again[0].until, UNTIL)

        listed = catalog_holds(root, TODAY)
        self.assertEqual(listed["damaged"], False)
        self.assertEqual(listed["items"][0]["hostname"], "core-1")
        self.assertEqual(listed["items"][0]["state"], "active")

        restored = apply_hold(root, action="restore", device_id="dev-01", code="env_fan_fault", today=TODAY)
        self.assertEqual(restored.kind, "hold_restored")
        self.assertIsNone(restored.after)
        empty, empty_errors = parse_holds(yaml.safe_load(path.read_text(encoding="utf-8")))
        self.assertEqual((empty, empty_errors), ([], []))
        self.assertIn("holds: []", path.read_text(encoding="utf-8"))

    def test_second_suspend_of_the_same_key_updates(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        _suspend(root, reason="已报修", until=TODAY + timedelta(days=1))
        again = _suspend(root, reason="接受风险", note="继续观察")
        self.assertEqual(again.kind, "hold_updated")
        self.assertEqual(_row(again.before)["reason"], "已报修")
        self.assertEqual(_row(again.after)["reason"], "接受风险")
        holds, errors = parse_holds(yaml.safe_load(_file(root).read_text(encoding="utf-8")))
        self.assertEqual(errors, [])
        self.assertEqual(len(holds), 1)

    def test_refuses_a_bad_request_without_writing(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        cases = [
            dict(reason="待备件"),
            dict(until=TODAY),
            dict(until=latest_review_day(TODAY) + timedelta(days=1)),
            dict(device_id="missing"),
            dict(note="x" * 201),
            dict(note="有\t制表符"),
            dict(code="风扇"),
            dict(known_devices=set()),
        ]
        for over in cases:
            changed = _suspend(root, **over)
            self.assertEqual(changed.status, 400, over)
            self.assertEqual(changed.kind, "")
            if "\t" in str(over.get("note", "")):
                self.assertIn("备注", changed.body["message"])
                self.assertIn("制表符", changed.body["message"])
            self.assertFalse(_file(root).exists(), over)
        missing = apply_hold(root, action="update", device_id="dev-01", code="env_fan_fault", note="", until=UNTIL, today=TODAY)
        self.assertEqual(missing.status, 404)
        self.assertFalse(_file(root).exists())

    def test_failed_replace_leaves_the_original(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        self.assertEqual(_suspend(root).status, 200)
        path = _file(root)
        before = path.read_bytes()
        with mock.patch("aion.cockpit.holds.os.replace", side_effect=OSError("full")):
            changed = apply_hold(
                root, action="update", device_id="dev-01", code="env_fan_fault", note="不会写上", until=LATER, today=TODAY
            )
        self.assertEqual(changed.status, 503)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(path.parent.glob(".risk-holds.*.tmp")), [])

    def test_a_damaged_file_is_not_replaced(self) -> None:
        for text in BROKEN:
            root = _ready(Path(tempfile.mkdtemp()))
            self.addCleanup(lambda folder=root: shutil.rmtree(folder.parent, ignore_errors=True))
            path = _file(root)
            path.write_text(text, encoding="utf-8")
            changed = _suspend(root)
            self.assertEqual(changed.status, 409, text)
            self.assertEqual(changed.body["error"], "damaged")
            self.assertTrue(changed.body["errors"])
            self.assertEqual(path.read_text(encoding="utf-8"), text)
            self.assertEqual(list(path.parent.glob("risk-holds.yaml.bak*")), [])
            listed = catalog_holds(root, TODAY)
            self.assertTrue(listed["damaged"])
            self.assertEqual(listed["items"], [])

    def test_a_legacy_row_can_be_edited_and_still_parses(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        _file(root).write_text(_row_text(YEAR_AGO, UNTIL, reason="待备件", note="手改", by="值班"), encoding="utf-8")
        changed = apply_hold(
            root, action="update", device_id="dev-01", code="env_fan_fault", note="仍是手改原因", until=LATER, by="boss", today=TODAY
        )
        self.assertEqual(changed.status, 200)
        self.assertEqual(_row(changed.after)["reason"], "待备件")
        holds, errors = parse_holds(yaml.safe_load(_file(root).read_text(encoding="utf-8")))
        self.assertEqual(errors, [])
        self.assertEqual((holds[0].reason, holds[0].by), ("待备件", "值班"))

    def test_unknown_device_row_is_kept_when_another_row_changes(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        _file(root).write_text(
            _row_text(YEAR_AGO, UNTIL) + _row_text(YEAR_AGO, UNTIL, device="gone-1", code="cpu_high", reason="待割接", by="值班").split("holds:\n", 1)[1],
            encoding="utf-8",
        )
        changed = apply_hold(root, action="restore", device_id="dev-01", code="env_fan_fault", known_devices={"dev-01"}, today=TODAY)
        self.assertEqual(changed.status, 200)
        holds, errors = parse_holds(yaml.safe_load(_file(root).read_text(encoding="utf-8")))
        self.assertEqual(errors, [])
        self.assertEqual([h.device_id for h in holds], ["gone-1"])
        listed = catalog_holds(root, TODAY, known_devices={"dev-01"})
        self.assertFalse(listed["damaged"])
        self.assertEqual(listed["items"][0]["device_id"], "gone-1")
        self.assertTrue(any("清单" in item for item in listed["errors"]))

    @unittest.skipIf(sys.platform == "win32", "creating a symlink needs extra privileges")
    def test_a_symlink_is_not_followed(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        real = root / "config" / "other.yaml"
        real.write_text("keep\n", encoding="utf-8")
        _file(root).symlink_to(real)
        changed = _suspend(root)
        self.assertEqual(changed.status, 409)
        self.assertEqual(real.read_text(encoding="utf-8"), "keep\n")

    def test_a_demo_root_does_not_touch_the_program_file(self) -> None:
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))
        program, data = base / "program", base / "data"
        (program / HOLDS_REL).parent.mkdir(parents=True)
        data.mkdir()
        (data / "DEMO_MANIFEST.json").write_text("{}\n", encoding="utf-8")
        original = "holds: []\n"
        (program / HOLDS_REL).write_text(original, encoding="utf-8")
        changed = _suspend(data, program_root=program)
        self.assertEqual(changed.status, 200)
        self.assertEqual((program / HOLDS_REL).read_text(encoding="utf-8"), original)
        self.assertTrue((data / HOLDS_REL).is_file())
        self.assertFalse((data / HOLDS_REL).is_symlink())

    def test_hold_list_path_is_config_holds_and_the_old_file_stays(self) -> None:
        self.assertEqual(HOLDS_REL.as_posix(), "config/holds/risk-holds.yaml")
        self.assertEqual(LEGACY_HOLDS_REL.as_posix(), "config/risk-holds.yaml")
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        legacy = root / LEGACY_HOLDS_REL
        original = _row_text(YEAR_AGO, UNTIL, note="旧文件", by="值班")
        legacy.write_text(original, encoding="utf-8")
        changed = _suspend(root, note="订单 #12")
        self.assertEqual(changed.status, 200)
        self.assertEqual(legacy.read_text(encoding="utf-8"), original)
        text = _file(root).read_text(encoding="utf-8")
        self.assertIn("note: '订单 #12'", text)
        self.assertIn("\n  - device_id: dev-01\n    code: env_fan_fault\n", text)
        self.assertRegex(text, rf"(?m)^    since: {TODAY.isoformat()}$")
        self.assertFalse(any(line.lstrip().startswith("#") for line in text.splitlines()))
        self.assertEqual(list(legacy.parent.glob("risk-holds.yaml.bak*")), [])
        self.assertEqual(list(_file(root).parent.glob("risk-holds.yaml.bak*")), [])
        self.assertEqual(list(legacy.parent.glob(".risk-holds.*.tmp")), [])
        again = apply_hold(
            root, action="update", device_id="dev-01", code="env_fan_fault", note="仍是备注", until=LATER, today=TODAY
        )
        self.assertEqual(again.status, 200)
        self.assertEqual(legacy.read_text(encoding="utf-8"), original)
        self.assertEqual(len(list(_file(root).parent.glob("risk-holds.yaml.bak*"))), 1)

    def test_a_new_file_wins_over_a_later_old_file(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        self.assertEqual(_suspend(root, note="新的").status, 200)
        legacy = root / LEGACY_HOLDS_REL
        legacy.write_text("holds: []\n", encoding="utf-8")
        listed = catalog_holds(root, TODAY, known_devices={"dev-01"})
        self.assertEqual(listed["items"][0]["note"], "新的")
        self.assertTrue(listed["legacy_retired"])
        self.assertEqual(legacy.read_text(encoding="utf-8"), "holds: []\n")

    def test_a_hash_inside_a_note_does_not_block_the_next_save(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        first = _suspend(root, note="机柜#3 端口")
        self.assertEqual(first.status, 200)
        text = _file(root).read_text(encoding="utf-8")
        self.assertIn("note: 机柜#3 端口\n", text)
        second = _suspend(root, code="cpu_high", note="另一条")
        self.assertEqual(second.status, 200)
        holds, errors = parse_holds(yaml.safe_load(_file(root).read_text(encoding="utf-8")))
        self.assertEqual(errors, [])
        self.assertEqual({item.code: item.note for item in holds}, {"env_fan_fault": "机柜#3 端口", "cpu_high": "另一条"})

    def test_yaml_comments_are_only_a_hash_after_space_outside_quotes(self) -> None:
        self.assertFalse(_has_comment("note: 机柜#3 端口\n"))
        self.assertFalse(_has_comment("note: '订单 #12'\n"))
        self.assertFalse(_has_comment('note: "机柜 #3"\n'))
        self.assertFalse(_has_comment("note: 'it''s # still'\n"))
        self.assertTrue(_has_comment("note: it's ok # 备注\n"))
        self.assertTrue(_has_comment("# 行首\nholds: []\n"))
        self.assertTrue(_has_comment("holds:\n  # 缩进\n"))
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        path = _file(root)
        original = _row_text(YEAR_AGO, UNTIL, note="it's ok # 备注")
        path.write_text(original, encoding="utf-8")
        blocked = _suspend(root)
        self.assertEqual(blocked.status, 409)
        self.assertIn("注释", blocked.body["errors"][0])
        self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_comments_in_the_old_file_do_not_block_the_first_save(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        legacy = root / LEGACY_HOLDS_REL
        original = "# 样例。网页保存的文件不能有注释。\n" + _row_text(YEAR_AGO, UNTIL, note="旧备注", by="值班")
        legacy.write_text(original, encoding="utf-8")
        self.assertFalse(catalog_holds(root, TODAY)["legacy_retired"])
        changed = _suspend(root, note="新的")
        self.assertEqual(changed.status, 200)
        self.assertEqual(legacy.read_text(encoding="utf-8"), original)
        written = _file(root).read_text(encoding="utf-8")
        self.assertNotIn("#", written)
        self.assertIn("新的", written)
        listed = catalog_holds(root, TODAY, known_devices={"dev-01"})
        self.assertTrue(listed["legacy_retired"])
        self.assertFalse(listed["damaged"])

        commented = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(commented.parent, ignore_errors=True))
        self.assertEqual(_suspend(commented).status, 200)
        path = _file(commented)
        kept = "# 注释\n" + path.read_text(encoding="utf-8")
        path.write_text(kept, encoding="utf-8")
        blocked = _suspend(commented, note="改")
        self.assertEqual(blocked.status, 409)
        self.assertIn("注释", blocked.body["errors"][0])
        self.assertEqual(path.read_text(encoding="utf-8"), kept)

    def test_extra_keys_and_a_long_note_are_left_alone(self) -> None:
        long_note = "字" * 201
        texts = [
            "owner: 值班\nholds: []\n",
            _row_text(YEAR_AGO, UNTIL, note=long_note),
        ]
        for text in texts:
            root = _ready(Path(tempfile.mkdtemp()))
            self.addCleanup(lambda folder=root: shutil.rmtree(folder.parent, ignore_errors=True))
            path = _file(root)
            path.write_text(text, encoding="utf-8")
            changed = _suspend(root)
            self.assertEqual(changed.status, 409, text)
            self.assertEqual(path.read_text(encoding="utf-8"), text)
            self.assertEqual(list(path.parent.glob("risk-holds.yaml.bak*")), [])

    def test_backups_stay_in_holds_and_only_twenty_remain(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        self.assertEqual(_suspend(root).status, 200)
        for number in range(21):
            changed = apply_hold(
                root, action="update", device_id="dev-01", code="env_fan_fault", note=str(number), until=UNTIL, today=TODAY
            )
            self.assertEqual(changed.status, 200, number)
        folder = (root / HOLDS_REL).parent
        self.assertEqual(len(list(folder.glob("risk-holds.yaml.bak-*"))), 20)
        self.assertEqual(list((root / "config").glob("risk-holds.yaml.bak*")), [])

    def test_a_busy_file_is_retried_then_503(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        self.assertEqual(_suspend(root).status, 200)
        path = _file(root)
        before = path.read_bytes()
        with (
            mock.patch("aion.cockpit.holds.os.replace", side_effect=PermissionError("busy")) as replace,
            mock.patch("aion.cockpit.holds.time.sleep") as sleep,
        ):
            changed = apply_hold(
                root, action="update", device_id="dev-01", code="env_fan_fault", note="不会写上", until=LATER, today=TODAY
            )
        self.assertEqual(changed.status, 503)
        self.assertEqual(replace.call_count, _REPLACE_RETRIES + 1)
        self.assertEqual(sleep.call_count, _REPLACE_RETRIES)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(path.parent.glob(".risk-holds.*.tmp")), [])

    def test_a_busy_file_succeeds_on_a_later_try(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        self.assertEqual(_suspend(root).status, 200)
        calls = {"n": 0}
        real_replace = os.replace

        def flaky(src: str, dst: str) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError("busy")
            real_replace(src, dst)

        with (
            mock.patch("aion.cockpit.holds.os.replace", side_effect=flaky),
            mock.patch("aion.cockpit.holds.time.sleep"),
        ):
            changed = apply_hold(
                root, action="update", device_id="dev-01", code="env_fan_fault", note="第二次写上", until=LATER, today=TODAY
            )
        self.assertEqual(changed.status, 200)
        self.assertEqual(calls["n"], 2)
        self.assertIn("第二次写上", _file(root).read_text(encoding="utf-8"))

    def test_an_unreadable_inventory_does_not_warn_every_row(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        self.assertEqual(_suspend(root).status, 200)
        warned = catalog_holds(root, TODAY, known_devices=set())
        self.assertTrue(any("不在设备清单" in item for item in warned["errors"]))
        (root / "config" / "device-inventory.json").write_text("{", encoding="utf-8")
        self.assertIsNone(inventory_device_ids(root))
        listed = catalog_holds(root, TODAY, known_devices=None)
        self.assertEqual(len(listed["items"]), 1)
        self.assertFalse(any("不在设备清单" in item for item in listed["errors"]))
        blocked = _suspend(root, code="cpu_high", known_devices=None)
        self.assertEqual(blocked.status, 503)
        self.assertIn("设备清单", blocked.body["message"])
        holds, errors = parse_holds(yaml.safe_load(_file(root).read_text(encoding="utf-8")))
        self.assertEqual(errors, [])
        self.assertEqual([item.code for item in holds], ["env_fan_fault"])


class DeployPathTests(unittest.TestCase):
    def test_deploy_scripts_grant_write_only_on_config_holds(self) -> None:
        root = Path(__file__).resolve().parents[1]
        expected = (
            "icacls $holds /inheritance:r /grant:r "
            "'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' 'Users:(OI)(CI)RX' "
            "'aionweb:(OI)(CI)M' /Q | Out-Null"
        )
        for name in ("setup_aiomsvc.ps1", "setup_aion_web.ps1"):
            text = (root / "deploy" / "aiom" / name).read_text(encoding="utf-8")
            self.assertEqual(text.count(expected), 1, name)
            for line in text.splitlines():
                if "icacls" not in line or "config" not in line:
                    continue
                if any(flag in line for flag in ("(CI)M", "(CI)W", "(CI)F")):
                    self.assertIn("holds", line, name)


class HoldHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        cls.patcher.start()
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.data = root / "data"
        cls.program = root / "program"
        (cls.data / "config").mkdir(parents=True)
        cls.program.mkdir()
        (cls.data / "config" / "device-inventory.json").write_text(
            json.dumps([{"id": "dev-01", "hostname": "core-1"}]), encoding="utf-8"
        )
        cls.db = root / "auth.db"
        store = Store(cls.db, clock=lambda: 1_800_000_000.0, create=True)
        store.create_account("boss", password=BOSS_PW, role="admin", must_change=False, actor="t", first=True)
        store.create_account("ann", password=ANN_PW, must_change=False, actor="boss")
        cls.store = store
        cls.httpd = service.serve(
            service.Accounts(cls.db, clock=lambda: 1_800_000_000.0),
            0,
            secure_cookie=True,
            holds_roots=lambda: (cls.data, cls.program),
        )
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.boss = cls._sign_in("boss", BOSS_PW)
        cls.ann = cls._sign_in("ann", ANN_PW)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        cls.patcher.stop()
        cls.tmp.cleanup()

    def setUp(self) -> None:
        for base in (self.data, self.program):
            for rel in (HOLDS_REL, LEGACY_HOLDS_REL):
                path = base / rel
                if path.is_symlink() or path.is_file():
                    path.unlink()
            folder = base / HOLDS_REL.parent
            if folder.is_dir():
                for path in folder.iterdir():
                    if path.is_file() or path.is_symlink():
                        path.unlink()

    @classmethod
    def _sign_in(cls, user: str, password: str) -> str:
        code, headers, _ = cls._raw(
            "POST",
            "/_gate/login",
            urlencode({"username": user, "password": password}),
            "",
            Content_Type="application/x-www-form-urlencoded",
        )
        if code != 303:
            raise AssertionError(code)
        found = re.search(rf"{service.COOKIE_NAME}=([^;]*)", headers.get("Set-Cookie", ""))
        if found is None:
            raise AssertionError(headers)
        return found.group(1)

    @classmethod
    def _raw(cls, method: str, path: str, body: Any, cookie: str, **headers: str) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", cls.httpd.server_address[1], timeout=10)
        send = {"X-Real-IP": "192.0.2.10", **{key.replace("_", "-"): value for key, value in headers.items()}}
        if cookie:
            send["Cookie"] = f"{service.COOKIE_NAME}={cookie}"
        raw = None
        if body is not None:
            raw = body if isinstance(body, str) else json.dumps(body)
            send.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, raw, send)
            res = conn.getresponse()
            return res.status, {key: value for key, value in res.getheaders()}, res.read()
        finally:
            conn.close()

    def api(self, name: str, body: Any = None, cookie: str | None = None, **headers: str) -> tuple[int, dict[str, Any]]:
        method = "GET" if body is None else "POST"
        code, _, raw = self._raw(method, f"/api/auth/{name}", body, self.boss if cookie is None else cookie, **headers)
        return code, json.loads(raw)

    def test_admin_round_trip_is_audited_and_a_viewer_is_refused(self) -> None:
        self.assertEqual(self.api("holds", cookie="")[0], 401)
        self.assertEqual(self.api("holds", cookie=self.ann), (403, {"error": "forbidden"}))
        body = {
            "device_id": "dev-01",
            "code": "env_fan_fault",
            "reason": "其他",
            "note": "观察",
            "since": "1999-01-01",
            "until": (date.today() + timedelta(days=30)).isoformat(),
        }
        self.assertEqual(self.api("hold-suspend", body, cookie=self.ann)[0], 403)
        self.assertFalse((self.data / HOLDS_REL).exists() or (self.program / HOLDS_REL).exists())
        code, saved = self.api("hold-suspend", body)
        self.assertEqual(code, 200)
        self.assertEqual(saved["item"]["by"], "boss")
        self.assertEqual(saved["item"]["since"], date.today().isoformat())
        self.assertTrue((self.program / HOLDS_REL).is_file())
        self.assertFalse((self.program / LEGACY_HOLDS_REL).exists())
        self.assertFalse((self.data / HOLDS_REL).exists())
        code, listed = self.api("holds")
        self.assertEqual(code, 200)
        self.assertEqual(listed["items"][0]["hostname"], "core-1")
        self.assertFalse(listed["damaged"])
        changed = self.api(
            "hold-update",
            {
                "device_id": "dev-01",
                "code": "env_fan_fault",
                "note": "改备注",
                "until": (date.today() + timedelta(days=40)).isoformat(),
            },
        )
        self.assertEqual(changed[0], 200)
        self.assertEqual(self.api("hold-restore", {"device_id": "dev-01", "code": "env_fan_fault"})[0], 200)
        self.assertEqual(self.api("holds")[1]["items"], [])
        kinds = [row["kind"] for row in self.store.read_audit()]
        self.assertEqual(kinds[:3], ["hold_restored", "hold_updated", "hold_created"])
        created = next(row for row in self.store.read_audit(kind="hold_created"))
        self.assertEqual(created["actor"], "boss")
        self.assertEqual(created["target"], "dev-01 env_fan_fault")
        self.assertEqual(created["detail"]["after"]["reason"], "其他")
        self.assertIsNone(created["detail"]["before"])
        updated = next(row for row in self.store.read_audit(kind="hold_updated"))
        self.assertEqual(updated["detail"]["before"]["note"], "观察")
        self.assertEqual(updated["detail"]["after"]["note"], "改备注")

    def test_bad_posts_do_not_create_a_file(self) -> None:
        before = {row["id"] for row in self.store.read_audit()}
        good = {
            "device_id": "dev-01",
            "code": "env_fan_fault",
            "reason": "等备件",
            "note": "",
            "since": "1999-01-01",
            "until": (date.today() + timedelta(days=30)).isoformat(),
        }
        self.assertEqual(self.api("hold-suspend", good, Sec_Fetch_Site="cross-site")[0], 400)
        self.assertEqual(self.api("hold-suspend", json.dumps(good), Content_Type="text/plain")[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "by": "not-the-session"})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "note": 1})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "reason": "待备件"})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "until": date.today().isoformat()})[0], 400)
        too_late = (latest_review_day(date.today()) + timedelta(days=1)).isoformat()
        self.assertEqual(self.api("hold-suspend", {**good, "until": too_late})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "device_id": "no-such"})[0], 400)
        self.assertEqual(
            self.api(
                "hold-update",
                {"device_id": "dev-01", "code": "env_fan_fault", "note": "", "until": (date.today() + timedelta(days=30)).isoformat()},
            )[0],
            404,
        )
        self.assertFalse((self.data / HOLDS_REL).exists() or (self.program / HOLDS_REL).exists())
        self.assertEqual([row for row in self.store.read_audit() if row["id"] not in before], [])

    def test_a_damaged_file_answers_409_and_stays(self) -> None:
        path = self.data / HOLDS_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("holds: [\n", encoding="utf-8")
        code, body = self.api(
            "hold-suspend",
            {
                "device_id": "dev-01",
                "code": "env_fan_fault",
                "reason": "等备件",
                "note": "",
                "since": "1999-01-01",
                "until": (date.today() + timedelta(days=30)).isoformat(),
            },
        )
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], "damaged")
        self.assertEqual(path.read_text(encoding="utf-8"), "holds: [\n")
        listed = self.api("holds")[1]
        self.assertTrue(listed["damaged"])
        self.assertTrue(listed["errors"])
