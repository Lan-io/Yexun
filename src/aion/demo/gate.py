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

BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8767
DEFAULT_MODE = "demo"
VALID_MODES = ("prod", "demo")
COOKIE_NAME = "aion_gate"
GATE_PREFIX = "/_gate"

PBKDF2_ITERATIONS = 300_000
MIN_CODE_LENGTH = 6
MAX_CODE_LENGTH = 128
MAX_BODY_BYTES = 2048
SOCKET_TIMEOUT_S = 10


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
# Design: docs/designs/yexun-login.md (direction A 巡轨). One self-contained document:
# inline <style> and SVG, base64 data: images only, zero script (CSP script-src 'self').

# Ambient time phases are chosen from the clock only, never from job state, so the
# page says nothing about the system. Fixed UTC+8: the owner's local time, and no
# tzdata dependency on Windows (aiom).
GATE_TZ = timezone(timedelta(hours=8))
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


_MODE_COPY: dict[str, dict[str, str]] = {
    "prod": {"subtitle": "内网生产环境"},
    "demo": {"subtitle": "<b>DEMO</b>演示环境 · 脱敏数据"},
}

# Mark for the sign-in pages. Shapes and gradients are copied from
# docs/designs/assets/yexun-mark-hero.svg, which stays their only source (a test compares them).
# Added here only: the orbit track, and the trail behind the light during the patrol.
_HERO_DEFS = (
    '<defs><radialGradient id="yhm" gradientUnits="userSpaceOnUse" cx="53.66" cy="13.74" r="52">'
    '<stop offset="0.36" stop-color="#FFB388"/><stop offset="0.56" stop-color="#FFD2B6"/>'
    '<stop offset="0.7" stop-color="#F6EDE5"/><stop offset="0.8" stop-color="#E3E3E1"/>'
    '<stop offset="1" stop-color="#8E929B"/></radialGradient><radialGradient id="yhl">'
    '<stop offset="0" stop-color="#FFE0BF"/><stop offset="0.36" stop-color="#FF9A63"/>'
    '<stop offset="0.74" stop-color="#FF6A2B"/><stop offset="1" stop-color="#EA5216"/></radialGradient>'
    '<radialGradient id="yhe" gradientUnits="userSpaceOnUse" cx="53.66" cy="13.74" r="46">'
    '<stop offset=".1" stop-color="#FFB48A" stop-opacity=".12"/><stop offset=".6" stop-color="#C9CEDA" stop-opacity=".07"/>'
    '<stop offset="1" stop-color="#C9CEDA" stop-opacity=".045"/></radialGradient>'
    '<radialGradient id="yhr" gradientUnits="userSpaceOnUse" cx="53.66" cy="13.74" r="42">'
    '<stop offset=".4" stop-color="#FFF0E2"/><stop offset="1" stop-color="#FFE3CC" stop-opacity=".25"/></radialGradient>'
    '<clipPath id="yhc">'
    '<path d="M22.78 4.82A27.89 27.89 0 1 0 55.63 45.83A0.89 0.89 0 0 0 54.40 44.61A24.72 24.72 0 0 1 23.70 6.29A0.89 0.89 0 0 0 22.78 4.82Z"/>'
    '</clipPath><filter id="yhb" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation=".5"/></filter>'
    '<radialGradient id="yhg"><stop offset="0" stop-color="#FF6A2B" stop-opacity=".62"/>'
    '<stop offset=".22" stop-color="#FF6A2B" stop-opacity=".34"/><stop offset=".5" stop-color="#FF6A2B" stop-opacity=".1"/>'
    '<stop offset=".75" stop-color="#FF6A2B" stop-opacity=".025"/><stop offset="1" stop-color="#FF6A2B" stop-opacity="0"/>'
    '</radialGradient></defs>'
)
_HERO_SHAPES = (
    '<circle cx="31.90" cy="31.18" r="27.74" fill="url(#yhe)"/>'
    '<circle class="lampg" cx="53.66" cy="13.74" r="27" fill="url(#yhg)"/>'
    '<path d="M22.78 4.82A27.89 27.89 0 1 0 55.63 45.83A0.89 0.89 0 0 0 54.40 44.61A24.72 24.72 0 0 1 23.70 6.29A0.89 0.89 0 0 0 22.78 4.82Z" fill="url(#yhm)"/>'
    '<g clip-path="url(#yhc)">'
    '<path d="M54.40 44.61A24.72 24.72 0 0 1 23.70 6.29" fill="none" stroke="url(#yhr)" stroke-width="1.700" filter="url(#yhb)"/>'
    '</g><circle cx="53.66" cy="13.74" r="6.34" fill="url(#yhl)"/>'
)
_TRACK = (
    '<path class="track" d="M22.78 4.82A27.89 27.89 0 0 1 45.2 7.2M57.8 22.8A27.89 27.89 0 0 1 55.63 45.83"'
    ' fill="none" stroke="#555b68" stroke-width=".65" stroke-linecap="round"/>'
    '<path class="trail" d="M57.8 22.8A27.89 27.89 0 0 1 58.8 35.6" fill="none" stroke="#ff6a2b" stroke-width="1.6" stroke-linecap="round"/>'
)
_YEXUN_HERO_MARK_SVG = (
    f'<svg class="mk" viewBox="0 0 64 64" aria-hidden="true" focusable="false">{_HERO_DEFS}{_TRACK}{_HERO_SHAPES}</svg>'
)

# Synced from frontend/src/components/YexunWordmark.tsx (Noto Serif SC 900, 0.14em tracking).
_YEXUN_WORDMARK_VIEWBOX = "0 0 2095.0 958.5"
_YEXUN_WORDMARK_PATH = (
    "M357.0 0.5Q436.0 -2.5 480.5 12.5Q525.0 27.5 542.5 52.5Q560.0 77.5 556.0 103.0Q552.0 128.5 532.5 147.0"
    "Q513.0 165.5 483.5 168.5Q454.0 171.5 421.0 149.5Q418.0 122.5 408.0 95.5Q398.0 68.5 383.0 45.0"
    "Q368.0 21.5 351.0 5.5ZM446.0 455.5Q480.0 554.5 549.5 623.0Q619.0 691.5 723.5 733.0"
    "Q828.0 774.5 966.0 793.5L965.0 805.5Q913.0 822.5 887.0 859.0Q861.0 895.5 853.0 952.5"
    "Q727.0 914.5 646.0 848.0Q565.0 781.5 516.5 687.0Q468.0 592.5 437.0 470.5ZM713.0 332.5 787.0 258.5 "
    "910.0 369.5Q905.0 377.5 896.0 381.5Q887.0 385.5 868.0 387.5Q841.0 487.5 797.0 576.0"
    "Q753.0 664.5 684.5 738.5Q616.0 812.5 517.0 868.0Q418.0 923.5 282.0 958.5L275.0 947.5"
    "Q410.0 885.5 502.0 792.5Q594.0 699.5 648.5 582.5Q703.0 465.5 726.0 332.5ZM637.0 247.5"
    "Q634.0 257.5 624.0 263.0Q614.0 268.5 597.0 268.5Q546.0 398.5 474.5 494.0Q403.0 589.5 311.0 654.5"
    "L300.0 647.5Q332.0 591.5 361.5 517.5Q391.0 443.5 415.0 360.5Q439.0 277.5 452.0 193.5ZM797.0 332.5"
    "V360.5H481.0L494.0 332.5ZM505.0 411.5Q569.0 425.5 602.5 447.5Q636.0 469.5 646.0 494.0"
    "Q656.0 518.5 648.5 540.0Q641.0 561.5 622.0 574.0Q603.0 586.5 578.5 584.5Q554.0 582.5 530.0 559.5"
    "Q531.0 533.5 526.5 508.0Q522.0 482.5 514.0 458.5Q506.0 434.5 496.0 416.5ZM384.0 257.5"
    "Q380.0 267.5 369.5 272.0Q359.0 276.5 342.0 275.5Q277.0 393.5 192.5 477.0Q108.0 560.5 10.0 614.5"
    "L0.0 606.5Q39.0 557.5 78.0 490.5Q117.0 423.5 151.0 345.5Q185.0 267.5 207.0 187.5ZM311.0 450.5"
    "Q306.0 464.5 280.0 470.5V920.5Q279.0 925.5 261.5 934.0Q244.0 942.5 217.5 949.5Q191.0 956.5 163.0 956.5"
    "H136.0V446.5L172.0 399.5ZM805.0 54.5Q805.0 54.5 819.0 66.0Q833.0 77.5 854.0 95.5Q875.0 113.5 898.5 133.5"
    "Q922.0 153.5 940.0 171.5Q936.0 187.5 911.0 187.5H15.0L7.0 159.5H729.0ZM2072.0 75.5"
    "Q2069.0 85.5 2059.5 91.0Q2050.0 96.5 2033.0 95.5Q2019.0 114.5 1993.0 149.0Q1967.0 183.5 1935.0 224.5"
    "Q1903.0 265.5 1870.0 306.0Q1837.0 346.5 1809.0 378.5Q1909.0 423.5 1967.5 475.5"
    "Q2026.0 527.5 2051.0 578.0Q2076.0 628.5 2075.5 671.0Q2075.0 713.5 2056.0 741.0"
    "Q2037.0 768.5 2007.5 774.0Q1978.0 779.5 1945.0 756.5Q1942.0 715.5 1929.0 664.5"
    "Q1916.0 613.5 1894.0 561.5Q1872.0 509.5 1843.5 463.0Q1815.0 416.5 1780.0 383.5"
    "Q1795.0 341.5 1811.5 290.5Q1828.0 239.5 1843.5 188.5Q1859.0 137.5 1870.0 94.0Q1881.0 50.5 1886.0 22.5Z"
    "M1885.0 72.5Q1882.0 82.5 1872.5 88.0Q1863.0 93.5 1846.0 92.5Q1833.0 112.5 1808.5 147.0"
    "Q1784.0 181.5 1753.5 223.0Q1723.0 264.5 1692.0 305.0Q1661.0 345.5 1634.0 378.5"
    "Q1729.0 425.5 1783.5 478.0Q1838.0 530.5 1860.5 581.0Q1883.0 631.5 1881.5 673.5"
    "Q1880.0 715.5 1861.0 742.0Q1842.0 768.5 1813.0 774.0Q1784.0 779.5 1753.0 755.5"
    "Q1752.0 715.5 1741.0 665.5Q1730.0 615.5 1710.5 563.0Q1691.0 510.5 1664.5 463.5"
    "Q1638.0 416.5 1606.0 382.5Q1620.0 340.5 1635.0 289.5Q1650.0 238.5 1664.0 187.5"
    "Q1678.0 136.5 1688.0 93.0Q1698.0 49.5 1702.0 22.5ZM1705.0 70.5Q1698.0 93.5 1666.0 90.5"
    "Q1653.0 110.5 1630.0 145.5Q1607.0 180.5 1578.5 222.0Q1550.0 263.5 1520.5 304.5"
    "Q1491.0 345.5 1465.0 378.5Q1555.0 426.5 1606.5 479.5Q1658.0 532.5 1678.0 583.0"
    "Q1698.0 633.5 1694.5 675.5Q1691.0 717.5 1671.0 744.0Q1651.0 770.5 1621.5 774.5"
    "Q1592.0 778.5 1562.0 754.5Q1562.0 715.5 1553.5 665.5Q1545.0 615.5 1529.0 564.0"
    "Q1513.0 512.5 1490.0 465.0Q1467.0 417.5 1438.0 382.5Q1451.0 339.5 1464.0 288.5"
    "Q1477.0 237.5 1488.0 186.5Q1499.0 135.5 1507.0 92.5Q1515.0 49.5 1518.0 22.5ZM1338.0 705.5"
    "Q1353.0 705.5 1360.5 709.0Q1368.0 712.5 1378.0 721.5Q1417.0 758.5 1469.0 780.0"
    "Q1521.0 801.5 1598.0 809.5Q1675.0 817.5 1786.0 817.5Q1868.0 817.5 1940.5 815.5"
    "Q2013.0 813.5 2095.0 809.5V820.5Q2055.0 830.5 2032.5 864.0Q2010.0 897.5 2005.0 939.5"
    "Q1974.0 939.5 1927.5 939.5Q1881.0 939.5 1832.0 939.5Q1783.0 939.5 1742.0 939.5"
    "Q1635.0 939.5 1565.5 920.5Q1496.0 901.5 1449.5 862.0Q1403.0 822.5 1364.0 760.5"
    "Q1354.0 743.5 1345.0 744.5Q1336.0 745.5 1327.0 760.5Q1318.0 778.5 1300.5 807.5"
    "Q1283.0 836.5 1263.5 869.0Q1244.0 901.5 1228.0 932.5Q1231.0 946.5 1217.0 956.5L1127.0 816.5"
    "Q1154.0 802.5 1186.5 784.0Q1219.0 765.5 1250.5 747.5Q1282.0 729.5 1305.5 717.5"
    "Q1329.0 705.5 1338.0 705.5ZM1188.0 29.5Q1271.0 45.5 1319.5 74.5Q1368.0 103.5 1388.5 136.5"
    "Q1409.0 169.5 1407.0 200.0Q1405.0 230.5 1386.5 250.5Q1368.0 270.5 1339.5 272.5"
    "Q1311.0 274.5 1278.0 250.5Q1271.0 212.5 1255.5 174.0Q1240.0 135.5 1220.5 99.5"
    "Q1201.0 63.5 1180.0 34.5ZM1385.0 730.5 1253.0 763.5V404.5H1139.0L1133.0 376.5H1237.0"
    "L1302.0 290.5L1437.0 399.5Q1431.0 406.5 1419.0 412.5Q1407.0 418.5 1385.0 422.5Z"
)

_YEXUN_WORDMARK_SVG = (
    f'<svg class="wm" viewBox="{_YEXUN_WORDMARK_VIEWBOX}" aria-hidden="true" focusable="false">'
    f'<path d="{_YEXUN_WORDMARK_PATH}" fill="currentColor"/>'
    "</svg>"
)

# docs/designs/assets/favicon.svg, also served by the cockpit (frontend/public/favicon.svg).
_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><title>夜巡</title><rect width="64" height="64" rx="14" fill="#0E1116"/>'
    '<g transform="translate(5 5) scale(.84375)">'
    '<path d="M26.12 4.93A27.28 27.28 0 1 0 56.29 42.59A1.12 1.12 0 0 0 54.62 41.23A22.07 22.07 0 0 1 27.08 6.85A1.12 1.12 0 0 0 26.12 4.93Z" fill="#F2F1EC"/>'
    '<circle cx="52.56" cy="14.66" r="7.44" fill="#FF6A2B"/></g></svg>'
)
_FAVICON_DATA_URI = "data:image/svg+xml;base64," + base64.b64encode(_FAVICON_SVG.encode("utf-8")).decode("ascii")

# Drawn from docs/designs/mockups/yexun-final.html (login). The horizon and the sunrise arc belong to the
# footer, so no line can run through the word mark, the form or a hint; a low window scrolls instead.
_PAGE_CSS = """
:root{--moon:#f2f1ec;--lamp:#ff6a2b;
--sans:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC","Hiragino Sans GB",system-ui,sans-serif;
--mono:ui-monospace,"Cascadia Mono","Consolas","SFMono-Regular",Menlo,monospace;
--arc:clamp(24px,7vh,64px);--form-w:372px}
:root,.ph-night{--sky:#131a2c;--sky-op:.92;--glow:#4a2616;--glow-op:.12;--line:rgba(246,194,139,.07);--sun:0;--halo:.78;--track:.5;--trail:0}
.ph-patrol{--sky-op:.95;--glow-op:.24;--line:rgba(246,194,139,.13);--halo:1;--track:.92;--trail:.65}
.ph-dawn{--sky:#151e33;--sky-op:.72;--glow-op:.9;--line:rgba(246,194,139,.4);--sun:.26;--halo:.65}
.ph-day{--sky:#1a2432;--sky-op:.9;--glow:#4b5b6b;--glow-op:.34;--line:rgba(138,155,171,.24);--halo:.38;--track:.36}
*{box-sizing:border-box}
html{background:#0a0c11}
body{position:relative;margin:0;min-height:100vh;min-height:100dvh;display:grid;grid-template:1fr auto/minmax(0,1fr);overflow-x:hidden;
background:#0a0c11;color:var(--moon);font:13px/1.6 var(--sans);-webkit-font-smoothing:antialiased}
body::before{content:"";position:absolute;inset:0;background:radial-gradient(50% 46% at 50% 30%,var(--sky),transparent);opacity:var(--sky-op)}
.sr-only{position:absolute;width:1px;height:1px;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap}
.stage{position:relative;z-index:2;display:flex;flex-direction:column;align-items:center;justify-content:center;
padding:clamp(20px,5vh,48px) 24px calc(var(--arc) + 16px)}
.brand{display:flex;flex-direction:column;align-items:center;text-align:center}
.mk{display:block;width:clamp(96px,19vh,168px);height:auto;margin-bottom:clamp(10px,2vh,18px);overflow:visible}
.track{opacity:var(--track)}
.trail{opacity:var(--trail)}
.lampg{opacity:var(--halo);animation:lamp 7s ease-in-out infinite}
.wm{display:block;width:91.8px;height:42px}
.t1{margin:12px 0 0;padding-left:.3em;font:600 14px/1.6 var(--sans);letter-spacing:.3em;color:#c7c9d1}
.t2{margin-top:4px;padding-left:.44em;font:12px/1.6 var(--mono);letter-spacing:.44em;color:#8a8f9c}
.mode{display:flex;align-items:center;gap:8px;margin:clamp(14px,3vh,28px) 0 12px;text-align:center;color:#c5c7cf}
.mode b{padding:1px 6px;border:1px solid #3d4454;border-radius:4px;font:400 12px/1.5 var(--mono);letter-spacing:.14em;color:#a0a5b1}
.card{width:var(--form-w);max-width:100%;margin:0;border:1px solid rgba(242,241,236,.14);border-radius:10px;background:#11151d;
box-shadow:inset 0 1px 0 rgba(255,255,255,.05),0 24px 48px -18px rgba(0,0,0,.85);overflow:hidden}
.is-bad .card{border-color:rgba(255,106,43,.75)}
.row{display:flex;height:46px;border-bottom:1px solid rgba(242,241,236,.09)}
.row:focus-within{background:rgba(255,255,255,.03);box-shadow:inset 0 -2px 0 var(--moon)}
.row label{display:flex;flex:none;align-items:center;width:92px;padding-left:16px;color:#a3a8b3}
.row input{flex:1;min-width:0;padding:0 14px;border:0;outline:0;background:none;color:var(--moon);font:16px/1 var(--sans)}
.card button{display:block;width:calc(100% - 16px);height:40px;margin:8px;border:0;border-radius:6px;background:var(--moon);color:#0e1116;
font:600 14px/1 var(--sans);letter-spacing:.14em;cursor:pointer}
.card button:hover{background:#fff}
.card button:focus-visible{outline:2px solid var(--moon);outline-offset:2px}
.strip{display:flex}
.strip .row{flex:1;min-width:0;border:0}
.strip .row label{width:auto;padding-right:2px}
.strip button{flex:none;width:auto;height:36px;margin:5px;padding:0 16px;letter-spacing:.06em}
.msg{display:flex;align-items:center;gap:8px;max-width:min(100%,560px);margin-top:12px}
.msg::before{content:"";flex:none;width:7px;height:7px;border-radius:50%;background:var(--lamp)}
.hint{max-width:var(--form-w);margin:12px 0 0;text-align:center;text-wrap:balance;color:#969ba6}
.ground{position:relative;z-index:1;display:grid;place-items:center;height:clamp(76px,14vh,136px);
background:linear-gradient(rgba(5,6,9,.55),rgba(5,6,9,.92));font-size:12px;letter-spacing:.2em;color:#8a8f9c}
.ground::before{content:"";position:absolute;left:0;right:0;top:0;height:1px;
background:linear-gradient(90deg,transparent 4%,var(--line) 32%,var(--line) 68%,transparent 96%)}
.ground::after{content:"";position:absolute;left:0;right:0;bottom:100%;height:220px;
background:radial-gradient(46% 100% at 50% 100%,var(--glow),transparent);opacity:var(--glow-op);pointer-events:none}
.ground i{position:absolute;left:50%;bottom:100%;width:min(78vw,520px);height:var(--arc);transform:translateX(-50%);
border:1px solid rgba(246,194,139,.6);border-bottom:0;border-radius:50% 50% 0 0/100% 100% 0 0;opacity:var(--sun)}
@keyframes lamp{50%{opacity:.5}}
@media (max-height:740px){.mk{width:92px}.stage{padding-top:16px}.ground{height:64px}}
@media (forced-colors:active){
.card,.card button{border:1px solid CanvasText}
.row:focus-within,.card button:focus-visible{outline:2px solid Highlight;outline-offset:-2px}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none !important}}
""".strip()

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


def page_shell(*, phase: str, classes: list[str], subtitle: str, content: str, extra_css: str = "") -> bytes:
    """The whole document around a form. Also used by the personal sign-in pages (LAN-215)."""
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
        f"{_YEXUN_HERO_MARK_SVG}\n{_YEXUN_WORDMARK_SVG}\n"
        '<h1 class="t1"><span class="sr-only">夜巡 · </span>网络巡检驾驶舱</h1>\n'
        '<div class="t2" aria-hidden="true">NIGHTWATCH</div>\n</header>\n'
        f'<p class="mode">{subtitle}</p>\n'
        + content
        + '\n</main>\n<footer class="ground"><i aria-hidden="true"></i>© 夜巡</footer>\n</body>\n</html>\n'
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
    if status in _MESSAGES:
        body_classes += ["is-bad", f"is-{status}"]
    parts: list[str] = []
    if status != "locked":
        parts.append(_FORM)
    if status in _MESSAGES:
        parts.append(f'<div class="msg" role="alert">{html.escape(_MESSAGES[status].format(remaining=remaining))}</div>')
    parts.append(f'<p class="hint">{_LOCK_HINT}</p>')
    return page_shell(phase=phase, classes=body_classes, subtitle=_MODE_COPY[mode]["subtitle"], content="\n".join(parts))


def client_ip(handler: BaseHTTPRequestHandler) -> str:
    # nginx sets X-Real-IP from $remote_addr; the service is reachable from loopback only.
    raw = (handler.headers.get("X-Real-IP") or "").strip()
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return handler.client_address[0]


def make_handler(
    gate: Gate, *, secure_cookie: bool = True, mode: str = DEFAULT_MODE
) -> type[BaseHTTPRequestHandler]:
    if mode not in _MODE_COPY:
        raise ValueError(f"unsupported gate mode: {mode}")
    status_codes = {"wrong": 401, "locked": 403, "paused": 503, "invalid": 400}

    class GateHandler(BaseHTTPRequestHandler):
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
            if path == f"{GATE_PREFIX}/logout":
                self._send(303, headers={"Location": f"{GATE_PREFIX}/", "Set-Cookie": self._cookie("", 0)})
                return
            if path != f"{GATE_PREFIX}/login":
                self._send(404)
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
                form = parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"), max_num_fields=4)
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


def serve(
    gate: Gate, port: int = DEFAULT_PORT, *, secure_cookie: bool = True, mode: str = DEFAULT_MODE
) -> HTTPServer:
    # Single-threaded on purpose: logins are serialised, so the state file has one writer.
    return HTTPServer((BIND_HOST, port), make_handler(gate, secure_cookie=secure_cookie, mode=mode))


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
