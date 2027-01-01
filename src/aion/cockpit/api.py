"""Read-only cockpit HTTP API + static frontend/dist. stdlib only; bind 127.0.0.1.

Does not start collect, does not call a model, does not bind 0.0.0.0.
(Phase 7 model commentary is produced by a separate job after the nightly batch; the cockpit only reads its
files: /api/assist, LAN-192.)
Export is limited to already-written daily_inspection.html / registration.xlsx, plus
(LAN-170) one config backup at a time via /export/backup/<day>/<id>.cfg, returned as
stored, never parsed, off on a demo data root.
Does not host raw/ / data/ / backups/ / reports/ as static files.
/api/pipeline (LAN-110) reads tonight's wrapper logs and artifacts per request; it never
takes the pipeline lock and never starts a stage.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import mimetypes
import posixpath
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from aion.cockpit.assist_view import assemble_assist
from aion.cockpit.backups import (
    DEVICE_ID_RE,
    assemble_backup_diff,
    assemble_backups,
    default_month,
    inventory_ids,
    open_backup_file,
    parse_month,
)
from aion.cockpit.baseline import assemble_baseline
from aion.cockpit.deck import (
    DEVICE_TREND_DEFAULT_DAYS,
    DaysScan,
    assemble_device_dossier,
    assemble_device_trend,
    assemble_fleet,
    assemble_quality,
    assemble_timeline,
    list_available_days,
    scan_available_days,
)
from aion.cockpit.etag import compute_api_etag, etag_matches
from aion.cockpit.index import parse_iso_date
from aion.cockpit.pipeline import assemble_pipeline
from aion.cockpit.read_model import clamp_history_days, load_inventory_meta
from aion.cockpit.risk_nights import RISK_CODE_RE, RISK_NIGHTS_DEFAULT_DAYS, assemble_risk_nights
from aion.cockpit.turns import Turns
from aion.paths import (
    daily_inspection_html_file,
    is_demo_root,
    registration_xlsx_file,
    reports_day_dir,
)
from aion.security_headers import SECURITY_HEADERS

BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8766
READ_TIMEOUT_S = 30
WRITE_TIMEOUT_S = 300  # for the whole answer; nginx takes it at once, a download straight from here may take a while
_RISKS_PATH_RE = re.compile(r"^/api/device/([A-Za-z0-9_-]+)/risks$")
_DEVICE_PATH_RE = re.compile(r"^/api/device/([A-Za-z0-9_-]+)(/trend)?$")
_BACKUP_EXPORT_PREFIX = "/export/backup/"
# Vite puts a digest of the content into every file name under assets/, so such a file never changes:
# the browser may keep it. "private" because it was served behind the sign-in. Everything else keeps
# its name when its content changes and is asked for again on each visit.
_HASHED_ASSET_RE = re.compile(r"assets/[^/]+-[A-Za-z0-9_-]{8}\.[a-z0-9]+")
_KEEP = "private, max-age=31536000, immutable"
_BACKUP_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXPORT_TYPES = {
    "daily_inspection.html": ("text/html; charset=utf-8", daily_inspection_html_file),
    "registration.xlsx": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        registration_xlsx_file,
    ),
}

# Authenticated JSON responses must never be stored in shared or persistent browser caches;
# conditional revalidation uses explicit client If-None-Match against in-memory state (LAN-288).
_API_CACHE_CONTROL = "private, no-store"
_API_VARY = "Cookie, Authorization, X-Aion-User"
FRONTEND_DIST_REL = Path("frontend") / "dist"
_FORBIDDEN_STATIC_ROOTS = frozenset(
    {"raw", "data", "backups", "reports", "logs", "temp"}
)
_ASSET_SUFFIXES = frozenset(
    {
        ".js",
        ".css",
        ".map",
        ".json",
        ".svg",
        ".ico",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".woff",
        ".woff2",
        ".ttf",
        ".txt",
    }
)


@dataclass(frozen=True)
class ApiResponse:
    status: int
    body: bytes
    content_type: str = "application/json; charset=utf-8"
    extra_headers: tuple[tuple[str, str], ...] = ()
    # Served config backup: (device_id, date, file size). The download-audit line does not
    # use this size; it counts bytes written onto the response body.
    audit: tuple[str, str, int] | None = None


def _json_body(payload: dict[str, Any], *, status: int = 200) -> ApiResponse:
    # No indent: with one Python writes the text itself, about ten times slower than its C encoder.
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return ApiResponse(status=status, body=raw)


def _error(status: int, code: str, message: str, **extra: Any) -> ApiResponse:
    payload: dict[str, Any] = {"error": code, "message": message}
    payload.update(extra)
    return _json_body(payload, status=status)


def _parse_date(raw: str | None, *, today: date) -> date | ApiResponse:
    if raw is None or raw == "":
        return today
    try:
        return parse_iso_date(raw)
    except ValueError:
        return _error(400, "invalid_date", "date must be YYYY-MM-DD", date=raw)


def _parse_days(raw: str | None) -> int | ApiResponse:
    if raw is None or raw == "":
        return clamp_history_days(None)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return _error(400, "invalid_days", "days must be an integer", days=raw)
    return clamp_history_days(value)


def _first(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def resolve_export_file(root: Path, day: date, name: str) -> Path | None:
    """Return the archive file only if it is the named html/xlsx under reports/<day>/."""
    spec = _EXPORT_TYPES.get(name)
    if spec is None:
        return None
    _ctype, factory = spec
    reports_root = (root / "reports").resolve()
    day_dir = reports_day_dir(day, root).resolve()
    target = factory(day, root).resolve()
    try:
        day_dir.relative_to(reports_root)
        target.relative_to(day_dir)
    except ValueError:
        return None
    if target.name != name:
        return None
    if not target.is_file():
        return None
    return target


def _backup_not_found() -> ApiResponse:
    return _error(404, "not_found", "backup not found")


def export_backup(
    root: Path, path: str, *, program_root: Path | None = None
) -> ApiResponse:
    """``/export/backup/<YYYY-MM-DD>/<device-id>.cfg`` (LAN-170). ``path`` is unquoted.

    Order: demo root -> path shape -> calendar date -> id format + inventory ->
    ``aion.paths`` + symlink + resolve() containment -> regular non-empty file.
    Every refusal is a 404. The file is returned byte for byte.
    """
    if is_demo_root(root):
        return _error(
            404,
            "backup_download_disabled",
            "backup download is disabled on demo dataset",
        )
    if "\\" in path or "\x00" in path:
        return _backup_not_found()
    parts = path.split("/")
    # ["", "export", "backup", "<day>", "<id>.cfg"]
    if len(parts) != 5 or parts[0] or parts[1:3] != ["export", "backup"]:
        return _backup_not_found()
    raw_day, raw_file = parts[3], parts[4]
    if not _BACKUP_DAY_RE.fullmatch(raw_day) or not raw_file.endswith(".cfg"):
        return _backup_not_found()
    try:
        day = parse_iso_date(raw_day)
    except ValueError:
        return _backup_not_found()
    device_id = raw_file[: -len(".cfg")]
    if not DEVICE_ID_RE.fullmatch(device_id):
        return _backup_not_found()
    if device_id not in inventory_ids(root, program_root=program_root):
        return _backup_not_found()
    body = open_backup_file(root, day, device_id)
    if body is None:
        return _error(
            404,
            "export_missing",
            "backup file is not present for that date",
            date=day.isoformat(),
            device_id=device_id,
        )
    return ApiResponse(
        status=200,
        body=body,
        content_type="text/plain; charset=utf-8",
        extra_headers=(
            (
                "Content-Disposition",
                f'attachment; filename="{device_id}_{day.isoformat()}.cfg"',
            ),
            ("Cache-Control", "no-store"),
        ),
        audit=(device_id, day.isoformat(), len(body)),
    )


_USER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,31}\Z")
_BACKUP_IN_PATH = re.compile(r"^/export/backup/(\d{4}-\d{2}-\d{2})(?:/|$)")


def service_user(header: str | None) -> str:
    """Account name copied from the sign-in subrequest. Anything else is not a user."""
    text = (header or "").strip()
    return text if _USER_RE.fullmatch(text) else "-"


def export_audit_target(raw: str, today: date) -> tuple[str, str]:
    """Same path ``download_of`` stores, plus the day of the file.

    A backup's day is the date in the path. Any other export uses the date query, or
    today when that query is empty. A value that is not a date has no day.
    """
    parts = urlparse("/" + raw.lstrip("/") if raw.startswith("/") else raw)
    asked = posixpath.normpath(unquote(parts.path))
    path = "".join(ch for ch in asked if ch.isprintable())[:200]
    if path.startswith("/export/backup/"):
        found = _BACKUP_IN_PATH.match(path)
        return path, found.group(1) if found else "-"
    if not path.startswith("/export/"):
        return path, "-"
    raw_day = parse_qs(parts.query, keep_blank_values=True).get("date", [""])[0]
    if not raw_day:
        day = today.isoformat()
        return f"{path}?date={day}", day
    try:
        day = parse_iso_date(raw_day).isoformat()
    except ValueError:
        return path, "-"
    return f"{path}?date={day}", day


def transfer_state(*, http_status: int, body_len: int, sent: int, finished: bool) -> str:
    """``complete`` only when a 200 body was fully accepted. A finished 404 is ``missing``."""
    if not finished or sent != body_len:
        return "interrupted"
    if http_status == 200:
        return "complete"
    if http_status == 404:
        return "missing"
    return "failed"


def _log_field(value: str) -> str:
    return "".join(ch for ch in value if ch.isprintable() and ch not in " \r\n\t")


def download_audit_line(
    *,
    user: str,
    file: str,
    day: str,
    http_status: int,
    sent: int,
    state: str,
    client_ip: str,
    now: datetime | None = None,
) -> str:
    """One download line. ``sent`` is bytes written onto the response body.

    「已传输」 is that count: not the file's size, and not bytes the client acknowledged.
    The line has no file body, cookie, or token.
    """
    stamp = (now or datetime.now()).replace(microsecond=0).isoformat(sep=" ")
    return (
        f"download-audit time={stamp} user={_log_field(user)} file={_log_field(file)} "
        f"date={_log_field(day)} http={http_status} bytes={sent} status={state} "
        f"ip={_log_field(client_ip)} transferred=已传输:响应体写入字节"
    )


def _export_request(raw: str) -> bool:
    path = posixpath.normpath(unquote(urlparse(raw).path or "/"))
    return path == "/export" or path.startswith("/export/")


def _send_counted(connection: Any, body: bytes) -> tuple[int, bool]:
    """Write ``body`` with ``send``. Return bytes accepted, and whether every byte was accepted.

    ``send`` reports how many bytes it took. A short count or ``OSError`` stops the total
    there. That total is not a TCP acknowledgement and not ``len(body)``.
    """
    sent = 0
    view = memoryview(body)
    try:
        while sent < len(view):
            chunk = connection.send(view[sent:])
            if not isinstance(chunk, int) or chunk <= 0 or chunk > len(view) - sent:
                return sent, False
            sent += chunk
    except OSError:
        return sent, False
    return sent, sent == len(view)


def _emit_download(
    *,
    user: str,
    raw_path: str,
    http_status: int,
    sent: int,
    finished: bool,
    body_len: int,
    client_ip: str,
) -> None:
    file, day = export_audit_target(raw_path, date.today())
    state = transfer_state(http_status=http_status, body_len=body_len, sent=sent, finished=finished)
    try:
        print(
            download_audit_line(
                user=user,
                file=file,
                day=day,
                http_status=http_status,
                sent=sent,
                state=state,
                client_ip=client_ip,
            ),
            file=sys.stderr,
            flush=True,
        )
    except (OSError, ValueError, AttributeError):
        pass  # no usable stderr; the bytes already went out, or did not


def _clean_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def frontend_dist(root: Path) -> Path:
    return (root / FRONTEND_DIST_REL).resolve()


def _frontend_missing() -> ApiResponse:
    return _json_body(
        {
            "error": "frontend_missing",
            "message": (
                "frontend/dist 不存在。驾驶舱页面随仓库提交；"
                "请 git pull 检出含 frontend/dist 的提交。"
                "采集机不要安装 Node，不要跑 npm。"
                "JSON API 仍可用。"
            ),
            "hint": (
                "git pull（采集机不装 Node）。"
                "开发机改页面源码后：cd frontend && npm ci && npm run build，"
                "并把 frontend/dist 一并提交。"
            ),
            "api": "/api/days",
        }
    )


def _content_type_for(path: Path) -> str:
    suffix = path.suffix.lower()
    mapping = {
        ".html": "text/html; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".png": "image/png",
        # Not in the table of Python 3.11, and the page is served with nosniff.
        ".webp": "image/webp",
        ".woff": "font/woff",
        ".woff2": "font/woff2",
        ".map": "application/json",
    }
    if suffix in mapping:
        return mapping[suffix]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _file_response(path: Path, *, keep: bool = False) -> ApiResponse:
    try:
        body = path.read_bytes()
    except OSError:
        return _error(404, "not_found", "path not found")
    return ApiResponse(
        status=200,
        body=body,
        content_type=_content_type_for(path),
        extra_headers=(("Cache-Control", _KEEP if keep else "no-cache"),),
    )


def serve_frontend(root: Path, path: str) -> ApiResponse:
    """Serve a frontend dist. Missing dist is a structured 200, never 500.

    URL prefixes raw/ data/ backups/ reports/ logs/ temp/ are never hosted.
    """
    parts = [p for p in path.split("/") if p]
    if parts and parts[0] in _FORBIDDEN_STATIC_ROOTS:
        return _error(404, "not_found", "path not found", path=path)

    dist = frontend_dist(root)
    if not dist.is_dir():
        return _frontend_missing()

    rel = "/".join(parts)
    if rel == "":
        index = dist / "index.html"
        if index.is_file():
            return _file_response(index)
        return _frontend_missing()

    candidate = (dist / rel).resolve()
    try:
        candidate.relative_to(dist)
    except ValueError:
        return _error(404, "not_found", "path not found", path=path)

    if candidate.is_file():
        # The path of the file itself, so another spelling of the address decides nothing.
        found = candidate.relative_to(dist).as_posix()
        return _file_response(candidate, keep=_HASHED_ASSET_RE.fullmatch(found) is not None)

    suffix = Path(rel).suffix.lower()
    if suffix in _ASSET_SUFFIXES:
        return _error(404, "not_found", "path not found", path=path)

    index = dist / "index.html"
    if index.is_file():
        return _file_response(index)
    return _frontend_missing()


def _dispatch_api(
    root: Path,
    path: str,
    query: dict[str, list[str]],
    *,
    today: date,
    now: datetime,
    program_root: Path,
    days_scan: DaysScan | None = None,
) -> ApiResponse:
    """Cockpit JSON (LAN-155). GET only; date / days validated before any read."""
    if path == "/api/days":
        return _json_body(list_available_days(root, days_scan=days_scan))

    if path == "/api/pipeline":
        # Always the local day of ``now``: tonight's run, not the selected date.
        return _json_body(assemble_pipeline(root, now=now, program_root=program_root))

    if path == "/api/backups/diff":
        raw_device = _first(query, "device") or ""
        raw_day = _first(query, "date") or ""
        if not _BACKUP_DAY_RE.fullmatch(raw_day):
            return _error(400, "invalid_date", "date must be YYYY-MM-DD", date=raw_day)
        try:
            diff_day = parse_iso_date(raw_day)
        except ValueError:
            return _error(400, "invalid_date", "date must be YYYY-MM-DD", date=raw_day)
        diff = assemble_backup_diff(
            root, diff_day, raw_device, program_root=program_root
        )
        if diff is None:
            return _error(404, "unknown_device", "device not in inventory")
        return _json_body(diff)

    if path == "/api/backups":
        raw_month = _first(query, "month")
        if raw_month:
            month = parse_month(raw_month)
            if month is None:
                return _error(
                    400, "invalid_month", "month must be YYYY-MM", month=raw_month
                )
        else:
            month = default_month(root, today)
        return _json_body(
            assemble_backups(root, month, today=today, program_root=program_root)
        )

    day = _parse_date(_first(query, "date"), today=today)
    if isinstance(day, ApiResponse):
        return day

    if path == "/api/fleet":
        return _json_body(assemble_fleet(root, day, program_root=program_root))

    if path == "/api/quality":
        return _json_body(assemble_quality(root, day, program_root=program_root))

    if path == "/api/backups/baseline":
        # LAN-194: deterministic baseline rules on the newest stored backup per device.
        return _json_body(assemble_baseline(root, day, program_root=program_root))

    if path == "/api/assist":
        # LAN-192: model side-commentary written by the model task; read only.
        names = {
            str(row["id"]): str(row.get("hostname") or row["id"])
            for row in load_inventory_meta(root, program_root=program_root)
        }
        return _json_body(assemble_assist(root, day.isoformat(), names))

    if path == "/api/timeline":
        days = _parse_days(_first(query, "days"))
        if isinstance(days, ApiResponse):
            return days
        return _json_body(assemble_timeline(root, day, days, program_root=program_root))

    match = _RISKS_PATH_RE.fullmatch(path)
    if match:
        # LAN-253: which nights one risk was on the report. Same readers as /api/fleet.
        device_id = match.group(1)
        code = _first(query, "code") or None
        if code is not None and not RISK_CODE_RE.fullmatch(code):
            return _error(400, "invalid_code", "code must be a risk code")
        raw_days = _first(query, "days")
        days = _parse_days(raw_days) if raw_days else RISK_NIGHTS_DEFAULT_DAYS
        if isinstance(days, ApiResponse):
            return days
        nights = assemble_risk_nights(root, day, device_id, days, code=code, program_root=program_root)
        if nights is None:
            return _error(404, "unknown_device", "device is not in inventory or on a report", device_id=device_id)
        return _json_body(nights)

    match = _DEVICE_PATH_RE.fullmatch(path)
    if match:
        device_id = match.group(1)
        if match.group(2):
            raw_days = _first(query, "days")
            days = _parse_days(raw_days) if raw_days else DEVICE_TREND_DEFAULT_DAYS
            if isinstance(days, ApiResponse):
                return days
            trend = assemble_device_trend(
                root, device_id, day, days, program_root=program_root
            )
            if trend is None:
                return _error(
                    404,
                    "unknown_device",
                    "device is not in inventory or data",
                    device_id=device_id,
                )
            return _json_body(trend)
        dossier = assemble_device_dossier(
            root, day, device_id, program_root=program_root
        )
        if dossier is None:
            return _error(
                404,
                "unknown_device",
                "device is not in inventory or that day's read model",
                device_id=device_id,
                date=day.isoformat(),
            )
        return _json_body(dossier)

    return _error(404, "not_found", "path not found", path=path)


def _with_api_headers(
    response: ApiResponse, *, etag: str | None = None
) -> ApiResponse:
    headers: list[tuple[str, str]] = list(response.extra_headers)
    existing = {k.lower() for k, _ in headers}
    if etag is not None and response.status in (200, 304) and "etag" not in existing:
        headers.append(("ETag", etag))
    if "cache-control" not in existing:
        headers.append(("Cache-Control", _API_CACHE_CONTROL))
    if "vary" not in existing:
        headers.append(("Vary", _API_VARY))
    return ApiResponse(
        status=response.status,
        body=response.body,
        content_type=response.content_type,
        extra_headers=tuple(headers),
        audit=response.audit,
    )


def _scope_api_etag(base_etag: str | None, user_scope: str) -> str | None:
    """Derive a deterministic per-user weak ETag from a user-agnostic base ETag."""
    if base_etag is None or not user_scope:
        return base_etag
    digest = hashlib.sha256(f"{base_etag}\0{user_scope}".encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def _user_scope(user: str | None) -> str:
    clean_user = service_user(user)
    return "" if clean_user == "-" else clean_user


def _parse_request_target(raw_path: str) -> tuple[str, dict[str, list[str]]] | None:
    """Parse ``raw_path`` into ``(unquoted_path, query)`` or ``None`` on path traversal."""
    parsed = urlparse(raw_path)
    path = unquote(parsed.path or "/")
    if ".." in path.split("/"):
        return None
    return path, parse_qs(parsed.query, keep_blank_values=True)


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def _assemble_api_turn(
    root: Path,
    path: str,
    query: dict[str, list[str]],
    *,
    today: date,
    now: datetime,
    program_root: Path,
) -> tuple[ApiResponse, str | None]:
    """Assemble a user-agnostic ``/api/*`` response together with its base weak ETag."""
    days_scan = scan_available_days(root) if path == "/api/days" else None
    base_etag = compute_api_etag(
        root,
        path,
        query,
        today=today,
        program_root=program_root,
        days_scan=days_scan,
    )
    response = _dispatch_api(
        root,
        path,
        query,
        today=today,
        now=now,
        program_root=program_root,
        days_scan=days_scan,
    )
    return response, base_etag


def dispatch(
    root: Path,
    method: str,
    raw_path: str,
    *,
    today: date | None = None,
    now: datetime | None = None,
    program_root: Path | None = None,
    if_none_match: str | None = None,
    user: str | None = None,
    auth_checker: Callable[[], ApiResponse | None] | None = None,
) -> ApiResponse:
    if auth_checker is not None:
        denied = auth_checker()
        if denied is not None:
            return _with_api_headers(denied)

    now = now or datetime.now()
    today = today or now.date()
    program_root = program_root or root
    target = _parse_request_target(raw_path)
    if target is None:
        path = unquote(urlparse(raw_path).path or "/")
        return _error(404, "not_found", "path not found", path=path)
    path, query = target
    if method != "GET":
        return _error(405, "method_not_allowed", "only GET is supported")

    if _is_api_path(path):
        user_scope = _user_scope(user)
        days_scan = scan_available_days(root) if path == "/api/days" else None
        base_etag = compute_api_etag(
            root,
            path,
            query,
            today=today,
            program_root=program_root,
            days_scan=days_scan,
        )
        etag = _scope_api_etag(base_etag, user_scope)
        if etag is not None and etag_matches(if_none_match, etag):
            return _with_api_headers(
                ApiResponse(status=304, body=b"", content_type=""),
                etag=etag,
            )
        response = _dispatch_api(
            root,
            path,
            query,
            today=today,
            now=now,
            program_root=program_root,
            days_scan=days_scan,
        )
        return _with_api_headers(
            response,
            etag=etag if response.status == 200 else None,
        )

    if path == "/export/backup" or path.startswith(_BACKUP_EXPORT_PREFIX):
        return export_backup(root, path, program_root=program_root)

    if path.startswith("/export/"):
        name = path[len("/export/") :]
        day = _parse_date(_first(query, "date"), today=today)
        if isinstance(day, ApiResponse):
            return day
        if name not in _EXPORT_TYPES:
            return _error(404, "not_found", "export not found", path=path)
        target = resolve_export_file(root, day, name)
        if target is None:
            return _error(
                404,
                "export_missing",
                "archive file is not present for that date",
                date=day.isoformat(),
                name=name,
            )
        try:
            body = target.read_bytes()
        except OSError:
            return _error(404, "export_missing", "archive file is not readable", name=name)
        ctype = _EXPORT_TYPES[name][0]
        return ApiResponse(
            status=200,
            body=body,
            content_type=ctype,
            extra_headers=(
                ("Content-Disposition", f'attachment; filename="{name}"'),
            ),
        )

    return serve_frontend(program_root, path)


def make_handler(
    root: Path,
    program_root: Path | None = None,
    *,
    auth_checker: Callable[[Any], ApiResponse | None] | None = None,
) -> type[BaseHTTPRequestHandler]:
    resolved_root = root.resolve()
    resolved_program = (program_root or root).resolve()
    turns: Turns[tuple[ApiResponse, str | None]] = Turns()

    class CockpitAPIHandler(BaseHTTPRequestHandler):
        # A client that connects and says nothing, or takes nothing any more, gives its thread back.
        timeout = READ_TIMEOUT_S

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _finish(self, response: ApiResponse) -> None:
            self.connection.settimeout(WRITE_TIMEOUT_S)
            self._write(response)

        def _answer(self, method: str) -> None:
            if auth_checker is not None:
                denied = auth_checker(self.headers)
                if denied is not None:
                    self._finish(_with_api_headers(denied))
                    return

            if_none_match = self.headers.get("If-None-Match")
            user_scope = _user_scope(self.headers.get("X-Aion-User"))

            def resolve_response() -> ApiResponse:
                target = _parse_request_target(self.path)
                if method == "GET" and target is not None and _is_api_path(target[0]):
                    path, query = target

                    # Fast conditional revalidation stays outside Turns so 304 polls
                    # never queue behind slow 200 assemblies (LAN-299).
                    if if_none_match:
                        base_etag = compute_api_etag(
                            resolved_root,
                            path,
                            query,
                            today=date.today(),
                            program_root=resolved_program,
                        )
                        scoped_etag = _scope_api_etag(base_etag, user_scope)
                        if scoped_etag is not None and etag_matches(if_none_match, scoped_etag):
                            return _with_api_headers(
                                ApiResponse(status=304, body=b"", content_type=""),
                                etag=scoped_etag,
                            )

                    def work() -> tuple[ApiResponse, str | None]:
                        now = datetime.now()
                        return _assemble_api_turn(
                            resolved_root,
                            path,
                            query,
                            today=now.date(),
                            now=now,
                            program_root=resolved_program,
                        )

                    # Files and downloads are read and sent as they are; only user-agnostic API
                    # assembly takes its turn, coalesced strictly by request path (LAN-299).
                    raw_response, base_etag = turns.run(self.path, work)
                    scoped_etag = (
                        _scope_api_etag(base_etag, user_scope)
                        if raw_response.status == 200
                        else None
                    )
                    return _with_api_headers(raw_response, etag=scoped_etag)

                return dispatch(
                    resolved_root,
                    method,
                    self.path,
                    program_root=resolved_program,
                )

            self._finish(resolve_response())

        def _write(self, response: ApiResponse) -> None:
            self.send_response(response.status)
            if response.status != 304:
                self.send_header("Content-Type", response.content_type)
                self.send_header("Content-Length", str(len(response.body)))
            for key, value in SECURITY_HEADERS.items():
                self.send_header(key, value)
            for key, value in response.extra_headers:
                self.send_header(key, value)
            self.end_headers()
            if response.status == 304:
                return
            if _export_request(self.path):
                # Headers already left through sendall. The body is counted from send's
                # return value. 「已传输」 is that count, not the file size and not a TCP ack.
                sent, finished = _send_counted(self.connection, response.body)
                _emit_download(
                    user=service_user(self.headers.get("X-Aion-User")),
                    raw_path=self.path,
                    http_status=response.status,
                    sent=sent,
                    finished=finished,
                    body_len=len(response.body),
                    client_ip=_clean_ip(self.headers.get("X-Real-IP"))
                    or str(self.client_address[0]),
                )
                return
            self.wfile.write(response.body)

        def do_GET(self) -> None:  # noqa: N802 — stdlib handler name
            self._answer("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._answer("POST")

    return CockpitAPIHandler


class CockpitServer(ThreadingHTTPServer):
    # Connections that may wait to be taken. With the 5 of the standard library a few pages opened at once
    # fill it, and the ones left over try again only a second later.
    request_queue_size = 128

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a page that was closed before its answer came
            super().handle_error(request, client_address)


def serve(
    root: Path,
    *,
    host: str = BIND_HOST,
    port: int = DEFAULT_PORT,
    program_root: Path | None = None,
) -> ThreadingHTTPServer:
    if host != BIND_HOST:
        raise ValueError(f"cockpit API binds {BIND_HOST} only, not {host}")
    handler = make_handler(root, program_root=program_root)
    return CockpitServer((BIND_HOST, port), handler)
