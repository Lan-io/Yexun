"""Model side-commentary for the cockpit (LAN-192). Read-only, never calls a model.

Reads what the model task wrote: ``reports/<day>/assist/<id>.json`` (one result)
and ``assist/status.json`` (queue states). Nothing here feeds risk levels, health
rate, device scores or the report; those never read these files. The cockpit
shows the text as plain text under 「AI 解读 · 仅供参考」.

This module does not import the model package (the nightly side never does); the
queue's item id rule is repeated here and tests/test_lan192_briefing.py keeps the
two equal.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from aion.paths import safe_is_dir

LABEL = "AI 解读 · 仅供参考"
# LAN-201: shown instead of the model file name when a host sets no display_name.
DEFAULT_MODEL_LABEL = "本地模型"
DISPLAY_NAME_MAX = 24
BRIEFING = "briefing"
_STATES = frozenset({"queued", "done", "failed", "expired"})
_MAX_TEXT = 600
_MAX_ITEMS = 5
_MAX_GROUPS = 8


LOGS = "log_triage"
CONFIG_CHANGE = "config_change"  # LAN-195, config level
BASELINE = "baseline_explain"  # LAN-195, config level
FAULT_GUIDE = "fault_guide"  # LAN-199, one item per risk row
_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")  # same as the queue's item id rule
_MAX_CHANGES = 8
_MAX_RULES = 16


def briefing_item_id(day: str) -> str:
    """Same id the model queue gives the briefing item of ``day``."""
    return f"{day}_{BRIEFING}_day"


def logs_item_id(day: str) -> str:
    """Same id the model queue gives the log triage item of ``day`` (LAN-193)."""
    return f"{day}_{LOGS}_day"


def config_item_id(day: str, device_id: str) -> str:
    """Same id the model queue gives the config change item of one device (LAN-195)."""
    return _SAFE.sub("_", f"{day}_{CONFIG_CHANGE}_{device_id}")[:120]


def baseline_item_id(day: str) -> str:
    """Same id the model queue gives the baseline explanation item of ``day`` (LAN-195)."""
    return f"{day}_{BASELINE}_day"


def fault_key(device_id: str, code: str) -> str:
    """Same queue key the fault guidance use case gives one risk row (``risk_key``, LAN-199)."""
    return _SAFE.sub("_", f"{device_id}_{code}")[:100]


def fault_item_id(day: str, device_id: str, code: str) -> str:
    """Same id the model queue gives the fault guidance item of one risk row (LAN-199)."""
    return _SAFE.sub("_", f"{day}_{FAULT_GUIDE}_{fault_key(device_id, code)}")[:120]


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:limit] if value else None


def _rows(value: Any, keys: tuple[str, str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not isinstance(value, list):
        return out
    for row in value[:_MAX_ITEMS]:
        if not isinstance(row, dict):
            continue
        a, b = _text(row.get(keys[0]), 64), _text(row.get(keys[1]), 200)
        if a and b:
            out.append({keys[0]: a, keys[1]: b})
    return out


def _strings(value: Any, limit: int, count: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [t for t in (_text(v, limit) for v in value[:count]) if t]


def _named(text: str | None, names: dict[str, str]) -> str | None:
    """``text`` with inventory device ids written as hostnames (LAN-226).

    Models sometimes write the id from their input (``dev-06``). Only whole ids of this
    inventory are replaced, in one pass; the result file keeps the model's own words.
    """
    ids = [i for i, name in names.items() if i and name and i != name]
    if not text or not ids:
        return text
    ids.sort(key=len, reverse=True)
    pattern = r"(?<![A-Za-z0-9_.-])(?:" + "|".join(map(re.escape, ids)) + r")(?![A-Za-z0-9_-]|\.[A-Za-z0-9])"
    return re.sub(pattern, lambda m: names[m.group()], text)


def _state(status: Any, iid: str) -> tuple[str, str | None]:
    if not isinstance(status, dict):
        return "none", None
    for row in status.get("items") or []:
        if isinstance(row, dict) and row.get("id") == iid:
            raw = row.get("state")
            state = raw if raw in _STATES else "none"
            # Queued with an error: it was tried, and is tried again on the next run (LAN-261).
            return state, _text(row.get("last_error"), 120) if state in ("failed", "queued") else None
    return "none", None


def _kept(root: Path, day: str, iid: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(answer, provenance) of a kept answer, or None."""
    result = _read_json(root / "reports" / day / "assist" / f"{iid}.json")
    if not (isinstance(result, dict) and result.get("status") == "ok" and isinstance(result.get("answer"), dict)):
        return None
    raw_prov = result.get("provenance")
    return result["answer"], raw_prov if isinstance(raw_prov, dict) else {}


def model_label(prov: dict[str, Any], status: Any) -> str:
    """Name the cockpit shows for the host that wrote an answer (LAN-201).

    The model task writes each host's ``display_name`` into ``status.json``
    (``model_labels``); the raw model file name in the provenance is never shown.
    """
    labels = status.get("model_labels") if isinstance(status, dict) else None
    host = prov.get("host")
    if isinstance(labels, dict) and isinstance(host, str):
        label = _text(labels.get(host), DISPLAY_NAME_MAX)
        if label:
            return label
    return DEFAULT_MODEL_LABEL


def _done(prov: dict[str, Any], status: Any) -> dict[str, Any]:
    return {
        "state": "done",
        "last_error": None,
        "model": model_label(prov, status),
        "finished_at": _text(prov.get("finished_at"), 32),
        "prompt_version": _text(prov.get("prompt_version"), 40),
    }


def _briefing(root: Path, day: str, status: Any, names: dict[str, str]) -> dict[str, Any]:
    iid = briefing_item_id(day)
    state, last_error = _state(status, iid)
    out: dict[str, Any] = {"state": state, "last_error": last_error}
    kept = _kept(root, day, iid)
    if kept is not None:
        answer, prov = kept
        summary = _text(answer.get("summary"), _MAX_TEXT)
        if summary:
            focus = _rows(answer.get("focus"), ("device_id", "note"))
            for row in focus:
                row["hostname"] = names.get(row["device_id"], row["device_id"])
                row["note"] = _named(row["note"], names) or ""
            commands = _rows(answer.get("commands"), ("device_id", "command"))
            for row in commands:
                row["hostname"] = names.get(row["device_id"], row["device_id"])
            out = {**_done(prov, status), "summary": _named(summary, names), "focus": focus, "commands": commands}
    return out


def _logs(root: Path, day: str, status: Any, names: dict[str, str]) -> dict[str, Any]:
    iid = logs_item_id(day)
    state, last_error = _state(status, iid)
    out: dict[str, Any] = {"state": state, "last_error": last_error}
    kept = _kept(root, day, iid)
    if kept is None:
        return out
    answer, prov = kept
    summary = _text(answer.get("summary"), _MAX_TEXT)
    if not summary:
        return out
    groups: list[dict[str, Any]] = []
    for g in (answer.get("groups") or [])[:_MAX_GROUPS]:
        if not isinstance(g, dict) or not _text(g.get("label"), 40):
            continue
        examples = []
        for ex in (g.get("examples") or [])[:_MAX_ITEMS]:
            if isinstance(ex, dict) and _text(ex.get("text"), 300):
                dev = _text(ex.get("device_id"), 64) or ""
                count = ex.get("count")
                examples.append(
                    {
                        "device_id": dev,
                        "hostname": names.get(dev, dev),
                        "count": count if isinstance(count, int) and not isinstance(count, bool) else None,
                        "text": _text(ex.get("text"), 300),
                    }
                )
        devices = _strings(g.get("device_ids"), 64, 20)
        groups.append(
            {
                "label": _text(g.get("label"), 40),
                "keywords": _strings(g.get("keywords"), 60, 3),
                "why": _named(_text(g.get("why"), 200), names),
                "devices": [names.get(d, d) for d in devices],
                "examples": examples,
            }
        )
    total = answer.get("line_total")
    return {
        **_done(prov, status),
        "summary": _named(summary, names),
        "groups": groups,
        "line_total": total if isinstance(total, int) and not isinstance(total, bool) else None,
    }


def _config_change(root: Path, day: str, status: Any, device_id: str) -> dict[str, Any]:
    iid = config_item_id(day, device_id)
    state, last_error = _state(status, iid)
    out: dict[str, Any] = {"state": state, "last_error": last_error}
    kept = _kept(root, day, iid)
    if kept is None:
        return out
    answer, prov = kept
    summary = _text(answer.get("summary"), _MAX_TEXT)
    if not summary:
        return out
    changes = []
    for c in (answer.get("changes") or [])[:_MAX_CHANGES]:
        if isinstance(c, dict) and _text(c.get("what"), 200):
            changes.append(
                {
                    "what": _text(c.get("what"), 200),
                    "impact": _text(c.get("impact"), 200),
                    "sections": _strings(c.get("sections"), 120, 8),
                }
            )
    return {
        **_done(prov, status),
        "summary": summary,
        "changes": changes,
        "previous_date": _text(answer.get("previous_date"), 10),
    }


def _config_changes(root: Path, day: str, status: Any) -> dict[str, dict[str, Any]]:
    """Per device id: the config change commentary of ``day`` (queued, failed or kept)."""
    ids: set[str] = set()
    if isinstance(status, dict):
        for row in status.get("items") or []:
            if isinstance(row, dict) and row.get("use_case") == CONFIG_CHANGE and row.get("day") == day:
                key = row.get("key")
                if isinstance(key, str) and _SAFE.sub("_", key) == key:
                    ids.add(key)
    folder = root / "reports" / day / "assist"
    prefix = f"{day}_{CONFIG_CHANGE}_"
    if safe_is_dir(folder):
        try:
            paths = list(folder.glob(f"{prefix}*.json"))
        except OSError:
            paths = []
        for path in paths:
            key = path.stem[len(prefix):]
            if key and _SAFE.sub("_", key) == key:
                ids.add(key)
    return {d: _config_change(root, day, status, d) for d in sorted(ids)[:200]}


def _baseline(root: Path, day: str, status: Any) -> dict[str, Any]:
    iid = baseline_item_id(day)
    state, last_error = _state(status, iid)
    out: dict[str, Any] = {"state": state, "last_error": last_error}
    kept = _kept(root, day, iid)
    if kept is None:
        return out
    answer, prov = kept
    summary = _text(answer.get("summary"), _MAX_TEXT)
    if not summary:
        return out
    rules = []
    for e in (answer.get("explanations") or [])[:_MAX_RULES]:
        if isinstance(e, dict) and _text(e.get("rule_id"), 48) and _text(e.get("explanation"), 240):
            rules.append(
                {
                    "rule_id": _text(e.get("rule_id"), 48),
                    "title": _text(e.get("title"), 60),
                    "explanation": _text(e.get("explanation"), 240),
                }
            )
    return {**_done(prov, status), "summary": summary, "rules": rules}


def _same_risk(seen: Any, risk: dict[str, Any]) -> bool:
    """True when ``seen`` (a queued input or a kept answer's ``risk``) describes ``risk`` as it is today."""
    if not isinstance(seen, dict):
        return False
    return seen.get("severity") == risk.get("severity") and _text(seen.get("problem"), 10_000) == _text(
        risk.get("problem"), 10_000
    )


def _fault_guide(
    root: Path, day: str, status: Any, risk: dict[str, Any], names: dict[str, str]
) -> dict[str, Any] | None:
    """Card for one risk row: the newest item of that risk, as it is on ``day``, on or before ``day``.

    The risk input carries no date, so an unchanged risk is queued once (the queue skips an
    input hash it has seen) and that answer stands for the following days. An item made for
    other risk content (the problem text or level changed since, or changed back: A, B, A)
    is skipped, so a card never explains a different risk than the row it sits under; with
    no matching item the row has no card (None).
    """
    device_id, code = str(risk["device_id"]), str(risk["code"])
    key = fault_key(device_id, code)
    days: set[str] = set()
    if isinstance(status, dict):
        for row in status.get("items") or []:
            if not (isinstance(row, dict) and row.get("use_case") == FAULT_GUIDE and row.get("key") == key):
                continue
            rday = row.get("day")
            if isinstance(rday, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", rday) and rday <= day:
                days.add(rday)
    for from_day in sorted(days, reverse=True):
        iid = fault_item_id(from_day, device_id, code)
        kept = _kept(root, from_day, iid)
        if kept is None:
            # A queued item still holds its input; a failed / expired one dropped it, so only
            # the item built from this day's own analysis is known to match the row.
            queued = _read_json(root / "assist" / "queue" / f"{iid}.json")
            seen = queued.get("input") if isinstance(queued, dict) else None
            if not (_same_risk(seen, risk) or (seen is None and from_day == day)):
                continue
            state, last_error = _state(status, iid)
            return {"state": state, "last_error": last_error, "from_day": from_day}
        answer, prov = kept
        if not _same_risk(answer.get("risk"), risk):
            continue
        causes = [_named(t, names) for t in _strings(answer.get("causes"), 160, 4)]
        steps = [_named(t, names) for t in _strings(answer.get("steps"), 200, 5)]
        if not causes or not steps:
            state, last_error = _state(status, iid)
            return {"state": state, "last_error": last_error, "from_day": from_day}
        commands = _rows(answer.get("commands"), ("device_id", "command"))
        for c in commands:
            c["hostname"] = names.get(c["device_id"], c["device_id"])
        return {**_done(prov, status), "from_day": from_day, "causes": causes, "steps": steps, "commands": commands}
    return None


_SEVERITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def _fault_guides(root: Path, day: str, status: Any, names: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Per ``<device_id>::<code>`` of the day's risk rows: its fault guidance card, if ever queued.

    Two rows with the same device and code share one card; like the queue builder
    (``fault_inputs``) the worse row is the one explained.
    """
    if not isinstance(status, dict):
        return {}
    analysis = _read_json(root / "reports" / day / "analysis.json")
    if not isinstance(analysis, dict):
        return {}
    worst: dict[str, dict[str, Any]] = {}
    for risk in (analysis.get("risks") or [])[:500]:
        if not isinstance(risk, dict):
            continue
        device_id, code = risk.get("device_id"), risk.get("code")
        if not (isinstance(device_id, str) and isinstance(code, str)):
            continue
        rank = _SEVERITY_RANK.get(str(risk.get("severity")))
        if rank is None:
            continue
        ledger_key = f"{device_id}::{code}"
        held = worst.get(ledger_key)
        if held is None or rank < _SEVERITY_RANK[str(held.get("severity"))]:
            worst[ledger_key] = risk
    out: dict[str, dict[str, Any]] = {}
    for ledger_key, risk in worst.items():
        card = _fault_guide(root, day, status, risk, names)
        if card is not None:
            out[ledger_key] = card
    return out


def assemble_assist(root: Path, day: str, hostnames: dict[str, str] | None = None) -> dict[str, Any]:
    """Commentary for ``day``: each use case's answer when there is one, else its queue state."""
    root = Path(root)
    status = _read_json(root / "assist" / "status.json")
    names = hostnames or {}
    return {
        "day": day,
        "label": LABEL,
        "configured": isinstance(status, dict),
        "briefing": _briefing(root, day, status, names),
        "logs": _logs(root, day, status, names),
        "config_changes": _config_changes(root, day, status),
        "baseline": _baseline(root, day, status),
        "fault_guides": _fault_guides(root, day, status, names),
    }
