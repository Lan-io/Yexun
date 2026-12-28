"""LAN-276: authorization and the bytes actually written are separate, and can be matched.

The checks call the shipped sign-in service and the shipped cockpit sender. 「已传输」
is the number of body bytes ``send`` accepted, not the file's size and not a TCP
acknowledgement. The audit text has no file body and no token.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from email.message import Message
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import urlencode

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.auth import passwords, service  # noqa: E402
from aion.auth.service import download_of  # noqa: E402
from aion.auth.store import Store  # noqa: E402
from aion.cockpit.api import (  # noqa: E402
    ApiResponse,
    dispatch,
    export_audit_target,
    make_handler,
    serve,
)

_TOKEN = "planted+token"
_COOKIE = "super-secret-cookie-value"
_SLICE = "UNIQUEBODYSLICE"
_BAD_USER = "not a user!"
BOSS_PW = "correct-horse-9"
ANN_PW = "battery-staple-7"


def _field(line: str, name: str) -> str:
    found = re.search(rf"(?:^| ){name}=(\S+)", line)
    if found is None:
        raise AssertionError(line)
    return found.group(1)


def _headers(**items: str) -> Message:
    msg = Message()
    for key, value in items.items():
        msg[key] = value
    return msg


class _Socket:
    def __init__(self, chunk: int, *, stop: str) -> None:
        self.chunk, self.stop = chunk, stop
        self.accepted = bytearray()
        self.calls = 0

    def send(self, data: bytes | memoryview) -> int:
        self.calls += 1
        if self.stop == "error" and self.accepted:
            raise OSError("reset")
        if self.stop == "close" and self.accepted:
            return 0
        if self.stop == "immediate":
            raise OSError("reset")
        take = min(self.chunk, len(data))
        blob = bytes(data[:take])
        self.accepted += blob
        return len(blob)


def _drive(root: Path, path: str, response: ApiResponse, connection: _Socket, **headers: str) -> str:
    cls = make_handler(root)
    handler: Any = cls.__new__(cls)
    handler.path = path
    handler.headers = _headers(**headers)
    handler.client_address = ("127.0.0.1", 9)
    handler.connection = connection
    handler.wfile = io.BytesIO()
    handler.requestline = f"GET {path} HTTP/1.1"
    handler.request_version = "HTTP/1.1"
    handler.protocol_version = "HTTP/1.0"
    handler._headers_buffer = []
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        handler._write(response)
    text = err.getvalue()
    for secret in (_TOKEN, _COOKIE, _SLICE, "PubComm42", _BAD_USER):
        assert secret not in text, text
    return text


class TransferTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "docs" / "device-inventory.json").write_text('[{"id": "dev-a"}]', encoding="utf-8")
        day = self.root / "backups" / "2026-11-02"
        day.mkdir(parents=True)
        self.body = f"#\r\nsnmp-agent community read PubComm42\r\n{_SLICE}\r\n".encode() + b"x" * 40
        (day / "dev-a.cfg").write_bytes(self.body)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _response(self) -> ApiResponse:
        resp = dispatch(self.root, "GET", "/export/backup/2026-11-02/dev-a.cfg")
        self.assertEqual(resp.status, 200)
        self.assertIn(b"PubComm42", resp.body)
        self.assertIn(_SLICE.encode(), resp.body)
        return resp

    def _line(self, text: str) -> str:
        lines = [line for line in text.splitlines() if line.startswith("download-audit")]
        self.assertEqual(len(lines), 1, text)
        return lines[0]

    def test_a_full_send_counts_every_accepted_chunk(self) -> None:
        resp = self._response()
        sock = _Socket(7, stop="finish")
        line = self._line(
            _drive(
                self.root,
                "/export/backup/2026-11-02/dev-a.cfg",
                resp,
                sock,
                **{"X-Aion-User": "boss", "Cookie": f"aion_session={_COOKIE}", "Authorization": f"Bearer {_TOKEN}"},
            )
        )
        self.assertGreater(sock.calls, 1)
        self.assertEqual(bytes(sock.accepted), resp.body)
        self.assertEqual(int(_field(line, "bytes")), len(sock.accepted))
        self.assertEqual(_field(line, "status"), "complete")
        self.assertEqual(_field(line, "http"), "200")
        self.assertEqual(_field(line, "user"), "boss")
        self.assertEqual(_field(line, "file"), "/export/backup/2026-11-02/dev-a.cfg")
        self.assertEqual(_field(line, "date"), "2026-11-02")
        self.assertIn("已传输", line)
        self.assertEqual(line.count("status="), 1)

    def test_a_short_write_or_an_error_is_not_a_complete_success(self) -> None:
        resp = self._response()
        for stop in ("error", "close", "immediate"):
            sock = _Socket(7, stop=stop)
            line = self._line(
                _drive(
                    self.root,
                    "/export/backup/2026-11-02/dev-a.cfg",
                    resp,
                    sock,
                    **{"X-Aion-User": _BAD_USER, "Authorization": f"Bearer {_TOKEN}"},
                )
            )
            self.assertLess(len(sock.accepted), len(resp.body), stop)
            self.assertEqual(int(_field(line, "bytes")), len(sock.accepted), stop)
            self.assertNotEqual(int(_field(line, "bytes")), len(resp.body), stop)
            self.assertEqual(_field(line, "status"), "interrupted", stop)
            self.assertNotEqual(_field(line, "status"), "complete", stop)
            self.assertEqual(_field(line, "user"), "-", stop)

    def test_a_missing_file_counts_the_error_body_that_was_written(self) -> None:
        resp = dispatch(self.root, "GET", "/export/backup/2026-11-04/dev-a.cfg")
        self.assertEqual(resp.status, 404)
        sock = _Socket(7, stop="finish")
        line = self._line(
            _drive(self.root, "/export/backup/2026-11-04/dev-a.cfg", resp, sock, **{"X-Aion-User": "boss"})
        )
        self.assertEqual(bytes(sock.accepted), resp.body)
        self.assertEqual(int(_field(line, "bytes")), len(resp.body))
        self.assertNotEqual(len(resp.body), len(self.body))
        self.assertEqual((_field(line, "status"), _field(line, "http"), _field(line, "user")), ("missing", "404", "boss"))

    def test_a_finished_failure_is_not_complete(self) -> None:
        body = b"x" * 30
        resp = ApiResponse(status=500, body=body)
        sock = _Socket(7, stop="finish")
        line = self._line(_drive(self.root, "/export/daily_inspection.html?date=2026-11-02", resp, sock))
        self.assertEqual(int(_field(line, "bytes")), len(body))
        self.assertEqual(_field(line, "status"), "failed")
        self.assertEqual(_field(line, "user"), "-")

    def test_a_real_download_matches_the_bytes_the_client_read(self) -> None:
        httpd = serve(self.root, port=0)
        host, port = httpd.server_address[:2]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                thread.start()
                url = f"http://{host}:{port}/export/backup/2026-11-02/dev-a.cfg"
                req = urllib.request.Request(
                    url,
                    headers={
                        "X-Aion-User": "boss",
                        "X-Real-IP": "192.0.2.10",
                        "Authorization": f"Bearer {_TOKEN}",
                        "Cookie": f"aion_session={_COOKIE}",
                    },
                )
                with urllib.request.urlopen(req) as resp:
                    got = resp.read()
                try:
                    urllib.request.urlopen(f"http://{host}:{port}/export/backup/2026-11-04/dev-a.cfg")
                    self.fail("missing file was served")
                except urllib.error.HTTPError as exc:
                    missing = exc.read()
                    self.assertEqual(exc.code, 404)
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
        self.assertEqual(got, self.body)
        lines = [line for line in err.getvalue().splitlines() if line.startswith("download-audit")]
        self.assertEqual(len(lines), 2, err.getvalue())
        self.assertEqual(int(_field(lines[0], "bytes")), len(got))
        self.assertEqual(_field(lines[0], "status"), "complete")
        self.assertEqual(_field(lines[0], "user"), "boss")
        self.assertEqual(_field(lines[0], "file"), "/export/backup/2026-11-02/dev-a.cfg")
        self.assertEqual(int(_field(lines[1], "bytes")), len(missing))
        self.assertEqual(_field(lines[1], "status"), "missing")
        self.assertEqual(_field(lines[1], "http"), "404")
        for secret in (_TOKEN, _COOKIE, _SLICE, "PubComm42"):
            self.assertNotIn(secret, err.getvalue())


class TargetTests(unittest.TestCase):
    def test_the_transfer_file_is_the_authorization_target(self) -> None:
        today = date(2026, 12, 18)
        cases = {
            "/export/daily_inspection.html?date=2026-12-18": "2026-12-18",
            "//export/daily_inspection.html?date=2026-12-18": "2026-12-18",
            "/export/registration.xlsx": today.isoformat(),
            "/export/registration.xlsx?date=": today.isoformat(),
            "/export/backup/2026-12-18/dev-01.cfg?date=2026-01-01": "2026-12-18",
            "//export/backup/2026-12-18/dev-01.cfg": "2026-12-18",
            "/export/registration.xlsx?date=2026-13-40": "-",
            "/export/registration.xlsx?date=yesterday": "-",
        }
        for uri, day in cases.items():
            target, _detail = download_of(uri, today)
            file, got_day = export_audit_target(uri, today)
            self.assertEqual(file, target, uri)
            self.assertEqual(got_day, day, uri)


class AuthorizationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = 1_800_000_000.0
        db = Path(tmp.name) / "auth.db"
        self.store = Store(db, clock=lambda: self.now, create=True)
        self.store.create_account("boss", password=BOSS_PW, role="admin", must_change=False, actor="t", first=True)
        self.store.create_account("ann", password=ANN_PW, must_change=False, actor="boss")
        self.httpd = service.serve(service.Accounts(db, clock=lambda: self.now), 0, secure_cookie=True)
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _request(
        self, method: str, path: str, body: str | None = None, cookie: str = "", **headers: str
    ) -> tuple[int, dict[str, str], str]:
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        send = {"X-Real-IP": "192.0.2.10", **{key.replace("_", "-"): value for key, value in headers.items()}}
        if cookie:
            send["Cookie"] = f"{service.COOKIE_NAME}={cookie}"
        if body is not None:
            send["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            conn.request(method, path, body, send)
            res = conn.getresponse()
            return res.status, dict(res.getheaders()), res.read().decode("utf-8")
        finally:
            conn.close()

    def _cookie(self, user: str, password: str) -> str:
        code, headers, _page = self._request(
            "POST", "/_gate/login", urlencode({"username": user, "password": password})
        )
        self.assertEqual(code, 303)
        found = re.search(rf"{service.COOKIE_NAME}=([^;]*);", headers.get("Set-Cookie", ""))
        self.assertIsNotNone(found)
        assert found is not None
        return found.group(1)

    def _export(self, cookie: str, uri: str) -> tuple[int, dict[str, str], str]:
        return self._request(
            "GET",
            "/_gate/auth-export",
            cookie=cookie,
            X_Original_URI=uri,
            Authorization=f"Bearer {_TOKEN}",
            X_Aion_User=_BAD_USER,
        )

    def test_grant_denial_and_anonymous_stay_what_they_were(self) -> None:
        uri = "/export/registration.xlsx?date=2026-12-18"
        code, _headers, _body = self._export("", uri)
        self.assertEqual(code, 401)
        self.assertEqual(self.store.read_audit(kind="export"), [])
        self.assertEqual(self.store.read_audit(kind="export_denied"), [])
        ann = self._cookie("ann", ANN_PW)
        code, headers, _body = self._export(ann, uri)
        self.assertEqual((code, headers.get("X-Aion-User")), (403, "ann"))
        denied = self.store.read_audit(kind="export_denied")
        self.assertEqual([(row["actor"], row["target"]) for row in denied], [("ann", uri)])
        boss = self._cookie("boss", BOSS_PW)
        code, headers, _body = self._export(boss, uri)
        self.assertEqual((code, headers.get("X-Aion-User")), (204, "boss"))
        granted = self.store.read_audit(kind="export")
        self.assertEqual(len(granted), 1)
        self.assertEqual((granted[0]["actor"], granted[0]["target"], granted[0]["detail"]), ("boss", uri, {}))
        dumped = str(self.store.read_audit())
        self.assertNotIn(_TOKEN, dumped)
        self.assertNotIn(_BAD_USER, dumped)
