"""Deterministic port history, transition diffing, flapping, and error-growth insights (LAN-284).

Pure Python standard library implementation (reusing ``normalize_ifname`` and
``is_physical_port``). Serves as the single source of truth for:
- Normalizing daily ``interfaces.json`` snapshots without retaining free-text
  descriptions or raw ``line`` strings.
- Extracting credible per-port error counters ONLY from explicit structured
  fields or verified Huawei 7-column ``display interface brief`` rows
  cross-checked against ``error_in_sum`` / ``error_out_sum`` (never guessing
  from free text, never distributing device totals, never turning NULL into 0).
- Computing day-over-day port transitions with strict truncated-history
  (pre-LAN-242 ``len(interfaces_sample) < total``) intersection-only guards.
- Producing deterministic Auxiliary Insights (``newly_down_ports``,
  ``flapping_ports``, ``error_growing_ports``, and ``timeline``) using strictly
  ``insight_type`` + ``signal_strength`` in ``{"info", "attention"}``.

Boundary: never calls SSH or a model, never alters P0-P3 risk severities,
formal device scores, healthy-device rate, or SQLite schema.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from aion.analysis.alarm_text import normalize_ifname
from aion.intelligence.trends import SIGNAL_ATTENTION, SIGNAL_INFO
from aion.parsers._ports import is_physical_port

DEFAULT_PORT_WINDOW_DAYS = 30
PORT_FLAPPING_WINDOW_DAYS = 30
PORT_FLAPPING_MIN_TRANSITIONS = 3
PORT_FLAPPING_RULE = f"up_down_transitions_30d>={PORT_FLAPPING_MIN_TRANSITIONS}"

TRANSITION_UP_TO_DOWN = "up_to_down"
TRANSITION_DOWN_TO_UP = "down_to_up"
TRANSITION_STATE_CHANGE = "state_change"
TRANSITION_NEW_PORT = "new_port"
TRANSITION_MISSING_PORT = "missing_port"
TRANSITION_ERROR_GROWTH = "error_growth"
TRANSITION_COUNTER_RESET = "counter_reset"

VALID_TRANSITION_TYPES = frozenset(
    {
        TRANSITION_UP_TO_DOWN,
        TRANSITION_DOWN_TO_UP,
        TRANSITION_STATE_CHANGE,
        TRANSITION_NEW_PORT,
        TRANSITION_MISSING_PORT,
        TRANSITION_ERROR_GROWTH,
        TRANSITION_COUNTER_RESET,
    }
)
_LINK_FLAP_TRANSITIONS = frozenset({TRANSITION_UP_TO_DOWN, TRANSITION_DOWN_TO_UP})
_VALID_PORT_STATES = frozenset({"up", "down", "admin_down", "other"})

PORT_STATUS_EVALUATED = "evaluated"
PORT_STATUS_COUNTER_UNAVAILABLE = "counter_unavailable"
PORT_STATUS_INSUFFICIENT_DATA = "insufficient_data"

INSIGHT_PORT_NEWLY_DOWN = "port_newly_down"
INSIGHT_PORT_FLAPPING = "port_flapping"
INSIGHT_PORT_ERROR_GROWTH = "port_error_growth"
INSIGHT_PORT_UP_TO_DOWN = "port_up_to_down"
INSIGHT_PORT_DOWN_TO_UP = "port_down_to_up"
INSIGHT_PORT_STATE_CHANGE = "port_state_change"
INSIGHT_PORT_ADDED = "port_added"
INSIGHT_PORT_MISSING = "port_missing"
INSIGHT_PORT_COUNTER_RESET = "port_counter_reset"
INSIGHT_PORT_NONE = "none"
INSIGHT_COUNTER_UNAVAILABLE = "counter_unavailable"
INSIGHT_INSUFFICIENT_DATA = "insufficient_data"

COUNTER_SOURCE_STRUCTURED = "structured"
COUNTER_SOURCE_HUAWEI_BRIEF = "huawei_brief_verified"

CounterAvailability = Literal["available", "counter_unavailable", "insufficient_data"]

# Exact Huawei ``display interface brief`` 7-column row format
# (``Interface PHY Protocol InUti OutUti inErrors outErrors``), matching
# ``demo/sanitize.py``'s verified layout. Used ONLY when ``error_in_sum`` and
# ``error_out_sum`` are present and pass sum cross-verification.
_HUAWEI_STATE_RE = r"[*^~#-]?(?:up|down)(?:\([a-z]+\))?"
_HUAWEI_UTIL_RE = r"(?:\d+(?:\.\d+)?%|--)"
_HUAWEI_BRIEF_LINE_RE = re.compile(
    rf"^\s*(\S+)\s+{_HUAWEI_STATE_RE}\s+{_HUAWEI_STATE_RE}\s+"
    rf"{_HUAWEI_UTIL_RE}\s+{_HUAWEI_UTIL_RE}\s+(\d+)\s+(\d+)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PortObservation:
    """Normalized, privacy-safe observation of one interface on one day."""

    port: str
    state: str
    is_physical: bool
    in_errors: int | None = None
    out_errors: int | None = None
    counter_source: str | None = None


@dataclass(frozen=True)
class PortDaySnapshot:
    """Normalized daily interface snapshot for one device."""

    day: date
    device_id: str
    ports: dict[str, PortObservation]
    total: int | None
    sample_count: int
    partial_port_capture: bool
    counters_available: bool
    counter_source: str | None = None


@dataclass(frozen=True)
class PortTransitionRecord:
    """One row matching the SQLite v4 ``port_transitions`` schema (16 columns)."""

    day: str
    prev_day: str
    device_id: str
    port: str
    transition_type: str
    is_physical: int
    prev_state: str | None
    curr_state: str | None
    prev_in_errors: int | None
    curr_in_errors: int | None
    delta_in_errors: int | None
    prev_out_errors: int | None
    curr_out_errors: int | None
    delta_out_errors: int | None
    counter_reset: int
    partial_port_capture: int

    def as_db_tuple(self) -> tuple[Any, ...]:
        return (
            self.day,
            self.prev_day,
            self.device_id,
            self.port,
            self.transition_type,
            self.is_physical,
            self.prev_state,
            self.curr_state,
            self.prev_in_errors,
            self.curr_in_errors,
            self.delta_in_errors,
            self.prev_out_errors,
            self.curr_out_errors,
            self.delta_out_errors,
            self.counter_reset,
            self.partial_port_capture,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "prev_day": self.prev_day,
            "device_id": self.device_id,
            "port": self.port,
            "transition_type": self.transition_type,
            "is_physical": self.is_physical,
            "prev_state": self.prev_state,
            "curr_state": self.curr_state,
            "prev_in_errors": self.prev_in_errors,
            "curr_in_errors": self.curr_in_errors,
            "delta_in_errors": self.delta_in_errors,
            "prev_out_errors": self.prev_out_errors,
            "curr_out_errors": self.curr_out_errors,
            "delta_out_errors": self.delta_out_errors,
            "counter_reset": self.counter_reset,
            "partial_port_capture": self.partial_port_capture,
        }


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    return None


def _norm_state(raw: Any) -> str:
    if not isinstance(raw, str):
        return "other"
    text = raw.strip().lower()
    return text if text in _VALID_PORT_STATES else "other"


def _coerce_day(raw: Any) -> date | None:
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            return None
    return None


def _extract_verified_huawei_counters(
    sample_rows: Sequence[Mapping[str, Any]],
    *,
    error_in_sum: int | None,
    error_out_sum: int | None,
    partial_port_capture: bool,
) -> list[tuple[int | None, int | None]] | None:
    """Extract Huawei per-port error counters ONLY when strictly verified.

    Requires:
    1. Parent ``interfaces.json`` declares non-negative integer ``error_in_sum``
       and ``error_out_sum`` (proving ``huawei_basic`` saw explicit
       ``inErrors``/``outErrors`` column headers).
    2. Every row's ``line`` strictly matches the exact 7-column Huawei
       ``display interface brief`` layout with token 0 matching ``row['name']``.
    3. Non-``Eth-Trunk`` sums equal ``(error_in_sum, error_out_sum)`` for
       complete captures, or are ``<=`` them for partial captures.

    Any mismatch returns ``None`` so callers never guess from free text.
    """
    if error_in_sum is None or error_out_sum is None or not sample_rows:
        return None

    parsed: list[tuple[int | None, int | None]] = []
    sum_in = 0
    sum_out = 0
    for row in sample_rows:
        raw_name = str(row.get("name") or "").strip()
        raw_line = row.get("line")
        if not raw_name or not isinstance(raw_line, str):
            return None
        match = _HUAWEI_BRIEF_LINE_RE.fullmatch(raw_line)
        if match is None:
            return None
        if match.group(1).lower() != raw_name.lower():
            return None
        in_err = int(match.group(2))
        out_err = int(match.group(3))
        parsed.append((in_err, out_err))
        if not raw_name.lower().startswith("eth-trunk"):
            sum_in += in_err
            sum_out += out_err

    if partial_port_capture:
        if sum_in > error_in_sum or sum_out > error_out_sum:
            return None
    else:
        if sum_in != error_in_sum or sum_out != error_out_sum:
            return None
    return parsed


def extract_port_snapshot(
    day: date,
    device_id: str,
    interfaces_payload: Mapping[str, Any] | None,
    *,
    basic_status: str | None = None,
    command_truncated: bool = False,
) -> PortDaySnapshot | None:
    """Normalize one device's ``interfaces.json`` into a ``PortDaySnapshot``.

    Returns ``None`` when the day is not a valid basic interface capture (e.g.
    ``basic_status`` is ``"fail"``/``"skipped"``, ``interfaces.json`` is
    missing, ``total <= 0``, or ``interfaces_sample`` has no parseable rows).
    Never stores raw ``line`` strings or port descriptions.
    """
    if basic_status is not None and basic_status.strip().lower() not in ("", "ok"):
        return None
    if not isinstance(interfaces_payload, Mapping):
        return None

    raw_sample = interfaces_payload.get("interfaces_sample")
    if not isinstance(raw_sample, list) or not raw_sample:
        return None

    total = _nonneg_int(interfaces_payload.get("total"))
    if total == 0:
        return None

    dict_rows: list[Mapping[str, Any]] = [
        row for row in raw_sample if isinstance(row, Mapping)
    ]
    if not dict_rows:
        return None

    sample_count = len(raw_sample)
    partial_port_capture = (
        command_truncated
        or total is None
        or sample_count < total
        or sample_count != total
        or len(dict_rows) != sample_count
    )

    has_structured_keys = any(
        ("in_errors" in row and row.get("in_errors") is not None)
        or ("out_errors" in row and row.get("out_errors") is not None)
        for row in dict_rows
    )

    counter_source: str | None = None
    verified_huawei: list[tuple[int | None, int | None]] | None = None
    if has_structured_keys:
        counter_source = COUNTER_SOURCE_STRUCTURED
    else:
        verified_huawei = _extract_verified_huawei_counters(
            dict_rows,
            error_in_sum=_nonneg_int(interfaces_payload.get("error_in_sum")),
            error_out_sum=_nonneg_int(interfaces_payload.get("error_out_sum")),
            partial_port_capture=partial_port_capture,
        )
        if verified_huawei is not None:
            counter_source = COUNTER_SOURCE_HUAWEI_BRIEF

    ports: dict[str, PortObservation] = {}
    any_counter = False
    for idx, row in enumerate(dict_rows):
        raw_name = str(row.get("name") or "").strip()
        if not raw_name:
            continue
        norm_port = normalize_ifname(raw_name)
        if not norm_port:
            continue
        # Must check physical status on the raw name before normalize_ifname()
        # (e.g. H3C Ten-GigabitEthernet1/0/1 -> te1/0/1).
        is_phys = is_physical_port(raw_name)
        state = _norm_state(row.get("state"))

        in_err: int | None = None
        out_err: int | None = None
        row_counter_src: str | None = None
        if has_structured_keys:
            in_err = _nonneg_int(row.get("in_errors"))
            out_err = _nonneg_int(row.get("out_errors"))
            if in_err is not None or out_err is not None:
                row_counter_src = COUNTER_SOURCE_STRUCTURED
        elif verified_huawei is not None:
            in_err, out_err = verified_huawei[idx]
            if in_err is not None or out_err is not None:
                row_counter_src = COUNTER_SOURCE_HUAWEI_BRIEF

        if in_err is not None or out_err is not None:
            any_counter = True

        existing = ports.get(norm_port)
        if existing is None:
            ports[norm_port] = PortObservation(
                port=norm_port,
                state=state,
                is_physical=is_phys,
                in_errors=in_err,
                out_errors=out_err,
                counter_source=row_counter_src,
            )
        else:
            # Deterministic deduplication when two raw aliases normalize to the same port.
            merged_state = (
                state
                if (existing.state == "other" and state != "other")
                else existing.state
            )
            merged_in = (
                existing.in_errors if existing.in_errors is not None else in_err
            )
            merged_out = (
                existing.out_errors if existing.out_errors is not None else out_err
            )
            merged_src = existing.counter_source or row_counter_src
            ports[norm_port] = PortObservation(
                port=norm_port,
                state=merged_state,
                is_physical=existing.is_physical or is_phys,
                in_errors=merged_in,
                out_errors=merged_out,
                counter_source=merged_src,
            )

    if not ports:
        return None

    return PortDaySnapshot(
        day=day,
        device_id=device_id,
        ports=ports,
        total=total,
        sample_count=sample_count,
        partial_port_capture=partial_port_capture,
        counters_available=any_counter,
        counter_source=counter_source if any_counter else None,
    )


def snapshot_has_physical_counters(snapshot: PortDaySnapshot) -> bool:
    """Return True if at least one physical port in ``snapshot`` has a non-NULL counter."""
    return any(
        obs.is_physical and (obs.in_errors is not None or obs.out_errors is not None)
        for obs in snapshot.ports.values()
    )


def snapshots_have_comparable_counters(
    prev: PortDaySnapshot,
    curr: PortDaySnapshot,
) -> bool:
    """Return True iff at least one physical port present in both snapshots has
    non-NULL counter values in the same direction (in_errors or out_errors) on both days.

    Prevents disjoint per-port counters (e.g. port A on day 1, port B on day 2,
    or in_errors on day 1 and out_errors on day 2) from being treated as comparable.
    """
    for port in set(prev.ports) & set(curr.ports):
        p = prev.ports[port]
        c = curr.ports[port]
        if not (p.is_physical or c.is_physical):
            continue
        if (p.in_errors is not None and c.in_errors is not None) or (
            p.out_errors is not None and c.out_errors is not None
        ):
            return True
    return False


def classify_counter_availability(
    *,
    valid_snapshot_count: int,
    has_comparable_counter_pair: bool,
    any_physical_counter: bool,
) -> tuple[CounterAvailability, str | None]:
    """Shared counter-availability classification for SQLite and disk fallback paths."""
    if has_comparable_counter_pair:
        return "available", None
    if valid_snapshot_count < 2:
        return "insufficient_data", "fewer_than_two_valid_basic_days"
    if any_physical_counter:
        return "insufficient_data", "no_comparable_per_port_counter_pair"
    return "counter_unavailable", "per_port_counters_unavailable"


def _counter_delta(
    prev_val: int | None, curr_val: int | None
) -> tuple[int | None, bool]:
    """Return ``(delta, is_reset)``. Never fabricates deltas from None or wraps."""
    if prev_val is None or curr_val is None:
        return None, False
    if curr_val < prev_val:
        return None, True
    return curr_val - prev_val, False


def compute_port_transitions(
    prev: PortDaySnapshot,
    curr: PortDaySnapshot,
) -> list[PortTransitionRecord]:
    """Compute minimal, sparse port transitions between two valid basic snapshots.

    Rules:
    - Emits NO rows for unchanged ports without error growth or counter reset.
    - When either side has ``partial_port_capture`` (e.g. pre-LAN-242 50-row
      truncation), compares ONLY the intersection of ports present on both days
      and marks ``partial_port_capture = 1``. Never emits ``new_port`` or
      ``missing_port`` across a partial boundary.
    - Only emits ``new_port`` / ``missing_port`` when BOTH days are complete.
    """
    if prev.device_id != curr.device_id:
        raise ValueError(
            f"device_id mismatch: {prev.device_id!r} != {curr.device_id!r}"
        )
    if curr.day <= prev.day:
        raise ValueError(
            f"current day ({curr.day}) must be strictly after previous day ({prev.day})"
        )

    day_iso = curr.day.isoformat()
    prev_iso = prev.day.isoformat()
    pair_partial = 1 if (prev.partial_port_capture or curr.partial_port_capture) else 0

    records: list[PortTransitionRecord] = []

    common_ports = sorted(set(prev.ports) & set(curr.ports))
    for port in common_ports:
        p = prev.ports[port]
        c = curr.ports[port]
        is_phys = 1 if (p.is_physical or c.is_physical) else 0

        delta_in, reset_in = _counter_delta(p.in_errors, c.in_errors)
        delta_out, reset_out = _counter_delta(p.out_errors, c.out_errors)
        counter_reset = 1 if (reset_in or reset_out) else 0
        has_growth = (delta_in is not None and delta_in > 0) or (
            delta_out is not None and delta_out > 0
        )

        t_type: str | None = None
        if p.state != c.state:
            if p.state == "up" and c.state == "down":
                t_type = TRANSITION_UP_TO_DOWN
            elif p.state == "down" and c.state == "up":
                t_type = TRANSITION_DOWN_TO_UP
            else:
                t_type = TRANSITION_STATE_CHANGE
        elif has_growth:
            t_type = TRANSITION_ERROR_GROWTH
        elif counter_reset == 1:
            t_type = TRANSITION_COUNTER_RESET

        if t_type is None:
            continue

        records.append(
            PortTransitionRecord(
                day=day_iso,
                prev_day=prev_iso,
                device_id=curr.device_id,
                port=port,
                transition_type=t_type,
                is_physical=is_phys,
                prev_state=p.state,
                curr_state=c.state,
                prev_in_errors=p.in_errors,
                curr_in_errors=c.in_errors,
                delta_in_errors=delta_in,
                prev_out_errors=p.out_errors,
                curr_out_errors=c.out_errors,
                delta_out_errors=delta_out,
                counter_reset=counter_reset,
                partial_port_capture=pair_partial,
            )
        )

    if pair_partial == 0:
        for port in sorted(set(curr.ports) - set(prev.ports)):
            c = curr.ports[port]
            records.append(
                PortTransitionRecord(
                    day=day_iso,
                    prev_day=prev_iso,
                    device_id=curr.device_id,
                    port=port,
                    transition_type=TRANSITION_NEW_PORT,
                    is_physical=1 if c.is_physical else 0,
                    prev_state=None,
                    curr_state=c.state,
                    prev_in_errors=None,
                    curr_in_errors=c.in_errors,
                    delta_in_errors=None,
                    prev_out_errors=None,
                    curr_out_errors=c.out_errors,
                    delta_out_errors=None,
                    counter_reset=0,
                    partial_port_capture=0,
                )
            )
        for port in sorted(set(prev.ports) - set(curr.ports)):
            p = prev.ports[port]
            records.append(
                PortTransitionRecord(
                    day=day_iso,
                    prev_day=prev_iso,
                    device_id=curr.device_id,
                    port=port,
                    transition_type=TRANSITION_MISSING_PORT,
                    is_physical=1 if p.is_physical else 0,
                    prev_state=p.state,
                    curr_state=None,
                    prev_in_errors=p.in_errors,
                    curr_in_errors=None,
                    delta_in_errors=None,
                    prev_out_errors=p.out_errors,
                    curr_out_errors=None,
                    delta_out_errors=None,
                    counter_reset=0,
                    partial_port_capture=0,
                )
            )

    records.sort(key=lambda r: (r.day, r.port, r.transition_type))
    return records


def _timeline_insight_meta(
    transition_type: str, *, is_physical: bool
) -> tuple[str, str]:
    if transition_type == TRANSITION_UP_TO_DOWN:
        return (
            INSIGHT_PORT_UP_TO_DOWN,
            SIGNAL_ATTENTION if is_physical else SIGNAL_INFO,
        )
    if transition_type == TRANSITION_DOWN_TO_UP:
        return INSIGHT_PORT_DOWN_TO_UP, SIGNAL_INFO
    if transition_type == TRANSITION_STATE_CHANGE:
        return INSIGHT_PORT_STATE_CHANGE, SIGNAL_INFO
    if transition_type == TRANSITION_NEW_PORT:
        return INSIGHT_PORT_ADDED, SIGNAL_INFO
    if transition_type == TRANSITION_MISSING_PORT:
        return INSIGHT_PORT_MISSING, SIGNAL_INFO
    if transition_type == TRANSITION_ERROR_GROWTH:
        return (
            INSIGHT_PORT_ERROR_GROWTH,
            SIGNAL_ATTENTION if is_physical else SIGNAL_INFO,
        )
    if transition_type == TRANSITION_COUNTER_RESET:
        return INSIGHT_PORT_COUNTER_RESET, SIGNAL_INFO
    return INSIGHT_PORT_STATE_CHANGE, SIGNAL_INFO


def _opt_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def analyze_device_port_history(
    device_id: str,
    *,
    end_day: date,
    transition_rows: Sequence[Mapping[str, Any]],
    window_days: int = DEFAULT_PORT_WINDOW_DAYS,
    valid_basic_days: int | None = None,
    has_prior_baseline: bool = False,
    latest_valid_day: date | str | None = None,
    counter_availability: CounterAvailability | None = None,
    counter_unavailable_reason: str | None = None,
    source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build deterministic Auxiliary Insights from ``port_transitions`` rows.

    Returns ``newly_down_ports``, ``flapping_ports``, ``error_growing_ports``,
    and ``timeline`` over ``[end_day - (window_days - 1), end_day]``.
    Every output carries ``insight_type`` and ``signal_strength`` strictly in
    ``{"info", "attention"}`` (never P0-P3 / Critical / High).
    """
    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")

    window_start = end_day - timedelta(days=window_days - 1)
    flap_start = end_day - timedelta(days=PORT_FLAPPING_WINDOW_DAYS - 1)
    src = dict(source) if source is not None else {"engine": "direct"}

    cleaned_rows: list[dict[str, Any]] = []
    partial_days: set[str] = set()
    has_comparable_counter_row = False
    counter_reset_events = 0

    for raw in transition_rows:
        row_dev = str(raw.get("device_id") or device_id).strip()
        if row_dev != device_id:
            continue
        day_obj = _coerce_day(raw.get("day") if "day" in raw else raw.get("date"))
        if day_obj is None or day_obj < window_start or day_obj > end_day:
            continue
        t_type = str(raw.get("transition_type") or "").strip()
        if t_type not in VALID_TRANSITION_TYPES:
            continue
        port = str(raw.get("port") or "").strip()
        if not port:
            continue

        day_iso = day_obj.isoformat()
        prev_day_obj = _coerce_day(raw.get("prev_day"))
        prev_day_iso = prev_day_obj.isoformat() if prev_day_obj is not None else None
        is_phys = bool(raw.get("is_physical"))
        partial = bool(raw.get("partial_port_capture"))
        c_reset = bool(raw.get("counter_reset"))
        if partial:
            partial_days.add(day_iso)
        if c_reset:
            counter_reset_events += 1

        prev_in = _nonneg_int(raw.get("prev_in_errors"))
        curr_in = _nonneg_int(raw.get("curr_in_errors"))
        delta_in = _opt_int(raw.get("delta_in_errors"))
        prev_out = _nonneg_int(raw.get("prev_out_errors"))
        curr_out = _nonneg_int(raw.get("curr_out_errors"))
        delta_out = _opt_int(raw.get("delta_out_errors"))

        # Guard against negative deltas ever leaking in from external inputs.
        if delta_in is not None and delta_in < 0:
            delta_in = None
        if delta_out is not None and delta_out < 0:
            delta_out = None

        if is_phys and (
            (prev_in is not None and curr_in is not None)
            or (prev_out is not None and curr_out is not None)
        ):
            has_comparable_counter_row = True

        prev_state = (
            _norm_state(raw.get("prev_state"))
            if raw.get("prev_state") is not None
            else None
        )
        curr_state = (
            _norm_state(raw.get("curr_state"))
            if raw.get("curr_state") is not None
            else None
        )

        cleaned_rows.append(
            {
                "day_obj": day_obj,
                "date": day_iso,
                "prev_day": prev_day_iso,
                "device_id": device_id,
                "port": port,
                "transition_type": t_type,
                "is_physical": is_phys,
                "prev_state": prev_state,
                "curr_state": curr_state,
                "prev_in_errors": prev_in,
                "curr_in_errors": curr_in,
                "delta_in_errors": delta_in,
                "prev_out_errors": prev_out,
                "curr_out_errors": curr_out,
                "delta_out_errors": delta_out,
                "counter_reset": c_reset,
                "partial_port_capture": partial,
            }
        )

    cleaned_rows.sort(
        key=lambda r: (str(r["date"]), str(r["port"]), str(r["transition_type"]))
    )

    latest_day_obj = _coerce_day(latest_valid_day) if latest_valid_day is not None else None
    if latest_day_obj is not None and (
        latest_day_obj < window_start or latest_day_obj > end_day
    ):
        latest_day_obj = None
    latest_valid_iso = latest_day_obj.isoformat() if latest_day_obj is not None else None

    if valid_basic_days is not None:
        has_enough_days = (
            valid_basic_days >= 2
            or (valid_basic_days >= 1 and has_prior_baseline)
            or bool(cleaned_rows)
        )
    else:
        has_enough_days = True

    # Anchor day for newly_down_ports:
    # - If caller supplied latest_valid_day (from SQLite/disk scan), use it.
    # - Otherwise, if direct caller omitted latest_valid_day, anchor to the
    #   latest transition date in the window (if any).
    if latest_valid_day is not None:
        as_of_iso = latest_valid_iso
    elif cleaned_rows:
        as_of_iso = str(cleaned_rows[-1]["date"])
    else:
        as_of_iso = None

    # Build timeline
    timeline: list[dict[str, Any]] = []
    for row in cleaned_rows:
        ev_insight, ev_signal = _timeline_insight_meta(
            str(row["transition_type"]), is_physical=bool(row["is_physical"])
        )
        timeline.append(
            {
                "device_id": device_id,
                "port": row["port"],
                "date": row["date"],
                "prev_day": row["prev_day"],
                "transition_type": row["transition_type"],
                "is_physical": row["is_physical"],
                "prev_state": row["prev_state"],
                "curr_state": row["curr_state"],
                "partial_port_capture": row["partial_port_capture"],
                "prev_in_errors": row["prev_in_errors"],
                "curr_in_errors": row["curr_in_errors"],
                "delta_in_errors": row["delta_in_errors"],
                "prev_out_errors": row["prev_out_errors"],
                "curr_out_errors": row["curr_out_errors"],
                "delta_out_errors": row["delta_out_errors"],
                "counter_reset": row["counter_reset"],
                "insight_type": ev_insight,
                "signal_strength": ev_signal,
                "source": src,
            }
        )

    # A. newly_down_ports (physical ports confirmed up -> down on as_of_iso)
    newly_down_items: list[dict[str, Any]] = []
    if as_of_iso is not None:
        seen_newly_down: set[str] = set()
        for row in cleaned_rows:
            if row["date"] != as_of_iso:
                continue
            if not row["is_physical"]:
                continue
            if (
                row["transition_type"] == TRANSITION_UP_TO_DOWN
                and row["prev_state"] == "up"
                and row["curr_state"] == "down"
            ):
                port = str(row["port"])
                if port in seen_newly_down:
                    continue
                seen_newly_down.add(port)
                newly_down_items.append(
                    {
                        "port": port,
                        "date": row["date"],
                        "prev_day": row["prev_day"],
                        "prev_state": "up",
                        "curr_state": "down",
                        "is_physical": True,
                        "partial_port_capture": bool(row["partial_port_capture"]),
                        "insight_type": INSIGHT_PORT_NEWLY_DOWN,
                        "signal_strength": SIGNAL_ATTENTION,
                        "source": src,
                    }
                )
        newly_down_items.sort(key=lambda item: str(item["port"]))

    if not has_enough_days:
        newly_down_block: dict[str, Any] = {
            "status": PORT_STATUS_INSUFFICIENT_DATA,
            "reason": "fewer_than_two_valid_basic_days",
            "as_of_date": as_of_iso,
            "count": 0,
            "insight_type": INSIGHT_INSUFFICIENT_DATA,
            "signal_strength": SIGNAL_INFO,
            "items": [],
        }
    else:
        newly_down_block = {
            "status": PORT_STATUS_EVALUATED,
            "reason": None,
            "as_of_date": as_of_iso,
            "count": len(newly_down_items),
            "insight_type": (
                INSIGHT_PORT_NEWLY_DOWN if newly_down_items else INSIGHT_PORT_NONE
            ),
            "signal_strength": (
                SIGNAL_ATTENTION if newly_down_items else SIGNAL_INFO
            ),
            "items": newly_down_items,
        }

    # B. flapping_ports (physical ports with >= 3 confirmed up/down transitions in 30d)
    flap_buckets: dict[str, dict[str, Any]] = {}
    for row in cleaned_rows:
        if not row["is_physical"]:
            continue
        if row["day_obj"] < flap_start:
            continue
        t_type = str(row["transition_type"])
        if t_type not in _LINK_FLAP_TRANSITIONS:
            continue
        port = str(row["port"])
        bucket = flap_buckets.get(port)
        if bucket is None:
            bucket = {
                "port": port,
                "transition_count": 0,
                "up_to_down_count": 0,
                "down_to_up_count": 0,
                "first_transition_date": row["date"],
                "last_transition_date": row["date"],
                "latest_state": row["curr_state"],
                "has_partial_capture": bool(row["partial_port_capture"]),
            }
            flap_buckets[port] = bucket
        bucket["transition_count"] += 1
        if t_type == TRANSITION_UP_TO_DOWN:
            bucket["up_to_down_count"] += 1
        else:
            bucket["down_to_up_count"] += 1
        bucket["last_transition_date"] = row["date"]
        bucket["latest_state"] = row["curr_state"]
        if row["partial_port_capture"]:
            bucket["has_partial_capture"] = True

    flapping_items: list[dict[str, Any]] = []
    for bucket in flap_buckets.values():
        if int(bucket["transition_count"]) < PORT_FLAPPING_MIN_TRANSITIONS:
            continue
        flapping_items.append(
            {
                **bucket,
                "is_physical": True,
                "flapping_rule": PORT_FLAPPING_RULE,
                "insight_type": INSIGHT_PORT_FLAPPING,
                "signal_strength": SIGNAL_ATTENTION,
                "source": src,
            }
        )
    flapping_items.sort(
        key=lambda item: (-int(item["transition_count"]), str(item["port"]))
    )

    if not has_enough_days:
        flapping_block: dict[str, Any] = {
            "status": PORT_STATUS_INSUFFICIENT_DATA,
            "reason": "fewer_than_two_valid_basic_days",
            "flapping_rule": PORT_FLAPPING_RULE,
            "count": 0,
            "insight_type": INSIGHT_INSUFFICIENT_DATA,
            "signal_strength": SIGNAL_INFO,
            "items": [],
        }
    else:
        flapping_block = {
            "status": PORT_STATUS_EVALUATED,
            "reason": None,
            "flapping_rule": PORT_FLAPPING_RULE,
            "count": len(flapping_items),
            "insight_type": (
                INSIGHT_PORT_FLAPPING if flapping_items else INSIGHT_PORT_NONE
            ),
            "signal_strength": (
                SIGNAL_ATTENTION if flapping_items else SIGNAL_INFO
            ),
            "items": flapping_items,
        }

    # C. error_growing_ports (strictly positive deltas on credible per-port counters)
    if counter_availability is not None:
        resolved_counter_avail: CounterAvailability = counter_availability
    elif has_comparable_counter_row:
        resolved_counter_avail = "available"
    elif not has_enough_days:
        resolved_counter_avail = "insufficient_data"
    else:
        resolved_counter_avail = "counter_unavailable"

    err_buckets: dict[str, dict[str, Any]] = {}
    reset_counts_by_port: dict[str, int] = {}
    for row in cleaned_rows:
        if not row["is_physical"]:
            continue
        port = str(row["port"])
        if row["counter_reset"]:
            reset_counts_by_port[port] = reset_counts_by_port.get(port, 0) + 1
        d_in = row["delta_in_errors"]
        d_out = row["delta_out_errors"]
        pos_in = d_in if (d_in is not None and d_in > 0) else 0
        pos_out = d_out if (d_out is not None and d_out > 0) else 0
        if pos_in == 0 and pos_out == 0:
            continue
        bucket = err_buckets.get(port)
        if bucket is None:
            bucket = {
                "port": port,
                "is_physical": True,
                "growth_days": 0,
                "total_delta_in_errors": 0,
                "total_delta_out_errors": 0,
                "latest_in_errors": row["curr_in_errors"],
                "latest_out_errors": row["curr_out_errors"],
                "first_growth_date": row["date"],
                "last_growth_date": row["date"],
                "has_partial_capture": bool(row["partial_port_capture"]),
            }
            err_buckets[port] = bucket
        bucket["growth_days"] += 1
        bucket["total_delta_in_errors"] += pos_in
        bucket["total_delta_out_errors"] += pos_out
        if row["curr_in_errors"] is not None:
            bucket["latest_in_errors"] = row["curr_in_errors"]
        if row["curr_out_errors"] is not None:
            bucket["latest_out_errors"] = row["curr_out_errors"]
        bucket["last_growth_date"] = row["date"]
        if row["partial_port_capture"]:
            bucket["has_partial_capture"] = True

    error_growing_items: list[dict[str, Any]] = []
    if resolved_counter_avail == "available":
        for port, bucket in err_buckets.items():
            error_growing_items.append(
                {
                    **bucket,
                    "counter_reset_count": reset_counts_by_port.get(port, 0),
                    "insight_type": INSIGHT_PORT_ERROR_GROWTH,
                    "signal_strength": SIGNAL_ATTENTION,
                    "source": src,
                }
            )
        error_growing_items.sort(
            key=lambda item: (
                -(
                    int(item["total_delta_in_errors"])
                    + int(item["total_delta_out_errors"])
                ),
                str(item["port"]),
            )
        )

    if resolved_counter_avail == "insufficient_data":
        error_block: dict[str, Any] = {
            "status": PORT_STATUS_INSUFFICIENT_DATA,
            "reason": (
                counter_unavailable_reason or "fewer_than_two_valid_basic_days"
            ),
            "count": 0,
            "counter_reset_events": counter_reset_events,
            "insight_type": INSIGHT_INSUFFICIENT_DATA,
            "signal_strength": SIGNAL_INFO,
            "items": [],
        }
    elif resolved_counter_avail == "counter_unavailable":
        error_block = {
            "status": PORT_STATUS_COUNTER_UNAVAILABLE,
            "reason": (
                counter_unavailable_reason or "per_port_counters_unavailable"
            ),
            "count": 0,
            "counter_reset_events": counter_reset_events,
            "insight_type": INSIGHT_COUNTER_UNAVAILABLE,
            "signal_strength": SIGNAL_INFO,
            "items": [],
        }
    else:
        error_block = {
            "status": PORT_STATUS_EVALUATED,
            "reason": None,
            "count": len(error_growing_items),
            "counter_reset_events": counter_reset_events,
            "insight_type": (
                INSIGHT_PORT_ERROR_GROWTH
                if error_growing_items
                else INSIGHT_PORT_NONE
            ),
            "signal_strength": (
                SIGNAL_ATTENTION if error_growing_items else SIGNAL_INFO
            ),
            "items": error_growing_items,
        }

    return {
        "device_id": device_id,
        "window_days": window_days,
        "window_start": window_start.isoformat(),
        "window_end": end_day.isoformat(),
        "valid_basic_days": valid_basic_days,
        "latest_valid_day": as_of_iso,
        "partial_capture_days": len(partial_days),
        "flapping_rule": PORT_FLAPPING_RULE,
        "source": src,
        "newly_down_ports": newly_down_block,
        "flapping_ports": flapping_block,
        "error_growing_ports": error_block,
        "timeline": timeline,
    }
