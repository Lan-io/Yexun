"""Deterministic 30/90-day robust device health trend engine (LAN-283).

Pure Python standard library implementation. Computes median, MAD, Theil-Sen
slope (per calendar day), Kendall's tau-a direction consistency, and spike
detection over ``cpu_percent``, ``memory_percent``, ``temp_max_c``, and
``device_score``.

Boundary:
- Filters missing / non-finite / boolean values without ever converting missing
  samples to 0.
- Returns ``insufficient_history`` when ``valid_days < 7``.
- Emits Auxiliary Insights only (``insight_type`` + ``signal_strength`` in
  ``{"info", "attention"}``); never produces P0-P3 risk severities or alters
  formal device scores / fleet health rate.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

MIN_VALID_DAYS = 7
DEFAULT_WINDOWS: tuple[int, ...] = (30, 90)
DRIFT_MIN_KENDALL_TAU = 0.4
# Iglewicz & Hoaglin modified Z-score constant (Phi^-1(0.75)) and threshold.
_MODIFIED_Z_FACTOR = 0.67448975
SPIKE_MODIFIED_Z_THRESHOLD = 3.5

SIGNAL_INFO = "info"
SIGNAL_ATTENTION = "attention"

STATUS_EVALUATED = "evaluated"
STATUS_INSUFFICIENT_HISTORY = "insufficient_history"

INSIGHT_INSUFFICIENT_HISTORY = "insufficient_history"
INSIGHT_STABLE = "stable"
INSIGHT_SPIKE_ONLY = "spike_only"
INSIGHT_SUSTAINED_DRIFT_UP = "sustained_drift_up"
INSIGHT_SUSTAINED_DRIFT_DOWN = "sustained_drift_down"


@dataclass(frozen=True)
class MetricSpec:
    """Fixed, auditable parameters for one health metric."""

    name: str
    unit: str
    concern_direction: Literal["up", "down"]
    drift_min_delta: float
    spike_min_delta: float


TREND_METRIC_SPECS: dict[str, MetricSpec] = {
    "cpu_percent": MetricSpec(
        name="cpu_percent",
        unit="%",
        concern_direction="up",
        drift_min_delta=5.0,
        spike_min_delta=10.0,
    ),
    "memory_percent": MetricSpec(
        name="memory_percent",
        unit="%",
        concern_direction="up",
        drift_min_delta=5.0,
        spike_min_delta=10.0,
    ),
    "temp_max_c": MetricSpec(
        name="temp_max_c",
        unit="°C",
        concern_direction="up",
        drift_min_delta=3.0,
        spike_min_delta=5.0,
    ),
    "device_score": MetricSpec(
        name="device_score",
        unit="score",
        concern_direction="down",
        drift_min_delta=5.0,
        spike_min_delta=8.0,
    ),
}
TREND_METRIC_ORDER: tuple[str, ...] = (
    "cpu_percent",
    "memory_percent",
    "temp_max_c",
    "device_score",
)


def _coerce_day(raw: date | str) -> date | None:
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            return None
    return None


def _coerce_finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    return None


def _clean_window_samples(
    samples: Sequence[tuple[date | str, Any]],
    *,
    window_start: date,
    window_end: date,
) -> list[tuple[date, float]]:
    """Deduplicate by day (last write wins), filter invalid values, sort ascending."""
    by_day: dict[date, float] = {}
    for raw_day, raw_val in samples:
        day = _coerce_day(raw_day)
        if day is None or day < window_start or day > window_end:
            continue
        val = _coerce_finite_float(raw_val)
        if val is None:
            # Never convert missing/NaN/Inf values to 0.
            continue
        by_day[day] = val
    return sorted(by_day.items(), key=lambda pair: pair[0])


def _theil_sen_and_tau(
    points: Sequence[tuple[int, float]],
) -> tuple[float, float]:
    """Return ``(theil_sen_slope_per_day, kendall_tau_a)``.

    Uses true calendar-day gaps ``t_j - t_i`` so missing days never stretch or
    compress slope units. Uses Kendall's tau-a (dividing by all ``n*(n-1)/2``
    pairs without dropping ties) so a flat baseline plus a single end-of-window
    spike stays near 0 instead of appearing monotonic.
    """
    n = len(points)
    if n < 2:
        return 0.0, 0.0
    slopes: list[float] = []
    concordant = 0
    discordant = 0
    for i in range(n - 1):
        t_i, y_i = points[i]
        for j in range(i + 1, n):
            t_j, y_j = points[j]
            dt = t_j - t_i
            if dt <= 0:
                continue
            dy = y_j - y_i
            slopes.append(dy / dt)
            if dy > 0.0:
                concordant += 1
            elif dy < 0.0:
                discordant += 1
    if not slopes:
        return 0.0, 0.0
    slope = float(statistics.median(slopes))
    tau_a = (concordant - discordant) / len(slopes)
    return slope, tau_a


def _detect_spikes(
    points: Sequence[tuple[date, float]],
    *,
    median_val: float,
    mad_val: float,
    spike_min_delta: float,
) -> list[str]:
    """Return ISO dates whose values stand out as robust spikes vs median/MAD."""
    spike_dates: list[str] = []
    for day, val in points:
        abs_dev = abs(val - median_val)
        if abs_dev < spike_min_delta:
            continue
        if mad_val == 0.0:
            spike_dates.append(day.isoformat())
        else:
            mod_z = _MODIFIED_Z_FACTOR * abs_dev / mad_val
            if mod_z >= SPIKE_MODIFIED_Z_THRESHOLD:
                spike_dates.append(day.isoformat())
    return spike_dates


def compute_metric_window_trend(
    metric: str,
    samples: Sequence[tuple[date | str, Any]],
    *,
    end_day: date,
    window_days: int = 30,
    source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute robust trend statistics for one metric over one calendar window."""
    if metric not in TREND_METRIC_SPECS:
        raise ValueError(f"unsupported health trend metric: {metric!r}")
    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")

    spec = TREND_METRIC_SPECS[metric]
    window_start = end_day - timedelta(days=window_days - 1)
    window_end = end_day
    cleaned = _clean_window_samples(
        samples, window_start=window_start, window_end=window_end
    )
    valid_days = len(cleaned)
    missing_days = window_days - valid_days
    latest_date = cleaned[-1][0].isoformat() if cleaned else None
    latest_val = round(cleaned[-1][1], 4) if cleaned else None
    src = dict(source) if source is not None else {"engine": "direct"}

    base: dict[str, Any] = {
        "metric": spec.name,
        "unit": spec.unit,
        "slope_unit": f"{spec.unit}/day",
        "window_days": window_days,
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "valid_days": valid_days,
        "missing_days": missing_days,
        "min_required_days": MIN_VALID_DAYS,
        "latest": latest_val,
        "latest_date": latest_date,
        "source": src,
    }

    if valid_days < MIN_VALID_DAYS:
        return {
            **base,
            "status": STATUS_INSUFFICIENT_HISTORY,
            "insight_type": INSIGHT_INSUFFICIENT_HISTORY,
            "signal_strength": SIGNAL_INFO,
            "median": None,
            "mad": None,
            "theil_sen_slope": None,
            "estimated_change": None,
            "kendall_tau": None,
            "spike_days": 0,
            "spike_dates": [],
        }

    ys = [val for _, val in cleaned]
    median_val = float(statistics.median(ys))
    mad_val = float(statistics.median([abs(y - median_val) for y in ys]))

    indexed = [((day - window_start).days, val) for day, val in cleaned]
    slope, tau_a = _theil_sen_and_tau(indexed)
    span_days = indexed[-1][0] - indexed[0][0]
    estimated_change = slope * span_days

    spike_dates = _detect_spikes(
        cleaned,
        median_val=median_val,
        mad_val=mad_val,
        spike_min_delta=spec.spike_min_delta,
    )

    is_drift = (
        abs(estimated_change) >= spec.drift_min_delta
        and abs(tau_a) >= DRIFT_MIN_KENDALL_TAU
        and slope != 0.0
    )
    if is_drift:
        if slope > 0.0:
            insight_type = INSIGHT_SUSTAINED_DRIFT_UP
            signal_strength = (
                SIGNAL_ATTENTION if spec.concern_direction == "up" else SIGNAL_INFO
            )
        else:
            insight_type = INSIGHT_SUSTAINED_DRIFT_DOWN
            signal_strength = (
                SIGNAL_ATTENTION if spec.concern_direction == "down" else SIGNAL_INFO
            )
    elif spike_dates:
        insight_type = INSIGHT_SPIKE_ONLY
        signal_strength = SIGNAL_INFO
    else:
        insight_type = INSIGHT_STABLE
        signal_strength = SIGNAL_INFO

    return {
        **base,
        "status": STATUS_EVALUATED,
        "insight_type": insight_type,
        "signal_strength": signal_strength,
        "median": round(median_val, 4),
        "mad": round(mad_val, 4),
        "theil_sen_slope": round(slope, 6),
        "estimated_change": round(estimated_change, 4),
        "kendall_tau": round(tau_a, 4),
        "spike_days": len(spike_dates),
        "spike_dates": spike_dates,
    }


def compute_device_health_trends(
    metric_rows: Sequence[Mapping[str, Any]],
    *,
    end_day: date,
    windows: Sequence[int] = DEFAULT_WINDOWS,
    source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute 30/90-day robust trends for all four standard health metrics.

    ``metric_rows`` items must include ``day`` (or ``date``) plus any subset of
    ``cpu_percent``, ``memory_percent``, ``temp_max_c``, and ``device_score``.
    Missing keys or ``None`` values remain excluded (never coerced to 0).
    """
    per_metric: dict[str, list[tuple[date | str, Any]]] = {
        name: [] for name in TREND_METRIC_ORDER
    }
    for row in metric_rows:
        raw_day = row.get("day") if "day" in row else row.get("date")
        if not isinstance(raw_day, (date, str)):
            continue
        for name in TREND_METRIC_ORDER:
            if name in row:
                per_metric[name].append((raw_day, row[name]))

    out: dict[str, Any] = {}
    for name in TREND_METRIC_ORDER:
        spec = TREND_METRIC_SPECS[name]
        win_results: dict[str, Any] = {}
        for w in windows:
            win_results[f"{w}d"] = compute_metric_window_trend(
                name,
                per_metric[name],
                end_day=end_day,
                window_days=w,
                source=source,
            )
        out[name] = {
            "metric": spec.name,
            "unit": spec.unit,
            "concern_direction": spec.concern_direction,
            "windows": win_results,
        }
    return out
