"""Account management for the cockpit page, as JSON under ``/api/auth/`` (LAN-217).

    GET  me                                   anybody signed in
    GET  accounts | audit?user=&kind=&before=  administrators
    GET  holds                                 administrators (LAN-230)
    POST create | update | delete | reset-password | reset-totp | unlock | kick   administrators
    POST hold-suspend | hold-update | hold-restore   administrators (LAN-230)
    GET  assist-run   POST assist-run-start          administrators (LAN-237, see assist_run.py)

The service checks the session, the role and where a POST comes from before it calls ``answer``.
An administrator cannot lock out or weaken the own account here: the own password is changed on
the sign-in page with the old one, the rest is for another administrator or the command line.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

from aion.auth import radius
from aion.auth.store import AUDIT_KINDS, Account, AuthError, Store

PAGE = 100
FIELDS: dict[str, dict[str, type]] = {
    "create": {
        "username": str,
        "display_name": str,
        "role": str,
        "source": str,
        "can_ask": bool,
        "password": str,
    },
    "update": {
        "username": str,
        "display_name": str,
        "role": str,
        "source": str,
        "can_ask": bool,
        "enabled": bool,
    },
    "delete": {"username": str},
    "reset-password": {"username": str, "password": str},
    "reset-totp": {"username": str},
    "unlock": {"username": str},
    "kick": {"username": str},
}
NOT_ON_YOURSELF = ("delete", "reset-password", "reset-totp")
NOT_ON_YOURSELF_FIELDS = ("role", "source", "enabled")
ASSIST_READ = "assist-run"
ASSIST_START = "assist-run-start"
HOLD_READ = "holds"
HOLD_WRITES = ("hold-suspend", "hold-update", "hold-restore")
_HOLD_FIELDS = {
    "hold-suspend": ("device_id", "code", "reason", "note", "since", "until"),
    "hold-update": ("device_id", "code", "note", "until"),
    "hold-restore": ("device_id", "code"),
}

Answer = tuple[int, dict[str, Any]]


def me(account: Account) -> dict[str, Any]:
    keys = ("username", "display_name", "role", "source", "can_ask", "totp_on")
    return {key: getattr(account, key) for key in keys}


def _radius(folder: Path) -> str:
    try:
        settings = radius.load_settings(folder)
    except (OSError, ValueError):
        return "damaged"
    return "none" if settings is None else ("on" if settings.enabled else "off")


def read(store: Store, name: str, query: dict[str, str]) -> Answer:
    if name == "accounts":
        rows = [asdict(account) for account in store.accounts()]
        return 200, {"accounts": rows, "radius": _radius(store.path.parent)}
    kind, before = query.get("kind", ""), query.get("before", "")
    if (kind and kind not in AUDIT_KINDS) or (before and not (before.isascii() and before.isdigit() and len(before) < 16)):
        return 400, {"error": "bad_value"}
    rows = store.read_audit(
        user=query.get("user", "")[:64], kind=kind, before=int(before) if before else None, limit=PAGE + 1
    )
    return 200, {"rows": rows[:PAGE], "more": len(rows) > PAGE}


def change(store: Store, name: str, body: Any, actor: str, ip: str) -> Answer:
    fields = FIELDS[name]
    if not isinstance(body, dict) or any(type(body[key]) is not fields.get(key) for key in body):
        return 400, {"error": "bad_value"}
    values: dict[str, Any] = dict(body)
    username = values.pop("username", "")
    password = values.pop("password", "")
    by: dict[str, Any] = {"actor": actor, "ip": ip}
    if username.casefold() == actor.casefold() and (
        name in NOT_ON_YOURSELF or any(key in values for key in NOT_ON_YOURSELF_FIELDS)
    ):
        return 409, {"error": "own_account"}
    try:
        if name == "create":
            store.create_account(username, password=password or None, **values, **by)
        elif name == "update":
            store.update_account(username, **values, **by)
        elif name == "delete":
            store.delete_account(username, **by)
        elif name == "reset-password":
            store.reset_password(username, password, **by)
        elif name == "reset-totp":
            store.reset_totp(username, **by)
        elif name == "unlock":
            store.unlock(username=username, **by)
        else:
            store.kick(username, **by)
    except AuthError as exc:
        code = str(exc)
        if code in ("bad_database", "no_database"):
            raise
        return {"unknown_account": 404, "exists": 409, "last_admin": 409}.get(code, 400), {"error": code}
    return 200, {"ok": True}


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def holds_request(
    store: Store, name: str, body: Any, actor: str, ip: str, roots: tuple[Path, Path]
) -> Answer:
    """Read or change ``config/holds/risk-holds.yaml``. The caller has already checked the role."""
    from aion.cockpit.holds import apply_hold, catalog_holds, inventory_device_ids

    data_root, program_root = roots
    known = inventory_device_ids(data_root, program_root)
    today = date.today()
    if name == HOLD_READ:
        return 200, catalog_holds(data_root, today, program_root=program_root, known_devices=known)
    fields = _HOLD_FIELDS[name]
    if not isinstance(body, dict) or set(body) != set(fields) or any(type(body[key]) is not str for key in fields):
        return 400, {"error": "bad_value", "message": "填写的内容不能保存"}
    # Suspend ignores the posted registration day and stores today. Update has no since.
    until = _day(body["until"]) if "until" in fields else None
    if "until" in fields and until is None:
        return 400, {"error": "bad_value", "message": "日期须为 YYYY-MM-DD"}
    action = name.removeprefix("hold-")
    changed = apply_hold(
        data_root,
        action=action,
        device_id=body["device_id"],
        code=body["code"],
        program_root=program_root,
        known_devices=known,
        reason=body.get("reason", ""),
        note=body.get("note", ""),
        since=None,
        until=until,
        by=actor,
        today=today,
    )
    if changed.kind:
        store.audit(
            changed.kind,
            actor=actor,
            target=changed.target,
            ip=ip,
            before=changed.before,
            after=changed.after,
        )
    return changed.status, changed.body
