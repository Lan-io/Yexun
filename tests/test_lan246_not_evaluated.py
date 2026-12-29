"""LAN-246: a problem whose output could not be read that night is not known to be over.

The reports here are written by the real report code from the sample data set, with one device's
files changed, so the wording and the fields are the ones production has.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.analysis.load_day import SECTION_LABELS  # noqa: E402
from aion.cockpit.deck import assemble_fleet  # noqa: E402
from aion.cockpit.holds import HOLDS_REL, assemble_holds  # noqa: E402
from aion.cockpit.risk_nights import assemble_risk_nights  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402
from aion.report.cli import generate_daily_report  # noqa: E402

DAY = date(2026, 12, 19)
BEFORE = DAY - timedelta(days=1)
DEVICE = "dev-01"
Files = dict[str, dict[str, Any]]
Change = Callable[[Files], None]


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("lan246") / "sample"
    build_sample_dataset(base, days=2, today=DAY, now=datetime(2026, 12, 19, 9))
    return base


@pytest.fixture
def root(sample: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(sample, tmp_path / "root"))


def _night(root: Path, day: date, change: Change) -> None:
    """Change what was collected from the device that night and write the report again."""
    base = root / "data" / day.isoformat() / DEVICE
    names = ("environment.json", "alarms.json", "clock.json", "resources.json", "meta_standard.json", "config_backup.json")
    files: Files = {name: json.loads((base / name).read_text(encoding="utf-8")) for name in names}
    change(files)
    for name in names:
        path = base / name
        path.unlink()
        if name in files:
            broken = files[name].get("broken")
            path.write_text(broken if isinstance(broken, str) else json.dumps(files[name]), encoding="utf-8")
    generate_daily_report(day, root=root, write_markdown=False, settings={"thresholds": {}})


def _state(root: Path, code: str, day: date = DAY) -> str:
    payload = assemble_risk_nights(root, day, DEVICE, 1, code=code)
    assert payload is not None
    return payload["risks"][0]["nights"][-1]["state"]


def _hold(root: Path, code: str) -> str:
    path = root / HOLDS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"device_id": DEVICE, "code": code, "reason": "待备件", "since": "2026-12-18", "until": "2027-01-15", "by": "值班"}
    path.write_text(yaml.safe_dump({"holds": [row]}, allow_unicode=True), encoding="utf-8")
    payload = assemble_holds(root, DAY)
    assert payload["errors"] == []
    return payload["items"][0]["state"]


# ---------------------------------------------------------------- what a night can look like


def _bad(section: str) -> Change:
    def change(files: Files) -> None:
        item = next(i for i in files["environment.json"][section]["items"] if i.get("online") != "Absent")
        item["state"] = "Fault"

    return change


def _unparsed(section: str) -> Change:
    def change(files: Files) -> None:
        files["environment.json"][section] = {"count": 0, "items": [], "source": "display x"}

    return change


def _failed(section: str) -> Change:
    """Every command of the section failed, so the parser had nothing to read."""

    def change(files: Files) -> None:
        name = {"ntp": "clock.json", "alarms": "alarms.json", "logs": "alarms.json"}.get(section, "environment.json")
        commands = files[name]["inputs"][section]
        if name == "environment.json":
            files[name][section] = {"count": 0, "items": []}
        if section == "logs":
            files[name]["recent_log_events"] = files[name]["recent_log_sample"] = []
        if section == "ntp":
            files[name]["ntp_synchronized"] = None
        for command in files["meta_standard.json"]["commands"]:
            if command["name"] in commands:
                command.update(ok=False, error="timed out", bytes=0, nonblank=False)

    return change


def _set(name: str, **values: Any) -> Change:
    return lambda files: files[name].update(values)


def _cpu(value: float | None) -> Change:
    return lambda files: files["resources.json"]["cpu"].update(system_cpu_usage_percent=value)


def _memory(value: float | None) -> Change:
    return lambda files: files["resources.json"]["memory"].update(memory_using_percent=value)


def _temperature(count: int) -> Change:
    return lambda files: files["environment.json"].update(temperature={"count": 4, "abnormal": count, "max_c": 40, "items": []})


def _drop(name: str) -> Change:
    def change(files: Files) -> None:
        del files[name]

    return change


def _nothing(files: Files) -> None:
    pass


OPTICAL = "2026-12-18 01:00:00 SITE-A %%01SRM/4/OPTPWRLOW(l)[1]:Optical module RX power is too low. (InterfaceName=XGigabitEthernet0/0/3)"


def _log(*lines: str) -> Change:
    return _set("alarms.json", recent_log_events=list(lines), recent_log_sample=list(lines))


CASES: list[tuple[str, Change, Change, Change]] = [
    # code, the night with the problem, a night without it, a night nobody could tell
    ("env_fan_fault", _bad("fans"), _nothing, _unparsed("fans")),
    ("env_fan_fault", _bad("fans"), _nothing, _failed("fans")),
    ("env_fan_fault", _bad("fans"), _unparsed("power"), _set("environment.json", broken="{")),
    ("env_power_fault", _bad("power"), _nothing, _unparsed("power")),
    ("env_power_fault", _bad("power"), _unparsed("fans"), _failed("power")),
    ("temperature_abnormal", _temperature(1), _temperature(0), _unparsed("temperature")),
    ("ntp_unsync", _set("clock.json", ntp_synchronized=False), _nothing, _failed("ntp")),
    ("ntp_unsync", _set("clock.json", ntp_synchronized=False), _nothing, _set("clock.json", ntp_synchronized=None)),
    ("cpu_critical", _cpu(97), _nothing, _cpu(None)),
    ("mem_critical", _memory(97), _nothing, _memory(None)),
    ("mem_critical", _memory(97), _nothing, _drop("resources.json")),
    ("alarm_optical_rx_low", _log(OPTICAL), _nothing, _failed("logs")),
    ("alarm_optical_rx_low", _log(OPTICAL), _nothing, _failed("alarms")),
    ("alarm_optical_rx_low", _log(OPTICAL), _nothing, _drop("alarms.json")),
    ("alarm_optical_rx_low", _log(OPTICAL), _nothing, _set("alarms.json", time_filter="none", recent_log_events=[], recent_log_sample=[])),
]


@pytest.mark.parametrize(("code", "bad", "good", "unread"), CASES)
def test_a_night_without_the_output_is_not_a_recovery(root: Path, code: str, bad: Change, good: Change, unread: Change) -> None:
    _night(root, BEFORE, bad)
    assert _state(root, code, BEFORE) == "present"

    _night(root, DAY, unread)
    assert _state(root, code) == "not_evaluated"
    assert _hold(root, code) == "active"
    fleet = assemble_fleet(root, DAY)
    trend = fleet["analysis"]["trend"]
    assert not [r for r in trend["resolved"] if (r["device_id"], r["code"]) == (DEVICE, code)]
    [row] = [r for r in trend["unconfirmed"] if (r["device_id"], r["code"]) == (DEVICE, code)]
    assert row["status"] == "unconfirmed"
    assert row["reason"] == "not_evaluated"
    assert row["reason_label"] == "未评估"


@pytest.mark.parametrize(("code", "bad", "good", "unread"), CASES)
def test_a_night_with_the_output_ends_it(root: Path, code: str, bad: Change, good: Change, unread: Change) -> None:
    _night(root, BEFORE, bad)
    _night(root, DAY, good)
    assert _state(root, code) == "absent"
    assert _hold(root, code) == "ended"


def test_a_source_that_never_answers_does_not_keep_an_alarm_hold(root: Path) -> None:
    """The model has no usable alarm table on any night: the risk came from the log, which was read."""

    def before(files: Files) -> None:
        _log(OPTICAL)(files)
        _failed("alarms")(files)

    _night(root, BEFORE, before)
    assert _state(root, "alarm_optical_rx_low", BEFORE) == "present"
    _night(root, DAY, _failed("alarms"))
    assert _state(root, "alarm_optical_rx_low") == "absent"
    assert _hold(root, "alarm_optical_rx_low") == "ended"


def test_a_power_alarm_hides_the_environment_row(root: Path) -> None:
    """The report keeps one of the two rows. The fault of the other one is not over."""
    code = "env_power_fault"
    _night(root, BEFORE, _bad("power"))
    _night(root, DAY, _bad("power"))
    path = root / "reports" / DAY.isoformat() / "analysis.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    for row in body["risks"]:
        if row["code"] == code:
            row["code"] = "alarm_power_fault"
    path.write_text(json.dumps(body), encoding="utf-8")
    assert _state(root, code) == "not_evaluated"


def test_an_older_report_without_these_fields_reads_as_before(root: Path) -> None:
    for day in (BEFORE, DAY):
        _night(root, day, _nothing)
        path = root / "reports" / day.isoformat() / "analysis.json"
        body = json.loads(path.read_text(encoding="utf-8"))
        body.pop("parse_warnings")
        for row in body["inspected"]:
            for name in ("cpu_percent", "memory_percent", "ntp_synchronized"):
                row.pop(name)
        path.write_text(json.dumps(body), encoding="utf-8")
    for code in ("env_fan_fault", "cpu_high", "ntp_unsync", "alarm_port_down", "backup_missing"):
        assert _state(root, code) == "absent"


def test_the_labels_do_not_start_with_one_another() -> None:
    labels = list(SECTION_LABELS.values())
    assert not [(a, b) for a in labels for b in labels if a != b and a.startswith(b)]
