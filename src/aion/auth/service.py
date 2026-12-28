"""Sign-in service for personal accounts (LAN-215): 127.0.0.1 only, behind nginx.

Keeps the access gate's addresses, so nginx can switch between the two by upstream alone:

    GET  /_gate/auth          204 signed in, 401 not
    GET  /_gate/auth-admin    204 administrator, 403 signed in without the right, 401 not signed in
    GET  /_gate/auth-export   the same for every download; writes the audit row
    GET  /_gate/auth-ask      the same for the Q&A switch of the account
    GET  /_gate/              the page for where this visitor stands
    POST /_gate/login | totp | password | totp-setup | logout
    /api/auth/*               account management for the cockpit page, see ``aion.auth.api``

The ``auth*`` answers carry ``X-Aion-User``. nginx passes the address asked for in
``X-Original-URI``; without an account file every answer is 503, so nginx lets nobody in.
Threaded: one slow sign-in must not hold up the check nginx makes for everybody else.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import posixpath
import re
import sqlite3
import sys
import time
from collections.abc import Callable
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from aion.auth import api, pages, radius
from aion.auth.assist_run import AUDIT_TARGET, AssistRunControl
from aion.auth.assist_run import bad_value as assist_run_bad_value
from aion.auth.cli import DEFAULT_DB
from aion.auth.store import Account, AuthError, Policy, Session, Store
from aion.config import PROJECT_ROOT, ConfigError, resolve_data_root
from aion.demo.gate import GATE_PREFIX, GATE_TZ, IDLE_HEADER, FormHandler, client_ip, read_cookie

BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8770
API_PREFIX = "/api/auth/"
COOKIE_NAME = "aion_session"
MAX_BODY_BYTES = 4096
SOCKET_TIMEOUT_S = 10
ASK_PATH = "/api/qa/ask"
SESSION_S = Policy().session_s  # the cookie ends with the session

_STATUS = {"wrong": 401, "code_wrong": 401, "old_wrong": 401, "expired": 401, "locked": 403, "paused": 403}


def next_stage(account: Account, *, code_checked: bool) -> str:
    if account.totp_on and not code_checked:
        return "totp"
    return "change" if account.must_change and account.source == "local" else "full"


def same_site(headers: Any) -> bool:
    """False for a request another site started. The pages send no referrer, so ``Origin`` may be ``null``."""
    fetch_site = headers.get("Sec-Fetch-Site")
    if fetch_site is not None:
        return fetch_site in ("same-origin", "none")
    origin = headers.get("Origin")
    return origin in (None, "null") or urlparse(origin).netloc == headers.get("Host")


def idle_of(value: str | None) -> float:
    """Seconds since the person last did something (LAN-235), as the page says. No header: this request is the act.

    Whatever else stands there is no act: a page can only make a session end earlier with it.
    """
    if value is None:
        return 0
    return float(value) if value.isascii() and value.isdigit() and len(value) < 10 else math.inf


def split_uri(uri: str) -> tuple[str, str]:
    """Path as nginx reads it (unquoted, dots and double slashes folded) and raw query of what it was asked for."""
    parts = urlparse("/" + uri.lstrip("/") if uri.startswith("/") else uri)  # ``//export/x`` is a path, not a host
    return posixpath.normpath(unquote(parts.path)), parts.query


def download_of(uri: str, today: date) -> tuple[str, dict[str, Any]]:
    """What the audit keeps of a download: the path, with the day of the file (LAN-234).

    The day is read as the read-only API reads it: none means today, and one that is no date gets no file.
    That one is marked and its text is not kept. A backup has its day in the path.
    """
    from aion.cockpit.index import parse_iso_date

    asked, query = split_uri(uri)
    path = "".join(c for c in asked if c.isprintable())[:200]
    if not path.startswith("/export/") or path.startswith("/export/backup/"):
        return path, {}
    raw = parse_qs(query, keep_blank_values=True).get("date", [""])[0]
    try:
        day = parse_iso_date(raw) if raw else today
    except ValueError:
        return path, {"bad_date": True}
    return f"{path}?date={day.isoformat()}", {}


class Accounts:
    """The store, opened when the account file appears: ``init-admin`` needs no restart of the service."""

    def __init__(self, path: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._path, self.clock = path, clock
        self._store: Store | None = None

    def store(self) -> Store:
        if self._store is None or not self._path.exists():
            self._store = Store(self._path, clock=self.clock, radius=radius.checker(self._path.parent))
        return self._store


def default_holds_roots() -> tuple[Path, Path]:
    """Same roots the cockpit reads: data root first, then the program root."""
    return resolve_data_root(), PROJECT_ROOT


# Where a person may be sent after signing in: a page of the cockpit, nothing else. The text comes from outside,
# so it is held against what such an address looks like, not searched for what is wrong with it.
_PAGE = re.compile(r"/(?:deck|next)(?:[/?][\w\-./~%=&@+,:?]*)?", re.ASCII)
_UP = re.compile(r"\.\.|%2e", re.IGNORECASE)


def page_of(text: str) -> str:
    """The address asked for before the sign-in, or nothing when it is not one of a page here (LAN-261)."""
    return text if len(text) <= 600 and _PAGE.fullmatch(text) and not _UP.search(text) else ""


def make_handler(
    accounts: Accounts,
    *,
    secure_cookie: bool = True,
    holds_roots: Callable[[], tuple[Path, Path]] | None = None,
    assist_run: AssistRunControl | None = None,
) -> type[BaseHTTPRequestHandler]:
    # LAN-237: one control for the whole service; it keeps the 60-second window and the one-at-a-time guard.
    control = assist_run or AssistRunControl()

    class AuthHandler(FormHandler):
        server_version = "aion-auth"
        sys_version = ""
        timeout = SOCKET_TIMEOUT_S

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
            return  # nginx logs the access, the audit the decisions

        # -------------------------------------------------------- answers

        def _send(
            self,
            code: int,
            body: bytes = b"",
            headers: dict[str, str] | None = None,
            content_type: str = "text/html; charset=utf-8",
        ) -> None:
            self.send_response(code)
            self.send_header("Cache-Control", "no-store")
            if body:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if body and self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code: int, value: dict[str, Any]) -> None:
            body = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self._send(code, body, content_type="application/json; charset=utf-8")

        def _go(self, where: str, token: str | None = None, *, stays: bool = False) -> None:
            headers = {"Location": where}
            if token is not None:
                # A viewer's page may stay open for days: the cookie then lives as long as the browser, the
                # session on this side still ends after two hours without a request.
                age = "" if token and stays else f"; Max-Age={SESSION_S if token else 0}"
                flags = "; Secure" if secure_cookie else ""
                headers["Set-Cookie"] = (
                    f"{COOKIE_NAME}={token}; Path=/{age}; HttpOnly; SameSite=Strict{flags}"
                )
            self._send(303, headers=headers)

        def _now(self) -> datetime:
            return datetime.fromtimestamp(accounts.clock(), GATE_TZ)

        def _token(self) -> str | None:
            return read_cookie(self.headers.get("Cookie"), COOKIE_NAME)

        def _session(self, store: Store) -> Session | None:
            return store.session(self._token(), idle_of(self.headers.get(IDLE_HEADER)))

        # ----------------------------------------------------------- entry

        def _guarded(self, work: Callable[[Store], None]) -> None:
            try:
                work(accounts.store())
            except (AuthError, sqlite3.Error) as exc:
                # No or damaged account file, or an account deleted mid-request: nobody gets in.
                print(f"[error] auth: {type(exc).__name__} {exc}", file=sys.stderr, flush=True)
                self._send(503)

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            path = urlparse(self.path).path
            if path.startswith(API_PREFIX):
                self._guarded(lambda store: self._api(store, path.removeprefix(API_PREFIX)))
                return
            checks: dict[str, Callable[[Account], bool]] = {
                "auth": lambda a: True,
                "auth-admin": lambda a: a.role == "admin",
                "auth-export": lambda a: a.role == "admin",
                "auth-ask": lambda a: a.can_ask,
            }
            name = path.removeprefix(f"{GATE_PREFIX}/")
            if path.startswith(f"{GATE_PREFIX}/") and name in checks:
                self._guarded(lambda store: self._check(store, name, checks[name]))
            elif path in (GATE_PREFIX, f"{GATE_PREFIX}/"):
                # nginx adds the address as it came, "&" included, so all of the query is it.
                to = page_of(self.path.partition("?")[2].removeprefix("to="))
                self._guarded(lambda store: self._home(self._session(store), to))
            elif path in (f"{GATE_PREFIX}/password", f"{GATE_PREFIX}/totp-setup"):
                self._guarded(lambda store: self._own(store, name))
            else:
                self._send(404)

        do_HEAD = do_GET  # noqa: N815

        def do_POST(self) -> None:  # noqa: N802 - stdlib name
            path = urlparse(self.path).path
            if path.startswith(API_PREFIX):
                self._guarded(lambda store: self._api(store, path.removeprefix(API_PREFIX)))
                return
            name = path.removeprefix(f"{GATE_PREFIX}/")
            actions: dict[str, Callable[[Store, dict[str, str]], None]] = {
                "login": self._login,
                "totp": self._totp,
                "password": self._password,
                "totp-setup": self._bind,
            }
            if name == "logout" and same_site(self.headers):
                self._guarded(self._logout)
                return
            if name not in actions and name != "logout":
                self._send(404)
                return
            form = self._form() if same_site(self.headers) else None
            if form is None or name == "logout":
                self._send(400, pages.login(self._now(), "invalid"))
                return
            self._guarded(lambda store: actions[name](store, form))

        def _body(self, wanted: str) -> bytes | None:
            raw_length = self.headers.get("Content-Length") or ""
            length = int(raw_length) if raw_length.isascii() and raw_length.isdigit() else 0
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not 0 < length <= MAX_BODY_BYTES or ctype != wanted:
                return None
            return self.take_body(length)

        def _form(self) -> dict[str, str] | None:
            body = self._body("application/x-www-form-urlencoded")
            if body is None:
                return None
            try:
                fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=4)
            except ValueError:
                return None
            return {key: values[0] for key, values in fields.items()}

        # ---------------------------------------------------------- checks

        def _check(self, store: Store, name: str, allowed: Callable[[Account], bool]) -> None:
            session = self._session(store)
            if session is None or session.stage != "full":
                self._send(401)
                return
            account, ok = session.account, allowed(session.account)
            uri = self.headers.get("X-Original-URI") or ""
            if name == "auth-export":
                # Authorization only, written before any file is sent. It is not a completed
                # transfer. The cockpit counts the bytes it actually writes onto the response.
                what, note = download_of(uri, date.today())
                kind = "export" if ok else "export_denied"
                store.audit(kind, actor=account.username, target=what, ip=client_ip(self), **note)
            elif name == "auth-ask" and ok and split_uri(uri)[0] == ASK_PATH:
                store.audit("ask", actor=account.username, ip=client_ip(self))
            self._send(204 if ok else 403, headers={"X-Aion-User": account.username})

        # ------------------------------------------------------ management

        def _holds_roots(self) -> tuple[Path, Path] | None:
            try:
                data_root, program_root = (holds_roots or default_holds_roots)()
                return Path(data_root), Path(program_root)
            except (ConfigError, OSError) as exc:
                print(f"[error] holds: {type(exc).__name__} {exc}", file=sys.stderr, flush=True)
                return None

        def _assist_run(self, store: Store, name: str, actor: str) -> None:
            """LAN-237: the state of the model pass, and the button that starts it. Administrators only."""
            roots = self._holds_roots()
            if name == api.ASSIST_READ:
                if roots is None:
                    self._json(503, {"error": "unavailable", "message": "AI 解读状态暂时不可用"})
                else:
                    self._json(200, control.view(roots))
                return
            note = {"actor": actor, "target": AUDIT_TARGET, "ip": client_ip(self)}
            raw = self._body("application/json") if same_site(self.headers) else None
            try:
                body = json.loads(raw) if raw is not None else None
            except ValueError:
                body = None
            if body != {}:  # nothing a request says reaches the task: the body is an empty object or it is refused
                store.audit("assist_run", result="bad_request", **note)
                self._json(*assist_run_bad_value())
            elif roots is None:
                store.audit("assist_run", result="unavailable", **note)
                self._json(503, {"error": "unavailable", "message": "AI 解读状态暂时不可用"})
            else:
                answer, result = control.start(roots)
                store.audit("assist_run", result=result, **note)
                self._json(*answer)

        def _api(self, store: Store, name: str) -> None:
            post = self.command == "POST"
            hold_names = (api.HOLD_READ, *api.HOLD_WRITES)
            known = (
                (*api.FIELDS, *api.HOLD_WRITES, api.ASSIST_START)
                if post
                else ("me", "accounts", "audit", api.HOLD_READ, api.ASSIST_READ)
            )
            session = self._session(store)
            if name not in known:
                self._json(404, {"error": "not_found"})
            elif session is None or session.stage != "full":
                self._json(401, {"error": "unauthorized"})
            elif name == "me":
                self._json(200, api.me(session.account))
            elif session.account.role != "admin":
                if name == api.ASSIST_START:  # the one place that starts a process: a refused try is recorded
                    store.audit("assist_run", actor=session.account.username, target=AUDIT_TARGET, ip=client_ip(self), result="denied")
                self._json(403, {"error": "forbidden"})
            elif name in (api.ASSIST_READ, api.ASSIST_START):
                self._assist_run(store, name, session.account.username)
            elif name in hold_names:
                body = None
                if post:
                    raw = self._body("application/json") if same_site(self.headers) else None
                    try:
                        body = json.loads(raw) if raw is not None else None
                    except ValueError:
                        body = None
                    if body is None:
                        self._json(400, {"error": "bad_value", "message": "填写的内容不能保存"})
                        return
                roots = self._holds_roots()
                if roots is None:
                    self._json(503, {"error": "unavailable", "message": "挂起清单暂时不可用"})
                    return
                self._json(*api.holds_request(store, name, body, session.account.username, client_ip(self), roots))
            elif not post:
                query = {key: values[0] for key, values in parse_qs(urlparse(self.path).query).items()}
                self._json(*api.read(store, name, query))
            else:
                # JSON from our own page only: another site cannot send this type without asking first.
                raw = self._body("application/json") if same_site(self.headers) else None
                try:
                    body = json.loads(raw) if raw is not None else None
                except ValueError:
                    body = None
                self._json(*api.change(store, name, body, session.account.username, client_ip(self)))

        # ----------------------------------------------------------- pages

        def _home(self, session: Session | None, to: str = "") -> None:
            if session is None:
                self._send(200, pages.login(self._now(), to=to))
            elif session.stage == "totp":
                self._send(200, pages.second_factor(self._now(), to=to))
            elif session.stage == "change":
                self._send(200, pages.forced_change(self._now(), to=to))
            else:
                self._go(to or "/")

        def _own(self, store: Store, name: str) -> None:
            """Pages of a signed-in person about the own account."""
            session = self._session(store)
            if session is None or session.stage != "full":
                self._go(f"{GATE_PREFIX}/")
            elif name == "password":
                local = session.account.source == "local"
                self._send(200, pages.change(self._now()) if local else pages.password_elsewhere(self._now()))
            elif session.account.totp_on:
                self._send(200, pages.totp_is_on(self._now()))
            else:
                user = session.account.username
                self._send(200, pages.bind_totp(self._now(), store.pending_totp(user), user))

        def _expired(self) -> None:
            self._send(401, pages.login(self._now(), "expired"))

        def _enter(self, store: Store, account: Account, to: str, *, code_checked: bool, **detail: Any) -> None:
            """Open the session for the next stage; the one used so far is void."""
            store.close_session(self._token(), client_ip(self))
            stage = next_stage(account, code_checked=code_checked)
            token = store.open_session(account.username, client_ip(self), stage, **detail)
            where = (to or "/") if stage == "full" else f"{GATE_PREFIX}/" + (f"?to={to}" if to else "")
            self._go(where, token, stays=stage == "full" and account.stays)

        def _login(self, store: Store, form: dict[str, str]) -> None:
            to = page_of(form.get("to", ""))
            result = store.authenticate(form.get("username", ""), form.get("password", ""), client_ip(self))
            if result.account is None:
                self._send(_STATUS[result.status], pages.login(self._now(), result.status, to=to))
                return
            self._enter(store, result.account, to, code_checked=False)

        def _totp(self, store: Store, form: dict[str, str]) -> None:
            session = self._session(store)
            if session is None or session.stage != "totp":
                self._expired()
                return
            to = page_of(form.get("to", ""))
            result = store.check_totp(session.account.username, form.get("code", ""), client_ip(self))
            if result.account is not None:
                self._enter(store, result.account, to, code_checked=True)
            elif result.status == "wrong":
                self._send(401, pages.second_factor(self._now(), "code_wrong", to=to))
            else:
                store.close_session(self._token())
                self._send(_STATUS[result.status], pages.login(self._now(), result.status, to=to))

        def _confirm(self, store: Store, session: Session, form: dict[str, str]) -> str | None:
            """The password again, before a change to the own account; counts towards the lock."""
            result = store.authenticate(session.account.username, form.get("old", ""), client_ip(self))
            return None if result.status == "ok" else ("old_wrong" if result.status == "wrong" else result.status)

        def _password(self, store: Store, form: dict[str, str]) -> None:
            session = self._session(store)
            if session is None or session.stage == "totp":
                self._expired()
                return
            if session.account.source != "local":
                self._send(403, pages.password_elsewhere(self._now()))
                return
            to = page_of(form.get("to", ""))
            new, why = form.get("new", ""), None
            if new != form.get("repeat", ""):
                why = "password_mismatch"
            elif session.stage == "full":
                why = self._confirm(store, session, form)
            if why is None:
                try:
                    if not store.change_password(session.account.username, new, ip=client_ip(self)):
                        self._expired()
                        return
                except AuthError as exc:
                    if str(exc) not in pages.MESSAGES:
                        raise
                    why = str(exc)
            if why is not None:
                own = session.stage == "full"
                page = pages.change(self._now(), why) if own else pages.forced_change(self._now(), why, to=to)
                self._send(_STATUS.get(why, 400), page)
                return
            # Both stages are past the second factor. Every old session is gone; this browser gets a new one.
            token = store.open_session(session.account.username, client_ip(self))
            self._go(to or "/", token, stays=session.account.stays)

        def _bind(self, store: Store, form: dict[str, str]) -> None:
            session = self._session(store)
            if session is None or session.stage != "full":
                self._expired()
                return
            user = session.account.username
            if session.account.totp_on:
                self._send(200, pages.totp_is_on(self._now()))
                return
            why = self._confirm(store, session, form)
            if why is None and not store.confirm_totp(user, form.get("code", ""), client_ip(self)):
                why = "code_wrong"
            if why is None:
                self._send(200, pages.totp_is_on(self._now()))
            else:
                self._send(_STATUS[why], pages.bind_totp(self._now(), store.pending_totp(user), user, why))

        def _logout(self, store: Store) -> None:
            store.close_session(self._token(), client_ip(self))
            self._go(f"{GATE_PREFIX}/", "")

    return AuthHandler


class AuthServer(ThreadingHTTPServer):
    # nginx asks here once for every file and every answer, so a few pages opened at once are a hundred questions (LAN-262).
    request_queue_size = 128
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second process share the port.
    allow_reuse_address = os.name != "nt"


def serve(
    accounts: Accounts,
    port: int = DEFAULT_PORT,
    *,
    secure_cookie: bool = True,
    holds_roots: Callable[[], tuple[Path, Path]] | None = None,
    assist_run: AssistRunControl | None = None,
) -> AuthServer:
    return AuthServer(
        (BIND_HOST, port),
        make_handler(accounts, secure_cookie=secure_cookie, holds_roots=holds_roots, assist_run=assist_run),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="serve_auth.py",
        description="Cockpit sign-in service for personal accounts (nginx auth_request). Binds 127.0.0.1 only.",
        epilog="Exit codes: 0 = server stopped; 2 = invalid arguments or the port is taken.",
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"account file (default {DEFAULT_DB})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--insecure-cookie", action="store_true", help="omit the Secure flag (local test only)")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0) if exc.code in (0, 2) else 2
    if not 1 <= args.port <= 65535:
        print(f"[error] --port out of range: {args.port}", file=sys.stderr)
        return 2
    try:
        httpd = serve(Accounts(args.db), args.port, secure_cookie=not args.insecure_cookie)
    except OSError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    print(f"[ok] sign-in http://{BIND_HOST}:{httpd.server_address[1]}{GATE_PREFIX}/ accounts={args.db}", flush=True)
    if not args.db.exists():
        print("[warn] no account file yet: nobody can sign in until manage_accounts.py init-admin", file=sys.stderr)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[ok] stopped")
    finally:
        httpd.server_close()
    return 0
