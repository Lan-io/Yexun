"""Deterministic operational intelligence helpers (Phase 8 M8.2, LAN-283).

Provides read-only, pure-stdlib auxiliary insights:
- ``trends``: 30/90-day robust health trends (median, MAD, Theil-Sen slope,
  Kendall's tau, spike vs sustained-drift classification).
- ``recurrence``: per-(device_id, code, port) persistence, episode recurrence,
  unverified gap tracking, and deterministic flapping classification.

Boundary: emits Auxiliary Insights (``insight_type`` + ``signal_strength`` in
``{"info", "attention"}``). Never generates P0-P3 risk severities, never mutates
formal scores or fleet health rates, never calls a model, and never imports
``aion.cockpit`` or ``aion.collect``.
"""

from __future__ import annotations

from aion.intelligence.recurrence import (
    DEFAULT_RECURRENCE_WINDOW_DAYS,
    FLAPPING_MIN_EPISODES,
    PERSISTENT_MIN_STREAK_DAYS,
    STATE_ACTIVE,
    STATE_RESOLVED,
    STATE_UNCONFIRMED,
    RiskDayObservation,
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
    "DEFAULT_RECURRENCE_WINDOW_DAYS",
    "DEFAULT_WINDOWS",
    "DRIFT_MIN_KENDALL_TAU",
    "FLAPPING_MIN_EPISODES",
    "MIN_VALID_DAYS",
    "MetricSpec",
    "PERSISTENT_MIN_STREAK_DAYS",
    "RiskDayObservation",
    "SIGNAL_ATTENTION",
    "SIGNAL_INFO",
    "SPIKE_MODIFIED_Z_THRESHOLD",
    "STATE_ACTIVE",
    "STATE_RESOLVED",
    "STATE_UNCONFIRMED",
    "TREND_METRIC_SPECS",
    "analyze_device_recurrence",
    "analyze_risk_series",
    "compute_device_health_trends",
    "compute_metric_window_trend",
]
