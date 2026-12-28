"""LAN-277: encrypted platform-state backup, verify, restore, and key rotation.

Synthetic trees only. Does not read a production root and does not execute any run_*.ps1.
"""

from __future__ import annotations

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
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.backup.platform_state import (  # noqa: E402
    AUTH_TABLES,
    MAGIC,
    BackupError,
    acl_allows_other_users,
    build_payload,
    restore_archive,
    restrict_private,
    rotate_key,
    run_backup,
    seal_plaintext,
    unpack_payload,
    verify_archive,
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
            '[{"id":"dev-1","host":"192.0.2.10","name":"SITE-1"}]\n',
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
        self.assertIn(b'"v":1', header)
        tampered_id = bytearray(original)
        tampered_id[start : start + header_len] = header.replace(b'"key_id":"k1"', b'"key_id":"k9"', 1)
        self.archive.write_bytes(tampered_id)
        with self.assertRaises(BackupError) as id_err:
            verify_archive(self.archive, passphrase_file=self.passphrase, work_parent=self.work)
        self.assertIn("authentication failed", str(id_err.exception))
        self.assertEqual(list(self.work.glob("aionbak-*")), [])

        tampered_version = bytearray(original)
        tampered_version[start : start + header_len] = header.replace(b'"v":1', b'"v":2', 1)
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
                payload = build_payload([({"path": rel, "tier": 1, "logical": "x"}, b"pwned")])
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
        payload = build_payload([({"path": "ssh/known_hosts", "tier": 1, "logical": "known_hosts"}, b"pwned")])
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
            if sys.platform != "win32":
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
        ):
            self.assertIn(phrase, runbook)


if __name__ == "__main__":
    unittest.main()
