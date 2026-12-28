"""Encrypted, restorable platform-state archives (LAN-277).

The archive is one AES-256-GCM message. Format version, ``key_id``, KDF
parameters, salt, and nonce are the authenticated header bytes. The
passphrase is stretched with ``hashlib.scrypt``. SQLite databases are
copied with ``Connection.backup()``, never by reading the live file.

There is no default platform root and no DPAPI wrapping. Recovery is the
passphrase on any machine.
"""

from __future__ import annotations

import base64
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import struct
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"AIONBAK1"
PAYLOAD_MAGIC = b"AIONPLD1"
FORMAT_VERSION = 1
KEY_LEN = 32
SALT_LEN = 16
NONCE_LEN = 12
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 64 * 1024 * 1024
MAX_HEADER = 65_536
MIN_PASSPHRASE = 12
MIN_PASSPHRASE_DISTINCT = 5
MAX_PASSPHRASE_BYTES = 1024

AUTH_TABLES = ("accounts", "sessions", "attempts", "locks", "audit")
_SQLITE_MAGIC = b"SQLite format 3\x00"
_SQLITE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3"})

# Canonical paths inside the archive. Live files that sit elsewhere are
# passed with --bind; nothing here is an implicit production location.
TIER1_REQUIRED: tuple[tuple[str, str], ...] = (
    ("auth.db", "auth/auth.db"),
    ("gate.json", "gate/gate.json"),
    ("ca.key", "tls/ca.key"),
    ("ssh-key", "ssh/id_ed25519"),
    ("known_hosts", "ssh/known_hosts"),
    ("inventory", "config/device-inventory.json"),
    ("settings", "config/settings.yaml"),
)
TIER1_OPTIONAL: tuple[tuple[str, str], ...] = (
    ("ca.crt", "tls/ca.crt"),
    ("server.key", "tls/server.key"),
    ("server.crt", "tls/server.crt"),
    ("license.json", "config/license.json"),
    ("radius.secret", "auth/radius.secret"),
    ("radius.json", "auth/radius.json"),
)
TIER2_FILES: tuple[tuple[str, str], ...] = (("baseline-rules", "config/baseline-rules.yaml"), ("gate-state", "gate/state.json"))
TIER2_DIRS: tuple[tuple[str, str], ...] = (
    ("holds", "config/holds"),
    ("reports", "reports"),
    ("backups", "backups"),
    ("data", "data"),
)
NAMED_EXCLUSIONS: tuple[tuple[str, str], ...] = (
    ("logs", "outside-restore-set"),
    ("temp", "outside-restore-set"),
    (".git", "outside-restore-set"),
    (".venv", "outside-restore-set"),
    ("frontend", "outside-restore-set"),
    ("src", "outside-restore-set"),
)
_BIND_LOGICALS = frozenset(logical for logical, _rel in (*TIER1_REQUIRED, *TIER1_OPTIONAL, *TIER2_FILES))
_SKIP_DIR_NAMES = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"})

_BROAD_ACE = (
    "everyone",
    "authenticated users",
    "\\users",
    "guests",
    "s-1-1-0",
    "s-1-5-11",
    "s-1-5-32-545",
    "s-1-5-32-546",
)


class BackupError(Exception):
    """Fail-closed backup error. The message never includes secret bytes."""


def validate_key_id(key_id: str) -> str:
    if not isinstance(key_id, str) or not key_id or len(key_id) > 64:
        raise BackupError("key id is not valid")
    allowed = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-"
    if any(ch not in allowed for ch in key_id) or key_id[0] in "._-":
        raise BackupError("key id is not valid")
    return key_id


def _is_reparse(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return False
    if os.name != "nt":
        return False
    try:
        attrs = getattr(path.lstat(), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _binary_flags(flags: int) -> int:
    """Force binary mode. Windows ``os.open`` is text mode unless this is set.

    Text mode rewrites LF as CRLF and treats byte 0x1A as end of file, which
    truncates an AES-GCM archive. POSIX has no ``O_BINARY``.
    """
    return flags | getattr(os, "O_BINARY", 0)


def _open_nofollow(path: Path, flags: int) -> int:
    flags = _binary_flags(flags) | getattr(os, "O_NOFOLLOW", 0)
    try:
        return os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise BackupError("refusing to follow a symlink") from None
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise BackupError("unreadable file") from None
        raise


def read_regular_file(path: Path) -> bytes:
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    fd = _open_nofollow(path, os.O_RDONLY)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise BackupError("not a regular file")
        chunks: list[bytes] = []
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            chunks.append(block)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _decode_process_output(raw: bytes) -> str:
    """Windows PowerShell 5.1 writes UTF-16 to a pipe. whoami stays in the console code page."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if b"\x00" in raw[:64]:
        return raw.decode("utf-16-le", errors="replace")
    return raw.decode("utf-8", errors="replace")


def _windows_user_sid() -> str:
    completed = subprocess.run(
        ["whoami", "/user", "/fo", "csv", "/nh"],
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise BackupError("could not read the current user")
    match = re.search(r"S-1-[0-9-]+", _decode_process_output(completed.stdout))
    if match is None:
        raise BackupError("could not read the current user")
    return match.group(0)


def _icacls_text(path: Path) -> str:
    completed = subprocess.run(["icacls", str(path)], capture_output=True, check=False)
    if completed.returncode != 0:
        raise BackupError("could not read the file ACL")
    return _decode_process_output(completed.stdout)


def _icacls_ace_open(path: Path, text: str) -> bool:
    """True when an inherited ACE remains or a broad principal still has an entry.

    ``icacls`` prints the protected DACL. ``(I)`` marks an inherited entry.
    ``AreAccessRulesProtected`` stays false on the CI runner even after a
    successful protection call, so the listing is the check.
    """
    prefix = str(path).lower()
    saw = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("successfully processed"):
            continue
        if line.lower().startswith(prefix):
            line = line[len(prefix) :].strip()
        if ":(" not in line:
            continue
        principal, perms = line.rsplit(":(", 1)
        principal = principal.strip().lower()
        folded = (":(" + perms).lower()
        saw = True
        if "(i)" in folded:
            return True
        if any(name in principal for name in _BROAD_ACE):
            return True
    return not saw


def acl_allows_other_users(path: Path) -> bool:
    """True when a non-owner principal can read ``path``.

    On Windows this is an inherited ACE, or an entry for Everyone, Users,
    Authenticated Users, or Guests. Administrators and SYSTEM are not other users.
    """
    if os.name != "nt":
        return bool(path.stat().st_mode & 0o077)
    return _icacls_ace_open(path, _icacls_text(path))


def _clip_acl_detail(path: Path, text: str) -> str:
    cleaned = text.replace(str(path), "path").replace("\r", " ").strip()
    return " ".join(cleaned.splitlines())[:180]


def _icacls(path: Path, *args: str, required: bool) -> None:
    completed = subprocess.run(["icacls", str(path), *args], capture_output=True, check=False)
    if required and completed.returncode != 0:
        detail = _clip_acl_detail(path, _decode_process_output(completed.stderr or completed.stdout))
        raise BackupError(f"could not set a private ACL: {detail or completed.returncode}")


def restrict_private(path: Path) -> None:
    """Owner-only on POSIX. On Windows, drop inheritance, then grant only SYSTEM, Administrators, and the current user.

    ``/inheritance:r`` has to be its own call. Combined with ``/grant`` it leaves
    the inherited Users ACE in place on a GitHub-hosted runner.
    """
    if os.name != "nt":
        os.chmod(path, 0o600 if path.is_file() else 0o700)
        return
    sid = _windows_user_sid()
    perm = "(OI)(CI)F" if stat.S_ISDIR(path.lstat().st_mode) else "F"
    _icacls(path, "/inheritance:r", required=True)
    _icacls(
        path,
        "/remove:g",
        "*S-1-1-0",
        "*S-1-5-11",
        "*S-1-5-32-545",
        "*S-1-5-32-546",
        "*S-1-3-0",
        required=False,
    )
    _icacls(
        path,
        "/grant:r",
        f"*S-1-5-18:{perm}",
        f"*S-1-5-32-544:{perm}",
        f"*{sid}:{perm}",
        required=True,
    )
    if acl_allows_other_users(path):
        raise BackupError(f"could not set a private ACL: {_clip_acl_detail(path, _icacls_text(path))}")


def assert_owner_only(path: Path) -> None:
    if acl_allows_other_users(path):
        raise BackupError("secret file is readable by other users")


def create_private_dir(parent: Path | None = None) -> Path:
    base = parent if parent is not None else Path(tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix="aionbak-", dir=base))
    restrict_private(path)
    return path


def _chmod_quiet(path: Path) -> None:
    try:
        os.chmod(path, 0o700)
    except OSError:
        return


def wipe_tree(path: Path | None) -> None:
    """Best-effort overwrite of small files, then delete the directory."""
    if path is None or not path.exists():
        return
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [name for name in dirnames if not _is_reparse(Path(dirpath) / name)]
        for name in filenames:
            file_path = Path(dirpath) / name
            if _is_reparse(file_path):
                continue
            try:
                size = file_path.stat().st_size
            except OSError:
                continue
            if size > 8 * 1024 * 1024:
                continue
            try:
                with open(file_path, "r+b") as handle:
                    handle.write(b"\x00" * size)
                    handle.flush()
            except OSError:
                continue

    def _onerror(func: Callable[..., Any], target: str, _exc: Any) -> None:
        _chmod_quiet(Path(target))
        func(target)

    shutil.rmtree(path, onerror=_onerror)


def _fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0 or written > len(view):
            raise BackupError("output was truncated")
        view = view[written:]
    os.fsync(fd)


def atomic_write_private(dest: Path, data: bytes, *, overwrite: bool) -> None:
    if _is_reparse(dest):
        raise BackupError("refusing to follow a symlink")
    if dest.exists() and not overwrite:
        raise BackupError("output already exists")
    if dest.exists() and dest.is_dir():
        raise BackupError("output is a directory")
    parent = dest.parent
    if not parent.is_dir() or _is_reparse(parent):
        raise BackupError("output directory does not exist")
    partial = parent / (dest.name + ".partial")
    if partial.exists() or _is_reparse(partial):
        raise BackupError("partial output already exists")
    replaced = False
    try:
        # Lock the empty file, then write. A later ACL edit must not be the
        # only chance to keep the bytes intact.
        fd = os.open(partial, _binary_flags(os.O_CREAT | os.O_EXCL | os.O_WRONLY), 0o600)
        os.close(fd)
        restrict_private(partial)
        fd = _open_nofollow(partial, os.O_WRONLY)
        try:
            _write_all(fd, data)
        finally:
            os.close(fd)
        if partial.stat().st_size != len(data):
            raise BackupError("output was truncated")
        os.replace(partial, dest)
        partial = None
        replaced = True
        if dest.stat().st_size != len(data):
            raise BackupError("output was truncated")
        if acl_allows_other_users(dest):
            restrict_private(dest)
            if dest.stat().st_size != len(data):
                raise BackupError("output was truncated")
            if acl_allows_other_users(dest):
                raise BackupError("could not set a private ACL")
        _fsync_dir(parent)
    except BaseException:
        if partial is not None:
            try:
                partial.unlink()
            except OSError:
                pass
        elif replaced:
            try:
                dest.unlink()
            except OSError:
                pass
        raise


def check_passphrase(text: str) -> None:
    raw = text.encode("utf-8")
    if len(raw) > MAX_PASSPHRASE_BYTES or len(text) < MIN_PASSPHRASE or len(set(text)) < MIN_PASSPHRASE_DISTINCT:
        raise BackupError("passphrase does not meet the minimum length")


def read_passphrase_file(path: Path) -> str:
    if _is_reparse(path) or not path.is_file():
        raise BackupError("passphrase file is missing")
    assert_owner_only(path)
    size = path.stat().st_size
    if size > MAX_PASSPHRASE_BYTES + 16:
        raise BackupError("passphrase file is too large")
    data = read_regular_file(path)
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    if b"\x00" in data:
        raise BackupError("passphrase file is not text")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise BackupError("passphrase file is not text") from None
    if text.endswith("\r\n"):
        text = text[:-2]
    elif text.endswith("\n"):
        text = text[:-1]
    if "\n" in text or "\r" in text:
        raise BackupError("passphrase file must be one line")
    check_passphrase(text)
    return text


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def assert_separated(
    archive: Path,
    *secrets: Path | None,
    root: Path | None = None,
    dest: Path | None = None,
    output_must_leave_root: bool = False,
) -> None:
    archive_dir = archive.resolve().parent
    for secret in secrets:
        if secret is None:
            continue
        resolved = secret.resolve()
        if resolved == archive.resolve() or resolved.parent == archive_dir:
            raise BackupError("recovery secret must not sit in the same directory as the archive")
        if root is not None and _is_inside(resolved, root):
            raise BackupError("recovery secret must not sit inside the platform root")
        if dest is not None and _is_inside(resolved, dest):
            raise BackupError("recovery secret must not sit inside the restore directory")
    if output_must_leave_root and root is not None and _is_inside(archive, root):
        raise BackupError("archive must be written outside the platform root")


def derive_key(passphrase: str, salt: bytes) -> bytes:
    """Stretch a passphrase with scrypt. Parameters are fixed; the header cannot change them."""
    if len(salt) != SALT_LEN:
        raise BackupError("authentication failed")
    check_passphrase(passphrase)
    return hashlib.scrypt(
        passphrase.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=KEY_LEN,
        maxmem=SCRYPT_MAXMEM,
    )


def _header_bytes(key_id: str, salt: bytes, nonce: bytes) -> bytes:
    header = {
        "kdf": "scrypt",
        "key_id": validate_key_id(key_id),
        "n": SCRYPT_N,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "p": SCRYPT_P,
        "r": SCRYPT_R,
        "salt": base64.b64encode(salt).decode("ascii"),
        "v": FORMAT_VERSION,
    }
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")


def seal_plaintext(plaintext: bytes, *, passphrase: str, key_id: str) -> bytes:
    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    header = _header_bytes(key_id, salt, nonce)
    key = derive_key(passphrase, salt)
    try:
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, header)
    finally:
        del key
    return MAGIC + struct.pack(">I", len(header)) + header + ciphertext


def _split_archive(blob: bytes) -> tuple[bytes, bytes]:
    if len(blob) < len(MAGIC) + 4:
        raise BackupError("archive is truncated")
    if blob[: len(MAGIC)] != MAGIC:
        raise BackupError("unrecognized archive")
    (header_len,) = struct.unpack(">I", blob[len(MAGIC) : len(MAGIC) + 4])
    start = len(MAGIC) + 4
    if header_len == 0 or header_len > MAX_HEADER or start + header_len > len(blob):
        raise BackupError("archive header is not valid")
    header = blob[start : start + header_len]
    ciphertext = blob[start + header_len :]
    if len(ciphertext) < 16:
        raise BackupError("archive is truncated")
    return header, ciphertext


def _decode_header_material(header: bytes) -> tuple[dict[str, Any], bytes, bytes]:
    try:
        parsed = json.loads(header.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BackupError("archive header is not valid") from None
    if not isinstance(parsed, dict):
        raise BackupError("archive header is not valid")
    try:
        salt = base64.b64decode(parsed.get("salt", ""), validate=True)
        nonce = base64.b64decode(parsed.get("nonce", ""), validate=True)
    except (TypeError, ValueError):
        raise BackupError("authentication failed") from None
    if len(salt) != SALT_LEN or len(nonce) != NONCE_LEN:
        raise BackupError("authentication failed")
    return parsed, salt, nonce


def open_sealed(blob: bytes, passphrase: str) -> tuple[dict[str, Any], bytes]:
    """Decrypt. The raw header bytes are the AEAD associated data.

    Scrypt cost is the fixed v1 parameters. A tampered ``n`` or ``key_id``
    changes the associated data and fails the tag; it is not used as the KDF cost.
    """
    header, ciphertext = _split_archive(blob)
    _parsed, salt, nonce = _decode_header_material(header)
    key = derive_key(passphrase, salt)
    try:
        try:
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, header)
        except InvalidTag:
            raise BackupError("authentication failed") from None
    finally:
        del key
    parsed, _salt, _nonce = _decode_header_material(header)
    if (
        parsed.get("v") != FORMAT_VERSION
        or parsed.get("kdf") != "scrypt"
        or parsed.get("n") != SCRYPT_N
        or parsed.get("r") != SCRYPT_R
        or parsed.get("p") != SCRYPT_P
    ):
        raise BackupError("authentication failed")
    key_id = parsed.get("key_id")
    if not isinstance(key_id, str):
        raise BackupError("authentication failed")
    validate_key_id(key_id)
    return parsed, plaintext


def claimed_key_id(blob: bytes) -> str:
    """Key id from an unauthenticated header, used only to choose a passphrase file."""
    header, _ciphertext = _split_archive(blob)
    parsed, _salt, _nonce = _decode_header_material(header)
    key_id = parsed.get("key_id")
    if not isinstance(key_id, str):
        raise BackupError("archive header is not valid")
    return validate_key_id(key_id)


def build_payload(
    files: Sequence[tuple[Mapping[str, Any], bytes]],
    *,
    excluded: Sequence[Mapping[str, str]] | None = None,
    missing: Sequence[Mapping[str, Any]] | None = None,
    notes: Sequence[Mapping[str, str]] | None = None,
    created: str | None = None,
) -> bytes:
    entries: list[dict[str, Any]] = []
    blobs: list[bytes] = []
    offset = 0
    for meta, blob in files:
        path = meta.get("path")
        if not isinstance(path, str):
            raise BackupError("archive payload is not valid")
        entry: dict[str, Any] = {
            "logical": str(meta.get("logical", path)),
            "offset": offset,
            "path": path,
            "sha256": hashlib.sha256(blob).hexdigest(),
            "size": len(blob),
            "tier": int(meta.get("tier", 1)),
        }
        if "sqlite" in meta:
            entry["sqlite"] = meta["sqlite"]
        entries.append(entry)
        blobs.append(blob)
        offset += len(blob)
    manifest = {
        "created": created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": entries,
        "excluded": [dict(item) for item in (excluded or ())],
        "missing": [dict(item) for item in (missing or ())],
        "notes": [dict(item) for item in (notes or ())],
        "v": FORMAT_VERSION,
    }
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return PAYLOAD_MAGIC + struct.pack(">I", len(encoded)) + encoded + b"".join(blobs)


def _split_payload(plaintext: bytes) -> tuple[dict[str, Any], bytes]:
    if len(plaintext) < len(PAYLOAD_MAGIC) + 4 or plaintext[: len(PAYLOAD_MAGIC)] != PAYLOAD_MAGIC:
        raise BackupError("archive payload is not valid")
    (length,) = struct.unpack(">I", plaintext[len(PAYLOAD_MAGIC) : len(PAYLOAD_MAGIC) + 4])
    start = len(PAYLOAD_MAGIC) + 4
    if length > len(plaintext) - start:
        raise BackupError("archive payload is not valid")
    try:
        manifest = json.loads(plaintext[start : start + length].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BackupError("archive payload is not valid") from None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("entries"), list):
        raise BackupError("archive payload is not valid")
    return manifest, plaintext[start + length :]


def safe_parts(rel: str) -> tuple[str, ...]:
    if not isinstance(rel, str) or rel == "" or "\x00" in rel or "\\" in rel or ":" in rel:
        raise BackupError("unsafe path")
    if rel.startswith("/") or rel.startswith("."):
        raise BackupError("unsafe path")
    parts = tuple(rel.split("/"))
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise BackupError("unsafe path")
    return parts


def _mkdir_private(path: Path) -> None:
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    if path.exists():
        if _is_reparse(path) or not stat.S_ISDIR(path.lstat().st_mode):
            raise BackupError("refusing to follow a symlink")
        restrict_private(path)
        return
    os.mkdir(path, 0o700)
    if _is_reparse(path) or not stat.S_ISDIR(path.lstat().st_mode):
        raise BackupError("refusing to follow a symlink")
    restrict_private(path)


def _write_private_file(root: Path, rel: str, data: bytes) -> None:
    parts = safe_parts(rel)
    current = root
    for part in parts[:-1]:
        current = current / part
        _mkdir_private(current)
    final = current / parts[-1]
    if _is_reparse(final) or final.exists():
        raise BackupError("refusing to follow a symlink")
    # Stay inside root even if a parent was replaced.
    if not _is_inside(final.parent, root):
        raise BackupError("unsafe path")
    flags = _binary_flags(os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        fd = os.open(final, flags, 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise BackupError("refusing to follow a symlink") from None
        raise
    os.close(fd)
    try:
        if not _is_inside(final, root) or _is_reparse(final):
            raise BackupError("unsafe path")
        restrict_private(final)
        fd = _open_nofollow(final, os.O_WRONLY)
        try:
            _write_all(fd, data)
        finally:
            os.close(fd)
        if (
            final.stat().st_size != len(data)
            or _is_reparse(final)
            or not _is_inside(final, root)
            or acl_allows_other_users(final)
        ):
            raise BackupError("output was truncated")
    except BaseException:
        try:
            final.unlink()
        except OSError:
            pass
        raise


def unpack_payload(plaintext: bytes, dest: Path) -> dict[str, Any]:
    """Write archive members under ``dest``. Reject absolute paths, ``..``, and symlinks."""
    if _is_reparse(dest) or not dest.is_dir():
        raise BackupError("unpack directory is not a private directory")
    manifest, body = _split_payload(plaintext)
    expect = 0
    staged: list[tuple[str, bytes]] = []
    for entry in manifest["entries"]:
        if not isinstance(entry, dict):
            raise BackupError("archive payload is not valid")
        path = entry.get("path")
        size = entry.get("size")
        offset = entry.get("offset")
        digest = entry.get("sha256")
        if not isinstance(path, str) or not isinstance(digest, str):
            raise BackupError("archive payload is not valid")
        if type(size) is not int or type(offset) is not int or size < 0 or offset < 0:
            raise BackupError("archive payload is not valid")
        if offset != expect or offset + size > len(body):
            raise BackupError("archive payload is not valid")
        safe_parts(path)
        chunk = body[offset : offset + size]
        if hashlib.sha256(chunk).hexdigest() != digest:
            raise BackupError(f"hash mismatch for {path}")
        staged.append((path, chunk))
        expect += size
    if expect != len(body):
        raise BackupError("archive payload is not valid")
    for path, chunk in staged:
        _write_private_file(dest, path, chunk)
    return manifest


def _delete_sqlite_files(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(path) + suffix) if suffix else path
        try:
            candidate.unlink()
        except OSError:
            continue


def _quote_table(name: str) -> str:
    if name not in AUTH_TABLES:
        raise BackupError("unexpected table check")
    return '"' + name + '"'


def _integrity(conn: sqlite3.Connection, *, require_auth_tables: bool) -> dict[str, Any]:
    rows = [row[0] for row in conn.execute("PRAGMA integrity_check")]
    if rows != ["ok"]:
        raise BackupError("integrity_check failed")
    info: dict[str, Any] = {"integrity": "ok"}
    if not require_auth_tables:
        return info
    counts: dict[str, int] = {}
    for name in AUTH_TABLES:
        found = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        if found is None or int(found[0]) != 1:
            raise BackupError(f"auth.db is missing table {name}")
        count = conn.execute(f"SELECT COUNT(*) FROM {_quote_table(name)}").fetchone()
        counts[name] = int(count[0]) if count is not None else 0
    info["tables"] = counts
    return info


def snapshot_sqlite(
    src: Path,
    dest: Path,
    *,
    require_auth_tables: bool,
    pages: int = 5,
    sleep: float = 0.0,
) -> dict[str, Any]:
    """Consistent copy via ``Connection.backup()``. Deletes ``dest`` if the copy fails."""
    if _is_reparse(src) or not src.is_file():
        raise BackupError("sqlite source is missing")
    if dest.exists() or _is_reparse(dest):
        raise BackupError("snapshot target already exists")
    fd = os.open(dest, _binary_flags(os.O_CREAT | os.O_EXCL | os.O_RDWR), 0o600)
    os.close(fd)
    src_conn: sqlite3.Connection | None = None
    dest_conn: sqlite3.Connection | None = None
    try:
        restrict_private(dest)
        src_conn = sqlite3.connect(str(src), timeout=10)
        src_conn.execute("PRAGMA busy_timeout=10000")
        dest_conn = sqlite3.connect(str(dest), timeout=10)
        dest_conn.execute("PRAGMA busy_timeout=10000")
        src_conn.backup(dest_conn, pages=pages, sleep=sleep)
        info = _integrity(dest_conn, require_auth_tables=require_auth_tables)
        return info
    except BackupError:
        _delete_sqlite_files(dest)
        raise
    except sqlite3.Error:
        _delete_sqlite_files(dest)
        raise BackupError("sqlite backup failed") from None
    finally:
        if dest_conn is not None:
            dest_conn.close()
        if src_conn is not None:
            src_conn.close()


def _sqlite_header(path: Path) -> bool:
    fd = _open_nofollow(path, os.O_RDONLY)
    try:
        return os.read(fd, 16) == _SQLITE_MAGIC
    finally:
        os.close(fd)


def _read_member(path: Path, logical: str, scratch: Path) -> tuple[bytes, dict[str, Any] | None]:
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    suffix = path.suffix.lower()
    auth = logical == "auth.db"
    try:
        magic = _sqlite_header(path)
    except BackupError:
        raise
    except OSError:
        raise BackupError("unreadable file") from None
    if auth or magic:
        dest = scratch / f"snap-{logical.replace('/', '_')}-{os.getpid()}"
        info = snapshot_sqlite(path, dest, require_auth_tables=auth)
        try:
            return read_regular_file(dest), info
        finally:
            _delete_sqlite_files(dest)
    if suffix in _SQLITE_SUFFIXES:
        raise BackupError("sqlite name is not a database file")
    try:
        return read_regular_file(path), None
    except BackupError:
        raise
    except OSError:
        raise BackupError("unreadable file") from None


def _syntax_check(rel: str, data: bytes) -> None:
    suffix = Path(rel).suffix.lower()
    if suffix == ".json":
        try:
            json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise BackupError(f"syntax error in {rel}") from None
        return
    if suffix in (".yaml", ".yml"):
        try:
            yaml.safe_load(data.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError):
            raise BackupError(f"syntax error in {rel}") from None


def _check_sqlite_member(path: Path, entry: Mapping[str, Any]) -> None:
    claimed = entry.get("sqlite")
    if not isinstance(claimed, dict):
        return
    conn = sqlite3.connect(str(path), timeout=10)
    try:
        info = _integrity(conn, require_auth_tables="tables" in claimed)
    finally:
        conn.close()
    if info.get("integrity") != claimed.get("integrity"):
        raise BackupError(f"integrity_check failed for {entry.get('path')}")
    if "tables" in claimed:
        if info.get("tables") != claimed.get("tables"):
            raise BackupError(f"auth table counts do not match for {entry.get('path')}")


def verify_unpacked(root: Path, manifest: Mapping[str, Any]) -> None:
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        raise BackupError("archive payload is not valid")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise BackupError("archive payload is not valid")
        rel = entry.get("path")
        if not isinstance(rel, str):
            raise BackupError("archive payload is not valid")
        seen.add(rel)
        file_path = root.joinpath(*safe_parts(rel))
        data = read_regular_file(file_path)
        if len(data) != entry.get("size") or hashlib.sha256(data).hexdigest() != entry.get("sha256"):
            raise BackupError(f"hash mismatch for {rel}")
        _syntax_check(rel, data)
        _check_sqlite_member(file_path, entry)
    on_disk: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if not _is_reparse(Path(dirpath) / name)]
        for name in filenames:
            file_path = Path(dirpath) / name
            if _is_reparse(file_path):
                raise BackupError("refusing to follow a symlink")
            on_disk.add(file_path.relative_to(root).as_posix())
    if on_disk != seen:
        raise BackupError("unpacked tree does not match the manifest")


def _walk_tokens(node: object, found: list[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(key, str) and key == "token_file" and isinstance(value, str) and value.strip():
                found.append(value.strip())
            else:
                _walk_tokens(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_tokens(item, found)


def _token_relative(root: Path, raw: str) -> str:
    if raw.startswith(("/", "\\")) or "\\" in raw or (len(raw) >= 2 and raw[1] == ":"):
        raise BackupError("token_file must be a relative path inside the platform root")
    parts = safe_parts(raw)
    path = root.joinpath(*parts)
    if not _is_inside(path, root):
        raise BackupError("token_file must be a relative path inside the platform root")
    return "/".join(parts)


def parse_binds(items: Sequence[str]) -> dict[str, Path]:
    binds: dict[str, Path] = {}
    for item in items:
        logical, sep, raw = item.partition("=")
        if sep != "=" or not logical or not raw:
            raise BackupError("bind must be logical=path")
        if logical not in _BIND_LOGICALS and not logical.startswith("token:"):
            raise BackupError(f"unknown bind {logical}")
        if logical.startswith("token:"):
            safe_parts(logical.removeprefix("token:"))
        path = Path(raw)
        if _is_reparse(path) or not path.is_file():
            raise BackupError(f"bind {logical} is not a regular file")
        binds[logical] = path
    return binds


def _source_for(root: Path, logical: str, rel: str, binds: Mapping[str, Path]) -> Path:
    if logical in binds:
        return binds[logical]
    return root.joinpath(*safe_parts(rel))


def _add_file(
    files: list[tuple[dict[str, Any], bytes]],
    *,
    logical: str,
    rel: str,
    tier: int,
    path: Path,
    scratch: Path,
) -> None:
    try:
        data, info = _read_member(path, logical if logical == "auth.db" else rel, scratch)
    except BackupError as exc:
        raise BackupError(f"{logical}: {exc}") from None
    _syntax_check(rel, data)
    meta: dict[str, Any] = {"logical": logical, "path": rel, "tier": tier}
    if info is not None:
        meta["sqlite"] = info
    files.append((meta, data))


def collect_platform(
    root: Path,
    *,
    binds: Mapping[str, Path] | None = None,
    work_parent: Path | None = None,
) -> tuple[bytes, dict[str, Any]]:
    if not root.is_dir() or _is_reparse(root):
        raise BackupError("platform root is not a directory")
    chosen = dict(binds or {})
    scratch = create_private_dir(work_parent)
    files: list[tuple[dict[str, Any], bytes]] = []
    missing: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    notes: list[dict[str, str]] = []
    try:
        for logical, rel in TIER1_REQUIRED:
            path = _source_for(root, logical, rel, chosen)
            if _is_reparse(path):
                raise BackupError(f"{logical}: refusing to follow a symlink")
            if not path.is_file():
                raise BackupError(f"missing tier-1 asset {logical} ({rel})")
            _add_file(files, logical=logical, rel=rel, tier=1, path=path, scratch=scratch)
        settings_blob = next(blob for meta, blob in files if meta["logical"] == "settings")
        try:
            loaded = yaml.safe_load(settings_blob.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError):
            raise BackupError("syntax error in config/settings.yaml") from None
        token_rels: list[str] = []
        _walk_tokens(loaded, token_rels)
        for raw in token_rels:
            rel = _token_relative(root, raw)
            logical = "token:" + rel
            path = chosen.get(logical, root.joinpath(*safe_parts(rel)))
            if not path.is_file() or _is_reparse(path):
                raise BackupError(f"missing tier-1 asset {logical} ({rel})")
            if any(meta["path"] == rel for meta, _blob in files):
                continue
            _add_file(files, logical=logical, rel=rel, tier=1, path=path, scratch=scratch)
        token_dir = root / "config"
        if token_dir.is_dir() and not _is_reparse(token_dir):
            for candidate in sorted(token_dir.glob("*.token")):
                rel = candidate.relative_to(root).as_posix()
                if any(meta["path"] == rel for meta, _blob in files):
                    continue
                if _is_reparse(candidate):
                    raise BackupError(f"token:{rel}: refusing to follow a symlink")
                if not candidate.is_file():
                    continue
                _add_file(files, logical="token:" + rel, rel=rel, tier=1, path=candidate, scratch=scratch)
        for logical, rel in TIER1_OPTIONAL:
            path = _source_for(root, logical, rel, chosen)
            if _is_reparse(path):
                raise BackupError(f"{logical}: refusing to follow a symlink")
            if not path.exists():
                missing.append({"path": rel, "reason": "absent", "required": False})
                continue
            if not path.is_file():
                raise BackupError(f"{logical}: not a regular file")
            _add_file(files, logical=logical, rel=rel, tier=1, path=path, scratch=scratch)
        for logical, rel in TIER2_FILES:
            path = _source_for(root, logical, rel, chosen)
            if not path.exists() and logical not in chosen:
                missing.append({"path": rel, "reason": "absent", "required": False})
                continue
            if _is_reparse(path):
                excluded.append({"path": rel, "reason": "symlink"})
                continue
            if not path.is_file():
                raise BackupError(f"{logical}: not a regular file")
            _add_file(files, logical=logical, rel=rel, tier=2, path=path, scratch=scratch)
        for logical, rel in TIER2_DIRS:
            directory = root.joinpath(*safe_parts(rel))
            if not directory.exists():
                missing.append({"path": rel, "reason": "absent", "required": False})
                continue
            if _is_reparse(directory) or not directory.is_dir():
                excluded.append({"path": rel, "reason": "symlink"})
                continue
            found_file = False

            def _walk_failed(exc: OSError, *, root: Path = root) -> None:
                raw = exc.filename
                label = "directory"
                if isinstance(raw, bytes):
                    raw = os.fsdecode(raw)
                if isinstance(raw, str) and raw:
                    candidate = Path(raw)
                    try:
                        label = candidate.relative_to(root).as_posix()
                    except ValueError:
                        label = candidate.as_posix()
                raise BackupError(f"unreadable directory {label}") from None

            for dirpath, dirnames, filenames in os.walk(directory, followlinks=False, onerror=_walk_failed):
                kept: list[str] = []
                for name in dirnames:
                    child = Path(dirpath) / name
                    child_rel = child.relative_to(root).as_posix()
                    if name in _SKIP_DIR_NAMES or _is_reparse(child):
                        excluded.append({"path": child_rel, "reason": "symlink" if _is_reparse(child) else "outside-restore-set"})
                        continue
                    kept.append(name)
                dirnames[:] = kept
                for name in filenames:
                    file_path = Path(dirpath) / name
                    file_rel = file_path.relative_to(root).as_posix()
                    if any(meta["path"] == file_rel for meta, _blob in files):
                        continue
                    if _is_reparse(file_path):
                        excluded.append({"path": file_rel, "reason": "symlink"})
                        continue
                    if name.endswith(("-wal", "-shm", "-journal")):
                        excluded.append({"path": file_rel, "reason": "sqlite-sidecar"})
                        continue
                    if not stat.S_ISREG(file_path.lstat().st_mode):
                        excluded.append({"path": file_rel, "reason": "not-a-regular-file"})
                        continue
                    found_file = True
                    _add_file(files, logical=file_rel, rel=file_rel, tier=2, path=file_path, scratch=scratch)
            if not found_file:
                notes.append({"path": rel, "reason": "empty"})
        for rel, reason in NAMED_EXCLUSIONS:
            if (root / rel).exists():
                excluded.append({"path": rel, "reason": reason})
        files.sort(key=lambda item: str(item[0]["path"]))
        payload = build_payload(files, excluded=excluded, missing=missing, notes=notes)
        manifest, _body = _split_payload(payload)
        return payload, manifest
    finally:
        wipe_tree(scratch)


def backup_platform(
    root: Path,
    output: Path,
    *,
    passphrase: str,
    key_id: str,
    binds: Mapping[str, Path] | None = None,
    work_parent: Path | None = None,
) -> dict[str, Any]:
    check_passphrase(passphrase)
    validate_key_id(key_id)
    payload, manifest = collect_platform(root, binds=binds, work_parent=work_parent)
    sealed = seal_plaintext(payload, passphrase=passphrase, key_id=key_id)
    atomic_write_private(output, sealed, overwrite=False)
    return manifest


def _keyring_secret(keyring: Path, stored: str) -> Path:
    path = Path(stored)
    if not path.is_absolute():
        path = keyring.parent / path
    return path


def load_keyring(path: Path) -> dict[str, Any]:
    if _is_reparse(path) or not path.is_file():
        raise BackupError("keyring is missing")
    assert_owner_only(path)
    try:
        data = json.loads(read_regular_file(path).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BackupError("keyring is not valid") from None
    if not isinstance(data, dict) or data.get("version") != 1:
        raise BackupError("keyring is not valid")
    if set(data) != {"version", "current", "keys"}:
        raise BackupError("keyring is not valid")
    current = data.get("current")
    keys = data.get("keys")
    if not isinstance(current, str) or not isinstance(keys, dict) or current not in keys:
        raise BackupError("keyring is not valid")
    validate_key_id(current)
    for key_id, record in keys.items():
        validate_key_id(str(key_id))
        if not isinstance(record, dict) or set(record) != {"passphrase_file"}:
            raise BackupError("keyring is not valid")
        if not isinstance(record.get("passphrase_file"), str) or not record["passphrase_file"]:
            raise BackupError("keyring is not valid")
    return data


def _store_secret_path(keyring: Path, secret: Path) -> str:
    try:
        return secret.resolve().relative_to(keyring.resolve().parent).as_posix()
    except ValueError:
        return str(secret.resolve())


def rotate_key(keyring: Path, *, key_id: str, passphrase_file: Path) -> dict[str, Any]:
    """Record a new current key id. Old ids stay so existing archives still open."""
    validate_key_id(key_id)
    if _is_reparse(passphrase_file):
        raise BackupError("passphrase file is missing")
    # Confirm the new secret is usable, but do not copy it into the keyring.
    read_passphrase_file(passphrase_file)
    if keyring.exists():
        data = load_keyring(keyring)
        if key_id in data["keys"]:
            raise BackupError("key id already exists")
    else:
        if keyring.parent.is_dir() and _is_reparse(keyring.parent):
            raise BackupError("keyring directory is not valid")
        keyring.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "current": key_id, "keys": {}}
    data["keys"][key_id] = {"passphrase_file": _store_secret_path(keyring, passphrase_file)}
    data["current"] = key_id
    encoded = json.dumps(data, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    atomic_write_private(keyring, encoded, overwrite=keyring.exists())
    return data


def resolve_backup_secret(
    *,
    root: Path,
    output: Path,
    passphrase_file: Path | None,
    keyring: Path | None,
    key_id: str | None,
) -> tuple[str, str]:
    if keyring is not None:
        ring = load_keyring(keyring)
        key_id = key_id or str(ring["current"])
        validate_key_id(key_id)
        if key_id not in ring["keys"]:
            raise BackupError("keyring has no key for that id")
        if passphrase_file is None:
            passphrase_file = _keyring_secret(keyring, str(ring["keys"][key_id]["passphrase_file"]))
    if passphrase_file is None or key_id is None:
        raise BackupError("passphrase file and key id are required")
    validate_key_id(key_id)
    assert_separated(output, passphrase_file, keyring, root=root, output_must_leave_root=True)
    return read_passphrase_file(passphrase_file), key_id


def resolve_open_secret(
    archive: Path,
    *,
    passphrase_file: Path | None,
    keyring: Path | None,
    dest: Path | None = None,
) -> str:
    blob = read_regular_file(archive)
    if passphrase_file is None:
        if keyring is None:
            raise BackupError("passphrase file or keyring is required")
        claimed = claimed_key_id(blob)
        ring = load_keyring(keyring)
        record = ring["keys"].get(claimed)
        if not isinstance(record, dict):
            raise BackupError("keyring has no key for that id")
        passphrase_file = _keyring_secret(keyring, str(record["passphrase_file"]))
    assert_separated(archive, passphrase_file, keyring, dest=dest)
    return read_passphrase_file(passphrase_file)


def verify_archive(
    archive: Path,
    *,
    passphrase_file: Path | None = None,
    keyring: Path | None = None,
    work_parent: Path | None = None,
    observer: Callable[[Path], None] | None = None,
) -> dict[str, Any]:
    passphrase = resolve_open_secret(archive, passphrase_file=passphrase_file, keyring=keyring)
    _header, plaintext = open_sealed(read_regular_file(archive), passphrase)
    work = create_private_dir(work_parent)
    try:
        manifest = unpack_payload(plaintext, work)
        verify_unpacked(work, manifest)
        if observer is not None:
            observer(work)
        return manifest
    finally:
        wipe_tree(work)


def restore_archive(
    archive: Path,
    dest: Path,
    *,
    passphrase_file: Path | None = None,
    keyring: Path | None = None,
    observer: Callable[[Path], None] | None = None,
) -> dict[str, Any]:
    if dest.exists() and (not dest.is_dir() or _is_reparse(dest) or any(dest.iterdir())):
        raise BackupError("restore destination is not an empty directory")
    passphrase = resolve_open_secret(
        archive, passphrase_file=passphrase_file, keyring=keyring, dest=dest
    )
    _header, plaintext = open_sealed(read_regular_file(archive), passphrase)
    parent = dest.parent
    if not parent.is_dir() or _is_reparse(parent):
        raise BackupError("restore directory does not exist")
    # Stage beside dest so the final rename stays on one volume.
    partial = create_private_dir(parent)
    try:
        manifest = unpack_payload(plaintext, partial)
        verify_unpacked(partial, manifest)
        if observer is not None:
            observer(partial)
        if dest.exists():
            dest.rmdir()
        os.replace(partial, dest)
        partial = None
        try:
            restrict_private(dest)
        except BackupError:
            wipe_tree(dest)
            raise
        return manifest
    finally:
        wipe_tree(partial)


def run_backup(
    root: Path,
    output: Path,
    *,
    passphrase_file: Path | None = None,
    keyring: Path | None = None,
    key_id: str | None = None,
    binds: Mapping[str, Path] | None = None,
    work_parent: Path | None = None,
) -> dict[str, Any]:
    passphrase, resolved_id = resolve_backup_secret(
        root=root,
        output=output,
        passphrase_file=passphrase_file,
        keyring=keyring,
        key_id=key_id,
    )
    manifest = backup_platform(
        root,
        output,
        passphrase=passphrase,
        key_id=resolved_id,
        binds=binds,
        work_parent=work_parent,
    )
    manifest["key_id"] = resolved_id
    return manifest


def summary_lines(manifest: Mapping[str, Any], *, key_id: str | None = None) -> list[str]:
    """Audit lines. Paths and hashes only; never file bodies or passphrases."""
    lines = [
        f"entries={len(manifest.get('entries', []))} excluded={len(manifest.get('excluded', []))} missing={len(manifest.get('missing', []))}"
    ]
    if key_id:
        lines.append(f"key_id={key_id}")
    entries = manifest.get("entries", [])
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict):
                lines.append(f"file {entry.get('path')} sha256={entry.get('sha256')} tier={entry.get('tier')}")
    for bucket in ("excluded", "missing", "notes"):
        items = manifest.get(bucket, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                lines.append(f"{bucket} {item.get('path')} {item.get('reason')}")
    return lines
