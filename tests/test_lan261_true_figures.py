"""LAN-261: what the first full test of the new cockpit found, on the side of the services."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
for folder in (REPO / "src", REPO / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from test_cockpit_deck import DAY, _tree  # noqa: E402  # pyright: ignore[reportPrivateUsage]

from aion.assist.queue import QUEUED  # noqa: E402
from aion.auth.service import page_of  # noqa: E402
from aion.cockpit.assist_view import _state  # noqa: E402  # pyright: ignore[reportPrivateUsage]
from aion.cockpit.deck import assemble_device_dossier, assemble_fleet, assemble_timeline  # noqa: E402
from aion.cockpit.holds import HOLDS_REL, assemble_holds, catalog_holds  # noqa: E402
from aion.cockpit.index import rebuild_index  # noqa: E402

NIGHT = date.fromisoformat(DAY)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    _tree(tmp_path)
    return tmp_path


# ------------------------------------------- a night whose last steps did not finish


def _stopped(root: Path, *, failed: bool = False) -> None:
    """The two rounds ran; the report, the register and with it the index did not come."""
    shutil.rmtree(root / "reports" / DAY)
    if failed:
        for profile in ("basic", "standard"):
            path = root / "data" / DAY / f"summary_{profile}.json"
            run = json.loads(path.read_text(encoding="utf-8"))
            run["devices"][1].update(status="fail", message="Authentication failed")
            path.write_text(json.dumps(run), encoding="utf-8")


def _figures(root: Path) -> dict[str, Any]:
    fleet = assemble_fleet(root, NIGHT)
    cells = {d["device_id"]: d["cells"][-1]["status"] for d in assemble_timeline(root, NIGHT, 2)["matrix"]["devices"]}
    dossier = assemble_device_dossier(root, NIGHT, "dev-01")
    assert dossier is not None
    return {
        "counts": fleet["day"]["counts"],
        "devices": {d["device_id"]: (d["status"], d["basic_status"], d["standard_status"]) for d in fleet["devices"]},
        "history": cells,
        "dossier": dossier["card"]["status"],
    }


@pytest.mark.parametrize("failed", [False, True])
def test_a_night_without_index_and_report_reads_as_it_was_collected(root: Path, failed: bool) -> None:
    rebuild_index(root, day=date.fromisoformat("2026-09-01"))  # there is an index, this night is not in it
    _stopped(root, failed=failed)
    seen = _figures(root)
    assert seen["devices"]["dev-01"] == ("healthy", "ok", "ok")
    assert seen["devices"]["dev-02"][0] == ("collect_failed" if failed else "healthy")
    assert (seen["counts"]["attempted"], seen["counts"]["not_run"], seen["dossier"]) == (2, 0, "healthy")
    # And exactly as it reads once the index is there.
    rebuild_index(root, day=NIGHT)
    assert _figures(root) == seen


def test_a_night_nobody_was_collected_on_stays_that(root: Path) -> None:
    _stopped(root)
    for profile in ("basic", "standard"):
        (root / "data" / DAY / f"summary_{profile}.json").unlink()
    assert set(_figures(root)["history"].values()) == {"not_run"}
    (root / "data" / DAY / "summary_basic.json").write_text("{ cut off", encoding="utf-8")
    assert set(_figures(root)["history"].values()) == {"not_run"}


def test_the_timeline_counts_new_risks_as_the_pages_list_them(root: Path) -> None:
    path = root / "reports" / DAY / "analysis.json"
    analysis = json.loads(path.read_text(encoding="utf-8"))
    ports = [{"device_id": "dev-02", "code": "alarm_port_down", "port": f"GE0/0/{n}"} for n in range(3)]
    analysis["risks"].append({"device_id": "dev-02", "code": "alarm_port_down", "severity": "P2", "trend": "new"})
    analysis["trend"].update(new=ports, counts={"new": 3, "continuing": 1, "resolved": 0})
    path.write_text(json.dumps(analysis), encoding="utf-8")

    def point() -> dict[str, Any]:
        return assemble_timeline(root, NIGHT, 1)["series"][0]

    assert (point()["trend_counts"]["new"], point()["new_risks"]) == (3, 1)  # one problem on three ports
    analysis["trend"]["available"] = False
    path.write_text(json.dumps(analysis), encoding="utf-8")
    assert point()["new_risks"] is None  # nothing to compare with is not none


def test_only_a_device_without_any_record_is_new(root: Path) -> None:
    inventory = root / "docs" / "device-inventory.json"
    rows = json.loads(inventory.read_text(encoding="utf-8"))
    rows.append({**rows[1], "id": "dev-03", "hostname": "NEW-SW"})
    inventory.write_text(json.dumps(rows), encoding="utf-8")
    old = root / "data" / "2026-01-05"
    (old / "dev-02").mkdir(parents=True)
    shutil.rmtree(root / "data" / DAY / "dev-02")

    def seen() -> dict[str, bool]:
        devices = assemble_timeline(root, NIGHT, 1)["matrix"]["devices"]
        return {device["device_id"]: device["seen_before"] for device in devices}

    wanted = {"dev-01": True, "dev-02": True, "dev-03": False}  # dev-02: last collected long before these nights
    assert seen() == wanted  # from the folders
    summary = json.loads((root / "data" / DAY / "summary_basic.json").read_text(encoding="utf-8"))
    (old / "summary_basic.json").write_text(json.dumps(summary), encoding="utf-8")
    rebuild_index(root, day=date.fromisoformat("2026-01-05"))
    shutil.rmtree(old)
    assert seen() == wanted  # from the index, after the folder was cleaned up


# ------------------------------------------- the hold list


@pytest.mark.parametrize(
    ("text", "unread"),
    [
        ("holds: [\n  {", True),
        ("- just\n- a list\n", True),
        ("other: 1\n", True),
        ("holds: words\n", True),
        ("holds:\n  - {since: 2026-02-30}\n", True),
        ("", False),
        ("holds: []\n", False),
        ("holds:\n  - {device_id: dev-01}\n", False),  # one bad entry: the file itself was read
    ],
)
def test_a_hold_file_that_cannot_be_read_is_not_an_empty_one(root: Path, text: str, unread: bool) -> None:
    path = root / HOLDS_REL
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    for answer in (assemble_holds(root, NIGHT), catalog_holds(root, NIGHT)):
        assert answer.get("unread", False) is unread, text
        assert not unread or (answer["items"] == [] and answer["errors"])


# ------------------------------------------- small ones


def test_a_queued_item_says_that_it_was_tried() -> None:
    def state(row: dict[str, Any]) -> tuple[str, str | None]:
        return _state({"items": [{"id": "a", **row}]}, "a")

    assert state({"state": QUEUED, "last_error": None}) == ("queued", None)
    assert state({"state": QUEUED, "last_error": "command not allowed"}) == ("queued", "command not allowed")
    assert state({"state": "done", "last_error": "old"}) == ("done", None)


@pytest.mark.parametrize(
    "address",
    ["/next", "/next/", "/deck", "/next/history?date=2026-12-23&days=90", "/next?date=2026-12-23",
     "/next/risks/dev-01/env_fan_fault", "/next/backups?diff=dev-01@2026-12-23", "/deck/device/%E4%B8%AD"],
)  # fmt: skip
def test_back_to_the_page_asked_for(address: str) -> None:
    assert page_of(address) == address


@pytest.mark.parametrize(
    "address",
    ["", "/", "https://example.com/next", "//example.com/next", "/\\example.com", "\\\\example.com", "/next\\@example.com",
     "javascript:alert(1)", "/nextexample.com", "/oldexample.com", "/older", "/next.example.com", "/next@example.com", " /next", "/next\n", "/next\r\nSet-Cookie: a=b",
     "/\t/example.com", "/next/../export/registration.xlsx", "/next/%2e%2E/export/registration.xlsx", "/next/%2E./export/x",
     "/export/registration.xlsx", "/api/auth/me", "/_gate/logout", "/next/\"><script>", "/next/中", "/next/#x", "/next/" + "a" * 600,
     "/wall", "/old", "/old/deck/risks?tab=change"],
)  # fmt: skip
def test_nowhere_else(address: str) -> None:
    assert page_of(address) == ""
