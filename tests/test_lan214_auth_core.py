"""Accounts, passwords, lockout, sessions, audit and the recovery command line (LAN-214)."""

from __future__ import annotations

import contextlib
import io
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.auth import cli, passwords  # noqa: E402
from aion.auth.store import UNKNOWN, AuthError, Store  # noqa: E402

BOSS_PW = "correct-horse-9"
ANN_PW = "battery-staple-7"
IP = "192.0.2.10"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "auth" / "auth.db"
        # The real cost is checked once in PasswordTests; the rest runs with a cheap one.
        patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clock = Clock()
        self.store = Store(self.db, clock=self.clock, create=True)
        self.store.create_account(
            "boss", password=BOSS_PW, role="admin", must_change=False, actor="setup", first=True
        )
        self.store.create_account("ann", password=ANN_PW, display_name="小安", actor="boss")

    def refused(self, code: str):
        return self.assertRaisesRegex(AuthError, f"^{code}$")

    def kinds(self) -> list[str]:
        return [row["kind"] for row in self.store.read_audit()]


class PasswordTests(unittest.TestCase):
    def test_real_cost_round_trip(self) -> None:
        stored = passwords.hash_password(BOSS_PW)
        self.assertTrue(stored.startswith("scrypt$32768$8$3$"))
        self.assertTrue(passwords.verify_password(BOSS_PW, stored))
        self.assertFalse(passwords.verify_password(BOSS_PW + "x", stored))

    def test_never_matches_without_an_account(self) -> None:
        for password in ("", BOSS_PW, "x" * 500):
            self.assertFalse(passwords.verify_password(password, None))

    def test_damaged_hash_is_a_refusal(self) -> None:
        for stored in ("", "x", "scrypt$a$8$1$00$00", "md5$16$8$1$00$00", "scrypt$16$8$1$zz$00"):
            self.assertFalse(passwords.verify_password(BOSS_PW, stored))

    def test_rules(self) -> None:
        self.assertIsNone(passwords.problem(BOSS_PW, "boss"))
        self.assertEqual(passwords.problem("short-pass1"), "short")
        self.assertEqual(passwords.problem("ab" * 100), "long")
        self.assertEqual(passwords.problem("abababababab"), "simple")
        self.assertEqual(passwords.problem("my-ANN-password", "ann"), "username")


class AccountTests(Base):
    def test_names(self) -> None:
        for bad in ("", "a", "-ab", "a b", "张三", "x" * 33, "a\n"):
            with self.refused("bad_username"):
                self.store.create_account(bad, password=ANN_PW, actor="boss")
        with self.refused("exists"):
            self.store.create_account("ANN", password=BOSS_PW, actor="boss")

    def test_first_administrator_only_once(self) -> None:
        with self.refused("already_set_up"):
            self.store.create_account("eve", password=ANN_PW, role="admin", actor="x", first=True)

    def test_the_last_local_administrator_stays(self) -> None:
        changes: tuple[dict[str, Any], ...] = ({"role": "viewer"}, {"enabled": False}, {"source": "radius"})
        for change in changes:
            with self.refused("last_admin"):
                self.store.update_account("boss", actor="boss", **change)
        with self.refused("last_admin"):
            self.store.delete_account("boss", actor="boss")
        # A RADIUS administrator does not count: the AAA server may be down.
        self.store.create_account("rad", password=None, role="admin", source="radius", actor="boss")
        with self.refused("last_admin"):
            self.store.delete_account("boss", actor="boss")
        self.store.update_account("ann", role="admin", actor="boss")
        self.store.delete_account("boss", actor="ann")
        self.assertEqual({a.username for a in self.store.accounts()}, {"ann", "rad"})

    def test_local_account_needs_a_password(self) -> None:
        with self.refused("password_required"):
            self.store.create_account("bob", password=None, actor="boss")
        self.store.create_account("rad", password=None, source="radius", actor="boss")
        with self.refused("password_required"):
            self.store.update_account("rad", source="local", actor="boss")

    def test_unchanged_update_leaves_no_audit(self) -> None:
        before = len(self.kinds())
        self.store.update_account("ann", role="viewer", enabled=True, actor="boss")
        self.assertEqual(len(self.kinds()), before)


class LoginTests(Base):
    def test_right_and_wrong(self) -> None:
        self.assertEqual(self.store.authenticate("ann", "nope", IP).status, "wrong")
        self.assertEqual(self.store.authenticate("nobody", ANN_PW, IP).status, "wrong")
        result = self.store.authenticate(" Ann ", ANN_PW, IP)
        self.assertEqual(result.status, "ok")
        assert result.account is not None
        self.assertTrue(result.account.must_change)
        self.assertEqual(result.account.username, "ann")

    def test_five_wrong_lock_then_lift_by_time(self) -> None:
        seen = [self.store.authenticate("ann", "nope", IP).status for _ in range(5)]
        self.assertEqual(seen, ["wrong"] * 4 + ["locked"])
        self.assertEqual(self.store.authenticate("ann", ANN_PW, IP).status, "locked")
        self.assertEqual(self.store.authenticate("boss", BOSS_PW, IP).status, "ok")
        self.assertTrue(next(a for a in self.store.accounts() if a.username == "ann").locked_until)
        self.clock.now += 15 * 60 + 1
        self.assertEqual(self.store.authenticate("ann", ANN_PW, IP).status, "ok")

    def test_fifth_attempt_may_be_right(self) -> None:
        for _ in range(4):
            self.store.authenticate("ann", "nope", IP)
        self.assertEqual(self.store.authenticate("ann", ANN_PW, IP).status, "ok")
        self.assertEqual(self.store.authenticate("ann", ANN_PW, IP).status, "ok")

    def test_unknown_name_locks_the_same_way(self) -> None:
        seen = [self.store.authenticate("ghost", "nope", IP).status for _ in range(6)]
        self.assertEqual(seen, ["wrong"] * 4 + ["locked"] * 2)

    def test_address_pause_spares_other_addresses(self) -> None:
        for n in range(20):
            self.store.authenticate(f"ghost{n}", "nope", IP)
        self.assertEqual(self.store.authenticate("boss", BOSS_PW, IP).status, "paused")
        self.assertEqual(self.store.authenticate("boss", BOSS_PW, "192.0.2.11").status, "ok")
        self.assertTrue(self.store.unlock(address=IP, actor="boss"))
        self.assertEqual(self.store.authenticate("boss", BOSS_PW, IP).status, "ok")

    def test_twentieth_attempt_from_an_address_may_be_right(self) -> None:
        for n in range(19):
            self.store.authenticate(f"ghost{n}", "nope", IP)
        self.assertEqual(self.store.authenticate("boss", BOSS_PW, IP).status, "ok")
        self.assertEqual(self.store.authenticate("boss", BOSS_PW, IP).status, "ok")

    def test_parallel_guesses_cannot_pass_the_limit(self) -> None:
        checked: list[str] = []
        real = passwords.verify_password

        def count(password: str, stored: str | None) -> bool:
            checked.append(password)
            return real(password, stored)

        with mock.patch("aion.auth.store.verify_password", count):
            threads = [
                threading.Thread(target=self.store.authenticate, args=("ann", f"guess-{n}", IP)) for n in range(15)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(checked), 5)

    def test_disabled_and_radius_accounts_are_refused(self) -> None:
        self.store.update_account("ann", enabled=False, actor="boss")
        self.assertEqual(self.store.authenticate("ann", ANN_PW, IP).status, "wrong")
        self.store.create_account("rad", password=ANN_PW, source="radius", actor="boss")
        self.assertEqual(self.store.authenticate("rad", ANN_PW, IP).status, "wrong")


class SessionTests(Base):
    def test_token_is_not_stored(self) -> None:
        token = self.store.open_session("ann", IP)
        self.assertNotIn(token.encode(), self.db.read_bytes())
        session = self.store.session(token)
        assert session is not None
        self.assertEqual((session.account.username, session.stage), ("ann", "full"))
        for bad in (None, "", token + "x", "²"):
            self.assertIsNone(self.store.session(bad))

    def test_idle_and_absolute_limits(self) -> None:
        for user in ("ann", "boss"):
            token = self.store.open_session(user, IP)
            self.clock.now += 2 * 3600 + 1
            self.assertIsNone(self.store.session(token), user)
        token = self.store.open_session("boss", IP)
        for _ in range(7):
            self.clock.now += 3600
            self.assertIsNotNone(self.store.session(token))
        self.clock.now += 3601
        self.assertIsNone(self.store.session(token))

    def refreshed(self, token: str, hours: float, *, acts: bool = False) -> float:
        """An open page asks every five minutes. How many hours the session lasts, at most ``hours``."""
        start = self.clock.now
        while self.clock.now - start < hours * 3600:
            self.clock.now += 300
            if self.store.session(token, 0 if acts else self.clock.now - start) is None:
                break
        return (self.clock.now - start) / 3600

    def test_an_open_page_of_a_viewer_stays(self) -> None:
        """LAN-235: a wall screen, over 2 hours, over 8 hours and into the days after."""
        token = self.store.open_session("ann", IP)
        for hours in (2.5, 6, 20, 72):
            self.assertGreaterEqual(self.refreshed(token, hours), hours)
            # Somebody else signing in clears the ended sessions, not this one, and it is counted as one.
            self.store.open_session("boss", IP)
            self.assertEqual({a.username: a.sessions for a in self.store.accounts()}["ann"], 1)
        self.clock.now += 2 * 3600 - 60
        self.assertIsNotNone(self.store.session(token))
        self.clock.now += 2 * 3600 + 60  # the page was closed
        self.assertIsNone(self.store.session(token))
        self.assertEqual({a.username: a.sessions for a in self.store.accounts()}["ann"], 0)

    def test_an_open_page_of_an_administrator_ends(self) -> None:
        for hours, acts, lasts in ((24, False, 2), (24, True, 8)):
            token = self.store.open_session("boss", IP)
            self.assertAlmostEqual(self.refreshed(token, hours, acts=acts), lasts, delta=0.1)

    def test_a_viewer_kept_at_aaa_has_the_absolute_limit(self) -> None:
        self.store.create_account("rad", password=None, source="radius", actor="boss")
        self.assertAlmostEqual(self.refreshed(self.store.open_session("rad", IP), 24, acts=True), 8, delta=0.1)

    def test_what_the_page_says_never_makes_a_session_longer(self) -> None:
        for idle in (0, -1, -1e9, 60, 7199, 1e12, float("inf")):
            with self.subTest(idle=idle):
                token = self.store.open_session("boss", IP)
                self.clock.now += 3600
                self.assertIsNotNone(self.store.session(token, idle))
                self.clock.now += 2 * 3600 + 1
                self.assertIsNone(self.store.session(token), "no more than two hours after the request")
                token = self.store.open_session("boss", IP)
                self.clock.now += 3600
                self.assertIsNotNone(self.store.session(token))
                self.assertIsNotNone(self.store.session(token, idle), "and it takes nothing back")
                self.clock.now += 2 * 3600 - 60
                self.assertIsNotNone(self.store.session(token))
        # Half an hour ago is half an hour ago.
        token = self.store.open_session("boss", IP)
        self.clock.now += 3600
        self.assertIsNotNone(self.store.session(token, 1800))
        self.clock.now += 5300
        self.assertIsNotNone(self.store.session(token, 1e9))
        self.clock.now += 200
        self.assertIsNone(self.store.session(token))

    def test_unfinished_sign_in_of_an_open_page_is_short(self) -> None:
        for stage in ("totp", "change"):
            self.assertLess(self.refreshed(self.store.open_session("ann", IP, stage), 1), 0.3)

    def test_unfinished_sign_in_is_short(self) -> None:
        token = self.store.open_session("ann", IP, "totp")
        self.assertNotIn("login_ok", self.kinds())
        self.clock.now += 601
        self.assertIsNone(self.store.session(token))

    def test_changes_take_effect_at_once(self) -> None:
        steps = (
            lambda: self.store.update_account("ann", enabled=False, actor="boss"),
            lambda: self.store.update_account("ann", role="admin", actor="boss"),
            lambda: self.store.reset_password("ann", "another-pass-5", actor="boss"),
            lambda: self.store.change_password("ann", "third-pass-5x"),
            lambda: self.store.reset_totp("ann", actor="boss"),
            lambda: self.store.kick("ann", actor="boss"),
        )
        for step in steps:
            self.store.update_account("ann", enabled=True, role="viewer", actor="boss")
            token = self.store.open_session("ann", IP)
            self.refreshed(token, 26)  # the page of a wall screen, open for a day
            boss = self.store.open_session("boss", IP)
            self.assertIsNotNone(self.store.session(token))
            step()
            self.assertIsNone(self.store.session(token))
            self.assertIsNotNone(self.store.session(boss), "others stay signed in")

    def test_question_switch_needs_no_new_sign_in(self) -> None:
        token = self.store.open_session("ann", IP)
        self.store.update_account("ann", can_ask=True, actor="boss")
        session = self.store.session(token)
        self.assertTrue(session is not None and session.account.can_ask)

    def test_deleted_account_has_no_session(self) -> None:
        token = self.store.open_session("ann", IP)
        self.store.delete_account("ann", actor="boss")
        self.store.create_account("ann", password=ANN_PW, actor="boss")
        self.assertIsNone(self.store.session(token))

    def test_change_password(self) -> None:
        with self.refused("password_same"):
            self.store.change_password("ann", ANN_PW)
        with self.refused("password_short"):
            self.store.change_password("ann", "short")
        self.assertTrue(self.store.change_password("ann", "brand-new-pass-1"))
        result = self.store.authenticate("ann", "brand-new-pass-1", IP)
        self.assertFalse(result.account is None or result.account.must_change)


class AuditTests(Base):
    def test_no_secret_and_no_unknown_name(self) -> None:
        self.store.authenticate(ANN_PW, "x", IP)  # the password typed into the name field
        self.store.authenticate("ann", "wrong-secret-1", IP)
        self.store.reset_password("ann", "another-pass-5", actor="boss", ip=IP)
        rows = self.store.read_audit()
        text = repr(rows)
        for secret in (ANN_PW, BOSS_PW, "wrong-secret-1", "another-pass-5"):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret.encode(), self.db.read_bytes())
        self.assertIn(UNKNOWN, [row["target"] for row in rows])

    def test_filters_and_paging(self) -> None:
        self.store.close_session(self.store.open_session("ann", IP), IP)
        self.assertEqual([r["kind"] for r in self.store.read_audit(user="ANN")][:2], ["logout", "login_ok"])
        self.assertEqual(len(self.store.read_audit(kind="logout")), 1)
        first = self.store.read_audit(limit=1)[0]
        self.assertLess(self.store.read_audit(before=first["id"], limit=1)[0]["id"], first["id"])

    def test_kept_for_180_days(self) -> None:
        self.clock.now += 181 * 86400
        self.store.audit("export", actor="boss", target="x")
        self.assertEqual(self.kinds(), ["export"])


class FileTests(Base):
    def test_missing_or_foreign_file_is_refused(self) -> None:
        with self.refused("no_database"):
            Store(self.db.parent / "other.db")
        junk = self.db.parent / "junk.db"
        junk.write_bytes(b"not a database, just some text" * 50)
        with self.refused("bad_database"):
            Store(junk)
        empty = self.db.parent / "empty.db"
        sqlite3.connect(empty).close()
        empty.touch()
        with self.refused("bad_database"):
            Store(empty)

    @unittest.skipIf(sys.platform == "win32", "Windows uses the folder's ACL")
    def test_only_the_owner_reads_it(self) -> None:
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)


class CliTests(Base):
    def run_cli(self, *argv: str, typed: list[str] | None = None, db: Path | None = None) -> tuple[int, str]:
        out = io.StringIO()
        stdin = mock.Mock(isatty=lambda: typed is not None)
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
            mock.patch("getpass.getpass", side_effect=typed or []),
            mock.patch.object(sys, "stdin", stdin),
        ):
            code = cli.main(["--db", str(db or self.db), *argv])
        return code, out.getvalue()

    def test_first_administrator(self) -> None:
        db = self.db.parent / "new" / "auth.db"
        self.assertEqual(self.run_cli("init-admin", "root1", typed=["short", "short"], db=db)[0], 2)
        self.assertFalse(db.exists())
        self.assertEqual(self.run_cli("init-admin", "root1", typed=[BOSS_PW, ANN_PW], db=db)[0], 2)
        self.assertEqual(self.run_cli("init-admin", "root1", db=db)[0], 2)  # no terminal: no password from a pipe
        code, text = self.run_cli("init-admin", "root1", typed=[BOSS_PW, BOSS_PW], db=db)
        self.assertEqual(code, 0, text)
        self.assertNotIn(BOSS_PW, text)
        result = Store(db).authenticate("root1", BOSS_PW, IP)
        self.assertTrue(result.account is not None and result.account.role == "admin")
        code, text = self.run_cli("init-admin", "root2", typed=[BOSS_PW, BOSS_PW], db=db)
        self.assertEqual(code, 2)
        self.assertIn("already exist", text)

    def test_recovery(self) -> None:
        store = Store(self.db)  # real clock, as the command line uses
        for _ in range(5):
            store.authenticate("boss", "nope", IP)
        self.assertEqual(self.run_cli("unlock", "--user", "boss")[0], 0)
        self.assertEqual(store.authenticate("boss", BOSS_PW, IP).status, "ok")
        self.assertEqual(self.run_cli("reset-password", "boss", typed=["fresh-start-22"] * 2)[0], 0)
        self.assertEqual(store.authenticate("boss", "fresh-start-22", IP).status, "ok")
        self.assertEqual(self.run_cli("reset-totp", "boss")[0], 0)
        self.assertEqual(self.run_cli("reset-totp", "ghost")[0], 2)
        self.assertEqual(self.run_cli("unlock", "--ip", "not-an-ip")[0], 2)

    def test_list_and_audit(self) -> None:
        code, text = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertIn("boss", text)
        code, text = self.run_cli("audit", "--user", "ann")
        self.assertIn("account_created", text)


if __name__ == "__main__":
    unittest.main()
