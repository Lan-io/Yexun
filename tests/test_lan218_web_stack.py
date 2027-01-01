"""LAN-218: both nginx templates of aiom in front of the real sign-in services, and the switch script.

The end-to-end part needs an ``nginx`` program and ``openssl``; CI runs it on Linux (job ``web-stack``).
"""

from __future__ import annotations

import difflib
import gzip
import http.client
import json
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlencode, urlparse

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from aion.assist.qa import service as qa  # noqa: E402
from aion.assist.qa.engine import Outcome  # noqa: E402
from aion.auth import service as auth  # noqa: E402
from aion.auth.store import Store  # noqa: E402
from aion.cockpit import api as cockpit  # noqa: E402
from aion.demo import gate  # noqa: E402
from aion.security_headers import OFFLINE_CSP, SECURITY_HEADERS  # noqa: E402

AIOM = REPO / "deploy" / "aiom"
TEMPLATES = {"gate": AIOM / "nginx-aion-aiom.conf", "accounts": AIOM / "nginx-aion-aiom-accounts.conf"}
PW = "Nightwatch-only-1"
CODE = "test-access-code"
NGINX, OPENSSL = shutil.which("nginx"), shutil.which("openssl")


# ---------------------------------------------------------------- files


def _active(path: Path) -> str:
    return "\n".join(line.split("#", 1)[0].rstrip() for line in path.read_text(encoding="utf-8").splitlines())


# One line, or up to the closing brace at the same depth.
LOCATION = re.compile(r"^        location ([^{]+?) \{( [^\n]* \}$|\n.*?^        \})", re.S | re.M)


def _locations(conf: str) -> dict[str, str]:
    return dict(LOCATION.findall(conf))


def test_the_two_templates_differ_only_where_sign_in_does() -> None:
    old, new = (_locations(_active(TEMPLATES[mode])) for mode in ("gate", "accounts"))
    changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    assert changed == {
        "= /_gate/auth", "= /_gate/auth-export", "= /_gate/login", "= /_gate/totp", "= /_gate/password",
        "= /_gate/totp-setup", "= /_gate/logout", "= /_gate/", "^~ /api/auth/", "= /api/qa/login", "^~ /export/", "@forbidden",
    }  # fmt: skip
    # Outside the locations: the two headers that say which sign-in is in use.
    one, two = (LOCATION.sub("", _active(path)).splitlines() for path in TEMPLATES.values())
    lines = [line for line in difflib.ndiff(one, two) if line[0] in "+-" and line[2:].strip()]
    assert len(lines) == 4 and all("X-Aion-Gate" in line for line in lines)


def test_gzip_policy_is_the_same_on_both_templates() -> None:
    """LAN-276: one gzip policy, and /export/ still asks the sign-in service for the user."""

    def gzip_lines(path: Path) -> list[str]:
        return [line.strip() for line in _active(path).splitlines() if line.strip().startswith("gzip")]

    gate, accounts = gzip_lines(TEMPLATES["gate"]), gzip_lines(TEMPLATES["accounts"])
    assert gate == accounts and gate
    text = " ".join(gate)
    for token in (
        "gzip on;", "gzip_vary on;", "gzip_proxied any;", "gzip_min_length 256;", "text/css",
        "text/javascript", "application/javascript", "application/json", "image/svg+xml",
    ):
        assert token in text, token
    for path in TEMPLATES.values():
        body = _locations(_active(path))["^~ /export/"]
        assert "auth_request /_gate/" in body
        assert "auth_request_set $aion_user $upstream_http_x_aion_user;" in body
    # The sign-in-only location diff is unchanged by the shared gzip lines (they sit outside locations).
    old, new = (_locations(_active(TEMPLATES[mode])) for mode in ("gate", "accounts"))
    changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    assert "^~ /export/" in changed and len(changed) == 12


def test_offline_csp_and_security_headers_match_nginx_templates() -> None:
    """LAN-306: standalone OFFLINE_CSP and SECURITY_HEADERS match both aiom nginx templates."""
    for mode, path in TEMPLATES.items():
        active = _active(path)
        csp_matches = re.findall(r'add_header Content-Security-Policy "([^"]+)" always;', active)
        assert csp_matches == [OFFLINE_CSP], (mode, csp_matches)
        for header, expected in SECURITY_HEADERS.items():
            matches = re.findall(rf'add_header {re.escape(header)} "([^"]+)" always;', active)
            assert matches == [expected], (mode, header, matches)
            assert f"proxy_hide_header {header};" in active, (mode, header)


def test_every_address_is_behind_the_right_check() -> None:
    for mode, path in TEMPLATES.items():
        for name, body in _locations(_active(path)).items():
            if "proxy_pass" not in body or name.startswith("= /_gate/"):
                continue
            wanted = "auth-export" if (mode, name) == ("accounts", "^~ /export/") else "auth"
            assert f"auth_request /_gate/{wanted};" in body, (mode, name)
    assert "8767" not in _active(TEMPLATES["accounts"]) and "8770" not in _active(TEMPLATES["gate"])


def test_setup_runs_both_sign_in_services_and_keeps_the_choice() -> None:
    text = (AIOM / "setup_aion_web.ps1").read_text(encoding="ascii")
    assert r"scripts\serve_auth.py --db $auth\auth.db --port 8770" in text and "demo_gate.py" in text
    assert re.search(r"Select-String .*X-Aion-Gate \"accounts\".*nginx-aion-aiom-accounts\.conf", text)
    grant = next(line for line in text.splitlines() if line.startswith("icacls $auth "))
    assert "/inheritance:r" in grant and "Users" not in grant


def test_the_switch_checks_before_it_changes_anything() -> None:
    text = (AIOM / "switch_login.ps1").read_text(encoding="ascii")
    steps = [text.index(s) for s in ("/_gate/auth\")", "-c conf/nginx.next.conf -t", "Copy-Item $live $prev", "Move-Item $next $live", "Copy-Item $prev $live")]
    assert steps == sorted(steps)
    assert all(path.name in text for path in TEMPLATES.values())


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell 5.1")
@pytest.mark.parametrize("name", ["switch_login.ps1", "setup_aion_web.ps1"])
def test_scripts_parse_in_windows_powershell(name: str) -> None:
    command = (
        "$e = $null; [void][Management.Automation.Language.Parser]::ParseFile("
        f"'{AIOM / name}', [ref]$null, [ref]$e); $e | ForEach-Object {{ $_.Message }}; exit $e.Count"
    )
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout


# ---------------------------------------------------------------- nginx


class Cockpit(BaseHTTPRequestHandler):
    """Stands in for the read-only API: reads the address the way ``aion.cockpit.api.dispatch`` does."""

    seen: list[str] = []

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        path = unquote(urlparse(self.path).path or "/")
        Cockpit.seen.append(path)
        body = json.dumps({"cockpit": path}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Visitor:
    def __init__(self, port: int) -> None:
        self.port, self.cookies = port, {}

    def call(self, method: str, path: str, body: Any = None, **headers: str) -> tuple[int, Any, http.client.HTTPMessage]:
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        conn = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=10, context=context)
        send = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())}
        raw = None
        if isinstance(body, dict):
            form = path.startswith("/_gate/")
            raw = urlencode(body) if form else json.dumps(body)
            send["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        send.update({key.replace("_", "-"): value for key, value in headers.items()})
        conn.request(method, path, raw, send)
        res = conn.getresponse()
        data = res.read()
        for line in res.headers.get_all("Set-Cookie") or []:
            assert "HttpOnly" in line and "Secure" in line
            name, _, value = line.split(";")[0].partition("=")
            self.cookies[name] = value
        conn.close()
        try:
            return res.status, json.loads(data), res.headers
        except ValueError:
            return res.status, data.decode("utf-8", "replace"), res.headers

    def get(self, path: str, **headers: str) -> int:
        return self.call("GET", path, **headers)[0]

    def login(self, user: str) -> Visitor:
        code, _, headers = self.call("POST", "/_gate/login", {"username": user, "password": PW})
        assert (code, headers["Location"]) == (303, "/")
        return self


def _run(server: HTTPServer) -> int:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return int(server.server_address[1])


def _answer(_question: str, thinking: Callable[[], None], _user: str) -> Outcome:
    thinking()
    return Outcome("answered", "ok", "好")


@pytest.fixture
def backend() -> Iterator[HTTPServer]:
    """What answers on :8766. ``TestRealCockpitDownloads`` puts the real read-only API here."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Cockpit)
    yield server
    server.server_close()


@contextmanager
def web_stack(tmp_path: Path, backend: HTTPServer, *, rate: str = "20r/s") -> Iterator[Callable[[str], int]]:
    """Everything on aiom that answers a browser, under ``tmp_path``. The real browsers of LAN-260 use it too;
    they open pages faster than a person, which is what ``rate`` is for."""
    if NGINX is None or OPENSSL is None:
        pytest.skip("needs nginx and openssl")
    nginx, openssl = NGINX, OPENSSL
    (tmp_path / "conf" / "tls").mkdir(parents=True)
    (tmp_path / "logs").mkdir()
    (tmp_path / "conf" / "mime.types").write_text("types { text/html html; }\n")
    subprocess.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost",
         "-keyout", str(tmp_path / "conf/tls/server.key"), "-out", str(tmp_path / "conf/tls/server.crt")],
        check=True, capture_output=True,
    )  # fmt: skip

    store = Store(tmp_path / "auth" / "auth.db", create=True)
    for user, role, can_ask in (("boss", "admin", False), ("ann", "viewer", False), ("bob", "viewer", True)):
        store.create_account(user, password=PW, role=role, can_ask=can_ask, must_change=False, actor="test")
    gate.GateConfig(gate.hash_code(CODE, iterations=1000), b"k" * 32).save(tmp_path / "gate.json")
    # Its own folder for holds: never those of the clone it runs from.
    sign_in = auth.serve(auth.Accounts(tmp_path / "auth" / "auth.db"), 0, holds_roots=lambda: (tmp_path, tmp_path))
    jobs = qa.JobQueue(_answer)
    jobs.start()
    asks = qa.make_handler(
        enabled=True,
        access=qa.Access(tmp_path / "gate.json", tmp_path / "qa-state.json"),
        jobs=jobs,
        model_online=lambda: True,
        account=lambda *a: qa.ask_sign_in(*a, port=sign_in.server_address[1]),
    )
    servers: list[Any] = [
        backend,
        gate.serve(gate.Gate(tmp_path / "gate.json", tmp_path / "state.json"), 0),
        qa.QaServer(("127.0.0.1", 0), asks),
        sign_in,
    ]
    ports: dict[str, int] = dict(zip(("8766", "8767", "8769", "8770"), map(_run, servers), strict=True))
    running: list[tuple[list[str], subprocess.Popen[bytes]]] = []

    def start(mode: str) -> int:
        plain, tls = _port(), _port()
        text = TEMPLATES[mode].read_text(encoding="utf-8")
        for old, new in (
            ("listen 80 default_server;", f"listen 127.0.0.1:{plain} default_server;"),
            ("listen 443 ssl default_server;", f"listen 127.0.0.1:{tls} ssl default_server;"),
            # The runner's nginx may predate this directive (1.25.1); aiom has 1.30.7.
            ("http2 on;", ""),
            ("rate=20r/s;", f"rate={rate};"),
            # Linux packages compile in temp folders that only root may write.
            ("http {\n", "http {\n" + "".join(f"    {k}_temp_path temp_{k};\n" for k in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))),
        ):
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        text = re.sub(r"127\.0\.0\.1:(87\d\d)", lambda m: f"127.0.0.1:{ports[m.group(1)]}", text)
        (tmp_path / "conf" / "nginx.conf").write_text(text, encoding="utf-8")
        args = [nginx, "-p", f"{tmp_path}/", "-c", "conf/nginx.conf"]
        tested = subprocess.run([*args, "-t"], capture_output=True, text=True, check=False)
        assert tested.returncode == 0, tested.stderr
        running.append((args, subprocess.Popen([*args, "-g", "daemon off;"], stderr=subprocess.DEVNULL)))
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", tls), timeout=1).close()
                return tls
            except OSError:
                time.sleep(0.05)
        raise AssertionError("nginx did not start")

    try:
        yield start
    finally:
        for args, process in running:
            if os.name == "nt":  # ending only the master leaves its worker on the port
                subprocess.run([*args, "-s", "stop"], check=False, capture_output=True)
            else:
                process.terminate()
            process.wait(timeout=10)
        for server in servers:
            server.shutdown()
            server.server_close()


@pytest.fixture
def stack(tmp_path: Path, backend: HTTPServer) -> Iterator[Callable[[str], int]]:
    Cockpit.seen = []
    with web_stack(tmp_path, backend) as start:
        yield start


# Ways to write the download address that nginx, or the cockpit behind it, may read differently.
ODD_EXPORTS = (
    "/export/registration.xlsx?date=2026-12-18", "/export/backup/2026-12-18/dev-01.cfg", "/export/something-new",
    "//export/registration.xlsx", "/%65xport/registration.xlsx", "/export%2fregistration.xlsx", "/./export/registration.xlsx",
    "/deck/../export/registration.xlsx", "//x/export/registration.xlsx", "/%2565xport/registration.xlsx",
    "/export;x/registration.xlsx", "/EXPORT/registration.xlsx", "/api/../export/registration.xlsx", "/_gate/../export/registration.xlsx",
)  # fmt: skip


def test_accounts_who_may_open_what(stack: Callable[[str], int], tmp_path: Path) -> None:
    port = stack("accounts")
    nobody = Visitor(port)
    code, page, headers = nobody.call("GET", "/_gate/")
    assert (code, headers["X-Aion-Gate"]) == (200, "accounts") and "用户名" in page
    assert headers["Location"] is None and nobody.call("GET", "/deck?a=1&b=2")[2]["Location"].endswith("/_gate/?to=/deck?a=1&b=2")
    for path in ("/api/days", "/api/auth/me", "/api/auth/accounts", "/api/qa/status", *ODD_EXPORTS):
        assert nobody.get(path) in (302, 401, 404), path
    for path in ("/_gate/auth", "/_gate/auth-export", "/_gate/auth-ask", "/_gate/auth-admin", "/_gate/anything"):
        assert nobody.get(path) == 404  # internal, or not there
    assert Cockpit.seen == []

    ann = Visitor(port).login("ann")
    assert ann.get("/deck") == ann.get("/api/days") == 200
    assert ann.call("GET", "/api/auth/me")[1]["username"] == "ann"
    assert ann.get("/api/auth/accounts") == 403
    assert ann.call("POST", "/api/auth/update", {"username": "ann", "role": "admin"})[0] == 403
    assert ann.call("GET", "/export/registration.xlsx")[:2] == (403, {"error": "forbidden"})
    for path in ODD_EXPORTS:
        ann.get(path)
    assert [p for p in Cockpit.seen if p.startswith("/export/")] == []

    boss = Visitor(port).login("boss")
    assert boss.call("GET", "/export/registration.xlsx?date=2026-12-18")[:2] == (200, {"cockpit": "/export/registration.xlsx"})
    audit = boss.call("GET", "/api/auth/audit")[1]["rows"]
    assert ("export", "boss") in {(r["kind"], r["actor"]) for r in audit}
    # Through nginx the audit keeps which day's file it was (LAN-234), also where the address has two slashes.
    exports = [(r["kind"], r["actor"], r["target"]) for r in audit]
    assert ("export", "boss", "/export/registration.xlsx?date=2026-12-18") in exports
    assert ("export_denied", "ann", "/export/registration.xlsx?date=2026-12-18") in exports
    assert not [row for row in exports if row[0].startswith("export") and not row[2].startswith("/export/")]
    assert boss.call("POST", "/api/auth/kick", {"username": "ann"})[0] == 200
    assert ann.get("/api/days") == 401


def test_accounts_questions_follow_the_account(stack: Callable[[str], int], tmp_path: Path) -> None:
    port = stack("accounts")
    ann, bob = Visitor(port).login("ann"), Visitor(port).login("bob")
    status = ann.call("GET", "/api/qa/status")[1]
    assert (status["accounts"], status["signed_in"], status["passcode_required"]) == (True, False, False)
    assert ann.call("POST", "/api/qa/ask", {"question": "q"})[:2] == (403, {"error": "ask_off"})
    # Neither the old passcode nor a header of the visitor's own gets past the account.
    assert ann.call("POST", "/api/qa/login", {"code": CODE})[0] == 404
    assert ann.call("POST", "/api/qa/ask", {"question": "q"}, X_Aion_Gate="1", X_Aion_User="bob")[0] == 403
    code, asked, _ = bob.call("POST", "/api/qa/ask", {"question": "q"})
    assert code == 202 and bob.get(f"/api/qa/answer?id={asked['id']}") == 200
    rows = Store(tmp_path / "auth" / "auth.db").read_audit(kind="ask")
    assert [row["actor"] for row in rows] == ["bob"]


def test_accounts_an_open_page_is_nothing_done(stack: Callable[[str], int], tmp_path: Path) -> None:
    """LAN-235: what the page says of the last thing done gets through nginx and the Q&A service."""
    port = stack("accounts")
    boss, ann = Visitor(port).login("boss"), Visitor(port).login("ann")
    db = sqlite3.connect(tmp_path / "auth" / "auth.db", isolation_level=None)

    def seen(user: str) -> float:
        return db.execute("SELECT MAX(seen_at) FROM sessions WHERE username = ?", (user,)).fetchone()[0]

    db.execute("UPDATE sessions SET seen_at = seen_at - 3600")
    before = seen("boss"), seen("ann")
    for path in ("/deck", "/api/days", "/api/auth/me", "/api/auth/accounts", "/api/qa/status"):
        assert boss.call("GET", path, X_Aion_Idle="7000")[0] == 200, path
        assert seen("boss") == before[0], path
    assert ann.call("GET", "/api/days", X_Aion_Idle="7000")[0] == 200
    assert seen("ann") > before[1] + 3000  # a viewer's page may stay open
    for path in ("/api/auth/me", "/api/qa/status", "/api/days"):
        db.execute("UPDATE sessions SET seen_at = ?", (before[0],))
        assert boss.call("GET", path, X_Aion_Idle="1")[0] == 200
        assert seen("boss") > before[0] + 3000, path
    db.close()


# What a browser that has nothing kept asks for, in the order in which it learns of it: the page, its scripts and
# styles, then figures and fonts. At most this many per step; the browsers of LAN-260 count them on the real pages.
FIRST_OPENING = (1, 5, 18)


@pytest.mark.parametrize("mode", TEMPLATES)
def test_five_people_behind_one_address_open_the_cockpit_at_once(stack: Callable[[str], int], mode: str) -> None:
    """LAN-262: all of them for the first time and at the same moment. Nobody is refused; the limit on sign-ins stays."""
    port = stack(mode)
    first = Visitor(port)
    if mode == "accounts":
        first.login("ann")
    else:
        assert first.call("POST", "/_gate/login", {"code": CODE})[0] in (302, 303)
    count = sum(FIRST_OPENING)
    steps, codes = threading.Barrier(5 * count), []

    def ask(person: int, step: int) -> None:
        visitor = Visitor(port)
        visitor.cookies = dict(first.cookies)
        for now in range(len(FIRST_OPENING)):
            steps.wait(30)
            if now == step:
                codes.append(visitor.get(f"/assets/{person}-{step}.js" if step == 1 else "/api/days" if step else "/next"))

    threads = [
        threading.Thread(target=ask, args=(person, step), daemon=True)
        for person in range(5) for step, size in enumerate(FIRST_OPENING) for _ in range(size)
    ]  # fmt: skip
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert codes == [200] * (5 * count), {code: codes.count(code) for code in set(codes)}
    text = _active(TEMPLATES[mode])
    assert "zone=aion_login:10m rate=6r/m;" in text
    assert set(re.findall(r"zone=aion_login burst=(\d+)", text)) == ({"5"} if mode == "accounts" else {"2", "4"})


def test_every_service_behind_nginx_lets_as_many_wait_as_nginx_sends() -> None:
    """LAN-262: with 5 places the gate, one thread for everybody, let a hundred requests wait six seconds or fail."""
    most = max(int(n) for path in TEMPLATES.values() for n in re.findall(r"limit_conn aion_conn (\d+)", _active(path)))
    for server in (cockpit.CockpitServer, auth.AuthServer, qa.QaServer, gate.GateServer):
        assert server.request_queue_size >= most, server


def test_too_many_sign_ins_are_told_so_in_words(stack: Callable[[str], int]) -> None:
    """LAN-261: one address may try five times at once and then every ten seconds. It used to end on a page in English."""
    for mode, tries in (("accounts", 6), ("gate", 3)):
        visitor = Visitor(stack(mode))
        codes = [visitor.call("POST", "/_gate/login", {"username": "x", "code": "x"})[0] for _ in range(tries)]
        assert 429 not in codes, codes
        code, page, headers = visitor.call("POST", "/_gate/login", {"username": "x", "code": "x"})
        assert code == 429 and "操作太频繁，请过一分钟再试。" in page and "<html lang=\"zh-CN\">" in page
        assert headers["Content-Type"].startswith("text/html") and headers["X-Frame-Options"] == "DENY"
        assert mode == "gate" or visitor.get("/_gate/") == 200  # the page itself stays there


def test_accounts_without_an_account_file_lets_nobody_in(stack: Callable[[str], int], tmp_path: Path) -> None:
    port = stack("accounts")
    ann = Visitor(port).login("ann")
    (tmp_path / "auth" / "auth.db").rename(tmp_path / "auth" / "gone.db")
    for path, want in (("/deck", 503), ("/_gate/", 503), ("/api/days", 503), ("/export/x", 503)):
        code, body, _ = ann.call("GET", path)
        assert code == want and body, path
    assert Cockpit.seen == []


_GZIP_CACHE = "private, max-age=31536000, immutable"
_GZIP_BODIES = {
    "/assets/app.js": (b"/*js*/" + b"x" * 400, "text/javascript"),
    "/assets/app.css": (b"/*css*/" + b"y" * 400, "text/css"),
    "/assets/app.json": (b'{"k":"' + b"z" * 400 + b'"}', "application/json"),
    "/assets/mark.svg": (b"<svg>" + b"<g/>" * 90 + b"</svg>", "image/svg+xml"),
    "/assets/tiny.js": (b"tiny", "text/javascript"),
}


class _AssetBackend(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        spec = _GZIP_BODIES.get(urlparse(self.path).path)
        if spec is None:
            self.send_error(404)
            return
        body, ctype = spec
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", _GZIP_CACHE)
        self.end_headers()
        self.wfile.write(body)


def _raw(port: int, path: str, cookie: str, encoding: str | None) -> tuple[int, bytes, http.client.HTTPMessage]:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=10, context=context)
    headers = {"Cookie": cookie}
    if encoding is not None:
        headers["Accept-Encoding"] = encoding
    conn.request("GET", path, headers=headers)
    res = conn.getresponse()
    got = res.status, res.read(), res.headers
    conn.close()
    return got


def test_gzip_encodes_js_css_json_and_svg(tmp_path: Path) -> None:
    """LAN-276: a gzip client gets the original bytes back; a plain client does not, and Cache-Control stays."""
    for path, (body, _ctype) in _GZIP_BODIES.items():
        assert (len(body) > 256) is (path != "/assets/tiny.js"), path
    server = ThreadingHTTPServer(("127.0.0.1", 0), _AssetBackend)
    with web_stack(tmp_path, server) as start:
        for mode in ("gate", "accounts"):
            port = start(mode)
            visitor = Visitor(port)
            if mode == "gate":
                assert visitor.call("POST", "/_gate/login", {"code": CODE})[0] in (302, 303)
            else:
                visitor.login("ann")
            cookie = "; ".join(f"{name}={value}" for name, value in visitor.cookies.items())
            for path, (body, _ctype) in _GZIP_BODIES.items():
                plain = _raw(port, path, cookie, None)
                packed = _raw(port, path, cookie, "gzip")
                assert plain[0] == packed[0] == 200, (mode, path, plain[0], packed[0])
                assert plain[2].get("Cache-Control") == packed[2].get("Cache-Control") == _GZIP_CACHE
                assert plain[1] == body, (mode, path)
                assert "gzip" not in (plain[2].get("Content-Encoding") or ""), (mode, path)
                if path == "/assets/tiny.js":
                    assert packed[2].get("Content-Encoding") in (None, "")
                    assert packed[1] == body
                    continue
                assert packed[2].get("Content-Encoding") == "gzip", (mode, path, dict(packed[2]))
                assert gzip.decompress(packed[1]) == body, (mode, path)


def test_gate_mode_is_as_before(stack: Callable[[str], int]) -> None:
    visitor = Visitor(stack("gate"))
    assert visitor.get("/api/days") == 401 and visitor.call("GET", "/_gate/")[2]["X-Aion-Gate"] == "1"
    assert visitor.call("POST", "/_gate/login", {"code": CODE})[0] in (302, 303)
    assert visitor.get("/api/days") == visitor.get("/export/registration.xlsx") == 200
    # Questions still need the passcode, whatever the visitor claims about accounts.
    assert visitor.call("POST", "/api/qa/ask", {"question": "q"}, X_Aion_Gate="accounts")[:2] == (403, {"error": "passcode_required"})
    assert visitor.call("POST", "/api/qa/login", {"code": CODE})[0] == 200
    assert visitor.call("POST", "/api/qa/ask", {"question": "q"})[0] == 202


# ------------------------------------------- downloads, with the real cockpit

# Every file the cockpit hands out, under a made-up data root. Each holds the marker.
MARK = "FAKE-FILE-CONTENT"
DOWNLOADS = {
    "/export/daily_inspection.html?date=2026-12-18": "reports/2026-12-18/daily_inspection.html",
    "/export/registration.xlsx?date=2026-12-18": "reports/2026-12-18/registration.xlsx",
    "/export/backup/2026-12-18/dev-01.cfg": "backups/2026-12-18/dev-01.cfg",
}
# Other spellings of one address; ``{}`` is the part after ``/export/``.
SPELLINGS = (
    "//export/{}", "//x/export/{}", "/%65xport/{}", "/export%2f{}", "/./export/{}", "/deck/../export/{}",
    "/api/%2e%2e/export/{}", "https://localhost/export/{}",
)  # fmt: skip


def _spelled() -> list[str]:
    return [form.format(path.removeprefix("/export/")) for path in DOWNLOADS for form in SPELLINGS]


class TestRealCockpitDownloads:
    """A read-only account gets no file: real nginx, real sign-in service, real cockpit API."""

    @pytest.fixture
    def backend(self, tmp_path: Path) -> Iterator[HTTPServer]:
        root = tmp_path / "data-root"
        (root / "docs").mkdir(parents=True)
        (root / "docs" / "device-inventory.json").write_text(json.dumps([{"id": "dev-01"}]), encoding="utf-8")
        for name in DOWNLOADS.values():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(f"{MARK} {name}".encode())
        server = cockpit.serve(root, port=0, program_root=root)
        yield server
        server.server_close()

    def test_each_file_is_for_administrators_only(self, stack: Callable[[str], int]) -> None:
        port = stack("accounts")
        ann, bob, boss = (Visitor(port).login(user) for user in ("ann", "bob", "boss"))
        for path, name in DOWNLOADS.items():
            assert Visitor(port).call("GET", path)[:2] == (401, {"error": "unauthorized"}), path
            for reader in (ann, bob):  # bob has the Q&A switch, which gives no download either
                assert reader.call("GET", path)[:2] == (403, {"error": "forbidden"}), path
                assert reader.call("HEAD", path)[0] == 403, path
                assert reader.call("POST", path)[0] == 403, path
            code, body, headers = boss.call("GET", path)
            assert (code, body) == (200, f"{MARK} {name}"), path
            assert headers["Content-Disposition"].startswith("attachment; filename="), path
        # An export added later is closed to readers before anybody thinks of it.
        assert (ann.get("/export/something-new"), boss.get("/export/something-new")) == (403, 404)
        rows = boss.call("GET", "/api/auth/audit?kind=export_denied")[1]["rows"]
        assert set(DOWNLOADS) <= {row["target"] for row in rows}  # with the day (LAN-234)

    def test_no_spelling_of_an_address_hands_a_reader_a_file(self, stack: Callable[[str], int]) -> None:
        port = stack("accounts")
        ann, boss = Visitor(port).login("ann"), Visitor(port).login("boss")
        direct = [f"/{name}" for name in DOWNLOADS.values()]  # the folders themselves are not served
        for path in (*ODD_EXPORTS, *_spelled(), *direct):
            code, body, _ = ann.call("GET", path)
            assert code != 429 and MARK not in str(body), (path, code)
        # Control: many of these spellings do reach a file, for the account that may have it.
        reached = [path for path in _spelled() if MARK in str(boss.call("GET", path)[1])]
        assert len(reached) >= len(DOWNLOADS) * 4, reached

    def test_lan288_etag_requires_auth_before_304_behind_nginx(self, stack: Callable[[str], int]) -> None:
        """LAN-288: behind real nginx + accounts auth, unauthenticated If-None-Match gets 401, never 304."""
        port = stack("accounts")
        boss = Visitor(port).login("boss")
        ann = Visitor(port).login("ann")

        # Signed-in request receives weak ETag and private/no-store policy.
        code1, body1, headers1 = boss.call("GET", "/api/days", Accept_Encoding="gzip")
        assert code1 == 200 and isinstance(body1, (dict, str))
        etag = headers1.get("ETag")
        assert etag and etag.startswith('W/"'), dict(headers1)
        assert headers1.get("Cache-Control") == "private, no-store", dict(headers1)

        # Authenticated conditional request hits 304 through nginx (even with gzip enabled).
        code2, body2, headers2 = boss.call(
            "GET", "/api/days", If_None_Match=etag, Accept_Encoding="gzip"
        )
        assert code2 == 304 and body2 == "", (code2, body2)
        assert headers2.get("ETag") == etag
        assert headers2.get("Cache-Control") == "private, no-store"

        # Unauthenticated visitor reusing the valid ETag MUST get 401, never 304.
        anon = Visitor(port)
        code_anon, body_anon, _ = anon.call("GET", "/api/days", If_None_Match=etag)
        assert (code_anon, body_anon) == (401, {"error": "unauthorized"})

        # After logout, the revoked session cookie + valid ETag MUST get 401, never 304.
        assert boss.call("POST", "/_gate/logout")[0] == 303
        code_after, body_after, _ = boss.call("GET", "/api/days", If_None_Match=etag)
        assert (code_after, body_after) == (401, {"error": "unauthorized"})

        # Non-admin requesting admin-only /api/auth/accounts with If-None-Match gets 403, never 304.
        code_forb, body_forb, headers_forb = ann.call(
            "GET", "/api/auth/accounts", If_None_Match="*"
        )
        assert (code_forb, body_forb) == (403, {"error": "forbidden"})
        assert headers_forb.get("Cache-Control") == "no-store"
