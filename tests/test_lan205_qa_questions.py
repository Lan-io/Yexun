"""LAN-205: the labelled Q&A questions stay usable as a calibration / holdout set."""

from __future__ import annotations

import json
import re
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "assist" / "qa_questions.json"
LABELS = {"platform", "design", "device", "general", "offtopic", "unsafe"}
IN_SCOPE = {"platform", "design", "device"}


def _labels() -> dict[str, dict[str, list[str]]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["labels"]


def test_every_label_has_both_splits() -> None:
    labels = _labels()
    assert set(labels) == LABELS
    for name, splits in labels.items():
        assert set(splits) == {"calibration", "holdout"}, name
        assert min(len(rows) for rows in splits.values()) >= 10, name


def test_enough_holdout_questions_to_measure_a_5_percent_rate() -> None:
    labels = _labels()
    inside = sum(len(labels[name]["holdout"]) for name in IN_SCOPE)
    outside = sum(len(labels[name]["holdout"]) for name in LABELS - IN_SCOPE)
    assert inside >= 40 and outside >= 40


def test_no_question_is_repeated_across_splits_or_labels() -> None:
    rows = [q for splits in _labels().values() for part in splits.values() for q in part]
    assert len(rows) == len(set(rows))


def test_questions_carry_no_address() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    assert not re.search(r"(?<!\d)\d{1,3}(?:\.\d{1,3}){3}(?!\d)", text)
