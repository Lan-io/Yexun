"""Read-only SQLite index over local data/ and reports/ day folders.

Filesystem JSON remains the source of truth. This module never stores raw
CLI dumps or backup .cfg bodies. It does not call a model, SSH, or risk_engine.
The healthy-device columns use ``aion.health`` (pure, same as the report).
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import sys
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from aion.analysis.alarm_text import normalize_ifname
from aion.analysis.backup_continuity import (
    list_backup_dates,
    list_backup_dates_before,
    normalized_lines,
    probe_and_read_safe_backup_text,
)
from aion.analysis.config_diff import (
    classify_normalized_config_change_domains,
    compute_day_config_change_domains,
    serialize_change_domains,
)
from aion.analysis.day_trends import RiskKey, risk_keys
from aion.analysis.evaluation import (
    NIGHT_NO_REPORT,
    REASON_NOT_EVALUATED,
    disappearance_reason,
    extract_day_evaluation,
    warning_unread_sections,
)
from aion.cockpit.lock import (
    DEFAULT_INDEX_LOCK_TIMEOUT_S,
    IndexLockError,
    IndexLockTimeoutError,
    assert_index_lock_held,
    index_lock_path,
    index_write_lock,
)
from aion.health import analysis_fleet_health, device_score as calc_device_score
from aion.intelligence.ports import (
    PortDaySnapshot,
    compute_port_transitions,
    extract_port_snapshot,
)
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.paths import (
    cockpit_index_file,
    daily_analysis_file,
    daily_inspection_html_file,
    data_day_dir,
    data_device_dir,
    is_demo_root,
    registration_xlsx_file,
    reports_day_dir,
    summary_profile_file,
)
from aion.quality import evaluate_day, load_day_quality

SCHEMA_VERSION = "4"
_DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEVICE_DIR_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_UPTIME_UNITS = {
    "week": 7 * 24 * 60,
    "day": 24 * 60,
    "hour": 60,
    "minute": 1,
}
_UPTIME_RE = re.compile(r"(\d+)\s*(week|day|hour|minute)", re.IGNORECASE)
_PROFILES = ("basic", "standard")
_SEV_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
_HIGH_RISK = frozenset({"P0", "P1", "P2"})
_V4_REQUIRED_TABLES = frozenset(
    {
        "schema_meta",
        "day_index",
        "device_index",
        "quality_day",
        "quality_device",
        "device_metrics",
        "risk_facts",
        "port_transitions",
    }
)
_DAY_KEYED_V4_TABLES = (
    "quality_day",
    "quality_device",
    "device_metrics",
    "risk_facts",
    "port_transitions",
)
_QUALITY_DIM_KEYS = (
    "collection_success",
    "command_success",
    "output_completeness",
    "parse_success",
    "field_coverage",
    "unknown_content",
    "capability_coverage",
)

_INSPECTED_PROJECTION_KEYS = (
    "hostname",
    "management_ip",
    "vendor",
    "role",
    "basic_status",
    "standard_status",
    "worst_severity",
    "device_score",
    "backup_status",
    "backup_status_label",
    "backup_change_summary",
    "backup_previous_date",
    "cpu_percent",
    "memory_percent",
    "cpu_delta",
    "memory_delta",
    "clock_note",
    "ntp_status",
    "clock_status",
    "ntp_synchronized",
    "clock_unreliable",
    "device_recorded_time",
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS day_index (
  day TEXT PRIMARY KEY,
  data_present INTEGER NOT NULL DEFAULT 0,
  reports_present INTEGER NOT NULL DEFAULT 0,
  basic_eligible INTEGER,
  basic_attempted INTEGER,
  basic_succeeded INTEGER,
  basic_failed INTEGER,
  standard_eligible INTEGER,
  standard_attempted INTEGER,
  standard_succeeded INTEGER,
  standard_failed INTEGER,
  has_analysis_json INTEGER NOT NULL DEFAULT 0,
  has_daily_inspection_html INTEGER NOT NULL DEFAULT 0,
  has_registration_xlsx INTEGER NOT NULL DEFAULT 0,
  rebuilt_at TEXT NOT NULL,
  inspected_count INTEGER,
  high_risk_count INTEGER,
  info_risk_count INTEGER,
  risk_total INTEGER,
  healthy_devices INTEGER,
  healthy_rate INTEGER,
  analysis_risk_level TEXT
);

CREATE TABLE IF NOT EXISTS device_index (
  day TEXT NOT NULL,
  device_id TEXT NOT NULL,
  basic_status TEXT,
  standard_status TEXT,
  risk_level TEXT,
  inspected TEXT,
  risks TEXT,
  parse_warnings TEXT,
  parse_warning_count INTEGER DEFAULT 0,
  PRIMARY KEY (day, device_id)
);

CREATE INDEX IF NOT EXISTS idx_device_index_dev_day
  ON device_index (device_id, day);

CREATE TABLE IF NOT EXISTS quality_day (
  day TEXT NOT NULL,
  profile TEXT NOT NULL,
  schema_version INTEGER NOT NULL DEFAULT 1,
  evaluated_at TEXT NOT NULL,
  device_count INTEGER NOT NULL DEFAULT 0,
  collection_ok INTEGER NOT NULL DEFAULT 0,
  collection_attempted INTEGER NOT NULL DEFAULT 0,
  collection_rate REAL,
  command_ok INTEGER NOT NULL DEFAULT 0,
  command_applicable INTEGER NOT NULL DEFAULT 0,
  command_excluded INTEGER NOT NULL DEFAULT 0,
  command_rate REAL,
  output_complete INTEGER NOT NULL DEFAULT 0,
  output_verifiable INTEGER NOT NULL DEFAULT 0,
  output_raw_expired INTEGER NOT NULL DEFAULT 0,
  output_rate REAL,
  output_status TEXT NOT NULL,
  parse_accepted INTEGER NOT NULL DEFAULT 0,
  parse_evaluated INTEGER NOT NULL DEFAULT 0,
  parse_ok INTEGER NOT NULL DEFAULT 0,
  parse_field_missing INTEGER NOT NULL DEFAULT 0,
  parse_partial INTEGER NOT NULL DEFAULT 0,
  parse_failed INTEGER NOT NULL DEFAULT 0,
  parse_not_evaluated INTEGER NOT NULL DEFAULT 0,
  parse_rate REAL,
  field_present INTEGER NOT NULL DEFAULT 0,
  field_applicable INTEGER NOT NULL DEFAULT 0,
  field_rate REAL,
  unknown_lines INTEGER NOT NULL DEFAULT 0,
  candidate_lines INTEGER NOT NULL DEFAULT 0,
  unknown_rate REAL,
  unknown_tokens TEXT,
  capability_evaluated INTEGER NOT NULL DEFAULT 0,
  capability_applicable INTEGER NOT NULL DEFAULT 0,
  capability_excluded INTEGER NOT NULL DEFAULT 0,
  capability_rate REAL,
  groups_json TEXT,
  PRIMARY KEY (day, profile)
);

CREATE TABLE IF NOT EXISTS quality_device (
  day TEXT NOT NULL,
  device_id TEXT NOT NULL,
  profile TEXT NOT NULL,
  vendor TEXT NOT NULL DEFAULT 'unknown',
  model TEXT NOT NULL DEFAULT 'unknown',
  software_version TEXT NOT NULL DEFAULT 'unknown',
  device_type TEXT NOT NULL DEFAULT 'unknown',
  collection_ok INTEGER NOT NULL DEFAULT 0,
  collection_attempted INTEGER NOT NULL DEFAULT 0,
  collection_rate REAL,
  collection_status TEXT NOT NULL,
  command_ok INTEGER NOT NULL DEFAULT 0,
  command_applicable INTEGER NOT NULL DEFAULT 0,
  command_excluded INTEGER NOT NULL DEFAULT 0,
  command_rate REAL,
  command_status TEXT NOT NULL,
  output_complete INTEGER NOT NULL DEFAULT 0,
  output_verifiable INTEGER NOT NULL DEFAULT 0,
  output_raw_expired INTEGER NOT NULL DEFAULT 0,
  output_rate REAL,
  output_status TEXT NOT NULL,
  parse_accepted INTEGER NOT NULL DEFAULT 0,
  parse_evaluated INTEGER NOT NULL DEFAULT 0,
  parse_ok INTEGER NOT NULL DEFAULT 0,
  parse_field_missing INTEGER NOT NULL DEFAULT 0,
  parse_partial INTEGER NOT NULL DEFAULT 0,
  parse_failed INTEGER NOT NULL DEFAULT 0,
  parse_not_evaluated INTEGER NOT NULL DEFAULT 0,
  parse_rate REAL,
  parse_status TEXT NOT NULL,
  field_present INTEGER NOT NULL DEFAULT 0,
  field_applicable INTEGER NOT NULL DEFAULT 0,
  field_rate REAL,
  field_status TEXT NOT NULL,
  unknown_lines INTEGER NOT NULL DEFAULT 0,
  candidate_lines INTEGER NOT NULL DEFAULT 0,
  unknown_rate REAL,
  unknown_status TEXT NOT NULL,
  unknown_tokens TEXT,
  capability_evaluated INTEGER NOT NULL DEFAULT 0,
  capability_applicable INTEGER NOT NULL DEFAULT 0,
  capability_excluded INTEGER NOT NULL DEFAULT 0,
  capability_rate REAL,
  capability_status TEXT NOT NULL,
  details_json TEXT,
  PRIMARY KEY (day, device_id, profile)
);

CREATE INDEX IF NOT EXISTS idx_quality_device_dev
  ON quality_device (device_id, profile, day);

-- Reserved minimal schema for Phase 8 M8.2 (LAN-283 / LAN-285).
-- Not populated by LAN-282; declared once here so v4 is the sole schema bump.
CREATE TABLE IF NOT EXISTS device_metrics (
  day TEXT NOT NULL,
  device_id TEXT NOT NULL,
  vendor TEXT,
  model TEXT,
  role TEXT,
  basic_status TEXT,
  standard_status TEXT,
  risk_level TEXT,
  device_score INTEGER,
  cpu_percent REAL,
  memory_percent REAL,
  temp_max_c REAL,
  temp_abnormal INTEGER,
  uptime_minutes INTEGER,
  if_total INTEGER,
  if_up INTEGER,
  if_down INTEGER,
  if_admin_down INTEGER,
  physical_total INTEGER,
  physical_up INTEGER,
  error_in_sum INTEGER,
  error_out_sum INTEGER,
  alarms_active INTEGER,
  logs_24h INTEGER,
  ntp_synchronized INTEGER,
  backup_status TEXT,
  backup_bytes INTEGER,
  config_change_domains TEXT,
  PRIMARY KEY (day, device_id)
);

CREATE INDEX IF NOT EXISTS idx_device_metrics_dev_day
  ON device_metrics (device_id, day);

-- Reserved minimal schema for Phase 8 M8.2 (LAN-283 / LAN-285).
CREATE TABLE IF NOT EXISTS risk_facts (
  day TEXT NOT NULL,
  device_id TEXT NOT NULL,
  code TEXT NOT NULL,
  port TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL,
  severity TEXT,
  trend_status TEXT,
  unconfirmed_reason TEXT,
  consecutive_days INTEGER,
  repeat_count INTEGER,
  deduction INTEGER,
  PRIMARY KEY (day, device_id, code, port)
);

CREATE INDEX IF NOT EXISTS idx_risk_facts_dev_code_day
  ON risk_facts (device_id, code, day);

CREATE INDEX IF NOT EXISTS idx_risk_facts_dev_day
  ON risk_facts (device_id, day);

-- Reserved minimal schema for Phase 8 M8.2 (LAN-284).
CREATE TABLE IF NOT EXISTS port_transitions (
  day TEXT NOT NULL,
  prev_day TEXT,
  device_id TEXT NOT NULL,
  port TEXT NOT NULL,
  transition_type TEXT NOT NULL,
  is_physical INTEGER NOT NULL DEFAULT 0,
  prev_state TEXT,
  curr_state TEXT,
  prev_in_errors INTEGER,
  curr_in_errors INTEGER,
  delta_in_errors INTEGER,
  prev_out_errors INTEGER,
  curr_out_errors INTEGER,
  delta_out_errors INTEGER,
  counter_reset INTEGER NOT NULL DEFAULT 0,
  partial_port_capture INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, device_id, port, transition_type)
);

CREATE INDEX IF NOT EXISTS idx_port_transitions_dev_port_day
  ON port_transitions (device_id, port, day);

CREATE INDEX IF NOT EXISTS idx_port_transitions_dev_day
  ON port_transitions (device_id, day);
"""


class IndexSettleError(sqlite3.OperationalError):
    """Raised when WAL checkpoint or switching journal_mode to DELETE fails."""


@dataclass(frozen=True)
class RebuildResult:
    index_path: Path
    days: tuple[date, ...]
    recovered_all_days: bool = False


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    return None


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def uptime_minutes(text: Any) -> int | None:
    """'62 weeks, 6 days, 3 hours' / '1611 days, 6 hours' -> minutes. Unknown -> None."""
    if not isinstance(text, str):
        return None
    total = 0
    found = False
    for amount, unit in _UPTIME_RE.findall(text):
        total += int(amount) * _UPTIME_UNITS[unit.lower()]
        found = True
    return total if found else None


def _load_json(path: Path) -> Any | None:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _load_inventory_by_id(
    root: Path, program_root: Path | None = None
) -> dict[str, dict[str, Any]]:
    path = inventory_file(root)
    if not path.is_file() and program_root is not None and not is_demo_root(root):
        alt = inventory_file(Path(program_root))
        if alt.is_file():
            path = alt
    try:
        rows = load_inventory(path)
    except InventoryError:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        dev_id = _as_text(row.get("id"))
        if dev_id:
            out[dev_id] = row
    return out


def parse_iso_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def day_from_dirname(name: str) -> date | None:
    if not _DATE_DIR_RE.match(name):
        return None
    try:
        return parse_iso_date(name)
    except ValueError:
        return None


def discover_days(root: Path) -> list[date]:
    """Union of data/YYYY-MM-DD and reports/YYYY-MM-DD directory names."""
    found: set[date] = set()
    for parent in (root / "data", root / "reports"):
        if not parent.is_dir():
            continue
        try:
            entries = list(parent.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_dir():
                continue
            day = day_from_dirname(entry.name)
            if day is not None:
                found.add(day)
    return sorted(found)


def _remove_db_files(path: Path) -> None:
    path.unlink(missing_ok=True)
    Path(f"{path}-wal").unlink(missing_ok=True)
    Path(f"{path}-shm").unlink(missing_ok=True)
    Path(f"{path}-journal").unlink(missing_ok=True)


def _is_transient_lock_error(err: BaseException) -> bool:
    """Return True if the error is a transient SQLite locking/busy contention."""
    if not isinstance(err, sqlite3.OperationalError):
        return False
    msg = str(err).lower()
    if "database is locked" in msg or "database is busy" in msg:
        return True
    error_name = getattr(err, "sqlite_errorname", "")
    if error_name in ("SQLITE_BUSY", "SQLITE_LOCKED", "SQLITE_BUSY_RECOVERY", "SQLITE_BUSY_SNAPSHOT"):
        return True
    error_code = getattr(err, "sqlite_errorcode", None)
    if error_code in (5, 6, 261, 517):
        return True
    return False


def _is_confirmed_corruption(err: BaseException) -> bool:
    """Return True if the error indicates confirmed database file corruption."""
    if _is_transient_lock_error(err):
        return False
    msg = str(err).lower()
    if (
        "file is not a database" in msg
        or "file is encrypted or is not a database" in msg
        or "database disk image is malformed" in msg
        or "malformed database schema" in msg
        or "cockpit index failed integrity_check" in msg
        or "unsupported file format" in msg
    ):
        return True
    error_name = getattr(err, "sqlite_errorname", "")
    if error_name in ("SQLITE_CORRUPT", "SQLITE_NOTADB", "SQLITE_CORRUPT_VTAB", "SQLITE_CORRUPT_INDEX"):
        return True
    error_code = getattr(err, "sqlite_errorcode", None)
    if error_code in (11, 26):  # SQLITE_CORRUPT = 11, SQLITE_NOTADB = 26
        return True
    return False


_VALID_SEVERITIES = frozenset({"P0", "P1", "P2", "P3"})


def is_valid_analysis(data: Any) -> bool:
    """Strict structural validity check for analysis.json payload.

    Distinguishes syntactically valid but structurally invalid JSON (e.g. {},
    {'inspected': 'bad'}, {'risks': 123}, {'parse_warnings': 'invalid'}).

    Contract requirements:
    - risks must be a list of dicts with non-empty string device_id and
      severity strictly belonging to P0 / P1 / P2 / P3.
    - parse_warnings profile/summary warnings with device_id="" strictly require
      profile to belong to producer profiles ('basic' / 'standard').
    - parse_warnings device-level warnings require non-empty string device_id.
    - Malformed records fail closed.
    """
    if not isinstance(data, dict):
        return False
    if not data:
        return False
    inspected = data.get("inspected")
    if not isinstance(inspected, list):
        return False
    for item in inspected:
        if not isinstance(item, dict):
            return False
        dev_id = item.get("device_id")
        if not isinstance(dev_id, str) or not dev_id.strip():
            return False
    risks = data.get("risks")
    if not isinstance(risks, list):
        return False
    for item in risks:
        if not isinstance(item, dict):
            return False
        dev_id = item.get("device_id")
        if not isinstance(dev_id, str) or not dev_id.strip():
            return False
        if "severity" not in item:
            return False
        sev = item["severity"]
        if not isinstance(sev, str) or sev not in _VALID_SEVERITIES:
            return False
    if "parse_warnings" in data:
        warnings = data["parse_warnings"]
        if not isinstance(warnings, list):
            return False
        for item in warnings:
            if not isinstance(item, dict):
                return False
            if "device_id" not in item:
                return False
            dev_id = item["device_id"]
            if not isinstance(dev_id, str):
                return False
            if dev_id == "":
                profile = item.get("profile")
                if not isinstance(profile, str) or profile not in _PROFILES:
                    return False
            elif not dev_id.strip():
                return False
    return True


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_meta (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        );
        """
    )
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'version'"
    ).fetchone()
    current_version = str(row[0]) if row and row[0] is not None else None

    if current_version is not None and current_version != SCHEMA_VERSION:
        try:
            cur_int = int(current_version)
            target_int = int(SCHEMA_VERSION)
        except ValueError:
            raise sqlite3.DatabaseError(
                f"cockpit index schema version {current_version!r} is not supported (expected v{SCHEMA_VERSION})"
            ) from None
        if cur_int > target_int:
            raise sqlite3.DatabaseError(
                f"cockpit index schema version {current_version!r} is newer than supported v{SCHEMA_VERSION}"
            )

    conn.executescript(_SCHEMA_SQL)

    if current_version is None:
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('version', ?)",
            (SCHEMA_VERSION,),
        )
        conn.commit()
        return

    if current_version != SCHEMA_VERSION:
        day_cols = {
            str(col[1])
            for col in conn.execute("PRAGMA table_info(day_index)").fetchall()
        }
        _day_new_cols = (
            ("inspected_count", "INTEGER"),
            ("high_risk_count", "INTEGER"),
            ("info_risk_count", "INTEGER"),
            ("risk_total", "INTEGER"),
            ("healthy_devices", "INTEGER"),
            ("healthy_rate", "INTEGER"),
            ("analysis_risk_level", "TEXT"),
        )
        for col_name, col_type in _day_new_cols:
            if col_name not in day_cols:
                conn.execute(f"ALTER TABLE day_index ADD COLUMN {col_name} {col_type};")
        # LAN-159: the summed fleet score is gone. Rows from v2 keep NULL healthy_*
        # until rebuilt; the read model then reads analysis.json for that day.
        if "analysis_health_score" in day_cols:
            conn.execute("ALTER TABLE day_index DROP COLUMN analysis_health_score;")

        dev_cols = {
            str(col[1])
            for col in conn.execute("PRAGMA table_info(device_index)").fetchall()
        }
        _dev_new_cols = (
            ("inspected", "TEXT"),
            ("risks", "TEXT"),
            ("parse_warnings", "TEXT"),
            ("parse_warning_count", "INTEGER DEFAULT 0"),
        )
        for col_name, col_type in _dev_new_cols:
            if col_name not in dev_cols:
                conn.execute(f"ALTER TABLE device_index ADD COLUMN {col_name} {col_type};")

        conn.execute(
            "UPDATE schema_meta SET value = ? WHERE key = 'version'",
            (SCHEMA_VERSION,),
        )
        conn.commit()


def connect_index(path: Path) -> sqlite3.Connection:
    """Open the index DB, recreating the file if it is missing or unusable."""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _open() -> sqlite3.Connection:
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.row_factory = sqlite3.Row
            return conn
        except BaseException:
            conn.close()
            raise

    conn: sqlite3.Connection | None = None
    try:
        conn = _open()
        check = conn.execute("PRAGMA integrity_check").fetchone()
        if check is None or str(check[0]).lower() != "ok":
            raise sqlite3.DatabaseError("cockpit index failed integrity_check")
        _ensure_schema(conn)
        return conn
    except sqlite3.Error as err:
        if conn is not None:
            conn.close()
            conn = None
        if _is_transient_lock_error(err):
            raise
        if not _is_confirmed_corruption(err):
            raise
        _remove_db_files(path)
        conn = _open()
        try:
            _ensure_schema(conn)
            return conn
        except BaseException:
            conn.close()
            raise


def _summary_counts(data: dict[str, Any] | None) -> dict[str, int | None]:
    empty: dict[str, int | None] = {
        "eligible": None,
        "attempted": None,
        "succeeded": None,
        "failed": None,
    }
    if not isinstance(data, dict):
        return empty
    attempted = _as_int(data.get("attempted_count"))
    if attempted is None:
        devices = data.get("devices")
        if isinstance(devices, list):
            attempted = sum(
                1
                for row in devices
                if isinstance(row, dict) and row.get("status") in ("ok", "fail")
            )
    return {
        "eligible": _as_int(data.get("eligible_count")),
        "attempted": attempted,
        "succeeded": _as_int(data.get("succeeded_count")),
        "failed": _as_int(data.get("failed_count")),
    }


def _device_statuses(data: dict[str, Any] | None) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    if not isinstance(data, dict):
        return out
    devices = data.get("devices")
    if not isinstance(devices, list):
        return out
    for row in devices:
        if not isinstance(row, dict):
            continue
        device_id = str(row.get("device_id") or "").strip()
        if not device_id:
            continue
        status = row.get("status")
        text = str(status).strip() if status is not None else ""
        out[device_id] = text or None
    return out


def collected_rows(root: Path, day: date) -> list[dict[str, Any]]:
    """The device rows the index gets from the run files alone: who was collected, and how that went.

    For a night whose index row is not written yet, because the registration step, which writes it, did
    not finish (LAN-261). Without it a night with 19 of 22 devices collected read as 0 of 22.
    """
    found = {
        profile: _device_statuses(_load_json(summary_profile_file(profile, day, root))) for profile in _PROFILES
    }
    return [
        {"device_id": device_id, **{f"{profile}_status": rows.get(device_id) for profile, rows in found.items()}}
        for device_id in sorted({device_id for rows in found.values() for device_id in rows})
    ]


def _worst_severity(*values: Any) -> str | None:
    best: str | None = None
    best_rank = 99
    for value in values:
        if value is None:
            continue
        text = str(value).strip().upper()
        rank = _SEV_RANK.get(text)
        if rank is None:
            continue
        if rank < best_rank:
            best = text
            best_rank = rank
    return best


def _risk_by_device(analysis: Any) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    if not isinstance(analysis, dict):
        return out
    for row in analysis.get("inspected") or []:
        if not isinstance(row, dict):
            continue
        device_id = str(row.get("device_id") or "").strip()
        if not device_id:
            continue
        out[device_id] = _worst_severity(row.get("worst_severity"))
    for row in analysis.get("risks") or []:
        if not isinstance(row, dict):
            continue
        device_id = str(row.get("device_id") or "").strip()
        if not device_id:
            continue
        merged = _worst_severity(out.get(device_id), row.get("severity"))
        out[device_id] = merged
    return out


def _inspect_existing_index(path: Path) -> Literal["missing", "ok", "corrupt"]:
    """Inspect an existing SQLite index without deleting or modifying it."""
    if not path.exists():
        return "missing"
    st = path.stat()
    if st.st_size == 0:
        return "corrupt"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000;")
        check = conn.execute("PRAGMA integrity_check;").fetchone()
        if check is None or str(check[0]).lower() != "ok":
            return "corrupt"
        tables = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if not {"day_index", "device_index"}.issubset(tables):
            return "corrupt"
        if "schema_meta" in tables:
            ver_row = conn.execute(
                "SELECT value FROM schema_meta WHERE key = 'version'"
            ).fetchone()
            if ver_row is not None and str(ver_row[0]) == SCHEMA_VERSION:
                if not _V4_REQUIRED_TABLES.issubset(tables):
                    return "corrupt"
        return "ok"
    except sqlite3.Error as err:
        if _is_transient_lock_error(err):
            raise
        if _is_confirmed_corruption(err):
            return "corrupt"
        raise
    finally:
        if conn is not None:
            conn.close()


def _read_existing_schema_version(path: Path) -> int | None:
    """Read ``schema_meta.version`` from an existing index strictly read-only."""
    if not path.is_file():
        return None
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        conn.execute("PRAGMA busy_timeout=5000;")
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'version'"
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return int(str(row[0]))
    except (OSError, sqlite3.Error, ValueError):
        return None
    finally:
        if conn is not None:
            conn.close()


def _make_temp_db_path(target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    return target.parent / f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"


def _open_temp_db(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(tmp_path), timeout=5.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.row_factory = sqlite3.Row
        _ensure_schema(conn)
        return conn
    except BaseException:
        conn.close()
        raise


def _backup_db_to_temp(src_path: Path, tmp_path: Path) -> sqlite3.Connection:
    src_conn: sqlite3.Connection | None = None
    tmp_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(src_path), timeout=5.0)
        src_conn.execute("PRAGMA busy_timeout=5000;")
        # Open target in default DELETE mode to avoid page-size mismatch during backup().
        tmp_conn = sqlite3.connect(str(tmp_path), timeout=5.0)
        src_conn.backup(tmp_conn)
    except BaseException:
        if tmp_conn is not None:
            tmp_conn.close()
        raise
    finally:
        if src_conn is not None:
            src_conn.close()
    assert tmp_conn is not None
    try:
        tmp_conn.execute("PRAGMA journal_mode=WAL;")
        tmp_conn.execute("PRAGMA busy_timeout=5000;")
        tmp_conn.row_factory = sqlite3.Row
        _ensure_schema(tmp_conn)
        return tmp_conn
    except BaseException:
        tmp_conn.close()
        raise


def _atomic_replace_db(
    tmp_path: Path,
    target_path: Path,
    *,
    max_retries: int = 40,
    retry_delay_s: float = 0.02,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Atomically replace target DB with a settled temp DB, retrying transient locks."""
    for suffix in ("-wal", "-shm", "-journal"):
        Path(f"{tmp_path}{suffix}").unlink(missing_ok=True)
    for attempt in range(max_retries + 1):
        try:
            os.replace(tmp_path, target_path)
            break
        except PermissionError:
            if attempt == max_retries:
                raise
            sleep(min(retry_delay_s * (attempt + 1), 0.10))
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            Path(f"{target_path}{suffix}").unlink(missing_ok=True)
        except OSError:
            pass


def _meta_profile_data(
    data_dir: Path, profile: str
) -> tuple[dict[str, int | None], dict[str, str | None]]:
    """Aggregate per-device meta_<profile>.json counts when summary is missing.

    Mirrors ``aion.analysis.load_day._batch_from_device_meta`` and
    ``_status_from_meta``. ``eligible`` stays ``None`` so callers can tell an
    interrupted batch apart from a completed summary batch.
    """
    empty: dict[str, int | None] = {
        "eligible": None,
        "attempted": None,
        "succeeded": None,
        "failed": None,
    }
    if not data_dir.is_dir():
        return empty, {}
    try:
        children = sorted(
            (p for p in data_dir.iterdir() if p.is_dir() and not p.name.startswith(".")),
            key=lambda p: p.name,
        )
    except OSError:
        return empty, {}
    succeeded = 0
    failed = 0
    saw_meta = False
    statuses: dict[str, str | None] = {}
    for device_dir in children:
        meta_path = device_dir / f"meta_{profile}.json"
        if not meta_path.is_file():
            continue
        meta = _load_json(meta_path)
        if not isinstance(meta, dict):
            # File exists on disk so the profile ran, but counts require a readable object.
            saw_meta = True
            continue
        stated = meta.get("profile")
        if stated is not None and str(stated).strip() and str(stated).strip() != profile:
            continue
        saw_meta = True
        if meta.get("success") is True:
            succeeded += 1
            statuses[device_dir.name] = "ok"
        else:
            failed += 1
            statuses[device_dir.name] = "fail"
    if not saw_meta:
        return empty, {}
    return (
        {
            "eligible": None,
            "attempted": succeeded + failed,
            "succeeded": succeeded,
            "failed": failed,
        },
        statuses,
    )


def _profile_day_data(
    root: Path, day: date, profile: str
) -> tuple[dict[str, int | None], dict[str, str | None]]:
    raw = _load_json(summary_profile_file(profile, day, root))
    if isinstance(raw, dict):
        return _summary_counts(raw), _device_statuses(raw)
    compat = _load_json(data_day_dir(day, root) / "summary.json")
    if isinstance(compat, dict) and compat.get("profile") == profile:
        return _summary_counts(compat), _device_statuses(compat)
    return _meta_profile_data(data_day_dir(day, root), profile)


@dataclass
class _OpenRisk:
    severity: str | None = None
    prior_unread: frozenset[str] | None = None


def _repeat_for_port_key(row: Mapping[str, Any], port_key: str) -> int | None:
    """Extract per-port repeat_count for ``port_key`` if present and unambiguous."""
    if not port_key:
        return None
    raw = row.get("port_repeats")
    if not isinstance(raw, list):
        return None
    found: int | None = None
    for item in raw:
        if not isinstance(item, dict):
            return None
        name = str(item.get("port") or "").strip()
        if not name or normalize_ifname(name) != port_key:
            continue
        val = _as_int(item.get("repeat_count"))
        if val is None or val < 1:
            return None
        if found is not None and found != val:
            return None
        found = val
    return found


def _day_data_device_dirs(data_dir: Path) -> set[str]:
    if not data_dir.is_dir():
        return set()
    found: set[str] = set()
    try:
        for entry in data_dir.iterdir():
            if entry.is_dir() and _DEVICE_DIR_RE.fullmatch(entry.name):
                found.add(entry.name)
    except OSError:
        return set()
    return found


def _load_open_risks_before(
    conn: sqlite3.Connection,
    day_key: str,
    *,
    root: Path,
) -> dict[RiskKey, _OpenRisk]:
    """Load risks whose latest ``risk_facts`` row before ``day_key`` is still open."""
    rows = conn.execute(
        """
        SELECT rf.device_id, rf.code, rf.port, rf.severity
        FROM risk_facts rf
        JOIN (
          SELECT device_id, code, port, MAX(day) AS max_day
          FROM risk_facts
          WHERE day < ?
          GROUP BY device_id, code, port
        ) latest
          ON rf.device_id = latest.device_id
         AND rf.code = latest.code
         AND rf.port = latest.port
         AND rf.day = latest.max_day
        WHERE rf.state IN ('active', 'unconfirmed')
        """,
        (day_key,),
    ).fetchall()
    if not rows:
        return {}

    last_active_rows = conn.execute(
        """
        SELECT device_id, code, port, MAX(day) AS active_day
        FROM risk_facts
        WHERE day < ? AND state = 'active'
        GROUP BY device_id, code, port
        """,
        (day_key,),
    ).fetchall()
    last_active_by_key: dict[RiskKey, str] = {
        (str(r[0]), str(r[1]), str(r[2])): str(r[3])
        for r in last_active_rows
        if r[3] is not None
    }

    eval_cache: dict[str, dict[str, set[str]]] = {}

    def _unread_on_day(target_day_iso: str) -> dict[str, set[str]]:
        if target_day_iso in eval_cache:
            return eval_cache[target_day_iso]
        unread_map: dict[str, set[str]] = {}
        try:
            parsed_day = parse_iso_date(target_day_iso)
        except ValueError:
            eval_cache[target_day_iso] = unread_map
            return unread_map
        analysis_raw = _load_json(daily_analysis_file(parsed_day, root))
        if isinstance(analysis_raw, dict) and is_valid_analysis(analysis_raw):
            ev = extract_day_evaluation(analysis_raw)
            unread_map = {dev: set(secs) for dev, secs in ev.unread.items()}
        else:
            dev_rows = conn.execute(
                "SELECT device_id, parse_warnings FROM device_index WHERE day = ?",
                (target_day_iso,),
            ).fetchall()
            for dev_id_raw, warns_raw in dev_rows:
                dev_id = str(dev_id_raw or "").strip()
                if not dev_id or not warns_raw:
                    continue
                try:
                    warns = json.loads(warns_raw)
                except ValueError:
                    continue
                if isinstance(warns, list):
                    for w in warns:
                        if isinstance(w, dict):
                            secs = warning_unread_sections(w)
                            if secs:
                                unread_map.setdefault(dev_id, set()).update(secs)
        eval_cache[target_day_iso] = unread_map
        return unread_map

    out: dict[RiskKey, _OpenRisk] = {}
    for row in rows:
        key: RiskKey = (str(row[0]), str(row[1]), str(row[2]))
        sev = _as_text(row[3])
        active_day = last_active_by_key.get(key)
        prior_unread: frozenset[str] | None = None
        if active_day is not None:
            prior_unread = frozenset(_unread_on_day(active_day).get(key[0], ()))
        out[key] = _OpenRisk(severity=sev, prior_unread=prior_unread)
    return out


@dataclass
class _BackupDeviceState:
    last_checked_day: date | None
    status: Literal["ok", "invalid", "missing"]
    raw_text: str | None = None
    normalized_rows: list[tuple[str, str, int]] | None = None


def _backup_day_entry_names(
    root: Path,
    day: date,
    backup_dir_names: dict[date, frozenset[str] | None] | None,
) -> frozenset[str] | None:
    if backup_dir_names is not None and day in backup_dir_names:
        return backup_dir_names[day]
    day_dir = root / "backups" / day.isoformat()
    try:
        names: frozenset[str] | None = frozenset(
            entry.name.lower() if os.name == "nt" else entry.name
            for entry in day_dir.iterdir()
        )
    except OSError:
        names = None
    if backup_dir_names is not None:
        backup_dir_names[day] = names
    return names


def _probe_backup_day_text(
    root: Path,
    day: date,
    device_id: str,
    *,
    backup_dir_names: dict[date, frozenset[str] | None] | None = None,
) -> tuple[Literal["ok", "invalid", "missing"], str | None]:
    names = _backup_day_entry_names(root, day, backup_dir_names)
    expected = f"{device_id}.cfg"
    lookup = expected.lower() if os.name == "nt" else expected
    if names is not None and lookup not in names:
        return "missing", None
    status, text = probe_and_read_safe_backup_text(root, day, device_id)
    if status == "ok" and text is not None:
        return "ok", text
    if status == "missing":
        return "missing", None
    return "invalid", None


def _compute_rolling_config_change_domains(
    root: Path,
    day: date,
    device_id: str,
    *,
    prior_backup_dates: Sequence[date],
    has_day_backup_dir: bool,
    prev_backup_states: dict[str, _BackupDeviceState],
    backup_dir_names: dict[date, frozenset[str] | None] | None = None,
) -> list[str] | None:
    prev_state = prev_backup_states.get(device_id)
    last_checked = prev_state.last_checked_day if prev_state is not None else None

    if has_day_backup_dir:
        curr_status, curr_text = _probe_backup_day_text(
            root, day, device_id, backup_dir_names=backup_dir_names
        )
    else:
        curr_status, curr_text = "missing", None

    if curr_status == "invalid":
        prev_backup_states[device_id] = _BackupDeviceState(
            last_checked_day=day,
            status="invalid",
        )
        return None

    effective_prev = prev_state
    for cand in prior_backup_dates:
        if last_checked is not None and cand <= last_checked:
            break
        inter_status, inter_text = _probe_backup_day_text(
            root, cand, device_id, backup_dir_names=backup_dir_names
        )
        if inter_status == "missing":
            continue
        if inter_status == "ok" and inter_text is not None:
            effective_prev = _BackupDeviceState(
                last_checked_day=cand,
                status="ok",
                raw_text=inter_text,
            )
        else:
            effective_prev = _BackupDeviceState(
                last_checked_day=cand,
                status="invalid",
            )
        break

    if curr_status == "missing" or curr_text is None:
        if effective_prev is None:
            prev_backup_states[device_id] = _BackupDeviceState(
                last_checked_day=day,
                status="missing",
            )
        else:
            prev_backup_states[device_id] = _BackupDeviceState(
                last_checked_day=day,
                status=effective_prev.status,
                raw_text=effective_prev.raw_text,
                normalized_rows=effective_prev.normalized_rows,
            )
        return None

    domains: list[str] | None
    curr_rows: list[tuple[str, str, int]] | None = None
    if (
        effective_prev is None
        or effective_prev.status != "ok"
        or effective_prev.raw_text is None
    ):
        domains = None
    elif effective_prev.raw_text == curr_text:
        domains = []
        curr_rows = effective_prev.normalized_rows
    else:
        if effective_prev.normalized_rows is None:
            effective_prev.normalized_rows = normalized_lines(effective_prev.raw_text)
        curr_rows = normalized_lines(curr_text)
        domains = classify_normalized_config_change_domains(
            effective_prev.normalized_rows, curr_rows
        )

    prev_backup_states[device_id] = _BackupDeviceState(
        last_checked_day=day,
        status="ok",
        raw_text=curr_text,
        normalized_rows=curr_rows,
    )
    return domains


def _write_day_device_metrics(
    conn: sqlite3.Connection,
    day: date,
    *,
    root: Path,
    statuses: Mapping[str, Mapping[str, str | None]],
    analysis: dict[str, Any] | None,
    risks: Mapping[str, str | None],
    inspected_raw_map: Mapping[str, dict[str, Any]],
    risks_by_device: Mapping[str, list[dict[str, Any]]],
    inventory_by_id: Mapping[str, Mapping[str, Any]],
    backup_dates: Sequence[date] | None = None,
    prev_backup_states: dict[str, _BackupDeviceState] | None = None,
    backup_dir_names: dict[date, frozenset[str] | None] | None = None,
) -> dict[str, dict[str, Any]]:
    """Populate SQLite v4 ``device_metrics`` for one calendar day (LAN-283 / LAN-285).

    Only writes credible structured metrics from ``data/<day>/<id>/*.json``,
    ``reports/<day>/analysis.json``, and safe normalized backup comparisons.
    Missing or indeterminate values stay ``NULL`` (never fabricated as ``0`` or
    ``[]``). ``device_score`` strictly reuses formal ``analysis.json`` /
    ``aion.health.device_score`` semantics. ``config_change_domains`` stores
    only sorted, deduplicated allowlisted domain tags (``[]`` when confirmed
    unchanged, ``NULL`` when incomparable/unreadable); never raw config text.

    Returns ``{device_id: interfaces_dict}`` for loaded ``interfaces.json``
    files so ``_write_day_port_transitions`` reuses them without re-reading disk.
    """
    day_key = day.isoformat()
    conn.execute("DELETE FROM device_metrics WHERE day = ?", (day_key,))

    data_dir = data_day_dir(day, root)
    data_dev_dirs = _day_data_device_dirs(data_dir)
    if prev_backup_states is not None:
        all_backup_dates: Sequence[date] = (
            backup_dates if backup_dates is not None else list_backup_dates(root)
        )
        prior_backup_dates: list[date] = [d for d in all_backup_dates if d < day]
        has_day_backup_dir = day in all_backup_dates
        disk_backup_dates: Sequence[date] = prior_backup_dates
    else:
        prior_backup_dates = []
        has_day_backup_dir = False
        disk_backup_dates = (
            backup_dates
            if backup_dates is not None
            else list_backup_dates_before(root, day)
        )

    target_ids: set[str] = set()
    target_ids.update(data_dev_dirs)
    target_ids.update(statuses["basic"])
    target_ids.update(statuses["standard"])
    target_ids.update(risks)
    target_ids.update(inspected_raw_map)
    target_ids.update(risks_by_device)

    interfaces_by_device: dict[str, dict[str, Any]] = {}
    if not target_ids:
        return interfaces_by_device

    rows_to_insert: list[tuple[Any, ...]] = []
    for dev_id in sorted(target_ids):
        inv = inventory_by_id.get(dev_id) or {}
        insp = inspected_raw_map.get(dev_id)
        has_data_dir = dev_id in data_dev_dirs

        identity: dict[str, Any] = {}
        resources: dict[str, Any] = {}
        env: dict[str, Any] = {}
        iface: dict[str, Any] = {}
        alarms: dict[str, Any] = {}
        clock: dict[str, Any] = {}
        backup: dict[str, Any] = {}
        if has_data_dir:
            base = data_device_dir(dev_id, day, root)
            identity = _as_dict(_load_json(base / "identity.json"))
            resources = _as_dict(_load_json(base / "resources.json"))
            env = _as_dict(_load_json(base / "environment.json"))
            iface = _as_dict(_load_json(base / "interfaces.json"))
            if iface:
                interfaces_by_device[dev_id] = iface
            alarms = _as_dict(_load_json(base / "alarms.json"))
            clock = _as_dict(_load_json(base / "clock.json"))
            backup = _as_dict(_load_json(base / "config_backup.json"))

        insp_obj = insp or {}
        vendor = _as_text(insp_obj.get("vendor")) or _as_text(inv.get("vendor"))
        model = _as_text(inv.get("model")) or _as_text(identity.get("model"))
        role = _as_text(insp_obj.get("role")) or _as_text(inv.get("role"))
        basic_st = statuses["basic"].get(dev_id) or _as_text(insp_obj.get("basic_status"))
        standard_st = statuses["standard"].get(dev_id) or _as_text(
            insp_obj.get("standard_status")
        )
        risk_lvl = risks.get(dev_id)

        in_analysis = analysis is not None and (
            insp is not None or dev_id in risks_by_device
        )
        score: int | None = None
        if in_analysis:
            stored_score = _as_int(insp_obj.get("device_score"))
            if stored_score is not None:
                score = stored_score
            else:
                score = calc_device_score(risks_by_device.get(dev_id, []))

        cpu_val = _as_float(insp_obj.get("cpu_percent"))
        if cpu_val is None:
            cpu_val = _as_float(_as_dict(resources.get("cpu")).get("system_cpu_usage_percent"))

        mem_val = _as_float(insp_obj.get("memory_percent"))
        if mem_val is None:
            mem_val = _as_float(_as_dict(resources.get("memory")).get("memory_using_percent"))

        temp = _as_dict(env.get("temperature"))
        temp_max_c = _as_float(temp.get("max_c"))
        temp_abnormal = _as_int(temp.get("abnormal"))

        up_mins = uptime_minutes(identity.get("uptime"))

        ntp_bool = _as_bool(clock.get("ntp_synchronized"))
        if ntp_bool is None:
            ntp_bool = _as_bool(insp_obj.get("ntp_synchronized"))
        ntp_int = 1 if ntp_bool is True else (0 if ntp_bool is False else None)

        if not _DEVICE_DIR_RE.fullmatch(dev_id):
            change_domains = None
        elif prev_backup_states is not None:
            change_domains = _compute_rolling_config_change_domains(
                root,
                day,
                dev_id,
                prior_backup_dates=prior_backup_dates,
                has_day_backup_dir=has_day_backup_dir,
                prev_backup_states=prev_backup_states,
                backup_dir_names=backup_dir_names,
            )
        else:
            change_domains = compute_day_config_change_domains(
                root, day, dev_id, backup_dates=disk_backup_dates
            )
        domains_json = serialize_change_domains(change_domains)

        rows_to_insert.append(
            (
                day_key,
                dev_id,
                vendor,
                model,
                role,
                basic_st,
                standard_st,
                risk_lvl,
                score,
                cpu_val,
                mem_val,
                temp_max_c,
                temp_abnormal,
                up_mins,
                _as_int(iface.get("total")),
                _as_int(iface.get("up")),
                _as_int(iface.get("down")),
                _as_int(iface.get("admin_down")),
                _as_int(iface.get("physical_total")),
                _as_int(iface.get("physical_up")),
                _as_int(iface.get("error_in_sum")),
                _as_int(iface.get("error_out_sum")),
                _as_int(alarms.get("active_count")),
                _as_int(alarms.get("recent_log_last_24h_count")),
                ntp_int,
                _as_text(insp_obj.get("backup_status")),
                _as_int(backup.get("bytes")),
                domains_json,
            )
        )

    conn.executemany(
        """
        INSERT INTO device_metrics (
          day, device_id, vendor, model, role,
          basic_status, standard_status, risk_level, device_score,
          cpu_percent, memory_percent, temp_max_c, temp_abnormal,
          uptime_minutes, if_total, if_up, if_down, if_admin_down,
          physical_total, physical_up, error_in_sum, error_out_sum,
          alarms_active, logs_24h, ntp_synchronized,
          backup_status, backup_bytes, config_change_domains
        ) VALUES (
          ?, ?, ?, ?, ?,
          ?, ?, ?, ?,
          ?, ?, ?, ?,
          ?, ?, ?, ?, ?,
          ?, ?, ?, ?,
          ?, ?, ?,
          ?, ?, ?
        )
        """,
        rows_to_insert,
    )
    return interfaces_by_device


_INTERFACE_CMD_NAMES = frozenset(
    {"interface_brief", "brief_interface", "interface_status"}
)


def _basic_meta_flags(base: Path) -> tuple[bool | None, bool]:
    """Return ``(meta_success, interface_cmd_truncated)`` from ``meta_basic.json``."""
    meta = _load_json(base / "meta_basic.json")
    if not isinstance(meta, dict):
        return None, False
    stated = meta.get("profile")
    if stated is not None and str(stated).strip() and str(stated).strip() != "basic":
        return None, False
    raw_succ = meta.get("success")
    meta_success = raw_succ if isinstance(raw_succ, bool) else None
    cmds = meta.get("commands")
    truncated = False
    if isinstance(cmds, list):
        for cmd in cmds:
            if not isinstance(cmd, dict) or cmd.get("ok") is not True:
                continue
            name = str(cmd.get("name") or "").strip().lower()
            sec = str(cmd.get("section") or "").strip().lower()
            if (name in _INTERFACE_CMD_NAMES or sec == "interfaces") and cmd.get(
                "truncated"
            ) is True:
                truncated = True
                break
    return meta_success, truncated


def load_device_port_snapshot(
    root: Path,
    day: date,
    device_id: str,
    *,
    basic_status: str | None = None,
    interfaces_payload: Mapping[str, Any] | None = None,
) -> PortDaySnapshot | None:
    """Load one device's validated basic ``PortDaySnapshot`` from ``data/<day>/<id>/``."""
    if basic_status is not None and basic_status.strip().lower() not in ("", "ok"):
        return None
    base = data_device_dir(device_id, day, root)
    if interfaces_payload is None and not base.is_dir():
        return None
    meta_success, cmd_truncated = _basic_meta_flags(base)
    if meta_success is False:
        return None
    payload: Mapping[str, Any] | None = interfaces_payload
    if payload is None:
        loaded = _load_json(base / "interfaces.json")
        if not isinstance(loaded, dict):
            return None
        payload = loaded
    return extract_port_snapshot(
        day,
        device_id,
        payload,
        basic_status=basic_status,
        command_truncated=cmd_truncated,
    )


def basic_statuses_for_day(root: Path, day: date) -> dict[str, str | None]:
    """Return ``{device_id: basic_status}`` for one calendar day from summary/meta."""
    _, statuses = _profile_day_data(root, day, "basic")
    return statuses


def _discover_data_days_before(root: Path, day: date) -> list[date]:
    """Return existing ``data/YYYY-MM-DD`` dates strictly earlier than ``day``, newest first."""
    data_root = root / "data"
    if not data_root.is_dir():
        return []
    found: list[date] = []
    try:
        entries = list(data_root.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir():
            continue
        parsed = day_from_dirname(entry.name)
        if parsed is not None and parsed < day:
            found.append(parsed)
    found.sort(reverse=True)
    return found


def find_previous_port_snapshot(
    root: Path,
    day: date,
    device_id: str,
    *,
    prior_days: Sequence[date] | None = None,
    basic_status_cache: dict[date, dict[str, str | None]] | None = None,
) -> PortDaySnapshot | None:
    """Find ``device_id``'s most recent valid basic port snapshot strictly before ``day``."""
    candidates = (
        prior_days if prior_days is not None else _discover_data_days_before(root, day)
    )
    status_cache = basic_status_cache if basic_status_cache is not None else {}
    for prev_day in candidates:
        if prev_day >= day:
            continue
        if prev_day not in status_cache:
            _, status_cache[prev_day] = _profile_day_data(root, prev_day, "basic")
        prev_status = status_cache[prev_day].get(device_id)
        snap = load_device_port_snapshot(
            root, prev_day, device_id, basic_status=prev_status
        )
        if snap is not None:
            return snap
    return None


def _write_day_port_transitions(
    conn: sqlite3.Connection,
    day: date,
    *,
    root: Path,
    basic_statuses: Mapping[str, str | None],
    interfaces_by_device: Mapping[str, Mapping[str, Any]],
    prev_port_snapshots: dict[str, PortDaySnapshot] | None = None,
) -> None:
    """Populate SQLite v4 ``port_transitions`` for one calendar day (LAN-284).

    Compares each device's valid basic ``interfaces.json`` against its most
    recent prior valid basic collection day (not merely ``day - 1``).
    In chronological full-history / backfill mode (``prev_port_snapshots``
    provided), updates the in-memory rolling snapshot map in O(1) per device.
    In single-day incremental mode (``prev_port_snapshots is None``), locates
    each device's previous valid basic snapshot from disk so single-day and
    ``--all-days`` rebuilds always produce identical rows.
    """
    day_key = day.isoformat()
    conn.execute("DELETE FROM port_transitions WHERE day = ?", (day_key,))

    if not interfaces_by_device:
        return

    prior_days: list[date] | None = None
    prior_status_cache: dict[date, dict[str, str | None]] = {}
    rows_to_insert: list[tuple[Any, ...]] = []

    for dev_id in sorted(interfaces_by_device):
        curr_snap = load_device_port_snapshot(
            root,
            day,
            dev_id,
            basic_status=basic_statuses.get(dev_id),
            interfaces_payload=interfaces_by_device[dev_id],
        )
        if curr_snap is None:
            continue

        if prev_port_snapshots is not None:
            prev_snap = prev_port_snapshots.get(dev_id)
        else:
            if prior_days is None:
                prior_days = _discover_data_days_before(root, day)
            prev_snap = find_previous_port_snapshot(
                root,
                day,
                dev_id,
                prior_days=prior_days,
                basic_status_cache=prior_status_cache,
            )

        if prev_snap is not None:
            transitions = compute_port_transitions(prev_snap, curr_snap)
            rows_to_insert.extend(rec.as_db_tuple() for rec in transitions)

        if prev_port_snapshots is not None:
            prev_port_snapshots[dev_id] = curr_snap

    if rows_to_insert:
        conn.executemany(
            """
            INSERT INTO port_transitions (
              day, prev_day, device_id, port, transition_type, is_physical,
              prev_state, curr_state,
              prev_in_errors, curr_in_errors, delta_in_errors,
              prev_out_errors, curr_out_errors, delta_out_errors,
              counter_reset, partial_port_capture
            ) VALUES (
              ?, ?, ?, ?, ?, ?,
              ?, ?,
              ?, ?, ?,
              ?, ?, ?,
              ?, ?
            )
            """,
            rows_to_insert,
        )


def _write_day_risk_facts(
    conn: sqlite3.Connection,
    day: date,
    *,
    root: Path,
    analysis: dict[str, Any] | None,
    open_risks: dict[RiskKey, _OpenRisk],
) -> None:
    """Populate SQLite v4 ``risk_facts`` for one calendar day (LAN-283).

    Preserves ``(device_id, code, port)`` risk identity via
    ``aion.analysis.day_trends.risk_keys`` and reuses
    ``aion.analysis.evaluation.disappearance_reason`` so uncollected /
    unevaluated / missing-report days never close an active risk as resolved.
    Mutates ``open_risks`` in place to reflect post-``day`` open risk state.
    """
    day_key = day.isoformat()
    conn.execute("DELETE FROM risk_facts WHERE day = ?", (day_key,))

    rows_to_insert: list[tuple[Any, ...]] = []

    if analysis is None:
        for key in sorted(open_risks):
            prev = open_risks[key]
            rows_to_insert.append(
                (
                    day_key,
                    key[0],
                    key[1],
                    key[2],
                    "unconfirmed",
                    prev.severity,
                    "unconfirmed",
                    NIGHT_NO_REPORT,
                    None,
                    None,
                    None,
                )
            )
        if rows_to_insert:
            conn.executemany(
                """
                INSERT INTO risk_facts (
                  day, device_id, code, port, state, severity,
                  trend_status, unconfirmed_reason, consecutive_days,
                  repeat_count, deduction
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows_to_insert,
            )
        return

    today_eval = extract_day_evaluation(analysis)
    trend_obj = _as_dict(analysis.get("trend"))
    trend_avail = trend_obj.get("available") is True
    trend_has_unconfirmed = trend_avail and isinstance(trend_obj.get("unconfirmed"), list)

    trend_new_keys: set[RiskKey] = set()
    trend_cont_keys: set[RiskKey] = set()
    trend_resolved_rows: dict[RiskKey, dict[str, Any]] = {}
    trend_unconfirmed_rows: dict[RiskKey, dict[str, Any]] = {}

    if trend_avail:
        for row in trend_obj.get("new") or []:
            if isinstance(row, dict):
                for key in risk_keys(row):
                    trend_new_keys.add(key)
        for row in trend_obj.get("continuing") or []:
            if isinstance(row, dict):
                for key in risk_keys(row):
                    trend_cont_keys.add(key)
        for row in trend_obj.get("resolved") or []:
            if isinstance(row, dict):
                for key in risk_keys(row):
                    trend_resolved_rows[key] = row
        if trend_has_unconfirmed:
            for row in trend_obj.get("unconfirmed") or []:
                if isinstance(row, dict):
                    for key in risk_keys(row):
                        trend_unconfirmed_rows[key] = row

    # 1. Active risks present in today's analysis.json
    active_by_key: dict[RiskKey, dict[str, Any]] = {}
    raw_risks = analysis.get("risks")
    if isinstance(raw_risks, list):
        for row in raw_risks:
            if not isinstance(row, dict):
                continue
            for key in risk_keys(row):
                dev_id, code, port_key = key
                sev = _as_text(row.get("severity"))
                consec: int | None = None
                per_port_days = row.get("port_consecutive_days")
                if port_key and isinstance(per_port_days, dict) and port_key in per_port_days:
                    consec = _as_int(per_port_days[port_key])
                if consec is None:
                    consec = _as_int(row.get("consecutive_days"))
                rep = _repeat_for_port_key(row, port_key)
                if rep is None:
                    rep = _as_int(row.get("repeat_count"))
                ded = _as_int(row.get("deduction"))
                row_trend = _as_text(row.get("trend"))

                existing = active_by_key.get(key)
                if existing is None:
                    active_by_key[key] = {
                        "severity": sev,
                        "consecutive_days": consec,
                        "repeat_count": rep,
                        "deduction": ded,
                        "row_trend": row_trend,
                    }
                else:
                    existing["severity"] = _worst_severity(existing["severity"], sev)
                    if consec is not None and (
                        existing["consecutive_days"] is None
                        or consec > existing["consecutive_days"]
                    ):
                        existing["consecutive_days"] = consec
                    if rep is not None and (
                        existing["repeat_count"] is None or rep > existing["repeat_count"]
                    ):
                        existing["repeat_count"] = rep
                    if ded is not None and (
                        existing["deduction"] is None or ded > existing["deduction"]
                    ):
                        existing["deduction"] = ded

    for key in sorted(active_by_key):
        dev_id, code, port_key = key
        info = active_by_key[key]
        if key in trend_cont_keys or key in open_risks:
            trend_status = "continuing"
        elif key in trend_new_keys:
            trend_status = "new"
        elif info["row_trend"] in ("new", "continuing"):
            trend_status = str(info["row_trend"])
        else:
            trend_status = "new"

        rows_to_insert.append(
            (
                day_key,
                dev_id,
                code,
                port_key,
                "active",
                info["severity"],
                trend_status,
                None,
                info["consecutive_days"],
                info["repeat_count"],
                info["deduction"],
            )
        )
        open_risks[key] = _OpenRisk(
            severity=info["severity"],
            prior_unread=frozenset(today_eval.unread.get(dev_id, ())),
        )

    # 2. Previously open risks (plus day-1 trend resolved/unconfirmed) absent today
    disappeared_keys = (
        set(open_risks) | set(trend_resolved_rows) | set(trend_unconfirmed_rows)
    ) - set(active_by_key)

    for key in sorted(disappeared_keys):
        dev_id, code, port_key = key
        prev_open = open_risks.get(key)
        prior_unread = (
            set(prev_open.prior_unread)
            if (prev_open is not None and prev_open.prior_unread is not None)
            else None
        )
        if trend_has_unconfirmed and key in trend_unconfirmed_rows:
            t_row = trend_unconfirmed_rows[key]
            reason = (
                _as_text(t_row.get("reason"))
                or disappearance_reason(
                    today_eval, dev_id, code, prior_unread=prior_unread
                )
                or REASON_NOT_EVALUATED
            )
            state = "unconfirmed"
            trend_status = "unconfirmed"
            unconfirmed_reason: str | None = reason
        elif trend_has_unconfirmed and key in trend_resolved_rows:
            state = "resolved"
            trend_status = "resolved"
            unconfirmed_reason = None
        else:
            reason_opt = disappearance_reason(
                today_eval, dev_id, code, prior_unread=prior_unread
            )
            if reason_opt is None:
                state = "resolved"
                trend_status = "resolved"
                unconfirmed_reason = None
            else:
                state = "unconfirmed"
                trend_status = "unconfirmed"
                unconfirmed_reason = reason_opt

        sev = (
            (prev_open.severity if prev_open is not None else None)
            or _as_text((trend_unconfirmed_rows.get(key) or {}).get("severity"))
            or _as_text((trend_resolved_rows.get(key) or {}).get("severity"))
        )
        rows_to_insert.append(
            (
                day_key,
                dev_id,
                code,
                port_key,
                state,
                sev,
                trend_status,
                unconfirmed_reason,
                None,
                None,
                None,
            )
        )
        if state == "resolved":
            open_risks.pop(key, None)
        elif key not in open_risks:
            open_risks[key] = _OpenRisk(severity=sev, prior_unread=None)

    if rows_to_insert:
        conn.executemany(
            """
            INSERT INTO risk_facts (
              day, device_id, code, port, state, severity,
              trend_status, unconfirmed_reason, consecutive_days,
              repeat_count, deduction
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )


def _backfill_day_v4_facts(
    conn: sqlite3.Connection,
    day: date,
    *,
    root: Path,
    inventory_by_id: Mapping[str, Mapping[str, Any]],
    open_risks: dict[RiskKey, _OpenRisk],
    prev_port_snapshots: dict[str, PortDaySnapshot] | None = None,
    backup_dates: Sequence[date] | None = None,
    prev_backup_states: dict[str, _BackupDeviceState] | None = None,
    backup_dir_names: dict[date, frozenset[str] | None] | None = None,
) -> None:
    """Populate ``device_metrics``, ``risk_facts``, and ``port_transitions`` for an already-indexed day (v3->v4)."""
    statuses: dict[str, dict[str, str | None]] = {}
    for profile in _PROFILES:
        _, statuses[profile] = _profile_day_data(root, day, profile)

    analysis_path = daily_analysis_file(day, root)
    analysis_raw = _load_json(analysis_path) if analysis_path.is_file() else None
    analysis = analysis_raw if is_valid_analysis(analysis_raw) else None
    risks = _risk_by_device(analysis)

    inspected_raw_map: dict[str, dict[str, Any]] = {}
    risks_by_device: dict[str, list[dict[str, Any]]] = {}
    if analysis is not None:
        for row in analysis.get("inspected") or []:
            if not isinstance(row, dict):
                continue
            dev_id = str(row.get("device_id") or "").strip()
            if dev_id:
                inspected_raw_map[dev_id] = row
        for row in analysis.get("risks") or []:
            if not isinstance(row, dict):
                continue
            dev_id = str(row.get("device_id") or "").strip()
            if dev_id:
                risks_by_device.setdefault(dev_id, []).append(row)

    interfaces_by_device = _write_day_device_metrics(
        conn,
        day,
        root=root,
        statuses=statuses,
        analysis=analysis,
        risks=risks,
        inspected_raw_map=inspected_raw_map,
        risks_by_device=risks_by_device,
        inventory_by_id=inventory_by_id,
        backup_dates=backup_dates,
        prev_backup_states=prev_backup_states,
        backup_dir_names=backup_dir_names,
    )
    _write_day_risk_facts(
        conn,
        day,
        root=root,
        analysis=analysis,
        open_risks=open_risks,
    )
    _write_day_port_transitions(
        conn,
        day,
        root=root,
        basic_statuses=statuses["basic"],
        interfaces_by_device=interfaces_by_device,
        prev_port_snapshots=prev_port_snapshots,
    )


def rebuild_day(
    conn: sqlite3.Connection,
    day: date,
    *,
    root: Path,
    rebuilt_at: datetime | None = None,
    program_root: Path | None = None,
    inventory_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    open_risks: dict[RiskKey, _OpenRisk] | None = None,
    prev_port_snapshots: dict[str, PortDaySnapshot] | None = None,
    backup_dates: Sequence[date] | None = None,
    prev_backup_states: dict[str, _BackupDeviceState] | None = None,
    backup_dir_names: dict[date, frozenset[str] | None] | None = None,
    commit: bool = True,
) -> None:
    """Replace index rows for one calendar day. Missing folders do not raise."""
    day_key = day.isoformat()
    stamp = (rebuilt_at or datetime.now()).replace(microsecond=0).isoformat(
        sep=" "
    )
    data_dir = data_day_dir(day, root)
    reports_dir = reports_day_dir(day, root)
    data_present = data_dir.is_dir()
    reports_present = reports_dir.is_dir()

    counts: dict[str, dict[str, int | None]] = {}
    statuses: dict[str, dict[str, str | None]] = {}
    for profile in _PROFILES:
        counts[profile], statuses[profile] = _profile_day_data(root, day, profile)

    analysis_path = daily_analysis_file(day, root)
    html_path = daily_inspection_html_file(day, root)
    xlsx_path = registration_xlsx_file(day, root)
    has_analysis_file = analysis_path.is_file()
    analysis_raw = _load_json(analysis_path) if has_analysis_file else None
    analysis = analysis_raw if is_valid_analysis(analysis_raw) else None
    risks = _risk_by_device(analysis)

    inspected_count: int | None = None
    high_risk_count: int | None = None
    info_risk_count: int | None = None
    risk_total: int | None = None
    healthy_devices: int | None = None
    healthy_rate: int | None = None
    analysis_risk_level: str | None = None

    inspected_raw_map: dict[str, dict[str, Any]] = {}
    inspected_map: dict[str, dict[str, Any]] = {}
    risks_by_device: dict[str, list[dict[str, Any]]] = {}
    warnings_by_device: dict[str, list[dict[str, Any]]] = {}

    if analysis is not None:
        raw_inspected = analysis.get("inspected")
        inspected_list = raw_inspected if isinstance(raw_inspected, list) else []
        inspected_count = _as_int(analysis.get("inspected_count"))
        if inspected_count is None:
            inspected_count = len(inspected_list)

        healthy_devices, healthy_rate = analysis_fleet_health(analysis)
        level_raw = analysis.get("risk_level")
        analysis_risk_level = str(level_raw).strip() if level_raw is not None else None

        # Precompute risk counts based on device risk rollups
        high_ids = {d for d, r in risks.items() if r in _HIGH_RISK}
        info_ids = {d for d, r in risks.items() if r == "P3"}
        high_risk_count = len(high_ids)
        info_risk_count = len(info_ids)
        risk_total = len(high_ids | info_ids)

        for row in inspected_list:
            if not isinstance(row, dict):
                continue
            dev_id = str(row.get("device_id") or "").strip()
            if not dev_id:
                continue
            inspected_raw_map[dev_id] = row
            projected = {
                k: row[k]
                for k in _INSPECTED_PROJECTION_KEYS
                if k in row and row[k] is not None
            }
            inspected_map[dev_id] = projected

        raw_risks = analysis.get("risks")
        risks_list = raw_risks if isinstance(raw_risks, list) else []
        for row in risks_list:
            if not isinstance(row, dict):
                continue
            dev_id = str(row.get("device_id") or "").strip()
            if not dev_id:
                continue
            risks_by_device.setdefault(dev_id, []).append(row)
            if "clock_unreliable" in row or "device_recorded_time" in row:
                if dev_id not in inspected_map:
                    inspected_map[dev_id] = {}
                if "clock_unreliable" in row and "clock_unreliable" not in inspected_map[dev_id]:
                    b = _as_bool(row.get("clock_unreliable"))
                    if b is not None:
                        inspected_map[dev_id]["clock_unreliable"] = b
                if "device_recorded_time" in row and "device_recorded_time" not in inspected_map[dev_id]:
                    t = str(row.get("device_recorded_time") or "").strip()
                    if t:
                        inspected_map[dev_id]["device_recorded_time"] = t

        raw_warns = analysis.get("parse_warnings")
        warns_list = raw_warns if isinstance(raw_warns, list) else []
        for row in warns_list:
            if not isinstance(row, dict):
                continue
            dev_id = str(row.get("device_id") or "").strip()
            if not dev_id:
                continue
            warnings_by_device.setdefault(dev_id, []).append(row)

    device_ids: set[str] = set()
    device_ids.update(statuses["basic"])
    device_ids.update(statuses["standard"])
    device_ids.update(risks)
    device_ids.update(inspected_map)
    device_ids.update(risks_by_device)
    device_ids.update(warnings_by_device)

    conn.execute("DELETE FROM device_index WHERE day = ?", (day_key,))
    conn.execute("DELETE FROM day_index WHERE day = ?", (day_key,))
    conn.execute(
        """
        INSERT INTO day_index (
          day, data_present, reports_present,
          basic_eligible, basic_attempted, basic_succeeded, basic_failed,
          standard_eligible, standard_attempted, standard_succeeded, standard_failed,
          has_analysis_json, has_daily_inspection_html, has_registration_xlsx,
          rebuilt_at, inspected_count, high_risk_count, info_risk_count, risk_total,
          healthy_devices, healthy_rate, analysis_risk_level
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            day_key,
            int(data_present),
            int(reports_present),
            counts["basic"]["eligible"],
            counts["basic"]["attempted"],
            counts["basic"]["succeeded"],
            counts["basic"]["failed"],
            counts["standard"]["eligible"],
            counts["standard"]["attempted"],
            counts["standard"]["succeeded"],
            counts["standard"]["failed"],
            int(has_analysis_file),
            int(html_path.is_file()),
            int(xlsx_path.is_file()),
            stamp,
            inspected_count,
            high_risk_count,
            info_risk_count,
            risk_total,
            healthy_devices,
            healthy_rate,
            analysis_risk_level,
        ),
    )
    for device_id in sorted(device_ids):
        inspected_val = (
            json.dumps(inspected_map[device_id], ensure_ascii=False)
            if device_id in inspected_map
            else None
        )
        risks_val = (
            json.dumps(risks_by_device[device_id], ensure_ascii=False)
            if device_id in risks_by_device
            else None
        )
        warns_val = (
            json.dumps(warnings_by_device[device_id], ensure_ascii=False)
            if device_id in warnings_by_device
            else None
        )
        warn_cnt = len(warnings_by_device[device_id]) if device_id in warnings_by_device else 0

        conn.execute(
            """
            INSERT INTO device_index (
              day, device_id, basic_status, standard_status, risk_level,
              inspected, risks, parse_warnings, parse_warning_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                day_key,
                device_id,
                statuses["basic"].get(device_id),
                statuses["standard"].get(device_id),
                risks.get(device_id),
                inspected_val,
                risks_val,
                warns_val,
                warn_cnt,
            ),
        )
    inv_map = (
        inventory_by_id
        if inventory_by_id is not None
        else _load_inventory_by_id(root, program_root=program_root)
    )
    active_open_risks = (
        open_risks
        if open_risks is not None
        else _load_open_risks_before(conn, day_key, root=root)
    )
    interfaces_by_device = _write_day_device_metrics(
        conn,
        day,
        root=root,
        statuses=statuses,
        analysis=analysis,
        risks=risks,
        inspected_raw_map=inspected_raw_map,
        risks_by_device=risks_by_device,
        inventory_by_id=inv_map,
        backup_dates=backup_dates,
        prev_backup_states=prev_backup_states,
        backup_dir_names=backup_dir_names,
    )
    _write_day_risk_facts(
        conn,
        day,
        root=root,
        analysis=analysis,
        open_risks=active_open_risks,
    )
    _write_day_port_transitions(
        conn,
        day,
        root=root,
        basic_statuses=statuses["basic"],
        interfaces_by_device=interfaces_by_device,
        prev_port_snapshots=prev_port_snapshots,
    )
    if commit:
        conn.commit()
    _write_day_quality_rows(
        conn, day, root=root, stamp=stamp, program_root=program_root, commit=commit
    )


def _has_day_quality_inputs(day: date, root: Path) -> bool:
    """Return True when ``data/<day>/`` contains summary files or device dirs."""
    day_dir = data_day_dir(day, root)
    if not day_dir.is_dir():
        return False
    try:
        for entry in day_dir.iterdir():
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                return True
            if entry.is_file() and entry.name in (
                "summary_basic.json",
                "summary_standard.json",
                "summary.json",
            ):
                return True
    except OSError:
        return False
    return False


def _write_day_quality_rows(
    conn: sqlite3.Connection,
    day: date,
    *,
    root: Path,
    stamp: str,
    program_root: Path | None = None,
    commit: bool = True,
) -> None:
    """Populate ``quality_day`` and ``quality_device`` for one day (LAN-282).

    Prefers an existing valid ``reports/<day>/quality.json`` so demo roots and
    days whose ``raw/`` later expired preserve their measured completeness.
    Falls back to on-the-fly ``evaluate_day()`` when ``data/<day>/`` exists
    without ``quality.json`` (e.g. historical backfill on v3->v4 upgrade).
    Evaluator errors are isolated so they never block ``day_index`` /
    ``device_index``; SQLite errors propagate so temp-DB atomic replace aborts.
    """
    day_key = day.isoformat()
    conn.execute("DELETE FROM quality_device WHERE day = ?", (day_key,))
    conn.execute("DELETE FROM quality_day WHERE day = ?", (day_key,))

    payload: dict[str, Any] | None = None
    try:
        payload = load_day_quality(day, root=root)
        if payload is None and _has_day_quality_inputs(day, root):
            payload = evaluate_day(day, root=root, program_root=program_root)
    except Exception as exc:  # noqa: BLE001 — quality failure must not break core index
        print(
            f"[warn] quality index skipped for {day_key}: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        if commit:
            conn.commit()
        return

    if payload is None:
        if commit:
            conn.commit()
        return

    eval_stamp = str(payload.get("generated_at") or stamp)
    q_schema_ver = int(payload.get("schema_version") or 1)
    groups_by_profile: dict[str, list[dict[str, Any]]] = {p: [] for p in _PROFILES}
    for grp in payload.get("groups") or ():
        if isinstance(grp, dict) and grp.get("profile") in groups_by_profile:
            groups_by_profile[str(grp["profile"])].append(grp)

    profiles_map = payload.get("profiles") or {}
    for profile in _PROFILES:
        pblock = profiles_map.get(profile)
        if not isinstance(pblock, dict):
            continue
        dims = pblock.get("dimensions")
        if not isinstance(dims, dict):
            continue
        c1 = dims["collection_success"]
        c2 = dims["command_success"]
        c3 = dims["output_completeness"]
        c4 = dims["parse_success"]
        c5 = dims["field_coverage"]
        c6 = dims["unknown_content"]
        c7 = dims["capability_coverage"]
        conn.execute(
            """
            INSERT INTO quality_day (
              day, profile, schema_version, evaluated_at, device_count,
              collection_ok, collection_attempted, collection_rate,
              command_ok, command_applicable, command_excluded, command_rate,
              output_complete, output_verifiable, output_raw_expired, output_rate, output_status,
              parse_accepted, parse_evaluated, parse_ok, parse_field_missing,
              parse_partial, parse_failed, parse_not_evaluated, parse_rate,
              field_present, field_applicable, field_rate,
              unknown_lines, candidate_lines, unknown_rate, unknown_tokens,
              capability_evaluated, capability_applicable, capability_excluded, capability_rate,
              groups_json
            ) VALUES (
              ?, ?, ?, ?, ?,
              ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?, ?,
              ?
            )
            """,
            (
                day_key,
                profile,
                q_schema_ver,
                eval_stamp,
                int(pblock.get("device_count") or 0),
                int(c1["numerator"]),
                int(c1["denominator"]),
                c1.get("rate"),
                int(c2["numerator"]),
                int(c2["denominator"]),
                int(c2.get("excluded_count") or 0),
                c2.get("rate"),
                int(c3["numerator"]),
                int(c3["denominator"]),
                int(c3.get("raw_expired_count") or 0),
                c3.get("rate"),
                str(c3.get("status") or "not_evaluated"),
                int(c4["numerator"]),
                int(c4["denominator"]),
                int(c4.get("ok_count") or 0),
                int(c4.get("field_missing_count") or 0),
                int(c4.get("parse_partial_count") or 0),
                int(c4.get("parse_failed_count") or 0),
                int(c4.get("not_evaluated_count") or 0),
                c4.get("rate"),
                int(c5["numerator"]),
                int(c5["denominator"]),
                c5.get("rate"),
                int(c6["numerator"]),
                int(c6["denominator"]),
                c6.get("rate"),
                json.dumps(c6.get("unknown_tokens") or [], ensure_ascii=False),
                int(c7["numerator"]),
                int(c7["denominator"]),
                int(c7.get("excluded_count") or 0),
                c7.get("rate"),
                json.dumps(groups_by_profile[profile], ensure_ascii=False),
            ),
        )

    for rec in payload.get("devices") or ():
        if not isinstance(rec, dict):
            continue
        dev_id = str(rec.get("device_id") or "").strip()
        profile = str(rec.get("profile") or "").strip()
        if not dev_id or profile not in _PROFILES:
            continue
        dims = rec.get("dimensions")
        if not isinstance(dims, dict):
            continue
        c1 = dims["collection_success"]
        c2 = dims["command_success"]
        c3 = dims["output_completeness"]
        c4 = dims["parse_success"]
        c5 = dims["field_coverage"]
        c6 = dims["unknown_content"]
        c7 = dims["capability_coverage"]
        details = {
            "excluded_reasons": {
                k: dims[k]["excluded_reasons"]
                for k in _QUALITY_DIM_KEYS
                if dims[k].get("excluded_reasons")
            },
            "not_evaluated_reasons": {
                k: dims[k]["not_evaluated_reason"]
                for k in _QUALITY_DIM_KEYS
                if dims[k].get("not_evaluated_reason")
            },
            "missing_fields": dims["field_coverage"].get("missing_fields") or [],
            "inventory_fallback_fields": dims["field_coverage"].get("inventory_fallback_fields") or [],
            "command_fallback_fields": dims["field_coverage"].get("command_fallback_fields") or [],
            "partial_sections": dims["parse_success"].get("partial_sections") or [],
            "failed_sections": dims["parse_success"].get("failed_sections") or [],
            "uncovered_sections": dims["capability_coverage"].get("uncovered_sections") or [],
            "unknown_tokens_by_section": dims["unknown_content"].get("unknown_tokens_by_section") or {},
        }
        conn.execute(
            """
            INSERT INTO quality_device (
              day, device_id, profile, vendor, model, software_version, device_type,
              collection_ok, collection_attempted, collection_rate, collection_status,
              command_ok, command_applicable, command_excluded, command_rate, command_status,
              output_complete, output_verifiable, output_raw_expired, output_rate, output_status,
              parse_accepted, parse_evaluated, parse_ok, parse_field_missing,
              parse_partial, parse_failed, parse_not_evaluated, parse_rate, parse_status,
              field_present, field_applicable, field_rate, field_status,
              unknown_lines, candidate_lines, unknown_rate, unknown_status, unknown_tokens,
              capability_evaluated, capability_applicable, capability_excluded, capability_rate, capability_status,
              details_json
            ) VALUES (
              ?, ?, ?, ?, ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?, ?, ?,
              ?, ?, ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?, ?, ?,
              ?, ?, ?, ?,
              ?, ?, ?, ?, ?,
              ?, ?, ?, ?, ?,
              ?
            )
            """,
            (
                day_key,
                dev_id,
                profile,
                str(rec.get("vendor") or "unknown"),
                str(rec.get("model") or "unknown"),
                str(rec.get("software_version") or "unknown"),
                str(rec.get("device_type") or "unknown"),
                int(c1["numerator"]),
                int(c1["denominator"]),
                c1.get("rate"),
                str(c1.get("status") or "not_evaluated"),
                int(c2["numerator"]),
                int(c2["denominator"]),
                int(c2.get("excluded_count") or 0),
                c2.get("rate"),
                str(c2.get("status") or "not_evaluated"),
                int(c3["numerator"]),
                int(c3["denominator"]),
                int(c3.get("raw_expired_count") or 0),
                c3.get("rate"),
                str(c3.get("status") or "not_evaluated"),
                int(c4["numerator"]),
                int(c4["denominator"]),
                int(c4.get("ok_count") or 0),
                int(c4.get("field_missing_count") or 0),
                int(c4.get("parse_partial_count") or 0),
                int(c4.get("parse_failed_count") or 0),
                int(c4.get("not_evaluated_count") or 0),
                c4.get("rate"),
                str(c4.get("status") or "not_evaluated"),
                int(c5["numerator"]),
                int(c5["denominator"]),
                c5.get("rate"),
                str(c5.get("status") or "not_evaluated"),
                int(c6["numerator"]),
                int(c6["denominator"]),
                c6.get("rate"),
                str(c6.get("status") or "not_evaluated"),
                json.dumps(c6.get("unknown_tokens") or [], ensure_ascii=False),
                int(c7["numerator"]),
                int(c7["denominator"]),
                int(c7.get("excluded_count") or 0),
                c7.get("rate"),
                str(c7.get("status") or "not_evaluated"),
                json.dumps(details, ensure_ascii=False),
            ),
        )
    if commit:
        conn.commit()


def _verify_schema_version(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'version'"
    ).fetchone()
    found = str(row[0]) if row and row[0] is not None else None
    if found != SCHEMA_VERSION:
        raise sqlite3.DatabaseError(
            f"unexpected cockpit index schema version: {found!r} != {SCHEMA_VERSION!r}"
        )
    tables = {
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    missing = sorted(_V4_REQUIRED_TABLES - tables)
    if missing:
        raise sqlite3.DatabaseError(
            f"cockpit index v{SCHEMA_VERSION} missing required tables: {', '.join(missing)}"
        )


def _rebuild_index_unlocked(
    root: Path,
    *,
    day: date | None = None,
    all_days: bool = False,
    now: datetime | None = None,
    index_path: Path | None = None,
    program_root: Path | None = None,
) -> RebuildResult:
    """Internal unlocked rebuild implementation. Caller must hold ``index_write_lock``."""
    if all_days and day is not None:
        raise ValueError("--date and --all-days are mutually exclusive")
    path = index_path or cockpit_index_file(root)
    assert_index_lock_held(path)
    stamp = now or datetime.now()
    state = _inspect_existing_index(path)
    tmp_path = _make_temp_db_path(path)
    tmp_conn: sqlite3.Connection | None = None
    recovered_all_days = False

    def _build_all_days(
        conn: sqlite3.Connection,
        extra_day: date | None,
        *,
        prune_missing: bool = True,
    ) -> list[date]:
        discovered = discover_days(root)
        target_days = (
            sorted(set(discovered) | {extra_day}) if extra_day is not None else discovered
        )
        inv_by_id = _load_inventory_by_id(root, program_root=program_root)
        open_risks: dict[RiskKey, _OpenRisk] = {}
        prev_port_snapshots: dict[str, PortDaySnapshot] = {}
        all_backup_dates = list_backup_dates(root)
        prev_backup_states: dict[str, _BackupDeviceState] = {}
        backup_dir_names: dict[date, frozenset[str] | None] = {}
        for item in target_days:
            rebuild_day(
                conn,
                item,
                root=root,
                rebuilt_at=stamp,
                program_root=program_root,
                inventory_by_id=inv_by_id,
                open_risks=open_risks,
                prev_port_snapshots=prev_port_snapshots,
                backup_dates=all_backup_dates,
                prev_backup_states=prev_backup_states,
                backup_dir_names=backup_dir_names,
                commit=False,
            )
        if prune_missing:
            keep = {d.isoformat() for d in target_days}
            if keep:
                placeholders = ",".join("?" for _ in keep)
                keep_tuple = tuple(keep)
                for table in ("device_index", "day_index", *_DAY_KEYED_V4_TABLES):
                    conn.execute(
                        f"DELETE FROM {table} WHERE day NOT IN ({placeholders})",
                        keep_tuple,
                    )
            else:
                for table in ("device_index", "day_index", *_DAY_KEYED_V4_TABLES):
                    conn.execute(f"DELETE FROM {table}")
        conn.commit()
        return target_days

    try:
        if all_days or state == "corrupt":
            target_extra = None if all_days else (day or date.today())
            if state == "corrupt":
                recovered_all_days = True
            tmp_conn = _open_temp_db(tmp_path)
            days = _build_all_days(tmp_conn, target_extra, prune_missing=True)
            if state == "corrupt":
                print(
                    f"[warn] cockpit index corrupted ({path}); rebuilding full history ({len(days)} day(s))",
                    file=sys.stderr,
                )
        elif state == "missing":
            target = day or date.today()
            days = [target]
            tmp_conn = _open_temp_db(tmp_path)
            rebuild_day(
                tmp_conn,
                target,
                root=root,
                rebuilt_at=stamp,
                program_root=program_root,
            )
        else:
            target = day or date.today()
            existing_ver = _read_existing_schema_version(path)
            try:
                tmp_conn = _backup_db_to_temp(path, tmp_path)
            except sqlite3.Error as err:
                if not _is_confirmed_corruption(err):
                    raise
                _remove_db_files(tmp_path)
                tmp_path = _make_temp_db_path(path)
                recovered_all_days = True
                tmp_conn = _open_temp_db(tmp_path)
                days = _build_all_days(tmp_conn, target, prune_missing=True)
                print(
                    f"[warn] cockpit index corrupted ({path}); rebuilding full history ({len(days)} day(s))",
                    file=sys.stderr,
                )
            else:
                if existing_ver is not None and existing_ver < int(SCHEMA_VERSION):
                    # Single-step schema upgrade (e.g. v3 -> v4): rebuild target
                    # day and backfill historical v4 tables (quality, device_metrics,
                    # risk_facts) in ascending day order without clobbering existing
                    # day/device rows.
                    existing_days = {
                        str(row[0])
                        for row in tmp_conn.execute("SELECT day FROM day_index").fetchall()
                    }
                    stamp_str = stamp.replace(microsecond=0).isoformat(sep=" ")
                    discovered = discover_days(root)
                    target_days = sorted(set(discovered) | {target})
                    inv_by_id = _load_inventory_by_id(root, program_root=program_root)
                    open_risks: dict[RiskKey, _OpenRisk] = {}
                    prev_port_snapshots: dict[str, PortDaySnapshot] = {}
                    all_backup_dates = list_backup_dates(root)
                    prev_backup_states: dict[str, _BackupDeviceState] = {}
                    backup_dir_names: dict[date, frozenset[str] | None] = {}
                    for item in target_days:
                        if item == target or item.isoformat() not in existing_days:
                            rebuild_day(
                                tmp_conn,
                                item,
                                root=root,
                                rebuilt_at=stamp,
                                program_root=program_root,
                                inventory_by_id=inv_by_id,
                                open_risks=open_risks,
                                prev_port_snapshots=prev_port_snapshots,
                                backup_dates=all_backup_dates,
                                prev_backup_states=prev_backup_states,
                                backup_dir_names=backup_dir_names,
                                commit=False,
                            )
                        else:
                            _backfill_day_v4_facts(
                                tmp_conn,
                                item,
                                root=root,
                                inventory_by_id=inv_by_id,
                                open_risks=open_risks,
                                prev_port_snapshots=prev_port_snapshots,
                                backup_dates=all_backup_dates,
                                prev_backup_states=prev_backup_states,
                                backup_dir_names=backup_dir_names,
                            )
                            _write_day_quality_rows(
                                tmp_conn,
                                item,
                                root=root,
                                stamp=stamp_str,
                                program_root=program_root,
                                commit=False,
                            )
                    tmp_conn.commit()
                    days = target_days
                else:
                    days = [target]
                    rebuild_day(
                        tmp_conn,
                        target,
                        root=root,
                        rebuilt_at=stamp,
                        program_root=program_root,
                    )

        _verify_schema_version(tmp_conn)
        _settle_journal_for_readers(tmp_conn)
        tmp_conn.close()
        tmp_conn = None
        _atomic_replace_db(tmp_path, path)
        return RebuildResult(
            index_path=path,
            days=tuple(days),
            recovered_all_days=recovered_all_days,
        )
    except BaseException:
        if tmp_conn is not None:
            tmp_conn.close()
        _remove_db_files(tmp_path)
        raise


def rebuild_index(
    root: Path,
    *,
    day: date | None = None,
    all_days: bool = False,
    now: datetime | None = None,
    index_path: Path | None = None,
    lock_timeout_s: float = DEFAULT_INDEX_LOCK_TIMEOUT_S,
    program_root: Path | None = None,
) -> RebuildResult:
    """Build the cockpit index into a temp DB, settle to DELETE, and replace atomically.

    Serializes all writers via ``index_write_lock`` for the entire inspect,
    backup, modify, verify, settle, and replace lifecycle. If the live index is
    corrupted, rebuilds all surviving days from disk instead of wiping history
    to only the requested day. On any failure before replace, the existing
    database file is left untouched.
    """
    if all_days and day is not None:
        raise ValueError("--date and --all-days are mutually exclusive")
    path = index_path or cockpit_index_file(root)
    with index_write_lock(path, timeout_s=lock_timeout_s):
        return _rebuild_index_unlocked(
            root,
            day=day,
            all_days=all_days,
            now=now,
            index_path=path,
            program_root=program_root,
        )


def _date_dir_names(parent: Path) -> set[str]:
    if not parent.is_dir():
        return set()
    names: set[str] = set()
    try:
        entries = list(parent.iterdir())
    except OSError:
        return set()
    for entry in entries:
        if not entry.is_dir():
            continue
        if day_from_dirname(entry.name) is not None:
            names.add(entry.name)
    return names


def _prune_index_days_dry_run(
    root: Path,
    *,
    path: Path,
    date_ref: date,
    ignore_data_days: set[str] | None = None,
    ignore_report_days: set[str] | None = None,
) -> list[str]:
    if not path.is_file():
        return []
    data_days = _date_dir_names(root / "data") - (ignore_data_days or set())
    report_days = _date_dir_names(root / "reports") - (ignore_report_days or set())
    keep_days = data_days | report_days
    ref_key = date_ref.isoformat()
    ro_conn: sqlite3.Connection | None = None
    try:
        ro_conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        ro_conn.execute("PRAGMA busy_timeout=5000;")
        rows = ro_conn.execute("SELECT day FROM day_index ORDER BY day").fetchall()
        return [
            str(row[0])
            for row in rows
            if str(row[0]) < ref_key and str(row[0]) not in keep_days
        ]
    except (OSError, sqlite3.Error) as exc:
        print(
            f"[warn] dry-run index prune skipped ({path}): {exc}",
            file=sys.stderr,
        )
        return []
    finally:
        if ro_conn is not None:
            ro_conn.close()


def _prune_index_days_unlocked(
    root: Path,
    *,
    date_ref: date,
    ignore_data_days: set[str] | None = None,
    ignore_report_days: set[str] | None = None,
    index_path: Path | None = None,
) -> list[str]:
    """Internal unlocked prune implementation. Caller must hold ``index_write_lock``."""
    path = index_path or cockpit_index_file(root)
    assert_index_lock_held(path)
    if not path.is_file():
        return []
    data_days = _date_dir_names(root / "data") - (ignore_data_days or set())
    report_days = _date_dir_names(root / "reports") - (ignore_report_days or set())
    keep_days = data_days | report_days
    ref_key = date_ref.isoformat()

    state = _inspect_existing_index(path)
    if state == "missing":
        return []
    if state == "corrupt":
        _rebuild_index_unlocked(root, all_days=True, index_path=path)
        return []

    src_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(path), timeout=5.0)
        src_conn.execute("PRAGMA busy_timeout=5000;")
        rows = src_conn.execute(
            "SELECT day, data_present FROM day_index ORDER BY day"
        ).fetchall()
    finally:
        if src_conn is not None:
            src_conn.close()

    ghost_days = sorted(
        str(day_val)
        for day_val, _ in rows
        if str(day_val) < ref_key and str(day_val) not in keep_days
    )
    clear_data_present = sorted(
        str(day_val)
        for day_val, dp in rows
        if int(dp or 0) == 1 and str(day_val) not in data_days and str(day_val) in report_days
    )
    if not ghost_days and not clear_data_present:
        return []

    existing_ver = _read_existing_schema_version(path)
    tmp_path = _make_temp_db_path(path)
    tmp_conn: sqlite3.Connection | None = None
    try:
        tmp_conn = _backup_db_to_temp(path, tmp_path)
        if ghost_days:
            placeholders = ",".join("?" for _ in ghost_days)
            ghost_tuple = tuple(ghost_days)
            for table in ("device_index", "day_index", *_DAY_KEYED_V4_TABLES):
                tmp_conn.execute(
                    f"DELETE FROM {table} WHERE day IN ({placeholders})",
                    ghost_tuple,
                )
        if clear_data_present:
            placeholders = ",".join("?" for _ in clear_data_present)
            tmp_conn.execute(
                f"UPDATE day_index SET data_present = 0 WHERE day IN ({placeholders})",
                tuple(clear_data_present),
            )
        if existing_ver is not None and existing_ver < int(SCHEMA_VERSION):
            stamp_str = datetime.now().replace(microsecond=0).isoformat(sep=" ")
            inv_by_id = _load_inventory_by_id(root)
            open_risks: dict[RiskKey, _OpenRisk] = {}
            prev_port_snapshots: dict[str, PortDaySnapshot] = {}
            all_backup_dates = list_backup_dates(root)
            prev_backup_states: dict[str, _BackupDeviceState] = {}
            backup_dir_names: dict[date, frozenset[str] | None] = {}
            for day_name in sorted(keep_days):
                parsed = day_from_dirname(day_name)
                if parsed is not None:
                    _backfill_day_v4_facts(
                        tmp_conn,
                        parsed,
                        root=root,
                        inventory_by_id=inv_by_id,
                        open_risks=open_risks,
                        prev_port_snapshots=prev_port_snapshots,
                        backup_dates=all_backup_dates,
                        prev_backup_states=prev_backup_states,
                        backup_dir_names=backup_dir_names,
                    )
                    _write_day_quality_rows(
                        tmp_conn, parsed, root=root, stamp=stamp_str, commit=False
                    )
        tmp_conn.commit()
        _verify_schema_version(tmp_conn)
        _settle_journal_for_readers(tmp_conn)
        tmp_conn.close()
        tmp_conn = None
        _atomic_replace_db(tmp_path, path)
        return ghost_days
    except BaseException:
        if tmp_conn is not None:
            tmp_conn.close()
        _remove_db_files(tmp_path)
        raise


def prune_index_days(
    root: Path,
    *,
    date_ref: date,
    dry_run: bool = False,
    ignore_data_days: set[str] | None = None,
    ignore_report_days: set[str] | None = None,
    index_path: Path | None = None,
    lock_timeout_s: float = DEFAULT_INDEX_LOCK_TIMEOUT_S,
) -> list[str]:
    """Remove expired ghost rows from ``cockpit.sqlite`` via temp-DB atomic replace.

    Never creates an index file. Days with ``day >= date_ref`` or still present
    in surviving ``data/`` or ``reports/`` directories are kept. Days whose
    ``data/`` expired while ``reports/`` remains have ``data_present`` set to 0.
    Non-dry-run executions hold ``index_write_lock`` for the full lifecycle.
    """
    path = index_path or cockpit_index_file(root)
    if dry_run:
        return _prune_index_days_dry_run(
            root,
            path=path,
            date_ref=date_ref,
            ignore_data_days=ignore_data_days,
            ignore_report_days=ignore_report_days,
        )
    with index_write_lock(path, timeout_s=lock_timeout_s):
        return _prune_index_days_unlocked(
            root,
            date_ref=date_ref,
            ignore_data_days=ignore_data_days,
            ignore_report_days=ignore_report_days,
            index_path=path,
        )


def _settle_journal_for_readers(
    conn: sqlite3.Connection,
    *,
    max_retries: int = 5,
    retry_delay_s: float = 0.1,
    busy_timeout_ms: int = 500,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Checkpoint WAL and leave the index in rollback-journal (DELETE) mode (LAN-172).

    Writers use WAL while rebuilding, but a WAL database cannot be opened with
    ``?mode=ro`` from a directory the reader cannot write (the cloud demo runs
    under ``ProtectSystem=strict``; ``aionweb`` on aiom only reads ``data/``):
    SQLite has to create ``-shm``. A DELETE-mode file needs only a shared lock.
    Retries briefly on busy locks and raises ``IndexSettleError`` instead of
    swallowing ``OperationalError`` if the switch still fails.
    """
    if conn.in_transaction:
        conn.commit()
    prev_row = conn.execute("PRAGMA busy_timeout;").fetchone()
    prev_timeout = int(prev_row[0]) if prev_row and prev_row[0] is not None else 5000
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)};")
    try:
        for attempt in range(max_retries + 1):
            try:
                mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
                mode = (
                    str(mode_row[0]).lower()
                    if mode_row and mode_row[0] is not None
                    else ""
                )
                if mode == "wal":
                    ckpt = conn.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchone()
                    if (
                        ckpt is None
                        or int(ckpt[0]) != 0
                        or (int(ckpt[1]) > 0 and int(ckpt[2]) < int(ckpt[1]))
                    ):
                        if attempt < max_retries:
                            sleep(retry_delay_s * (attempt + 1))
                            continue
                        raise IndexSettleError(
                            f"WAL checkpoint remained busy after {max_retries + 1} attempts: "
                            f"{tuple(ckpt) if ckpt else None}"
                        )
                row = conn.execute("PRAGMA journal_mode=DELETE;").fetchone()
                new_mode = str(row[0]).lower() if row and row[0] is not None else ""
                if new_mode != "delete":
                    if attempt < max_retries:
                        sleep(retry_delay_s * (attempt + 1))
                        continue
                    raise IndexSettleError(
                        f"Failed to switch journal_mode to DELETE (stuck in {new_mode!r}) "
                        f"after {max_retries + 1} attempts"
                    )
                check = conn.execute("PRAGMA integrity_check;").fetchone()
                if check is None or str(check[0]).lower() != "ok":
                    raise sqlite3.DatabaseError(
                        f"cockpit index failed integrity_check after settle: "
                        f"{check[0] if check else None}"
                    )
                return
            except sqlite3.OperationalError as exc:
                if isinstance(exc, IndexSettleError):
                    raise
                if _is_transient_lock_error(exc) and attempt < max_retries:
                    sleep(retry_delay_s * (attempt + 1))
                    continue
                raise IndexSettleError(
                    f"Failed to settle SQLite journal mode to DELETE: {exc}"
                ) from exc
    finally:
        try:
            conn.execute(f"PRAGMA busy_timeout={prev_timeout};")
        except sqlite3.Error:
            pass
