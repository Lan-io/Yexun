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
from pathlib import Path
from typing import Any

LABEL = "AI 解读 · 仅供参考"
BRIEFING = "briefing"
_STATES = frozenset({"queued", "done", "failed", "expired"})
_MAX_TEXT = 600
_MAX_ITEMS = 5


def briefing_item_id(day: str) -> str:
    """Same id the daytime queue gives the briefing item of ``day``."""
    return f"{day}_{BRIEFING}_day"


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


def assemble_assist(root: Path, day: str, hostnames: dict[str, str] | None = None) -> dict[str, Any]:
    """Briefing commentary for ``day``: the answer when there is one, else the queue state."""
    root = Path(root)
    status = _read_json(root / "assist" / "status.json")
    configured = isinstance(status, dict)
    iid = briefing_item_id(day)

    state = "none"
    last_error: str | None = None
    if configured:
        for row in status.get("items") or []:
            if isinstance(row, dict) and row.get("id") == iid:
                raw_state = row.get("state")
                state = raw_state if raw_state in _STATES else "none"
                last_error = _text(row.get("last_error"), 120)
                break

    briefing: dict[str, Any] = {"state": state, "last_error": last_error if state == "failed" else None}
    result = _read_json(root / "reports" / day / "assist" / f"{iid}.json")
    if isinstance(result, dict) and result.get("status") == "ok" and isinstance(result.get("answer"), dict):
        answer = result["answer"]
        raw_prov = result.get("provenance")
        prov: dict[str, Any] = raw_prov if isinstance(raw_prov, dict) else {}
        summary = _text(answer.get("summary"), _MAX_TEXT)
        if summary:
            names = hostnames or {}
            focus = _rows(answer.get("focus"), ("device_id", "note"))
            for row in focus:
                row["hostname"] = names.get(row["device_id"], row["device_id"])
            commands = _rows(answer.get("commands"), ("device_id", "command"))
            for row in commands:
                row["hostname"] = names.get(row["device_id"], row["device_id"])
            briefing = {
                "state": "done",
                "last_error": None,
                "summary": summary,
                "focus": focus,
                "commands": commands,
                "model": _text(prov.get("model"), 80),
                "finished_at": _text(prov.get("finished_at"), 32),
                "prompt_version": _text(prov.get("prompt_version"), 40),
            }
    return {"day": day, "label": LABEL, "configured": configured, "briefing": briefing}
