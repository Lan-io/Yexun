"""Sign-in service over HTTP: login, password change, second factor, role checks (LAN-215)."""

from __future__ import annotations

import http.client
import re
import sys
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import quote, urlencode

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.auth import pages, passwords, service, totp  # noqa: E402
from aion.auth.store import Store  # noqa: E402
from aion.security_headers import SECURITY_HEADERS  # noqa: E402

from test_demo_gate import late_body  # noqa: E402

BOSS_PW = "correct-horse-9"
ANN_PW = "battery-staple-7"
NEW_PW = "brand-new-pass-1"


class TotpTests(unittest.TestCase):
    # RFC 6238 appendix B (SHA-1), last 6 of the 8 digits.
    SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"

    def test_rfc_vectors(self) -> None:
        for now, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
            self.assertEqual(totp.code_at(self.SECRET, now // 30), code)
            self.assertEqual(totp.match(self.SECRET, code, now), now // 30)

    def test_drift_replay_and_junk(self) -> None:
        now, step = 1234567890, 1234567890 // 30
        for other, ok in ((step - 2, False), (step - 1, True), (step + 1, True), (step + 2, False)):
            self.assertEqual(totp.match(self.SECRET, totp.code_at(self.SECRET, other), now) is not None, ok)
        self.assertIsNone(totp.match(self.SECRET, "005924", now, last_step=step))
        for junk in ("", "5924", "0059241", "00592a", "００５９２４", "²²²²²²"):
            self.assertIsNone(totp.match(self.SECRET, junk, now))
        self.assertIsNotNone(totp.match(self.SECRET, "005 924", now))


class ServiceCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = 1_800_000_000.0
        self.db = Path(tmp.name) / "auth.db"
        self.prepare()
        self.httpd = service.serve(service.Accounts(self.db, clock=lambda: self.now), 0, secure_cookie=True)
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def prepare(self) -> None:
        self.store = Store(self.db, clock=lambda: self.now, create=True)
        self.store.create_account("boss", password=BOSS_PW, role="admin", must_change=False, actor="t", first=True)
        self.store.create_account("ann", password=ANN_PW, must_change=False, actor="boss")

    def call(
        self, method: str, path: str, form: dict[str, str] | None = None, cookie: str = "", **headers: str
    ) -> tuple[int, dict[str, str], str]:
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        send = {"X-Real-IP": "192.0.2.10", **{k.replace("_", "-"): v for k, v in headers.items()}}
        if cookie:
            send["Cookie"] = f"{service.COOKIE_NAME}={cookie}"
        body = None
        if form is not None:
            body = urlencode(form)
            send.setdefault("Content-Type", "application/x-www-form-urlencoded")
        try:
            conn.request(method, path, body, send)
            res = conn.getresponse()
            return res.status, dict(res.getheaders()), res.read().decode("utf-8")
        finally:
            conn.close()

    @staticmethod
    def cookie(headers: dict[str, str]) -> str:
        found = re.match(rf"{service.COOKIE_NAME}=([^;]*);", headers.get("Set-Cookie", ""))
        return found.group(1) if found else ""

    def sign_in(self, user: str, password: str) -> tuple[str, str]:
        """(cookie, where it leads)"""
        code, headers, _ = self.call("POST", "/_gate/login", {"username": user, "password": password})
        self.assertEqual(code, 303)
        return self.cookie(headers), headers["Location"]

    def check(self, name: str, cookie: str, **headers: str) -> int:
        return self.call("GET", f"/_gate/{name}", None, cookie, **headers)[0]


class LoginTests(ServiceCase):
    def test_binds_loopback_only(self) -> None:
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_security_headers_on_responses(self) -> None:
        def assert_security_headers(headers: dict[str, str], label: str) -> None:
            self.assertEqual(headers.get("Cache-Control"), "no-store", msg=label)
            for key, value in SECURITY_HEADERS.items():
                self.assertEqual(headers.get(key), value, msg=f"{label}: {key}")

        # 200 HTML login page
        code, headers, _ = self.call("GET", "/_gate/")
        self.assertEqual(code, 200)
        self.assertEqual(headers.get("Content-Type"), "text/html; charset=utf-8")
        assert_security_headers(headers, "GET /_gate/ 200")

        # 401 unauthenticated auth check and wrong password
        code, headers, _ = self.call("GET", "/_gate/auth")
        self.assertEqual(code, 401)
        assert_security_headers(headers, "GET /_gate/auth 401")

        code, headers, _ = self.call("POST", "/_gate/login", {"username": "ann", "password": "wrong"})
        self.assertEqual(code, 401)
        assert_security_headers(headers, "POST /_gate/login 401")

        # 303 redirect on sign-in (preserving Location and Set-Cookie)
        code, headers, _ = self.call("POST", "/_gate/login", {"username": "ann", "password": ANN_PW})
        self.assertEqual(code, 303)
        self.assertEqual(headers.get("Location"), "/")
        self.assertIn(f"{service.COOKIE_NAME}=", headers.get("Set-Cookie", ""))
        assert_security_headers(headers, "POST /_gate/login 303")
        cookie = self.cookie(headers)

        # 204 authenticated auth check (preserving X-Aion-User)
        code, headers, _ = self.call("GET", "/_gate/auth", cookie=cookie)
        self.assertEqual((code, headers.get("X-Aion-User")), (204, "ann"))
        assert_security_headers(headers, "GET /_gate/auth 204")

        # 303 redirect when already signed in
        code, headers, _ = self.call("GET", "/_gate/", cookie=cookie)
        self.assertEqual((code, headers.get("Location")), (303, "/"))
        assert_security_headers(headers, "GET /_gate/ 303")

        # 404 unknown path
        code, headers, _ = self.call("GET", "/_gate/nothing")
        self.assertEqual(code, 404)
        assert_security_headers(headers, "GET /_gate/nothing 404")

        # 503 when account store fails
        with mock.patch.object(service.Accounts, "store", side_effect=service.AuthError("db unavailable")):
            code, headers, _ = self.call("GET", "/_gate/auth")
        self.assertEqual(code, 503)
        assert_security_headers(headers, "GET /_gate/auth 503")

    def test_sign_in_and_out(self) -> None:
        self.assertEqual(self.check("auth", ""), 401)
        code, headers, page = self.call("GET", "/_gate/")
        self.assertEqual(code, 200)
        self.assertIn('name="username"', page)
        code, headers, _ = self.call("POST", "/_gate/login", {"username": "ann", "password": ANN_PW})
        for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, headers["Set-Cookie"])
        cookie = self.cookie(headers)
        code, headers, _ = self.call("GET", "/_gate/auth", cookie=cookie)
        self.assertEqual((code, headers["X-Aion-User"]), (204, "ann"))
        self.assertEqual(self.call("GET", "/_gate/", cookie=cookie)[0], 303)
        code, headers, _ = self.call("POST", "/_gate/logout", cookie=cookie)
        self.assertEqual((code, headers["Location"], self.cookie(headers)), (303, "/_gate/", ""))
        self.assertEqual(self.check("auth", cookie), 401)  # ended on the server, not only in the browser

    def test_back_to_the_page_asked_for(self) -> None:
        """LAN-261: through every step of the sign-in, and never to another site."""
        page = "/next/history?date=2026-12-23&days=90"
        field = 'name="to" value="/next/history?date=2026-12-23&amp;days=90"'
        self.assertIn(field, self.call("GET", f"/_gate/?to={page}")[2])
        form = {"username": "ann", "password": ANN_PW, "to": page}
        self.assertIn(field, self.call("POST", "/_gate/login", {**form, "password": "nope"})[2])
        code, headers, _ = self.call("POST", "/_gate/login", form)
        self.assertEqual((code, headers["Location"]), (303, page))
        self.assertEqual(self.call("GET", f"/_gate/?to={page}", cookie=self.cookie(headers))[1]["Location"], page)

        self.store.reset_password("ann", "temporary-pw-1", actor="boss")
        code, headers, _ = self.call("POST", "/_gate/login", {**form, "password": "temporary-pw-1"})
        self.assertEqual(headers["Location"], f"/_gate/?to={page}")
        cookie = self.cookie(headers)
        self.assertIn(field, self.call("GET", headers["Location"], cookie=cookie)[2])
        new = {"new": NEW_PW, "repeat": "other", "to": page}
        self.assertIn(field, self.call("POST", "/_gate/password", new, cookie)[2])
        code, headers, _ = self.call("POST", "/_gate/password", {**new, "repeat": NEW_PW}, cookie)
        self.assertEqual((code, headers["Location"]), (303, page))

        for bad in ("https://example.com/next", "//example.com", "/next/../export/x", '/next/"><b>'):
            shown = self.call("GET", f"/_gate/?to={quote(bad, safe='/:.')}")[2]
            self.assertNotIn(bad, shown)
            self.assertEqual('name="to"' in shown, "<b>" in bad, bad)  # %22 stays %22
            code, headers, _ = self.call("POST", "/_gate/login", {**form, "password": NEW_PW, "to": bad})
            self.assertEqual((code, headers["Location"]), (303, "/"), bad)

    def test_wrong_unknown_and_disabled_look_the_same(self) -> None:
        self.store.update_account("ann", enabled=False, actor="boss")
        answers = {
            self.call("POST", "/_gate/login", {"username": user, "password": pw})[2]
            for user, pw in (("boss", "nope"), ("ghost", "nope"), ("ann", ANN_PW))
        }
        self.assertEqual(len(answers), 1)
        self.assertIn(pages.MESSAGES["wrong"], answers.pop())

    def test_lock_over_http(self) -> None:
        form = {"username": "ann", "password": "nope"}
        codes = [self.call("POST", "/_gate/login", form)[0] for _ in range(5)]
        self.assertEqual(codes, [401] * 4 + [403])

    def test_a_refused_form_is_taken_in_before_the_connection_closes(self) -> None:
        port = self.httpd.server_address[1]
        form = "Content-Type: application/x-www-form-urlencoded\r\n"
        self.assertEqual(late_body(port, "/_gate/login", form, 5000), (400, b""))  # too long
        self.assertEqual(late_body(port, "/_gate/login", "Content-Type: text/plain\r\n", 500), (400, b""))
        self.assertEqual(late_body(port, "/_gate/login", form + "Sec-Fetch-Site: cross-site\r\n", 500), (400, b""))

    def test_another_site_cannot_post(self) -> None:
        form = {"username": "ann", "password": ANN_PW}
        for bad in ({"Sec_Fetch_Site": "cross-site"}, {"Sec_Fetch_Site": "same-site"}, {"Origin": "https://evil.example"}):
            code, headers, _ = self.call("POST", "/_gate/login", form, **bad)
            self.assertEqual((code, self.cookie(headers)), (400, ""))
        cookie, _ = self.sign_in("ann", ANN_PW)
        self.call("POST", "/_gate/logout", cookie=cookie, Sec_Fetch_Site="cross-site")
        self.assertEqual(self.check("auth", cookie), 204)
        # What a browser sends from our own page, which has Referrer-Policy: no-referrer.
        self.assertEqual(self.call("POST", "/_gate/login", form, Origin="null", Sec_Fetch_Site="same-origin")[0], 303)

    def test_bad_bodies(self) -> None:
        self.assertEqual(self.call("POST", "/_gate/login", {"username": "x" * 5000})[0], 400)
        self.assertEqual(self.call("POST", "/_gate/login", {"a": "1"}, Content_Type="application/json")[0], 400)
        self.assertEqual(self.call("POST", "/_gate/login", {str(n): "1" for n in range(9)})[0], 400)
        self.assertEqual(self.call("POST", "/_gate/nothing", {"a": "1"})[0], 404)
        self.assertEqual(self.call("GET", "/_gate/nothing")[0], 404)
        self.assertEqual(self.call("GET", "/_gate/auth", cookie="²")[0], 401)

    def test_typed_text_never_comes_back(self) -> None:
        evil = '"><script>alert(1)</script>'
        page = self.call("POST", "/_gate/login", {"username": evil, "password": evil})[2]
        self.assertNotIn("<script", page)

    def test_a_slow_sign_in_does_not_hold_up_others(self) -> None:
        cookie, _ = self.sign_in("ann", ANN_PW)
        entered, release = threading.Event(), threading.Event()

        def slow(password: str, stored: str | None) -> bool:
            entered.set()
            release.wait(10)
            return False

        with mock.patch("aion.auth.store.verify_password", slow):
            t = threading.Thread(target=self.call, args=("POST", "/_gate/login", {"username": "boss", "password": "x"}))
            t.start()
            try:
                self.assertTrue(entered.wait(10))
                self.assertEqual(self.check("auth", cookie), 204)
            finally:
                release.set()
                t.join()


class RoleTests(ServiceCase):
    def test_viewer_downloads_nothing(self) -> None:
        ann, _ = self.sign_in("ann", ANN_PW)
        boss, _ = self.sign_in("boss", BOSS_PW)
        for path in ("/export/registration.xlsx?date=2026-12-18", "/export/backup/2026-12-18/dev-01.cfg"):
            self.assertEqual(self.check("auth-export", "", X_Original_URI=path), 401)
            self.assertEqual(self.check("auth-export", ann, X_Original_URI=path), 403)
            self.assertEqual(self.check("auth-export", boss, X_Original_URI=path), 204)
        denied = self.store.read_audit(kind="export_denied")
        self.assertEqual([(r["actor"], r["target"]) for r in denied][-1], ("ann", "/export/registration.xlsx?date=2026-12-18"))
        self.assertEqual(len(self.store.read_audit(kind="export")), 2)

    def test_audit_keeps_the_day_of_a_download(self) -> None:
        """LAN-234: which day, whatever way the address is written; the decision itself never changes."""
        boss, _ = self.sign_in("boss", BOSS_PW)
        today = date.today().isoformat()
        cases = {
            "/export/daily_inspection.html?date=2026-12-18": "/export/daily_inspection.html?date=2026-12-18",
            "//export/daily_inspection.html?date=2026-12-18": "/export/daily_inspection.html?date=2026-12-18",
            "///export/registration.xlsx?x=1&date=2026-12-17&date=2026-12-18": "/export/registration.xlsx?date=2026-12-17",
            "/deck/.%2E/export/./registration.xlsx?date=2026-12-18": "/export/registration.xlsx?date=2026-12-18",
            "/export/%72egistration.xlsx?date=2026%2D12%2D18": "/export/registration.xlsx?date=2026-12-18",
            # The read-only API gives out today's file then.
            "/export/registration.xlsx": f"/export/registration.xlsx?date={today}",
            "/export/registration.xlsx?date=": f"/export/registration.xlsx?date={today}",
            "/export/backup/2026-12-18/dev-01.cfg?date=2026-01-01": "/export/backup/2026-12-18/dev-01.cfg",
            "//export/backup/2026-12-18/dev-01.cfg": "/export/backup/2026-12-18/dev-01.cfg",
        }
        for uri, kept in cases.items():
            with self.subTest(uri=uri):
                self.assertEqual(self.check("auth-export", boss, X_Original_URI=uri), 204)
                row = self.store.read_audit(kind="export")[0]
                self.assertEqual((row["target"], row["detail"]), (kept, {}))
        for raw in ("2026-13-40", "yesterday", "%0a%3Cb%3E"):
            with self.subTest(date=raw):
                self.assertEqual(self.check("auth-export", boss, X_Original_URI=f"/export/registration.xlsx?date={raw}"), 204)
                row = self.store.read_audit(kind="export")[0]
                self.assertEqual((row["target"], row["detail"]), ("/export/registration.xlsx", {"bad_date": True}))

    def test_an_open_page(self) -> None:
        """LAN-235: a viewer's page may stay open, an administrator's ends two hours after the last thing done."""
        ann, _ = self.sign_in("ann", ANN_PW)
        code, headers, _ = self.call("POST", "/_gate/login", {"username": "boss", "password": BOSS_PW})
        boss = self.cookie(headers)
        self.assertIn("Max-Age=28800;", headers["Set-Cookie"])
        code, headers, _ = self.call("POST", "/_gate/login", {"username": "ann", "password": ANN_PW})
        self.assertNotIn("Max-Age", headers["Set-Cookie"])  # as long as the browser is open; the service still ends it
        for flag in ("Path=/;", "HttpOnly", "SameSite=Strict", "Secure"):
            self.assertIn(flag, headers["Set-Cookie"])
        start, ended = self.now, None
        while self.now - start < 26 * 3600:  # over 2 hours, over 8 hours, into the next day
            self.now += 300
            idle = str(int(self.now - start))
            self.assertEqual(self.check("auth", ann, X_Aion_Idle=idle), 204)
            if ended is None and self.check("auth", boss, X_Aion_Idle=idle) == 401:
                ended = self.now - start
        self.assertEqual(ended, 2 * 3600)
        self.assertEqual(self.call("GET", "/api/auth/me", cookie=ann, X_Aion_Idle="1")[0], 200)
        self.now += 2 * 3600 + 1
        self.assertEqual(self.check("auth", ann), 401)

    def test_what_a_page_says_of_itself_is_not_trusted(self) -> None:
        # Junk, a negative or a huge number is no act; and saying "viewer" in a header makes nobody one.
        for said in ("-5", "abc", "", "1e9", "\u00b2", "9" * 40, "0x0", " "):
            with self.subTest(said=said):
                boss, _ = self.sign_in("boss", BOSS_PW)
                self.now += 3600
                self.assertEqual(self.check("auth", boss, X_Aion_Idle=said), 204)
                self.now += 3601
                self.assertEqual(self.check("auth", boss), 401)
        boss, _ = self.sign_in("boss", BOSS_PW)
        for _ in range(9):
            self.now += 3000
            self.check("auth", boss, X_Aion_Idle="0", X_Aion_User="ann", X_Aion_Role="viewer")
        self.assertEqual(self.check("auth", boss), 204)
        self.now += 1801
        self.assertEqual(self.check("auth", boss, X_Aion_Idle="0"), 401)  # eight hours, whatever it says

    def test_a_long_open_page_is_signed_out_at_once(self) -> None:
        boss, _ = self.sign_in("boss", BOSS_PW)
        for change in (
            lambda: self.store.kick("ann", actor="boss"),
            lambda: self.store.update_account("ann", enabled=False, actor="boss"),
            lambda: self.store.update_account("ann", role="admin", actor="boss"),
            lambda: self.store.reset_password("ann", ANN_PW, must_change=False, actor="boss"),
        ):
            self.store.update_account("ann", enabled=True, role="viewer", actor="boss")
            ann, _ = self.sign_in("ann", ANN_PW)
            for _ in range(20):
                self.now += 3600
                self.assertEqual(self.check("auth", ann, X_Aion_Idle="99999"), 204)
            change()
            self.assertEqual(self.check("auth", ann, X_Aion_Idle="0"), 401)

    def test_admin_and_question_switch(self) -> None:
        ann, _ = self.sign_in("ann", ANN_PW)
        self.assertEqual(self.check("auth-admin", ann), 403)
        self.assertEqual(self.check("auth-ask", ann), 403)
        self.store.update_account("ann", can_ask=True, actor="boss")
        self.assertEqual(self.check("auth-ask", ann, X_Original_URI="/api/qa/status"), 204)
        self.assertEqual(self.store.read_audit(kind="ask"), [])
        self.assertEqual(self.check("auth-ask", ann, X_Original_URI="/api/qa/ask"), 204)
        self.assertEqual(len(self.store.read_audit(kind="ask")), 1)

    def test_disabled_at_once(self) -> None:
        ann, _ = self.sign_in("ann", ANN_PW)
        boss, _ = self.sign_in("boss", BOSS_PW)
        self.store.update_account("ann", enabled=False, actor="boss")
        self.assertEqual((self.check("auth", ann), self.check("auth", boss)), (401, 204))


class PasswordTests(ServiceCase):
    def test_first_sign_in_must_change(self) -> None:
        self.store.reset_password("ann", "temporary-pw-1", actor="boss")
        cookie, where = self.sign_in("ann", "temporary-pw-1")
        self.assertEqual(where, "/_gate/")
        for name in ("auth", "auth-admin", "auth-export", "auth-ask"):
            self.assertEqual(self.check(name, cookie), 401)
        self.assertIn('name="repeat"', self.call("GET", "/_gate/", cookie=cookie)[2])
        for new, repeat, why in (
            ("short", "short", "password_short"),
            (NEW_PW, NEW_PW + "x", "password_mismatch"),
            ("temporary-pw-1", "temporary-pw-1", "password_same"),
        ):
            code, _, page = self.call("POST", "/_gate/password", {"new": new, "repeat": repeat}, cookie)
            self.assertEqual(code, 400)
            self.assertIn(pages.MESSAGES[why], page)
        code, headers, _ = self.call("POST", "/_gate/password", {"new": NEW_PW, "repeat": NEW_PW}, cookie)
        self.assertEqual((code, headers["Location"]), (303, "/"))
        self.assertEqual(self.check("auth", self.cookie(headers)), 204)
        self.assertEqual(self.check("auth", cookie), 401)

    def test_own_change_needs_the_current_password(self) -> None:
        cookie, _ = self.sign_in("ann", ANN_PW)
        other, _ = self.sign_in("ann", ANN_PW)
        form = {"old": "nope", "new": NEW_PW, "repeat": NEW_PW}
        self.assertEqual(self.call("POST", "/_gate/password", form, cookie)[0], 401)
        self.assertEqual(self.call("POST", "/_gate/password", {**form, "old": ANN_PW})[0], 401)  # not signed in
        code, headers, _ = self.call("POST", "/_gate/password", {**form, "old": ANN_PW}, cookie)
        self.assertEqual(code, 303)
        self.assertEqual(self.check("auth", self.cookie(headers)), 204)
        self.assertEqual(self.check("auth", other), 401)


class SecondFactorTests(ServiceCase):
    def bind(self) -> str:
        cookie, _ = self.sign_in("ann", ANN_PW)
        page = self.call("GET", "/_gate/totp-setup", cookie=cookie)[2]
        found = re.search(r"secret=([A-Z2-7]+)", page)
        assert found is not None
        secret = found.group(1)
        code = self.code(secret)
        self.assertEqual(self.call("POST", "/_gate/totp-setup", {"old": "nope", "code": code}, cookie)[0], 401)
        self.assertEqual(self.call("POST", "/_gate/totp-setup", {"old": ANN_PW, "code": "000"}, cookie)[0], 401)
        self.assertIn(secret, self.call("GET", "/_gate/totp-setup", cookie=cookie)[2].replace(" ", ""))
        self.assertEqual(self.call("POST", "/_gate/totp-setup", {"old": ANN_PW, "code": code}, cookie)[0], 200)
        self.assertNotIn(secret, self.call("GET", "/_gate/totp-setup", cookie=cookie)[2])
        self.assertEqual(self.check("auth", cookie), 204)
        self.call("POST", "/_gate/logout", cookie=cookie)
        return secret

    def code(self, secret: str) -> str:
        return totp.code_at(secret, int(self.now) // 30)

    def test_code_is_asked_and_works_once(self) -> None:
        secret = self.bind()
        cookie, where = self.sign_in("ann", ANN_PW)
        self.assertEqual((where, self.check("auth", cookie)), ("/_gate/", 401))
        # The code that switched it on is used up.
        self.assertEqual(self.call("POST", "/_gate/totp", {"code": self.code(secret)}, cookie)[0], 401)
        self.assertEqual(self.call("POST", "/_gate/password", {"new": NEW_PW, "repeat": NEW_PW}, cookie)[0], 401)
        self.now += 30
        wrong = self.call("POST", "/_gate/totp", {"code": "000000", "to": "/next/collect"}, cookie)[2]
        self.assertIn('name="to" value="/next/collect"', wrong)
        code, headers, _ = self.call("POST", "/_gate/totp", {"code": self.code(secret), "to": "/next/collect"}, cookie)
        self.assertEqual((code, headers["Location"]), (303, "/next/collect"))
        self.assertEqual(self.check("auth", self.cookie(headers)), 204)
        self.assertEqual(self.check("auth", cookie), 401)

    def test_knowing_the_password_gives_no_fresh_guesses(self) -> None:
        self.bind()
        wrong = 0
        for _ in range(10):
            code, headers, _ = self.call("POST", "/_gate/login", {"username": "ann", "password": ANN_PW})
            if code != 303:
                break
            cookie = self.cookie(headers)
            for _ in range(3):
                if self.call("POST", "/_gate/totp", {"code": "000000"}, cookie)[0] == 401:
                    wrong += 1
        self.assertEqual(code, 403)
        self.assertLessEqual(wrong, 5)

    def test_reset_by_an_administrator(self) -> None:
        self.bind()
        self.store.reset_totp("ann", actor="boss")
        self.assertEqual(self.sign_in("ann", ANN_PW)[1], "/")


class NoAccountFileTests(ServiceCase):
    def prepare(self) -> None:
        return

    def test_nobody_gets_in_until_it_exists(self) -> None:
        with mock.patch("sys.stderr"):
            self.assertEqual(self.check("auth", "x"), 503)
            self.assertEqual(self.call("GET", "/_gate/")[0], 503)
        super().prepare()
        self.assertEqual(self.sign_in("boss", BOSS_PW)[1], "/")


class PageTests(unittest.TestCase):
    def test_self_contained(self) -> None:
        from datetime import datetime

        now = datetime(2026, 12, 18, 22, 0)
        made: list[Any] = [pages.login(now), pages.second_factor(now), pages.forced_change(now), pages.change(now)]
        made += [pages.bind_totp(now, totp.new_secret(), "ann"), pages.totp_is_on(now)]
        made += [pages.login(now, why) for why in pages.MESSAGES]
        for page in made:
            text = page.decode("utf-8")
            self.assertLess(len(page), 80_000)
            for banned in ("<script", "http://", "https://", "门禁码", "127.0.0.1"):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
