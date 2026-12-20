"""Account management API: roles, refusals, audit paging (LAN-217)."""

from __future__ import annotations

import http.client
import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

_TESTS = Path(__file__).resolve().parent
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

import test_lan215_auth_service as base  # noqa: E402

from aion.auth import api, service  # noqa: E402

TEMP_PW = "temporary-pw-1"


class ApiCase(base.ServiceCase):
    def setUp(self) -> None:
        super().setUp()
        self.ann = self.sign_in("ann", base.ANN_PW)[0]
        self.boss = self.sign_in("boss", base.BOSS_PW)[0]

    def api(self, name: str, body: Any = None, cookie: str | None = None, **headers: str) -> tuple[int, dict[str, Any]]:
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        send = {"Cookie": f"{service.COOKIE_NAME}={self.boss if cookie is None else cookie}", "X-Real-IP": "192.0.2.10"}
        if body is not None:
            send["Content-Type"] = "application/json"
        send.update({key.replace("_", "-"): value for key, value in headers.items()})
        try:
            raw = None if body is None else json.dumps(body)
            conn.request("GET" if body is None else "POST", f"/api/auth/{name}", raw, send)
            res = conn.getresponse()
            self.assertEqual(res.getheader("Cache-Control"), "no-store")
            return res.status, json.loads(res.read())
        finally:
            conn.close()


class RoleTests(ApiCase):
    def test_me(self) -> None:
        code, body = self.api("me", cookie=self.ann)
        self.assertEqual((code, body["username"], body["role"]), (200, "ann", "viewer"))
        self.assertEqual(set(body), {"username", "display_name", "role", "source", "can_ask", "totp_on"})
        self.assertEqual(self.api("me", cookie=""), (401, {"error": "unauthorized"}))

    def test_viewer_is_refused_everywhere(self) -> None:
        before = self.store.accounts()
        for name in ("accounts", "audit", "holds"):
            self.assertEqual(self.api(name, cookie=self.ann), (403, {"error": "forbidden"}))
            self.assertEqual(self.api(name, cookie="")[0], 401)
        for name in (*api.FIELDS, *api.HOLD_WRITES):
            body = {"username": "boss", "password": TEMP_PW}
            self.assertEqual(self.api(name, body, cookie=self.ann)[0], 403)
            self.assertEqual(self.api(name, body, cookie="")[0], 401)
        self.assertEqual(self.store.accounts(), before)

    def test_a_session_waiting_for_the_password_change_is_not_signed_in(self) -> None:
        self.store.create_account("cat", password=TEMP_PW, role="admin", actor="boss")
        cookie, _ = self.sign_in("cat", TEMP_PW)
        self.assertEqual(self.api("accounts", cookie=cookie)[0], 401)

    def test_demoted_at_once(self) -> None:
        self.store.create_account("cat", password=base.NEW_PW, role="admin", must_change=False, actor="boss")
        cookie, _ = self.sign_in("cat", base.NEW_PW)
        self.assertEqual(self.api("update", {"username": "cat", "role": "viewer"})[0], 200)
        self.assertEqual(self.api("accounts", cookie=cookie)[0], 401)

    def test_another_site_or_another_type_cannot_post(self) -> None:
        body = {"username": "ann"}
        self.assertEqual(self.api("delete", body, Sec_Fetch_Site="cross-site")[0], 400)
        self.assertEqual(self.api("delete", body, Origin="https://evil.example")[0], 400)
        self.assertEqual(self.api("delete", body, Content_Type="text/plain")[0], 400)
        self.assertEqual(len(self.store.accounts()), 2)

    def test_reading_never_changes(self) -> None:
        self.assertEqual(self.api("delete")[0], 404)
        self.assertEqual(self.api("accounts", {"username": "ann"})[0], 404)
        self.assertEqual(self.api("nothing")[0], 404)


class ChangeTests(ApiCase):
    def test_life_of_an_account(self) -> None:
        new = {"username": "dan", "display_name": "小丹", "role": "viewer", "source": "local", "can_ask": True}
        self.assertEqual(self.api("create", new), (400, {"error": "password_required"}))
        self.assertEqual(self.api("create", {**new, "password": "short"}), (400, {"error": "password_short"}))
        self.assertEqual(self.api("create", {**new, "password": TEMP_PW})[0], 200)
        self.assertEqual(self.api("create", {**new, "password": TEMP_PW}), (409, {"error": "exists"}))
        self.assertEqual(self.sign_in("dan", TEMP_PW)[1], "/_gate/")  # must change it first
        self.assertEqual(self.api("update", {"username": "dan", "can_ask": False, "display_name": "丹"})[0], 200)
        self.assertEqual(self.api("reset-password", {"username": "dan", "password": base.NEW_PW})[0], 200)
        for _ in range(5):
            self.store.authenticate("dan", "nope", "192.0.2.11")
        row = next(a for a in self.api("accounts")[1]["accounts"] if a["username"] == "dan")
        self.assertIsNotNone(row["locked_until"])
        self.assertNotIn("password_hash", row)
        self.assertEqual(self.api("unlock", {"username": "dan"})[0], 200)
        self.sign_in("dan", base.NEW_PW)
        for name in ("kick", "reset-totp", "delete"):
            self.assertEqual(self.api(name, {"username": "dan"})[0], 200)
        self.assertEqual(self.api("delete", {"username": "dan"}), (404, {"error": "unknown_account"}))

    def test_not_on_the_own_account(self) -> None:
        own = {"username": "BOSS"}
        for name, body in (
            ("delete", own),
            ("reset-password", {**own, "password": TEMP_PW}),
            ("reset-totp", own),
            ("update", {**own, "role": "viewer"}),
            ("update", {**own, "enabled": False}),
            ("update", {**own, "source": "radius"}),
        ):
            self.assertEqual(self.api(name, body), (409, {"error": "own_account"}))
        self.assertEqual(self.api("update", {**own, "can_ask": True})[0], 200)

    def test_bad_values(self) -> None:
        for body in (
            [],
            "ann",
            {"username": 1},
            {"username": "ann", "can_ask": 1},
            {"username": "ann", "must_change": False},
            {"username": "ann", "actor": "ann"},
            {"username": "ann", "role": "owner"},
        ):
            self.assertEqual(self.api("update", body), (400, {"error": "bad_value"}))
        self.assertEqual(self.api("update", {})[0], 404)

    def test_secrets_stay_out_of_answers_and_audit(self) -> None:
        self.api("reset-password", {"username": "ann", "password": TEMP_PW})
        text = json.dumps([self.api("accounts"), self.api("audit")])
        for secret in (TEMP_PW, "scrypt$", "totp_secret"):
            self.assertNotIn(secret, text)


class AuditTests(ApiCase):
    def test_filter_and_pages(self) -> None:
        for n in range(5):
            self.store.audit("export", actor="ann", target=f"/export/{n}")
        with mock.patch.object(api, "PAGE", 2):
            _, first = self.api("audit?user=ann&kind=export")
            self.assertEqual(([r["target"] for r in first["rows"]], first["more"]), (["/export/4", "/export/3"], True))
            _, last = self.api(f"audit?kind=export&before={first['rows'][-1]['id'] - 1}")
            self.assertEqual(([r["target"] for r in last["rows"]], last["more"]), (["/export/1", "/export/0"], False))
        for bad in ("kind=nothing", "before=x", "before=-1", f"before={'9' * 30}"):
            self.assertEqual(self.api(f"audit?{bad}")[0], 400)

    def test_who_did_it_comes_from_the_session(self) -> None:
        self.api("kick", {"username": "ann"}, X_Aion_User="ann")
        self.assertEqual(self.store.read_audit(kind="kicked")[0]["actor"], "boss")


if __name__ == "__main__":
    unittest.main()
