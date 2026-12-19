"""Gaps left by the earlier sign-in tests: password hashes, the second-factor switch, who loses downloads.

The same gaps behind nginx with the real cockpit API are in ``test_lan218_web_stack.py``.
"""

from __future__ import annotations

import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

_TESTS = Path(__file__).resolve().parent
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

import test_lan215_auth_service as base  # noqa: E402

from aion.auth import passwords, totp  # noqa: E402
from aion.cockpit import api as cockpit  # noqa: E402

SRC = _TESTS.parent / "src"
# Before Python 3.14 ``hashlib.scrypt`` raises TypeError, not ValueError, for a negative cost.
_fails_before_314 = unittest.expectedFailure if sys.version_info < (3, 14) else (lambda test: test)


class _Cheap(unittest.TestCase):
    """Low scrypt cost; the real one is checked in ``test_lan214_auth_core``."""

    def setUp(self) -> None:
        patcher = mock.patch.multiple(passwords, _N=16, _P=1)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.stored = passwords.hash_password(base.ANN_PW)


class HashTests(_Cheap):
    def test_same_password_two_salts_two_hashes(self) -> None:
        other = passwords.hash_password(base.ANN_PW)
        salt, digest = self.stored.split("$")[4:]
        other_salt, other_digest = other.split("$")[4:]
        self.assertEqual(len(salt), 32)  # 16 random bytes
        self.assertNotEqual(salt, other_salt)
        self.assertNotEqual(digest, other_digest)
        self.assertTrue(passwords.verify_password(base.ANN_PW, self.stored))
        self.assertTrue(passwords.verify_password(base.ANN_PW, other))

    def test_empty_password_does_not_open_a_real_hash(self) -> None:
        self.assertFalse(passwords.verify_password("", self.stored))
        self.assertEqual(passwords.problem(""), "short")

    def test_tampered_hash_is_refused(self) -> None:
        scheme, n, r, p, salt, digest = self.stored.split("$")
        flipped = ("0" if digest[0] != "0" else "1") + digest[1:]
        for fields in (
            (scheme, n, r, p, salt, flipped),
            (scheme, n, r, p, salt, digest[:-2]),
            (scheme, n, r, p, salt, ""),
            (scheme, n, r, p, "", digest),
            (scheme, "15", r, p, salt, digest),  # not a power of two
            (scheme, str(2**20), r, p, salt, digest),  # over the memory ceiling
            (scheme, n, r, p, salt),
            (scheme, n, r, p, salt, digest, "extra"),
        ):
            with self.subTest(fields=fields):
                self.assertFalse(passwords.verify_password(base.ANN_PW, "$".join(fields)))

    # Known bug up to Python 3.13: the TypeError is not caught. Production and CI run 3.11.
    @_fails_before_314
    def test_negative_cost_is_refused(self) -> None:
        scheme, _, r, p, salt, digest = self.stored.split("$")
        self.assertFalse(passwords.verify_password(base.ANN_PW, "$".join((scheme, "-16", r, p, salt, digest))))

    # Known bug: ``hmac.compare_digest`` raises TypeError for non-ASCII text and only ValueError is caught.
    @unittest.expectedFailure
    def test_non_ascii_digest_is_refused(self) -> None:
        self.assertFalse(passwords.verify_password(base.ANN_PW, self.stored[:-1] + "é"))

    # Known bug: a cost too large for C raises TypeError (OverflowError from 3.14); only ValueError is caught.
    @unittest.expectedFailure
    def test_oversized_cost_is_refused(self) -> None:
        scheme, _, r, p, salt, digest = self.stored.split("$")
        damaged = "$".join((scheme, str(2**70), r, p, salt, digest))
        self.assertFalse(passwords.verify_password(base.ANN_PW, damaged))


class SignInTests(base.ServiceCase):
    def refused(self, form: dict[str, str]) -> None:
        code, headers, _ = self.call("POST", "/_gate/login", form)
        self.assertEqual((code, self.cookie(headers)), (401, ""))

    def test_empty_or_missing_password(self) -> None:
        self.refused({"username": "ann", "password": ""})
        self.refused({"username": "ann"})

    def test_damaged_stored_hash_lets_nobody_in(self) -> None:
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE accounts SET password_hash = substr(password_hash, 1, 20) WHERE username = 'ann'")
        self.refused({"username": "ann", "password": base.ANN_PW})


class SecondFactorTests(base.ServiceCase):
    def turn_on(self, user: str) -> str:
        secret = self.store.pending_totp(user)
        self.assertTrue(self.store.confirm_totp(user, totp.code_at(secret, self.step())))
        self.now += 300  # past the code used here: what follows is not refused as a replay
        return secret

    def step(self) -> int:
        return int(self.now) // totp.STEP_S

    def test_a_secret_shown_but_not_confirmed_leaves_it_off(self) -> None:
        self.store.pending_totp("ann")
        cookie, where = self.sign_in("ann", base.ANN_PW)
        self.assertEqual((where, self.check("auth", cookie)), ("/", 204))

    def test_missing_wrong_expired_and_early_codes(self) -> None:
        secret = self.turn_on("ann")
        step = self.step()
        near = {totp.code_at(secret, step + drift) for drift in (-1, 0, 1)}
        wrong = next(code for code in ("000000", "111111", "222222", "333333") if code not in near)
        for name, form in (
            ("missing", {"other": "1"}),
            ("empty", {"code": ""}),
            ("wrong", {"code": wrong}),
            ("expired", {"code": totp.code_at(secret, step - 2)}),
            ("too early", {"code": totp.code_at(secret, step + 2)}),
        ):
            with self.subTest(name):
                self.store.unlock(username="ann", actor="t")  # one more try than the lock allows
                cookie, _ = self.sign_in("ann", base.ANN_PW)
                code, headers, _ = self.call("POST", "/_gate/totp", form, cookie)
                self.assertEqual((code, self.cookie(headers)), (401, ""))
                self.assertEqual(self.check("auth", cookie), 401)
        cookie, _ = self.sign_in("ann", base.ANN_PW)
        code, headers, _ = self.call("POST", "/_gate/totp", {"code": totp.code_at(secret, step)}, cookie)
        self.assertEqual((code, self.check("auth", self.cookie(headers))), (303, 204))

    def test_an_administrator_downloads_nothing_before_the_code(self) -> None:
        self.turn_on("boss")
        cookie, _ = self.sign_in("boss", base.BOSS_PW)
        self.assertEqual(self.check("auth-export", cookie), 401)


class DownloadRightTests(base.ServiceCase):
    """What ends an administrator's right to download. nginx asks this for every ``/export/`` address."""

    def setUp(self) -> None:
        super().setUp()
        self.store.create_account("cat", password=base.NEW_PW, role="admin", must_change=False, actor="boss")
        self.cat = self.sign_in("cat", base.NEW_PW)[0]
        self.assertEqual(self.check("auth-export", self.cat), 204)

    def test_made_read_only(self) -> None:
        self.store.update_account("cat", role="viewer", actor="boss")
        self.assertEqual(self.check("auth-export", self.cat), 401)
        self.assertEqual(self.check("auth-export", self.sign_in("cat", base.NEW_PW)[0]), 403)

    def test_disabled(self) -> None:
        self.store.update_account("cat", enabled=False, actor="boss")
        self.assertEqual(self.check("auth-export", self.cat), 401)

    def test_signed_out(self) -> None:
        self.call("POST", "/_gate/logout", cookie=self.cat)
        self.assertEqual(self.check("auth-export", self.cat), 401)

    def test_idle_too_long(self) -> None:
        self.now += 2 * 3600 + 1
        self.assertEqual(self.check("auth-export", self.cat), 401)

    def test_a_claimed_name_changes_nothing(self) -> None:
        ann, _ = self.sign_in("ann", base.ANN_PW)
        self.assertEqual(self.check("auth-export", ann, X_Aion_User="boss"), 403)
        self.assertEqual(self.check("auth-export", "forged-token", X_Aion_User="boss"), 401)


class EntryPointTests(unittest.TestCase):
    """A new way to hand out files must come with its own read-only test: these fail until it is listed."""

    def test_only_the_cockpit_api_sends_attachments(self) -> None:
        found = [
            path.relative_to(SRC).as_posix()
            for path in SRC.rglob("*.py")
            if "content-disposition" in path.read_text(encoding="utf-8").lower()
        ]
        self.assertEqual(found, ["aion/cockpit/api.py"])

    def test_the_known_export_files(self) -> None:
        self.assertEqual(set(cockpit._EXPORT_TYPES), {"daily_inspection.html", "registration.xlsx"})
        self.assertEqual(cockpit._BACKUP_EXPORT_PREFIX, "/export/backup/")


if __name__ == "__main__":
    unittest.main()
