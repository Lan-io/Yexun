"""Deterministic operational intelligence helpers (Phase 8 M8.2, LAN-283 / LAN-284).

Provides read-only, pure-stdlib auxiliary insights:
- ``trends``: 30/90-day robust health trends (median, MAD, Theil-Sen slope,
  Kendall's tau, spike vs sustained-drift classification).
- ``recurrence``: per-(device_id, code, port) persistence, episode recurrence,
  unverified gap tracking, and deterministic flapping classification.
- ``ports``: cross-day port state transitions, partial-capture boundary guards,
  newly-down / flapping detection, and credible per-port error counter tracking.

Boundary: emits Auxiliary Insights (``insight_type`` + ``signal_strength`` in
``{"info", "attention"}``). Never generates P0-P3 risk severities, never mutates
formal scores or fleet health rates, never calls a model, and never imports
``aion.cockpit`` or ``aion.collect``.
"""

from __future__ import annotations

from aion.intelligence.ports import (
    COUNTER_SOURCE_HUAWEI_BRIEF,
    COUNTER_SOURCE_STRUCTURED,
    DEFAULT_PORT_WINDOW_DAYS,
    PORT_FLAPPING_MIN_TRANSITIONS,
    PORT_FLAPPING_RULE,
    PORT_FLAPPING_WINDOW_DAYS,
    PORT_STATUS_COUNTER_UNAVAILABLE,
    PORT_STATUS_EVALUATED,
    PORT_STATUS_INSUFFICIENT_DATA,
    TRANSITION_COUNTER_RESET,
    TRANSITION_DOWN_TO_UP,
    TRANSITION_ERROR_GROWTH,
    TRANSITION_MISSING_PORT,
    TRANSITION_NEW_PORT,
    TRANSITION_STATE_CHANGE,
    TRANSITION_UP_TO_DOWN,
    PortDaySnapshot,
    PortObservation,
    PortTransitionRecord,
    analyze_device_port_history,
    classify_counter_availability,
    compute_port_transitions,
    extract_port_snapshot,
    snapshot_has_physical_counters,
    snapshots_have_comparable_counters,
)
from aion.intelligence.recurrence import (
    CONFIG_CORRELATION_DISCLAIMER,
    CONFIG_CORRELATION_WINDOW_DAYS,
    DEFAULT_RECURRENCE_WINDOW_DAYS,
    FLAPPING_MIN_EPISODES,
    PERSISTENT_MIN_STREAK_DAYS,
    RELATION_TEMPORAL_OVERLAP,
    STATE_ACTIVE,
    STATE_RESOLVED,
    STATE_UNCONFIRMED,
    RiskDayObservation,
    analyze_config_risk_correlations,
    analyze_device_recurrence,
    analyze_risk_series,
)
from aion.intelligence.trends import (
    DEFAULT_WINDOWS,
    DRIFT_MIN_KENDALL_TAU,
    MIN_VALID_DAYS,
    SIGNAL_ATTENTION,
    SIGNAL_INFO,
    SPIKE_MODIFIED_Z_THRESHOLD,
    TREND_METRIC_SPECS,
    MetricSpec,
    compute_device_health_trends,
    compute_metric_window_trend,
)

__all__ = [
    "CONFIG_CORRELATION_DISCLAIMER",
    "CONFIG_CORRELATION_WINDOW_DAYS",
    "COUNTER_SOURCE_HUAWEI_BRIEF",
    "COUNTER_SOURCE_STRUCTURED",
    "DEFAULT_PORT_WINDOW_DAYS",
    "DEFAULT_RECURRENCE_WINDOW_DAYS",
    "DEFAULT_WINDOWS",
    "DRIFT_MIN_KENDALL_TAU",
    "FLAPPING_MIN_EPISODES",
    "MIN_VALID_DAYS",
    "MetricSpec",
    "PERSISTENT_MIN_STREAK_DAYS",
    "PORT_FLAPPING_MIN_TRANSITIONS",
    "PORT_FLAPPING_RULE",
    "PORT_FLAPPING_WINDOW_DAYS",
    "PORT_STATUS_COUNTER_UNAVAILABLE",
    "PORT_STATUS_EVALUATED",
    "PORT_STATUS_INSUFFICIENT_DATA",
    "PortDaySnapshot",
    "PortObservation",
    "PortTransitionRecord",
    "RELATION_TEMPORAL_OVERLAP",
    "RiskDayObservation",
    "SIGNAL_ATTENTION",
    "SIGNAL_INFO",
    "SPIKE_MODIFIED_Z_THRESHOLD",
    "STATE_ACTIVE",
    "STATE_RESOLVED",
    "STATE_UNCONFIRMED",
    "TRANSITION_COUNTER_RESET",
    "TRANSITION_DOWN_TO_UP",
    "TRANSITION_ERROR_GROWTH",
    "TRANSITION_MISSING_PORT",
    "TRANSITION_NEW_PORT",
    "TRANSITION_STATE_CHANGE",
    "TRANSITION_UP_TO_DOWN",
    "TREND_METRIC_SPECS",
    "analyze_config_risk_correlations",
    "analyze_device_port_history",
    "analyze_device_recurrence",
    "analyze_risk_series",
    "classify_counter_availability",
    "compute_device_health_trends",
    "compute_metric_window_trend",
    "compute_port_transitions",
    "extract_port_snapshot",
    "snapshot_has_physical_counters",
    "snapshots_have_comparable_counters",
]
