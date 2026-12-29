"""LAN-253: the nights of one risk agree with each night's report, and gaps stay visible."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.api import dispatch  # noqa: E402
from aion.cockpit.deck import assemble_fleet  # noqa: E402
from aion.cockpit.risk_nights import assemble_risk_nights  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402

DAY = date(2026, 12, 19)
FAN = "env_fan_fault"
Risk = tuple[str, str, str]


def _inventory(root: Path) -> None:
    example = json.loads((_ROOT / "docs" / "device-inventory.example.json").read_text(encoding="utf-8"))
    rows = [row for row in example if row["id"] in ("dev-01", "dev-02")]
    path = root / "config" / "device-inventory.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")


def _report(root: Path, day: date, *risks: Risk, ok: tuple[str, ...] = ("dev-01", "dev-02")) -> None:
    path = root / "reports" / day.isoformat() / "analysis.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "date": day.isoformat(),
        "inspected": [
            {
                "device_id": d,
                "basic_status": "ok" if d in ok else "fail",
                "standard_status": "ok" if d in ok else "fail",
            }
            for d in ("dev-01", "dev-02")
        ],
        "risks": [{"device_id": d, "code": c, "severity": s} for d, c, s in risks],
    }
    path.write_text(json.dumps(body), encoding="utf-8")


def _nights(root: Path, code: str = FAN, days: int = 5, day: date = DAY) -> list[tuple[str, str | None]]:
    payload = assemble_risk_nights(root, day, "dev-01", days, code=code)
    assert payload is not None
    [risk] = payload["risks"]
    assert risk["code"] == code
    assert [n["date"] for n in risk["nights"]] == [(day - timedelta(days=b)).isoformat() for b in range(days - 1, -1, -1)]
    return [(n["state"], n["severity"]) for n in risk["nights"]]


def _get(root: Path, query: str, device: str = "dev-01") -> tuple[int, dict[str, Any]]:
    now = datetime(2026, 12, 19, 9)
    resp = dispatch(root, "GET", f"/api/device/{device}/risks?{query}", now=now)
    return resp.status, json.loads(resp.body)


def test_a_gap_a_missing_report_and_a_failed_collection_are_told_apart(tmp_path: Path) -> None:
    _report(tmp_path, date(2026, 12, 15), ("dev-01", FAN, "P1"))
    _report(tmp_path, date(2026, 12, 16), ("dev-02", FAN, "P1"))  # another device's risk is not this one
    # no report on the 17th
    _report(tmp_path, date(2026, 12, 18), ("dev-01", "collect_failed", "P1"), ok=("dev-02",))
    _report(tmp_path, DAY, ("dev-01", FAN, "P2"))
    _inventory(tmp_path)
    assert _nights(tmp_path) == [
        ("present", "P1"),
        ("absent", None),
        ("no_report", None),
        ("not_collected", None),
        ("present", "P2"),
    ]


def test_a_night_without_the_basic_pass_does_not_say_the_risk_is_gone(tmp_path: Path) -> None:
    """CPU and memory come from the basic pass: standard alone cannot show that they are fine."""
    _inventory(tmp_path)
    _report(tmp_path, DAY, ("dev-01", "collect_fail", "P1"))
    path = tmp_path / "reports" / DAY.isoformat() / "analysis.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    for basic, state in (("fail", "not_collected"), ("skipped", "not_collected"), ("ok", "absent")):
        body["inspected"][0]["basic_status"] = basic
        path.write_text(json.dumps(body), encoding="utf-8")
        assert _nights(tmp_path, code="cpu_high", days=1) == [(state, None)]


def test_nights_of_another_port_can_be_told_apart(tmp_path: Path) -> None:
    code = "alarm_port_down"
    _inventory(tmp_path)
    for day, ports in ((date(2026, 12, 18), ["XGE1/0/9", "XGE1/0/2"]), (DAY, ["XGigabitEthernet1/0/9"])):
        _report(tmp_path, day, ("dev-01", code, "P2"))
        path = tmp_path / "reports" / day.isoformat() / "analysis.json"
        body = json.loads(path.read_text(encoding="utf-8"))
        body["risks"][0]["ports"] = ports
        path.write_text(json.dumps(body), encoding="utf-8")
    payload = assemble_risk_nights(tmp_path, DAY, "dev-01", 3, code=code)
    assert payload is not None
    assert [n["ports"] for n in payload["risks"][0]["nights"]] == [[], ["xge1/0/2", "xge1/0/9"], ["xge1/0/9"]]


def test_every_code_seen_in_the_window_last_night_first(tmp_path: Path) -> None:
    _report(tmp_path, date(2026, 12, 1), ("dev-01", "mem_high", "P2"))  # before the window
    _report(tmp_path, date(2026, 12, 17), ("dev-01", "ntp_unsync", "P3"), ("dev-01", "cpu_high", "P2"))
    _report(tmp_path, DAY, ("dev-01", "ntp_unsync", "P3"), ("dev-01", FAN, "P1"))
    payload = assemble_risk_nights(tmp_path, DAY, "dev-01", 5)
    assert payload is not None
    assert [risk["code"] for risk in payload["risks"]] == [FAN, "ntp_unsync", "cpu_high"]


def test_several_rows_of_one_code_give_the_worst_level(tmp_path: Path) -> None:
    _report(tmp_path, DAY, ("dev-01", FAN, "P3"), ("dev-01", FAN, "P1"), ("dev-01", FAN, "P2"))
    _inventory(tmp_path)
    assert _nights(tmp_path, days=1) == [("present", "P1")]


def test_an_unknown_code_is_absent_only_where_the_device_was_collected(tmp_path: Path) -> None:
    _inventory(tmp_path)
    _report(tmp_path, DAY)
    assert _nights(tmp_path, code="never_seen", days=2) == [("no_report", None), ("absent", None)]


def test_a_date_before_all_reports_knows_nothing(tmp_path: Path) -> None:
    _inventory(tmp_path)
    _report(tmp_path, DAY, ("dev-01", FAN, "P1"))
    assert _nights(tmp_path, day=date(2026, 1, 3), days=3) == [("no_report", None)] * 3
    payload = assemble_risk_nights(tmp_path, date(2026, 1, 3), "dev-01", 3)
    assert payload is not None and payload["risks"] == []


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        '{"date": "2026-12-19"}',
        '{"inspected": [{"device_id": "dev-01"}], "risks": [{"device_id": "dev-01", "code": "env_fan_fault", "severity": "HIGH"}]}',
    ],
)
def test_a_damaged_report_is_not_a_clean_night(tmp_path: Path, text: str) -> None:
    _inventory(tmp_path)
    path = tmp_path / "reports" / DAY.isoformat() / "analysis.json"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    assert _nights(tmp_path, days=1) == [("no_report", None)]


def test_route(tmp_path: Path) -> None:
    _inventory(tmp_path)
    _report(tmp_path, DAY, ("dev-01", FAN, "P1"))
    status, body = _get(tmp_path, f"date={DAY}&code={FAN}")
    assert (status, body["end"], body["device_id"]) == (200, "2026-12-19", "dev-01")
    assert len(body["risks"][0]["nights"]) == 30
    assert _get(tmp_path, f"date={DAY}&days=3")[1]["risks"][0]["nights"][0]["date"] == "2026-12-17"
    assert _get(tmp_path, "date=2026-99-99")[1]["error"] == "invalid_date"
    assert _get(tmp_path, f"date={DAY}&days=x")[1]["error"] == "invalid_days"
    assert _get(tmp_path, f"date={DAY}&code=a/b")[1]["error"] == "invalid_code"
    assert _get(tmp_path, f"date={DAY}", device="dev-99")[0] == 404
    assert dispatch(tmp_path, "POST", "/api/device/dev-01/risks").status == 405


def test_a_device_gone_from_the_inventory_keeps_its_nights(tmp_path: Path) -> None:
    _report(tmp_path, DAY, ("dev-01", FAN, "P1"))
    assert _get(tmp_path, f"date={DAY}")[0] == 200


def test_it_agrees_with_the_risk_list_of_each_night(tmp_path: Path) -> None:
    now = datetime(2026, 12, 19, 8, tzinfo=timezone(timedelta(hours=8)))
    root = tmp_path / "sample"
    build_sample_dataset(root, days=3, today=DAY, now=now)
    # Break one night: the sample is the same every day.
    path = root / "reports" / "2026-12-18" / "analysis.json"
    middle = json.loads(path.read_text(encoding="utf-8"))
    middle["risks"] = []
    path.write_text(json.dumps(middle, ensure_ascii=False), encoding="utf-8")

    for back in range(3):
        night = DAY - timedelta(days=back)
        fleet = assemble_fleet(root, night)
        listed = {(r["device_id"], r["code"]): r["severity"] for r in fleet["analysis"]["risks"]}
        told: dict[tuple[str, str], str | None] = {}
        for card in fleet["devices"]:
            payload = assemble_risk_nights(root, DAY, card["device_id"], 3)
            assert payload is not None
            for risk in payload["risks"]:
                row = next(n for n in risk["nights"] if n["date"] == night.isoformat())
                if row["state"] == "present":
                    told[(card["device_id"], risk["code"])] = row["severity"]
        assert told == listed
    assert listed  # the sample has a risk, so this compared something
