"""Access gate for the public cloud demo (LAN-156).

A small stdlib HTTP service that nginx consults with ``auth_request`` before it
serves any cockpit page, asset, API call or export. It binds 127.0.0.1 only.

* The visitor types an access code on ``/_gate/``. Only a PBKDF2 hash of the code
  lives on the server (``gate.json``); the code is never in the repository.
* A wrong code counts against the client address nginx passes in ``X-Real-IP``.
  The second wrong code within the window locks that address. The lock survives
  restarts and is lifted only by ``demo_gate.py unlock`` on the server.
* Circuit breaker: when many wrong codes arrive from any addresses in a short
  window, every new login is refused for a while, even with the right code.
  Sessions already issued keep working, so a flood cannot lock the owner out of a
  demo that is already open.
* A right code returns an HMAC-signed, time-limited session cookie (HttpOnly,
  Secure, SameSite=Strict). Rotating the secret signs everybody out.

Log lines on stderr (journald) carry ``gate FAIL ip=...`` / ``gate LOCK ip=...`` so
fail2ban can also drop a locked address at the firewall.

Does not collect, does not call a model, does not read the data root.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import html
import ipaddress
import json
import os
import secrets
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from aion.demo.gate_mark import FAVICON_SVG, HERO_SVG, LIGHT_UP_CSS, WORDMARK_SVG
from aion.security_headers import SECURITY_HEADERS

BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8767
DEFAULT_MODE = "demo"
VALID_MODES = ("prod", "demo")
COOKIE_NAME = "aion_gate"
GATE_PREFIX = "/_gate"
IDLE_HEADER = "X-Aion-Idle"  # seconds since the person last did something, from the page (LAN-235); read by aion.auth

PBKDF2_ITERATIONS = 300_000
MIN_CODE_LENGTH = 6
MAX_CODE_LENGTH = 128
MAX_BODY_BYTES = 2048
SOCKET_TIMEOUT_S = 10
# What a refused request may still send before the connection closes (nginx lets 4 KB through).
MAX_LEFTOVER_BYTES = 8192
LEFTOVER_TIMEOUT_S = 2


@dataclass(frozen=True)
class Policy:
    max_fails_per_ip: int = 2
    fail_window_s: int = 24 * 3600
    lock_s: int = 0  # 0 = until an operator runs ``unlock``
    global_max_fails: int = 10
    global_window_s: int = 3600
    global_lock_s: int = 3600
    session_s: int = 8 * 3600


class GateError(Exception):
    pass


# ------------------------------------------------------------------ secrets


def hash_code(code: str, *, salt: bytes | None = None, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_code(code: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def validate_code(code: str) -> str:
    code = code.strip()
    if not MIN_CODE_LENGTH <= len(code) <= MAX_CODE_LENGTH:
        raise GateError(f"access code must be {MIN_CODE_LENGTH}-{MAX_CODE_LENGTH} characters")
    return code


@dataclass
class GateConfig:
    code_hash: str
    secret: bytes

    @classmethod
    def load(cls, path: Path) -> GateConfig:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(code_hash=str(raw["code_hash"]), secret=bytes.fromhex(str(raw["secret"])))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise GateError(f"gate config unreadable: {path} ({exc})") from exc

    def save(self, path: Path) -> None:
        _atomic_write(path, {"code_hash": self.code_hash, "secret": self.secret.hex()}, mode=0o600)


def _atomic_write(path: Path, payload: Any, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# -------------------------------------------------------------------- state


@dataclass
class GateState:
    """Failure history and locks. Re-read from disk on every login, so a CLI
    ``unlock`` takes effect without restarting the service."""

    fails: dict[str, list[float]] = field(default_factory=dict)
    locks: dict[str, float] = field(default_factory=dict)  # ip -> locked_at
    global_fails: list[float] = field(default_factory=list)
    global_lock_until: float = 0.0

    @classmethod
    def load(cls, path: Path) -> GateState:
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            # Fail closed: an unreadable state file must not silently clear the locks.
            raise GateError(f"gate state unreadable: {path} ({exc})") from exc
        return cls(
            fails={str(k): [float(t) for t in v] for k, v in dict(raw.get("fails", {})).items()},
            locks={str(k): float(v) for k, v in dict(raw.get("locks", {})).items()},
            global_fails=[float(t) for t in raw.get("global_fails", [])],
            global_lock_until=float(raw.get("global_lock_until", 0.0)),
        )

    def save(self, path: Path) -> None:
        _atomic_write(
            path,
            {
                "fails": self.fails,
                "locks": self.locks,
                "global_fails": self.global_fails,
                "global_lock_until": self.global_lock_until,
            },
        )

    def prune(self, now: float, policy: Policy) -> None:
        self.fails = {
            ip: kept for ip, ts in self.fails.items() if (kept := [t for t in ts if now - t < policy.fail_window_s])
        }
        if policy.lock_s > 0:
            self.locks = {ip: at for ip, at in self.locks.items() if now - at < policy.lock_s}
        self.global_fails = [t for t in self.global_fails if now - t < policy.global_window_s]


# ------------------------------------------------------------------ session


def issue_session(secret: bytes, now: float, ttl: int) -> str:
    exp = int(now) + ttl
    nonce = secrets.token_hex(8)
    body = f"{exp}.{nonce}"
    sig = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def session_valid(token: str, secret: bytes, now: float) -> bool:
    parts = token.split(".")
    # LAN-172: isascii() too. "²".isdigit() is True but int() rejects it, and
    # compare_digest raises TypeError on a non-ASCII str: both dropped the request.
    if len(parts) != 3 or not token.isascii() or not parts[0].isdigit():
        return False
    body = f"{parts[0]}.{parts[1]}"
    want = hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, parts[2]) and int(parts[0]) > now


def read_cookie(header: str | None, name: str = COOKIE_NAME) -> str | None:
    if not header:
        return None
    for part in header.split(";"):
        key, sep, value = part.strip().partition("=")
        if sep and key == name:
            return value
    return None


# --------------------------------------------------------------------- core


@dataclass(frozen=True)
class LoginResult:
    status: str  # ok | wrong | locked | paused | invalid
    remaining: int = 0
    token: str | None = None


class Gate:
    def __init__(
        self,
        config_path: Path,
        state_path: Path,
        policy: Policy | None = None,
        *,
        clock: Callable[[], float] = time.time,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.config_path = config_path
        self.state_path = state_path
        self.policy = policy or Policy()
        self.clock = clock
        self.log = log or (lambda line: print(line, file=sys.stderr, flush=True))
        self._config = GateConfig.load(config_path)
        self._config_mtime = config_path.stat().st_mtime_ns

    @property
    def config(self) -> GateConfig:
        """Reloaded when the file changes, so ``set-code`` / ``revoke`` apply without a restart."""
        try:
            mtime = self.config_path.stat().st_mtime_ns
        except OSError:
            return self._config
        if mtime != self._config_mtime:
            self._config = GateConfig.load(self.config_path)
            self._config_mtime = mtime
        return self._config

    def authorized(self, cookie_header: str | None) -> bool:
        token = read_cookie(cookie_header)
        return bool(token) and session_valid(token or "", self.config.secret, self.clock())

    def is_locked(self, ip: str) -> bool:
        state = GateState.load(self.state_path)
        state.prune(self.clock(), self.policy)
        return ip in state.locks

    def login(self, ip: str, code: str) -> LoginResult:
        now = self.clock()
        state = GateState.load(self.state_path)
        state.prune(now, self.policy)
        if ip in state.locks:
            self.log(f"gate DENY ip={ip} reason=locked")
            return LoginResult("locked")
        if state.global_lock_until > now:
            self.log(f"gate DENY ip={ip} reason=paused")
            return LoginResult("paused")
        if code and len(code) <= MAX_CODE_LENGTH and verify_code(code, self.config.code_hash):
            state.fails.pop(ip, None)
            state.save(self.state_path)
            self.log(f"gate OK ip={ip}")
            return LoginResult("ok", token=issue_session(self.config.secret, now, self.policy.session_s))

        history = state.fails.setdefault(ip, [])
        history.append(now)
        state.global_fails.append(now)
        remaining = max(0, self.policy.max_fails_per_ip - len(history))
        self.log(f"gate FAIL ip={ip} count={len(history)}")
        if remaining == 0:
            state.locks[ip] = now
            state.fails.pop(ip, None)
            self.log(f"gate LOCK ip={ip}")
        if len(state.global_fails) >= self.policy.global_max_fails and state.global_lock_until <= now:
            state.global_lock_until = now + self.policy.global_lock_s
            self.log(f"gate PAUSE all-logins seconds={self.policy.global_lock_s}")
        state.save(self.state_path)
        return LoginResult("locked" if remaining == 0 else "wrong", remaining=remaining)


# --------------------------------------------------------------------- HTTP

# ------------------------------------------------------------- gate page (LAN-171)
# What it says: docs/cockpit-content.md「登录」. How it feels: DESIGN.md. One self-contained document:
# inline <style> and SVG, base64 data: images only, zero script (CSP script-src 'self').

# Ambient time phases are chosen from the clock only, never from job state, so the
# page says nothing about the system. Fixed UTC+8: the owner's local time, and no
# tzdata dependency on Windows (aiom).
GATE_TZ = timezone(timedelta(hours=8))
PLACE = "内网生产环境"
PHASES = ("night", "patrol", "dawn", "day")


def time_phase(now: datetime) -> str:
    """Ambient phase in GATE_TZ: night 18:00-02:30, patrol 02:30-04:00, dawn 04:00-08:00, day 08:00-18:00.

    A naive ``now`` is taken as GATE_TZ local time.
    """
    local = now.astimezone(GATE_TZ) if now.tzinfo is not None else now
    minutes = local.hour * 60 + local.minute
    if minutes < 2 * 60 + 30:
        return "night"
    if minutes < 4 * 60:
        return "patrol"
    if minutes < 8 * 60:
        return "dawn"
    if minutes < 18 * 60:
        return "day"
    return "night"


# Said above the form, and at the foot of the page.
_MODE_COPY: dict[str, tuple[str, str]] = {
    "prod": ("", PLACE),
    "demo": ("<b>DEMO</b>演示环境 · 脱敏数据", "© 夜巡"),
}

_FAVICON_DATA_URI = "data:image/svg+xml;base64," + base64.b64encode(FAVICON_SVG.encode("utf-8")).decode("ascii")

# The dark board of DESIGN.md with nothing from outside. The horizon belongs to the footer: its light is a field of the
# same squares the mark is made of, so no line can run through the form; a low window scrolls instead.
_PAGE_CSS = """
:root{--ink:#f4f4f3;--ink-2:#b9b9b8;--ink-3:#959594;--line-2:rgba(255,255,255,.17);
--sans:"PingFang SC","Microsoft YaHei UI","Microsoft YaHei","Hiragino Sans GB","Noto Sans SC",system-ui,sans-serif;
--mono:ui-monospace,"Cascadia Mono","Consolas","SFMono-Regular",Menlo,monospace;--form-w:352px;
--glow:#fff;--glow-op:.1;--halo:1}
.ph-patrol{--glow:#ffb27a;--glow-op:.2}
.ph-dawn{--glow:#ff8f52;--glow-op:.4;--halo:.8}
.ph-day{--glow-op:.2;--halo:.55}
*{box-sizing:border-box}
html{background:#0b0b0b}
body{position:relative;margin:0;min-height:100vh;min-height:100dvh;display:grid;grid-template:1fr auto/minmax(0,1fr);overflow-x:hidden;
background:radial-gradient(60% 56% at 50% 32%,#181817,#0b0b0b);color:var(--ink);font:14px/1.7 var(--sans);-webkit-font-smoothing:antialiased}
.sr-only{position:absolute;width:1px;height:1px;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap}
.stage{position:relative;z-index:1;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:clamp(28px,6vh,64px) 24px 12px}
.brand{display:flex;flex-direction:column;align-items:center;text-align:center;margin-bottom:28px}
.mk{display:block;width:200px;height:200px;overflow:visible}
.halo{opacity:var(--halo)}
.wm{display:block;width:134px;height:64px;margin-top:12px}
.mode{display:flex;align-items:center;gap:8px;margin:0 0 14px;font-size:15px;text-align:center}
.mode b{padding:1px 6px;border:1px solid var(--line-2);border-radius:5px;font:400 12px/1.5 var(--mono);letter-spacing:.1em;color:var(--ink-2)}
.card{display:grid;gap:10px;width:var(--form-w);max-width:100%;margin:0}
.row{display:flex;height:48px;border:1px solid var(--line-2);border-radius:11px;background:#151515;overflow:hidden}
.row:focus-within{border-color:var(--ink);background:#1b1b1b}
.is-bad .row{border-color:rgba(255,106,43,.7)}
.is-bad .row:focus-within{border-color:#ff6a2b}
.row label{display:flex;flex:none;align-items:center;width:92px;padding-left:16px;color:var(--ink-3)}
.row input{flex:1;min-width:0;padding:0 14px 0 0;border:0;outline:0;background:none;color:var(--ink);font:16px/1 var(--sans)}
.row input:-webkit-autofill{-webkit-text-fill-color:var(--ink);box-shadow:inset 0 0 0 60px #1b1b1b;caret-color:var(--ink)}
.card button{height:48px;border:0;border-radius:11px;background:linear-gradient(180deg,#fff,#e6e6e4);color:#111;
font:600 15px/1 var(--sans);cursor:pointer}
.card button:hover{background:linear-gradient(180deg,#ebebe9,#d6d6d4)}
.card button:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.strip{grid-template-columns:minmax(0,1fr) 84px}
.strip .row label{width:auto;padding-right:14px}
.msg{display:flex;align-items:baseline;gap:9px;max-width:min(100%,560px);margin-top:14px}
.msg::before{content:"";flex:none;width:7px;height:7px;border-radius:2px;background:#ff6a2b;transform:translateY(-1px)}
.hint{max-width:var(--form-w);margin:14px 0 0;font-size:13px;text-align:center;text-wrap:balance;color:var(--ink-3)}
.ground{position:relative;display:grid;align-items:end;justify-items:center;height:clamp(96px,20vh,200px);font-size:12px;line-height:44px;color:var(--ink-3)}
.ground::before{content:"";position:absolute;inset:0 0 44px;opacity:var(--glow-op);
background:radial-gradient(56% 100% at 50% 100%,var(--glow),transparent);
--grid:repeating-linear-gradient(90deg,#000 0 8px,transparent 8px 10px),repeating-linear-gradient(0deg,#000 0 8px,transparent 8px 10px);
-webkit-mask-image:var(--grid);-webkit-mask-composite:source-in;mask-image:var(--grid);mask-composite:intersect}
.ground::after{content:"";position:absolute;left:0;right:0;bottom:43px;height:1px;
background:linear-gradient(90deg,transparent 8%,rgba(255,255,255,.34) 50%,transparent 92%)}
@media (max-height:760px){.mk{width:100px;height:100px}.wm{width:100px;height:48px;margin-top:8px}.brand{margin-bottom:18px}
.stage{padding-top:20px}.ground{height:84px}}
@media (forced-colors:active){
.row,.card button{border:1px solid CanvasText}
.row:focus-within,.card button:focus-visible{outline:2px solid Highlight;outline-offset:-2px}}
""".strip() + LIGHT_UP_CSS

_FORM = (
    f'<form class="card strip" method="post" action="{GATE_PREFIX}/login" autocomplete="off">'
    '<div class="row"><label for="code">门禁码</label>'
    f'<input id="code" name="code" type="password" inputmode="text" maxlength="{MAX_CODE_LENGTH}" required autofocus></div>'
    '<button type="submit">进入</button>'
    "</form>"
)

_MESSAGES = {
    "wrong": "门禁码不正确，还可再试 {remaining} 次。",
    "locked": "当前网络地址已被锁定，请联系管理员解锁。",
    "paused": "登录失败次数过多，已暂停所有新的登录，请稍后再试。",
    "invalid": "请求无效，请刷新页面后重试。",
}

_LOCK_HINT = "多次输错将锁定当前网络地址，需联系管理员解锁。"


def page_shell(
    *, phase: str, classes: list[str], subtitle: str, content: str, foot: str = PLACE, extra_css: str = ""
) -> bytes:
    """The whole document around a form. Also used by the personal sign-in pages (LAN-215).

    ``subtitle``: the step or the demo badge above the form; empty where the page is just the way in.
    The mark lights up where nothing has gone wrong and no step is under way (class ``lit``).
    """
    page = (
        "<!doctype html>\n"
        f'<html lang="zh-CN" class="ph-{phase}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="robots" content="noindex, nofollow">\n<meta name="color-scheme" content="dark">\n'
        f'<link rel="icon" type="image/svg+xml" href="{_FAVICON_DATA_URI}">\n'
        "<title>夜巡 · 网络巡检驾驶舱</title>\n"
        f"<style>{_PAGE_CSS}{extra_css}</style>\n</head>\n"
        f'<body class="{" ".join(classes)}">\n'
        '<main class="stage">\n<header class="brand">\n'
        f"{HERO_SVG}\n{WORDMARK_SVG}\n"
        '<h1 class="sr-only">夜巡</h1>\n</header>\n'
        + (f'<p class="mode">{subtitle}</p>\n' if subtitle else "")
        + content
        + f'\n</main>\n<footer class="ground"><span>{foot}</span></footer>\n</body>\n</html>\n'
    )
    return page.encode("utf-8")


def render_page(
    policy: Policy,
    status: str | None = None,
    remaining: int = 0,
    *,
    mode: str = DEFAULT_MODE,
    now: datetime | None = None,
) -> bytes:
    """Render the gate page. ``now`` picks the ambient time phase (default: current time)."""
    del policy
    if mode not in _MODE_COPY:
        raise ValueError(f"unsupported gate mode: {mode}")
    phase = time_phase(now if now is not None else datetime.now(GATE_TZ))
    body_classes = [f"is-{mode}"]
    body_classes += ["is-bad", f"is-{status}"] if status in _MESSAGES else ["lit"]
    parts: list[str] = []
    if status != "locked":
        parts.append(_FORM)
    if status in _MESSAGES:
        parts.append(f'<div class="msg" role="alert">{html.escape(_MESSAGES[status].format(remaining=remaining))}</div>')
    parts.append(f'<p class="hint">{_LOCK_HINT}</p>')
    subtitle, foot = _MODE_COPY[mode]
    return page_shell(phase=phase, classes=body_classes, subtitle=subtitle, content="\n".join(parts), foot=foot)


def client_ip(handler: BaseHTTPRequestHandler) -> str:
    # nginx sets X-Real-IP from $remote_addr; the service is reachable from loopback only.
    raw = (handler.headers.get("X-Real-IP") or "").strip()
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return handler.client_address[0]


def same_site(headers: Any) -> bool:
    """False for a request another site started. The pages send no referrer, so ``Origin`` may be ``null``."""
    fetch_site = headers.get("Sec-Fetch-Site")
    if fetch_site is not None:
        return fetch_site in ("same-origin", "none")
    origin = headers.get("Origin")
    return origin in (None, "null") or urlparse(origin).netloc == headers.get("Host")


class FormHandler(BaseHTTPRequestHandler):
    """Takes in what is left of a request body before the connection closes.

    A form that is refused by its length or type is answered without being read. Closing with those
    bytes still unread makes the system reset the connection, and the reset can overtake the answer:
    the browser, or nginx, then sees a broken connection in place of the 400 page. The answer is out
    by the time this runs, so nobody waits for it.
    """

    _taken = 0

    def take_body(self, length: int) -> bytes:
        self._taken = length
        return self.rfile.read(length)

    def handle_one_request(self) -> None:
        super().handle_one_request()
        headers = getattr(self, "headers", None)  # absent when no request came in
        announced = (headers.get("Content-Length") or "") if headers is not None else ""
        if not (announced.isascii() and announced.isdigit()):
            return
        left = min(int(announced[:12]), MAX_LEFTOVER_BYTES) - self._taken
        if left <= 0:
            return
        # The limit is for all of it: a socket timeout alone starts over with every byte that arrives.
        end = time.monotonic() + LEFTOVER_TIMEOUT_S
        try:
            while left > 0 and (wait := end - time.monotonic()) > 0:
                self.connection.settimeout(wait)
                part = self.rfile.read1(left)
                if not part:
                    return
                left -= len(part)
        except OSError:
            pass  # the visitor has gone, or never sends the rest


def make_handler(
    gate: Gate, *, secure_cookie: bool = True, mode: str = DEFAULT_MODE
) -> type[BaseHTTPRequestHandler]:
    if mode not in _MODE_COPY:
        raise ValueError(f"unsupported gate mode: {mode}")
    status_codes = {"wrong": 401, "locked": 403, "paused": 503, "invalid": 400}

    class GateHandler(FormHandler):
        server_version = "aion-gate"
        sys_version = ""
        # The server is single-threaded. A connection that stops sending would
        # otherwise block every auth_request and login behind it.
        timeout = SOCKET_TIMEOUT_S

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
            return  # access lines come from nginx; gate decisions are logged by Gate

        def _send(self, code: int, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Cache-Control", "no-store")
            if body:
                self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            supplied = {key.lower() for key in (headers or {})}
            for key, value in SECURITY_HEADERS.items():
                if key.lower() not in supplied:
                    self.send_header(key, value)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if body and self.command != "HEAD":
                self.wfile.write(body)

        def _now(self) -> datetime:
            # The page's ambient phase follows the gate's (injectable) clock.
            return datetime.fromtimestamp(gate.clock(), GATE_TZ)

        def _cookie(self, value: str, max_age: int) -> str:
            flags = "; Secure" if secure_cookie else ""
            return f"{COOKIE_NAME}={value}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict{flags}"

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            path = urlparse(self.path).path
            if path == f"{GATE_PREFIX}/auth":
                self._send(204 if gate.authorized(self.headers.get("Cookie")) else 401)
            elif path in (GATE_PREFIX, f"{GATE_PREFIX}/"):
                if gate.authorized(self.headers.get("Cookie")):
                    self._send(303, headers={"Location": "/"})
                elif gate.is_locked(client_ip(self)):
                    self._send(403, render_page(gate.policy, "locked", mode=mode, now=self._now()))
                else:
                    self._send(200, render_page(gate.policy, mode=mode, now=self._now()))
            else:
                self._send(404)

        do_HEAD = do_GET  # noqa: N815

        def do_POST(self) -> None:  # noqa: N802 - stdlib name
            path = urlparse(self.path).path
            if path not in (f"{GATE_PREFIX}/logout", f"{GATE_PREFIX}/login"):
                self._send(404)
                return
            if not same_site(self.headers):
                self._send(400, render_page(gate.policy, "invalid", mode=mode, now=self._now()))
                return
            if path == f"{GATE_PREFIX}/logout":
                self._send(303, headers={"Location": f"{GATE_PREFIX}/", "Set-Cookie": self._cookie("", 0)})
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = -1
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not 0 < length <= MAX_BODY_BYTES or ctype != "application/x-www-form-urlencoded":
                self._send(400, render_page(gate.policy, "invalid", mode=mode, now=self._now()))
                return
            try:
                form = parse_qs(self.take_body(length).decode("utf-8", errors="replace"), max_num_fields=4)
            except ValueError:  # LAN-172: more than 4 fields; answer instead of dropping the request
                self._send(400, render_page(gate.policy, "invalid", mode=mode, now=self._now()))
                return
            code = (form.get("code") or [""])[0].strip()
            result = gate.login(client_ip(self), code)
            if result.status == "ok" and result.token:
                self._send(
                    303,
                    headers={"Location": "/", "Set-Cookie": self._cookie(result.token, gate.policy.session_s)},
                )
                return
            body = render_page(gate.policy, result.status, result.remaining, mode=mode, now=self._now())
            self._send(status_codes.get(result.status, 400), body)

    return GateHandler


class GateServer(HTTPServer):
    # Single-threaded on purpose: logins are serialised, so the state file has one writer.
    # nginx asks here once for every file of a page, so the whole of an office may stand in line at the same moment.
    # With the 5 places of the standard library some of them tried again a second later, or too late for nginx (LAN-262).
    request_queue_size = 128


def serve(
    gate: Gate, port: int = DEFAULT_PORT, *, secure_cookie: bool = True, mode: str = DEFAULT_MODE
) -> GateServer:
    return GateServer((BIND_HOST, port), make_handler(gate, secure_cookie=secure_cookie, mode=mode))


# ---------------------------------------------------------------------- CLI


def _read_new_code(stdin_code: bool) -> str:
    if stdin_code or not sys.stdin.isatty():
        return validate_code(sys.stdin.readline())
    first = getpass.getpass("New access code: ")
    if first != getpass.getpass("Repeat access code: "):
        raise GateError("codes do not match")
    return validate_code(first)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="demo_gate.py",
        description="Access gate for the public cloud demo (nginx auth_request). Binds 127.0.0.1 only.",
        epilog="Exit codes: 0 = ok / server stopped; 2 = invalid arguments or unreadable config/state.",
    )
    parser.add_argument("--config", type=Path, default=Path("/etc/aion-gate/gate.json"))
    parser.add_argument("--state", type=Path, default=Path("/var/lib/aion-gate/state.json"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_serve = sub.add_parser("serve", help="run the gate service")
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_serve.add_argument("--insecure-cookie", action="store_true", help="omit the Secure flag (local test only)")
    p_serve.add_argument(
        "--mode",
        choices=VALID_MODES,
        default=DEFAULT_MODE,
        help="gate page mode (prod or demo; default: demo)",
    )
    p_set = sub.add_parser("set-code", help="set the access code (prompt, or one line on stdin); signs everyone out")
    p_set.add_argument("--stdin", action="store_true", help="read the code from stdin")
    sub.add_parser("revoke", help="rotate the session secret; signs everyone out")
    p_unlock = sub.add_parser("unlock", help="lift address locks and the login pause")
    group = p_unlock.add_mutually_exclusive_group(required=True)
    group.add_argument("--ip")
    group.add_argument("--all", action="store_true")
    sub.add_parser("status", help="show locks, recent failures and the login pause")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0) if exc.code in (0, 2) else 2

    try:
        if args.cmd == "set-code":
            code = _read_new_code(args.stdin)
            GateConfig(code_hash=hash_code(code), secret=os.urandom(32)).save(args.config)
            print(f"[ok] access code set; sessions revoked: {args.config}")
            return 0
        if args.cmd == "revoke":
            cfg = GateConfig.load(args.config)
            cfg.secret = os.urandom(32)
            cfg.save(args.config)
            print("[ok] session secret rotated; everyone must enter the code again")
            return 0
        if args.cmd == "unlock":
            state = GateState.load(args.state)
            if args.all:
                state.locks.clear()
                state.fails.clear()
                state.global_fails.clear()
                state.global_lock_until = 0.0
            else:
                ip = str(ipaddress.ip_address(args.ip))
                state.locks.pop(ip, None)
                state.fails.pop(ip, None)
            state.save(args.state)
            print("[ok] unlocked; if fail2ban banned the address too: sudo fail2ban-client set aion-gate unbanip <ip>")
            return 0
        if args.cmd == "status":
            state = GateState.load(args.state)
            now = time.time()
            print(json.dumps(
                {
                    "locks": {ip: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at)) for ip, at in state.locks.items()},
                    "recent_fails": {ip: len(ts) for ip, ts in state.fails.items()},
                    "logins_paused_for_s": max(0, int(state.global_lock_until - now)),
                },
                ensure_ascii=False,
                indent=2,
            ))
            return 0
        # serve
        if not 1 <= args.port <= 65535:
            print(f"[error] --port out of range: {args.port}", file=sys.stderr)
            return 2
        gate = Gate(args.config, args.state)
        GateState.load(args.state)  # fail closed before accepting traffic
        httpd = serve(gate, args.port, secure_cookie=not args.insecure_cookie, mode=args.mode)
    except (GateError, ValueError, OSError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    host, port = httpd.server_address[:2]
    print(
        f"[ok] gate http://{host}:{port}{GATE_PREFIX}/ mode={args.mode} (auth_request target {GATE_PREFIX}/auth)",
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[ok] stopped")
    finally:
        httpd.server_close()
    return 0
