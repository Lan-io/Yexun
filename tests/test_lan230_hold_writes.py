"""Administrators change the hold list from the cockpit (LAN-230).

The file stays ``config/risk-holds.yaml``. A file that does not parse is left
byte for byte. Display rules stay in the LAN-223 tests.
"""

from __future__ import annotations

import http.client
import json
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

_TESTS = Path(__file__).resolve().parent
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

from aion.auth import passwords, service  # noqa: E402
from aion.auth.store import Store  # noqa: E402
from aion.cockpit.holds import HOLDS_REL, apply_hold, catalog_holds, parse_holds  # noqa: E402

BOSS_PW = "correct-horse-9"
ANN_PW = "battery-staple-7"
TODAY = date(2026, 12, 20)
SINCE = date(2026, 12, 19)
UNTIL = date(2027, 1, 15)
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
        since=over.get("since", SINCE),
        until=over.get("until", UNTIL),
        by=over.get("by", "boss"),
        today=over.get("today", TODAY),
    )


def _file(root: Path) -> Path:
    return root / HOLDS_REL


class WriterTests(unittest.TestCase):
    def test_create_then_edit_then_restore(self) -> None:
        root = _ready(Path(tempfile.mkdtemp()))
        self.addCleanup(lambda: shutil.rmtree(root.parent, ignore_errors=True))
        created = _suspend(root)
        self.assertEqual(created.status, 200)
        self.assertEqual(created.kind, "hold_created")
        self.assertIsNone(created.before)
        self.assertEqual(_row(created.after)["by"], "boss")
        path = _file(root)
        self.assertEqual(list(path.parent.glob("risk-holds.yaml.bak*")), [])
        text = path.read_text(encoding="utf-8")
        self.assertIn("等备件", text)
        holds, errors = parse_holds(yaml.safe_load(text))
        self.assertEqual(errors, [])
        self.assertEqual(holds[0].note, "风扇模块已下单")

        updated = apply_hold(
            root, action="update", device_id="dev-01", code="env_fan_fault", note="改期\n到货", until=date(2027, 2, 1), by="other", today=TODAY
        )
        self.assertEqual((updated.status, updated.kind), (200, "hold_updated"))
        after = _row(updated.after)
        self.assertEqual(after["reason"], "等备件")
        self.assertEqual(after["since"], SINCE.isoformat())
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
        _suspend(root, reason="已报修", until=date(2026, 12, 21))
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
            dict(since=TODAY + timedelta(days=1), until=TODAY + timedelta(days=3)),
            dict(until=SINCE),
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
                root, action="update", device_id="dev-01", code="env_fan_fault", note="不会写上", until=date(2027, 3, 1), today=TODAY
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
        _file(root).write_text(
            "holds:\n"
            "  - {device_id: dev-01, code: env_fan_fault, reason: 待备件, note: 手改, "
            "since: 2026-12-01, until: 2027-01-15, by: 值班}\n",
            encoding="utf-8",
        )
        changed = apply_hold(
            root, action="update", device_id="dev-01", code="env_fan_fault", note="仍是手改原因", until=date(2027, 4, 1), by="boss", today=TODAY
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
            "holds:\n"
            "  - {device_id: dev-01, code: env_fan_fault, reason: 等备件, note: '', "
            "since: 2026-12-19, until: 2027-01-15, by: boss}\n"
            "  - {device_id: gone-1, code: cpu_high, reason: 待割接, note: '', "
            "since: 2026-12-01, until: 2027-01-15, by: 值班}\n",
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
        _file(root).symlink_to(real.name)
        changed = _suspend(root)
        self.assertEqual(changed.status, 409)
        self.assertEqual(real.read_text(encoding="utf-8"), "keep\n")

    def test_a_demo_root_does_not_touch_the_program_file(self) -> None:
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))
        program, data = base / "program", base / "data"
        (program / "config").mkdir(parents=True)
        data.mkdir()
        (data / "DEMO_MANIFEST.json").write_text("{}\n", encoding="utf-8")
        original = "holds: []\n"
        (program / HOLDS_REL).write_text(original, encoding="utf-8")
        changed = _suspend(data, program_root=program)
        self.assertEqual(changed.status, 200)
        self.assertEqual((program / HOLDS_REL).read_text(encoding="utf-8"), original)
        self.assertTrue((data / HOLDS_REL).is_file())
        self.assertFalse((data / HOLDS_REL).is_symlink())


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
        for folder in (self.data / "config", self.program / "config"):
            if not folder.is_dir():
                continue
            for path in folder.glob("risk-holds.yaml*"):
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
            "since": "2026-12-20",
            "until": "2027-01-20",
        }
        self.assertEqual(self.api("hold-suspend", body, cookie=self.ann)[0], 403)
        self.assertFalse((self.data / HOLDS_REL).exists() or (self.program / HOLDS_REL).exists())
        code, saved = self.api("hold-suspend", body)
        self.assertEqual(code, 200)
        self.assertEqual(saved["item"]["by"], "boss")
        code, listed = self.api("holds")
        self.assertEqual(code, 200)
        self.assertEqual(listed["items"][0]["hostname"], "core-1")
        self.assertFalse(listed["damaged"])
        changed = self.api("hold-update", {"device_id": "dev-01", "code": "env_fan_fault", "note": "改备注", "until": "2027-02-01"})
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
            "since": "2026-12-20",
            "until": "2027-01-20",
        }
        self.assertEqual(self.api("hold-suspend", good, Sec_Fetch_Site="cross-site")[0], 400)
        self.assertEqual(self.api("hold-suspend", json.dumps(good), Content_Type="text/plain")[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "by": "not-the-session"})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "note": 1})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "reason": "待备件"})[0], 400)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.assertEqual(self.api("hold-suspend", {**good, "since": tomorrow, "until": "2027-01-20"})[0], 400)
        self.assertEqual(self.api("hold-suspend", {**good, "device_id": "no-such"})[0], 400)
        self.assertEqual(self.api("hold-update", {"device_id": "dev-01", "code": "env_fan_fault", "note": "", "until": "2027-01-20"})[0], 404)
        self.assertFalse((self.data / HOLDS_REL).exists() or (self.program / HOLDS_REL).exists())
        self.assertEqual([row for row in self.store.read_audit() if row["id"] not in before], [])

    def test_a_damaged_file_answers_409_and_stays(self) -> None:
        path = self.data / HOLDS_REL
        path.write_text("holds: [\n", encoding="utf-8")
        code, body = self.api(
            "hold-suspend",
            {"device_id": "dev-01", "code": "env_fan_fault", "reason": "等备件", "note": "", "since": "2026-12-20", "until": "2027-01-20"},
        )
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], "damaged")
        self.assertEqual(path.read_text(encoding="utf-8"), "holds: [\n")
        listed = self.api("holds")[1]
        self.assertTrue(listed["damaged"])
        self.assertTrue(listed["errors"])
