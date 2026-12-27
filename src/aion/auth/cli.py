"""Accounts from the command line of the machine itself: the first administrator and recovery (LAN-214).

Passwords are typed at a prompt, never taken from an argument, a pipe or a file.
"""

from __future__ import annotations

import argparse
import getpass
import ipaddress
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from aion.auth import radius
from aion.auth.store import AUDIT_KINDS, AuthError, Store

DEFAULT_DB = Path(r"C:\ProgramData\aion-auth\auth.db") if os.name == "nt" else Path("/var/lib/aion-auth/auth.db")
ACTOR = "(command line)"

MESSAGES = {
    "no_database": "no account file yet: run init-admin first",
    "bad_database": "the account file is damaged or from another version",
    "already_set_up": "accounts already exist; use reset-password or unlock instead",
    "unknown_account": "no such account",
    "bad_username": "user name: 2-32 letters, digits, dot, dash or underscore; starts with a letter or digit",
    "bad_display_name": "display name: 1-32 printable characters",
    "password_short": "the password needs at least 12 characters",
    "password_long": "the password is too long (128 at most)",
    "password_simple": "the password repeats too few different characters",
    "password_username": "the password must not contain the user name",
    "password_mismatch": "the two passwords differ",
    "no_terminal": "run this in an interactive terminal: the password is typed at a prompt",
    "radius_not_set": "RADIUS is not set up: run radius-set and radius-secret first",
    "radius_no_secret": "the shared secret must not be empty",
    "radius_test_failed": "the test sign-in did not succeed; nothing was switched on",
}


def _ask_password() -> str:
    if not sys.stdin.isatty():
        raise AuthError("no_terminal")
    return _twice("New password: ")


def _twice(prompt: str) -> str:
    first = getpass.getpass(prompt)
    if first != getpass.getpass("Repeat: "):
        raise AuthError("password_mismatch")
    return first


def _when(at: float | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at)) if at else "-"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="manage_accounts.py",
        description="Cockpit accounts: first administrator and recovery. Daily management is in the cockpit.",
        epilog="Exit codes: 0 = done; 2 = refused or invalid arguments.",
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"account file (default {DEFAULT_DB})")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init-admin", help="create the first administrator (only while there is no account)")
    p.add_argument("username")
    p.add_argument("--name", default="", help="display name")
    p = sub.add_parser("reset-password", help="set a new password, lift the lock, sign the person out")
    p.add_argument("username")
    p = sub.add_parser("unlock", help="lift the lock of an account or a network address")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--user", default="")
    group.add_argument("--ip", default="")
    p = sub.add_parser("reset-totp", help="remove the second factor (lost phone); signs the person out")
    p.add_argument("username")
    sub.add_parser("list", help="accounts, switches, locks and live sessions")
    p = sub.add_parser("audit", help="newest audit rows")
    p.add_argument("--user", default="")
    p.add_argument("--kind", default="", choices=("", *AUDIT_KINDS))
    p.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("radius-set", help="RADIUS servers; leaves RADIUS switched off")
    p.add_argument("--server", action="append", required=True, help="address; repeat for a second server")
    p.add_argument("--port", type=int, default=1812)
    p.add_argument("--timeout", type=float, default=3.0, help="seconds to wait for one reply")
    p.add_argument("--nas-id", default="yexun", help="NAS-Identifier sent to the server")
    p.add_argument(
        "--allow-unsigned-reply",
        action="store_true",
        help="accept replies without Message-Authenticator (they can be forged; only if the server cannot send it)",
    )
    sub.add_parser("radius-secret", help="type the shared secret; leaves RADIUS switched off")
    p = sub.add_parser("radius-test", help="one test sign-in with a RADIUS user; changes nothing")
    p.add_argument("username")
    p = sub.add_parser("radius-on", help="test sign-in, and switch RADIUS on if it succeeds")
    p.add_argument("username")
    sub.add_parser("radius-off", help="switch RADIUS off; its accounts cannot sign in until made local")
    sub.add_parser("radius-show", help="settings, without the secret")
    return parser


def _init_admin(args: argparse.Namespace) -> str:
    password = _ask_password()
    existed = args.db.exists()
    try:
        Store(args.db, create=True).create_account(
            args.username,
            password=password,
            role="admin",
            display_name=args.name,
            must_change=False,
            actor=ACTOR,
            first=True,
        )
    except AuthError:
        if not existed:  # leave nothing half made behind
            args.db.unlink(missing_ok=True)
            Path(f"{args.db}-wal").unlink(missing_ok=True)
            Path(f"{args.db}-shm").unlink(missing_ok=True)
        raise
    return f"administrator {args.username} created in {args.db}"


def _reset_password(args: argparse.Namespace) -> str:
    store = Store(args.db)
    store.reset_password(args.username, _ask_password(), must_change=False, actor=ACTOR)
    return f"password of {args.username} set; signed out everywhere"


def _unlock(args: argparse.Namespace) -> str:
    address = str(ipaddress.ip_address(args.ip)) if args.ip else ""
    found = Store(args.db).unlock(username=args.user, address=address, actor=ACTOR)
    return "unlocked" if found else "nothing was locked"


def _reset_totp(args: argparse.Namespace) -> str:
    Store(args.db).reset_totp(args.username, actor=ACTOR)
    return f"second factor of {args.username} removed"


def _list(args: argparse.Namespace) -> str:
    for a in Store(args.db).accounts():
        flags = [a.role, a.source, "enabled" if a.enabled else "DISABLED"]
        flags += [word for word, on in (("ask", a.can_ask), ("totp", a.totp_on), ("must-change", a.must_change)) if on]
        if a.locked_until:
            flags.append(f"LOCKED until {_when(a.locked_until)}")
        print(f"{a.username:<20} {' '.join(flags)}  last={_when(a.last_login_at)} sessions={a.sessions}")
    return "listed"


def _audit(args: argparse.Namespace) -> str:
    for row in Store(args.db).read_audit(user=args.user, kind=args.kind, limit=args.limit):
        print(
            f"{_when(row['at'])} {row['kind']:<16} actor={row['actor'] or '-'} target={row['target'] or '-'}"
            f" ip={row['ip'] or '-'} {row['detail'] or ''}".rstrip()
        )
    return "listed"


RADIUS_NOTES = {
    "timeout": "no reply: wrong address or port, a firewall, or the server does not know this machine (or its secret)",
    "unreachable": "no route, or nothing listens on that port",
    "bad_authenticator": "a reply came but does not check out: the shared secret differs",
    "unsigned": "a reply came without Message-Authenticator: turn it on at the server",
    "malformed": "a reply came that is not RADIUS",
    "no_secret": "no shared secret yet: run radius-secret",
    "challenge": "the server asks for a further step, which is not supported",
    "not_sent": "empty or too long password, nothing was sent",
}


def _radius_settings(args: argparse.Namespace) -> radius.Settings:
    settings = radius.load_settings(args.db.parent)
    if settings is None:
        raise AuthError("radius_not_set")
    return settings


def _radius_set(args: argparse.Namespace) -> str:
    Store(args.db)  # the folder is the one of an existing account file
    settings = radius.Settings(
        servers=tuple(args.server),
        port=args.port,
        timeout_s=args.timeout,
        nas_id=args.nas_id,
        require_signed_reply=not args.allow_unsigned_reply,
    )
    radius.save_settings(args.db.parent, settings)
    return "saved, RADIUS is off; next: radius-secret, then radius-on <user>"


def _radius_secret(args: argparse.Namespace) -> str:
    settings = _radius_settings(args)
    if not sys.stdin.isatty():
        raise AuthError("no_terminal")
    secret = _twice("Shared secret: ")
    if not secret:
        raise AuthError("radius_no_secret")
    if len(secret) < 16:
        print("[warn] shorter than 16 characters: easy to guess from captured traffic", file=sys.stderr)
    radius.save_settings(args.db.parent, replace(settings, enabled=False))
    radius.save_secret(args.db.parent, secret)
    return "shared secret saved, RADIUS is off; next: radius-on <user>"


def _radius_try(args: argparse.Namespace) -> bool:
    settings = _radius_settings(args)
    if not sys.stdin.isatty():
        raise AuthError("no_terminal")
    password = getpass.getpass(f"RADIUS password of {args.username}: ")
    outcome = radius.ask(settings, radius.load_secret(args.db.parent), args.username, password)
    print(f"[{'ok' if outcome.status == 'accept' else 'warn'}] server says: {outcome.status}")
    if outcome.note:
        print(f"       {RADIUS_NOTES.get(outcome.note, outcome.note)}")
    return outcome.status == "accept"


def _radius_test(args: argparse.Namespace) -> str:
    if not _radius_try(args):
        raise AuthError("radius_test_failed")
    return "test sign-in succeeded; nothing was changed"


def _radius_on(args: argparse.Namespace) -> str:
    Store(args.db)
    if not _radius_try(args):
        raise AuthError("radius_test_failed")
    radius.save_settings(args.db.parent, replace(_radius_settings(args), enabled=True))
    return "RADIUS is on for accounts whose source is radius"


def _radius_off(args: argparse.Namespace) -> str:
    radius.save_settings(args.db.parent, replace(_radius_settings(args), enabled=False))
    return "RADIUS is off"


def _radius_show(args: argparse.Namespace) -> str:
    s = _radius_settings(args)
    print(f"servers={','.join(s.servers)} port={s.port} timeout={s.timeout_s}s tries={s.tries} nas-id={s.nas_id}")
    print(f"signed replies required={s.require_signed_reply} secret set={bool(radius.load_secret(args.db.parent))}")
    return f"RADIUS is {'on' if s.enabled else 'off'}"


_COMMANDS: dict[str, Callable[[argparse.Namespace], str]] = {
    "init-admin": _init_admin,
    "reset-password": _reset_password,
    "unlock": _unlock,
    "reset-totp": _reset_totp,
    "list": _list,
    "audit": _audit,
    "radius-set": _radius_set,
    "radius-secret": _radius_secret,
    "radius-test": _radius_test,
    "radius-on": _radius_on,
    "radius-off": _radius_off,
    "radius-show": _radius_show,
}


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0) if exc.code in (0, 2) else 2
    try:
        print(f"[ok] {_COMMANDS[args.cmd](args)}")
        return 0
    except AuthError as exc:
        print(f"[error] {MESSAGES.get(str(exc), str(exc))}", file=sys.stderr)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"[error] {exc}", file=sys.stderr)
    return 2
