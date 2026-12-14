"""Model side-commentary for the cockpit (LAN-192). Read-only, never calls a model.

Reads what the daytime task wrote: ``reports/<day>/assist/<id>.json`` (one result)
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

LABEL = "AI 解读 · 仅供参考"
BRIEFING = "briefing"
_STATES = frozenset({"queued", "done", "failed", "expired"})
_MAX_TEXT = 600
_MAX_ITEMS = 5
_MAX_GROUPS = 8


LOGS = "log_triage"
CONFIG_CHANGE = "config_change"  # LAN-195, config level
BASELINE = "baseline_explain"  # LAN-195, config level
_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")  # same as the queue's item id rule
_MAX_CHANGES = 8
_MAX_RULES = 16


def briefing_item_id(day: str) -> str:
    """Same id the daytime queue gives the briefing item of ``day``."""
    return f"{day}_{BRIEFING}_day"


def logs_item_id(day: str) -> str:
    """Same id the daytime queue gives the log triage item of ``day`` (LAN-193)."""
    return f"{day}_{LOGS}_day"


def config_item_id(day: str, device_id: str) -> str:
    """Same id the daytime queue gives the config change item of one device (LAN-195)."""
    return _SAFE.sub("_", f"{day}_{CONFIG_CHANGE}_{device_id}")[:120]


def baseline_item_id(day: str) -> str:
    """Same id the daytime queue gives the baseline explanation item of ``day`` (LAN-195)."""
    return f"{day}_{BASELINE}_day"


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


def _state(status: Any, iid: str) -> tuple[str, str | None]:
    if not isinstance(status, dict):
        return "none", None
    for row in status.get("items") or []:
        if isinstance(row, dict) and row.get("id") == iid:
            raw = row.get("state")
            state = raw if raw in _STATES else "none"
            return state, _text(row.get("last_error"), 120) if state == "failed" else None
    return "none", None


def _kept(root: Path, day: str, iid: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(answer, provenance) of a kept answer, or None."""
    result = _read_json(root / "reports" / day / "assist" / f"{iid}.json")
    if not (isinstance(result, dict) and result.get("status") == "ok" and isinstance(result.get("answer"), dict)):
        return None
    raw_prov = result.get("provenance")
    return result["answer"], raw_prov if isinstance(raw_prov, dict) else {}


def _done(prov: dict[str, Any]) -> dict[str, Any]:
    return {
        "state": "done",
        "last_error": None,
        "model": _text(prov.get("model"), 80),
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
            commands = _rows(answer.get("commands"), ("device_id", "command"))
            for row in commands:
                row["hostname"] = names.get(row["device_id"], row["device_id"])
            out = {**_done(prov), "summary": summary, "focus": focus, "commands": commands}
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
                "why": _text(g.get("why"), 200),
                "devices": [names.get(d, d) for d in devices],
                "examples": examples,
            }
        )
    total = answer.get("line_total")
    return {
        **_done(prov),
        "summary": summary,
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
        **_done(prov),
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
    if folder.is_dir():
        for path in folder.glob(f"{prefix}*.json"):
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
    return {**_done(prov), "summary": summary, "rules": rules}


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
    }
