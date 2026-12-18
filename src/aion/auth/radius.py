"""RADIUS sign-in, PAP over UDP, standard library only (LAN-216). Off until ``radius-on``.

RFC 2865, with the Message-Authenticator of RFC 3579 on every request. A reply counts only if it
comes from the server asked, its Response Authenticator is right and (by default) it carries a right
Message-Authenticator: without that one a reply can be forged (Blast-RADIUS, CVE-2024-3596).
Anything else is dropped as if it had not arrived, but remembered, so that a wrong shared secret
does not look like a server that is down.

Settings are in ``radius.json`` and the shared secret in ``radius.secret``, both beside the account
file. They are read for every sign-in: switching on or off needs no restart.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

SETTINGS_FILE = "radius.json"
SECRET_FILE = "radius.secret"

ACCESS_REQUEST, ACCESS_ACCEPT, ACCESS_REJECT, ACCESS_CHALLENGE = 1, 2, 3, 11
USER_NAME, USER_PASSWORD, NAS_IDENTIFIER, MESSAGE_AUTHENTICATOR = 1, 2, 32, 80
MAX_PASSWORD_BYTES = 128
MAX_PACKET = 4096


@dataclass(frozen=True)
class Settings:
    servers: tuple[str, ...]  # addresses, tried in this order
    port: int = 1812
    timeout_s: float = 3.0
    tries: int = 2
    nas_id: str = "yexun"
    require_signed_reply: bool = True
    enabled: bool = False


@dataclass(frozen=True)
class Outcome:
    """``accept``, ``reject``, ``down`` (no reply at all), ``error`` (unusable reply or settings) or ``off``."""

    status: str
    note: str = ""


# ----------------------------------------------------------------- settings


def check_settings(s: Settings) -> Settings:
    if not s.servers or len(s.servers) > 4:
        raise ValueError("one to four servers")
    for address in s.servers:
        ipaddress.ip_address(address)
    if not (1 <= s.port <= 65535 and 0 < s.timeout_s <= 10 and 1 <= s.tries <= 5):
        raise ValueError("port, timeout or tries out of range")
    if not 1 <= len(s.nas_id.encode("utf-8")) <= 64:
        raise ValueError("NAS identifier: 1-64 bytes")
    return s


def load_settings(folder: Path) -> Settings | None:
    """``None``: never set up. ``ValueError``: damaged."""
    try:
        raw = json.loads((folder / SETTINGS_FILE).read_text(encoding="utf-8"))
        # An unsigned reply or the switch must be spelled out as a boolean, not merely look true.
        if not all(isinstance(raw[key], bool) for key in ("require_signed_reply", "enabled")):
            raise ValueError("not a boolean")
        return check_settings(Settings(**{**raw, "servers": tuple(raw["servers"])}))
    except FileNotFoundError:
        return None
    except (TypeError, KeyError, ValueError) as exc:
        raise ValueError(f"{SETTINGS_FILE} is damaged") from exc


def load_secret(folder: Path) -> bytes:
    try:
        return (folder / SECRET_FILE).read_bytes()
    except FileNotFoundError:
        return b""


def _write(path: Path, data: bytes) -> None:
    part = path.with_name(path.name + ".new")
    part.unlink(missing_ok=True)
    with os.fdopen(os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as handle:
        handle.write(data)
    os.replace(part, path)


def save_settings(folder: Path, settings: Settings) -> None:
    text = json.dumps(asdict(check_settings(settings)), indent=2) + "\n"
    _write(folder / SETTINGS_FILE, text.encode("utf-8"))


def save_secret(folder: Path, secret: str) -> None:
    _write(folder / SECRET_FILE, secret.encode("utf-8"))


# ------------------------------------------------------------------ packets


def _attr(kind: int, value: bytes) -> bytes:
    return bytes((kind, len(value) + 2)) + value


def hide_password(password: bytes, secret: bytes, authenticator: bytes) -> bytes:
    """RFC 2865 section 5.2. MD5 is what the protocol prescribes."""
    padded = password + b"\0" * (-len(password) % 16)
    out, last = b"", authenticator
    for at in range(0, len(padded), 16):
        mask = hashlib.md5(secret + last).digest()
        last = bytes(a ^ b for a, b in zip(padded[at : at + 16], mask, strict=True))
        out += last
    return out


def build_request(ident: int, authenticator: bytes, username: str, password: bytes, secret: bytes, nas_id: str) -> bytes:
    # Message-Authenticator comes first, as the Blast-RADIUS advice asks.
    head = _attr(MESSAGE_AUTHENTICATOR, bytes(16))
    rest = (
        _attr(USER_NAME, username.encode("utf-8"))
        + _attr(USER_PASSWORD, hide_password(password, secret, authenticator))
        + _attr(NAS_IDENTIFIER, nas_id.encode("utf-8"))
    )
    start = bytes((ACCESS_REQUEST, ident)) + (20 + len(head) + len(rest)).to_bytes(2, "big") + authenticator
    signature = hmac.new(secret, start + head + rest, hashlib.md5).digest()
    return start + _attr(MESSAGE_AUTHENTICATOR, signature) + rest


def read_reply(packet: bytes, ident: int, authenticator: bytes, secret: bytes, *, signed: bool = True) -> int | str:
    """The reply's code, or why it does not count: ``malformed``, ``bad_authenticator``, ``unsigned``."""
    if len(packet) < 20:
        return "malformed"
    length = int.from_bytes(packet[2:4], "big")
    if not 20 <= length <= min(len(packet), MAX_PACKET) or packet[1] != ident:
        return "malformed"
    packet = packet[:length]
    if packet[0] not in (ACCESS_ACCEPT, ACCESS_REJECT, ACCESS_CHALLENGE):
        return "malformed"
    attrs = packet[20:]
    expected = hashlib.md5(packet[:4] + authenticator + attrs + secret).digest()
    if not hmac.compare_digest(expected, packet[4:20]):
        return "bad_authenticator"
    signature_at, at = None, 0
    while at < len(attrs):
        size = attrs[at + 1] if at + 1 < len(attrs) else 0
        if size < 2 or at + size > len(attrs):
            return "malformed"
        if attrs[at] == MESSAGE_AUTHENTICATOR:
            if size != 18 or signature_at is not None:
                return "malformed"
            signature_at = at + 2
        at += size
    if signature_at is None:
        return "unsigned" if signed else packet[0]
    blank = attrs[:signature_at] + bytes(16) + attrs[signature_at + 16 :]
    expected = hmac.new(secret, packet[:4] + authenticator + blank, hashlib.md5).digest()
    if not hmac.compare_digest(expected, attrs[signature_at : signature_at + 16]):
        return "bad_authenticator"
    return packet[0]


# ---------------------------------------------------------------- questions


def _ask_server(address: str, settings: Settings, username: str, password: bytes, secret: bytes) -> Outcome:
    ident, authenticator = secrets.randbelow(256), secrets.token_bytes(16)
    request = build_request(ident, authenticator, username, password, secret, settings.nas_id)
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    worst = Outcome("down", "timeout")
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect((address, settings.port))  # the system then drops packets from anybody else
        except OSError:
            return Outcome("down", "unreachable")
        for _ in range(settings.tries):  # the same packet again, so the server can spot the repeat
            deadline = time.monotonic() + settings.timeout_s
            try:
                sock.send(request)
                while (left := deadline - time.monotonic()) > 0:
                    sock.settimeout(left)
                    reply = read_reply(
                        sock.recv(MAX_PACKET), ident, authenticator, secret, signed=settings.require_signed_reply
                    )
                    if isinstance(reply, int):
                        return Outcome("accept") if reply == ACCESS_ACCEPT else Outcome(
                            "reject", "challenge" if reply == ACCESS_CHALLENGE else ""
                        )
                    worst = Outcome("error", reply)
            except TimeoutError:
                continue
            except OSError:  # nothing listens there, or no route
                if worst.status == "down":
                    worst = Outcome("down", "unreachable")
    return worst


def ask(settings: Settings, secret: bytes, username: str, password: str) -> Outcome:
    """Ask the servers in order until one gives an answer that counts."""
    raw = password.encode("utf-8", "surrogatepass")
    if not raw or len(raw) > MAX_PASSWORD_BYTES or b"\0" in raw:
        return Outcome("reject", "not_sent")
    if not secret:
        return Outcome("error", "no_secret")
    worst = Outcome("down", "timeout")
    for address in settings.servers:
        outcome = _ask_server(address, settings, username, raw, secret)
        if outcome.status in ("accept", "reject"):
            return outcome
        if worst.status == "down":
            worst = outcome
    return worst


def checker(folder: Path) -> Callable[[str, str], Outcome]:
    """What the store calls for accounts whose source is ``radius``."""

    def check(username: str, password: str) -> Outcome:
        try:
            settings = load_settings(folder)
            if settings is None or not settings.enabled:
                return Outcome("off")
            return ask(settings, load_secret(folder), username, password)
        except (OSError, ValueError):
            return Outcome("error", "bad_settings")

    return check
