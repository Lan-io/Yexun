"""Read helpers for the cockpit SQLite index. No collect, no model, no HTTP."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


def open_index_readonly(path: Path) -> sqlite3.Connection | None:
    """Open an existing index for SELECT only. Missing/unreadable → None.

    Does not create or repair the file (rebuild_cockpit_index.py does that).
    Does not set journal_mode. ``rebuild_index`` leaves the file in DELETE mode so
    a reader that cannot write the directory can still open it (LAN-172).
    """
    if not path.is_file():
        return None
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.row_factory = sqlite3.Row
        conn.execute("SELECT 1 FROM day_index LIMIT 1")
        return conn
    except Exception:
        if conn is not None:
            conn.close()
        return None


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return schema version as int (defaults to 1 if missing or unreadable)."""
    try:
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'version'"
        ).fetchone()
        if row and row[0] is not None:
            return int(row[0])
    except Exception:
        pass
    return 1


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def list_days(conn: sqlite3.Connection) -> list[str]:
    return [str(row["day"]) for row in list_day_rows(conn)]


def list_day_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT day, has_daily_inspection_html, has_registration_xlsx
        FROM day_index
        ORDER BY day DESC
        """
    ).fetchall()
    return [_row_to_dict(row) or {} for row in rows]


def load_day(conn: sqlite3.Connection, day: str) -> dict[str, Any] | None:
    try:
        row = conn.execute(
            "SELECT * FROM day_index WHERE day = ?",
            (day,),
        ).fetchone()
        return _row_to_dict(row)
    except sqlite3.Error:
        return None


def load_devices(conn: sqlite3.Connection, day: str) -> list[dict[str, Any]] | None:
    version = get_schema_version(conn)
    try:
        if version >= 2:
            rows = conn.execute(
                """
                SELECT day, device_id, basic_status, standard_status, risk_level,
                       inspected, risks, parse_warnings, parse_warning_count
                FROM device_index
                WHERE day = ?
                ORDER BY device_id
                """,
                (day,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT day, device_id, basic_status, standard_status, risk_level
                FROM device_index
                WHERE day = ?
                ORDER BY device_id
                """,
                (day,),
            ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]
    except sqlite3.Error:
        return None


def load_day_index_range(
    conn: sqlite3.Connection, start_day: str, end_day: str
) -> dict[str, dict[str, Any]] | None:
    """Return ``{day_iso: day_index row}`` for ``[start_day, end_day]``."""
    try:
        rows = conn.execute(
            """
            SELECT day, data_present, reports_present, has_analysis_json,
                   rebuilt_at, inspected_count, high_risk_count, info_risk_count,
                   risk_total, healthy_devices, healthy_rate, analysis_risk_level
            FROM day_index
            WHERE day >= ? AND day <= ?
            ORDER BY day
            """,
            (start_day, end_day),
        ).fetchall()
        return {str(row["day"]): (_row_to_dict(row) or {}) for row in rows}
    except sqlite3.Error:
        return None


def load_device_index_range(
    conn: sqlite3.Connection, device_id: str, start_day: str, end_day: str
) -> dict[str, dict[str, Any]] | None:
    """Return ``{day_iso: device_index row}`` for one device in ``[start_day, end_day]``."""
    version = get_schema_version(conn)
    try:
        if version >= 2:
            rows = conn.execute(
                """
                SELECT day, device_id, basic_status, standard_status, risk_level,
                       inspected, risks, parse_warnings, parse_warning_count
                FROM device_index
                WHERE device_id = ? AND day >= ? AND day <= ?
                ORDER BY day
                """,
                (device_id, start_day, end_day),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT day, device_id, basic_status, standard_status, risk_level
                FROM device_index
                WHERE device_id = ? AND day >= ? AND day <= ?
                ORDER BY day
                """,
                (device_id, start_day, end_day),
            ).fetchall()
        return {str(row["day"]): (_row_to_dict(row) or {}) for row in rows}
    except sqlite3.Error:
        return None


def load_device_metrics_range(
    conn: sqlite3.Connection, device_id: str, start_day: str, end_day: str
) -> list[dict[str, Any]] | None:
    """Read SQLite v4 ``device_metrics`` rows for one device over ``[start_day, end_day]``."""
    if get_schema_version(conn) < 4:
        return None
    try:
        rows = conn.execute(
            """
            SELECT day, device_id, vendor, model, role,
                   basic_status, standard_status, risk_level, device_score,
                   cpu_percent, memory_percent, temp_max_c, temp_abnormal,
                   uptime_minutes, if_total, if_up, if_down, if_admin_down,
                   physical_total, physical_up, error_in_sum, error_out_sum,
                   alarms_active, logs_24h, ntp_synchronized,
                   backup_status, backup_bytes, config_change_domains
            FROM device_metrics
            WHERE device_id = ? AND day >= ? AND day <= ?
            ORDER BY day
            """,
            (device_id, start_day, end_day),
        ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]
    except sqlite3.Error:
        return None


def load_risk_facts_range(
    conn: sqlite3.Connection, device_id: str, start_day: str, end_day: str
) -> list[dict[str, Any]] | None:
    """Read SQLite v4 ``risk_facts`` rows for one device over ``[start_day, end_day]``."""
    if get_schema_version(conn) < 4:
        return None
    try:
        rows = conn.execute(
            """
            SELECT day, device_id, code, port, state, severity,
                   trend_status, unconfirmed_reason, consecutive_days,
                   repeat_count, deduction
            FROM risk_facts
            WHERE device_id = ? AND day >= ? AND day <= ?
            ORDER BY day, code, port
            """,
            (device_id, start_day, end_day),
        ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]
    except sqlite3.Error:
        return None


def load_port_transitions_range(
    conn: sqlite3.Connection,
    device_id: str,
    start_day: str,
    end_day: str,
    *,
    port: str | None = None,
) -> list[dict[str, Any]] | None:
    """Read SQLite v4 ``port_transitions`` rows for one device over ``[start_day, end_day]``.

    Uses ``idx_port_transitions_dev_day (device_id, day)`` when ``port is None``
    and ``idx_port_transitions_dev_port_day (device_id, port, day)`` when ``port``
    is provided.
    """
    if get_schema_version(conn) < 4:
        return None
    try:
        if port is not None:
            rows = conn.execute(
                """
                SELECT day, prev_day, device_id, port, transition_type, is_physical,
                       prev_state, curr_state,
                       prev_in_errors, curr_in_errors, delta_in_errors,
                       prev_out_errors, curr_out_errors, delta_out_errors,
                       counter_reset, partial_port_capture
                FROM port_transitions
                WHERE device_id = ? AND port = ? AND day >= ? AND day <= ?
                ORDER BY day, port, transition_type
                """,
                (device_id, port, start_day, end_day),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT day, prev_day, device_id, port, transition_type, is_physical,
                       prev_state, curr_state,
                       prev_in_errors, curr_in_errors, delta_in_errors,
                       prev_out_errors, curr_out_errors, delta_out_errors,
                       counter_reset, partial_port_capture
                FROM port_transitions
                WHERE device_id = ? AND day >= ? AND day <= ?
                ORDER BY day, port, transition_type
                """,
                (device_id, start_day, end_day),
            ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]
    except sqlite3.Error:
        return None


def load_latest_valid_basic_day_before(
    conn: sqlite3.Connection,
    device_id: str,
    before_day: str,
) -> str | None:
    """Return latest ``day < before_day`` in ``device_metrics`` with a valid basic capture.

    Returns ``""`` when the query succeeds but no earlier valid basic day exists,
    and ``None`` when schema < 4 or SQLite fails (matching other ``load_*`` helpers).
    Uses ``idx_device_metrics_dev_day (device_id, day)``.
    """
    if get_schema_version(conn) < 4:
        return None
    try:
        row = conn.execute(
            """
            SELECT day
            FROM device_metrics
            WHERE device_id = ?
              AND day < ?
              AND if_total IS NOT NULL
              AND if_total > 0
              AND (basic_status IS NULL OR LOWER(TRIM(basic_status)) IN ('', 'ok'))
            ORDER BY day DESC
            LIMIT 1
            """,
            (device_id, before_day),
        ).fetchone()
        if row is None or row[0] is None:
            return ""
        return str(row[0])
    except sqlite3.Error:
        return None


def load_quality_day(
    conn: sqlite3.Connection, day: str
) -> list[dict[str, Any]] | None:
    """Read SQLite v4 ``quality_day`` rows for one day (both profiles)."""
    if get_schema_version(conn) < 4:
        return None
    try:
        rows = conn.execute(
            """
            SELECT day, profile, schema_version, evaluated_at, device_count,
                   collection_ok, collection_attempted, collection_rate,
                   command_ok, command_applicable, command_excluded, command_rate,
                   output_complete, output_verifiable, output_raw_expired,
                   output_rate, output_status,
                   parse_accepted, parse_evaluated, parse_ok, parse_field_missing,
                   parse_partial, parse_failed, parse_not_evaluated, parse_rate,
                   field_present, field_applicable, field_rate,
                   unknown_lines, candidate_lines, unknown_rate, unknown_tokens,
                   capability_evaluated, capability_applicable, capability_excluded,
                   capability_rate, groups_json
            FROM quality_day
            WHERE day = ?
            ORDER BY profile
            """,
            (day,),
        ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]
    except sqlite3.Error:
        return None


def load_quality_devices(
    conn: sqlite3.Connection, day: str
) -> list[dict[str, Any]] | None:
    """Read SQLite v4 ``quality_device`` rows for one day."""
    if get_schema_version(conn) < 4:
        return None
    try:
        rows = conn.execute(
            """
            SELECT day, device_id, profile, vendor, model, software_version, device_type,
                   collection_ok, collection_attempted, collection_rate, collection_status,
                   command_ok, command_applicable, command_excluded, command_rate, command_status,
                   output_complete, output_verifiable, output_raw_expired,
                   output_rate, output_status,
                   parse_accepted, parse_evaluated, parse_ok, parse_field_missing,
                   parse_partial, parse_failed, parse_not_evaluated, parse_rate, parse_status,
                   field_present, field_applicable, field_rate, field_status,
                   unknown_lines, candidate_lines, unknown_rate, unknown_status, unknown_tokens,
                   capability_evaluated, capability_applicable, capability_excluded,
                   capability_rate, capability_status, details_json
            FROM quality_device
            WHERE day = ?
            ORDER BY device_id, profile
            """,
            (day,),
        ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]
    except sqlite3.Error:
        return None


def device_known_in_index(conn: sqlite3.Connection, device_id: str) -> bool:
    """Return True if ``device_id`` appears in ``device_index`` or ``device_metrics``."""
    try:
        row = conn.execute(
            "SELECT 1 FROM device_index WHERE device_id = ? LIMIT 1",
            (device_id,),
        ).fetchone()
        if row is not None:
            return True
        if get_schema_version(conn) >= 4:
            row = conn.execute(
                "SELECT 1 FROM device_metrics WHERE device_id = ? LIMIT 1",
                (device_id,),
            ).fetchone()
            if row is not None:
                return True
    except sqlite3.Error:
        return False
    return False
