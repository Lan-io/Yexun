"""LAN-277: encrypted platform-state backup, verify, restore, and key rotation.

Synthetic trees only. Does not read a production root and does not execute any run_*.ps1.
"""

from __future__ import annotations

import errno
import getpass
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.backup import platform_state  # noqa: E402
from aion.backup.platform_state import (  # noqa: E402
    AUTH_TABLES,
    MAGIC,
    MAX_PLAINTEXT,
    SCRYPT_MAXMEM,
    BackupError,
    acl_allows_other_users,
    build_payload,
    claimed_key_id,
    console_prompt,
    dacl_grants_other_users,
    derive_key,
    load_keyring,
    open_sealed,
    parse_binds,
    prompt_passphrase,
    read_archive_header,
    resolve_open_secret,
    restore_archive,
    restrict_private,
    root_relative,
    rotate_key,
    run_backup,
    seal_plaintext,
    snapshot_sqlite,
    unpack_payload,
    validate_key_id,
    verify_archive,
    write_passphrase_file,
)

_PASSPHRASE = "correct-horse-battery-277"
_WRONG = "incorrect-horse-battery-277"
_ROTATED = "rotated-horse-battery-278"
_TOKEN = "synthetic-model-token-not-real"
_CA = "synthetic-ca-key-not-real"
_SSH = "synthetic-ssh-private-key-not-real"
_LOG = "UNIQUE-LOG-SECRET-NOT-IN-ARCHIVE"
_LINK = "UNIQUE-SYMLINK-TARGET-NOT-IN-ARCHIVE"
_SCHEMA = """
CREATE TABLE accounts (username TEXT PRIMARY KEY, display_name TEXT NOT NULL);
CREATE TABLE sessions (id TEXT PRIMARY KEY);
CREATE TABLE attempts (id INTEGER PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE locks (scope TEXT NOT NULL, key TEXT NOT NULL, until REAL NOT NULL, PRIMARY KEY (scope, key));
CREATE TABLE audit (id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL);
"""


def _secret(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    os.close(fd)
    restrict_private(path)
    flags = os.O_WRONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        os.write(fd, text.encode("utf-8"))
    finally:
        os.close(fd)


def _write(path: Path, text: str) -> None:
    """Plant exact UTF-8 bytes. ``write_text`` would turn LF into CRLF on Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _auth_db(path: Path, extra: tuple[tuple[str, str], ...] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(_SCHEMA)
    conn.execute("INSERT INTO accounts (username, display_name) VALUES ('user0', 'Zero')")
    conn.execute("INSERT INTO accounts (username, display_name) VALUES ('user1', 'One')")
    conn.execute("INSERT INTO sessions (id) VALUES ('sess-1')")
    conn.execute("INSERT INTO attempts (at) VALUES (1.5)")
    conn.execute("INSERT INTO locks (scope, key, until) VALUES ('user', 'user0', 9.0)")
    conn.execute("INSERT INTO audit (at, kind) VALUES (2.5, 'login')")
    for username, display in extra:
        conn.execute(
            "INSERT INTO accounts (username, display_name) VALUES (?, ?)",
            (username, display),
        )
    conn.commit()
    conn.close()


def _super_trailer(name: str) -> bytes:
    """SQLite super-journal trailer. The checksum treats each byte as signed."""
    raw = os.fsencode(name)
    total = 0
    for byte in raw:
        signed = byte - 256 if byte >= 128 else byte
        total = (total + signed) & 0xFFFFFFFF
    magic = bytes.fromhex("d9d505f920a163d7")
    return (1).to_bytes(4, "big") + raw + len(raw).to_bytes(4, "big") + total.to_bytes(4, "big") + magic


def _rows(path: Path, table: str) -> list[tuple[object, ...]]:
    if table not in AUTH_TABLES and table != "marker":
        raise AssertionError(table)
    quoted = '"' + table + '"'
    conn = sqlite3.connect(path)
    try:
        return list(conn.execute(f"SELECT * FROM {quoted} ORDER BY 1"))
    finally:
        conn.close()


def _other_users_can_read(path: Path) -> bool:
    """Independent of the library helper: mode bits, or a fresh ``icacls`` listing on Windows."""
    if sys.platform != "win32":
        return bool(path.stat().st_mode & 0o077)
    completed = subprocess.run(["icacls", str(path)], capture_output=True, check=False)
    if completed.returncode != 0:
        return True
    raw = completed.stdout
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:64]:
        text = raw.decode("utf-16", errors="replace")
    else:
        text = raw.decode("utf-8", errors="replace")
    prefix = str(path).lower()
    broad = ("everyone", "authenticated users", "\\users", "guests", "s-1-1-0", "s-1-5-11", "s-1-5-32-545", "s-1-5-32-546")
    saw = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("successfully processed"):
            continue
        if line.lower().startswith(prefix):
            line = line[len(prefix) :].strip()
        if ":(" not in line:
            continue
        principal, perms = line.rsplit(":(", 1)
        saw = True
        if "(i)" in (":(" + perms).lower():
            return True
        folded = principal.strip().lower()
        if any(name in folded for name in broad):
            return True
    return not saw


class PlatformBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "platform"
        self.archive_dir = self.base / "archive"
        self.secrets = self.base / "secrets"
        self.work = self.base / "work"
        self.archive_dir.mkdir()
        self.secrets.mkdir()
        self.work.mkdir()
        self.archive = self.archive_dir / "platform.aionbak"
        self.passphrase = self.secrets / "k1.txt"
        _secret(self.passphrase, _PASSPHRASE + "\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _plant(self) -> None:
        _auth_db(self.root / "auth" / "auth.db")
        _write(self.root / "gate" / "gate.json", '{"gate":"synthetic"}\n')
        _write(self.root / "tls" / "ca.key", _CA + "\n")
        _write(self.root / "ssh" / "id_ed25519", _SSH + "\n")
        _write(self.root / "ssh" / "known_hosts", "192.0.2.10 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFake\n")
        _write(
            self.root / "config" / "device-inventory.json",
            '[{"id":"dev-1","host":"192.0.2.10","name":"SITE-1","auth_method":"publickey","ssh_key":"id_ed25519"}]\n',
        )
        _write(
            self.root / "config" / "settings.yaml",
            "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\n",
        )
        _write(self.root / "config" / "model.token", _TOKEN + "\n")
        _write(self.root / "config" / "holds" / "risk-holds.yaml", "holds:\n  - id: h1\n")
        _write(self.root / "config" / "baseline-rules.yaml", "rules:\n  - id: r1\n")
        _write(self.root / "reports" / "2026-01-01" / "analysis.json", '{"ok":true}\n')
        _write(self.root / "backups" / "dev-1.cfg", "hostname SITE-1\n")
        _write(self.root / "data" / "day.json", '{"devices":1}\n')
        marker = self.root / "data" / "extra.sqlite"
        conn = sqlite3.connect(marker)
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO marker (label) VALUES ('synthetic-marker')")
        conn.commit()
        conn.close()
        _write(self.root / "logs" / "secret.log", _LOG + "\n")
        outside = self.base / "outside-link-target.txt"
        _write(outside, _LINK + "\n")
        link = self.root / "data" / "escaped"
        try:
            os.symlink(outside, link)
        except OSError:
            link.write_bytes(b"not-a-link\n")

    def _backup(self, **kwargs: object) -> dict[str, object]:
        self._plant()
        return run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            work_parent=self.work,
            **kwargs,  # type: ignore[arg-type]
        )

    def _assert_private(self, path: Path) -> None:
        # Windows CI must execute this assertion. POSIX checks the mode bits.
        if sys.platform == "win32":
            self.assertFalse(_other_users_can_read(path), path)
        else:
            self.assertEqual(path.stat().st_mode & 0o077, 0, oct(path.stat().st_mode))

    def _restored_text(self, dest: Path) -> str:
        parts: list[str] = []
        for path in dest.rglob("*"):
            if path.is_file() and not path.is_symlink():
                parts.append(path.read_text(encoding="utf-8", errors="replace"))
        return "\n".join(parts)

    def test_round_trip_bytes_hashes_and_auth_tables(self) -> None:
        manifest = self._backup()
        entries = manifest["entries"]
        self.assertIsInstance(entries, list)
        paths = [entry["path"] for entry in entries]  # type: ignore[index]
        for required in (
            "auth/auth.db",
            "gate/gate.json",
            "tls/ca.key",
            "ssh/id_ed25519",
            "ssh/known_hosts",
            "config/device-inventory.json",
            "config/settings.yaml",
            "config/model.token",
            "config/holds/risk-holds.yaml",
            "config/baseline-rules.yaml",
            "reports/2026-01-01/analysis.json",
            "backups/dev-1.cfg",
            "data/day.json",
            "data/extra.sqlite",
        ):
            self.assertIn(required, paths)
        self.assertNotIn("logs/secret.log", paths)
        excluded = {item["path"] for item in manifest["excluded"]}  # type: ignore[index]
        self.assertIn("logs", excluded)
        missing = {item["path"] for item in manifest["missing"]}  # type: ignore[index]
        self.assertIn("config/license.json", missing)
        self.assertTrue(self.work.is_dir())
        self.assertEqual(list(self.work.glob("aionbak-*")), [])
        self._assert_private(self.archive)

        seen: dict[str, Path] = {}

        def _observe(path: Path) -> None:
            seen["work"] = path
            self._assert_private(path)
            token = path / "config" / "model.token"
            self.assertEqual(token.read_text(encoding="utf-8"), _TOKEN + "\n")
            self._assert_private(token)
            self.assertFalse(acl_allows_other_users(path))

        verified = verify_archive(
            self.archive,
            passphrase_file=self.passphrase,
            work_parent=self.work,
            observer=_observe,
        )
        self.assertIn("work", seen)
        self.assertFalse(seen["work"].exists())
        self.assertEqual(list(self.work.glob("aionbak-*")), [])
        by_path = {entry["path"]: entry for entry in verified["entries"]}  # type: ignore[index]
        for entry in entries:  # type: ignore[union-attr]
            self.assertEqual(by_path[entry["path"]]["sha256"], entry["sha256"])

        dest = self.base / "restored"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        self._assert_private(dest)
        self.assertEqual((dest / "config" / "model.token").read_bytes(), (_TOKEN + "\n").encode())
        self.assertEqual((dest / "tls" / "ca.key").read_text(encoding="utf-8"), _CA + "\n")
        self.assertEqual((dest / "ssh" / "id_ed25519").read_text(encoding="utf-8"), _SSH + "\n")
        self.assertEqual((dest / "gate" / "gate.json").read_bytes(), (self.root / "gate" / "gate.json").read_bytes())
        self.assertEqual(
            (dest / "config" / "settings.yaml").read_bytes(),
            (self.root / "config" / "settings.yaml").read_bytes(),
        )
        json.loads((dest / "config" / "device-inventory.json").read_text(encoding="utf-8"))
        for table in AUTH_TABLES:
            self.assertEqual(_rows(dest / "auth" / "auth.db", table), _rows(self.root / "auth" / "auth.db", table))
        auth = sqlite3.connect(dest / "auth" / "auth.db")
        try:
            self.assertEqual(auth.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            auth.close()
        self.assertEqual(_rows(dest / "data" / "extra.sqlite", "marker"), [(1, "synthetic-marker")])
        marker = sqlite3.connect(dest / "data" / "extra.sqlite")
        try:
            self.assertEqual([row[0] for row in marker.execute("SELECT label FROM marker")], ["synthetic-marker"])
            self.assertEqual(marker.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            marker.close()
        blob = self._restored_text(dest)
        self.assertNotIn(_LOG, blob)
        self.assertNotIn(_LINK, blob)
        for entry in verified["entries"]:  # type: ignore[index]
            file_path = dest / str(entry["path"])
            digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
            self.assertEqual(digest, entry["sha256"])
            self._assert_private(file_path)

    def test_wrong_passphrase_ciphertext_and_metadata_are_rejected(self) -> None:
        self._backup()
        wrong = self.secrets / "wrong.txt"
        _secret(wrong, _WRONG + "\n")
        with self.assertRaises(BackupError) as wrong_pass:
            verify_archive(self.archive, passphrase_file=wrong, work_parent=self.work)
        self.assertIn("authentication failed", str(wrong_pass.exception))
        self.assertNotIn(_PASSPHRASE, str(wrong_pass.exception))
        self.assertNotIn(_WRONG, str(wrong_pass.exception))
        self.assertEqual(list(self.work.glob("aionbak-*")), [])

        original = bytearray(self.archive.read_bytes())
        flipped = bytearray(original)
        flipped[-20] ^= 0x01
        self.archive.write_bytes(flipped)
        with self.assertRaises(BackupError) as flipped_err:
            verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)
        self.assertIn("authentication failed", str(flipped_err.exception))

        self.archive.write_bytes(original)
        start = len(MAGIC) + 4
        (header_len,) = struct.unpack(">I", original[len(MAGIC) : start])
        header = bytes(original[start : start + header_len])
        self.assertIn(b'"key_id":"k1"', header)
        self.assertIn(b'"v":2', header)
        self.assertIn(b'"n":131072', header)
        tampered_id = bytearray(original)
        tampered_id[start : start + header_len] = header.replace(b'"key_id":"k1"', b'"key_id":"k9"', 1)
        self.archive.write_bytes(tampered_id)
        with self.assertRaises(BackupError) as id_err:
            verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)
        self.assertIn("authentication failed", str(id_err.exception))
        self.assertEqual(list(self.work.glob("aionbak-*")), [])

        tampered_version = bytearray(original)
        tampered_version[start : start + header_len] = header.replace(b'"v":2', b'"v":9', 1)
        self.archive.write_bytes(tampered_version)
        with self.assertRaises(BackupError):
            verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)

    def test_wal_snapshot_keeps_uncheckpointed_row(self) -> None:
        self._plant()
        db = self.root / "auth" / "auth.db"
        conn = sqlite3.connect(db)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("INSERT INTO accounts (username, display_name) VALUES ('wal-only', 'Hidden')")
            conn.commit()
            raw_main = db.read_bytes()
            naive = self.base / "naive.db"
            naive.write_bytes(raw_main)
            naive_conn = sqlite3.connect(naive)
            try:
                naive_names = [row[0] for row in naive_conn.execute("SELECT username FROM accounts")]
            finally:
                naive_conn.close()
            self.assertNotIn("wal-only", naive_names)
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        finally:
            conn.close()
        dest = self.base / "restored"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        names = [row[0] for row in _rows(dest / "auth" / "auth.db", "accounts")]
        self.assertIn("wal-only", names)
        restored = sqlite3.connect(dest / "auth" / "auth.db")
        try:
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            counts = {
                table: restored.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in AUTH_TABLES
            }
        finally:
            restored.close()
        self.assertEqual(counts["accounts"], 3)
        self.assertEqual(counts["sessions"], 1)
        self.assertEqual(counts["attempts"], 1)
        self.assertEqual(counts["locks"], 1)
        self.assertEqual(counts["audit"], 1)

    def test_concurrent_writers_leave_a_consistent_auth_db(self) -> None:
        self._plant()
        db = self.root / "auth" / "auth.db"
        ready = threading.Event()
        stop = threading.Event()
        errors: list[BaseException] = []

        def _writer() -> None:
            local = sqlite3.connect(db, timeout=10, isolation_level=None)
            try:
                local.execute("PRAGMA busy_timeout=10000")
                local.execute("INSERT INTO accounts (username, display_name) VALUES ('u1000', 'W')")
                ready.set()
                index = 1001
                while not stop.is_set():
                    local.execute(
                        "INSERT INTO accounts (username, display_name) VALUES (?, 'W')",
                        (f"u{index:04d}",),
                    )
                    index += 1
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)
            finally:
                local.close()

        thread = threading.Thread(target=_writer)
        thread.start()
        self.assertTrue(ready.wait(5))
        try:
            manifest = run_backup(
                self.root,
                self.archive,
                passphrase_file=self.passphrase,
                key_id="k1",
                work_parent=self.work,
            )
        finally:
            stop.set()
            thread.join(10)
        self.assertEqual(errors, [])
        dest = self.base / "restored"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        restored = sqlite3.connect(dest / "auth" / "auth.db")
        try:
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            names = [row[0] for row in restored.execute("SELECT username FROM accounts ORDER BY username")]
            counts = {
                table: int(restored.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                for table in AUTH_TABLES
            }
        finally:
            restored.close()
        auth_entry = next(entry for entry in manifest["entries"] if entry["path"] == "auth/auth.db")  # type: ignore[index]
        self.assertEqual(auth_entry["sqlite"]["tables"], counts)
        self.assertIn("user0", names)
        self.assertIn("u1000", names)
        streamed = sorted(int(name[1:]) for name in names if re.fullmatch(r"u\d+", name))
        self.assertEqual(streamed, list(range(streamed[0], streamed[-1] + 1)))
        self.assertEqual(streamed[0], 1000)

    def test_sqlite_failure_leaves_no_partial_archive(self) -> None:
        self._plant()
        db = self.root / "auth" / "auth.db"
        for suffix in ("", "-wal", "-shm"):
            Path(str(db) + suffix).unlink(missing_ok=True)
        db.write_bytes(b"this is not a database")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertFalse(self.archive.exists())
        self.assertFalse(list(self.archive_dir.glob("*.partial")))
        self.assertEqual(list(self.work.glob("aionbak-*")), [])
        self.assertFalse(list(self.root.rglob("snap-*")))

    def test_missing_tier1_fails_closed(self) -> None:
        self._plant()
        (self.root / "gate" / "gate.json").unlink()
        with self.assertRaises(BackupError) as caught:
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertIn("gate.json", str(caught.exception))
        self.assertNotIn(_TOKEN, str(caught.exception))
        self.assertFalse(self.archive.exists())

    def test_key_rotation_keeps_old_archives(self) -> None:
        self._backup()
        old_archive = self.archive_dir / "old.aionbak"
        self.archive.replace(old_archive)
        new_secret = self.secrets / "k2.txt"
        _secret(new_secret, _ROTATED + "\n")
        keyring = self.secrets / "keyring.json"
        rotate_key(keyring, key_id="k1", passphrase_file=self.passphrase)
        rotate_key(keyring, key_id="k2", passphrase_file=new_secret)
        self._assert_private(keyring)
        ring = json.loads(keyring.read_text(encoding="utf-8"))
        self.assertEqual(ring["current"], "k2")
        self.assertNotIn(_PASSPHRASE, keyring.read_text(encoding="utf-8"))
        self.assertNotIn(_ROTATED, keyring.read_text(encoding="utf-8"))
        new_archive = self.archive_dir / "new.aionbak"
        run_backup(self.root, new_archive, keyring=keyring, work_parent=self.work)
        old_manifest = verify_archive(old_archive, keyring=keyring, work_parent=self.work)
        new_manifest = verify_archive(new_archive, keyring=keyring, work_parent=self.work)
        self.assertTrue(old_manifest["entries"])
        self.assertTrue(new_manifest["entries"])
        with self.assertRaises(BackupError):
            verify_archive(old_archive, passphrase_file=new_secret, work_parent=self.work)
        with self.assertRaises(BackupError):
            verify_archive(new_archive, passphrase_file=self.passphrase, work_parent=self.work)
        old_dest = self.base / "old-restored"
        new_dest = self.base / "new-restored"
        restore_archive(old_archive, old_dest, keyring=keyring)
        restore_archive(new_archive, new_dest, passphrase_file=new_secret)
        self.assertEqual((old_dest / "config" / "model.token").read_text(encoding="utf-8"), _TOKEN + "\n")
        self.assertEqual((new_dest / "tls" / "ca.key").read_text(encoding="utf-8"), _CA + "\n")
        self.assertEqual(list(self.work.glob("aionbak-*")), [])

    def test_path_traversal_and_symlink_are_rejected(self) -> None:
        outside = self.base / "escaped.txt"
        cases = ("../escaped.txt", "foo/../../escaped.txt", "/tmp/aion-lan277-should-not-exist", "C:/aion-lan277-should-not-exist", "ssh\\known_hosts")
        for rel in cases:
            with self.subTest(rel=rel):
                payload, _manifest = build_payload([({"path": rel, "tier": 1, "logical": "x"}, b"pwned")])
                blob = seal_plaintext(payload, passphrase=_PASSPHRASE, key_id="k1")
                target = self.archive_dir / "bad.aionbak"
                target.write_bytes(blob)
                with self.assertRaises(BackupError):
                    verify_archive(target, passphrase_file=self.passphrase, work_parent=self.work)
                self.assertFalse(outside.exists())
                self.assertFalse((self.work / "escaped.txt").exists())
                self.assertEqual(list(self.work.glob("aionbak-*")), [])
                self.assertFalse(Path("/tmp/aion-lan277-should-not-exist").exists())

        sandbox = self.base / "sandbox"
        sandbox.mkdir()
        linked = self.base / "linked-outside"
        linked.mkdir()
        os.symlink(linked, sandbox / "ssh", target_is_directory=True)
        payload, _manifest = build_payload([({"path": "ssh/known_hosts", "tier": 1, "logical": "known_hosts"}, b"pwned")])
        with self.assertRaises(BackupError):
            unpack_payload(payload, sandbox)
        self.assertFalse((linked / "known_hosts").exists())

        self._plant()
        ca = self.root / "tls" / "ca.key"
        ca.unlink()
        os.symlink(self.base / "outside-link-target.txt", ca)
        with self.assertRaises(BackupError) as caught:
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertIn("symlink", str(caught.exception))
        self.assertFalse(self.archive.exists())

    def test_failure_and_success_leave_no_plaintext(self) -> None:
        self._backup()

        def _boom(path: Path) -> None:
            self.assertTrue(any(path.iterdir()))
            self._assert_private(path)
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work, observer=_boom)
        self.assertEqual(list(self.work.glob("aionbak-*")), [])

        def _exit(path: Path) -> None:
            self.assertTrue(path.is_dir())
            raise SystemExit(3)

        with self.assertRaises(SystemExit):
            verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work, observer=_exit)
        self.assertEqual(list(self.work.glob("aionbak-*")), [])
        verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)
        self.assertEqual(list(self.work.glob("aionbak-*")), [])

    def test_secret_separation_and_permissions(self) -> None:
        self._plant()
        beside = self.archive_dir / "k1.txt"
        _secret(beside, _PASSPHRASE + "\n")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=beside, key_id="k1", work_parent=self.work)
        self.assertFalse(self.archive.exists())
        inside = self.root / "k1.txt"
        _secret(inside, _PASSPHRASE + "\n")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=inside, key_id="k1", work_parent=self.work)
        nested = self.root / "nested.aionbak"
        with self.assertRaises(BackupError):
            run_backup(self.root, nested, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        short = self.secrets / "short.txt"
        _secret(short, "short\n")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=short, key_id="k1", work_parent=self.work)

    def test_unreadable_tier1_fails(self) -> None:
        self._plant()
        token = self.root / "config" / "model.token"
        if sys.platform == "win32":
            denied = subprocess.run(
                ["icacls", str(token), "/deny", f"{os.environ.get('USERNAME', '')}:(R)"],
                check=False,
                capture_output=True,
            )
            if denied.returncode != 0:
                raise AssertionError("icacls deny failed")
        else:
            os.chmod(token, 0)
        try:
            with self.assertRaises(BackupError):
                run_backup(
                    self.root,
                    self.archive,
                    passphrase_file=self.passphrase,
                    key_id="k1",
                    work_parent=self.work,
                )
        finally:
            if sys.platform == "win32":
                subprocess.run(
                    ["icacls", str(token), "/remove:d", os.environ.get("USERNAME", "")],
                    check=False,
                    capture_output=True,
                )
            else:
                os.chmod(token, stat.S_IRUSR | stat.S_IWUSR)
        self.assertFalse(self.archive.exists())

    def test_unreadable_tier2_directory_fails_and_writes_no_archive(self) -> None:
        self._plant()
        for rel in ("reports", "config/holds", "backups", "data"):
            with self.subTest(rel=rel):
                private = self.root.joinpath(*rel.split("/")) / "private"
                private.mkdir()
                (private / "secret.txt").write_bytes(b"UNIQUE-UNREADABLE-DIR-SECRET\n")
                if sys.platform == "win32":
                    user = os.environ.get("USERNAME", "")
                    denied = subprocess.run(
                        ["icacls", str(private), "/deny", f"{user}:(R)"],
                        check=False,
                        capture_output=True,
                    )
                    if denied.returncode != 0:
                        raise AssertionError("icacls deny failed")
                else:
                    os.chmod(private, 0)
                try:
                    with self.assertRaises(BackupError) as caught:
                        run_backup(
                            self.root,
                            self.archive,
                            passphrase_file=self.passphrase,
                            key_id="k1",
                            work_parent=self.work,
                        )
                    message = str(caught.exception).replace("\\", "/")
                    self.assertIn(f"{rel}/private", message)
                finally:
                    if sys.platform == "win32":
                        subprocess.run(
                            ["icacls", str(private), "/remove:d", os.environ.get("USERNAME", "")],
                            check=False,
                            capture_output=True,
                        )
                    else:
                        os.chmod(private, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
                    shutil.rmtree(private)
                self.assertFalse(self.archive.exists())

    def test_tier1_token_symlink_fails_without_following(self) -> None:
        self._plant()
        secret = self.base / "outside-token.txt"
        secret.write_bytes(b"UNIQUE-TOKEN-SYMLINK-TARGET-NOT-IN-ARCHIVE\n")
        link = self.root / "config" / "extra.token"
        os.symlink(secret, link)
        with self.assertRaises(BackupError) as caught:
            run_backup(
                self.root,
                self.archive,
                passphrase_file=self.passphrase,
                key_id="k1",
                work_parent=self.work,
            )
        self.assertIn("symlink", str(caught.exception))
        self.assertIn("config/extra.token", str(caught.exception))
        self.assertNotIn("UNIQUE-TOKEN-SYMLINK-TARGET-NOT-IN-ARCHIVE", str(caught.exception))
        self.assertEqual(secret.read_bytes(), b"UNIQUE-TOKEN-SYMLINK-TARGET-NOT-IN-ARCHIVE\n")
        self.assertFalse(self.archive.exists())
        self.assertTrue(link.is_symlink())

    def test_cli_round_trip_and_rejects_a_missing_root(self) -> None:
        self._plant()
        script = _ROOT / "scripts" / "backup_platform_state.py"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(_SRC)

        def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                cwd=self.base,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )

        missing = _run(["backup", "--output", str(self.archive), "--key-id", "k1", "--passphrase-file", str(self.passphrase)])
        self.assertNotEqual(missing.returncode, 0)
        backed = _run(
            [
                "backup",
                "--root",
                str(self.root),
                "--output",
                str(self.archive),
                "--key-id",
                "k1",
                "--passphrase-file",
                str(self.passphrase),
            ]
        )
        self.assertEqual(backed.returncode, 0, backed.stderr)
        combined = backed.stdout + backed.stderr
        for secret in (_TOKEN, _CA, _SSH, _PASSPHRASE, _LOG, _LINK):
            self.assertNotIn(secret, combined)
        self.assertIn("auth/auth.db", backed.stdout)
        verified = _run(["verify", "--archive", str(self.archive), "--passphrase-file", str(self.passphrase)])
        self.assertEqual(verified.returncode, 0, verified.stderr)
        for secret in (_TOKEN, _CA, _SSH, _PASSPHRASE):
            self.assertNotIn(secret, verified.stdout + verified.stderr)
        dest = self.base / "cli-restored"
        restored = _run(
            ["restore", "--archive", str(self.archive), "--dest", str(dest), "--passphrase-file", str(self.passphrase)]
        )
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual((dest / "config" / "model.token").read_text(encoding="utf-8"), _TOKEN + "\n")
        self.assertEqual(_rows(dest / "auth" / "auth.db", "accounts"), _rows(self.root / "auth" / "auth.db", "accounts"))
        self.assertEqual(list(self.base.glob("aionbak-*")), [])

    def test_sources_have_no_production_default_or_hand_rolled_cipher(self) -> None:
        library = (_ROOT / "src" / "aion" / "backup" / "platform_state.py").read_text(encoding="utf-8")
        cli = (_ROOT / "scripts" / "backup_platform_state.py").read_text(encoding="utf-8")
        wrapper = (_ROOT / "scripts" / "run_platform_backup.ps1").read_text(encoding="utf-8")
        for text in (library, cli, wrapper):
            self.assertNotIn("ProgramData", text)
            self.assertNotIn("C:\\ai-om-platform", text)
            self.assertNotIn("C:/ai-om-platform", text)
        self.assertIn("AESGCM", library)
        self.assertIn("hashlib.scrypt", library)
        self.assertIn(".backup(", library)
        self.assertNotIn("MODE_CBC", library)
        self.assertNotIn("PKCS7", library)
        wrapper.encode("ascii")
        self.assertNotIn("Register-ScheduledTask", wrapper)
        self.assertNotIn("schtasks", wrapper)
        self.assertNotIn(_PASSPHRASE, wrapper)
        self.assertIn("DPAPI is not used", wrapper)
        runbook = (_ROOT / "docs" / "ops-platform-backup.md").read_text(encoding="utf-8")
        for phrase in (
            "另一台机器",
            "另一个 Windows 用户",
            "不得与归档放在同一目录",
            "无法解密",
            "不启用 DPAPI",
            "不注册计划任务",
            "没有读取、备份或恢复生产机上的平台目录",
            "Copy A",
            "Copy B",
            "PowerShell 5.1",
        ):
            self.assertIn(phrase, runbook)
        self.assertNotIn("del 会擦除", runbook)
        self.assertNotIn("del 已物理擦除", runbook)

    def test_key_id_and_relative_path_boundaries(self) -> None:
        validate_key_id("k1")
        validate_key_id("A")
        validate_key_id("a" * 64)
        validate_key_id("k.1_2-3")
        for bad in (".", "..", "-k1", ".hidden", "._", "", "a" * 65, "k1/k2", "key id"):
            with self.subTest(bad=bad):
                with self.assertRaises(BackupError):
                    validate_key_id(bad)
        self._plant()
        for raw in ("C:secret", "C:/secret", "config/a.token:stream", "../x", "~/.ssh/known_hosts", "/etc/passwd"):
            with self.subTest(raw=raw):
                for kind in ("token_file", "ssh_key", "known_hosts"):
                    with self.assertRaises(BackupError) as caught:
                        root_relative(self.root, raw, kind=kind)
                    self.assertIn(kind, str(caught.exception))
                    self.assertNotIn("synthetic", str(caught.exception))

    def test_two_ssh_keys_round_trip_and_skip_password_devices(self) -> None:
        self._plant()
        _write(self.root / "ssh" / "readonly_rsa", "synthetic-readonly-rsa\n")
        _write(self.root / "ssh" / "readonly_ecdsa", "synthetic-readonly-ecdsa\n")
        outside = self.base / "password-key"
        outside.write_bytes(b"UNIQUE-PASSWORD-DEVICE-KEY-NOT-IN-ARCHIVE\n")
        _write(
            self.root / "config" / "device-inventory.json",
            json.dumps(
                [
                    {"id": "a", "auth_method": "publickey", "ssh_key": "readonly_rsa"},
                    {"id": "b", "auth_method": "publickey", "ssh_key": "readonly_ecdsa"},
                    {"id": "c", "auth_method": "password", "ssh_key": "not-required"},
                    {"id": "d", "auth_method": "password", "ssh_key": "../password-key"},
                ]
            )
            + "\n",
        )
        manifest = run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            work_parent=self.work,
        )
        paths = [entry["path"] for entry in manifest["entries"]]  # type: ignore[index]
        self.assertIn("ssh/readonly_rsa", paths)
        self.assertIn("ssh/readonly_ecdsa", paths)
        self.assertIn("ssh/known_hosts", paths)
        self.assertNotIn("ssh/id_ed25519", paths)
        self.assertNotIn("ssh/not-required", paths)
        self.assertNotIn("password-key", " ".join(paths))
        blob = self.archive.read_bytes()
        self.assertNotIn(b"UNIQUE-PASSWORD-DEVICE-KEY-NOT-IN-ARCHIVE", blob)
        verified = verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)
        self.assertEqual(
            [entry["path"] for entry in verified["entries"]],  # type: ignore[index]
            paths,
        )
        dest = self.base / "restored-ssh"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        self.assertEqual((dest / "ssh" / "readonly_rsa").read_bytes(), b"synthetic-readonly-rsa\n")
        self.assertEqual((dest / "ssh" / "readonly_ecdsa").read_bytes(), b"synthetic-readonly-ecdsa\n")
        self.assertFalse((dest / "ssh" / "not-required").exists())
        self.assertFalse((dest / "ssh" / "id_ed25519").exists())

    def test_missing_or_linked_ssh_key_and_known_hosts_write_no_archive(self) -> None:
        self._plant()
        _write(
            self.root / "config" / "device-inventory.json",
            '[{"id":"a","auth_method":"publickey","ssh_key":"readonly_rsa"}]\n',
        )
        with self.assertRaises(BackupError) as missing:
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertIn("readonly_rsa", str(missing.exception))
        self.assertFalse(self.archive.exists())

        _write(self.root / "ssh" / "readonly_rsa", "synthetic-readonly-rsa\n")
        target = self.base / "linked-key"
        target.write_bytes(b"UNIQUE-SSH-LINK-TARGET-NOT-IN-ARCHIVE\n")
        key = self.root / "ssh" / "readonly_rsa"
        key.unlink()
        os.symlink(target, key)
        with self.assertRaises(BackupError) as linked:
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertIn("symlink", str(linked.exception))
        self.assertNotIn("UNIQUE-SSH-LINK-TARGET-NOT-IN-ARCHIVE", str(linked.exception))
        self.assertFalse(self.archive.exists())
        self.assertTrue(key.is_symlink())

        key.unlink()
        _write(key, "synthetic-readonly-rsa\n")
        _write(
            self.root / "config" / "settings.yaml",
            "ssh:\n  known_hosts: ~/.ssh/known_hosts\nassist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\n",
        )
        with self.assertRaises(BackupError) as hosts:
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertIn("known_hosts", str(hosts.exception))
        self.assertFalse(self.archive.exists())

    def test_ssh_key_binds_single_and_multiple(self) -> None:
        self._plant()
        rsa = self.base / "outside-rsa"
        ecdsa = self.base / "outside-ecdsa"
        _write(rsa, "bound-rsa\n")
        _write(ecdsa, "bound-ecdsa\n")
        single = parse_binds([f"ssh-key={rsa}"])
        self.assertEqual(set(single), {"ssh-key"})
        _write(
            self.root / "config" / "device-inventory.json",
            '[{"id":"a","auth_method":"publickey","ssh_key":"readonly_rsa"}]\n',
        )
        manifest = run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            binds=single,
            work_parent=self.work,
        )
        paths = [entry["path"] for entry in manifest["entries"]]  # type: ignore[index]
        self.assertIn("ssh/readonly_rsa", paths)
        dest = self.base / "bound-one"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        self.assertEqual((dest / "ssh" / "readonly_rsa").read_bytes(), b"bound-rsa\n")

        self.archive.unlink()
        _write(
            self.root / "config" / "device-inventory.json",
            '[{"id":"a","auth_method":"publickey","ssh_key":"readonly_rsa"},{"id":"b","auth_method":"publickey","ssh_key":"readonly_ecdsa"}]\n',
        )
        multi = parse_binds(
            [f"ssh-key:ssh/readonly_rsa={rsa}", f"ssh-key:ssh/readonly_ecdsa={ecdsa}"]
        )
        manifest = run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            binds=multi,
            work_parent=self.work,
        )
        dest2 = self.base / "bound-two"
        restore_archive(self.archive, dest2, passphrase_file=self.passphrase)
        self.assertEqual((dest2 / "ssh" / "readonly_rsa").read_bytes(), b"bound-rsa\n")
        self.assertEqual((dest2 / "ssh" / "readonly_ecdsa").read_bytes(), b"bound-ecdsa\n")

    def test_independent_data_root_round_trip_and_fail_closed(self) -> None:
        self._plant()
        data_root = self.base / "ext-data"
        _write(data_root / "data" / "day.json", '{"devices":9}\n')
        _write(data_root / "reports" / "2026-01-01" / "analysis.json", '{"from":"data-root"}\n')
        _write(data_root / "backups" / "dev-1.cfg", "hostname FROM-DATA-ROOT\n")
        _write(data_root / "config" / "holds" / "decoy.yaml", "decoy: true\n")
        _write(self.root / "reports" / "decoy.txt", "DECOY-PLATFORM-REPORT-NOT-IN-ARCHIVE\n")
        _write(self.root / "data" / "decoy.txt", "DECOY-PLATFORM-DATA-NOT-IN-ARCHIVE\n")
        _write(
            self.root / "config" / "settings.yaml",
            "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\npaths:\n  data_root: ../ext-data\n",
        )
        manifest = run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            work_parent=self.work,
        )
        paths = [entry["path"] for entry in manifest["entries"]]  # type: ignore[index]
        self.assertIn("data/day.json", paths)
        self.assertIn("reports/2026-01-01/analysis.json", paths)
        self.assertIn("backups/dev-1.cfg", paths)
        self.assertIn("config/holds/risk-holds.yaml", paths)
        self.assertNotIn("reports/decoy.txt", paths)
        self.assertNotIn("data/decoy.txt", paths)
        self.assertNotIn("config/holds/decoy.yaml", paths)
        encoded = json.dumps(manifest)
        self.assertNotIn(str(data_root), encoded)
        self.assertNotIn("ext-data", encoded)
        notes = {item["path"]: item["reason"] for item in manifest["notes"]}  # type: ignore[index]
        self.assertEqual(notes.get("data-root"), "separate")
        dest = self.base / "restored-data"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        self.assertEqual((dest / "data" / "day.json").read_bytes(), b'{"devices":9}\n')
        self.assertEqual((dest / "reports" / "2026-01-01" / "analysis.json").read_bytes(), b'{"from":"data-root"}\n')
        self.assertEqual((dest / "backups" / "dev-1.cfg").read_bytes(), b"hostname FROM-DATA-ROOT\n")
        self.assertEqual((dest / "config" / "holds" / "risk-holds.yaml").read_bytes(), b"holds:\n  - id: h1\n")
        self.assertNotIn(b"DECOY-PLATFORM-REPORT-NOT-IN-ARCHIVE", self.archive.read_bytes())

        self.archive.unlink()
        for raw, label in (
            ("../missing-data-root", "does not exist"),
            ("../not-a-data-root", "not a directory"),
        ):
            with self.subTest(raw=raw):
                if raw.endswith("not-a-data-root"):
                    _write(self.base / "not-a-data-root", "nope\n")
                _write(
                    self.root / "config" / "settings.yaml",
                    "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\n"
                    f"paths:\n  data_root: {raw}\n",
                )
                with self.assertRaises(BackupError) as caught:
                    run_backup(
                        self.root,
                        self.archive,
                        passphrase_file=self.passphrase,
                        key_id="k1",
                        work_parent=self.work,
                    )
                self.assertIn("data root", str(caught.exception))
                self.assertIn(label, str(caught.exception))
                self.assertNotIn("missing", str(caught.exception).lower())
                self.assertFalse(self.archive.exists())

        link = self.base / "linked-data-root"
        os.symlink(data_root, link)
        _write(
            self.root / "config" / "settings.yaml",
            "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\npaths:\n  data_root: ../linked-data-root\n",
        )
        with self.assertRaises(BackupError) as linked:
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertIn("data root", str(linked.exception))
        self.assertNotIn(b'{"from":"data-root"}', self.archive.read_bytes() if self.archive.exists() else b"")
        self.assertFalse(self.archive.exists())

        if sys.platform == "win32":
            user = os.environ.get("USERNAME", "")
            denied = subprocess.run(
                ["icacls", str(data_root), "/deny", f"{user}:(R)"],
                check=False,
                capture_output=True,
            )
            if denied.returncode != 0:
                raise AssertionError("icacls deny failed")
        else:
            os.chmod(data_root, 0)
        try:
            _write(
                self.root / "config" / "settings.yaml",
                "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\npaths:\n  data_root: ../ext-data\n",
            )
            with self.assertRaises(BackupError) as unreadable:
                run_backup(
                    self.root,
                    self.archive,
                    passphrase_file=self.passphrase,
                    key_id="k1",
                    work_parent=self.work,
                )
            self.assertIn("unreadable", str(unreadable.exception))
            self.assertFalse(self.archive.exists())
        finally:
            if sys.platform == "win32":
                subprocess.run(
                    ["icacls", str(data_root), "/remove:d", os.environ.get("USERNAME", "")],
                    check=False,
                    capture_output=True,
                )
            else:
                os.chmod(data_root, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)

    def test_separation_covers_data_root_and_nested_directories(self) -> None:
        self._plant()
        data_root = self.base / "ext-data"
        (data_root / "data").mkdir(parents=True)
        _write(
            self.root / "config" / "settings.yaml",
            "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\npaths:\n  data_root: ../ext-data\n",
        )
        inside_secret = data_root / "k1.txt"
        _secret(inside_secret, _PASSPHRASE + "\n")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=inside_secret, key_id="k1", work_parent=self.work)
        self.assertFalse(self.archive.exists())
        with self.assertRaises(BackupError):
            run_backup(
                self.root,
                data_root / "platform.aionbak",
                passphrase_file=self.passphrase,
                key_id="k1",
                work_parent=self.work,
            )
        self.assertFalse((data_root / "platform.aionbak").exists())
        nested_secret = self.archive_dir / "nested" / "k1.txt"
        _secret(nested_secret, _PASSPHRASE + "\n")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=nested_secret, key_id="k1", work_parent=self.work)
        nested_archive = self.secrets / "nested" / "platform.aionbak"
        nested_archive.parent.mkdir()
        with self.assertRaises(BackupError):
            run_backup(self.root, nested_archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        self.assertFalse(nested_archive.exists())
        with self.assertRaises(BackupError):
            run_backup(
                self.root,
                self.root / "inside.aionbak",
                passphrase=_PASSPHRASE,
                key_id="k1",
                work_parent=self.work,
            )
        with self.assertRaises(BackupError):
            run_backup(
                self.root,
                data_root / "interactive.aionbak",
                passphrase=_PASSPHRASE,
                key_id="k1",
                work_parent=self.work,
            )

    def test_v1_opens_and_unknown_or_tampered_kdf_is_rejected(self) -> None:
        payload, _manifest = build_payload([({"path": "config/note.txt", "logical": "note", "tier": 1}, b"synthetic-v1")])
        legacy = seal_plaintext(payload, passphrase=_PASSPHRASE, key_id="k1", version=1)
        start = len(MAGIC) + 4
        (header_len,) = struct.unpack(">I", legacy[len(MAGIC) : start])
        header = legacy[start : start + header_len]
        self.assertIn(b'"v":1', header)
        self.assertIn(b'"n":32768', header)
        parsed, plain = open_sealed(legacy, _PASSPHRASE)
        self.assertEqual(parsed["v"], 1)
        self.assertEqual(parsed["n"], 2**15)
        self.assertEqual(parsed["r"], 8)
        self.assertEqual(parsed["p"], 1)
        self.assertIn(b"synthetic-v1", plain)

        self._backup()
        original = self.archive.read_bytes()
        start = len(MAGIC) + 4
        (header_len,) = struct.unpack(">I", original[len(MAGIC) : start])
        header = bytes(original[start : start + header_len])
        unknown = bytearray(original)
        unknown[start : start + header_len] = header.replace(b'"v":2', b'"v":9', 1)
        calls: list[int] = []
        real = hashlib.scrypt

        def _count(*args: object, **kwargs: object) -> bytes:
            calls.append(int(kwargs["n"]))  # type: ignore[arg-type]
            return real(*args, **kwargs)  # type: ignore[arg-type]

        with patch("aion.backup.platform_state.hashlib.scrypt", _count):
            with self.assertRaises(BackupError) as unknown_err:
                open_sealed(bytes(unknown), _PASSPHRASE)
        self.assertIn("unrecognized archive version", str(unknown_err.exception))
        self.assertEqual(calls, [])

        tampered_n = bytearray(original)
        tampered_n[start : start + header_len] = header.replace(b'"n":131072', b'"n":131073', 1)
        calls.clear()
        with patch("aion.backup.platform_state.hashlib.scrypt", _count):
            with self.assertRaises(BackupError) as n_err:
                open_sealed(bytes(tampered_n), _PASSPHRASE)
        self.assertIn("authentication failed", str(n_err.exception))
        self.assertEqual(calls, [2**17])

        floor = 128 * (2**17) * 8
        self.assertGreater(SCRYPT_MAXMEM, floor)
        self.assertLess(MAX_PLAINTEXT, 2**31 - 1)
        salt = bytes(range(16))
        self.assertEqual(len(derive_key(_PASSPHRASE, salt)), 32)
        with self.assertRaises(ValueError):
            hashlib.scrypt(_PASSPHRASE.encode(), salt=salt, n=2**17, r=8, p=1, dklen=32, maxmem=floor)

    def test_keyring_rolls_back_when_replace_checks_fail(self) -> None:
        keyring = self.secrets / "keyring.json"
        rotate_key(keyring, key_id="k1", passphrase_file=self.passphrase)
        original = keyring.read_bytes()
        new_secret = self.secrets / "k2.txt"
        _secret(new_secret, _ROTATED + "\n")

        def _assert_old() -> None:
            self.assertEqual(keyring.read_bytes(), original)
            self.assertEqual(load_keyring(keyring)["current"], "k1")
            self.assertFalse(list(self.secrets.glob("*.rollback")))
            self.assertNotIn(_ROTATED, keyring.read_text(encoding="utf-8"))

        # Pre-replace checks also call these. Arm only once the new file is the keyring,
        # or the failure happens before os.replace and never exercises the rollback.
        real_replace = os.replace
        real_acl = acl_allows_other_users
        real_stat = os.stat
        real_fsync = platform_state._fsync_dir

        def _track(src: str | Path, dst: str | Path, flag: dict[str, bool]) -> None:
            real_replace(src, dst)
            if Path(dst) == keyring and Path(src).name.endswith(".partial"):
                flag["partial"] = True

        replaced = {"partial": False}

        def _replace_acl(src: str | Path, dst: str | Path) -> None:
            _track(src, dst, replaced)

        def _acl(path: Path) -> bool:
            if replaced["partial"] and Path(path) == keyring:
                return True
            return real_acl(path)

        with patch("os.replace", _replace_acl), patch("aion.backup.platform_state.acl_allows_other_users", _acl):
            with self.assertRaises(BackupError) as acl_err:
                rotate_key(keyring, key_id="k2", passphrase_file=new_secret)
        self.assertTrue(replaced["partial"])
        self.assertIn("could not set a private ACL", str(acl_err.exception))
        _assert_old()

        stat_flag = {"partial": False, "fired": False}

        def _replace_stat(src: str | Path, dst: str | Path) -> None:
            _track(src, dst, stat_flag)

        def _stat(path: str | Path, *args: object, **kwargs: object) -> os.stat_result:
            if stat_flag["partial"] and not stat_flag["fired"] and Path(path) == keyring:
                stat_flag["fired"] = True
                raise OSError("stat failed")
            return real_stat(path, *args, **kwargs)  # type: ignore[arg-type]

        with patch("os.replace", _replace_stat), patch("os.stat", _stat):
            with self.assertRaises(OSError):
                rotate_key(keyring, key_id="k2", passphrase_file=new_secret)
        self.assertTrue(stat_flag["partial"])
        self.assertTrue(stat_flag["fired"])
        _assert_old()

        fsync_flag = {"partial": False}

        def _replace_fsync(src: str | Path, dst: str | Path) -> None:
            _track(src, dst, fsync_flag)

        def _fsync(path: Path) -> None:
            if fsync_flag["partial"]:
                raise OSError("fsync dir failed")
            real_fsync(path)

        with patch("os.replace", _replace_fsync), patch("aion.backup.platform_state._fsync_dir", _fsync):
            with self.assertRaises(OSError):
                rotate_key(keyring, key_id="k2", passphrase_file=new_secret)
        self.assertTrue(fsync_flag["partial"])
        _assert_old()

    def test_dacl_allow_list_rejects_extra_and_inherited_aces(self) -> None:
        def _sid(authority: int, *subs: int) -> bytes:
            raw = bytes([1, len(subs)]) + authority.to_bytes(6, "big")
            for sub in subs:
                raw += struct.pack("<I", sub)
            return raw

        def _ace(ace_type: int, flags: int, sid: bytes) -> bytes:
            body = struct.pack("<I", 0x001F01FF) + sid
            return struct.pack("<BBH", ace_type, flags, 4 + len(body)) + body

        def _dacl(*aces: bytes) -> bytes:
            body = b"".join(aces)
            return struct.pack("<BBHHH", 2, 0, 8 + len(body), len(aces), 0) + body

        user = _sid(5, 21, 1, 2, 3, 1001)
        allowed = frozenset({"S-1-5-18", "S-1-5-32-544", "S-1-5-21-1-2-3-1001"})
        system = _sid(5, 18)
        admins = _sid(5, 32, 544)
        users = _sid(5, 32, 545)
        closed = _dacl(_ace(0, 0, system), _ace(0, 0, admins), _ace(0, 0, user))
        self.assertFalse(dacl_grants_other_users(closed, allowed))
        extra = _dacl(_ace(0, 0, system), _ace(0, 0, admins), _ace(0, 0, user), _ace(0, 0, users))
        self.assertTrue(dacl_grants_other_users(extra, allowed))
        inherited = _dacl(_ace(0, 0x10, system), _ace(0, 0, admins), _ace(0, 0, user))
        self.assertTrue(dacl_grants_other_users(inherited, allowed))

    @unittest.skipUnless(sys.platform == "win32", "Windows DACL")
    def test_windows_non_allowlist_user_ace_is_rejected(self) -> None:
        path = self.base / "acl-extra.txt"
        path.write_bytes(b"synthetic\n")
        restrict_private(path)
        self.assertFalse(acl_allows_other_users(path))
        granted = subprocess.run(
            ["icacls", str(path), "/grant", "*S-1-5-32-545:(R)"],
            capture_output=True,
            check=False,
        )
        self.assertEqual(granted.returncode, 0, granted.stderr)
        self.assertTrue(acl_allows_other_users(path))

    @unittest.skipUnless(sys.platform == "win32", "Windows DACL")
    def test_windows_inherited_ace_is_rejected(self) -> None:
        parent = self.base / "inherit-parent"
        parent.mkdir()
        path = parent / "child.txt"
        path.write_bytes(b"synthetic\n")
        self.assertTrue(acl_allows_other_users(path))

    def test_interactive_passphrase_and_output_guard(self) -> None:
        answers = iter([_PASSPHRASE, _PASSPHRASE])

        def _ask(_label: str) -> str:
            return next(answers)

        self.assertEqual(prompt_passphrase(confirm=True, prompt=_ask), _PASSPHRASE)
        mismatch = iter([_PASSPHRASE, _WRONG])
        with self.assertRaises(BackupError) as mismatched:
            prompt_passphrase(confirm=True, prompt=lambda _label: next(mismatch))
        self.assertIn("do not match", str(mismatched.exception))
        self.assertNotIn(_PASSPHRASE, str(mismatched.exception))
        with self.assertRaises(BackupError):
            prompt_passphrase(confirm=False, prompt=lambda _label: "short")

        def _warn(_label: str) -> str:
            raise getpass.GetPassWarning("echo")

        with self.assertRaises(BackupError) as warned:
            prompt_passphrase(confirm=False, prompt=_warn)
        self.assertIn("could not be disabled", str(warned.exception))
        self.assertNotIn(_PASSPHRASE, str(warned.exception))
        with patch.object(sys.stdin, "isatty", lambda: False), patch.object(sys.stderr, "isatty", lambda: False):
            with self.assertRaises(BackupError) as nontty:
                console_prompt("Passphrase: ")
            self.assertIn("not a terminal", str(nontty.exception))
        with patch.object(sys.stdin, "isatty", lambda: True), patch.object(sys.stderr, "isatty", lambda: True):
            with patch("aion.backup.platform_state.getpass.getpass", side_effect=getpass.GetPassWarning("no-echo")):
                with self.assertRaises(BackupError) as console_warn:
                    console_prompt("Passphrase: ")
                self.assertNotIn("no-echo", str(console_warn.exception))
        fresh = self.secrets / "fresh.txt"
        write_passphrase_file(fresh, _ROTATED)
        self._assert_private(fresh)
        self.assertEqual(fresh.read_bytes(), (_ROTATED + "\n").encode())
        ring = self.secrets / "ring.json"
        rotate_key(ring, key_id="k9", passphrase_file=fresh)
        self.assertNotIn(_ROTATED, ring.read_text(encoding="utf-8"))
        self._plant()
        with self.assertRaises(BackupError):
            run_backup(self.root, self.root / "out.aionbak", passphrase=_PASSPHRASE, key_id="k1", work_parent=self.work)

    def test_header_only_open_plaintext_cap_and_chunked_wipe(self) -> None:
        self._backup()
        header = read_archive_header(self.archive)
        self.assertLessEqual(len(header), 64 * 1024)
        self.assertEqual(claimed_key_id(header), "k1")
        reads: list[int] = []
        real_read = os.read

        def _read(fd: int, size: int) -> bytes:
            block = real_read(fd, size)
            reads.append(len(block))
            return block

        keyring = self.secrets / "keyring.json"
        rotate_key(keyring, key_id="k1", passphrase_file=self.passphrase)
        with patch("os.read", _read):
            resolve_open_secret(self.archive, passphrase_file=None, keyring=keyring)
        self.assertGreater(sum(reads), 0)
        self.assertLessEqual(sum(reads), 64 * 1024)
        self.assertLess(sum(reads), self.archive.stat().st_size)

        with patch("aion.backup.platform_state.MAX_PLAINTEXT", 8):
            with self.assertRaises(BackupError) as capped:
                seal_plaintext(b"0123456789", passphrase=_PASSPHRASE, key_id="k1")
        self.assertIn("plaintext", str(capped.exception))
        self.assertFalse(isinstance(capped.exception, OverflowError))

        blob = self.base / "wipe-me.bin"
        blob.write_bytes(b"\xff" * (9 * 1024 * 1024))
        platform_state._wipe_file(blob)
        self.assertEqual(blob.read_bytes(), b"\x00" * (9 * 1024 * 1024))
        parent = self.base / "wipe-dir"
        parent.mkdir()
        (parent / "big.bin").write_bytes(b"\xff" * (2 * 1024 * 1024))
        platform_state.wipe_tree(parent)
        self.assertFalse(parent.exists())

    def test_snapshot_does_not_write_the_source_including_a_cold_wal(self) -> None:
        db = self.base / "plain.db"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO marker VALUES (1, 'plain')")
        conn.commit()
        conn.close()
        before = db.read_bytes()
        names = {path.name for path in db.parent.iterdir()}
        dest = self.base / "plain-snap.db"
        snapshot_sqlite(db, dest, require_auth_tables=False)
        self.assertEqual(db.read_bytes(), before)
        self.assertEqual({path.name for path in db.parent.iterdir()}, names | {dest.name} if dest.parent == db.parent else names)
        self.assertEqual(_rows(dest, "marker"), [(1, "plain")])

        live_dir = self.base / "wal-live"
        live_dir.mkdir()
        live = live_dir / "auth.db"
        conn = sqlite3.connect(live)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO marker VALUES (1, 'cold-wal')")
        conn.commit()
        cold_dir = self.base / "cold-wal"
        cold_dir.mkdir()
        cold = cold_dir / "auth.db"
        # Copy while the writer is open so close cannot checkpoint the copy away.
        cold.write_bytes(live.read_bytes())
        wal_path = Path(str(live) + "-wal")
        self.assertTrue(wal_path.is_file())
        Path(str(cold) + "-wal").write_bytes(wal_path.read_bytes())
        conn.close()
        cold_before = cold.read_bytes()
        wal_before = Path(str(cold) + "-wal").read_bytes()
        listing = sorted(path.name for path in cold_dir.iterdir())
        if sys.platform == "win32":
            user = os.environ.get("USERNAME", "")
            denied = subprocess.run(
                ["icacls", str(cold_dir), "/deny", f"{user}:(W)"],
                check=False,
                capture_output=True,
            )
            if denied.returncode != 0:
                raise AssertionError("icacls deny failed")
        else:
            os.chmod(cold_dir, 0o555)
        try:
            cold_dest = self.base / "cold-snap.db"
            snapshot_sqlite(cold, cold_dest, require_auth_tables=False)
        finally:
            if sys.platform == "win32":
                subprocess.run(
                    ["icacls", str(cold_dir), "/remove:d", os.environ.get("USERNAME", "")],
                    check=False,
                    capture_output=True,
                )
            else:
                os.chmod(cold_dir, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
        self.assertEqual(cold.read_bytes(), cold_before)
        self.assertEqual(Path(str(cold) + "-wal").read_bytes(), wal_before)
        self.assertEqual(sorted(path.name for path in cold_dir.iterdir()), listing)
        self.assertEqual(_rows(cold_dest, "marker"), [(1, "cold-wal")])

    def test_two_recovery_copies_restore_the_same_archive(self) -> None:
        self._backup()
        copy_a = self.secrets / "copy-a.txt"
        copy_b = self.base / "other-medium" / "copy-b.txt"
        _secret(copy_a, _PASSPHRASE + "\n")
        _secret(copy_b, _PASSPHRASE + "\n")
        self.assertNotEqual(copy_a.parent, copy_b.parent)
        self.assertNotEqual(copy_a.parent, self.archive.parent)
        dest_a = self.base / "from-a"
        dest_b = self.base / "from-b"
        restore_archive(self.archive, dest_a, passphrase_file=copy_a)
        restore_archive(self.archive, dest_b, passphrase_file=copy_b)
        self.assertEqual((dest_a / "config" / "model.token").read_bytes(), (_TOKEN + "\n").encode())
        self.assertEqual((dest_b / "config" / "model.token").read_bytes(), (dest_a / "config" / "model.token").read_bytes())
        self.assertEqual(_rows(dest_a / "auth" / "auth.db", "accounts"), _rows(dest_b / "auth" / "auth.db", "accounts"))

    def test_sqlite_sidecar_symlink_is_not_opened(self) -> None:
        db = self.base / "sidecar.db"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO marker VALUES (1, 'kept')")
        conn.commit()
        conn.close()
        sentinel = self.base / "sidecar-target.bin"
        marker = b"SIDECAR-TARGET-NOT-READ"
        sentinel.write_bytes(marker)
        seen: list[bytes] = []
        real_read = os.read

        def _spy(fd: int, size: int) -> bytes:
            block = real_read(fd, size)
            if marker in block:
                seen.append(block)
            return block

        def _opened(*_args: object, **_kwargs: object) -> sqlite3.Connection:
            raise AssertionError("sqlite opened the database")

        for suffix in ("-wal", "-shm", "-journal"):
            with self.subTest(path="snapshot", suffix=suffix):
                link = Path(str(db) + suffix)
                os.symlink(sentinel, link)
                dest = self.base / f"snap-{suffix.strip('-')}.db"
                try:
                    with patch("os.read", _spy), patch("aion.backup.platform_state.sqlite3.connect", _opened):
                        with self.assertRaises(BackupError) as caught:
                            snapshot_sqlite(db, dest, require_auth_tables=False)
                    self.assertIn("symlink", str(caught.exception))
                    self.assertNotIn(marker.decode("ascii"), str(caught.exception))
                    self.assertEqual(seen, [])
                    self.assertFalse(dest.exists())
                    self.assertEqual(sentinel.read_bytes(), marker)
                finally:
                    if link.is_symlink():
                        link.unlink()

        journal = Path(str(db) + "-journal")
        os.symlink(sentinel, journal)
        try:
            with patch("os.read", _spy):
                with self.assertRaises(BackupError) as staged:
                    platform_state._stage_sqlite_copy(db)
            self.assertIn("symlink", str(staged.exception))
            self.assertEqual(seen, [])
            self.assertEqual(sentinel.read_bytes(), marker)
        finally:
            if journal.is_symlink():
                journal.unlink()

    def _member_bytes_without_data_files(self) -> int:
        data_dir = self.root / "data"
        for child in list(data_dir.iterdir()):
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        _payload, manifest = platform_state.collect_platform(self.root, work_parent=self.work)
        # The measurement snapshot can leave a WAL sidecar beside auth.db.
        # The next collect must see the same source size the manifest recorded.
        for suffix in ("-wal", "-shm", "-journal"):
            side = Path(str(self.root / "auth" / "auth.db") + suffix)
            if side.is_symlink() or side.exists():
                side.unlink()
        return sum(int(entry["size"]) for entry in manifest["entries"])  # type: ignore[index]

    def test_oversized_member_is_rejected_before_it_is_read(self) -> None:
        self._plant()
        member_bytes = self._member_bytes_without_data_files()
        marker = b"OVERSIZE-SINGLE-FILE-MARKER"
        huge = self.root / "data" / "huge.bin"
        huge.write_bytes(marker + b"Z" * 8000)
        seen: list[bytes] = []
        real_read = os.read

        def _spy(fd: int, size: int) -> bytes:
            block = real_read(fd, size)
            if marker in block:
                seen.append(block)
            return block

        with patch("aion.backup.platform_state.MAX_PLAINTEXT", member_bytes + 100), patch("os.read", _spy):
            with self.assertRaises(BackupError) as caught:
                platform_state.collect_platform(self.root, work_parent=self.work)
        self.assertIn("data/huge.bin", str(caught.exception))
        self.assertIn("plaintext", str(caught.exception))
        self.assertNotIn(marker.decode("ascii"), str(caught.exception))
        self.assertEqual(seen, [])
        self.assertFalse(self.archive.exists())

    def test_cumulative_members_stop_before_the_file_that_crosses_the_cap(self) -> None:
        self._plant()
        member_bytes = self._member_bytes_without_data_files()
        marker_a = b"CUMULATIVE-FILE-A-MARKER"
        marker_b = b"CUMULATIVE-FILE-B-MARKER"
        (self.root / "data" / "a.bin").write_bytes(marker_a + b"A" * (600 - len(marker_a)))
        (self.root / "data" / "b.bin").write_bytes(marker_b + b"B" * (600 - len(marker_b)))
        seen: list[str] = []
        real_read = os.read

        def _spy(fd: int, size: int) -> bytes:
            block = real_read(fd, size)
            if marker_a in block and "a" not in seen:
                seen.append("a")
            if marker_b in block and "b" not in seen:
                seen.append("b")
            return block

        with patch("aion.backup.platform_state.MAX_PLAINTEXT", member_bytes + 700), patch("os.read", _spy):
            with self.assertRaises(BackupError) as caught:
                platform_state.collect_platform(self.root, work_parent=self.work)
        self.assertIn("plaintext", str(caught.exception))
        self.assertEqual(len(seen), 1)
        unread = "b" if seen == ["a"] else "a"
        self.assertIn(f"data/{unread}.bin", str(caught.exception))
        self.assertNotIn(f"data/{seen[0]}.bin", str(caught.exception))
        self.assertFalse(self.archive.exists())

    def test_verify_and_restore_reject_an_oversized_archive(self) -> None:
        payload, _manifest = build_payload(
            [({"path": "config/note.txt", "logical": "note", "tier": 1}, b"0123456789abcdef")]
        )
        self.assertGreater(len(payload), 8)
        sealed = seal_plaintext(payload, passphrase=_PASSPHRASE, key_id="k1")
        self.archive.write_bytes(sealed)
        dest = self.base / "oversize-dest"
        with patch("aion.backup.platform_state.MAX_PLAINTEXT", 8):
            with self.assertRaises(BackupError) as opened:
                open_sealed(sealed, _PASSPHRASE)
            self.assertIn("plaintext", str(opened.exception))
            self.assertNotIsInstance(opened.exception, OverflowError)
            with self.assertRaises(BackupError) as verified:
                verify_archive(self.archive, passphrase=_PASSPHRASE)
            self.assertIn("plaintext", str(verified.exception))
            with self.assertRaises(BackupError) as restored:
                restore_archive(self.archive, dest, passphrase=_PASSPHRASE)
            self.assertIn("plaintext", str(restored.exception))
            self.assertFalse(dest.exists())

        marker = b"FAT-ARCHIVE-BODY-NOT-READ"
        overhead = len(MAGIC) + 4 + platform_state.MAX_HEADER + 16
        fat = self.base / "fat.aionbak"
        fat.write_bytes(marker + b"Q" * (overhead + 64))
        seen: list[bytes] = []
        real_read = os.read

        def _spy(fd: int, size: int) -> bytes:
            block = real_read(fd, size)
            if marker in block:
                seen.append(block)
            return block

        with patch("aion.backup.platform_state.MAX_PLAINTEXT", 8), patch("os.read", _spy):
            with self.assertRaises(BackupError) as fat_verify:
                verify_archive(fat, passphrase=_PASSPHRASE)
            self.assertIn("plaintext", str(fat_verify.exception))
            with self.assertRaises(BackupError) as fat_restore:
                restore_archive(fat, self.base / "fat-dest", passphrase=_PASSPHRASE)
            self.assertIn("plaintext", str(fat_restore.exception))
        self.assertEqual(seen, [])
        self.assertFalse((self.base / "fat-dest").exists())

    def test_bound_external_settings_keep_data_root_isolation(self) -> None:
        self._plant()
        data_root = self.base / "ext-data"
        _write(data_root / "data" / "only-external.json", '{"from":"bound-settings"}\n')
        _write(self.root / "data" / "decoy.txt", "DECOY-PLATFORM-DATA-NOT-IN-ARCHIVE\n")
        external = self.base / "outside-settings.yaml"
        _write(
            external,
            "assist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\n"
            "paths:\n  data_root: ../ext-data\n",
        )
        binds = parse_binds([f"settings={external}"])
        manifest = run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            binds=binds,
            work_parent=self.work,
        )
        paths = [entry["path"] for entry in manifest["entries"]]  # type: ignore[index]
        self.assertIn("data/only-external.json", paths)
        self.assertNotIn("data/decoy.txt", paths)
        self.assertNotIn("data/day.json", paths)
        notes = {item["path"]: item["reason"] for item in manifest["notes"]}  # type: ignore[index]
        self.assertEqual(notes.get("data-root"), "separate")
        encoded = json.dumps(manifest)
        self.assertNotIn(str(data_root), encoded)
        self.assertNotIn("ext-data", encoded)
        dest = self.base / "bound-restored"
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        self.assertIn(b"data_root: ../ext-data", (dest / "config" / "settings.yaml").read_bytes())
        self.assertEqual((dest / "data" / "only-external.json").read_bytes(), b'{"from":"bound-settings"}\n')
        self.assertFalse((dest / "data" / "decoy.txt").exists())

        self.archive.unlink()
        inside_archive = data_root / "platform.aionbak"
        with self.assertRaises(BackupError) as archived:
            run_backup(
                self.root,
                inside_archive,
                passphrase_file=self.passphrase,
                key_id="k1",
                binds=binds,
                work_parent=self.work,
            )
        self.assertIn("outside the data root", str(archived.exception))
        self.assertFalse(inside_archive.exists())

        inside_secret = data_root / "k1.txt"
        _secret(inside_secret, _PASSPHRASE + "\n")
        with self.assertRaises(BackupError) as secret_err:
            run_backup(
                self.root,
                self.archive,
                passphrase_file=inside_secret,
                key_id="k1",
                binds=binds,
                work_parent=self.work,
            )
        self.assertIn("inside the data root", str(secret_err.exception))
        self.assertFalse(self.archive.exists())

        ring = data_root / "keyring.json"
        rotate_key(ring, key_id="k1", passphrase_file=self.passphrase)
        with self.assertRaises(BackupError) as ring_err:
            run_backup(
                self.root,
                self.archive,
                keyring=ring,
                key_id="k1",
                binds=binds,
                work_parent=self.work,
            )
        self.assertIn("inside the data root", str(ring_err.exception))
        self.assertFalse(self.archive.exists())

    def test_hot_rollback_journal_recovers_the_last_commit(self) -> None:
        db = self.base / "hot.db"
        committed = "COMMITTED-KEEP-" + ("A" * 400)
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        for row_id in range(1, 300):
            conn.execute("INSERT INTO marker VALUES (?, ?)", (row_id, committed))
        conn.commit()
        conn.close()
        script = self.base / "crash-hot-journal.py"
        script.write_bytes(
            "\n".join(
                [
                    "import os, signal, sqlite3, sys",
                    "db = sys.argv[1]",
                    "con = sqlite3.connect(db)",
                    'con.execute("PRAGMA journal_mode=DELETE")',
                    'con.execute("PRAGMA synchronous=FULL")',
                    'con.execute("PRAGMA cache_size=8")',
                    'con.execute("PRAGMA cache_spill=1")',
                    'con.execute("BEGIN EXCLUSIVE")',
                    'dirty = "UNCOMMITTED-DIRTY-" + ("Z" * 400)',
                    'con.execute("UPDATE marker SET label=?", (dirty,))',
                    'os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))',
                    "",
                ]
            ).encode("ascii")
        )
        crashed = subprocess.run([sys.executable, str(script), str(db)], check=False)
        journal = Path(str(db) + "-journal")
        self.assertNotEqual(crashed.returncode, 0)
        self.assertTrue(journal.is_file())
        self.assertEqual(journal.read_bytes()[:8], bytes.fromhex("d9d505f920a163d7"))
        # The main file itself holds the interrupted write. Dropping the journal
        # would back that up and still pass integrity_check.
        bare = self.base / "bare-no-journal.db"
        bare.write_bytes(db.read_bytes())
        bare_conn = sqlite3.connect(bare)
        try:
            dirty, kept = bare_conn.execute(
                "SELECT SUM(label LIKE 'UNCOMMITTED-DIRTY%'), SUM(label LIKE 'COMMITTED-KEEP%') FROM marker"
            ).fetchone()
        finally:
            bare_conn.close()
        self.assertGreater(int(dirty), 0)
        self.assertGreater(int(kept), 0)
        source_db = db.read_bytes()
        source_journal = journal.read_bytes()
        dest = self.base / "hot-snap.db"
        info = snapshot_sqlite(db, dest, require_auth_tables=False)
        self.assertEqual(info["integrity"], "ok")
        self.assertEqual(db.read_bytes(), source_db)
        self.assertEqual(journal.read_bytes(), source_journal)
        self.assertIn(b"UNCOMMITTED-DIRTY", db.read_bytes())
        self.assertNotIn(b"UNCOMMITTED-DIRTY", dest.read_bytes())
        snap = sqlite3.connect(dest)
        try:
            self.assertEqual([row[0] for row in snap.execute("PRAGMA integrity_check")], ["ok"])
            total, kept_rows, dirty_rows = snap.execute(
                "SELECT COUNT(*), SUM(label LIKE 'COMMITTED-KEEP%'), SUM(label LIKE 'UNCOMMITTED-DIRTY%') FROM marker"
            ).fetchone()
            label = snap.execute("SELECT label FROM marker WHERE id=1").fetchone()
        finally:
            snap.close()
        self.assertEqual(total, 299)
        self.assertEqual(kept_rows, 299)
        self.assertEqual(dirty_rows, 0)
        self.assertEqual(label, (committed,))

    def _crash_hot_delete_journal(self, db: Path) -> str:
        committed = "COMMITTED-KEEP-" + ("A" * 400)
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        for row_id in range(1, 300):
            conn.execute("INSERT INTO marker VALUES (?, ?)", (row_id, committed))
        conn.commit()
        conn.close()
        script = db.with_name(db.name + "-crash.py")
        script.write_bytes(
            "\n".join(
                [
                    "import os, signal, sqlite3, sys",
                    "con = sqlite3.connect(sys.argv[1])",
                    'con.execute("PRAGMA journal_mode=DELETE")',
                    'con.execute("PRAGMA synchronous=FULL")',
                    'con.execute("PRAGMA cache_size=8")',
                    'con.execute("PRAGMA cache_spill=1")',
                    'con.execute("BEGIN EXCLUSIVE")',
                    'dirty = "UNCOMMITTED-DIRTY-" + ("Z" * 400)',
                    'con.execute("UPDATE marker SET label=?", (dirty,))',
                    'os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))',
                    "",
                ]
            ).encode("ascii")
        )
        crashed = subprocess.run([sys.executable, str(script), str(db)], check=False)
        journal = Path(str(db) + "-journal")
        self.assertNotEqual(crashed.returncode, 0)
        self.assertTrue(journal.is_file())
        self.assertEqual(journal.read_bytes()[:8], bytes.fromhex("d9d505f920a163d7"))
        self.assertIn(b"UNCOMMITTED-DIRTY", db.read_bytes())
        return committed

    def _marker_counts(self, path: Path) -> tuple[int, int, int]:
        conn = sqlite3.connect(path)
        try:
            row = conn.execute(
                "SELECT COUNT(*), SUM(label LIKE 'COMMITTED-KEEP%'), SUM(label LIKE 'UNCOMMITTED-DIRTY%') FROM marker"
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            raise AssertionError("marker query failed")
        return int(row[0]), int(row[1]), int(row[2])

    def _reserved_lock_is_held(self, path: Path) -> bool:
        """Independent of the library helper. True only when the RESERVED byte is taken."""
        if sys.platform == "win32":
            return self._windows_reserved_lock_is_held(path)
        if sys.platform != "darwin" and not sys.platform.startswith("linux"):
            raise AssertionError("no independent lock probe")
        import importlib

        fcntl_mod = importlib.import_module("fcntl")
        fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
        try:
            try:
                fcntl_mod.lockf(fd, fcntl_mod.LOCK_EX | fcntl_mod.LOCK_NB, 1, 0x40000001, os.SEEK_SET)
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN) or exc.errno == getattr(errno, "EWOULDBLOCK", -1):
                    return True
                raise
            fcntl_mod.lockf(fd, fcntl_mod.LOCK_UN, 1, 0x40000001, os.SEEK_SET)
            return False
        finally:
            os.close(fd)

    def _windows_reserved_lock_is_held(self, path: Path) -> bool:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        class _Overlapped(ctypes.Structure):
            _fields_ = [
                ("Internal", ctypes.c_void_p),
                ("InternalHigh", ctypes.c_void_p),
                ("Offset", wintypes.DWORD),
                ("OffsetHigh", wintypes.DWORD),
                ("hEvent", wintypes.HANDLE),
            ]

        fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
        try:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            lock_file = kernel.LockFileEx
            unlock_file = kernel.UnlockFileEx
            overlapped_type = ctypes.POINTER(_Overlapped)
            lock_file.argtypes = [
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                overlapped_type,
            ]
            lock_file.restype = wintypes.BOOL
            # UnlockFileEx has no dwFlags. Do not reuse the LockFileEx signature.
            unlock_file.argtypes = [
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
                overlapped_type,
            ]
            unlock_file.restype = wintypes.BOOL
            overlapped = _Overlapped()
            overlapped.Offset = 0x40000001 & 0xFFFFFFFF
            overlapped.OffsetHigh = 0
            handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
            ctypes.set_last_error(0)
            acquired = lock_file(handle, 0x00000001, 0, 1, 0, ctypes.byref(overlapped))
            if acquired:
                ctypes.set_last_error(0)
                released = unlock_file(handle, 0, 1, 0, ctypes.byref(overlapped))
                if not released:
                    raise AssertionError(f"UnlockFileEx failed: {ctypes.get_last_error()}")
                return False
            return ctypes.get_last_error() == 33
        finally:
            os.close(fd)

    def _hold_windows_reserved_byte(self, path: Path):
        """Hold an exclusive RESERVED lock. The result releases it with UnlockFileEx."""
        import ctypes
        import msvcrt
        from ctypes import wintypes

        class _Overlapped(ctypes.Structure):
            _fields_ = [
                ("Internal", ctypes.c_void_p),
                ("InternalHigh", ctypes.c_void_p),
                ("Offset", wintypes.DWORD),
                ("OffsetHigh", wintypes.DWORD),
                ("hEvent", wintypes.HANDLE),
            ]

        fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        lock_file = kernel.LockFileEx
        unlock_file = kernel.UnlockFileEx
        overlapped_type = ctypes.POINTER(_Overlapped)
        lock_file.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            overlapped_type,
        ]
        lock_file.restype = wintypes.BOOL
        unlock_file.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            overlapped_type,
        ]
        unlock_file.restype = wintypes.BOOL
        overlapped = _Overlapped()
        overlapped.Offset = 0x40000001 & 0xFFFFFFFF
        overlapped.OffsetHigh = 0
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        ctypes.set_last_error(0)
        # FAIL_IMMEDIATELY | EXCLUSIVE_LOCK. A shared probe must see this as held.
        exclusive = 0x00000001 | 0x00000002
        if not lock_file(handle, exclusive, 0, 1, 0, ctypes.byref(overlapped)):
            os.close(fd)
            raise AssertionError(f"LockFileEx failed: {ctypes.get_last_error()}")
        state = {"open": True}

        def _release() -> None:
            if not state["open"]:
                return
            state["open"] = False
            try:
                ctypes.set_last_error(0)
                if not unlock_file(handle, 0, 1, 0, ctypes.byref(overlapped)):
                    raise AssertionError(f"UnlockFileEx failed: {ctypes.get_last_error()}")
            finally:
                os.close(fd)

        return _release

    @unittest.skipUnless(sys.platform == "win32", "Windows byte-range locks")
    def test_windows_reserved_lock_is_acquired_and_released(self) -> None:
        db = self.base / "reserved-byte.bin"
        db.write_bytes(b"synthetic-lock-target")
        self.assertFalse(platform_state._windows_reserved_lock_held(db))
        self.assertFalse(self._windows_reserved_lock_is_held(db))
        self.assertFalse(platform_state._windows_reserved_lock_held(db))
        release = self._hold_windows_reserved_byte(db)
        try:
            self.assertTrue(platform_state._windows_reserved_lock_held(db))
            self.assertTrue(self._windows_reserved_lock_is_held(db))
        finally:
            release()
        self.assertFalse(platform_state._windows_reserved_lock_held(db))
        self.assertFalse(self._windows_reserved_lock_is_held(db))

    def test_active_rollback_transaction_is_not_a_hot_journal(self) -> None:
        db = self.base / "active.db"
        committed = "COMMITTED-KEEP-" + ("A" * 400)
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        for row_id in range(1, 300):
            conn.execute("INSERT INTO marker VALUES (?, ?)", (row_id, committed))
        conn.commit()
        conn.close()
        script = self.base / "active-writer.py"
        script.write_bytes(
            "\n".join(
                [
                    "import sqlite3, sys, time",
                    "db, ready = sys.argv[1], sys.argv[2]",
                    "con = sqlite3.connect(db)",
                    'con.execute("PRAGMA journal_mode=DELETE")',
                    'con.execute("PRAGMA synchronous=FULL")',
                    'con.execute("PRAGMA cache_size=8")',
                    'con.execute("PRAGMA cache_spill=1")',
                    'con.execute("BEGIN EXCLUSIVE")',
                    'dirty = "UNCOMMITTED-DIRTY-" + ("Z" * 400)',
                    'con.execute("UPDATE marker SET label=?", (dirty,))',
                    'open(ready, "wb").write(b"ready")',
                    "time.sleep(60)",
                    "",
                ]
            ).encode("ascii")
        )
        ready = self.base / "active-ready"
        proc = subprocess.Popen([sys.executable, str(script), str(db), str(ready)])
        journal = Path(str(db) + "-journal")
        try:
            deadline = time.perf_counter() + 10
            while not ready.is_file():
                if proc.poll() is not None:
                    raise AssertionError("writer exited before the transaction was held")
                if time.perf_counter() > deadline:
                    raise AssertionError("writer did not spill")
                time.sleep(0.05)
            self.assertTrue(journal.is_file())
            self.assertEqual(journal.read_bytes()[:8], bytes.fromhex("d9d505f920a163d7"))
            self.assertIn(b"UNCOMMITTED-DIRTY", db.read_bytes())
            self.assertTrue(self._reserved_lock_is_held(db))
            self.assertTrue(platform_state._sqlite_reserved_lock_held(db))
            source_db = db.read_bytes()
            source_journal = journal.read_bytes()
            dest = self.base / "active-snap.db"
            staged: list[Path] = []
            real_stage = platform_state._stage_sqlite_copy

            def _spy_stage(src: Path) -> tuple[Path, Path]:
                staged.append(src)
                return real_stage(src)

            started = time.perf_counter()
            with patch("aion.backup.platform_state._stage_sqlite_copy", _spy_stage):
                with self.assertRaises(BackupError) as caught:
                    snapshot_sqlite(db, dest, require_auth_tables=False)
            self.assertLess(time.perf_counter() - started, 5.0)
            self.assertIn("writer", str(caught.exception))
            self.assertEqual(staged, [])
            self.assertFalse(dest.exists())
            self.assertFalse(any(self.base.glob("active-snap.db*")))
            self.assertEqual(db.read_bytes(), source_db)
            self.assertEqual(journal.read_bytes(), source_journal)
            self.assertIn(b"UNCOMMITTED-DIRTY", source_db)
            self.assertTrue(proc.poll() is None)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)

    def _page_mixed_snapshot(self, pre: bytes, post: bytes, page: int) -> bytes:
        """Page-aligned mix of two commits. ``integrity_check`` can still be ok."""
        self.assertEqual(len(pre), len(post))
        self.assertGreater(page, 0)
        self.assertEqual(len(pre) % page, 0)
        for index in range(1, len(pre) // page):
            cut = index * page
            blob = pre[:cut] + post[cut:]
            if blob == pre or blob == post:
                continue
            probe = self.base / f"mix-probe-{index}.db"
            probe.write_bytes(blob)
            conn = sqlite3.connect(probe)
            try:
                integrity = conn.execute("PRAGMA integrity_check").fetchone()
                row = conn.execute(
                    "SELECT SUM(label LIKE 'COMMITTED-KEEP%'), "
                    "SUM(label LIKE 'COMMITTED-NEXT%'), "
                    "SUM(label LIKE 'UNCOMMITTED-DIRTY%') FROM marker"
                ).fetchone()
            finally:
                conn.close()
                probe.unlink()
            if row is None or integrity != ("ok",):
                continue
            keep_n = int(row[0] or 0)
            next_n = int(row[1] or 0)
            dirty_n = int(row[2] or 0)
            if keep_n > 0 and next_n > 0 and dirty_n == 0:
                return blob
        raise AssertionError("fixture did not build a mixed snapshot that passes integrity_check")

    def test_delete_commit_during_staging_is_not_a_mixed_snapshot(self) -> None:
        # Equal-length labels keep the page layout, so a torn read can mix two
        # commits and still pass integrity_check.
        keep = "COMMITTED-KEEP-" + ("A" * 400)
        nxt = "COMMITTED-NEXT-" + ("B" * 400)
        dirty = "UNCOMMITTED-DIRTY-" + ("Z" * 397)
        self.assertEqual(len(keep), len(nxt))
        self.assertEqual(len(keep), len(dirty))
        db = self.base / "race.db"
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        for row_id in range(1, 300):
            conn.execute("INSERT INTO marker VALUES (?, ?)", (row_id, keep))
        conn.commit()
        page = int(conn.execute("PRAGMA page_size").fetchone()[0])
        conn.close()
        journal = Path(str(db) + "-journal")
        self.assertFalse(journal.exists())
        self.assertEqual(platform_state._rollback_journal_state(db), ("none", None))
        go = self.base / "race-go"
        note = self.base / "race-note"
        image = self.base / "race-image"
        script = self.base / "race-writer.py"
        script.write_bytes(
            "\n".join(
                [
                    "import os, sqlite3, sys, time",
                    "db, go, note, image = sys.argv[1:5]",
                    "deadline = time.time() + 10",
                    "while not os.path.exists(go):",
                    "    if time.time() > deadline:",
                    "        raise SystemExit(2)",
                    "    time.sleep(0.01)",
                    "con = sqlite3.connect(db, timeout=5)",
                    'con.execute("PRAGMA journal_mode=DELETE")',
                    'con.execute("PRAGMA synchronous=FULL")',
                    'con.execute("PRAGMA cache_size=8")',
                    'con.execute("PRAGMA cache_spill=1")',
                    'con.execute("BEGIN EXCLUSIVE")',
                    'dirty = "UNCOMMITTED-DIRTY-" + ("Z" * 397)',
                    'nxt = "COMMITTED-NEXT-" + ("B" * 400)',
                    'con.execute("UPDATE marker SET label=?", (dirty,))',
                    'journal = db + "-journal"',
                    "if not os.path.isfile(journal):",
                    "    raise SystemExit(3)",
                    "if open(journal, 'rb').read(8) != bytes.fromhex('d9d505f920a163d7'):",
                    "    raise SystemExit(4)",
                    "if b'UNCOMMITTED-DIRTY' not in open(db, 'rb').read():",
                    "    raise SystemExit(5)",
                    "with open(note, 'wb') as handle:",
                    "    handle.write(b'spilled\\n')",
                    'con.execute("UPDATE marker SET label=?", (nxt,))',
                    "con.commit()",
                    "con.close()",
                    "if os.path.exists(journal):",
                    "    raise SystemExit(6)",
                    "partial = image + '.partial'",
                    "with open(partial, 'wb') as out, open(db, 'rb') as src:",
                    "    out.write(src.read())",
                    "os.replace(partial, image)",
                    "with open(note, 'ab') as handle:",
                    "    handle.write(b'committed\\n')",
                    "",
                ]
            ).encode("ascii")
        )
        proc = subprocess.Popen(
            [sys.executable, str(script), str(db), str(go), str(note), str(image)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        raced: dict[str, object] = {"done": False}
        real_read = platform_state.read_regular_file
        real_copy = platform_state._copy_via_backup
        copies = {"n": 0}

        def _fail_online_backup(src_conn, dest, *, pages, sleep, progress=None):
            copies["n"] += 1
            if copies["n"] == 1:
                raise sqlite3.OperationalError("forced fallback")
            return real_copy(src_conn, dest, pages=pages, sleep=sleep, progress=progress)

        def _racing_read(path: Path, max_bytes: int | None = None) -> bytes:
            if Path(path) != db or raced["done"]:
                return real_read(path, max_bytes=max_bytes)
            raced["done"] = True
            pre = real_read(path, max_bytes=max_bytes)
            go.write_bytes(b"go")
            deadline = time.perf_counter() + 10
            while not image.is_file():
                if proc.poll() is not None:
                    raise AssertionError(f"writer exited {proc.returncode} before commit")
                if time.perf_counter() > deadline:
                    raise AssertionError("writer did not commit during the copy")
                time.sleep(0.01)
            post = real_read(path, max_bytes=max_bytes)
            self.assertEqual(post, image.read_bytes())
            torn = self._page_mixed_snapshot(pre, post, page)
            raced["torn"] = torn
            return torn

        dest = self.base / "race-snap.db"
        try:
            with patch("aion.backup.platform_state._copy_via_backup", _fail_online_backup):
                with patch("aion.backup.platform_state.read_regular_file", _racing_read):
                    with self.assertRaises(BackupError) as caught:
                        snapshot_sqlite(db, dest, require_auth_tables=False)
            self.assertIn("consistent", str(caught.exception))
            self.assertTrue(raced["done"])
            self.assertEqual(copies["n"], 1)
            torn = raced["torn"]
            self.assertIsInstance(torn, bytes)
            assert isinstance(torn, bytes)
            probe = self.base / "race-torn.db"
            probe.write_bytes(torn)
            torn_conn = sqlite3.connect(probe)
            try:
                self.assertEqual(torn_conn.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                mixed = torn_conn.execute(
                    "SELECT SUM(label LIKE 'COMMITTED-KEEP%'), SUM(label LIKE 'COMMITTED-NEXT%'), "
                    "SUM(label LIKE 'UNCOMMITTED-DIRTY%') FROM marker"
                ).fetchone()
            finally:
                torn_conn.close()
            self.assertIsNotNone(mixed)
            assert mixed is not None
            self.assertGreater(int(mixed[0]), 0)
            self.assertGreater(int(mixed[1]), 0)
            self.assertEqual(int(mixed[2] or 0), 0)
            self.assertFalse(dest.exists())
            self.assertFalse(any(self.base.glob("race-snap.db*")))
            self.assertEqual(db.read_bytes(), image.read_bytes())
            self.assertFalse(journal.exists())
            self.assertEqual(note.read_bytes(), b"spilled\ncommitted\n")
            committed = sqlite3.connect(db)
            try:
                final = committed.execute(
                    "SELECT COUNT(*), SUM(label LIKE 'COMMITTED-KEEP%'), "
                    "SUM(label LIKE 'COMMITTED-NEXT%'), SUM(label LIKE 'UNCOMMITTED-DIRTY%') FROM marker"
                ).fetchone()
            finally:
                committed.close()
            self.assertEqual(final, (299, 0, 299, 0))
            self.assertEqual(proc.wait(timeout=5), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    def test_super_journal_changes_hot_recovery(self) -> None:
        source = self.base / "super-src.db"
        self._crash_hot_delete_journal(source)
        source_db = source.read_bytes()
        source_journal = Path(str(source) + "-journal").read_bytes()

        def plant(name: str, master: str) -> tuple[Path, Path]:
            case = self.base / name
            case.mkdir()
            copy = case / "hot.db"
            copy.write_bytes(source_db)
            journal = Path(str(copy) + "-journal")
            journal.write_bytes(source_journal + _super_trailer(master))
            return copy, journal

        missing_dir = self.base / "missing-master-dir"
        missing_dir.mkdir()
        missing = missing_dir / "gone.mj"
        copy, journal = plant("super-missing", str(missing))
        before_db = copy.read_bytes()
        before_journal = journal.read_bytes()
        dest = self.base / "super-missing-snap.db"
        info = snapshot_sqlite(copy, dest, require_auth_tables=False)
        self.assertEqual(info["integrity"], "ok")
        total, kept, dirty = self._marker_counts(dest)
        self.assertEqual(total, 299)
        self.assertGreater(dirty, 0)
        self.assertGreater(kept, 0)
        self.assertIn(b"UNCOMMITTED-DIRTY", dest.read_bytes())
        self.assertEqual(copy.read_bytes(), before_db)
        self.assertEqual(journal.read_bytes(), before_journal)
        self.assertFalse(missing.exists())

        master = self.base / "present-master" / "db.mj"
        master.parent.mkdir()
        master_bytes = b"master-journal-bytes"
        master.write_bytes(master_bytes)
        copy, journal = plant("super-present", str(master))
        before_db = copy.read_bytes()
        before_journal = journal.read_bytes()
        dest = self.base / "super-present-snap.db"
        info = snapshot_sqlite(copy, dest, require_auth_tables=False)
        self.assertEqual(info["integrity"], "ok")
        total, kept, dirty = self._marker_counts(dest)
        self.assertEqual((total, kept, dirty), (299, 299, 0))
        self.assertNotIn(b"UNCOMMITTED-DIRTY", dest.read_bytes())
        self.assertEqual(copy.read_bytes(), before_db)
        self.assertEqual(journal.read_bytes(), before_journal)
        self.assertEqual(master.read_bytes(), master_bytes)

        bad = _super_trailer(str(missing))
        bad = bad[:-12] + b"\x00\x00\x00\x00" + bad[-8:]
        self.assertNotEqual(bad, _super_trailer(str(missing)))
        case = self.base / "super-badck"
        case.mkdir()
        copy = case / "hot.db"
        copy.write_bytes(source_db)
        journal = Path(str(copy) + "-journal")
        journal.write_bytes(source_journal + bad)
        before_db = copy.read_bytes()
        before_journal = journal.read_bytes()
        dest = self.base / "super-badck-snap.db"
        info = snapshot_sqlite(copy, dest, require_auth_tables=False)
        self.assertEqual(info["integrity"], "ok")
        self.assertEqual(self._marker_counts(dest), (299, 299, 0))
        self.assertEqual(copy.read_bytes(), before_db)
        self.assertEqual(journal.read_bytes(), before_journal)

        refused = {
            "relative": "relative-master.mj",
            "directory": str(self.base / "super-dir.mj"),
        }
        (self.base / "super-dir.mj").mkdir()
        link_target = self.base / "super-link-target.bin"
        link_target.write_bytes(b"SUPER-LINK-TARGET")
        link = self.base / "super-link.mj"
        os.symlink(link_target, link)
        refused["symlink"] = str(link)
        for name, master_name in refused.items():
            with self.subTest(name=name):
                copy, journal = plant(f"super-{name}", master_name)
                before_db = copy.read_bytes()
                before_journal = journal.read_bytes()
                dest = self.base / f"super-{name}-snap.db"
                staged: list[Path] = []
                real_stage = platform_state._stage_sqlite_copy

                def _spy_stage(src: Path) -> tuple[Path, Path]:
                    staged.append(src)
                    return real_stage(src)

                with patch("aion.backup.platform_state._stage_sqlite_copy", _spy_stage):
                    with self.assertRaises(BackupError) as caught:
                        snapshot_sqlite(copy, dest, require_auth_tables=False)
                if name == "symlink":
                    self.assertIn("symlink", str(caught.exception))
                else:
                    self.assertIn("journal", str(caught.exception))
                self.assertEqual(staged, [])
                self.assertFalse(dest.exists())
                self.assertEqual(copy.read_bytes(), before_db)
                self.assertEqual(journal.read_bytes(), before_journal)
        self.assertEqual(link_target.read_bytes(), b"SUPER-LINK-TARGET")
        self.assertEqual(source.read_bytes(), source_db)
        self.assertEqual(Path(str(source) + "-journal").read_bytes(), source_journal)

    def test_zeroed_rollback_journal_keeps_the_committed_rows(self) -> None:
        db = self.base / "settled.db"
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO marker VALUES (1, 'committed-keep')")
        conn.commit()
        conn.close()
        journal = Path(str(db) + "-journal")
        journal.write_bytes(b"\x00" * 512)
        source_db = db.read_bytes()
        source_journal = journal.read_bytes()
        dest = self.base / "settled-snap.db"
        info = snapshot_sqlite(db, dest, require_auth_tables=False)
        self.assertEqual(info["integrity"], "ok")
        self.assertEqual(db.read_bytes(), source_db)
        self.assertEqual(journal.read_bytes(), source_journal)
        self.assertEqual(_rows(dest, "marker"), [(1, "committed-keep")])
        snap = sqlite3.connect(dest)
        try:
            self.assertEqual([row[0] for row in snap.execute("PRAGMA integrity_check")], ["ok"])
        finally:
            snap.close()

    def test_unrecoverable_rollback_journal_fails_closed(self) -> None:
        db = self.base / "torn.db"
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, label TEXT)")
        conn.execute("INSERT INTO marker VALUES (1, 'committed-keep')")
        conn.commit()
        conn.close()
        journal = Path(str(db) + "-journal")
        source_db = db.read_bytes()
        cases = {
            "short": bytes.fromhex("d9d505f920a163d7") + b"\x00" * 12,
            "garbage": b"\x11" * 512,
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                journal.write_bytes(payload)
                dest = self.base / f"torn-{name}.db"
                with self.assertRaises(BackupError) as caught:
                    snapshot_sqlite(db, dest, require_auth_tables=False)
                self.assertIn("journal", str(caught.exception))
                self.assertFalse(dest.exists())
                self.assertEqual(db.read_bytes(), source_db)
                self.assertEqual(journal.read_bytes(), payload)

    def _assert_fifo_rejected(self, action: object) -> float:
        outcome: dict[str, object] = {}

        def _run() -> None:
            started = time.perf_counter()
            try:
                if not callable(action):
                    raise AssertionError("fifo action is not callable")
                action()
            except BaseException as exc:
                outcome["exc"] = exc
            else:
                outcome["exc"] = None
            outcome["elapsed"] = time.perf_counter() - started

        worker = threading.Thread(target=_run, daemon=True)
        worker.start()
        worker.join(2.0)
        self.assertFalse(worker.is_alive(), "FIFO read blocked waiting for a writer")
        exc = outcome.get("exc")
        self.assertIsInstance(exc, BackupError)
        message = str(exc)
        self.assertIn("regular", message)
        self.assertNotIn(_PASSPHRASE, message)
        elapsed = outcome.get("elapsed")
        self.assertIsInstance(elapsed, float)
        assert isinstance(elapsed, float)
        self.assertLess(elapsed, 1.0)
        return elapsed

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO")
    def test_fifo_inputs_fail_without_blocking(self) -> None:
        make_fifo = getattr(os, "mkfifo", None)
        if not callable(make_fifo):
            self.skipTest("POSIX FIFO")
        fifo = self.base / "input.fifo"
        make_fifo(fifo, 0o600)
        key_fifo = self.base / "keyring.fifo"
        make_fifo(key_fifo, 0o600)
        payload, _manifest = build_payload(
            [({"logical": "note", "path": "note.txt", "tier": 2}, b"synthetic\n")]
        )
        archive = self.base / "mini.aionbak"
        archive.write_bytes(seal_plaintext(payload, passphrase=_PASSPHRASE, key_id="k1"))
        ring = self.secrets / "ring.json"
        rotate_key(ring, key_id="k1", passphrase_file=self.passphrase)
        cases = {
            "read": lambda: platform_state.read_regular_file(fifo),
            "header": lambda: read_archive_header(fifo),
            "oversized": lambda: platform_state._reject_oversized_archive_file(fifo),
            "verify-passphrase": lambda: verify_archive(fifo, passphrase=_PASSPHRASE),
            "verify-keyring-archive": lambda: verify_archive(fifo, keyring=ring),
            "verify-keyring-file": lambda: verify_archive(archive, keyring=key_fifo),
            "load-keyring": lambda: load_keyring(key_fifo),
        }
        timings: dict[str, float] = {}
        for name, action in cases.items():
            with self.subTest(name=name):
                timings[name] = self._assert_fifo_rejected(action)
        self.assertTrue(timings)
        self.assertLess(max(timings.values()), 1.0)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO")
    def test_sqlite_header_fifo_replacement_does_not_block(self) -> None:
        make_fifo = getattr(os, "mkfifo", None)
        if not callable(make_fifo):
            self.skipTest("POSIX FIFO")
        self._plant()
        kept = self.root / "data" / "extra.sqlite"
        plain = self.root / "data" / "day.json"
        self.assertTrue(platform_state._sqlite_header(kept))
        self.assertFalse(platform_state._sqlite_header(plain))
        self.assertEqual(kept.read_bytes()[:16], b"SQLite format 3\x00")

        probe = self.root / "data" / "probe.sqlite"
        probe.write_bytes(kept.read_bytes())
        hidden = self.base / "probe.fifo"
        make_fifo(hidden, 0o600)
        sentinel = b"FIFO-SECRET-NOT-READ"
        reads: list[bytes] = []
        snapped: list[str] = []
        swapped = {"done": False}
        planted = {"ok": False}
        real_open = os.open
        real_read = os.read
        real_snapshot = platform_state.snapshot_sqlite
        archive_before = sorted(path.name for path in self.archive_dir.iterdir())

        def _open(
            path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
            flags: int,
            mode: int = 0o777,
            *,
            dir_fd: int | None = None,
        ) -> int:
            # Both lstat checks have already passed. Swap on the open itself.
            if not swapped["done"] and os.fspath(path) == os.fspath(probe):
                swapped["done"] = True
                os.replace(hidden, probe)
                fd = real_open(path, flags, mode, dir_fd=dir_fd)
                try:
                    writer = real_open(probe, os.O_WRONLY | getattr(os, "O_NONBLOCK", 0))
                except OSError:
                    return fd
                try:
                    planted["ok"] = os.write(writer, sentinel) == len(sentinel)
                except OSError:
                    planted["ok"] = False
                finally:
                    os.close(writer)
                return fd
            return real_open(path, flags, mode, dir_fd=dir_fd)

        def _read(fd: int, size: int) -> bytes:
            block = real_read(fd, size)
            if block:
                reads.append(block)
            return block

        def _snapshot(
            src: Path,
            dest: Path,
            *,
            require_auth_tables: bool,
            pages: int = 5,
            sleep: float = 0.0,
        ) -> dict[str, object]:
            snapped.append(dest.name)
            return real_snapshot(
                src,
                dest,
                require_auth_tables=require_auth_tables,
                pages=pages,
                sleep=sleep,
            )

        def _backup() -> None:
            run_backup(
                self.root,
                self.archive,
                passphrase_file=self.passphrase,
                key_id="k1",
                work_parent=self.work,
            )

        with (
            patch("os.open", _open),
            patch("os.read", _read),
            patch.object(platform_state, "snapshot_sqlite", _snapshot),
        ):
            self._assert_fifo_rejected(_backup)
        self.assertTrue(swapped["done"])
        self.assertTrue(planted["ok"])
        self.assertFalse(stat.S_ISREG(probe.lstat().st_mode))
        self.assertNotIn(sentinel, b"".join(reads))
        self.assertFalse(any("probe" in name for name in snapped))
        self.assertEqual(sorted(path.name for path in self.archive_dir.iterdir()), archive_before)
        self.assertFalse(self.archive.exists())
        self.assertFalse(list(self.archive_dir.glob("*.partial")))
        self.assertFalse(any(self.base.rglob("snap-*")))
        self.assertFalse(any(self.work.rglob("*")))

    def test_bind_known_hosts_overrides_tilde_setting(self) -> None:
        self._plant()
        settings_path = self.root / "config" / "settings.yaml"
        settings_path.write_text(
            "ssh:\n  known_hosts: ~/.ssh/known_hosts\nassist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\n",
            encoding="utf-8",
        )
        external_hosts = self.base / "external_known_hosts"
        external_hosts.write_text("192.0.2.10 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFake\n", encoding="utf-8")
        with self.assertRaises(BackupError):
            run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        manifest = run_backup(
            self.root,
            self.archive,
            passphrase_file=self.passphrase,
            key_id="k1",
            binds={"known_hosts": external_hosts},
            work_parent=self.work,
        )
        self.assertIn("ssh/known_hosts", {item["path"] for item in manifest["entries"]})

    def test_data_derived_index_lock_and_tmp_are_excluded(self) -> None:
        self._plant()
        data_dir = self.root / "data"
        data_dir.mkdir(exist_ok=True)
        (data_dir / "cockpit.sqlite").write_bytes(b"SQLite format 3\x00" + b"\x00" * 100)
        (data_dir / ".cockpit.sqlite.lock").write_bytes(b"")
        (data_dir / ".cockpit.sqlite.1234.abcd.tmp").write_bytes(b"partial-db")
        (data_dir / "keep.json").write_text('{"ok": true}\n', encoding="utf-8")
        manifest = run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        paths = {item["path"] for item in manifest["entries"]}
        self.assertIn("data/keep.json", paths)
        self.assertNotIn("data/cockpit.sqlite", paths)
        self.assertNotIn("data/.cockpit.sqlite.lock", paths)
        self.assertNotIn("data/.cockpit.sqlite.1234.abcd.tmp", paths)
        reasons = {item["path"]: item["reason"] for item in manifest["excluded"]}
        self.assertEqual(reasons.get("data/cockpit.sqlite"), "derived-index")
        self.assertEqual(reasons.get("data/.cockpit.sqlite.lock"), "lock-file")
        self.assertEqual(reasons.get("data/.cockpit.sqlite.1234.abcd.tmp"), "temp-file")

    def test_real_auth_store_round_trip(self) -> None:
        from aion.auth.store import Store

        self._plant()
        auth_db = self.root / "auth" / "auth.db"
        auth_db.unlink()
        store = Store(auth_db, create=True)
        store.audit("login_ok", user="ops-user", ip="192.0.2.99", detail="ok")
        manifest = run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        dest = self.base / "restored-real-store"
        verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)
        restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        restored_entry = next(item for item in manifest["entries"] if item["path"] == "auth/auth.db")
        self.assertEqual(restored_entry["sqlite"]["integrity"], "ok")
        self.assertEqual(restored_entry["sqlite"]["tables"]["audit"], 1)

    def test_prompt_passphrase_strips_one_trailing_newline(self) -> None:
        answers = iter([_PASSPHRASE + "\r\n", _PASSPHRASE + "\n"])
        self.assertEqual(prompt_passphrase(confirm=True, prompt=lambda _label: next(answers)), _PASSPHRASE)

    def test_cli_rotate_key_invalid_or_duplicate_leaves_no_orphan_file(self) -> None:
        self._plant()
        script = _ROOT / "scripts" / "backup_platform_state.py"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(_SRC)
        ring = self.secrets / "keyring.json"
        rotate_key(ring, key_id="k1", passphrase_file=self.passphrase)
        orphan = self.secrets / "orphan.txt"
        for bad_id in ("bad id!", "k1"):
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "rotate-key",
                    "--keyring",
                    str(ring),
                    "--key-id",
                    bad_id,
                    "--passphrase-file",
                    str(orphan),
                ],
                cwd=self.base,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(orphan.exists())

    def test_cli_interactive_backup_missing_key_id_fails_before_prompt(self) -> None:
        import importlib.util

        self._plant()
        spec = importlib.util.spec_from_file_location("backup_cli_mod", _ROOT / "scripts" / "backup_platform_state.py")
        assert spec is not None and spec.loader is not None
        cli_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli_mod)
        called = {"prompt": False}

        def _should_not_prompt(*, confirm: bool) -> str:
            called["prompt"] = True
            return _PASSPHRASE

        with patch.object(cli_mod, "prompt_passphrase", _should_not_prompt):
            rc = cli_mod.main(["backup", "--root", str(self.root), "--output", str(self.archive)])
        self.assertEqual(rc, 2)
        self.assertFalse(called["prompt"])

    def test_tier2_regular_file_and_bad_json_resilience(self) -> None:
        self._plant()
        reports = self.root / "reports"
        if reports.is_dir():
            shutil.rmtree(reports)
        reports.write_text("not a dir\n", encoding="utf-8")
        bad_json = self.root / "data" / "2026-12-29" / "broken.json"
        bad_json.parent.mkdir(parents=True, exist_ok=True)
        bad_json.write_bytes(b"{truncated")
        manifest = run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        excluded = {item["path"]: item["reason"] for item in manifest["excluded"]}
        self.assertEqual(excluded.get("reports"), "not-a-directory")
        notes = {item["path"]: item["reason"] for item in manifest["notes"]}
        self.assertEqual(notes.get("data/2026-12-29/broken.json"), "tier2-syntax-warning")
        verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)

    def test_utf8_bom_and_non_mapping_paths_handling(self) -> None:
        self._plant()
        (self.root / "config" / "settings.yaml").write_bytes(
            b"\xef\xbb\xbfassist:\n  enabled: false\n  hosts:\n    local:\n      token_file: config/model.token\n"
        )
        inv = self.root / "config" / "device-inventory.json"
        inv.write_bytes(b"\xef\xbb\xbf" + inv.read_bytes())
        run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        with self.assertRaises(BackupError):
            platform_state.resolve_platform_data_root(self.root, {"paths": 123})

    def test_open_sealed_rejects_oversized_ciphertext_before_derive_key(self) -> None:
        header = platform_state._header_bytes("k1", b"\x01" * platform_state.SALT_LEN, b"\x02" * platform_state.NONCE_LEN, version=2)
        blob = (
            platform_state.MAGIC
            + platform_state.struct.pack(">I", len(header))
            + header
            + b"\x00" * (platform_state.MAX_PLAINTEXT + 17)
        )
        with patch.object(platform_state, "derive_key", side_effect=AssertionError("derive_key must not run")):
            with self.assertRaises(BackupError):
                platform_state.open_sealed(blob, _PASSPHRASE)

    def test_restore_archive_wipes_dest_on_restrict_private_oserror(self) -> None:
        self._plant()
        run_backup(self.root, self.archive, passphrase_file=self.passphrase, key_id="k1", work_parent=self.work)
        dest = self.base / "restored-oserror"
        real_restrict = platform_state.restrict_private

        def _fail_on_dest(path: Path) -> None:
            if path == dest:
                raise OSError("simulated chmod failure")
            real_restrict(path)

        with patch.object(platform_state, "restrict_private", side_effect=_fail_on_dest):
            with self.assertRaises(OSError):
                restore_archive(self.archive, dest, passphrase_file=self.passphrase)
        self.assertFalse(dest.exists())

    @unittest.skipIf(os.name == "nt", "POSIX lstat/chmod symlink test")
    def test_restrict_private_posix_uses_lstat_and_rejects_symlink(self) -> None:
        target = self.base / "secret-target.txt"
        target.write_text("secret\n", encoding="utf-8")
        os.chmod(target, 0o644)
        link = self.base / "secret-link.txt"
        os.symlink(target, link)

        with self.assertRaises(BackupError):
            platform_state.restrict_private(link)
        self.assertEqual(stat.S_IMODE(target.lstat().st_mode), 0o644)

        platform_state.restrict_private(target)
        self.assertEqual(stat.S_IMODE(target.lstat().st_mode), 0o600)

        folder = self.base / "private-dir"
        folder.mkdir()
        os.chmod(folder, 0o755)
        platform_state.restrict_private(folder)
        self.assertEqual(stat.S_IMODE(folder.lstat().st_mode), 0o700)

    def test_rotate_key_refuses_concurrent_keyring_creation(self) -> None:
        self._plant()
        ring = self.secrets / "concurrent-keyring.json"
        concurrent_payload = json.dumps(
            {"version": 1, "current": "other", "keys": {"other": {"passphrase_file": "other.txt"}}},
            sort_keys=True,
            indent=2,
        ) + "\n"
        real_atomic_write = platform_state.atomic_write_private

        def _race_then_write(
            dest: Path,
            data: bytes,
            *,
            overwrite: bool,
            pre_replace: Any = None,
        ) -> None:
            if dest == ring and not ring.exists():
                ring.write_text(concurrent_payload, encoding="utf-8")
            real_atomic_write(dest, data, overwrite=overwrite, pre_replace=pre_replace)

        with patch.object(platform_state, "atomic_write_private", side_effect=_race_then_write):
            with self.assertRaises(BackupError):
                rotate_key(ring, key_id="k1", passphrase_file=self.passphrase)
        self.assertEqual(ring.read_text(encoding="utf-8"), concurrent_payload)

    def test_cli_rotate_key_cleans_up_new_passphrase_on_failure_and_keeps_existing(self) -> None:
        import importlib.util

        self._plant()
        spec = importlib.util.spec_from_file_location("backup_cli_mod_lan298", _ROOT / "scripts" / "backup_platform_state.py")
        assert spec is not None and spec.loader is not None
        cli_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli_mod)

        ring = self.secrets / "cli-ring.json"
        new_pass = self.secrets / "new-pass.txt"
        with (
            patch.object(cli_mod, "prompt_passphrase", return_value=_PASSPHRASE),
            patch.object(cli_mod, "rotate_key", side_effect=BackupError("simulated rotate failure")),
        ):
            rc = cli_mod.main(
                [
                    "rotate-key",
                    "--keyring",
                    str(ring),
                    "--key-id",
                    "k1",
                    "--passphrase-file",
                    str(new_pass),
                ]
            )
        self.assertEqual(rc, 2)
        self.assertFalse(new_pass.exists())

        existing_pass = self.secrets / "existing-pass.txt"
        write_passphrase_file(existing_pass, _PASSPHRASE)
        original_bytes = existing_pass.read_bytes()
        with patch.object(cli_mod, "rotate_key", side_effect=BackupError("simulated rotate failure")):
            rc = cli_mod.main(
                [
                    "rotate-key",
                    "--keyring",
                    str(ring),
                    "--key-id",
                    "k1",
                    "--passphrase-file",
                    str(existing_pass),
                ]
            )
        self.assertEqual(rc, 2)
        self.assertTrue(existing_pass.exists())
        self.assertEqual(existing_pass.read_bytes(), original_bytes)

        # Cleanup OSError must not mask the original rotate_key failure.
        new_pass_locked = self.secrets / "new-pass-locked.txt"
        real_unlink = Path.unlink

        def _fail_unlink(path_obj: Path, *args: Any, **kwargs: Any) -> None:
            if path_obj == new_pass_locked:
                raise OSError("unlink denied")
            real_unlink(path_obj, *args, **kwargs)

        with (
            patch.object(cli_mod, "prompt_passphrase", return_value=_PASSPHRASE),
            patch.object(cli_mod, "rotate_key", side_effect=BackupError("primary rotate error")),
            patch.object(Path, "unlink", _fail_unlink),
        ):
            rc = cli_mod.main(
                [
                    "rotate-key",
                    "--keyring",
                    str(ring),
                    "--key-id",
                    "k1",
                    "--passphrase-file",
                    str(new_pass_locked),
                ]
            )
        self.assertEqual(rc, 2)
        # File was still zero-wiped even though unlink raised OSError.
        self.assertEqual(set(new_pass_locked.read_bytes()), {0})
        real_unlink(new_pass_locked)


if __name__ == "__main__":
    unittest.main()
