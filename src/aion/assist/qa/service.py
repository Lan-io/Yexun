"""Cockpit Q&A service (LAN-208): 127.0.0.1 only, behind nginx and the access gate.

Separate from the read-only cockpit API on purpose: this process may call the local model
and write its own records, the cockpit API may do neither.

    GET  /api/qa/status            what the page may show (no question data)
    POST /api/qa/login   {code}    passcode -> session cookie
    POST /api/qa/logout
    POST /api/qa/ask     {question} -> 202 {id}
    GET  /api/qa/answer?id=...     queued | thinking | done

Questions are answered one at a time by one worker. The passcode is separate from the access
code, stored as a hash by ``demo_gate.py set-code`` with the Q&A config path; without it every
question is refused. 403 (not 401) means "passcode needed": 401 belongs to the access gate.

Personal accounts (LAN-218): when nginx says so (``X-Aion-Gate: accounts``) the passcode is not
used. This service then asks the sign-in service itself, with the visitor's cookie, whether the
account may use Q&A, and records who asked. The header only picks which of the two checks
applies, so a forged one opens nothing; a user name sent by the caller is never read.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import queue
import secrets
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from aion.assist.channel import ChannelBusy, ModelChannel
from aion.assist.client import ChatClient, Transport, urllib_transport
from aion.assist.qa import records
from aion.assist.qa.docs_source import DocsSource
from aion.assist.qa.engine import REPLIES, Outcome, generate, local_host, prepare
from aion.assist.qa.router import Router, build_router
from aion.assist.qa.rules import redact
from aion.assist.run import AssistRefused
from aion.assist.settings import AssistSettings, parse_assist
from aion.config import PROJECT_ROOT, ConfigError, inventory_path, load_settings, resolve_data_root
from aion.demo.gate import IDLE_HEADER, FormHandler, Gate, GateError, LoginResult, Policy, client_ip, read_cookie, session_valid
from aion.inventory import InventoryError, load_inventory
from aion.license import enforce_license

BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8769
PREFIX = "/api/qa"
COOKIE_NAME = "aion_qa"
MAX_BODY_BYTES = 4096
SOCKET_TIMEOUT_S = 10
# The owner mistypes more often than anyone attacks: the access gate already stands in front.
POLICY = Policy(max_fails_per_ip=5, lock_s=3600)

MAX_PENDING = 3
RATE_LIMIT = 20
RATE_WINDOW_S = 600.0
KEEP_JOBS = 50
CHANNEL_WAIT_S = 900.0  # the longest queue item is well below this
PROBE_CACHE_S = 30.0
SIGN_IN_PORT = 8770
SIGN_IN_TIMEOUT_S = 5.0


class TooMany(Exception):
    """``args[0]``: "pending" or "rate"."""


@dataclass
class Job:
    id: str
    question: str
    user: str = ""  # who asked; empty behind the passcode
    state: str = "queued"  # queued | thinking | done
    outcome: Outcome | None = None


Answer = Callable[[str, Callable[[], None], str], Outcome]
# cookie, address asked for, client address -> status of the sign-in service, user name
AccountCheck = Callable[[str, str, str, "str | None"], tuple[int, str]]


class JobQueue:
    """One worker, bounded line, answers kept in memory only until pushed out by newer ones."""

    def __init__(self, answer: Answer, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._answer = answer
        self._clock = clock
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._asked: deque[float] = deque()
        self._line: queue.Queue[Job] = queue.Queue()

    def start(self) -> None:
        threading.Thread(target=self._work, name="qa-worker", daemon=True).start()

    def ask(self, question: str, user: str = "") -> Job:
        now = self._clock()
        with self._lock:
            while self._asked and now - self._asked[0] >= RATE_WINDOW_S:
                self._asked.popleft()
            if len(self._asked) >= RATE_LIMIT:
                raise TooMany("rate")
            if sum(job.state != "done" for job in self._jobs.values()) >= MAX_PENDING:
                raise TooMany("pending")
            self._asked.append(now)
            job = Job(secrets.token_hex(16), question, user)
            self._jobs[job.id] = job
            for old in [j.id for j in self._jobs.values() if j.state == "done"][: max(0, len(self._jobs) - KEEP_JOBS)]:
                del self._jobs[old]
        self._line.put(job)
        return job

    def get(self, job_id: str, user: str = "") -> Job | None:
        """The job, if this user asked it."""
        with self._lock:
            job = self._jobs.get(job_id)
        return job if job is not None and job.user == user else None

    def step(self) -> None:
        """Answer the next question in line (blocks until there is one)."""
        job = self._line.get()

        def thinking() -> None:
            job.state = "thinking"

        try:
            job.outcome = self._answer(job.question, thinking, job.user)
        except Exception as exc:  # one bad question must not stop the worker
            print(f"[error] qa: {type(exc).__name__}", file=sys.stderr, flush=True)
            job.outcome = Outcome("unavailable", "unavailable", REPLIES["unavailable"])
        job.state = "done"

    def _work(self) -> None:
        while True:
            self.step()


@dataclass
class Answerer:
    """Question text to recorded outcome: look up, take the model channel, generate."""

    root: Path
    settings: AssistSettings
    load_devices: Callable[[], list[dict[str, Any]]]
    router: Router
    docs: DocsSource
    channel: ModelChannel
    transport: Transport = urllib_transport
    now: Callable[[], datetime] = datetime.now
    _probe: tuple[float, bool] | None = field(default=None, init=False)

    def __call__(self, question: str, thinking: Callable[[], None], user: str = "") -> Outcome:
        started, moment = time.monotonic(), self.now()
        kept = redact(question)[:300]
        try:
            kept, outcome = self._run(question, moment, thinking)
        except Exception as exc:
            outcome = Outcome("unavailable", "unavailable", REPLIES["unavailable"], errors=[type(exc).__name__])
        try:
            records.append(self.root, kept, outcome, now=moment, seconds=time.monotonic() - started, user=user)
        except OSError as exc:
            print(f"[error] qa record: {type(exc).__name__}", file=sys.stderr, flush=True)
        return outcome

    def _run(self, question: str, moment: datetime, thinking: Callable[[], None]) -> tuple[str, Outcome]:
        devices = self.load_devices()
        prepared = prepare(
            question,
            router=self.router,
            docs=self.docs,
            root=self.root,
            inventory=devices,
            today=moment.date(),
            program_root=PROJECT_ROOT,
        )
        if prepared.final is not None:
            return prepared.question, prepared.final
        self.channel.announce()
        try:
            with self.channel.turn(question=True, wait_s=CHANNEL_WAIT_S):
                outcome = generate(
                    prepared, self.settings, inventory=devices, transport=self.transport, on_sent=thinking
                )
        except ChannelBusy:
            outcome = Outcome(
                "unavailable", "busy", REPLIES["busy"], day=prepared.day, label=prepared.label, errors=["channel busy"]
            )
        finally:
            self.channel.withdraw()
        names = {str(d.get("id")): str(d.get("hostname") or d.get("id")) for d in devices}
        for command in outcome.commands:
            command["hostname"] = names.get(command["device_id"], command["device_id"])
        return prepared.question, outcome

    def model_online(self) -> bool:
        """Short probe of the model host, reused for ``PROBE_CACHE_S``."""
        now = time.monotonic()
        if self._probe is None or now - self._probe[0] >= PROBE_CACHE_S:
            try:
                host = local_host(self.settings)
                online = ChatClient(host, host.read_token(), self.transport).probe()
            except (AssistRefused, ConfigError):
                online = False
            self._probe = (now, online)
        return self._probe[1]


class Access:
    """Passcode and sessions. The service starts without a passcode and refuses until one is set."""

    def __init__(self, config: Path, state: Path, *, required: bool = True, clock: Callable[[], float] = time.time) -> None:
        self._config, self._state, self._required, self._clock = config, state, required, clock
        self._gate: Gate | None = None
        self._lock = threading.Lock()  # one writer for the failure state

    def _current(self) -> Gate | None:
        if self._gate is None and self._config.exists():
            try:
                self._gate = Gate(self._config, self._state, POLICY, clock=self._clock)
            except GateError:
                return None
        return self._gate

    @property
    def required(self) -> bool:
        return self._required

    def passcode_set(self) -> bool:
        return not self._required or self._current() is not None

    def signed_in(self, cookie_header: str | None) -> bool:
        if not self._required:
            return True
        gate = self._current()
        if gate is None:
            return False
        try:
            token = read_cookie(cookie_header, COOKIE_NAME)
            return bool(token) and session_valid(token or "", gate.config.secret, self._clock())
        except GateError:
            return False

    def login(self, ip: str, code: str) -> LoginResult:
        with self._lock:
            gate = self._current()
            if gate is None:
                return LoginResult("invalid")
            try:
                return gate.login(ip, code)
            except GateError:
                return LoginResult("paused")


def ask_sign_in(
    cookie: str, asked: str, ip: str, idle: str | None = None, *, port: int = SIGN_IN_PORT
) -> tuple[int, str]:
    """May this session use Q&A? The sign-in service also writes the audit row for a question.

    ``idle`` goes along as the page sent it (LAN-235): an open page asks for the status every minute,
    and without it each of those would count as something the person did.
    """
    headers = {"Cookie": cookie, "X-Original-URI": asked, "X-Real-IP": ip}
    if idle is not None:
        headers[IDLE_HEADER] = idle if idle.isascii() and idle.isdigit() else "-"
    conn = http.client.HTTPConnection(BIND_HOST, port, timeout=SIGN_IN_TIMEOUT_S)
    try:
        conn.request("GET", "/_gate/auth-ask", headers=headers)
        reply = conn.getresponse()
        return reply.status, reply.getheader("X-Aion-User") or ""
    except (OSError, ValueError, http.client.HTTPException):
        return 503, ""
    finally:
        conn.close()


def _public(job: Job) -> dict[str, Any]:
    out: dict[str, Any] = {"id": job.id, "state": job.state}
    o = job.outcome
    if job.state == "done" and o is not None:
        out["answer"] = {
            "status": o.status,
            "code": o.code,
            "text": o.text,
            "sources": o.sources,
            "commands": o.commands,
            "day": o.day,
        }
    return out


def make_handler(
    *,
    enabled: bool,
    access: Access,
    jobs: JobQueue,
    model_online: Callable[[], bool],
    secure_cookie: bool = True,
    account: AccountCheck = ask_sign_in,
) -> type[BaseHTTPRequestHandler]:
    login_codes = {"wrong": 403, "locked": 403, "paused": 503, "invalid": 400}

    class QaHandler(FormHandler):
        server_version = "aion-qa"
        sys_version = ""
        timeout = SOCKET_TIMEOUT_S

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
            return  # nginx logs the access; questions go to the local record only

        def _send(self, code: int, payload: dict[str, Any], cookie: str | None = None) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            if cookie is not None:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(body)

        def _cookie(self, value: str, max_age: int) -> str:
            flags = "; Secure" if secure_cookie else ""
            return f"{COOKIE_NAME}={value}; Path={PREFIX}; Max-Age={max_age}; HttpOnly; SameSite=Strict{flags}"

        def _by_account(self) -> bool:
            return self.headers.get("X-Aion-Gate") == "accounts"

        def _account(self) -> tuple[bool, str] | None:
            """Whether the account may ask, and its name; ``None`` after the refusal has been sent."""
            idle = self.headers.get(IDLE_HEADER)
            code, user = account(self.headers.get("Cookie") or "", urlparse(self.path).path, client_ip(self), idle)
            if code == 204 and user:
                return True, user
            if code == 403:
                return False, user
            self._send(*((401, {"error": "unauthorized"}) if code == 401 else (503, {"error": "unavailable"})))
            return None

        def _asker(self) -> str | None:
            """Who may ask ("" behind the passcode); ``None`` after the refusal has been sent."""
            if not enabled:
                self._send(503, {"error": "disabled"})
            elif self._by_account():
                found = self._account()
                if found is None:
                    return None
                if found[0]:
                    return found[1]
                self._send(403, {"error": "ask_off"})
            elif not access.signed_in(self.headers.get("Cookie")):
                self._send(403, {"error": "passcode_required"})
            else:
                return ""
            return None

        def _status(self) -> None:
            by_account = self._by_account()
            if enabled and by_account:
                found = self._account()
                if found is None:
                    return
                signed_in = found[0]
            else:
                signed_in = enabled and not by_account and access.signed_in(self.headers.get("Cookie"))
            self._send(
                200,
                {
                    "enabled": enabled,
                    "accounts": by_account,
                    "passcode_required": access.required and not by_account,
                    "passcode_set": by_account or access.passcode_set(),
                    "signed_in": signed_in,
                    "model_online": model_online() if signed_in else None,
                },
            )

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            url = urlparse(self.path)
            if url.path == f"{PREFIX}/status":
                self._status()
            elif url.path == f"{PREFIX}/answer":
                user = self._asker()
                if user is None:
                    return
                job = jobs.get((parse_qs(url.query).get("id") or [""])[0], user)
                self._send(200, _public(job)) if job else self._send(404, {"error": "unknown_id"})
            else:
                self._send(404, {"error": "not_found"})

        def _body(self, key: str) -> str | None:
            """One string field of a JSON body; ``None`` after a 400."""
            raw_length = self.headers.get("Content-Length") or ""
            length = int(raw_length) if raw_length.isascii() and raw_length.isdigit() else -1
            # A cross-site form cannot send this type without a CORS preflight, which nothing here answers.
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            value: Any = None
            if 0 < length <= MAX_BODY_BYTES and ctype == "application/json":
                try:
                    payload = json.loads(self.take_body(length).decode("utf-8"))
                    value = payload.get(key) if isinstance(payload, dict) else None
                except (ValueError, RecursionError):
                    value = None
            if not isinstance(value, str):
                self._send(400, {"error": "bad_request"})
                return None
            return value

        def do_POST(self) -> None:  # noqa: N802 - stdlib name
            path = urlparse(self.path).path
            if path in (f"{PREFIX}/login", f"{PREFIX}/logout") and self._by_account():
                self._send(404, {"error": "not_found"})  # no second sign-in with personal accounts
            elif path == f"{PREFIX}/login":
                self._login()
            elif path == f"{PREFIX}/logout":
                self._send(200, {"signed_in": False}, self._cookie("", 0))
            elif path == f"{PREFIX}/ask":
                user = self._asker()
                if user is None:
                    return
                question = self._body("question")
                if question is None:
                    return
                try:
                    self._send(202, {"id": jobs.ask(question, user).id})
                except TooMany as exc:
                    self._send(429, {"error": str(exc)})
            else:
                self._send(404, {"error": "not_found"})

        def _login(self) -> None:
            if not enabled:
                self._send(503, {"error": "disabled"})
                return
            if not access.passcode_set():
                self._send(503, {"error": "passcode_not_set"})
                return
            code = self._body("code")
            if code is None:
                return
            result = access.login(client_ip(self), code.strip())
            if result.status == "ok" and result.token:
                self._send(200, {"signed_in": True}, self._cookie(result.token, POLICY.session_s))
            else:
                self._send(login_codes.get(result.status, 400), {"error": result.status, "remaining": result.remaining})

    return QaHandler


class QaServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second process share the port.
    allow_reuse_address = os.name != "nt"
    request_queue_size = 128  # as the other services behind nginx (LAN-262)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Cockpit Q&A service (LAN-208). Binds 127.0.0.1 only.")
    parser.add_argument("--config", type=Path, default=None, help="settings.yaml (default config/settings.yaml)")
    parser.add_argument("--gate-config", type=Path, required=True, help="passcode hash, written by demo_gate.py set-code")
    parser.add_argument("--gate-state", type=Path, required=True, help="failed sign-ins and locks")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--insecure-cookie", action="store_true", help="omit the Secure flag (local test only)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        raw = load_settings(args.config)
        enforce_license(raw)
        settings = parse_assist(raw.get("assist"), program_root=PROJECT_ROOT)
        root = resolve_data_root(raw)
        devices = inventory_path(raw)
        load_inventory(devices)
        answerer = Answerer(
            root=root,
            settings=settings,
            load_devices=lambda: load_inventory(devices),
            router=build_router(
                settings.qa.embedding_url,
                lambda why: print(f"[warn] embedding server: {why}", file=sys.stderr, flush=True),
            ),
            docs=DocsSource(PROJECT_ROOT),
            channel=ModelChannel(root),
        )
        answerer.channel.withdraw()  # left behind by a killed process
        jobs = JobQueue(answerer)
        enabled = settings.enabled and settings.qa.enabled
        handler = make_handler(
            enabled=enabled,
            access=Access(args.gate_config, args.gate_state, required=settings.qa.require_passcode),
            jobs=jobs,
            model_online=answerer.model_online,
            secure_cookie=not args.insecure_cookie,
        )
        server = QaServer((BIND_HOST, args.port), handler)
    except (ConfigError, InventoryError, OSError, OverflowError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    jobs.start()
    print(f"[ok] Q&A service http://{BIND_HOST}:{server.server_address[1]}{PREFIX}/ enabled={enabled}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[ok] stopped")
    finally:
        server.server_close()
    return 0
