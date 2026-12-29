"""LAN-223 hold list: states, mistakes in the file, and that it only changes display."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.deck import assemble_fleet  # noqa: E402
from aion.cockpit.holds import HOLDS_REL, LEGACY_HOLDS_REL, assemble_holds, parse_holds  # noqa: E402
from aion.config import PROJECT_ROOT  # noqa: E402

DAY = date(2026, 12, 19)
FAN = ("dev-01", "env_fan_fault")


def _hold(**over: Any) -> dict[str, Any]:
    return {
        "device_id": FAN[0],
        "code": FAN[1],
        "reason": "待备件",
        "note": "已下单",
        "since": "2026-12-15",
        "until": "2027-01-15",
        "by": "值班",
        **over,
    }


def _list(root: Path, *rows: Any) -> None:
    path = root / HOLDS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"holds": list(rows)}, allow_unicode=True), encoding="utf-8")


def _report(root: Path, day: date, *risks: tuple[str, str], status: str = "ok") -> None:
    path = root / "reports" / day.isoformat() / "analysis.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "date": day.isoformat(),
        "inspected": [{"device_id": "dev-01", "basic_status": status, "standard_status": status}],
        "risks": [{"device_id": d, "code": c, "severity": "P1"} for d, c in risks],
    }
    path.write_text(json.dumps(body), encoding="utf-8")


def _days(root: Path, first: int, last: int) -> None:
    for number in range(first, last + 1):
        _report(root, date(2026, 12, number), FAN)


def _one(root: Path, day: date = DAY) -> dict[str, Any]:
    payload = assemble_holds(root, day)
    assert payload["errors"] == []
    return payload["items"][0]


def test_active_hold_with_history(tmp_path: Path) -> None:
    _days(tmp_path, 10, 19)
    _list(tmp_path, _hold())
    item = _one(tmp_path)
    assert (item["state"], item["reason"], item["until"]) == ("active", "待备件", "2027-01-15")
    assert len(item["history"]) == 30
    assert item["history"][-10:] == [True] * 10
    assert item["history"][0] is None


@pytest.mark.parametrize(("until", "state"), [("2026-12-20", "active"), ("2026-12-19", "expired"), ("2026-12-18", "expired")])
def test_expires_on_the_review_date(tmp_path: Path, until: str, state: str) -> None:
    _days(tmp_path, 15, 19)
    _list(tmp_path, _hold(until=until))
    assert _one(tmp_path)["state"] == state


def test_recovery_ends_the_hold_for_good(tmp_path: Path) -> None:
    _days(tmp_path, 15, 19)
    _report(tmp_path, date(2026, 12, 17))  # collected, problem gone; back on the 18th
    _list(tmp_path, _hold())
    assert _one(tmp_path)["state"] == "ended"
    assert _one(tmp_path, date(2026, 12, 16))["state"] == "active"


def test_absence_before_registration_does_not_matter(tmp_path: Path) -> None:
    _report(tmp_path, date(2026, 12, 14))
    _days(tmp_path, 15, 19)
    _list(tmp_path, _hold())
    assert _one(tmp_path)["state"] == "active"


def test_missing_report_or_failed_collection_is_not_a_recovery(tmp_path: Path) -> None:
    _days(tmp_path, 15, 16)
    _report(tmp_path, date(2026, 12, 18), status="fail")  # no report at all on the 17th
    _report(tmp_path, DAY, FAN)
    _list(tmp_path, _hold())
    item = _one(tmp_path)
    assert item["state"] == "active"
    assert item["history"][-4:] == [True, None, None, True]


@pytest.mark.parametrize("basic", ["fail", "skipped", "data", "—", None])
def test_a_night_without_a_good_basic_pass_is_not_a_recovery(tmp_path: Path, basic: str | None) -> None:
    _days(tmp_path, 15, 19)
    path = tmp_path / "reports" / "2026-12-17" / "analysis.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["inspected"][0]["basic_status"] = basic  # standard went through
    body["risks"] = []
    path.write_text(json.dumps(body), encoding="utf-8")
    _list(tmp_path, _hold())
    item = _one(tmp_path)
    assert (item["state"], item["history"][-3]) == ("active", None)


def test_nights_nobody_knows_do_not_keep_a_hold_for_ever(tmp_path: Path) -> None:
    """The review day comes anyway, and the next good night without the problem ends the hold."""
    for day in range(15, 20):
        _report(tmp_path, date(2026, 12, day))
        path = tmp_path / "reports" / f"2026-12-{day}" / "analysis.json"
        body = json.loads(path.read_text(encoding="utf-8"))
        body["inspected"][0]["basic_status"] = "fail"
        path.write_text(json.dumps(body), encoding="utf-8")
    _list(tmp_path, _hold(until="2026-12-19"))
    assert _one(tmp_path, date(2026, 12, 18))["state"] == "active"
    assert _one(tmp_path)["state"] == "expired"
    _report(tmp_path, date(2026, 12, 20))
    assert _one(tmp_path, date(2026, 12, 20))["state"] == "ended"


def test_hold_is_not_shown_before_it_was_registered(tmp_path: Path) -> None:
    _days(tmp_path, 10, 19)
    _list(tmp_path, _hold())
    assert assemble_holds(tmp_path, date(2026, 12, 14))["items"] == []


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"reason": "以后再说"}, "reason"),
        ({"until": "明年"}, "YYYY-MM-DD"),
        ({"until": "2026-12-15"}, "晚于"),
        ({"by": ""}, "by"),
        ({"device_id": "dev-99"}, "清单"),
        ({"severity": "P3"}, "不认识"),
    ],
)
def test_bad_entry_is_reported_and_the_rest_still_work(over: dict[str, str], message: str) -> None:
    good = _hold(code="cpu_high")
    holds, errors = parse_holds({"holds": [_hold(**over), good, good, "x"]}, {"dev-01"})
    assert [h.code for h in holds] == ["cpu_high"]
    assert len(errors) == 3
    assert errors[0].startswith("第 1 条") and message in errors[0]
    assert "重复" in errors[1]


@pytest.mark.parametrize("text", ["holds: [", "- a\n- b\n", "holds: 3\n", "holds:\n  - since: 2026-02-30\n"])
def test_broken_file_holds_nothing_and_says_so(tmp_path: Path, text: str) -> None:
    path = tmp_path / HOLDS_REL
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    payload = assemble_holds(tmp_path, DAY)
    assert payload["items"] == []
    assert len(payload["errors"]) == 1
    assert str(tmp_path) not in payload["errors"][0]


@pytest.mark.parametrize("text", [None, "", "holds:\n", "holds: []\n"])
def test_missing_or_empty_file_is_fine(tmp_path: Path, text: str | None) -> None:
    if text is not None:
        path = tmp_path / HOLDS_REL
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    assert assemble_holds(tmp_path, DAY) == {"items": [], "errors": []}


def test_demo_root_never_reads_the_real_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program, data = tmp_path / "program", tmp_path / "data"
    data.mkdir()
    _list(program, _hold(since=(DAY - timedelta(days=1)).isoformat()))
    assert len(assemble_holds(data, DAY, program_root=program)["items"]) == 1
    monkeypatch.setattr("aion.cockpit.holds.is_demo_root", lambda _root: True)
    assert assemble_holds(data, DAY, program_root=program)["items"] == []


def test_only_the_holds_field_of_the_payload_changes(tmp_path: Path) -> None:
    _days(tmp_path, 15, 19)
    before = assemble_fleet(tmp_path, DAY)
    _list(tmp_path, _hold())
    after = assemble_fleet(tmp_path, DAY)
    assert before.pop("holds") == {"items": [], "errors": []}
    assert after.pop("holds")["items"][0]["state"] == "active"
    assert after == before


def test_nightly_code_does_not_know_the_hold_list() -> None:
    users = [
        p.relative_to(PROJECT_ROOT).as_posix()
        for folder in ("src", "scripts")
        for p in (PROJECT_ROOT / folder).rglob("*.py")
        if "risk-holds" in (text := p.read_text(encoding="utf-8")) or "cockpit.holds" in text
    ]
    assert sorted(users) == [
        # LAN-254: the commentary leaves risks on hold out of what it asks the model. Not a nightly stage.
        "src/aion/assist/briefing.py",
        "src/aion/auth/api.py",
        "src/aion/cockpit/deck.py",
        "src/aion/cockpit/holds.py",
    ]


def test_the_old_path_is_shown_until_a_new_file_exists(tmp_path: Path) -> None:
    legacy = tmp_path / LEGACY_HOLDS_REL
    legacy.parent.mkdir(parents=True)
    legacy.write_text(yaml.safe_dump({"holds": [_hold()]}, allow_unicode=True), encoding="utf-8")
    assert [item["code"] for item in assemble_holds(tmp_path, DAY)["items"]] == [FAN[1]]
    _list(tmp_path, _hold(code="cpu_high"))
    assert [item["code"] for item in assemble_holds(tmp_path, DAY)["items"]] == ["cpu_high"]
    assert legacy.is_file()


def test_sample_file_is_valid() -> None:
    raw = yaml.safe_load((PROJECT_ROOT / "config" / "risk-holds.example.yaml").read_text(encoding="utf-8"))
    holds, errors = parse_holds(raw)
    assert errors == [] and len(holds) == 1
