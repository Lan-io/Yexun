"""Hold list for known risks (LAN-223): display only.

The owner keeps ``config/risk-holds.yaml`` on the machine (gitignored; sample in
``config/risk-holds.example.yaml``). A hold folds one device + problem on the overview
until its review date. It never changes a risk level, the health rate, a score or the
report, and this module never writes anything.

A hold ends for good once the problem is absent from a later daily report in which the
device was collected. A missing report, or a day the device was not collected, proves
nothing and leaves the hold as it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from aion.cockpit.read_model import load_analysis
from aion.paths import is_demo_root

HOLDS_REL = Path("config") / "risk-holds.yaml"
REASONS = ("待备件", "待割接", "计划内", "其它")
HISTORY_DAYS = 30
# A hold older than this is checked over its last LOOKBACK_DAYS days only.
LOOKBACK_DAYS = 180
_FIELDS = frozenset({"device_id", "code", "reason", "note", "since", "until", "by"})
_TEXT_CHARS = 200

STATE_ACTIVE = "active"
STATE_EXPIRED = "expired"
STATE_ENDED = "ended"


@dataclass(frozen=True)
class Hold:
    device_id: str
    code: str
    reason: str
    note: str
    since: date
    until: date
    by: str


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError:
        return None


def parse_holds(raw: Any, known_devices: set[str] | None = None) -> tuple[list[Hold], list[str]]:
    """Valid holds plus one message per rejected entry. A bad entry never drops the others."""
    if raw is None:
        return [], []
    rows = raw.get("holds") if isinstance(raw, dict) else None
    if isinstance(raw, dict) and "holds" in raw and rows is None:
        return [], []
    if not isinstance(rows, list):
        return [], ["文件最外层应为 holds 列表"]
    holds: list[Hold] = []
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            errors.append(f"第 {number} 条：不是字段列表")
            continue
        text = {k: str(row.get(k) or "").strip()[:_TEXT_CHARS] for k in ("device_id", "code", "reason", "note", "by")}
        since, until = _date(row.get("since")), _date(row.get("until"))
        key = (text["device_id"], text["code"])
        problem = ""
        if unknown := sorted(str(k) for k in row if k not in _FIELDS):
            problem = f"有不认识的字段 {unknown[0][:40]}"
        elif missing := [k for k in ("device_id", "code", "by") if not text[k]]:
            problem = f"缺少 {missing[0]}"
        elif text["reason"] not in REASONS:
            problem = f"reason 只能是 {' / '.join(REASONS)}"
        elif since is None or until is None:
            problem = "since 和 until 须为 YYYY-MM-DD"
        elif until <= since:
            problem = "until 须晚于 since"
        elif known_devices is not None and text["device_id"] not in known_devices:
            problem = "device_id 不在设备清单内"
        elif key in seen:
            problem = "与前面的条目重复"
        if problem or since is None or until is None:
            errors.append(f"第 {number} 条：{problem}")
            continue
        seen.add(key)
        holds.append(Hold(since=since, until=until, **text))
    return holds, errors


def load_holds(
    root: Path, program_root: Path | None = None, known_devices: set[str] | None = None
) -> tuple[list[Hold], list[str]]:
    path = Path(root) / HOLDS_REL
    # A sanitized demo root never falls back to the program root's real list.
    if not path.is_file() and program_root is not None and not is_demo_root(root):
        path = Path(program_root) / HOLDS_REL
    if not path.is_file():
        return [], []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"（第 {mark.line + 1} 行附近）" if mark is not None else ""
        return [], [f"文件格式错误{where}"]
    except ValueError:  # bad UTF-8, or an impossible date such as 2026-02-30
        return [], ["文件无法解析，请检查编码和日期"]
    except OSError:
        return [], ["文件无法读取"]
    return parse_holds(raw, known_devices)


class _Reports:
    """Each day's report is read at most once per request."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._days: dict[date, tuple[set[str], set[tuple[str, str]]] | None] = {}

    def present(self, day: date, hold: Hold) -> bool | None:
        """Was the problem on that day's report? None: no report, or device not collected."""
        if day not in self._days:
            self._days[day] = self._read(day)
        found = self._days[day]
        if found is None:
            return None
        collected, risks = found
        if (hold.device_id, hold.code) in risks:
            return True
        return False if hold.device_id in collected else None

    def _read(self, day: date) -> tuple[set[str], set[tuple[str, str]]] | None:
        analysis = load_analysis(self._root, day)
        if analysis is None:
            return None

        def rows(key: str) -> list[dict[str, Any]]:
            value = analysis.get(key)
            return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []

        return (
            # "inspected" also lists devices whose collection failed.
            {str(r.get("device_id")) for r in rows("inspected") if r.get("standard_status") == "ok"},
            {(str(r.get("device_id")), str(r.get("code"))) for r in rows("risks")},
        )


def _state(hold: Hold, day: date, reports: _Reports) -> str:
    start = max(hold.since, day - timedelta(days=LOOKBACK_DAYS))
    for back in range((day - start).days + 1):
        if reports.present(day - timedelta(days=back), hold) is False:
            return STATE_ENDED
    return STATE_EXPIRED if day >= hold.until else STATE_ACTIVE


def assemble_holds(
    root: Path, day: date, *, program_root: Path | None = None, known_devices: set[str] | None = None
) -> dict[str, Any]:
    """Holds registered on or before ``day``, each with its state on that day."""
    holds, errors = load_holds(root, program_root, known_devices)
    reports = _Reports(root)
    items = []
    for hold in holds:
        if hold.since > day:
            continue
        items.append(
            {
                "device_id": hold.device_id,
                "code": hold.code,
                "reason": hold.reason,
                "note": hold.note,
                "since": hold.since.isoformat(),
                "until": hold.until.isoformat(),
                "by": hold.by,
                "state": _state(hold, day, reports),
                # Oldest first: true = on the report, false = not, null = unknown.
                "history": [
                    reports.present(day - timedelta(days=back), hold) for back in range(HISTORY_DAYS - 1, -1, -1)
                ],
            }
        )
    return {"items": items, "errors": errors}
