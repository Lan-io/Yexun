"""Local record of questions and answers (LAN-208): one JSON line each, kept 30 days.

``<data root>/assist/qa/records/<day>.jsonl``. Only the redacted question is written; an
answer that failed its checks leaves its errors, never its text. ``user`` is the account that
asked, empty behind the shared passcode.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from aion.assist.channel import qa_dir
from aion.assist.qa.engine import Outcome

KEEP_DAYS = 30


def records_dir(root: Path) -> Path:
    return qa_dir(root) / "records"


def append(root: Path, question: str, outcome: Outcome, *, now: datetime, seconds: float, user: str = "") -> None:
    folder = records_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    row = {
        "at": now.replace(microsecond=0).isoformat(),
        "user": user,
        "question": question,
        "status": outcome.status,
        "code": outcome.code,
        "label": outcome.label,
        "text": outcome.text,
        "sources": outcome.sources,
        "commands": outcome.commands,
        "day": outcome.day,
        "errors": outcome.errors,
        "provenance": outcome.provenance,
        "seconds": round(seconds, 1),
    }
    with (folder / f"{now.date().isoformat()}.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    prune(root, now.date())


def prune(root: Path, today: date) -> None:
    """Remove day files older than ``KEEP_DAYS``. Other files in the folder are left alone."""
    for path in records_dir(root).glob("????-??-??.jsonl"):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if today - day > timedelta(days=KEEP_DAYS):
            path.unlink(missing_ok=True)
