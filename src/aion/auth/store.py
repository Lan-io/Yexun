"""Accounts, sessions, lockout and audit in one SQLite file (LAN-214).

Every call opens its own short connection, so the threaded sign-in service and the command
line can work on the same file. Rules that must hold together run in one write transaction.

* A wrong attempt is counted before the password is checked: parallel guesses cannot get past
  the limit. Unknown names are counted the same way, so a lock does not tell which names exist.
* Only the SHA-256 of a session token is stored.
* At least one enabled local administrator with a password always remains.
* The audit never holds a password, code or secret, nor the text typed as an unknown name
  (people type their password there by mistake).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aion.auth import totp
from aion.auth.passwords import hash_password, problem, verify_password
from aion.auth.radius import Outcome

ROLES = ("viewer", "admin")
SOURCES = ("local", "radius")
STAGES = ("full", "totp", "change")  # only "full" opens the cockpit
USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,31}")
MAX_DISPLAY_NAME = 32
UNKNOWN = "(unknown)"
SEEN_EVERY_S = 60  # how often a session's last activity is written
# LAN-235: a wall screen of a viewer stays signed in as long as its page keeps asking. Everybody else has the
# absolute limit as well, RADIUS viewers too: a password withdrawn there reaches nobody here before the next sign-in.
_STAYS = "a.role = 'viewer' AND a.source = 'local' AND s.stage = 'full'"
_LIVE = f"s.seen_at > :idle AND (s.expires_at > :now OR ({_STAYS}))"

AUDIT_KINDS = (
    "login_ok",
    "login_fail",
    "login_locked",
    "address_paused",
    "backup_password",
    "logout",
    "kicked",
    "account_created",
    "account_updated",
    "account_deleted",
    "password_reset",
    "password_changed",
    "totp_on",
    "totp_reset",
    "unlocked",
    "export",
    "export_denied",
    "ask",
    "hold_created",
    "hold_updated",
    "hold_restored",
    "assist_run",
)

_SCHEMA = """
CREATE TABLE accounts (
    username TEXT PRIMARY KEY COLLATE NOCASE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('viewer', 'admin')),
    source TEXT NOT NULL CHECK (source IN ('local', 'radius')),
    can_ask INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    password_hash TEXT,
    must_change INTEGER NOT NULL DEFAULT 0,
    totp_secret TEXT,
    totp_pending TEXT,
    totp_last_step INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    last_login_at REAL
);
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL COLLATE NOCASE REFERENCES accounts(username) ON DELETE CASCADE,
    stage TEXT NOT NULL CHECK (stage IN ('full', 'totp', 'change')),
    ip TEXT NOT NULL,
    created_at REAL NOT NULL,
    seen_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX sessions_user ON sessions(username);
CREATE TABLE attempts (id INTEGER PRIMARY KEY, scope TEXT NOT NULL, key TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX attempts_key ON attempts(scope, key);
CREATE TABLE locks (scope TEXT NOT NULL, key TEXT NOT NULL, until REAL NOT NULL, PRIMARY KEY (scope, key));
CREATE TABLE audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    actor TEXT NOT NULL,
    target TEXT NOT NULL,
    ip TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX audit_at ON audit(at);
PRAGMA user_version = 1;
"""
SCHEMA_VERSION = 1


class AuthError(Exception):
    """``args[0]`` is a short code: ``last_admin``, ``exists``, ``unknown_account``, ``bad_username`` ..."""


_BUSY_TIMEOUT_MS = 10_000
_WRITE_RETRIES = 5
_WRITE_RETRY_DELAY_S = 0.05


def _is_busy_error(exc: sqlite3.OperationalError) -> bool:
    msg = str(exc).lower()
    if "database is locked" in msg or "database is busy" in msg:
        return True
    code = getattr(exc, "sqlite_errorcode", None)
    return code in (5, 6, 261, 517)


@dataclass(frozen=True)
class Policy:
    user_max_fails: int = 5
    user_lock_s: int = 15 * 60
    ip_max_fails: int = 20
    ip_lock_s: int = 3600
    fail_window_s: int = 3600
    session_s: int = 8 * 3600
    idle_s: int = 2 * 3600
    pending_s: int = 10 * 60  # second factor or forced password change not finished
    audit_days: int = 180


@dataclass(frozen=True)
class Account:
    username: str
    display_name: str
    role: str
    source: str
    can_ask: bool
    enabled: bool
    has_password: bool
    must_change: bool
    totp_on: bool
    created_at: float
    last_login_at: float | None
    locked_until: float | None = None
    sessions: int = 0

    @property
    def stays(self) -> bool:
        """Whose open page stays signed in past the absolute limit; the same rule as ``_STAYS``."""
        return self.role == "viewer" and self.source == "local"


@dataclass(frozen=True)
class Session:
    id: str
    stage: str
    account: Account


@dataclass(frozen=True)
class LoginResult:
    status: str  # ok | wrong | locked | paused
    account: Account | None = None


def _account(row: sqlite3.Row) -> Account:
    keys = row.keys()
    return Account(
        username=row["username"],
        display_name=row["display_name"],
        role=row["role"],
        source=row["source"],
        can_ask=bool(row["can_ask"]),
        enabled=bool(row["enabled"]),
        has_password=row["password_hash"] is not None,
        must_change=bool(row["must_change"]),
        totp_on=row["totp_secret"] is not None,
        created_at=row["created_at"],
        last_login_at=row["last_login_at"],
        locked_until=row["locked_until"] if "locked_until" in keys else None,
        sessions=row["session_count"] if "session_count" in keys else 0,
    )


def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def _user_key(username: str) -> str:
    # Hashed: an unknown name may be a password typed into the wrong field.
    return hashlib.sha256(username.casefold().encode("utf-8", "surrogatepass")).hexdigest()


def check_username(username: str) -> str:
    if not USERNAME.fullmatch(username):
        raise AuthError("bad_username")
    return username


def check_display_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > MAX_DISPLAY_NAME or not name.isprintable():
        raise AuthError("bad_display_name")
    return name


class Store:
    def __init__(
        self,
        path: Path,
        *,
        policy: Policy | None = None,
        clock: Callable[[], float] = time.time,
        create: bool = False,
        radius: Callable[[str, str], Outcome] | None = None,
    ) -> None:
        self.path = path
        self.policy = policy or Policy()
        self.clock = clock
        self.radius = radius or (lambda username, password: Outcome("off"))
        if not path.exists():
            if not create:
                raise AuthError("no_database")
            path.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
        try:
            with self._connect() as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0 and create:
                    db.executescript("BEGIN IMMEDIATE;" + _SCHEMA + "COMMIT;")
                    db.execute("PRAGMA journal_mode = WAL")
                elif version != SCHEMA_VERSION:
                    raise AuthError("bad_database")
                else:
                    mode = db.execute("PRAGMA journal_mode").fetchone()
                    if mode is None or str(mode[0]).lower() != "wal":
                        db.execute("PRAGMA journal_mode = WAL")
        except sqlite3.DatabaseError as exc:
            raise AuthError("bad_database") from exc

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA synchronous = NORMAL")
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._connect() as db:
            for attempt in range(_WRITE_RETRIES + 1):
                try:
                    db.execute("BEGIN IMMEDIATE")
                    break
                except sqlite3.OperationalError as exc:
                    if not _is_busy_error(exc) or attempt == _WRITE_RETRIES:
                        raise
                    time.sleep(_WRITE_RETRY_DELAY_S * (attempt + 1))
            try:
                yield db
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    # ---------------------------------------------------------------- audit

    def _audit(
        self, db: sqlite3.Connection, kind: str, *, actor: str = "", target: str = "", ip: str = "", **detail: Any
    ) -> None:
        if kind not in AUDIT_KINDS:
            raise ValueError(f"unknown audit kind: {kind}")
        now = self.clock()
        db.execute(
            "INSERT INTO audit (at, kind, actor, target, ip, detail) VALUES (?, ?, ?, ?, ?, ?)",
            (now, kind, actor, target, ip, json.dumps(detail, ensure_ascii=False, sort_keys=True)),
        )
        db.execute("DELETE FROM audit WHERE at < ?", (now - self.policy.audit_days * 86400,))

    def audit(self, kind: str, *, actor: str = "", target: str = "", ip: str = "", **detail: Any) -> None:
        with self._write() as db:
            self._audit(db, kind, actor=actor, target=target, ip=ip, **detail)

    def read_audit(
        self, *, user: str = "", kind: str = "", before: int | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Newest first. ``user`` matches who did it or whom it was done to; ``before`` is an id for paging."""
        where: list[str] = ["1"]
        args: list[Any] = []
        if user:
            where.append("(actor = ? COLLATE NOCASE OR target = ? COLLATE NOCASE)")
            args += [user, user]
        if kind:
            where.append("kind = ?")
            args.append(kind)
        if before is not None:
            where.append("id < ?")
            args.append(before)
        sql = f"SELECT * FROM audit WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?"
        with self._connect() as db:
            rows = db.execute(sql, (*args, max(1, min(limit, 500)))).fetchall()
        return [{**dict(row), "detail": json.loads(row["detail"])} for row in rows]

    # ------------------------------------------------------------- accounts

    def _row(self, db: sqlite3.Connection, username: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM accounts WHERE username = ?", (username,)).fetchone()
        if row is None:
            raise AuthError("unknown_account")
        return row

    def _keep_admin(self, db: sqlite3.Connection) -> None:
        if not db.execute(
            "SELECT 1 FROM accounts WHERE role = 'admin' AND source = 'local' AND enabled = 1"
            " AND password_hash IS NOT NULL"
        ).fetchone():
            raise AuthError("last_admin")

    def _drop_sessions(self, db: sqlite3.Connection, username: str) -> int:
        return db.execute("DELETE FROM sessions WHERE username = ?", (username,)).rowcount

    def accounts(self) -> list[Account]:
        now = self.clock()
        with self._connect() as db:
            rows = db.execute(
                "SELECT a.*, (SELECT COUNT(*) FROM sessions s WHERE s.username = a.username AND s.stage = 'full'"
                f" AND {_LIVE}) AS session_count FROM accounts a ORDER BY a.role, a.username",
                self._limits(now),
            ).fetchall()
            locks = {
                row["key"]: row["until"]
                for row in db.execute("SELECT key, until FROM locks WHERE scope = 'user' AND until > ?", (now,))
            }
        return [_account(_with(row, locked_until=locks.get(_user_key(row["username"])))) for row in rows]

    def create_account(
        self,
        username: str,
        *,
        password: str | None,
        role: str = "viewer",
        source: str = "local",
        display_name: str = "",
        can_ask: bool = False,
        must_change: bool = True,
        actor: str,
        ip: str = "",
        first: bool = False,
    ) -> Account:
        """``first``: only while there is no account at all (the command line's first administrator)."""
        check_username(username)
        name = check_display_name(display_name or username)
        if role not in ROLES or source not in SOURCES:
            raise AuthError("bad_value")
        if password is None and source == "local":
            raise AuthError("password_required")
        hashed = self._hash(password, username) if password is not None else None
        with self._write() as db:
            if first and db.execute("SELECT 1 FROM accounts").fetchone():
                raise AuthError("already_set_up")
            try:
                db.execute(
                    "INSERT INTO accounts (username, display_name, role, source, can_ask, password_hash, must_change,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (username, name, role, source, can_ask, hashed, must_change and source == "local", self.clock()),
                )
            except sqlite3.IntegrityError as exc:
                raise AuthError("exists") from exc
            self._keep_admin(db)
            self._audit(
                db, "account_created", actor=actor, target=username, ip=ip, role=role, source=source, can_ask=can_ask
            )
            return _account(self._row(db, username))

    def _hash(self, password: str, username: str) -> str:
        why = problem(password, username)
        if why:
            raise AuthError(f"password_{why}")
        return hash_password(password)

    def update_account(
        self,
        username: str,
        *,
        role: str | None = None,
        source: str | None = None,
        can_ask: bool | None = None,
        enabled: bool | None = None,
        display_name: str | None = None,
        actor: str,
        ip: str = "",
    ) -> Account:
        if (role is not None and role not in ROLES) or (source is not None and source not in SOURCES):
            raise AuthError("bad_value")
        wanted: dict[str, Any] = {
            "role": role,
            "source": source,
            "can_ask": None if can_ask is None else int(can_ask),
            "enabled": None if enabled is None else int(enabled),
            "display_name": None if display_name is None else check_display_name(display_name),
        }
        with self._write() as db:
            row = self._row(db, username)
            changed = {key: value for key, value in wanted.items() if value is not None and value != row[key]}
            if not changed:
                return _account(row)
            if changed.get("source") == "local" and row["password_hash"] is None:
                raise AuthError("password_required")
            for key, value in changed.items():  # keys come from ``wanted`` above, never from the caller
                db.execute(f"UPDATE accounts SET {key} = ? WHERE username = ?", (value, username))
            self._keep_admin(db)
            if changed.keys() & {"role", "source", "enabled"}:
                self._drop_sessions(db, username)
            self._audit(db, "account_updated", actor=actor, target=row["username"], ip=ip, **changed)
            return _account(self._row(db, username))

    def delete_account(self, username: str, *, actor: str, ip: str = "") -> None:
        with self._write() as db:
            row = self._row(db, username)
            db.execute("DELETE FROM accounts WHERE username = ?", (username,))
            self._keep_admin(db)
            self._audit(db, "account_deleted", actor=actor, target=row["username"], ip=ip)

    def reset_password(
        self, username: str, password: str, *, must_change: bool = True, actor: str, ip: str = ""
    ) -> None:
        """Set by an administrator or the command line: lifts the lock and signs the person out."""
        hashed = self._hash(password, username)
        with self._write() as db:
            row = self._row(db, username)
            db.execute(
                "UPDATE accounts SET password_hash = ?, must_change = ? WHERE username = ?",
                (hashed, must_change and row["source"] == "local", username),
            )
            self._drop_sessions(db, username)
            self._clear(db, "user", _user_key(username))
            self._audit(db, "password_reset", actor=actor, target=row["username"], ip=ip)

    def change_password(self, username: str, new: str, *, ip: str = "") -> bool:
        """By the person, after the caller has checked who it is. Signs out every session of the account.

        ``False``: an administrator reset the password in the meantime.
        """
        with self._connect() as db:
            before = self._row(db, username)["password_hash"]
        if verify_password(new, before):
            raise AuthError("password_same")
        hashed = self._hash(new, username)
        with self._write() as db:
            row = self._row(db, username)
            if row["password_hash"] != before:
                return False
            db.execute(
                "UPDATE accounts SET password_hash = ?, must_change = 0 WHERE username = ?", (hashed, username)
            )
            self._drop_sessions(db, username)
            self._audit(db, "password_changed", actor=row["username"], target=row["username"], ip=ip)
        return True

    def reset_totp(self, username: str, *, actor: str, ip: str = "") -> None:
        with self._write() as db:
            row = self._row(db, username)
            db.execute(
                "UPDATE accounts SET totp_secret = NULL, totp_pending = NULL, totp_last_step = 0 WHERE username = ?",
                (username,),
            )
            self._drop_sessions(db, username)
            self._audit(db, "totp_reset", actor=actor, target=row["username"], ip=ip)

    # -------------------------------------------------------------- sign-in

    @staticmethod
    def _clear(db: sqlite3.Connection, scope: str, key: str) -> int:
        dropped = db.execute("DELETE FROM locks WHERE scope = ? AND key = ?", (scope, key)).rowcount
        return dropped + db.execute("DELETE FROM attempts WHERE scope = ? AND key = ?", (scope, key)).rowcount

    def unlock(self, *, username: str = "", address: str = "", actor: str, ip: str = "") -> bool:
        """Lift the lock on an account or a network address; ``False``: there was nothing to lift."""
        with self._write() as db:
            if username:
                self._row(db, username)
            scope, key = ("user", _user_key(username)) if username else ("ip", address)
            found = self._clear(db, scope, key) > 0
            if found:
                self._audit(db, "unlocked", actor=actor, target=username or address, ip=ip)
            return found

    def _begin(self, username: str, ip: str) -> tuple[str, sqlite3.Row | None, list[int]]:
        """Count the attempt and take the account. Status ``go``, ``locked`` or ``paused``."""
        now, p = self.clock(), self.policy
        rules = (("ip", ip, p.ip_max_fails, p.ip_lock_s), ("user", _user_key(username), p.user_max_fails, p.user_lock_s))
        with self._write() as db:
            row = db.execute("SELECT * FROM accounts WHERE username = ?", (username,)).fetchone()
            who = row["username"] if row else UNKNOWN
            # A lock that has run out gives a fresh start: its attempts go with it.
            db.execute(
                "DELETE FROM attempts WHERE EXISTS (SELECT 1 FROM locks l WHERE l.scope = attempts.scope"
                " AND l.key = attempts.key AND l.until <= ?)",
                (now,),
            )
            db.execute("DELETE FROM locks WHERE until <= ?", (now,))
            db.execute("DELETE FROM attempts WHERE at <= ?", (now - p.fail_window_s,))
            for scope, key, _, _ in rules:
                if db.execute("SELECT 1 FROM locks WHERE scope = ? AND key = ?", (scope, key)).fetchone():
                    return ("paused" if scope == "ip" else "locked"), row, []
            ids: list[int] = []
            for scope, key, most, lock_s in rules:
                done = db.execute("INSERT INTO attempts (scope, key, at) VALUES (?, ?, ?)", (scope, key, now))
                ids.append(int(done.lastrowid or 0))
                count = db.execute("SELECT COUNT(*) FROM attempts WHERE scope = ? AND key = ?", (scope, key)).fetchone()
                if count[0] >= most:
                    # Holds if this attempt turns out wrong; a right password lifts it again below.
                    db.execute("INSERT INTO locks (scope, key, until) VALUES (?, ?, ?)", (scope, key, now + lock_s))
                    self._audit(
                        db, "login_locked" if scope == "user" else "address_paused", target=who, ip=ip, seconds=lock_s
                    )
            return "go", row, ids

    def _undo(self, db: sqlite3.Connection, username: str, ip: str, ids: list[int]) -> None:
        """The attempt was right: take it back, and the lock if only this attempt brought it on."""
        db.executemany("DELETE FROM attempts WHERE id = ?", [(i,) for i in ids])
        p = self.policy
        for scope, key, most in (("ip", ip, p.ip_max_fails), ("user", _user_key(username), p.user_max_fails)):
            count = db.execute("SELECT COUNT(*) FROM attempts WHERE scope = ? AND key = ?", (scope, key)).fetchone()
            if count[0] < most:
                db.execute("DELETE FROM locks WHERE scope = ? AND key = ?", (scope, key))

    def _failed(
        self, db: sqlite3.Connection, username: str, who: str, ip: str, factor: str, **detail: Any
    ) -> LoginResult:
        self._audit(db, "login_fail", target=who, ip=ip, factor=factor, **detail)
        locked = db.execute("SELECT 1 FROM locks WHERE scope = 'user' AND key = ?", (_user_key(username),)).fetchone()
        return LoginResult("locked" if locked else "wrong")

    def authenticate(self, username: str, password: str, ip: str) -> LoginResult:
        """Check the password. No session yet: the caller decides the stage (second factor, password change).

        For a RADIUS account the server decides. Its local password is a backup for one case only: no
        server replied at all. A refusal, a reply that does not check out, or RADIUS switched off is final.
        """
        username = username.strip()[:64]
        status, row, ids = self._begin(username, ip)
        if status != "go":
            return LoginResult(status)
        usable, detail = row is not None and bool(row["enabled"]), {}
        answer = None
        if row is not None and usable and row["source"] == "radius":
            answer = self.radius(row["username"], password)
            detail = {"radius": f"{answer.status} {answer.note}".strip()}
        if answer is not None and answer.status == "accept":
            right = True
        else:
            usable = usable and (answer is None or answer.status == "down")
            right = verify_password(password, row["password_hash"] if row is not None and usable else None)
        with self._write() as db:
            if row is None or not right:
                return self._failed(db, username, row["username"] if row else UNKNOWN, ip, "password", **detail)
            now_row = db.execute("SELECT * FROM accounts WHERE username = ?", (username,)).fetchone()
            same = ("enabled", "password_hash", "source")
            if now_row is None or any(now_row[key] != row[key] for key in same):
                return LoginResult("wrong")  # disabled, reset or switched while the password was being checked
            if answer is not None and answer.status == "down":
                self._audit(db, "backup_password", actor=row["username"], ip=ip, **detail)
            self._undo(db, username, ip, ids)
            if now_row["totp_secret"] is None:
                # With a second factor the count stays until the code is right too. Otherwise somebody who
                # knows the password could sign in again and again for a fresh set of code guesses.
                self._clear(db, "user", _user_key(username))
            return LoginResult("ok", _account(now_row))

    def check_totp(self, username: str, code: str, ip: str) -> LoginResult:
        """Second factor; a wrong code counts like a wrong password and a code works once."""
        status, row, ids = self._begin(username, ip)
        if status != "go" or row is None:
            return LoginResult(status if status != "go" else "wrong")
        with self._write() as db:
            fresh = self._row(db, username)
            step = None
            if fresh["enabled"] and fresh["totp_secret"] is not None:
                step = totp.match(fresh["totp_secret"], code, self.clock(), fresh["totp_last_step"])
            if step is None:
                return self._failed(db, username, fresh["username"], ip, "code")
            db.execute("UPDATE accounts SET totp_last_step = ? WHERE username = ?", (step, username))
            self._undo(db, username, ip, ids)
            self._clear(db, "user", _user_key(username))
            return LoginResult("ok", _account(fresh))

    def pending_totp(self, username: str) -> str:
        """The secret shown while binding an authenticator app; the same one until it is confirmed."""
        with self._write() as db:
            row = self._row(db, username)
            if row["totp_secret"] is not None:
                raise AuthError("totp_already_on")
            if row["totp_pending"] is not None:
                return row["totp_pending"]
            secret = totp.new_secret()
            db.execute("UPDATE accounts SET totp_pending = ? WHERE username = ?", (secret, username))
            return secret

    def confirm_totp(self, username: str, code: str, ip: str = "") -> bool:
        """Turn the second factor on once the app shows the right code."""
        with self._write() as db:
            row = self._row(db, username)
            if row["totp_secret"] is not None:
                raise AuthError("totp_already_on")
            step = totp.match(row["totp_pending"], code, self.clock()) if row["totp_pending"] else None
            if step is None:
                return False
            db.execute(
                "UPDATE accounts SET totp_secret = totp_pending, totp_pending = NULL, totp_last_step = ?"
                " WHERE username = ?",
                (step, username),
            )
            self._audit(db, "totp_on", actor=row["username"], target=row["username"], ip=ip)
            return True

    # ------------------------------------------------------------- sessions

    def open_session(self, username: str, ip: str, stage: str = "full", **detail: Any) -> str:
        """Returns the token for the cookie. A ``full`` session is the sign-in that the audit records."""
        token, now = secrets.token_urlsafe(32), self.clock()
        ttl = self.policy.session_s if stage == "full" else self.policy.pending_s
        with self._write() as db:
            row = self._row(db, username)
            if not row["enabled"]:
                raise AuthError("disabled")
            db.execute(
                "DELETE FROM sessions WHERE id NOT IN"
                f" (SELECT s.id FROM sessions s JOIN accounts a ON a.username = s.username WHERE {_LIVE})",
                self._limits(now),
            )
            db.execute(
                "INSERT INTO sessions (id, username, stage, ip, created_at, seen_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (_token_id(token), row["username"], stage, ip, now, now, now + ttl),
            )
            if stage == "full":
                db.execute("UPDATE accounts SET last_login_at = ? WHERE username = ?", (now, username))
                self._audit(db, "login_ok", actor=row["username"], ip=ip, **detail)
        return token

    def _limits(self, now: float) -> dict[str, float]:
        return {"now": now, "idle": now - self.policy.idle_s}

    def session(self, token: str | None, idle: float = 0) -> Session | None:
        """The live session of a cookie, whatever its stage. Role and switches are read fresh each time.

        ``idle``: seconds since the person last did something, as the page says. It can only shorten a session:
        the last activity is never put later than now, nor back. For a viewer who may stay it does not count.
        """
        if not token:
            return None
        now, key = self.clock(), _token_id(token)
        with self._connect() as db:
            row = db.execute(
                f"SELECT a.*, s.stage, s.seen_at, ({_STAYS}) AS stays"
                " FROM sessions s JOIN accounts a ON a.username = s.username"
                f" WHERE s.id = :id AND a.enabled = 1 AND {_LIVE}",
                {"id": key, **self._limits(now)},
            ).fetchone()
            if row is None:
                return None
            seen = now if row["stays"] else now - max(idle, 0)
            if seen - row["seen_at"] >= SEEN_EVERY_S:
                for attempt in range(_WRITE_RETRIES + 1):
                    try:
                        db.execute(
                            "UPDATE sessions SET seen_at = MAX(seen_at, ?) WHERE id = ? AND seen_at <= ?",
                            (seen, key, seen - SEEN_EVERY_S),
                        )
                        break
                    except sqlite3.OperationalError as exc:
                        if not _is_busy_error(exc) or attempt == _WRITE_RETRIES:
                            raise
                        time.sleep(_WRITE_RETRY_DELAY_S * (attempt + 1))
        return Session(key, row["stage"], _account(row))

    def close_session(self, token: str | None, ip: str = "") -> None:
        if not token:
            return
        with self._write() as db:
            row = db.execute("SELECT username, stage FROM sessions WHERE id = ?", (_token_id(token),)).fetchone()
            if row is not None:
                db.execute("DELETE FROM sessions WHERE id = ?", (_token_id(token),))
                if row["stage"] == "full":
                    self._audit(db, "logout", actor=row["username"], ip=ip)

    def kick(self, username: str, *, actor: str, ip: str = "") -> int:
        with self._write() as db:
            row = self._row(db, username)
            dropped = self._drop_sessions(db, username)
            if dropped:
                self._audit(db, "kicked", actor=actor, target=row["username"], ip=ip, sessions=dropped)
            return dropped


def _with(row: sqlite3.Row, **extra: Any) -> Any:
    return {**dict(row), **extra}
