"""RADIUS client, its switch and the backup password (LAN-216). Talks only to a loopback test server."""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import io
import os
import socket
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.auth import cli, passwords, radius, service  # noqa: E402
from aion.auth.store import AuthError, Store  # noqa: E402

SECRET = b"test-shared-secret"
AAA_PW = "aaa-password"
BACKUP_PW = "battery-staple-7"
BOSS_PW = "correct-horse-9"
IP = "192.0.2.10"


class Rfc2865Example(unittest.TestCase):
    """Section 7.1: user nemo, password arctangent, secret xyzzy5461."""

    AUTH = bytes.fromhex("0f403f9473978057bd83d5cb98f4227a")
    REPLY = bytes.fromhex(
        "0200002686fe220e7624ba2a1005f6bf9b55e0b20606000000010f06000000000e06c0a80103"
    )

    def test_password_hiding(self) -> None:
        hidden = radius.hide_password(b"arctangent", b"xyzzy5461", self.AUTH)
        self.assertEqual(hidden.hex(), "0dbe708d93d413ce3196e43f782a0aee")

    def test_reply(self) -> None:
        read = radius.read_reply
        self.assertEqual(read(self.REPLY, 0, self.AUTH, b"xyzzy5461", signed=False), radius.ACCESS_ACCEPT)
        self.assertEqual(read(self.REPLY, 0, self.AUTH, b"xyzzy5461"), "unsigned")
        self.assertEqual(read(self.REPLY, 0, self.AUTH, b"other", signed=False), "bad_authenticator")
        self.assertEqual(read(self.REPLY, 1, self.AUTH, b"xyzzy5461", signed=False), "malformed")
        for cut in range(len(self.REPLY)):
            self.assertIsInstance(read(self.REPLY[:cut], 0, self.AUTH, b"xyzzy5461", signed=False), str)

    def test_long_password_is_chained(self) -> None:
        hidden = radius.hide_password(b"x" * 40, b"s", self.AUTH)
        self.assertEqual(len(hidden), 48)
        self.assertNotEqual(hidden[:16], hidden[16:32])


class FakeServer:
    """Answers like a RADIUS server would; ``mode`` picks the misbehaviour."""

    def __init__(self, secret: bytes = SECRET) -> None:
        self.secret, self.mode, self.seen = secret, "normal", []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._thread.join()
        self.sock.close()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                packet, peer = self.sock.recvfrom(4096)
            except OSError:
                continue
            self.seen.append(packet)
            for reply in self._replies(packet):
                self.sock.sendto(reply, peer)

    def _replies(self, packet: bytes) -> list[bytes]:
        if self.mode == "silent" or (self.mode == "second-try" and len(self.seen) == 1):
            return []
        auth, attrs, at = packet[4:20], {}, 20
        while at < len(packet):
            attrs[packet[at]] = packet[at + 2 : at + packet[at + 1]]
            at += packet[at + 1]
        blank = packet.replace(attrs[80], bytes(16))
        signed = hmac.compare_digest(hmac.new(self.secret, blank, hashlib.md5).digest(), attrs[80])
        hidden, plain, last = attrs[2], b"", auth
        for i in range(0, len(hidden), 16):
            mask = hashlib.md5(self.secret + last).digest()
            last = hidden[i : i + 16]
            plain += bytes(a ^ b for a, b in zip(last, mask, strict=True))
        good = signed and plain.rstrip(b"\0") == AAA_PW.encode()
        real = self._reply(2 if good else 3, packet, self.secret, self.mode != "unsigned")
        if self.mode == "challenge":
            return [self._reply(11, packet, self.secret, True)]
        if self.mode == "forged-first":
            return [self._reply(2, packet, b"attacker", True), b"junk", real]
        if self.mode == "forged-only":
            return [self._reply(2, packet, b"attacker", True)]
        return [real]

    @staticmethod
    def _reply(code: int, packet: bytes, secret: bytes, signed: bool) -> bytes:
        body = b"\x12\x04ok" + (b"\x50\x12" + bytes(16) if signed else b"")
        head = bytes((code, packet[1])) + (20 + len(body)).to_bytes(2, "big")
        if signed:
            body = body[:-16] + hmac.new(secret, head + packet[4:20] + body, hashlib.md5).digest()
        return head + hashlib.md5(head + packet[4:20] + body + secret).digest() + body


class ServerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.server = FakeServer()
        self.addCleanup(self.server.close)
        self.settings = radius.Settings(
            servers=("127.0.0.1",), port=self.server.port, timeout_s=0.3, tries=2, enabled=True
        )

    def ask(self, password: str = AAA_PW, secret: bytes = SECRET) -> tuple[str, str]:
        outcome = radius.ask(self.settings, secret, "ann", password)
        return outcome.status, outcome.note


class ClientTests(ServerCase):
    def test_accept_and_reject(self) -> None:
        self.assertEqual(self.ask(), ("accept", ""))
        self.assertEqual(self.ask("nope"), ("reject", ""))
        self.assertEqual(self.server.seen[0][20], radius.MESSAGE_AUTHENTICATOR)
        self.assertNotIn(AAA_PW.encode(), b"".join(self.server.seen))

    def test_the_repeat_is_the_same_packet(self) -> None:
        self.server.mode = "second-try"
        self.assertEqual(self.ask(), ("accept", ""))
        self.assertEqual(len(self.server.seen), 2)
        self.assertEqual(self.server.seen[0], self.server.seen[1])

    def test_silence(self) -> None:
        self.server.mode = "silent"
        self.assertEqual(self.ask(), ("down", "timeout"))

    def test_forged_replies_are_passed_over(self) -> None:
        self.server.mode = "forged-first"
        self.assertEqual(self.ask("nope"), ("reject", ""))
        self.server.mode = "forged-only"
        self.assertEqual(self.ask("nope"), ("error", "bad_authenticator"))

    def test_unsigned_reply_needs_the_option(self) -> None:
        self.server.mode = "unsigned"
        self.assertEqual(self.ask(), ("error", "unsigned"))
        self.settings = replace(self.settings, require_signed_reply=False)
        self.assertEqual(self.ask(), ("accept", ""))

    def test_never_accepts_anything_else(self) -> None:
        self.assertNotEqual(self.ask(secret=b"wrong-secret")[0], "accept")
        self.assertEqual(self.ask(secret=b""), ("error", "no_secret"))
        self.server.mode = "challenge"
        self.assertEqual(self.ask(), ("reject", "challenge"))
        count = len(self.server.seen)
        for bad in ("", "x" * 129, "a\0"):
            self.assertEqual(self.ask(bad), ("reject", "not_sent"))
        self.assertEqual(len(self.server.seen), count)

    def test_second_server(self) -> None:
        # 127.0.0.2 does not exist on macOS and has no listener elsewhere: either way the next one is asked.
        self.settings = replace(self.settings, servers=("127.0.0.2", "127.0.0.1"), tries=1)
        self.assertEqual(self.ask(), ("accept", ""))


class AccountsCase(ServerCase):
    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.folder = Path(tmp.name)
        self.db = self.folder / "auth.db"
        self.store = Store(self.db, create=True, radius=radius.checker(self.folder))
        self.store.create_account("boss", password=BOSS_PW, role="admin", must_change=False, actor="t", first=True)
        self.store.create_account("ann", password=BACKUP_PW, source="radius", actor="boss")
        self.store.create_account("bob", password=None, source="radius", actor="boss")
        radius.save_settings(self.folder, self.settings)
        radius.save_secret(self.folder, SECRET.decode())

    def login(self, user: str, password: str) -> str:
        return self.store.authenticate(user, password, IP).status


class SignInTests(AccountsCase):
    def test_server_decides(self) -> None:
        self.assertEqual(self.login("ANN", AAA_PW), "ok")
        self.assertIn(b"\x01\x05ann", self.server.seen[-1])  # the name on file, not the one typed
        self.assertEqual(self.login("ann", BACKUP_PW), "wrong")  # refused there means refused
        self.assertEqual(self.store.read_audit(kind="login_fail")[0]["detail"]["radius"], "reject")
        self.assertEqual(self.store.read_audit(kind="backup_password"), [])

    def test_backup_password_only_without_any_reply(self) -> None:
        self.server.mode = "silent"
        self.assertEqual(self.login("ann", BACKUP_PW), "ok")
        self.assertEqual(self.store.read_audit(kind="backup_password")[0]["actor"], "ann")
        self.assertEqual(self.login("ann", AAA_PW), "wrong")
        self.assertEqual(self.login("bob", AAA_PW), "wrong")  # has no backup password
        for mode in ("forged-only", "unsigned"):
            self.server.mode = mode
            self.assertEqual(self.login("ann", BACKUP_PW), "wrong")

    def test_local_accounts_never_ask_the_server(self) -> None:
        self.server.mode = "silent"
        self.assertEqual(self.login("boss", BOSS_PW), "ok")
        self.assertEqual(self.login("ghost", AAA_PW), "wrong")
        self.store.update_account("ann", enabled=False, actor="boss")
        self.assertEqual(self.login("ann", AAA_PW), "wrong")
        self.assertEqual(self.server.seen, [])

    def test_off_missing_or_damaged_settings_let_nobody_in(self) -> None:
        radius.save_settings(self.folder, replace(self.settings, enabled=False))
        self.assertEqual(self.login("ann", BACKUP_PW), "wrong")
        path = self.folder / radius.SETTINGS_FILE
        for text in ("{", "[]", '{"servers": ["127.0.0.1"], "enabled": "false", "require_signed_reply": true}'):
            path.write_text(text, encoding="utf-8")
            self.assertRaises(ValueError, radius.load_settings, self.folder)
            self.assertEqual(self.login("bob", AAA_PW), "wrong")
        path.unlink()
        self.assertEqual(self.login("bob", AAA_PW), "wrong")
        self.assertEqual(self.server.seen, [])

    def test_wrong_passwords_lock_before_the_server_is_asked_again(self) -> None:
        for _ in range(5):
            self.login("ann", "nope")
        self.assertEqual(self.login("ann", AAA_PW), "locked")
        self.assertEqual(len(self.server.seen), 5)

    def test_switched_to_local_while_the_server_was_asked(self) -> None:
        def slow(username: str, password: str) -> radius.Outcome:
            self.store.update_account("ann", source="local", actor="boss")
            return radius.Outcome("accept")

        self.store.radius = slow
        self.assertEqual(self.login("ann", AAA_PW), "wrong")

    def test_no_forced_change_for_radius(self) -> None:
        self.store.reset_password("boss", "temporary-pw-1", actor="t")
        self.store.create_account("cat", password=BOSS_PW, role="admin", must_change=False, actor="t")
        account = self.store.update_account("boss", source="radius", actor="t")
        self.assertEqual(service.next_stage(account, code_checked=False), "full")


class CommandTests(AccountsCase):
    def run_cli(self, *args: str, typed: tuple[str, ...] = ()) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch("getpass.getpass", side_effect=list(typed)),
            mock.patch("sys.stdin.isatty", return_value=True),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            code = cli.main(["--db", str(self.db), *args])
        return code, out.getvalue()

    def enabled(self) -> bool:
        settings = radius.load_settings(self.folder)
        assert settings is not None
        return settings.enabled

    def test_set_up_test_and_switch(self) -> None:
        port = str(self.server.port)
        self.assertEqual(
            self.run_cli("radius-set", "--server", "127.0.0.1", "--port", port, "--timeout", "0.3")[0], 0
        )
        self.assertFalse(self.enabled())
        secret = SECRET.decode()
        code, out = self.run_cli("radius-secret", typed=(secret, secret))
        self.assertEqual((code, secret in out), (0, False))
        self.assertEqual(self.run_cli("radius-on", "ann", typed=("nope",))[0], 2)
        self.assertFalse(self.enabled())
        self.assertEqual(self.run_cli("radius-test", "ann", typed=(AAA_PW,))[0], 0)
        self.assertFalse(self.enabled())
        code, out = self.run_cli("radius-on", "ann", typed=(AAA_PW,))
        self.assertEqual((code, self.enabled(), AAA_PW in out), (0, True, False))
        code, out = self.run_cli("radius-show")
        self.assertEqual((code, secret in out), (0, False))
        self.assertEqual(self.run_cli("radius-off")[0], 0)
        self.assertFalse(self.enabled())

    def test_refuses_bad_values(self) -> None:
        self.assertEqual(self.run_cli("radius-set", "--server", "aaa.example")[0], 2)
        self.assertEqual(self.run_cli("radius-set", "--server", "127.0.0.1", "--port", "0")[0], 2)
        self.assertEqual(self.run_cli("radius-secret", typed=("a", "b"))[0], 2)
        self.assertEqual(self.run_cli("radius-secret", typed=("", ""))[0], 2)
        self.assertEqual(radius.load_secret(self.folder), SECRET)
        with mock.patch("sys.stdin.isatty", return_value=False), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["--db", str(self.db), "radius-secret"]), 2)

    @unittest.skipIf(os.name == "nt", "POSIX modes; on Windows the folder's access list protects the file")
    def test_secret_file_is_private(self) -> None:
        self.assertEqual((self.folder / radius.SECRET_FILE).stat().st_mode & 0o077, 0)

    def test_not_set_up(self) -> None:
        (self.folder / radius.SETTINGS_FILE).unlink()
        self.assertEqual(self.run_cli("radius-on", "ann")[0], 2)
        with self.assertRaises(AuthError):
            cli._radius_settings(cli.build_parser().parse_args(["--db", str(self.db), "radius-show"]))


if __name__ == "__main__":
    unittest.main()
