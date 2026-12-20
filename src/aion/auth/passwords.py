"""Password rules and scrypt hashes (LAN-214)."""

from __future__ import annotations

import hashlib
import hmac
import os
import threading

MIN_LENGTH = 12
MAX_LENGTH = 128
MIN_DISTINCT = 5

_N, _R, _P = 2**15, 8, 3
_DKLEN = 32
# One hash needs 128 * N * r = 32 MiB; OpenSSL's default ceiling is exactly that and refuses it.
_MAXMEM = 64 * 1024 * 1024
# At most two at a time: sign-ins must not take the collector's memory or CPU.
_SLOTS = threading.BoundedSemaphore(2)


def problem(password: str, username: str = "") -> str | None:
    """Why this password is not accepted: ``short`` | ``long`` | ``simple`` | ``username``; ``None`` if it is."""
    if len(password) < MIN_LENGTH:
        return "short"
    if len(password) > MAX_LENGTH or len(password.encode("utf-8", "surrogatepass")) > MAX_LENGTH * 4:
        return "long"
    if len(set(password)) < MIN_DISTINCT:
        return "simple"
    if username and username.casefold() in password.casefold():
        return "username"
    return None


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _SLOTS:
        return hashlib.scrypt(
            password.encode("utf-8", "surrogatepass"), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=_DKLEN
        )


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${_scrypt(password, salt, _N, _R, _P).hex()}"


# No password matches it; checked when there is no account, so both answers take the same time.
_NOBODY = f"scrypt${_N}${_R}${_P}${'00' * 16}${'00' * _DKLEN}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check. ``None`` (no such account, no password) costs the same and is always false."""
    if len(password) > MAX_LENGTH:
        password, stored = "", None
    try:
        scheme, n, r, p, salt, want = (stored or _NOBODY).split("$")
        if scheme != "scrypt":
            return False
        got = _scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p))
        # compare_digest raises TypeError for non-ASCII text: a damaged hash, never a match.
        same = hmac.compare_digest(got.hex(), want)
    except (ValueError, TypeError, OverflowError):
        # A damaged stored hash (negative or huge cost, non-ASCII digest) is a refusal,
        # not an exception that drops the sign-in connection (LAN-229).
        return False
    return same and stored is not None
