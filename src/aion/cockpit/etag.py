"""Weak ETag and conditional-request helpers for read-only cockpit APIs (LAN-288).

Builds deterministic weak ETags (``W/"..."``) strictly from each endpoint's
complete set of data dependencies (files, SQLite header + WAL, config files,
directory entries, canonical query parameters, and authenticated user scope).

Endpoints whose responses depend on wall-clock time (e.g. ``/api/pipeline``)
return ``None`` so they are never served as stale ``304 Not Modified``.
"""

from __future__ import annotations

import calendar
import hashlib
import os
import re
import stat
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from aion.cockpit.backups import DEVICE_ID_RE, default_month, inventory_ids, parse_month
from aion.cockpit.deck import DaysScan, holds_dependency_paths, scan_available_days
from aion.cockpit.index import parse_iso_date
from aion.cockpit.queries import device_known_in_index, open_index_readonly
from aion.cockpit.read_model import clamp_history_days
from aion.cockpit.risk_nights import RISK_CODE_RE, RISK_NIGHTS_DEFAULT_DAYS
from aion.config import PROJECT_ROOT
from aion.inventory import inventory_file
from aion.paths import (
    DEMO_MANIFEST,
    cockpit_index_file,
    daily_analysis_file,
    daily_inspection_html_file,
    daily_quality_file,
    data_day_dir,
    data_device_dir,
    is_demo_root,
    registration_xlsx_file,
    reports_day_dir,
    safe_is_dir,
    safe_is_file,
)

ETAG_FORMAT_VERSION = "v1"
# Files up to this size are content-hashed for singleton/primary dependencies so
# same-tick same-size in-place edits still invalidate the ETag immediately.
_HASH_SMALL_MAX_BYTES = 262_144
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEVICE_DIR_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_RISKS_PATH_RE = re.compile(r"^/api/device/([A-Za-z0-9_-]+)/risks$")
_DEVICE_PATH_RE = re.compile(r"^/api/device/([A-Za-z0-9_-]+)(/trend)?$")
_BASELINE_LOOKBACK_DAYS = 31
_HOLDS_LOOKBACK_DAYS = 180
_TREND_LOOKBACK_DAYS = 30
_HEALTH_TREND_MAX_DAYS = 90


def _strip_weak(tag: str) -> str:
    text = tag.strip()
    if text.startswith(("W/", "w/")):
        return text[2:].strip()
    return text


def parse_if_none_match(header: str | None) -> list[str]:
    """Extract valid entity-tag tokens (or ``*``) from an ``If-None-Match`` header."""
    if not header:
        return []
    tokens: list[str] = []
    i = 0
    n = len(header)
    while i < n:
        ch = header[i]
        if ch == "*":
            tokens.append("*")
            i += 1
            continue
        start = i
        if header.startswith('W/"', i):
            i += 3
        elif ch == '"':
            i += 1
        else:
            i += 1
            continue
        while i < n:
            c = header[i]
            if c == "\\":
                i += 2
                continue
            if c == '"':
                tokens.append(header[start : i + 1])
                i += 1
                break
            i += 1
        else:
            # Unclosed quote: no valid quoted entity-tag can start inside it.
            break
    return tokens


def etag_matches(if_none_match: str | None, current_etag: str) -> bool:
    """RFC 9110 weak comparison for ``If-None-Match`` against ``current_etag``."""
    tokens = parse_if_none_match(if_none_match)
    if not tokens:
        return False
    target = _strip_weak(current_etag)
    for token in tokens:
        if token == "*":
            return True
        if _strip_weak(token) == target:
            return True
    return False


class _Hasher:
    """Length-prefixed incremental SHA-256 accumulator."""

    def __init__(self) -> None:
        self._h = hashlib.sha256()

    def field(self, label: str, value: str) -> None:
        raw = f"{label}={value}\n".encode("utf-8", errors="replace")
        self._h.update(f"{len(raw)}:".encode("ascii"))
        self._h.update(raw)

    def stat_file(self, label: str, path: Path, *, hash_small: bool = False) -> bool:
        """Feed file metadata (and optional content digest for small files)."""
        try:
            st = os.stat(path)
        except OSError:
            self.field(label, "missing")
            return False
        self.field(
            label,
            f"file:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}",
        )
        if hash_small and st.st_size <= _HASH_SMALL_MAX_BYTES:
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.field(f"{label}:sha256", digest)
            except OSError:
                self.field(f"{label}:sha256", "unreadable")
        return True

    def sqlite_db(self, label: str, path: Path) -> None:
        """Feed SQLite file stat + 100-byte header (contains change counter) + WAL/SHM."""
        present = self.stat_file(label, path, hash_small=False)
        if present:
            try:
                with path.open("rb") as fh:
                    header = fh.read(100)
                self.field(f"{label}:hdr", hashlib.sha256(header).hexdigest())
            except OSError:
                self.field(f"{label}:hdr", "unreadable")
        self.stat_file(f"{label}:wal", Path(f"{path}-wal"), hash_small=False)
        self.stat_file(f"{label}:shm", Path(f"{path}-shm"), hash_small=False)

    def dir_exists(self, label: str, path: Path) -> bool:
        try:
            st = os.stat(path)
        except OSError:
            self.field(label, "missing")
            return False
        if not stat.S_ISDIR(st.st_mode):
            self.field(label, "not_dir")
            return False
        self.field(label, f"dir:{st.st_ino}:{st.st_mtime_ns}:{st.st_ctime_ns}")
        return True

    def dir_names(
        self,
        label: str,
        folder: Path,
        *,
        pattern: re.Pattern[str] | None = None,
    ) -> list[str]:
        """Feed sorted subdirectory names without per-entry ``stat()`` calls."""
        names: list[str] = []
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    name = entry.name
                    if pattern is not None and not pattern.fullmatch(name):
                        continue
                    try:
                        if entry.is_dir():
                            names.append(name)
                    except OSError:
                        continue
        except NotADirectoryError:
            self.field(label, "missing")
            return []
        except FileNotFoundError:
            self.field(label, "missing")
            return []
        except OSError:
            self.field(label, "unreadable")
            return []
        names.sort()
        self.field(f"{label}:count", str(len(names)))
        for name in names:
            self.field(f"{label}:{name}", "d")
        return names

    def dir_entries(
        self,
        label: str,
        folder: Path,
        *,
        pattern: re.Pattern[str] | None = None,
        suffix: str | None = None,
        hash_small: bool = False,
    ) -> list[str]:
        """Feed sorted entries (and their stat metadata) of a directory."""
        try:
            is_dir = folder.is_dir()
        except OSError:
            self.field(label, "unreadable")
            return []
        if not is_dir:
            self.field(label, "missing")
            return []
        names: list[tuple[str, Any]] = []
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    name = entry.name
                    if pattern is not None and not pattern.fullmatch(name):
                        continue
                    if suffix is not None and not name.endswith(suffix):
                        continue
                    names.append((name, entry))
        except OSError:
            self.field(label, "unreadable")
            return []
        names.sort(key=lambda pair: pair[0])
        self.field(f"{label}:count", str(len(names)))
        matched: list[str] = []
        for name, entry in names:
            matched.append(name)
            try:
                st = entry.stat(follow_symlinks=False)
                kind = "l" if entry.is_symlink() else ("d" if entry.is_dir(follow_symlinks=False) else "f")
                self.field(
                    f"{label}:{name}",
                    f"{kind}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}",
                )
                if hash_small and kind == "f" and st.st_size <= _HASH_SMALL_MAX_BYTES:
                    try:
                        digest = hashlib.sha256(Path(entry.path).read_bytes()).hexdigest()
                        self.field(f"{label}:{name}:sha256", digest)
                    except OSError:
                        self.field(f"{label}:{name}:sha256", "unreadable")
            except OSError:
                self.field(f"{label}:{name}", "unreadable")
        return matched

    def weak_etag(self) -> str:
        return f'W/"{self._h.hexdigest()[:24]}"'


def _first(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def _date_dir_names(base: Path) -> list[str]:
    if not safe_is_dir(base):
        return []
    out: list[str] = []
    try:
        with os.scandir(base) as it:
            for entry in it:
                if _DAY_RE.fullmatch(entry.name) and entry.is_dir():
                    out.append(entry.name)
    except OSError:
        return []
    out.sort()
    return out


def _feed_inventory(h: _Hasher, root: Path, program_root: Path) -> None:
    inv = inventory_file(root)
    h.stat_file("inv:root", inv, hash_small=True)
    if not is_demo_root(root):
        alt = inventory_file(program_root)
        if alt != inv:
            h.stat_file("inv:prog", alt, hash_small=True)


def _feed_holds(h: _Hasher, root: Path, program_root: Path) -> bool:
    """Feed all candidate hold-list files; return True if any exists."""
    any_present = False
    for idx, candidate in enumerate(holds_dependency_paths(root, program_root)):
        if h.stat_file(f"holds:{idx}", candidate, hash_small=True):
            any_present = True
    return any_present


def _feed_day_data(h: _Hasher, root: Path, day: date, *, hash_primary: bool = True) -> None:
    day_iso = day.isoformat()
    d_dir = data_day_dir(day, root)
    h.stat_file(f"sum_b:{day_iso}", d_dir / "summary_basic.json", hash_small=hash_primary)
    h.stat_file(f"sum_s:{day_iso}", d_dir / "summary_standard.json", hash_small=hash_primary)
    h.stat_file(f"sum_l:{day_iso}", d_dir / "summary.json", hash_small=hash_primary)
    if safe_is_dir(d_dir):
        dev_names = h.dir_entries(f"data_devs:{day_iso}", d_dir, pattern=_DEVICE_DIR_RE)
        for dev_id in dev_names:
            h.dir_entries(f"data_files:{day_iso}:{dev_id}", d_dir / dev_id, suffix=".json")


def _feed_report_lookback(
    h: _Hasher, root: Path, *, start_day: date, end_day: date
) -> None:
    """Feed ``reports/<d>/analysis.json`` stats for existing report days in ``[start_day, end_day]``."""
    start_iso = start_day.isoformat()
    end_iso = end_day.isoformat()
    for d_iso in _date_dir_names(root / "reports"):
        if start_iso <= d_iso <= end_iso:
            h.stat_file(f"rep_lb:{d_iso}", root / "reports" / d_iso / "analysis.json")


def _device_exists_for_dossier(
    root: Path, day: date, device_id: str, program_root: Path
) -> bool:
    if device_id in inventory_ids(root, program_root=program_root):
        return True
    if safe_is_dir(data_device_dir(device_id, day, root)):
        return True
    conn = open_index_readonly(cockpit_index_file(root))
    if conn is not None:
        try:
            return device_known_in_index(conn, device_id)
        finally:
            conn.close()
    return False


def _device_exists_for_trend(
    root: Path, device_id: str, program_root: Path
) -> bool:
    if device_id in inventory_ids(root, program_root=program_root):
        return True
    conn = open_index_readonly(cockpit_index_file(root))
    if conn is not None:
        try:
            if device_known_in_index(conn, device_id):
                return True
        finally:
            conn.close()
    for d_iso in _date_dir_names(root / "data"):
        if safe_is_dir(root / "data" / d_iso / device_id):
            return True
    return False


def _device_exists_for_risks(
    root: Path, day: date, days: int, device_id: str, program_root: Path
) -> bool:
    if device_id in inventory_ids(root, program_root=program_root):
        return True
    start = day - timedelta(days=days - 1)
    for d_iso in _date_dir_names(root / "reports"):
        if start.isoformat() <= d_iso <= day.isoformat():
            if safe_is_file(root / "reports" / d_iso / "analysis.json"):
                # Conservatively allow dispatch to confirm whether device is in report.
                return False
    return False


def compute_api_etag(
    root: Path,
    path: str,
    query: dict[str, list[str]],
    *,
    today: date,
    program_root: Path,
    user_scope: str = "",
    days_scan: DaysScan | None = None,
) -> str | None:
    """Compute a weak ETag for a read-only ``/api/*`` endpoint, or ``None``.

    Returns ``None`` when:
    - The endpoint depends on live wall-clock time (``/api/pipeline``).
    - The path or query parameters are invalid (let dispatch return 400/404).
    - The requested device does not exist (never emit 304 for a 404 resource).
    """
    if path == "/api/pipeline":
        return None

    h = _Hasher()
    h.field("v", ETAG_FORMAT_VERSION)
    h.field("path", path)
    if user_scope:
        h.field("user", user_scope)

    # Always include DEMO_MANIFEST because dataset mode affects multiple responses.
    h.stat_file("manifest", root / DEMO_MANIFEST, hash_small=True)

    if path == "/api/days":
        scan = days_scan if days_scan is not None else scan_available_days(root)
        h.field("days_count", str(len(scan.rows)))
        for item in reversed(scan.rows):
            h.field(
                f"day:{item.date}",
                f"{int(item.data_present)}:{int(item.reports_present)}:{item.device_count}:"
                f"{int(item.has_analysis)}:{int(item.has_daily_inspection_html)}:"
                f"{int(item.has_registration_xlsx)}",
            )
        return h.weak_etag()

    if path == "/api/backups/diff":
        raw_device = _first(query, "device") or ""
        raw_day = _first(query, "date") or ""
        if not _DAY_RE.fullmatch(raw_day) or not DEVICE_ID_RE.fullmatch(raw_device):
            return None
        try:
            diff_day = parse_iso_date(raw_day)
        except ValueError:
            return None
        if raw_device not in inventory_ids(root, program_root=program_root):
            return None
        h.field("device", raw_device)
        h.field("date", diff_day.isoformat())
        _feed_inventory(h, root, program_root)
        end_iso = diff_day.isoformat()
        for d_iso in _date_dir_names(root / "backups"):
            if d_iso <= end_iso:
                h.stat_file(f"bk:{d_iso}", root / "backups" / d_iso / f"{raw_device}.cfg")
        return h.weak_etag()

    if path == "/api/backups":
        raw_month = _first(query, "month")
        if raw_month:
            month = parse_month(raw_month)
            if month is None:
                return None
        else:
            month = default_month(root, today)
        h.field("month", month.strftime("%Y-%m"))
        h.field("today", today.isoformat())
        _feed_inventory(h, root, program_root)
        h.sqlite_db("sqlite", cockpit_index_file(root))
        last_dom = calendar.monthrange(month.year, month.month)[1]
        month_end_iso = month.replace(day=last_dom).isoformat()
        # Any backup day <= month_end can serve as previous_date for a cell in month.
        for d_iso in _date_dir_names(root / "backups"):
            if d_iso <= month_end_iso:
                h.dir_entries(f"bk_dir:{d_iso}", root / "backups" / d_iso, suffix=".cfg")
        for dom in range(1, last_dom + 1):
            d_obj = month.replace(day=dom)
            d_iso = d_obj.isoformat()
            h.stat_file(f"rep:{d_iso}", daily_analysis_file(d_obj, root))
            d_dir = data_day_dir(d_obj, root)
            if safe_is_dir(d_dir):
                devs = h.dir_entries(f"dd:{d_iso}", d_dir, pattern=_DEVICE_DIR_RE)
                for dev_id in devs:
                    h.stat_file(f"cb:{d_iso}:{dev_id}", d_dir / dev_id / "config_backup.json")
        return h.weak_etag()

    # All remaining routes accept optional ``date`` defaulting to ``today``.
    raw_date = _first(query, "date")
    if raw_date is None or raw_date == "":
        day = today
    else:
        try:
            day = parse_iso_date(raw_date)
        except ValueError:
            return None
    day_iso = day.isoformat()
    h.field("date", day_iso)

    if path == "/api/quality":
        h.stat_file("quality_json", daily_quality_file(day, root), hash_small=True)
        h.sqlite_db("sqlite", cockpit_index_file(root))
        h.stat_file("analysis", daily_analysis_file(day, root), hash_small=True)
        h.stat_file("sum_b", data_day_dir(day, root) / "summary_basic.json", hash_small=True)
        h.stat_file("sum_s", data_day_dir(day, root) / "summary_standard.json", hash_small=True)
        h.dir_exists("raw_day", root / "raw" / day_iso)
        return h.weak_etag()

    if path == "/api/fleet":
        _feed_inventory(h, root, program_root)
        has_holds = _feed_holds(h, root, program_root)
        h.sqlite_db("sqlite", cockpit_index_file(root))
        _feed_day_data(h, root, day, hash_primary=True)
        h.stat_file("analysis", daily_analysis_file(day, root), hash_small=True)
        h.stat_file("html", daily_inspection_html_file(day, root))
        h.stat_file("xlsx", registration_xlsx_file(day, root))
        lookback = _HOLDS_LOOKBACK_DAYS if has_holds else _TREND_LOOKBACK_DAYS
        _feed_report_lookback(
            h, root, start_day=day - timedelta(days=lookback), end_day=day - timedelta(days=1)
        )
        return h.weak_etag()

    if path == "/api/backups/baseline":
        _feed_inventory(h, root, program_root)
        rules_file = PROJECT_ROOT / "config" / "baseline-rules.yaml"
        h.stat_file("rules:proj", rules_file, hash_small=True)
        alt_rules = program_root / "config" / "baseline-rules.yaml"
        if alt_rules != rules_file:
            h.stat_file("rules:prog", alt_rules, hash_small=True)
        start_iso = (day - timedelta(days=_BASELINE_LOOKBACK_DAYS)).isoformat()
        for d_iso in _date_dir_names(root / "backups"):
            if start_iso <= d_iso <= day_iso:
                h.dir_entries(f"bk_dir:{d_iso}", root / "backups" / d_iso, suffix=".cfg")
        return h.weak_etag()

    if path == "/api/assist":
        _feed_inventory(h, root, program_root)
        h.stat_file("assist_status", root / "assist" / "status.json", hash_small=True)
        h.dir_entries("assist_queue", root / "assist" / "queue", suffix=".json")
        h.stat_file("analysis", daily_analysis_file(day, root), hash_small=True)
        h.dir_entries(
            "assist_day",
            reports_day_dir(day, root) / "assist",
            suffix=".json",
            hash_small=True,
        )
        # Fault guides reuse answers from earlier days <= day.
        for d_iso in _date_dir_names(root / "reports"):
            if d_iso < day_iso:
                folder = root / "reports" / d_iso / "assist"
                if safe_is_dir(folder):
                    h.dir_entries(f"assist_prev:{d_iso}", folder, suffix=".json")
        return h.weak_etag()

    if path == "/api/timeline":
        raw_days = _first(query, "days")
        if raw_days is None or raw_days == "":
            days = clamp_history_days(None)
        else:
            try:
                days = clamp_history_days(int(raw_days))
            except (TypeError, ValueError):
                return None
        h.field("days", str(days))
        _feed_inventory(h, root, program_root)
        h.sqlite_db("sqlite", cockpit_index_file(root))
        start_day = day - timedelta(days=days - 1)
        start_iso = start_day.isoformat()
        # Earlier data/ dirs only affect seen_before (directory names, not inner file stats).
        for d_iso in _date_dir_names(root / "data"):
            if d_iso < start_iso:
                h.dir_names(f"seen_before:{d_iso}", root / "data" / d_iso, pattern=_DEVICE_DIR_RE)
        _feed_report_lookback(
            h, root, start_day=start_day - timedelta(days=_TREND_LOOKBACK_DAYS), end_day=start_day - timedelta(days=1)
        )
        for offset in range(days):
            cur = start_day + timedelta(days=offset)
            cur_iso = cur.isoformat()
            d_dir = data_day_dir(cur, root)
            if h.dir_exists(f"data_dir:{cur_iso}", d_dir):
                h.stat_file(f"sum_b:{cur_iso}", d_dir / "summary_basic.json")
                h.stat_file(f"sum_s:{cur_iso}", d_dir / "summary_standard.json")
            if h.dir_exists(f"rep_dir:{cur_iso}", reports_day_dir(cur, root)):
                h.stat_file(f"analysis:{cur_iso}", daily_analysis_file(cur, root))
                h.stat_file(f"html:{cur_iso}", daily_inspection_html_file(cur, root))
                h.stat_file(f"xlsx:{cur_iso}", registration_xlsx_file(cur, root))
        return h.weak_etag()

    match = _RISKS_PATH_RE.fullmatch(path)
    if match:
        device_id = match.group(1)
        code = _first(query, "code") or None
        if code is not None and not RISK_CODE_RE.fullmatch(code):
            return None
        raw_days = _first(query, "days")
        if raw_days:
            try:
                days = clamp_history_days(int(raw_days))
            except (TypeError, ValueError):
                return None
        else:
            days = RISK_NIGHTS_DEFAULT_DAYS
        if not _device_exists_for_risks(root, day, days, device_id, program_root):
            return None
        h.field("device_id", device_id)
        h.field("days", str(days))
        h.field("code", code or "")
        _feed_inventory(h, root, program_root)
        start_day = day - timedelta(days=days - 1 + _TREND_LOOKBACK_DAYS)
        _feed_report_lookback(h, root, start_day=start_day, end_day=day)
        return h.weak_etag()

    match = _DEVICE_PATH_RE.fullmatch(path)
    if match:
        device_id = match.group(1)
        is_trend = bool(match.group(2))
        if is_trend:
            raw_days = _first(query, "days")
            if raw_days:
                try:
                    days = clamp_history_days(int(raw_days))
                except (TypeError, ValueError):
                    return None
            else:
                days = 30
            if not _device_exists_for_trend(root, device_id, program_root):
                return None
            h.field("device_id", device_id)
            h.field("days", str(days))
            _feed_inventory(h, root, program_root)
            h.sqlite_db("sqlite", cockpit_index_file(root))
            span_start = day - timedelta(days=days - 1)
            start_90 = day - timedelta(days=_HEALTH_TREND_MAX_DAYS - 1)
            query_start = min(span_start, start_90)
            q_start_iso = query_start.isoformat()
            # All data/report day dirs <= end can affect unindexed days & prior port baseline.
            data_days = _date_dir_names(root / "data")
            report_days = _date_dir_names(root / "reports")
            backup_days = _date_dir_names(root / "backups")
            h.field("data_days", ",".join(d for d in data_days if d <= day_iso))
            h.field("report_days", ",".join(d for d in report_days if d <= day_iso))
            for d_iso in data_days:
                if q_start_iso <= d_iso <= day_iso:
                    dev_dir = root / "data" / d_iso / device_id
                    if safe_is_dir(dev_dir):
                        h.dir_entries(f"dd:{d_iso}", dev_dir, suffix=".json")
                    h.stat_file(f"sb:{d_iso}", root / "data" / d_iso / "summary_basic.json")
                    h.stat_file(f"ss:{d_iso}", root / "data" / d_iso / "summary_standard.json")
                elif d_iso < q_start_iso:
                    # Latest earlier basic snapshot can be the prior port baseline.
                    h.stat_file(f"prior_if:{d_iso}", root / "data" / d_iso / device_id / "interfaces.json")
            for d_iso in report_days:
                if q_start_iso <= d_iso <= day_iso:
                    h.stat_file(f"rep:{d_iso}", root / "reports" / d_iso / "analysis.json")
            for d_iso in backup_days:
                if d_iso <= day_iso:
                    h.stat_file(f"bk:{d_iso}", root / "backups" / d_iso / f"{device_id}.cfg")
            return h.weak_etag()

        # /api/device/<id>?date=D
        if not _device_exists_for_dossier(root, day, device_id, program_root):
            return None
        h.field("device_id", device_id)
        _feed_inventory(h, root, program_root)
        h.sqlite_db("sqlite", cockpit_index_file(root))
        dev_dir = data_device_dir(device_id, day, root)
        h.dir_entries("dev_files", dev_dir, suffix=".json", hash_small=True)
        d_dir = data_day_dir(day, root)
        h.stat_file("sum_b", d_dir / "summary_basic.json", hash_small=True)
        h.stat_file("sum_s", d_dir / "summary_standard.json", hash_small=True)
        h.stat_file("analysis", daily_analysis_file(day, root), hash_small=True)
        _feed_report_lookback(
            h, root, start_day=day - timedelta(days=_TREND_LOOKBACK_DAYS), end_day=day - timedelta(days=1)
        )
        return h.weak_etag()

    return None
