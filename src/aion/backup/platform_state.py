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
import ctypes
import errno
import functools
import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import time
import warnings
from collections.abc import Callable, Mapping, Sequence
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"AIONBAK1"
PAYLOAD_MAGIC = b"AIONPLD1"
FORMAT_VERSION = 2
KEY_LEN = 32
SALT_LEN = 16
NONCE_LEN = 12
# New archives use the v2 row. v1 stays decrypt-only at its original cost.
# (kdf, N, r, p). Header n/r/p are never the cost.
_KDF_ROWS: dict[int, tuple[str, int, int, int]] = {
    1: ("scrypt", 2**15, 8, 1),
    2: ("scrypt", 2**17, 8, 1),
}
SCRYPT_N = _KDF_ROWS[FORMAT_VERSION][1]
SCRYPT_R = _KDF_ROWS[FORMAT_VERSION][2]
SCRYPT_P = _KDF_ROWS[FORMAT_VERSION][3]
# OpenSSL 3 rejects maxmem == 128 * N * r. 256 MiB is above that floor for N=2^17, r=8.
SCRYPT_MAXMEM = 256 * 1024 * 1024
MAX_HEADER = 65_536
# One AES-GCM message. Far below the 2^31-1 byte AESGCM limit. Larger trees need a later streaming format.
MAX_PLAINTEXT = 512 * 1024 * 1024
MIN_PASSPHRASE = 12
MIN_PASSPHRASE_DISTINCT = 5
MAX_PASSPHRASE_BYTES = 1024
_WIPE_CHUNK = 1024 * 1024
_DATA_ROOT_ENV = "AION_DATA_ROOT"
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ALLOWED_ACE_SIDS = frozenset({"S-1-5-18", "S-1-5-32-544"})
_ACE_ACCESS_ALLOWED = 0
_ACE_ACCESS_DENIED = 1
_INHERITED_ACE = 0x10

AUTH_TABLES = ("accounts", "sessions", "attempts", "locks", "audit")
_SQLITE_MAGIC = b"SQLite format 3\x00"
_SQLITE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3"})
# SQLite opens these next to the database and follows links. Check them first.
_SQLITE_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")

# Canonical paths inside the archive. Live files that sit elsewhere are
# passed with --bind; nothing here is an implicit production location.
TIER1_REQUIRED: tuple[tuple[str, str], ...] = (
    ("auth.db", "auth/auth.db"),
    ("gate.json", "gate/gate.json"),
    ("ca.key", "tls/ca.key"),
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
TIER2_PLATFORM_DIRS: tuple[tuple[str, str], ...] = (("holds", "config/holds"),)
TIER2_DATA_DIRS: tuple[tuple[str, str], ...] = (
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
_BIND_LOGICALS = frozenset(
    logical for logical, _rel in (*TIER1_REQUIRED, *TIER1_OPTIONAL, *TIER2_FILES)
) | {"ssh-key", "known_hosts"}
_SKIP_DIR_NAMES = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"})


class BackupError(Exception):
    """Fail-closed backup error. The message never includes secret bytes."""


def validate_key_id(key_id: str) -> str:
    """Accept ``^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`` and nothing else."""
    if not isinstance(key_id, str) or _KEY_ID_RE.fullmatch(key_id) is None:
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


def _lstat_regular(path: Path) -> os.stat_result:
    """``lstat`` a regular file. FIFO, device, and other non-regular types fail closed.

    This does not open ``path``. Opening a POSIX FIFO would block until another
    process opens the other end.
    """
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    try:
        info = path.lstat()
    except OSError:
        raise BackupError("unreadable file") from None
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("not a regular file")
    return info


def _open_regular(path: Path) -> int:
    """Open a regular file without blocking on a FIFO.

    ``lstat`` rejects non-regular files first. ``O_NONBLOCK`` covers the race
    where the path is replaced by a FIFO before ``open``. ``fstat`` checks the
    descriptor that was actually opened. The caller closes the descriptor.
    """
    _lstat_regular(path)
    fd = _open_nofollow(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise BackupError("not a regular file")
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_regular_file(path: Path, *, max_bytes: int | None = None) -> bytes:
    """Read a regular file. ``max_bytes`` refuses before the body is read.

    The size comes from ``lstat`` / ``fstat``. A file that grows past the cap
    stops at the next block instead of being read to the end. A FIFO or other
    non-regular file is rejected before ``open``.
    """
    info = _lstat_regular(path)
    if max_bytes is not None and info.st_size > max_bytes:
        _check_plaintext_limit(MAX_PLAINTEXT + 1)
    fd = _open_regular(path)
    try:
        chunks: list[bytes] = []
        total = 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            if max_bytes is not None and total + len(block) > max_bytes:
                _check_plaintext_limit(MAX_PLAINTEXT + 1)
            total += len(block)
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


@functools.lru_cache(maxsize=1)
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


def _sid_text(raw: bytes) -> str | None:
    """Binary SID to ``S-1-...``. Returns None when the bytes are not a SID."""
    if len(raw) < 8:
        return None
    revision = raw[0]
    count = raw[1]
    if revision != 1 or count > 15:
        return None
    need = 8 + 4 * count
    if len(raw) < need:
        return None
    authority = int.from_bytes(raw[2:8], "big")
    subs = [str(struct.unpack_from("<I", raw, 8 + 4 * i)[0]) for i in range(count)]
    body = "-" + "-".join(subs) if subs else ""
    return f"S-1-{authority}{body}"


def dacl_grants_other_users(blob: bytes, allowed: frozenset[str]) -> bool:
    """True unless every allow ACE is explicit and its SID is in ``allowed``.

    An inherited ACE, an unknown ACE type, a truncated ACL, or an allow SID
    outside ``allowed`` is treated as open. Deny ACEs do not grant access.
    """
    if len(blob) < 8:
        return True
    ace_count = struct.unpack_from("<H", blob, 4)[0]
    offset = 8
    allowed_folded = {item.upper() for item in allowed}
    for _ in range(ace_count):
        if offset + 4 > len(blob):
            return True
        ace_type, ace_flags, ace_size = struct.unpack_from("<BBH", blob, offset)
        if ace_size < 8 or offset + ace_size > len(blob):
            return True
        if ace_flags & _INHERITED_ACE:
            return True
        if ace_type == _ACE_ACCESS_ALLOWED:
            sid = _sid_text(blob[offset + 8 : offset + ace_size])
            if sid is None or sid.upper() not in allowed_folded:
                return True
        elif ace_type != _ACE_ACCESS_DENIED:
            return True
        offset += ace_size
    return False


def _windows_acl_allows_other(path: Path) -> bool:
    """Walk the DACL with ``GetNamedSecurityInfoW``. Language-independent."""
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_info = advapi.GetNamedSecurityInfoW
    get_info.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    get_info.restype = wintypes.DWORD
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    owner = ctypes.c_void_p()
    group = ctypes.c_void_p()
    dacl = ctypes.c_void_p()
    sacl = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    status = get_info(
        str(path),
        1,  # SE_FILE_OBJECT
        0x1 | 0x4,  # OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
        ctypes.byref(owner),
        ctypes.byref(group),
        ctypes.byref(dacl),
        ctypes.byref(sacl),
        ctypes.byref(descriptor),
    )
    owner_sid: str | None = None
    try:
        if status != 0 or not dacl.value or not owner.value:
            return True
        owner_count = ctypes.c_ubyte.from_address(owner.value + 1).value
        if owner_count > 15:
            return True
        owner_sid = _sid_text(ctypes.string_at(owner.value, 8 + 4 * owner_count))
        if owner_sid is None:
            return True
        revision = ctypes.c_ubyte.from_address(dacl.value)
        # AclSize is a WORD at offset 2.
        acl_size = ctypes.c_ushort.from_address(dacl.value + 2).value
        if revision.value == 0 or acl_size < 8:
            return True
        blob = ctypes.string_at(dacl.value, acl_size)
    finally:
        if descriptor.value:
            kernel.LocalFree(descriptor)
    allowed = set(_ALLOWED_ACE_SIDS)
    allowed.add(_windows_user_sid())
    if owner_sid.upper() not in {item.upper() for item in allowed}:
        return True
    return dacl_grants_other_users(blob, frozenset(allowed))


def acl_allows_other_users(path: Path) -> bool:
    """True when someone outside SYSTEM, Administrators, and the current user can read ``path``.

    POSIX uses the mode bits. Windows walks the binary DACL. Inherited ACEs are rejected.
    """
    if os.name != "nt":
        try:
            info = path.lstat()
            if info.st_mode & 0o077:
                return True
            geteuid = getattr(os, "geteuid", None)
            if callable(geteuid) and info.st_uid != geteuid():
                return True
            return False
        except OSError:
            return True
    return _windows_acl_allows_other(path)


def _clip_acl_detail(path: Path, text: str) -> str:
    cleaned = text.replace(str(path), "path").replace("\r", " ").strip()
    return " ".join(cleaned.splitlines())[:180]


def _windows_set_private_dacl(path: Path, *, sid: str, is_dir: bool) -> None:
    """Apply a protected DACL granting full access only to SYSTEM, Administrators, and ``sid``."""
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    conv = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    conv.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.ULONG),
    ]
    conv.restype = wintypes.BOOL
    get_dacl = advapi.GetSecurityDescriptorDacl
    get_dacl.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.BOOL),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.BOOL),
    ]
    get_dacl.restype = wintypes.BOOL
    set_info = advapi.SetNamedSecurityInfoW
    set_info.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    set_info.restype = wintypes.DWORD
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p

    ace_flags = "OICI" if is_dir else ""
    sddl = f"D:P(A;{ace_flags};FA;;;SY)(A;{ace_flags};FA;;;BA)(A;{ace_flags};FA;;;{sid})"
    sd = ctypes.c_void_p()
    if not conv(sddl, 1, ctypes.byref(sd), None):
        raise BackupError(f"could not set a private ACL: sddl error {ctypes.get_last_error()}")
    try:
        present = wintypes.BOOL()
        dacl = ctypes.c_void_p()
        defaulted = wintypes.BOOL()
        if not get_dacl(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)) or not present.value:
            raise BackupError("could not set a private ACL: missing dacl")
        # SE_FILE_OBJECT=1, DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        status = set_info(str(path), 1, 0x4 | 0x80000000, None, None, dacl, None)
        if status != 0:
            raise BackupError(f"could not set a private ACL: error {status}")
    finally:
        if sd.value:
            kernel.LocalFree(sd)


def restrict_private(path: Path) -> None:
    """Owner-only on POSIX. On Windows, apply a protected DACL for SYSTEM, Administrators, and the current user."""
    if os.name != "nt":
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise BackupError("refusing to follow a symlink")
        if stat.S_ISREG(mode):
            os.chmod(path, 0o600)
        elif stat.S_ISDIR(mode):
            os.chmod(path, 0o700)
        else:
            raise BackupError("refusing to change permissions on non-regular path")
        return
    sid = _windows_user_sid()
    _windows_set_private_dacl(path, sid=sid, is_dir=stat.S_ISDIR(path.lstat().st_mode))
    if acl_allows_other_users(path):
        completed = subprocess.run(["icacls", str(path)], capture_output=True, check=False)
        detail = _clip_acl_detail(path, _decode_process_output(completed.stdout or completed.stderr))
        raise BackupError(f"could not set a private ACL: {detail}".rstrip())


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


def _wipe_file(path: Path) -> None:
    """Overwrite a regular file in 1 MiB chunks. There is no size skip."""
    try:
        size = path.stat().st_size
    except OSError:
        return
    try:
        with open(path, "r+b") as handle:
            remaining = size
            while remaining:
                chunk = b"\x00" * min(_WIPE_CHUNK, remaining)
                handle.write(chunk)
                remaining -= len(chunk)
            handle.flush()
    except OSError:
        return


def wipe_tree(path: Path | None) -> None:
    """Best-effort overwrite, then delete the directory.

    This does not promise that a key previously held in a Python object is gone from RAM.
    """
    if path is None or not path.exists():
        return
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [name for name in dirnames if not _is_reparse(Path(dirpath) / name)]
        for name in filenames:
            file_path = Path(dirpath) / name
            if _is_reparse(file_path):
                continue
            _wipe_file(file_path)

    def _on_rm_error(func: Callable[..., Any], target: str, _exc: Any) -> None:
        _chmod_quiet(Path(target))
        func(target)

    if sys.version_info >= (3, 12):
        remove = getattr(shutil, "rmtree")
        remove(path, onexc=_on_rm_error)
    else:
        shutil.rmtree(path, onerror=_on_rm_error)


def _fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_all(fd: int, data: bytes | memoryview) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0 or written > len(view):
            raise BackupError("output was truncated")
        view = view[written:]
    os.fsync(fd)


def _unlink_quiet(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink()
    except OSError:
        return


def _write_new_private(path: Path, data: bytes) -> None:
    """Create ``path`` and fsync it. The caller has already rejected a symlink."""
    fd = os.open(path, _binary_flags(os.O_CREAT | os.O_EXCL | os.O_WRONLY), 0o600)
    os.close(fd)
    restrict_private(path)
    fd = _open_nofollow(path, os.O_WRONLY)
    try:
        _write_all(fd, data)
    finally:
        os.close(fd)
    if path.stat().st_size != len(data):
        raise BackupError("output was truncated")
    restrict_private(path)
    if acl_allows_other_users(path):
        raise BackupError("could not set a private ACL")


def atomic_write_private(
    dest: Path,
    data: bytes,
    *,
    overwrite: bool,
    pre_replace: Callable[[Path], None] | None = None,
) -> None:
    """Write ``dest`` privately.

    Size, ACL, and ``pre_replace`` run on the partial file before ``os.replace``.
    When ``overwrite`` replaces an existing file, a same-directory private copy is
    fsynced first. A failure after the replace restores that copy and does not
    delete ``dest``. A failed create (``overwrite`` is false) still removes the
    new file.
    """
    if _is_reparse(dest):
        raise BackupError("refusing to follow a symlink")
    existed = dest.exists()
    if existed and not overwrite:
        raise BackupError("output already exists")
    if existed and dest.is_dir():
        raise BackupError("output is a directory")
    parent = dest.parent
    if not parent.is_dir() or _is_reparse(parent):
        raise BackupError("output directory does not exist")
    partial = parent / (dest.name + ".partial")
    rollback = parent / (dest.name + ".rollback")
    if partial.exists() or _is_reparse(partial) or rollback.exists() or _is_reparse(rollback):
        raise BackupError("partial output already exists")
    replaced = False
    try:
        _write_new_private(partial, data)
        if pre_replace is not None:
            pre_replace(partial)
        if existed:
            _write_new_private(rollback, read_regular_file(dest))
            _fsync_dir(parent)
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
        if not replaced:
            _unlink_quiet(partial)
            _unlink_quiet(rollback)
        elif existed:
            if rollback.exists():
                os.replace(rollback, dest)
        else:
            _unlink_quiet(dest)
        raise
    else:
        _unlink_quiet(rollback)


def check_passphrase(text: str) -> None:
    raw = text.encode("utf-8")
    if len(raw) > MAX_PASSPHRASE_BYTES or len(text) < MIN_PASSPHRASE or len(set(text)) < MIN_PASSPHRASE_DISTINCT:
        raise BackupError("passphrase does not meet the minimum length")


def read_passphrase_file(path: Path) -> str:
    if _is_reparse(path):
        raise BackupError("passphrase file is missing")
    try:
        info = path.lstat()
    except OSError:
        raise BackupError("passphrase file is missing") from None
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("not a regular file")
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
    data_root: Path | None = None,
    output_must_leave_root: bool = False,
) -> None:
    """Keep recovery secrets and the archive out of each other's directory trees.

    ``data_root``, when set, is an independent data directory. Secrets and the
    archive must not sit inside it. A secret must not sit in the archive's
    directory or any subdirectory, and the archive must not sit in the secret's
    directory or any subdirectory.
    """
    archive_resolved = archive.resolve()
    archive_dir = archive_resolved.parent
    for secret in secrets:
        if secret is None:
            continue
        resolved = secret.resolve()
        secret_dir = resolved.parent
        if resolved == archive_resolved or _is_inside(resolved, archive_dir) or _is_inside(archive_resolved, secret_dir):
            raise BackupError("recovery secret must not sit in the same directory as the archive")
        if root is not None and _is_inside(resolved, root):
            raise BackupError("recovery secret must not sit inside the platform root")
        if data_root is not None and _is_inside(resolved, data_root):
            raise BackupError("recovery secret must not sit inside the data root")
        if dest is not None and _is_inside(resolved, dest):
            raise BackupError("recovery secret must not sit inside the restore directory")
    if data_root is not None and _is_inside(archive_resolved, data_root):
        raise BackupError("archive must be written outside the data root")
    if output_must_leave_root and root is not None and _is_inside(archive, root):
        raise BackupError("archive must be written outside the platform root")


def _kdf_row(version: int) -> tuple[str, int, int, int]:
    row = _KDF_ROWS.get(version)
    if row is None:
        raise BackupError("unrecognized archive version")
    return row


def derive_key(
    passphrase: str,
    salt: bytes,
    *,
    n: int = SCRYPT_N,
    r: int = SCRYPT_R,
    p: int = SCRYPT_P,
) -> bytes:
    """Stretch a passphrase with scrypt. The caller passes a whitelisted row."""
    if len(salt) != SALT_LEN:
        raise BackupError("authentication failed")
    check_passphrase(passphrase)
    return hashlib.scrypt(
        passphrase.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=KEY_LEN,
        maxmem=SCRYPT_MAXMEM,
    )


def _header_bytes(key_id: str, salt: bytes, nonce: bytes, *, version: int) -> bytes:
    kdf, n, r, p = _kdf_row(version)
    header = {
        "kdf": kdf,
        "key_id": validate_key_id(key_id),
        "n": n,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "p": p,
        "r": r,
        "salt": base64.b64encode(salt).decode("ascii"),
        "v": version,
    }
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _check_plaintext_limit(size: int) -> None:
    if size > MAX_PLAINTEXT:
        raise BackupError(f"archive plaintext exceeds {MAX_PLAINTEXT} bytes")


def seal_plaintext(plaintext: bytes, *, passphrase: str, key_id: str, version: int = FORMAT_VERSION) -> bytes:
    _check_plaintext_limit(len(plaintext))
    kdf, n, r, p = _kdf_row(version)
    if kdf != "scrypt":
        raise BackupError("unrecognized archive version")
    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    header = _header_bytes(key_id, salt, nonce, version=version)
    key = derive_key(passphrase, salt, n=n, r=r, p=p)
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

    The KDF cost comes from the version whitelist, looked up before scrypt.
    Header ``n``, ``r``, and ``p`` are not the cost. After the tag check they
    must match that row exactly. v=1 stays at N=2^15, r=8, p=1.
    """
    header, ciphertext = _split_archive(blob)
    parsed, salt, nonce = _decode_header_material(header)
    version = parsed.get("v")
    if type(version) is not int:
        raise BackupError("unrecognized archive version")
    kdf, n, r, p = _kdf_row(version)
    # The tag is 16 bytes. Refuse a ciphertext that cannot fit before running scrypt.
    if len(ciphertext) < 16:
        raise BackupError("archive is truncated")
    _check_plaintext_limit(len(ciphertext) - 16)
    key = derive_key(passphrase, salt, n=n, r=r, p=p)
    try:
        try:
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, header)
        except InvalidTag:
            raise BackupError("authentication failed") from None
    finally:
        del key
    _check_plaintext_limit(len(plaintext))
    checked, _salt, _nonce = _decode_header_material(header)
    if (
        checked.get("v") != version
        or checked.get("kdf") != kdf
        or checked.get("n") != n
        or checked.get("r") != r
        or checked.get("p") != p
    ):
        raise BackupError("authentication failed")
    key_id = checked.get("key_id")
    if not isinstance(key_id, str):
        raise BackupError("authentication failed")
    validate_key_id(key_id)
    return checked, plaintext


def claimed_key_id(header: bytes) -> str:
    """Key id from an unauthenticated header, used only to choose a passphrase file.

    ``header`` is the JSON header, not the whole archive.
    """
    parsed, _salt, _nonce = _decode_header_material(header)
    key_id = parsed.get("key_id")
    if not isinstance(key_id, str):
        raise BackupError("archive header is not valid")
    return validate_key_id(key_id)


def read_archive_header(path: Path) -> bytes:
    """Read the authenticated header only. At most 64 KiB plus the 12-byte prefix.

    The file must be a regular file. A FIFO is rejected before ``open`` so this
    does not wait for a writer.
    """
    fd = _open_regular(path)
    try:
        prefix = _read_exact(fd, len(MAGIC) + 4)
        if prefix[: len(MAGIC)] != MAGIC:
            raise BackupError("unrecognized archive")
        (header_len,) = struct.unpack(">I", prefix[len(MAGIC) :])
        if header_len == 0 or header_len > MAX_HEADER:
            raise BackupError("archive header is not valid")
        return _read_exact(fd, header_len)
    finally:
        os.close(fd)


def _read_exact(fd: int, size: int) -> bytes:
    chunks: list[bytes] = []
    left = size
    while left:
        block = os.read(fd, left)
        if not block:
            raise BackupError("archive is truncated")
        chunks.append(block)
        left -= len(block)
    return b"".join(chunks)


def build_payload(
    files: Sequence[tuple[Mapping[str, Any], bytes]],
    *,
    excluded: Sequence[Mapping[str, str]] | None = None,
    missing: Sequence[Mapping[str, Any]] | None = None,
    notes: Sequence[Mapping[str, str]] | None = None,
    created: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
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
        _check_plaintext_limit(offset)
    manifest = {
        "created": created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": entries,
        "excluded": [dict(item) for item in (excluded or ())],
        "missing": [dict(item) for item in (missing or ())],
        "notes": [dict(item) for item in (notes or ())],
        "v": FORMAT_VERSION,
    }
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload = PAYLOAD_MAGIC + struct.pack(">I", len(encoded)) + encoded + b"".join(blobs)
    _check_plaintext_limit(len(payload))
    return payload, manifest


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


def _mkdir_private(path: Path, secured_dirs: set[Path] | None = None) -> None:
    if secured_dirs is not None and path in secured_dirs:
        if _is_reparse(path) or not stat.S_ISDIR(path.lstat().st_mode):
            raise BackupError("refusing to follow a symlink")
        return
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    if path.exists():
        if _is_reparse(path) or not stat.S_ISDIR(path.lstat().st_mode):
            raise BackupError("refusing to follow a symlink")
        restrict_private(path)
        if secured_dirs is not None:
            secured_dirs.add(path)
        return
    os.mkdir(path, 0o700)
    if _is_reparse(path) or not stat.S_ISDIR(path.lstat().st_mode):
        raise BackupError("refusing to follow a symlink")
    restrict_private(path)
    if secured_dirs is not None:
        secured_dirs.add(path)


def _write_private_file(
    root: Path,
    rel: str,
    data: bytes | memoryview,
    *,
    secured_dirs: set[Path] | None = None,
) -> None:
    parts = safe_parts(rel)
    current = root
    for part in parts[:-1]:
        current = current / part
        _mkdir_private(current, secured_dirs)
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
    """Write archive members under ``dest``. Reject absolute paths, ``..``, and symlinks.

    Hashes are checked through a memoryview. Members are written one at a time
    and are not copied into a second list of slices.
    """
    if _is_reparse(dest) or not dest.is_dir():
        raise BackupError("unpack directory is not a private directory")
    manifest, body = _split_payload(plaintext)
    view = memoryview(body)
    expect = 0
    spans: list[tuple[str, int, int]] = []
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
        if offset != expect or offset + size > len(view):
            raise BackupError("archive payload is not valid")
        safe_parts(path)
        if hashlib.sha256(view[offset : offset + size]).hexdigest() != digest:
            raise BackupError(f"hash mismatch for {path}")
        spans.append((path, offset, size))
        expect += size
    if expect != len(view):
        raise BackupError("archive payload is not valid")
    secured_dirs: set[Path] = set()
    for path, offset, size in spans:
        _write_private_file(dest, path, view[offset : offset + size], secured_dirs=secured_dirs)
    return manifest


def _delete_sqlite_files(path: Path) -> None:
    for suffix in ("", *_SQLITE_SIDECAR_SUFFIXES):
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


def _sqlite_ro_uri(src: Path) -> str:
    """Absolute ``file:`` URI with ``mode=ro``. ``Path.as_uri`` percent-encodes the path."""
    return src.resolve().as_uri() + "?mode=ro"


def _connect_sqlite_ro(src: Path, *, timeout: float = 10) -> sqlite3.Connection:
    """Open ``src`` read-only. ``timeout`` of 0 does not wait on a writer."""
    conn = sqlite3.connect(_sqlite_ro_uri(src), uri=True, timeout=timeout)
    try:
        conn.execute("PRAGMA query_only = ON")
        if timeout <= 0:
            conn.execute("PRAGMA busy_timeout=0")
        else:
            conn.execute("PRAGMA busy_timeout=10000")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


# Rollback-journal header magic. A zeroed header is SQLite's commit record.
_JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")
_JOURNAL_HEADER = 512
# sqlite os.h: PENDING_BYTE is 0x40000000. RESERVED_BYTE is the next byte.
# EXCLUSIVE covers that byte as well. hasHotJournal is false while it is held.
_SQLITE_RESERVED_BYTE = 0x40000001
# sqlite3_vfs.mxPathname. A longer recorded name is not a super-journal.
_SUPER_NAME_LIMIT = 260 * 4 if sys.platform == "win32" else 512
_WIN_LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
_WIN_ERROR_LOCK_VIOLATION = 33


def _signed_name_checksum(name: bytes) -> int:
    """SQLite super-journal checksum. Each byte is a signed 8-bit value."""
    total = 0
    for byte in name:
        signed = byte - 256 if byte >= 128 else byte
        total = (total + signed) & 0xFFFFFFFF
    return total


def _super_path_is_absolute(name: bytes) -> bool:
    """True for a fully qualified path. Drive-relative and POSIX-relative paths are not."""
    if not name or b"\x00" in name:
        return False
    if sys.platform == "win32":
        if name.startswith(b"\\\\") or name.startswith(b"//"):
            return True
        return (
            len(name) >= 3
            and name[0:1].isalpha()
            and name[1:2] == b":"
            and name[2:3] in (b"\\", b"/")
        )
    return name.startswith(b"/")


def _super_target_action(name: bytes) -> tuple[str, Path | None]:
    """Classify a super-journal path without opening or following it.

    ``file`` plus the path means a regular file is there, so playback must roll
    back. ``keep`` means the final component is absent, which is SQLite's
    finished multi-database commit: do not roll the pages back. Anything that
    is not a proven absolute regular file, including a symlink, fails closed.
    """
    if not _super_path_is_absolute(name):
        raise BackupError("sqlite journal cannot be recovered")
    text = os.fsdecode(name)
    path = Path(text)
    # ".." would make the recorded path ambiguous. Ancestors may be directory
    # symlinks (/tmp, /var); only the final entry is refused when it is a link.
    if any(part == ".." for part in path.parts) or path.parent == path:
        raise BackupError("sqlite journal cannot be recovered")
    try:
        info = path.lstat()
    except FileNotFoundError:
        parent = path.parent
        try:
            parent_info = parent.lstat()
        except OSError:
            raise BackupError("sqlite journal cannot be recovered") from None
        if _is_reparse(parent) or not stat.S_ISDIR(parent_info.st_mode):
            raise BackupError("sqlite journal cannot be recovered")
        return "keep", None
    except OSError:
        raise BackupError("sqlite journal cannot be recovered") from None
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("sqlite journal cannot be recovered")
    return "file", path


def _super_journal_action(fd: int, size: int) -> tuple[str, Path | None]:
    """Read the trailer SQLite's ``readSuperJournal`` uses.

    A missing trailer, a bad checksum, or a name longer than ``mxPathname`` is
    not a pointer. SQLite then rolls the journal back. Checksum failure is the
    same: the bytes are corrupt, so playback must run.
    """
    if size < 16:
        return "none", None
    try:
        os.lseek(fd, size - 16, os.SEEK_SET)
        tail = os.read(fd, 16)
    except OSError:
        raise BackupError("sqlite journal cannot be recovered") from None
    if len(tail) != 16:
        raise BackupError("sqlite journal cannot be recovered")
    if tail[8:16] != _JOURNAL_MAGIC:
        return "none", None
    name_len = int.from_bytes(tail[0:4], "big")
    if name_len == 0 or name_len > _SUPER_NAME_LIMIT or name_len > size - 16:
        return "none", None
    try:
        os.lseek(fd, size - 16 - name_len, os.SEEK_SET)
        name = os.read(fd, name_len)
    except OSError:
        raise BackupError("sqlite journal cannot be recovered") from None
    if len(name) != name_len:
        raise BackupError("sqlite journal cannot be recovered")
    checksum = int.from_bytes(tail[4:8], "big")
    if checksum != _signed_name_checksum(name):
        return "none", None
    return _super_target_action(name)


def _posix_reserved_lock_held(path: Path) -> bool:
    """Non-blocking byte lock at SQLite's RESERVED offset. Uses ``fcntl``, not ``lockf``'s C API.

    Python's ``fcntl.lockf`` is ``F_SETLK`` on ``struct flock``, which is the
    lock SQLite takes. The descriptor must be writable or the call returns
    ``EBADF`` even when the byte is free. Acquiring the byte means it was
    free; it is released before this returns. A failure that is not "held"
    is not treated as free.
    """
    import importlib

    fcntl_mod: Any = importlib.import_module("fcntl")
    flags = _binary_flags(os.O_RDWR) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise BackupError("refusing to follow a symlink") from None
        raise BackupError("sqlite lock state is unknown") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise BackupError("not a regular file")
        try:
            fcntl_mod.lockf(
                fd,
                fcntl_mod.LOCK_EX | fcntl_mod.LOCK_NB,
                1,
                _SQLITE_RESERVED_BYTE,
                os.SEEK_SET,
            )
        except OSError as exc:
            held = exc.errno in (errno.EACCES, errno.EAGAIN)
            if held or exc.errno == getattr(errno, "EWOULDBLOCK", -1):
                return True
            raise BackupError("sqlite lock state is unknown") from None
        try:
            fcntl_mod.lockf(fd, fcntl_mod.LOCK_UN, 1, _SQLITE_RESERVED_BYTE, os.SEEK_SET)
        except OSError:
            raise BackupError("sqlite lock state is unknown") from None
        return False
    finally:
        os.close(fd)


def _windows_reserved_lock_held(path: Path) -> bool:
    """``LockFileEx`` on RESERVED_BYTE, matching ``winCheckReservedLock``.

    The probe is shared and immediate. Success means the byte was free, and
    the lock is dropped before this returns. ``ERROR_LOCK_VIOLATION`` means a
    writer holds RESERVED or EXCLUSIVE. Any other failure is not "free".
    """
    import msvcrt

    class _Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    flags = _binary_flags(os.O_RDWR) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise BackupError("refusing to follow a symlink") from None
        raise BackupError("sqlite lock state is unknown") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise BackupError("not a regular file")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        lock_file = kernel.LockFileEx
        unlock_file = kernel.UnlockFileEx
        overlapped_type = ctypes.POINTER(_Overlapped)
        # LockFileEx(hFile, dwFlags, dwReserved, low, high, lpOverlapped).
        lock_file.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            overlapped_type,
        ]
        lock_file.restype = wintypes.BOOL
        # UnlockFileEx(hFile, dwReserved, low, high, lpOverlapped). No dwFlags.
        # The six-argument LockFileEx signature shifts the length and the
        # OVERLAPPED pointer, so a free RESERVED byte is not released.
        unlock_file.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            overlapped_type,
        ]
        unlock_file.restype = wintypes.BOOL
        overlapped = _Overlapped()
        overlapped.Offset = _SQLITE_RESERVED_BYTE & 0xFFFFFFFF
        overlapped.OffsetHigh = (_SQLITE_RESERVED_BYTE >> 32) & 0xFFFFFFFF
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        ctypes.set_last_error(0)
        acquired = lock_file(
            handle,
            _WIN_LOCKFILE_FAIL_IMMEDIATELY,
            0,
            1,
            0,
            ctypes.byref(overlapped),
        )
        if acquired:
            ctypes.set_last_error(0)
            if not unlock_file(handle, 0, 1, 0, ctypes.byref(overlapped)):
                raise BackupError("sqlite lock state is unknown")
            return False
        if ctypes.get_last_error() == _WIN_ERROR_LOCK_VIOLATION:
            return True
        raise BackupError("sqlite lock state is unknown")
    finally:
        os.close(fd)


def _sqlite_reserved_lock_held(path: Path) -> bool:
    """True when some process holds SQLite's RESERVED lock or a stronger one."""
    if sys.platform == "win32":
        return _windows_reserved_lock_held(path)
    if sys.platform == "darwin" or sys.platform.startswith("linux"):
        return _posix_reserved_lock_held(path)
    raise BackupError("sqlite lock state is unknown")


def _rollback_journal_state(src: Path) -> tuple[str, Path | None]:
    """Classify ``src``'s rollback journal without writing the source.

    ``none`` is no journal, or an empty one. ``settled`` is a zeroed header.
    ``hot`` is a crash leftover: magic is present, nobody holds RESERVED, and
    playback must roll back. The path, when set, is a regular super-journal
    file that playback will consult. ``committed`` is a valid super-journal
    pointer whose file is already gone, so the pages on disk are the commit.
    ``active`` means a writer still holds RESERVED or EXCLUSIVE. That is not a
    crashed file. An unproven super-journal path fails closed.
    """
    candidate = Path(str(src) + "-journal")
    try:
        info = candidate.lstat()
    except FileNotFoundError:
        return "none", None
    except OSError:
        raise BackupError("sqlite sidecar is unreadable") from None
    if _is_reparse(candidate):
        raise BackupError("refusing to follow a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("not a regular file")
    if info.st_size == 0:
        return "none", None
    if info.st_size < _JOURNAL_HEADER:
        raise BackupError("sqlite journal cannot be recovered")
    fd = _open_regular(candidate)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or opened.st_size < _JOURNAL_HEADER:
            raise BackupError("sqlite journal cannot be recovered")
        header = os.read(fd, 28)
        if len(header) != 28:
            raise BackupError("sqlite journal cannot be recovered")
        magic = header[:8]
        # A zeroed header is the commit record. The sector field is zero as well.
        if magic == b"\x00" * 8:
            return "settled", None
        if magic != _JOURNAL_MAGIC:
            raise BackupError("sqlite journal cannot be recovered")
        sector = int.from_bytes(header[20:24], "big")
        if sector < 512 or sector > 65536 or sector & (sector - 1) or opened.st_size < sector:
            raise BackupError("sqlite journal cannot be recovered")
        action, super_path = _super_journal_action(fd, opened.st_size)
    finally:
        os.close(fd)
    if _sqlite_reserved_lock_held(src):
        return "active", None
    if action == "keep":
        return "committed", None
    return "hot", super_path


def _rollback_journal_kind(src: Path) -> str:
    """Journal class only. See ``_rollback_journal_state``."""
    kind, _super_path = _rollback_journal_state(src)
    return kind


def _reject_sqlite_sidecars(src: Path) -> None:
    """Refuse symlink and Windows reparse sidecars before SQLite opens them.

    ``-wal``, ``-shm``, and ``-journal`` are checked with ``lstat``. A missing
    sidecar is ignored. The target of a link is not opened or read. The direct
    ``Connection.backup()`` path and the staged copy both call this.
    """
    for suffix in _SQLITE_SIDECAR_SUFFIXES:
        candidate = Path(str(src) + suffix)
        try:
            candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise BackupError("sqlite sidecar is unreadable") from None
        if _is_reparse(candidate):
            raise BackupError("refusing to follow a symlink")


def _sqlite_sidecar_bytes(src: Path) -> int:
    """Bytes in regular sidecars. Calls ``_reject_sqlite_sidecars`` first."""
    _reject_sqlite_sidecars(src)
    total = 0
    for suffix in _SQLITE_SIDECAR_SUFFIXES:
        candidate = Path(str(src) + suffix)
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise BackupError("sqlite sidecar is unreadable") from None
        if not stat.S_ISREG(info.st_mode):
            raise BackupError("not a regular file")
        total += info.st_size
    return total


def _stage_sqlite_copy(src: Path) -> tuple[Path, Path]:
    """Copy a database and its regular sidecars into a private directory.

    ``-wal``, ``-shm``, and ``-journal`` are copied when they are regular files.
    ``src`` is not opened with SQLite and is not written. A hot rollback journal
    is applied later, on this private copy only.
    """
    _reject_sqlite_sidecars(src)
    parent = create_private_dir()
    try:
        staged = parent / src.name
        for suffix in ("", *_SQLITE_SIDECAR_SUFFIXES):
            candidate = Path(str(src) + suffix) if suffix else src
            try:
                info = candidate.lstat()
            except FileNotFoundError:
                if suffix:
                    continue
                raise
            if _is_reparse(candidate):
                raise BackupError("refusing to follow a symlink")
            if not stat.S_ISREG(info.st_mode):
                raise BackupError("not a regular file")
            data = read_regular_file(candidate)
            out = Path(str(staged) + suffix) if suffix else staged
            _write_new_private(out, data)
        # Refuse a copied journal SQLite cannot apply before the copy is opened.
        _rollback_journal_kind(staged)
        return parent, staged
    except BaseException:
        wipe_tree(parent)
        raise


def _recreate_private_db(dest: Path) -> None:
    """Replace ``dest`` with a new empty private file. Caller has closed every handle."""
    _delete_sqlite_files(dest)
    fd = os.open(dest, _binary_flags(os.O_CREAT | os.O_EXCL | os.O_RDWR), 0o600)
    os.close(fd)
    restrict_private(dest)


# sqlite3_backup_step keeps retrying SQLITE_BUSY. These codes stop that loop.
_SQLITE_BUSY = 5
_SQLITE_LOCKED = 6


def _abort_if_backup_busy(status: int, _remaining: int, _page_count: int) -> None:
    """Stop ``Connection.backup`` when the source is locked.

    CPython retries ``SQLITE_BUSY`` until the lock disappears, even when
    ``sleep`` is 0. A live writer must not be waited out.
    """
    if status in (_SQLITE_BUSY, _SQLITE_LOCKED):
        raise BackupError("sqlite writer is active")


def _copy_via_backup(
    src_conn: sqlite3.Connection,
    dest: Path,
    *,
    pages: int,
    sleep: float,
    progress: Callable[[int, int, int], None] | None = None,
) -> sqlite3.Connection:
    dest_conn = sqlite3.connect(str(dest), timeout=10)
    try:
        dest_conn.execute("PRAGMA busy_timeout=10000")
        src_conn.backup(dest_conn, pages=pages, sleep=sleep, progress=progress)
    except (sqlite3.Error, BackupError):
        dest_conn.close()
        raise
    return dest_conn


def _staged_journal_still_hot(staged: Path) -> bool:
    """True when the private ``-journal`` still starts with the hot magic."""
    candidate = Path(str(staged) + "-journal")
    try:
        info = candidate.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        raise BackupError("sqlite journal was not recovered") from None
    if _is_reparse(candidate) or not stat.S_ISREG(info.st_mode) or info.st_size < 8:
        raise BackupError("sqlite journal was not recovered")
    fd = _open_regular(candidate)
    try:
        return os.read(fd, 8) == _JOURNAL_MAGIC
    finally:
        os.close(fd)


def _rewrite_super_trailer(blob: bytes, new_name: bytes) -> bytes:
    """Point a private journal copy at a private super-journal file.

    SQLite may delete the super-journal after playback. The rewritten name is
    only in the copy, so that delete cannot reach the original file.
    """
    if b"\x00" in new_name or not new_name or len(new_name) > _SUPER_NAME_LIMIT:
        raise BackupError("sqlite journal cannot be recovered")
    if len(blob) < 20 or blob[-8:] != _JOURNAL_MAGIC:
        raise BackupError("sqlite journal cannot be recovered")
    name_len = int.from_bytes(blob[-16:-12], "big")
    # 4-byte page number, name, 4-byte length, 4-byte checksum, 8-byte magic.
    if name_len <= 0 or name_len > len(blob) - 20:
        raise BackupError("sqlite journal cannot be recovered")
    name_at = len(blob) - 16 - name_len
    checksum = _signed_name_checksum(new_name)
    return blob[:name_at] + new_name + len(new_name).to_bytes(4, "big") + checksum.to_bytes(4, "big") + blob[-8:]


def _retarget_super_journal(staged: Path, super_path: Path, directory: Path) -> None:
    """Copy the master journal into ``directory`` and retarget the private journal."""
    if _is_reparse(super_path):
        raise BackupError("refusing to follow a symlink")
    try:
        info = super_path.lstat()
    except OSError:
        raise BackupError("sqlite journal cannot be recovered") from None
    if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
        raise BackupError("sqlite journal cannot be recovered")
    payload = read_regular_file(super_path)
    private_super = directory / "master-journal"
    _write_new_private(private_super, payload)
    journal = Path(str(staged) + "-journal")
    rewritten = _rewrite_super_trailer(read_regular_file(journal), os.fsencode(str(private_super)))
    journal.unlink()
    _write_new_private(journal, rewritten)


def _open_staged_sqlite(staged: Path) -> sqlite3.Connection:
    """Open a private copy and let SQLite finish journal playback on that copy.

    ``query_only`` is set only after ``integrity_check``. A ``-journal`` that
    still starts with the hot magic was not finished, whether playback should
    have rolled it back or left the pages in place. ``integrity_check`` rejects
    a damaged file. It does not prove the pages came from one commit; the
    caller has to prove that before this opens the copy.
    """
    conn = sqlite3.connect(str(staged), timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        rows = [row[0] for row in conn.execute("PRAGMA integrity_check")]
        if rows != ["ok"]:
            raise BackupError("integrity_check failed")
        if _staged_journal_still_hot(staged):
            raise BackupError("sqlite journal was not recovered")
        conn.execute("PRAGMA query_only = ON")
    except BaseException:
        conn.close()
        raise
    return conn


# SQLite WAL header magic, either endianness. 0x377f0683 is the same header
# with the checksum endian bit set.
_WAL_MAGICS = (0x377F0682, 0x377F0683)


def _digest_regular(path: Path) -> bytes | None:
    """SHA-256 of a regular file, or ``None`` when the path is missing.

    A symlink, reparse point, or non-regular file is not a sidecar we can compare.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        raise BackupError("sqlite snapshot is not consistent") from None
    if _is_reparse(path) or not stat.S_ISREG(info.st_mode):
        raise BackupError("sqlite snapshot is not consistent")
    fd = _open_regular(path)
    try:
        digest = hashlib.sha256()
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                return digest.digest()
            digest.update(block)
    finally:
        os.close(fd)


def _sidecar_digest(path: Path) -> dict[str, bytes | None]:
    """Digest the database and its ``-wal``, ``-shm``, and ``-journal`` sidecars."""
    image: dict[str, bytes | None] = {}
    for suffix in ("", *_SQLITE_SIDECAR_SUFFIXES):
        candidate = path if suffix == "" else Path(str(path) + suffix)
        image[suffix] = _digest_regular(candidate)
    return image


def _require_same_bytes(src: Path, staged: Path) -> None:
    """Fail closed unless the private copy still matches the source byte for byte."""
    if _sidecar_digest(src) != _sidecar_digest(staged):
        raise BackupError("sqlite snapshot is not consistent")


def _read_prefix(path: Path, size: int) -> bytes:
    fd = _open_regular(path)
    try:
        return os.read(fd, size)
    finally:
        os.close(fd)


def _cold_wal_quiescent(src: Path) -> bool:
    """True when ``src`` is a WAL database with no live client and no rollback journal.

    SQLite creates ``-shm`` before it appends a frame or checkpoints. A regular
    ``-wal`` with a WAL header, no ``-shm``, and no ``-journal`` is the cold
    pair ``backup()`` cannot open when the directory refuses ``-shm``. This is
    not the rollback-journal ``none`` state: a DELETE writer never creates
    ``-wal``, and a matching journal classification does not prove this pair.
    """
    journal = Path(str(src) + "-journal")
    shm = Path(str(src) + "-shm")
    wal = Path(str(src) + "-wal")
    if _digest_regular(journal) is not None or _digest_regular(shm) is not None:
        return False
    wal_digest = _digest_regular(wal)
    if wal_digest is None:
        return False
    header = _read_prefix(wal, 32)
    if len(header) < 32:
        return False
    little = int.from_bytes(header[:4], "little")
    big = int.from_bytes(header[:4], "big")
    return little in _WAL_MAGICS or big in _WAL_MAGICS


def _prove_raw_stage(
    src: Path,
    staged: Path,
    journal_kind: str,
    super_path: Path | None,
) -> None:
    """Accept a raw copy only when its consistency does not depend on journal kind equality.

    ``hot`` and ``committed`` are proved by an unchanged rollback journal plus
    SQLite playback on the private copy. ``settled`` is a zeroed commit header
    that is still in place, with no RESERVED lock. ``cold-wal`` is proved by
    :func:`_cold_wal_quiescent`, not by the absence of a rollback journal.
    A DELETE database with no journal is not in that set: a writer can start
    after the first check, spill, commit, and unlink the journal during the
    copy, leaving ``none`` at both samples and a mixed page image behind.
    ``PRAGMA integrity_check`` is not that proof.
    """
    if journal_kind == "hot":
        _require_same_bytes(src, staged)
        later_kind, later_path = _rollback_journal_state(src)
        if later_kind != "hot" or later_path != super_path:
            raise BackupError("sqlite snapshot is not consistent")
        _require_same_bytes(src, staged)
        return
    if journal_kind == "committed":
        _require_same_bytes(src, staged)
        later_kind, later_path = _rollback_journal_state(src)
        if later_kind != "committed" or later_path is not None:
            raise BackupError("sqlite snapshot is not consistent")
        _require_same_bytes(src, staged)
        return
    if journal_kind == "settled":
        if _sqlite_reserved_lock_held(src):
            raise BackupError("sqlite writer is active")
        _require_same_bytes(src, staged)
        later_kind, _later_path = _rollback_journal_state(src)
        if later_kind != "settled":
            raise BackupError("sqlite snapshot is not consistent")
        _require_same_bytes(src, staged)
        return
    if journal_kind == "none" and _cold_wal_quiescent(src):
        _require_same_bytes(src, staged)
        if not _cold_wal_quiescent(src):
            raise BackupError("sqlite snapshot is not consistent")
        _require_same_bytes(src, staged)
        return
    raise BackupError("sqlite snapshot is not consistent")


def snapshot_sqlite(
    src: Path,
    dest: Path,
    *,
    require_auth_tables: bool,
    pages: int = 5,
    sleep: float = 0.0,
) -> dict[str, Any]:
    """Consistent copy via ``Connection.backup()``. Deletes ``dest`` if the copy fails.

    The source is opened ``mode=ro`` with ``PRAGMA query_only = ON``. Existing
    ``-wal``, ``-shm``, and ``-journal`` symlinks or Windows reparse points are
    refused before that open, and again before the staged copy. A regular
    ``-journal`` that is not a hot header, a zeroed commit header, or a proven
    super-journal state fails closed. A writer that still holds RESERVED or
    EXCLUSIVE is not a crashed file: the backup either takes SQLite's own
    non-blocking snapshot, or it is refused. It is not copied by reading the
    files. A hot journal, a settled commit header, and a cold WAL whose
    ``backup()`` cannot create ``-shm`` may be copied into a private directory.
    That copy is kept only when the source bytes are unchanged and the state
    is one of those proved cases. A rollback database with no journal is not
    proved by seeing ``none`` again after the copy. SQLite applies a hot
    journal only to the private copy. The source files are not written.
    ``PRAGMA integrity_check`` does not decide that the copy is one commit.
    """
    if _is_reparse(src) or not src.is_file():
        raise BackupError("sqlite source is missing")
    _reject_sqlite_sidecars(src)
    journal_kind, super_path = _rollback_journal_state(src)
    if dest.exists() or _is_reparse(dest):
        raise BackupError("snapshot target already exists")
    fd = os.open(dest, _binary_flags(os.O_CREAT | os.O_EXCL | os.O_RDWR), 0o600)
    os.close(fd)
    src_conn: sqlite3.Connection | None = None
    dest_conn: sqlite3.Connection | None = None
    staging: Path | None = None
    try:
        restrict_private(dest)
        try:
            if journal_kind == "active":
                src_conn = _connect_sqlite_ro(src, timeout=0)
                dest_conn = _copy_via_backup(
                    src_conn,
                    dest,
                    pages=pages,
                    sleep=0.0,
                    progress=_abort_if_backup_busy,
                )
            else:
                src_conn = _connect_sqlite_ro(src)
                dest_conn = _copy_via_backup(src_conn, dest, pages=pages, sleep=sleep)
            # A read-only backup of a hot journal would keep the uncommitted pages.
            if journal_kind == "hot":
                raise sqlite3.OperationalError("hot rollback journal")
        except sqlite3.OperationalError:
            # An active writer is not recovered by an unlocked file copy.
            if journal_kind == "active":
                raise BackupError("sqlite writer is active")
            # mode=ro can open a cold WAL, then backup() fails while creating -shm.
            # A hot rollback journal fails the read-only open and is recovered below.
            if src_conn is not None:
                src_conn.close()
                src_conn = None
            if dest_conn is not None:
                dest_conn.close()
                dest_conn = None
            if journal_kind in ("hot", "committed") and _sqlite_reserved_lock_held(src):
                raise BackupError("sqlite writer is active")
            _recreate_private_db(dest)
            staging, staged = _stage_sqlite_copy(src)
            # Kind equality is not a consistent copy. ``none`` before and after
            # still hides a DELETE commit that spilled and unlinked its journal
            # while the bytes were read. ``_prove_raw_stage`` names the states
            # that are safe and fails closed for every other rollback state.
            _prove_raw_stage(src, staged, journal_kind, super_path)
            if journal_kind == "hot" and super_path is not None:
                before_retarget = _sidecar_digest(src)
                super_before = _digest_regular(super_path)
                _retarget_super_journal(staged, super_path, staging)
                source_changed = _sidecar_digest(src) != before_retarget
                master_changed = _digest_regular(super_path) != super_before
                if source_changed or master_changed:
                    raise BackupError("sqlite snapshot is not consistent")
            src_conn = _open_staged_sqlite(staged)
            dest_conn = _copy_via_backup(src_conn, dest, pages=pages, sleep=sleep)
        if dest_conn is None:
            raise BackupError("sqlite backup failed")
        return _integrity(dest_conn, require_auth_tables=require_auth_tables)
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
        wipe_tree(staging)


def _sqlite_header(path: Path) -> bool:
    """Read 16 bytes of magic. A FIFO that replaces ``path`` cannot block this open.

    ``_read_member`` has already checked ``lstat``. ``_open_regular`` checks
    again, opens with ``O_NONBLOCK``, and ``fstat``s the descriptor. A symlink
    or other reparse point is still rejected. The caller closes nothing; this
    function closes the descriptor on both paths.
    """
    fd = _open_regular(path)
    try:
        return os.read(fd, 16) == _SQLITE_MAGIC
    finally:
        os.close(fd)


def _read_member(
    path: Path,
    logical: str,
    scratch: Path,
    *,
    max_bytes: int,
) -> tuple[bytes, dict[str, Any] | None]:
    """Read one member. Refuse before the body when ``max_bytes`` is too small.

    SQLite sources include regular sidecar bytes in that check so a large
    ``-wal`` is not opened. The 16-byte magic sniff runs only after the main
    file itself fits.
    """
    if _is_reparse(path):
        raise BackupError("refusing to follow a symlink")
    try:
        info = path.lstat()
    except OSError:
        raise BackupError("unreadable file") from None
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("not a regular file")
    if info.st_size > max_bytes:
        _check_plaintext_limit(MAX_PLAINTEXT + 1)
    suffix = path.suffix.lower()
    auth = logical == "auth.db"
    try:
        magic = _sqlite_header(path)
    except BackupError:
        raise
    except OSError:
        raise BackupError("unreadable file") from None
    if auth or magic:
        extra = _sqlite_sidecar_bytes(path)
        if info.st_size > max_bytes or extra > max_bytes - info.st_size:
            _check_plaintext_limit(MAX_PLAINTEXT + 1)
        dest = scratch / f"snap-{logical.replace('/', '_')}-{secrets.token_hex(8)}"
        snap = snapshot_sqlite(path, dest, require_auth_tables=auth)
        try:
            return read_regular_file(dest, max_bytes=max_bytes), snap
        finally:
            _delete_sqlite_files(dest)
    if suffix in _SQLITE_SUFFIXES:
        raise BackupError("sqlite name is not a database file")
    try:
        return read_regular_file(path, max_bytes=max_bytes), None
    except BackupError:
        raise
    except OSError:
        raise BackupError("unreadable file") from None


def _syntax_check(rel: str, data: bytes) -> None:
    suffix = Path(rel).suffix.lower()
    if suffix == ".json":
        try:
            json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise BackupError(f"syntax error in {rel}") from None
        return
    if suffix in (".yaml", ".yml"):
        try:
            yaml.safe_load(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, yaml.YAMLError):
            raise BackupError(f"syntax error in {rel}") from None


def _check_sqlite_member(path: Path, entry: Mapping[str, Any]) -> None:
    claimed = entry.get("sqlite")
    if not isinstance(claimed, dict):
        return
    # Unpacked members are single-file Connection.backup() snapshots with no -wal sidecar.
    # immutable=1 keeps the check strictly read-only without creating -shm in the unpack tree.
    has_sidecar = any(Path(str(path) + suffix).exists() for suffix in _SQLITE_SIDECAR_SUFFIXES)
    if has_sidecar:
        conn = _connect_sqlite_ro(path)
    else:
        uri = _sqlite_ro_uri(path) + "&immutable=1"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        conn.execute("PRAGMA query_only = ON")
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
        tier = entry.get("tier", 1)
        if type(tier) is not int or tier not in (1, 2):
            raise BackupError("archive payload is not valid")
        if tier == 1:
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


def root_relative(root: Path, raw: str, *, kind: str) -> str:
    """Root-relative posix path shared by ``ssh_key``, ``known_hosts``, and ``token_file``.

    Any colon is rejected, which covers a Windows drive and an NTFS alternate
    data stream. ``~`` is rejected so a setting cannot point at ``~/.ssh``.
    """
    message = f"{kind} must be a relative path inside the platform root"
    if not isinstance(raw, str):
        raise BackupError(message)
    text = raw.strip()
    if text == "" or text.startswith("~") or ":" in text or "\\" in text or text.startswith("/") or "\x00" in text:
        raise BackupError(message)
    try:
        parts = safe_parts(text)
    except BackupError:
        raise BackupError(message) from None
    # Lexical check only. resolve() would follow a symlink and hide it from the later reparse check.
    try:
        root.joinpath(*parts).absolute().relative_to(root.absolute())
    except ValueError:
        raise BackupError(message) from None
    return "/".join(parts)


def _token_relative(root: Path, raw: str) -> str:
    return root_relative(root, raw, kind="token_file")


def _ssh_key_rel(root: Path, raw: object) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise BackupError("ssh_key must be a relative path inside the platform root")
    name = raw.strip()
    if "/" not in name and "\\" not in name and ":" not in name and not name.startswith("~"):
        name = "ssh/" + name
    return root_relative(root, name, kind="ssh_key")


def parse_binds(items: Sequence[str]) -> dict[str, Path]:
    binds: dict[str, Path] = {}
    for item in items:
        logical, sep, raw = item.partition("=")
        if sep != "=" or not logical or not raw:
            raise BackupError("bind must be logical=path")
        prefixed = logical.startswith("token:") or logical.startswith("ssh-key:")
        if logical not in _BIND_LOGICALS and not prefixed:
            raise BackupError(f"unknown bind {logical}")
        if logical.startswith("token:"):
            safe_parts(logical.removeprefix("token:"))
        if logical.startswith("ssh-key:"):
            safe_parts(logical.removeprefix("ssh-key:"))
        path = Path(raw)
        if _is_reparse(path) or not path.is_file():
            raise BackupError(f"bind {logical} is not a regular file")
        binds[logical] = path
    return binds


def _source_for(root: Path, logical: str, rel: str, binds: Mapping[str, Path]) -> Path:
    if logical in binds:
        return binds[logical]
    return root.joinpath(*safe_parts(rel))


class _SizeBudget:
    """Running total of member bytes already accepted into the plaintext."""

    def __init__(self) -> None:
        self.used = 0

    def remaining(self) -> int:
        if self.used >= MAX_PLAINTEXT:
            return 0
        return MAX_PLAINTEXT - self.used

    def add(self, size: int) -> None:
        if size < 0 or self.used > MAX_PLAINTEXT or size > self.remaining():
            _check_plaintext_limit(MAX_PLAINTEXT + 1)
        self.used += size


def _add_file(
    files: list[tuple[dict[str, Any], bytes]],
    *,
    logical: str,
    rel: str,
    tier: int,
    path: Path,
    scratch: Path,
    budget: _SizeBudget,
    notes: list[dict[str, str]] | None = None,
    seen_paths: set[str] | None = None,
) -> None:
    try:
        data, info = _read_member(
            path,
            logical if logical == "auth.db" else rel,
            scratch,
            max_bytes=budget.remaining(),
        )
    except BackupError as exc:
        raise BackupError(f"{logical}: {exc}") from None
    budget.add(len(data))
    if tier == 1:
        _syntax_check(rel, data)
    else:
        try:
            _syntax_check(rel, data)
        except BackupError:
            if notes is not None:
                notes.append({"path": rel, "reason": "tier2-syntax-warning"})
    meta: dict[str, Any] = {"logical": logical, "path": rel, "tier": tier}
    if info is not None:
        meta["sqlite"] = info
    files.append((meta, data))
    if seen_paths is not None:
        seen_paths.add(rel)


def _expand_configured_path(root: Path, value: str) -> Path:
    if "\x00" in value:
        raise BackupError("data root is not a directory")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    return path


def resolve_platform_data_root(
    root: Path,
    loaded: object,
    *,
    environ: Mapping[str, str] | None = None,
) -> tuple[Path, bool]:
    """``AION_DATA_ROOT``, then ``paths.data_root``, then ``root``.

    The bool is true when a non-empty setting or environment value was present.
    """
    envmap: Mapping[str, str] = os.environ if environ is None else environ
    raw_env = envmap.get(_DATA_ROOT_ENV, "")
    if isinstance(raw_env, str) and raw_env.strip():
        return _expand_configured_path(root, raw_env.strip()), True
    if isinstance(loaded, dict) and "paths" in loaded:
        paths = loaded.get("paths")
        if paths is not None and not isinstance(paths, dict):
            raise BackupError("paths must be a mapping")
        if isinstance(paths, dict) and "data_root" in paths:
            value = paths.get("data_root")
            if value is None or (isinstance(value, str) and not value.strip()):
                return root, False
            if not isinstance(value, str):
                raise BackupError("paths.data_root must be a string")
            return _expand_configured_path(root, value.strip()), True
    return root, False


def _require_data_root(path: Path) -> None:
    if _is_reparse(path):
        raise BackupError("data root is not a directory")
    if not path.exists():
        raise BackupError("data root does not exist")
    if not path.is_dir():
        raise BackupError("data root is not a directory")
    try:
        os.listdir(path)
    except OSError:
        raise BackupError("data root is unreadable") from None


def _parse_settings_bytes(data: bytes) -> dict[str, Any]:
    try:
        loaded = yaml.safe_load(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, yaml.YAMLError):
        raise BackupError("syntax error in config/settings.yaml") from None
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise BackupError("syntax error in config/settings.yaml")
    return loaded


def _effective_settings(root: Path, binds: Mapping[str, Path] | None = None) -> dict[str, Any]:
    """Settings used for both collection and secret placement.

    ``--bind settings=<path>`` selects that file, even when it sits outside the
    platform root. ``paths.data_root`` in it is still the data root.
    """
    chosen = binds or {}
    bound = "settings" in chosen
    path = _source_for(root, "settings", "config/settings.yaml", chosen)
    if not bound and not path.exists():
        return {}
    if _is_reparse(path) or not path.is_file():
        raise BackupError("syntax error in config/settings.yaml")
    try:
        return _parse_settings_bytes(read_regular_file(path))
    except BackupError:
        raise
    except OSError:
        raise BackupError("syntax error in config/settings.yaml") from None


def independent_data_root(
    root: Path,
    *,
    binds: Mapping[str, Path] | None = None,
    settings: Mapping[str, Any] | None = None,
) -> Path | None:
    """The data root when it is a different directory from ``root``. Otherwise None."""
    loaded: object = settings if settings is not None else _effective_settings(root, binds)
    data_root, explicit = resolve_platform_data_root(root, loaded)
    if not explicit:
        return None
    _require_data_root(data_root)
    if data_root.resolve() == root.resolve():
        return None
    return data_root


def _known_hosts_rel(root: Path, loaded: object) -> str:
    raw = ""
    if isinstance(loaded, dict):
        ssh = loaded.get("ssh")
        if isinstance(ssh, dict) and "known_hosts" in ssh:
            value = ssh.get("known_hosts")
            if value is None:
                raw = ""
            elif not isinstance(value, str):
                raise BackupError("known_hosts must be a relative path inside the platform root")
            else:
                raw = value.strip()
    if not raw:
        raw = "ssh/known_hosts"
    return root_relative(root, raw, kind="known_hosts")


def _publickey_ssh_rels(root: Path, blob: bytes) -> list[str]:
    try:
        loaded = json.loads(blob.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BackupError("syntax error in config/device-inventory.json") from None
    if isinstance(loaded, dict) and isinstance(loaded.get("devices"), list):
        devices = loaded["devices"]
    elif isinstance(loaded, list):
        devices = loaded
    else:
        raise BackupError("device inventory is not valid")
    rels: list[str] = []
    seen: set[str] = set()
    for item in devices:
        if not isinstance(item, dict):
            raise BackupError("device inventory is not valid")
        method = item.get("auth_method")
        if not isinstance(method, str) or method.strip().lower() != "publickey":
            continue
        rel = _ssh_key_rel(root, item.get("ssh_key"))
        if rel not in seen:
            seen.add(rel)
            rels.append(rel)
    return rels


def _ssh_members(root: Path, rels: Sequence[str], binds: Mapping[str, Path]) -> list[tuple[str, str, Path]]:
    """One archive member per private key. A single key keeps the ``ssh-key`` bind name."""
    by_rel: dict[str, None] = {rel: None for rel in rels}
    for logical in binds:
        if not logical.startswith("ssh-key:"):
            continue
        rel = root_relative(root, logical.removeprefix("ssh-key:"), kind="ssh_key")
        by_rel.setdefault(rel, None)
    if "ssh-key" in binds and not by_rel:
        by_rel["ssh/id_ed25519"] = None
    single = len(by_rel) == 1
    members: list[tuple[str, str, Path]] = []
    for rel in by_rel:
        if single or rel == "ssh/id_ed25519":
            logical = "ssh-key"
        else:
            logical = "ssh-key:" + rel
        path = binds.get(logical)
        if path is None and single:
            path = binds.get("ssh-key")
        if path is None:
            path = binds.get("ssh-key:" + rel, root.joinpath(*safe_parts(rel)))
        members.append((logical, rel, path))
    return members


def _require_tier1(logical: str, rel: str, path: Path) -> None:
    if _is_reparse(path):
        raise BackupError(f"{logical}: refusing to follow a symlink")
    if not path.is_file():
        raise BackupError(f"missing tier-1 asset {logical} ({rel})")


def _walk_archive_dir(
    *,
    base: Path,
    rel: str,
    files: list[tuple[dict[str, Any], bytes]],
    missing: list[dict[str, Any]],
    excluded: list[dict[str, str]],
    notes: list[dict[str, str]],
    scratch: Path,
    absent_is_missing: bool,
    budget: _SizeBudget,
    seen_paths: set[str] | None = None,
) -> None:
    seen = seen_paths if seen_paths is not None else {str(meta["path"]) for meta, _blob in files}
    directory = base.joinpath(*safe_parts(rel))
    if _is_reparse(directory):
        if absent_is_missing:
            excluded.append({"path": rel, "reason": "symlink"})
            return
        raise BackupError(f"{rel}: refusing to follow a symlink")
    if not directory.exists():
        if absent_is_missing:
            missing.append({"path": rel, "reason": "absent", "required": False})
            return
        raise BackupError(f"missing tier-2 asset {rel}")
    if not directory.is_dir():
        if absent_is_missing:
            excluded.append({"path": rel, "reason": "not-a-directory"})
            return
        raise BackupError(f"{rel}: not a directory")
    found_file = False

    def _walk_failed(exc: OSError, *, base: Path = base, rel: str = rel) -> None:
        label = rel
        raw = exc.filename
        if isinstance(raw, bytes):
            raw = os.fsdecode(raw)
        if isinstance(raw, str) and raw:
            try:
                label = Path(raw).relative_to(base).as_posix()
            except ValueError:
                label = rel
        raise BackupError(f"unreadable directory {label}") from None

    for dirpath, dirnames, filenames in os.walk(directory, followlinks=False, onerror=_walk_failed):
        kept: list[str] = []
        for name in dirnames:
            child = Path(dirpath) / name
            try:
                child_rel = child.relative_to(base).as_posix()
            except ValueError:
                child_rel = rel
            if name in _SKIP_DIR_NAMES or _is_reparse(child):
                reason = "symlink" if _is_reparse(child) else "outside-restore-set"
                excluded.append({"path": child_rel, "reason": reason})
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            file_path = Path(dirpath) / name
            try:
                file_rel = file_path.relative_to(base).as_posix()
            except ValueError:
                raise BackupError(f"unreadable directory {rel}") from None
            if file_rel in seen:
                continue
            if _is_reparse(file_path):
                excluded.append({"path": file_rel, "reason": "symlink"})
                continue
            if name.endswith(("-wal", "-shm", "-journal")):
                excluded.append({"path": file_rel, "reason": "sqlite-sidecar"})
                continue
            if rel == "data":
                if file_rel == "data/cockpit.sqlite":
                    excluded.append({"path": file_rel, "reason": "derived-index"})
                    continue
                if name == ".cockpit.sqlite.lock" or name.endswith(".lock"):
                    excluded.append({"path": file_rel, "reason": "lock-file"})
                    continue
                if name.startswith(".cockpit.sqlite.") and name.endswith(".tmp"):
                    excluded.append({"path": file_rel, "reason": "temp-file"})
                    continue
            if not stat.S_ISREG(file_path.lstat().st_mode):
                excluded.append({"path": file_rel, "reason": "not-a-regular-file"})
                continue
            found_file = True
            _add_file(
                files,
                logical=file_rel,
                rel=file_rel,
                tier=2,
                path=file_path,
                scratch=scratch,
                budget=budget,
                notes=notes,
                seen_paths=seen,
            )
    if not found_file:
        notes.append({"path": rel, "reason": "empty"})


def collect_platform(
    root: Path,
    *,
    binds: Mapping[str, Path] | None = None,
    work_parent: Path | None = None,
    settings: Mapping[str, Any] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    if not root.is_dir() or _is_reparse(root):
        raise BackupError("platform root is not a directory")
    chosen = dict(binds or {})
    scratch = create_private_dir(work_parent)
    files: list[tuple[dict[str, Any], bytes]] = []
    seen_paths: set[str] = set()
    missing: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    notes: list[dict[str, str]] = []
    budget = _SizeBudget()
    try:
        for logical, rel in TIER1_REQUIRED:
            path = _source_for(root, logical, rel, chosen)
            _require_tier1(logical, rel, path)
            _add_file(
                files,
                logical=logical,
                rel=rel,
                tier=1,
                path=path,
                scratch=scratch,
                budget=budget,
                seen_paths=seen_paths,
            )
        settings_blob = next(blob for meta, blob in files if meta["logical"] == "settings")
        inventory_blob = next(blob for meta, blob in files if meta["logical"] == "inventory")
        loaded = _parse_settings_bytes(settings_blob)
        if settings is not None and loaded != settings:
            raise BackupError("syntax error in config/settings.yaml")
        data_root, explicit = resolve_platform_data_root(root, loaded)
        if explicit:
            _require_data_root(data_root)
        independent = explicit and data_root.resolve() != root.resolve()
        if independent:
            notes.append({"path": "data-root", "reason": "separate"})
        if "known_hosts" in chosen:
            hosts_rel = "ssh/known_hosts"
            hosts_path = chosen["known_hosts"]
        else:
            hosts_rel = _known_hosts_rel(root, loaded)
            hosts_path = root.joinpath(*safe_parts(hosts_rel))
        _require_tier1("known_hosts", hosts_rel, hosts_path)
        _add_file(
            files,
            logical="known_hosts",
            rel=hosts_rel,
            tier=1,
            path=hosts_path,
            scratch=scratch,
            budget=budget,
            seen_paths=seen_paths,
        )
        for logical, rel, path in _ssh_members(root, _publickey_ssh_rels(root, inventory_blob), chosen):
            _require_tier1(logical, rel, path)
            if rel in seen_paths:
                continue
            _add_file(
                files,
                logical=logical,
                rel=rel,
                tier=1,
                path=path,
                scratch=scratch,
                budget=budget,
                seen_paths=seen_paths,
            )
        token_rels: list[str] = []
        _walk_tokens(loaded, token_rels)
        for raw in token_rels:
            rel = _token_relative(root, raw)
            logical = "token:" + rel
            path = chosen.get(logical, root.joinpath(*safe_parts(rel)))
            if not path.is_file() or _is_reparse(path):
                raise BackupError(f"missing tier-1 asset {logical} ({rel})")
            if rel in seen_paths:
                continue
            _add_file(
                files,
                logical=logical,
                rel=rel,
                tier=1,
                path=path,
                scratch=scratch,
                budget=budget,
                seen_paths=seen_paths,
            )
        token_dir = root / "config"
        if token_dir.is_dir() and not _is_reparse(token_dir):
            for candidate in sorted(token_dir.glob("*.token")):
                rel = candidate.relative_to(root).as_posix()
                if rel in seen_paths:
                    continue
                if _is_reparse(candidate):
                    raise BackupError(f"token:{rel}: refusing to follow a symlink")
                if not candidate.is_file():
                    continue
                _add_file(
                    files,
                    logical="token:" + rel,
                    rel=rel,
                    tier=1,
                    path=candidate,
                    scratch=scratch,
                    budget=budget,
                    seen_paths=seen_paths,
                )
        for logical, rel in TIER1_OPTIONAL:
            path = _source_for(root, logical, rel, chosen)
            if _is_reparse(path):
                raise BackupError(f"{logical}: refusing to follow a symlink")
            if not path.exists():
                missing.append({"path": rel, "reason": "absent", "required": False})
                continue
            if not path.is_file():
                raise BackupError(f"{logical}: not a regular file")
            _add_file(
                files,
                logical=logical,
                rel=rel,
                tier=1,
                path=path,
                scratch=scratch,
                budget=budget,
                seen_paths=seen_paths,
            )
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
            _add_file(
                files,
                logical=logical,
                rel=rel,
                tier=2,
                path=path,
                scratch=scratch,
                budget=budget,
                notes=notes,
                seen_paths=seen_paths,
            )
        for _logical, rel in TIER2_PLATFORM_DIRS:
            _walk_archive_dir(
                base=root,
                rel=rel,
                files=files,
                missing=missing,
                excluded=excluded,
                notes=notes,
                scratch=scratch,
                absent_is_missing=True,
                budget=budget,
                seen_paths=seen_paths,
            )
        data_base = data_root if explicit else root
        for _logical, rel in TIER2_DATA_DIRS:
            _walk_archive_dir(
                base=data_base,
                rel=rel,
                files=files,
                missing=missing,
                excluded=excluded,
                notes=notes,
                scratch=scratch,
                absent_is_missing=True,
                budget=budget,
                seen_paths=seen_paths,
            )
        for rel, reason in NAMED_EXCLUSIONS:
            if (root / rel).exists():
                excluded.append({"path": rel, "reason": reason})
        files.sort(key=lambda item: str(item[0]["path"]))
        return build_payload(files, excluded=excluded, missing=missing, notes=notes)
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
    settings: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    check_passphrase(passphrase)
    validate_key_id(key_id)
    payload, manifest = collect_platform(root, binds=binds, work_parent=work_parent, settings=settings)
    sealed = seal_plaintext(payload, passphrase=passphrase, key_id=key_id)
    atomic_write_private(output, sealed, overwrite=False)
    return manifest


def _keyring_secret(keyring: Path, stored: str) -> Path:
    path = Path(stored)
    if not path.is_absolute():
        path = keyring.parent / path
    return path


def load_keyring(path: Path) -> dict[str, Any]:
    if _is_reparse(path):
        raise BackupError("keyring is missing")
    try:
        info = path.lstat()
    except OSError:
        raise BackupError("keyring is missing") from None
    if not stat.S_ISREG(info.st_mode):
        raise BackupError("not a regular file")
    assert_owner_only(path)
    try:
        data = json.loads(read_regular_file(path).decode("utf-8-sig"))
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
    existed = keyring.exists()
    if existed:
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

    def _loadable(path: Path) -> None:
        load_keyring(path)

    atomic_write_private(keyring, encoded, overwrite=existed, pre_replace=_loadable)
    return data


def console_prompt(label: str) -> str:
    """Read one hidden line. A non-TTY or a console that cannot hide input fails closed."""
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise BackupError("passphrase prompt is not a terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(label, stream=sys.stderr)
        except getpass.GetPassWarning:
            raise BackupError("passphrase echo could not be disabled") from None


def _strip_one_newline(text: str) -> str:
    """Remove at most one trailing CRLF or LF (PowerShell 5.1 right-click paste)."""
    if text.endswith("\r\n"):
        return text[:-2]
    if text.endswith("\n"):
        return text[:-1]
    return text


def prompt_passphrase(*, confirm: bool, prompt: Callable[[str], str] | None = None) -> str:
    """Read a passphrase. ``confirm`` requires a second matching entry.

    ``prompt`` is injected by tests. The CLI passes None and uses ``console_prompt``.
    """
    ask = prompt if prompt is not None else console_prompt
    try:
        first = _strip_one_newline(ask("Passphrase: "))
        second = _strip_one_newline(ask("Confirm passphrase: ")) if confirm else None
    except getpass.GetPassWarning:
        raise BackupError("passphrase echo could not be disabled") from None
    if confirm and first != second:
        raise BackupError("passphrase entries do not match")
    check_passphrase(first)
    return first


def write_passphrase_file(path: Path, text: str) -> None:
    """Store a new passphrase. The file is created, never overwritten, and holds no keyring copy."""
    check_passphrase(text)
    if "\n" in text or "\r" in text or "\x00" in text:
        raise BackupError("passphrase file must be one line")
    atomic_write_private(path, (text + "\n").encode("utf-8"), overwrite=False)


def resolve_backup_secret(
    *,
    root: Path,
    output: Path,
    passphrase_file: Path | None,
    keyring: Path | None,
    key_id: str | None,
    passphrase: str | None = None,
    binds: Mapping[str, Path] | None = None,
    settings: Mapping[str, Any] | None = None,
) -> tuple[str, str]:
    data_root = independent_data_root(root, binds=binds, settings=settings)
    if passphrase_file is None and keyring is None:
        if passphrase is None or key_id is None:
            raise BackupError("passphrase file and key id are required")
        check_passphrase(passphrase)
        validate_key_id(key_id)
        assert_separated(output, root=root, data_root=data_root, output_must_leave_root=True)
        return passphrase, key_id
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
    assert_separated(
        output,
        passphrase_file,
        keyring,
        root=root,
        data_root=data_root,
        output_must_leave_root=True,
    )
    return read_passphrase_file(passphrase_file), key_id


def resolve_open_secret(
    archive: Path,
    *,
    passphrase_file: Path | None,
    keyring: Path | None,
    dest: Path | None = None,
    passphrase: str | None = None,
) -> str:
    if passphrase is not None and passphrase_file is None and keyring is None:
        check_passphrase(passphrase)
        assert_separated(archive, dest=dest)
        return passphrase
    if passphrase_file is None:
        if keyring is None:
            raise BackupError("passphrase file or keyring is required")
        claimed = claimed_key_id(read_archive_header(archive))
        ring = load_keyring(keyring)
        record = ring["keys"].get(claimed)
        if not isinstance(record, dict):
            raise BackupError("keyring has no key for that id")
        passphrase_file = _keyring_secret(keyring, str(record["passphrase_file"]))
    assert_separated(archive, passphrase_file, keyring, dest=dest)
    return read_passphrase_file(passphrase_file)


def _reject_oversized_archive_file(path: Path) -> None:
    """Refuse a non-regular archive, or one that cannot fit inside the plaintext cap.

    The type comes from ``lstat`` before ``open``, so a FIFO is not waited on.
    The header is at most ``MAX_HEADER`` bytes and the tag is 16 bytes. A
    larger regular file is rejected from that size before its body is read.
    """
    info = _lstat_regular(path)
    overhead = len(MAGIC) + 4 + MAX_HEADER + 16
    if info.st_size > overhead + MAX_PLAINTEXT:
        _check_plaintext_limit(MAX_PLAINTEXT + 1)


def _replace_with_retry(src: Path, dst: Path) -> None:
    """Replace ``dst`` with ``src`` with bounded retries on transient Windows locks."""
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def verify_archive(
    archive: Path,
    *,
    passphrase_file: Path | None = None,
    keyring: Path | None = None,
    passphrase: str | None = None,
    work_parent: Path | None = None,
    observer: Callable[[Path], None] | None = None,
) -> dict[str, Any]:
    _reject_oversized_archive_file(archive)
    passphrase = resolve_open_secret(
        archive,
        passphrase_file=passphrase_file,
        keyring=keyring,
        passphrase=passphrase,
    )
    max_archive = len(MAGIC) + 4 + MAX_HEADER + 16 + MAX_PLAINTEXT
    _header, plaintext = open_sealed(read_regular_file(archive, max_bytes=max_archive), passphrase)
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
    passphrase: str | None = None,
    observer: Callable[[Path], None] | None = None,
) -> dict[str, Any]:
    if dest.exists() and (not dest.is_dir() or _is_reparse(dest) or any(dest.iterdir())):
        raise BackupError("restore destination is not an empty directory")
    _reject_oversized_archive_file(archive)
    passphrase = resolve_open_secret(
        archive,
        passphrase_file=passphrase_file,
        keyring=keyring,
        dest=dest,
        passphrase=passphrase,
    )
    max_archive = len(MAGIC) + 4 + MAX_HEADER + 16 + MAX_PLAINTEXT
    _header, plaintext = open_sealed(read_regular_file(archive, max_bytes=max_archive), passphrase)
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
        removed_empty = False
        if dest.exists():
            dest.rmdir()
            removed_empty = True
        try:
            _replace_with_retry(partial, dest)
        except BaseException:
            if removed_empty and not dest.exists():
                try:
                    dest.mkdir(mode=0o700)
                except OSError:
                    pass
            raise
        partial = None
        try:
            restrict_private(dest)
        except (BackupError, OSError):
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
    passphrase: str | None = None,
    binds: Mapping[str, Path] | None = None,
    work_parent: Path | None = None,
) -> dict[str, Any]:
    loaded = _effective_settings(root, binds)
    passphrase, resolved_id = resolve_backup_secret(
        root=root,
        output=output,
        passphrase_file=passphrase_file,
        keyring=keyring,
        key_id=key_id,
        passphrase=passphrase,
        binds=binds,
        settings=loaded,
    )
    manifest = backup_platform(
        root,
        output,
        passphrase=passphrase,
        key_id=resolved_id,
        binds=binds,
        work_parent=work_parent,
        settings=loaded,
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
