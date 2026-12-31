"""Deterministic risk persistence, recurrence, gap, and flapping engine (LAN-283).

Tracks each risk identity strictly by ``(device_id, code, port)`` where ``port``
is normalized via ``aion.analysis.alarm_text.normalize_ifname`` (empty string
for non-port risks).

Core invariants (reusing ``aion.analysis.evaluation`` semantics):
1. Only confirmed ``active`` observations count toward ``active_days``.
2. A risk disappears as ``resolved`` ONLY when full collection and required
   section-evaluation evidence exist (``disappearance_reason() is None``).
3. Missing collection, unevaluated sections, or missing/corrupt ``analysis.json``
   are ``unconfirmed`` gaps and NEVER count as ``resolved``.
4. Unconfirmed gaps NEVER close an active episode.
5. ``streak_days`` bridges across unconfirmed gaps without resetting to 0 (and
   counts confirmed active days in the current unclosed episode, kept strictly
   distinct from ``active_days`` across all episodes and from calendar
   ``streak_span_days``).
6. ``is_flapping`` uses a fixed, conservative, deterministic threshold:
   ``episodes_30d >= 3`` (at least three distinct episodes in the 30-day window,
   i.e. at least two confirmed recoveries followed by recurrence).
7. Emits Auxiliary Insights only (``insight_type`` + ``signal_strength`` in
   ``{"info", "attention"}``); never produces P0-P3 risk severities.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from aion.analysis.config_diff import parse_change_domains
from aion.analysis.evaluation import (
    NIGHT_NO_REPORT,
    DayEvaluation,
    disappearance_reason,
)
from aion.intelligence.trends import SIGNAL_ATTENTION, SIGNAL_INFO

STATE_ACTIVE = "active"
STATE_RESOLVED = "resolved"
STATE_UNCONFIRMED = "unconfirmed"

DEFAULT_RECURRENCE_WINDOW_DAYS = 30
CONFIG_CORRELATION_WINDOW_DAYS = 3
RELATION_TEMPORAL_OVERLAP = "temporal_overlap"
CONFIG_CORRELATION_DISCLAIMER = (
    "时间关联不代表因果关系（temporal_overlap 仅为时间窗重叠，不构成因果结论）。"
)
# Fixed, conservative deterministic flapping rule: >= 3 distinct episodes in
# the 30-day window (requires >= 2 confirmed-resolved recoveries + recurrences).
FLAPPING_MIN_EPISODES = 3
PERSISTENT_MIN_STREAK_DAYS = 7

INSIGHT_RISK_FLAPPING = "risk_flapping"
INSIGHT_RISK_RECURRENT = "risk_recurrent"
INSIGHT_RISK_PERSISTENT = "risk_persistent"
INSIGHT_RISK_SINGLE_EPISODE = "risk_single_episode"
INSIGHT_TEMPORAL_OVERLAP = "temporal_overlap"
INSIGHT_NO_TEMPORAL_OVERLAP = "no_temporal_overlap"
INSIGHT_NO_CONFIG_CHANGE = "no_config_change"
INSIGHT_INSUFFICIENT_HISTORY = "insufficient_history"

ObservationState = Literal["active", "resolved", "unconfirmed"]


@dataclass(frozen=True)
class RiskDayObservation:
    """Normalized single-day fact for one ``(device_id, code, port)`` risk."""

    day: date
    state: ObservationState
    severity: str | None = None
    reason: str | None = None
    repeat_count: int | None = None


@dataclass
class _OpenEpisode:
    start_date: date
    last_active_date: date
    active_days: int
    gap_days: int
    gap_dates: list[str]
    gap_reasons: dict[str, int]
    pending_gaps: list[tuple[date, str]]


def _absorb_gaps(ep: _OpenEpisode, gaps: list[tuple[date, str]]) -> int:
    count = len(gaps)
    if not count:
        return 0
    ep.gap_days += count
    for gap_day, reason in gaps:
        ep.gap_dates.append(gap_day.isoformat())
        ep.gap_reasons[reason] = ep.gap_reasons.get(reason, 0) + 1
    return count


def _finalize_episode(
    ep: _OpenEpisode,
    *,
    status: Literal["resolved", "ongoing", "unconfirmed"],
    resolved_date: date | None,
    end_evidence: str,
) -> dict[str, Any]:
    span_days = (ep.last_active_date - ep.start_date).days + 1
    return {
        "start_date": ep.start_date.isoformat(),
        "last_active_date": ep.last_active_date.isoformat(),
        "resolved_date": resolved_date.isoformat() if resolved_date is not None else None,
        "active_days": ep.active_days,
        "unverified_gap_days": ep.gap_days,
        "span_days": span_days,
        "status": status,
        "start_evidence": "risk_active",
        "end_evidence": end_evidence,
        "gap_dates": list(ep.gap_dates),
        "gap_reasons": dict(sorted(ep.gap_reasons.items())),
    }


def analyze_risk_series(
    device_id: str,
    code: str,
    port: str,
    observations_by_day: Mapping[date, RiskDayObservation],
    *,
    end_day: date,
    window_days: int = DEFAULT_RECURRENCE_WINDOW_DAYS,
    default_missing_reason: str = NIGHT_NO_REPORT,
    source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute persistence, recurrence, gap, and flapping metrics for one risk key."""
    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")

    window_start = end_day - timedelta(days=window_days - 1)
    window_30_start = end_day - timedelta(days=DEFAULT_RECURRENCE_WINDOW_DAYS - 1)

    active_days = 0
    unverified_gap_days = 0
    latest_severity: str | None = None
    first_active_date: date | None = None
    last_active_date: date | None = None
    episodes: list[dict[str, Any]] = []
    current: _OpenEpisode | None = None

    for offset in range(window_days):
        day = window_start + timedelta(days=offset)
        obs = observations_by_day.get(day)
        if obs is None:
            state: ObservationState = STATE_UNCONFIRMED
            reason = default_missing_reason
            severity = None
        else:
            state = obs.state
            reason = obs.reason or default_missing_reason
            severity = obs.severity

        if state == STATE_ACTIVE:
            active_days += 1
            if first_active_date is None:
                first_active_date = day
            last_active_date = day
            if severity:
                latest_severity = severity
            if current is None:
                current = _OpenEpisode(
                    start_date=day,
                    last_active_date=day,
                    active_days=1,
                    gap_days=0,
                    gap_dates=[],
                    gap_reasons={},
                    pending_gaps=[],
                )
            else:
                if current.pending_gaps:
                    unverified_gap_days += _absorb_gaps(current, current.pending_gaps)
                    current.pending_gaps = []
                current.active_days += 1
                current.last_active_date = day
        elif state == STATE_RESOLVED:
            if current is not None:
                if current.pending_gaps:
                    unverified_gap_days += _absorb_gaps(current, current.pending_gaps)
                    current.pending_gaps = []
                episodes.append(
                    _finalize_episode(
                        current,
                        status="resolved",
                        resolved_date=day,
                        end_evidence="confirmed_resolved",
                    )
                )
                current = None
        else:
            # Unconfirmed gap: NEVER closes an open episode.
            if current is not None:
                current.pending_gaps.append((day, reason))

    if current is not None:
        if current.pending_gaps:
            last_reason = current.pending_gaps[-1][1]
            unverified_gap_days += _absorb_gaps(current, current.pending_gaps)
            current.pending_gaps = []
            episodes.append(
                _finalize_episode(
                    current,
                    status="unconfirmed",
                    resolved_date=None,
                    end_evidence=f"unconfirmed:{last_reason}",
                )
            )
        else:
            episodes.append(
                _finalize_episode(
                    current,
                    status="ongoing",
                    resolved_date=None,
                    end_evidence="active_at_window_end",
                )
            )

    if window_days == DEFAULT_RECURRENCE_WINDOW_DAYS:
        episodes_30d = len(episodes)
    else:
        win30_iso = window_30_start.isoformat()
        episodes_30d = sum(
            1 for ep in episodes if str(ep["last_active_date"]) >= win30_iso
        )

    if episodes and episodes[-1]["status"] in ("ongoing", "unconfirmed"):
        last_ep = episodes[-1]
        streak_days = int(last_ep["active_days"])
        streak_span_days = int(last_ep["span_days"])
        current_state = (
            STATE_ACTIVE if last_ep["status"] == "ongoing" else STATE_UNCONFIRMED
        )
    else:
        streak_days = 0
        streak_span_days = 0
        current_state = STATE_RESOLVED

    is_flapping = episodes_30d >= FLAPPING_MIN_EPISODES

    if is_flapping:
        insight_type = INSIGHT_RISK_FLAPPING
        signal_strength = SIGNAL_ATTENTION
    elif episodes_30d >= 2:
        insight_type = INSIGHT_RISK_RECURRENT
        signal_strength = SIGNAL_ATTENTION
    elif streak_days >= PERSISTENT_MIN_STREAK_DAYS:
        insight_type = INSIGHT_RISK_PERSISTENT
        signal_strength = SIGNAL_ATTENTION
    else:
        insight_type = INSIGHT_RISK_SINGLE_EPISODE
        signal_strength = SIGNAL_INFO

    src = dict(source) if source is not None else {"engine": "direct"}
    return {
        "device_id": device_id,
        "code": code,
        "port": port,
        "window_days": window_days,
        "window_start": window_start.isoformat(),
        "window_end": end_day.isoformat(),
        "active_days": active_days,
        "episodes_30d": episodes_30d,
        "episodes_in_window": len(episodes),
        "streak_days": streak_days,
        "streak_span_days": streak_span_days,
        "unverified_gap_days": unverified_gap_days,
        "is_flapping": is_flapping,
        "flapping_rule": f"episodes_30d>={FLAPPING_MIN_EPISODES}",
        "current_state": current_state,
        "latest_severity": latest_severity,
        "first_active_date": first_active_date.isoformat() if first_active_date else None,
        "last_active_date": last_active_date.isoformat() if last_active_date else None,
        "insight_type": insight_type,
        "signal_strength": signal_strength,
        "episodes": episodes,
        "source": src,
    }


def analyze_device_recurrence(
    device_id: str,
    *,
    end_day: date,
    window_days: int = DEFAULT_RECURRENCE_WINDOW_DAYS,
    facts_rows: Sequence[Mapping[str, Any]],
    day_evaluations: Mapping[date, DayEvaluation | None],
    source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute recurrence summaries for every active ``(code, port)`` of one device.

    ``facts_rows`` provides stored or extracted risk rows (with ``day``, ``code``,
    ``port``, ``state``, optional ``severity``, ``unconfirmed_reason``,
    ``repeat_count``). For any day in ``[window_start, end_day]`` where a risk
    key has no explicit row in ``facts_rows``, ``day_evaluations`` (built with
    ``aion.analysis.evaluation``) decides whether that day had confirmed
    evidence of absence (``resolved``) or remained ``unconfirmed``
    (``no_report`` / ``not_collected`` / ``not_evaluated``).
    """
    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")

    window_start = end_day - timedelta(days=window_days - 1)
    by_key: dict[tuple[str, str], dict[date, RiskDayObservation]] = {}
    active_keys: set[tuple[str, str]] = set()

    for row in facts_rows:
        row_dev = str(row.get("device_id") or device_id).strip()
        if row_dev != device_id:
            continue
        raw_day = row.get("day")
        if isinstance(raw_day, date):
            day = raw_day
        elif isinstance(raw_day, str):
            try:
                day = date.fromisoformat(raw_day.strip())
            except ValueError:
                continue
        else:
            continue
        if day < window_start or day > end_day:
            continue
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        port = str(row.get("port") or "").strip()
        raw_state = str(row.get("state") or "").strip().lower()
        if raw_state == STATE_ACTIVE:
            state: ObservationState = STATE_ACTIVE
            active_keys.add((code, port))
        elif raw_state == STATE_RESOLVED:
            state = STATE_RESOLVED
        else:
            state = STATE_UNCONFIRMED
        sev_raw = row.get("severity")
        severity = str(sev_raw).strip() if isinstance(sev_raw, str) and sev_raw.strip() else None
        reason_raw = row.get("unconfirmed_reason") or row.get("reason")
        reason = (
            str(reason_raw).strip()
            if isinstance(reason_raw, str) and reason_raw.strip()
            else None
        )
        rep_raw = row.get("repeat_count")
        repeat_count = rep_raw if type(rep_raw) is int else None
        by_key.setdefault((code, port), {})[day] = RiskDayObservation(
            day=day,
            state=state,
            severity=severity,
            reason=reason,
            repeat_count=repeat_count,
        )

    items: list[dict[str, Any]] = []
    for code, port in sorted(active_keys):
        explicit = by_key.get((code, port), {})
        full_obs: dict[date, RiskDayObservation] = {}
        last_active_unread: set[str] | None = None

        for offset in range(window_days):
            day = window_start + timedelta(days=offset)
            day_eval = day_evaluations.get(day)
            if day in explicit:
                obs = explicit[day]
                full_obs[day] = obs
                if obs.state == STATE_ACTIVE and day_eval is not None:
                    last_active_unread = set(day_eval.unread.get(device_id, set()))
                continue

            if day_eval is None:
                full_obs[day] = RiskDayObservation(
                    day=day,
                    state=STATE_UNCONFIRMED,
                    reason=NIGHT_NO_REPORT,
                )
                continue

            reason = disappearance_reason(
                day_eval,
                device_id,
                code,
                prior_unread=last_active_unread,
            )
            if reason is None:
                full_obs[day] = RiskDayObservation(day=day, state=STATE_RESOLVED)
            else:
                full_obs[day] = RiskDayObservation(
                    day=day,
                    state=STATE_UNCONFIRMED,
                    reason=reason,
                )

        items.append(
            analyze_risk_series(
                device_id,
                code,
                port,
                full_obs,
                end_day=end_day,
                window_days=window_days,
                default_missing_reason=NIGHT_NO_REPORT,
                source=source,
            )
        )

    items.sort(
        key=lambda item: (
            item["current_state"] == STATE_RESOLVED,
            not item["is_flapping"],
            -int(item["episodes_30d"]),
            -int(item["active_days"]),
            str(item["code"]),
            str(item["port"]),
        )
    )

    src = dict(source) if source is not None else {"engine": "direct"}
    return {
        "window_days": window_days,
        "window_start": window_start.isoformat(),
        "window_end": end_day.isoformat(),
        "total_risks": len(items),
        "flapping_count": sum(1 for item in items if item["is_flapping"]),
        "flapping_rule": f"episodes_30d>={FLAPPING_MIN_EPISODES}",
        "source": src,
        "items": items,
    }


def _parse_iso_day(raw: Any) -> date | None:
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            return None
    return None


def _is_confirmed_absent_before_onset(
    *,
    device_id: str,
    code: str,
    port: str,
    prev_day: date,
    explicit_facts: Mapping[tuple[str, str, date], RiskDayObservation],
    day_evaluations: Mapping[date, DayEvaluation | None],
    prior_unread: set[str] | None,
) -> bool:
    """True only when ``prev_day`` has confirmed evidence that ``(code, port)`` was absent."""
    prev_obs = explicit_facts.get((code, port, prev_day))
    if prev_obs is not None:
        return prev_obs.state == STATE_RESOLVED
    prev_eval = day_evaluations.get(prev_day)
    if prev_eval is None:
        return False
    return (
        disappearance_reason(
            prev_eval,
            device_id,
            code,
            prior_unread=prior_unread,
        )
        is None
    )


def analyze_config_risk_correlations(
    device_id: str,
    *,
    end_day: date,
    window_days: int = DEFAULT_RECURRENCE_WINDOW_DAYS,
    observation_window_days: int = CONFIG_CORRELATION_WINDOW_DAYS,
    metric_rows: Sequence[Mapping[str, Any]],
    facts_rows: Sequence[Mapping[str, Any]],
    day_evaluations: Mapping[date, DayEvaluation | None],
    recurrence_result: Mapping[str, Any] | None = None,
    prior_unread_by_key: Mapping[tuple[str, str], set[str] | None] | None = None,
    source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Correlate config change days ``T`` with confirmed new risk onsets in ``[T, T+3]``.

    Reuses ``analyze_device_recurrence`` episodes and ``aion.analysis.evaluation``
    recovery checks rather than introducing a second risk state machine.
    Outputs strictly Auxiliary Insights marked ``temporal_overlap`` with an
    explicit non-causality disclaimer; never alters formal risk severities.
    """
    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")
    if observation_window_days < 0:
        raise ValueError(
            f"observation_window_days must be >= 0, got {observation_window_days}"
        )

    window_start = end_day - timedelta(days=window_days - 1)
    src = dict(source) if source is not None else {"engine": "direct"}

    change_domains_by_day: dict[date, list[str] | None] = {}
    for row in metric_rows:
        row_dev = str(row.get("device_id") or device_id).strip()
        if row_dev != device_id:
            continue
        raw_day = row.get("day") if "day" in row else row.get("date")
        day = _parse_iso_day(raw_day)
        if day is None or day < window_start or day > end_day:
            continue
        change_domains_by_day[day] = parse_change_domains(
            row.get("config_change_domains")
        )

    comparable_backup_days = sum(
        1 for domains in change_domains_by_day.values() if domains is not None
    )
    change_days_sorted = sorted(
        (day, domains)
        for day, domains in change_domains_by_day.items()
        if domains
    )

    base: dict[str, Any] = {
        "window_days": window_days,
        "window_start": window_start.isoformat(),
        "window_end": end_day.isoformat(),
        "observation_window_days": observation_window_days,
        "relation_type": RELATION_TEMPORAL_OVERLAP,
        "comparable_backup_days": comparable_backup_days,
        "change_days": len(change_days_sorted),
        "disclaimer": CONFIG_CORRELATION_DISCLAIMER,
        "source": src,
    }

    if comparable_backup_days == 0:
        return {
            **base,
            "status": INSIGHT_INSUFFICIENT_HISTORY,
            "reason": "no_comparable_config_backups",
            "evaluated_change_days": 0,
            "unconfirmed_change_days": 0,
            "correlation_count": 0,
            "insight_type": INSIGHT_INSUFFICIENT_HISTORY,
            "signal_strength": SIGNAL_INFO,
            "change_events": [],
            "items": [],
        }

    if not change_days_sorted:
        return {
            **base,
            "status": "evaluated",
            "reason": None,
            "evaluated_change_days": 0,
            "unconfirmed_change_days": 0,
            "correlation_count": 0,
            "insight_type": INSIGHT_NO_CONFIG_CHANGE,
            "signal_strength": SIGNAL_INFO,
            "change_events": [],
            "items": [],
        }

    explicit_facts: dict[tuple[str, str, date], RiskDayObservation] = {}
    for row in facts_rows:
        row_dev = str(row.get("device_id") or device_id).strip()
        if row_dev != device_id:
            continue
        day = _parse_iso_day(row.get("day"))
        if day is None or day > end_day:
            continue
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        port = str(row.get("port") or "").strip()
        raw_state = str(row.get("state") or "").strip().lower()
        if raw_state == STATE_ACTIVE:
            state: ObservationState = STATE_ACTIVE
        elif raw_state == STATE_RESOLVED:
            state = STATE_RESOLVED
        else:
            state = STATE_UNCONFIRMED
        sev_raw = row.get("severity")
        severity = (
            str(sev_raw).strip()
            if isinstance(sev_raw, str) and sev_raw.strip()
            else None
        )
        reason_raw = row.get("unconfirmed_reason") or row.get("reason")
        reason = (
            str(reason_raw).strip()
            if isinstance(reason_raw, str) and reason_raw.strip()
            else None
        )
        explicit_facts[(code, port, day)] = RiskDayObservation(
            day=day,
            state=state,
            severity=severity,
            reason=reason,
        )

    rec = (
        recurrence_result
        if recurrence_result is not None
        else analyze_device_recurrence(
            device_id,
            end_day=end_day,
            window_days=window_days,
            facts_rows=facts_rows,
            day_evaluations=day_evaluations,
            source=source,
        )
    )

    confirmed_onsets: list[tuple[date, str, str, str | None]] = []
    for item in rec.get("items") or ():
        if not isinstance(item, Mapping):
            continue
        code = str(item.get("code") or "").strip()
        if not code:
            continue
        port = str(item.get("port") or "").strip()
        fallback_sev = (
            str(item["latest_severity"]).strip()
            if isinstance(item.get("latest_severity"), str)
            and str(item["latest_severity"]).strip()
            else None
        )
        prior_unread = (
            prior_unread_by_key.get((code, port))
            if prior_unread_by_key is not None
            else None
        )
        for ep in item.get("episodes") or ():
            if not isinstance(ep, Mapping):
                continue
            if ep.get("start_evidence") != "risk_active":
                continue
            onset_day = _parse_iso_day(ep.get("start_date"))
            if onset_day is None or onset_day < window_start or onset_day > end_day:
                continue
            onset_obs = explicit_facts.get((code, port, onset_day))
            if onset_obs is None or onset_obs.state != STATE_ACTIVE:
                continue
            prev_day = onset_day - timedelta(days=1)
            if not _is_confirmed_absent_before_onset(
                device_id=device_id,
                code=code,
                port=port,
                prev_day=prev_day,
                explicit_facts=explicit_facts,
                day_evaluations=day_evaluations,
                prior_unread=prior_unread,
            ):
                continue
            confirmed_onsets.append(
                (onset_day, code, port, onset_obs.severity or fallback_sev)
            )

    def _day_fully_evaluated(day: date) -> bool:
        ev = day_evaluations.get(day)
        return (
            ev is not None
            and device_id in ev.collected
            and not ev.unread.get(device_id)
        )

    items: list[dict[str, Any]] = []
    change_events: list[dict[str, Any]] = []
    evaluated_change_days = 0
    unconfirmed_change_days = 0

    for change_day, domains in change_days_sorted:
        obs_end_raw = change_day + timedelta(days=observation_window_days)
        obs_end = min(obs_end_raw, end_day)
        window_complete = obs_end_raw <= end_day
        prior_day_confirmed = _day_fully_evaluated(change_day - timedelta(days=1))

        unconfirmed_in_window = 0
        span_len = (obs_end - change_day).days + 1
        for offset in range(span_len):
            cand = change_day + timedelta(days=offset)
            if not _day_fully_evaluated(cand):
                unconfirmed_in_window += 1

        matched_for_day: list[dict[str, Any]] = []
        for onset_day, code, port, severity in confirmed_onsets:
            if change_day <= onset_day <= obs_end:
                matched_for_day.append(
                    {
                        "change_date": change_day.isoformat(),
                        "domains": list(domains),
                        "risk_code": code,
                        "port": port,
                        "severity": severity,
                        "onset_date": onset_day.isoformat(),
                        "prior_absent_date": (onset_day - timedelta(days=1)).isoformat(),
                        "lag_days": (onset_day - change_day).days,
                        "relation_type": RELATION_TEMPORAL_OVERLAP,
                        "observation_window_days": observation_window_days,
                        "observation_end": obs_end.isoformat(),
                        "window_complete": window_complete,
                        "insight_type": INSIGHT_TEMPORAL_OVERLAP,
                        "signal_strength": SIGNAL_ATTENTION,
                        "disclaimer": CONFIG_CORRELATION_DISCLAIMER,
                        "source": dict(src),
                    }
                )

        if matched_for_day:
            ev_status = "evaluated"
            ev_reason: str | None = None
            evaluated_change_days += 1
        elif not prior_day_confirmed and unconfirmed_in_window == span_len:
            ev_status = INSIGHT_INSUFFICIENT_HISTORY
            ev_reason = "no_evaluable_observation_window"
            unconfirmed_change_days += 1
        elif not window_complete:
            ev_status = INSIGHT_INSUFFICIENT_HISTORY
            ev_reason = "observation_window_incomplete"
            unconfirmed_change_days += 1
        elif not prior_day_confirmed or unconfirmed_in_window > 0:
            ev_status = INSIGHT_INSUFFICIENT_HISTORY
            ev_reason = "incomplete_observation_window"
            unconfirmed_change_days += 1
        else:
            ev_status = "evaluated"
            ev_reason = None
            evaluated_change_days += 1

        change_events.append(
            {
                "change_date": change_day.isoformat(),
                "domains": list(domains),
                "observation_end": obs_end.isoformat(),
                "window_complete": window_complete,
                "prior_day_confirmed": prior_day_confirmed,
                "evaluation_status": ev_status,
                "reason": ev_reason,
                "unconfirmed_days_in_window": unconfirmed_in_window,
                "matched_count": len(matched_for_day),
            }
        )
        items.extend(matched_for_day)

    items.sort(
        key=lambda row: (
            str(row["change_date"]),
            int(row["lag_days"]),
            str(row["risk_code"]),
            str(row["port"]),
        )
    )

    if items:
        status = "evaluated"
        reason_out: str | None = None
        insight_type = INSIGHT_TEMPORAL_OVERLAP
        signal_strength = SIGNAL_ATTENTION
    elif unconfirmed_change_days > 0:
        status = INSIGHT_INSUFFICIENT_HISTORY
        incomplete_reasons = {
            str(ev["reason"])
            for ev in change_events
            if ev["evaluation_status"] == INSIGHT_INSUFFICIENT_HISTORY
            and ev["reason"] is not None
        }
        if len(incomplete_reasons) == 1:
            reason_out = next(iter(incomplete_reasons))
        else:
            reason_out = "incomplete_observation_window"
        insight_type = INSIGHT_INSUFFICIENT_HISTORY
        signal_strength = SIGNAL_INFO
    else:
        status = "evaluated"
        reason_out = None
        insight_type = INSIGHT_NO_TEMPORAL_OVERLAP
        signal_strength = SIGNAL_INFO

    return {
        **base,
        "status": status,
        "reason": reason_out,
        "evaluated_change_days": evaluated_change_days,
        "unconfirmed_change_days": unconfirmed_change_days,
        "correlation_count": len(items),
        "insight_type": insight_type,
        "signal_strength": signal_strength,
        "change_events": change_events,
        "items": items,
    }
