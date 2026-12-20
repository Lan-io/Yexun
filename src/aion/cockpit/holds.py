"""Hold list for known risks (LAN-223): display only.

The owner keeps ``config/risk-holds.yaml`` on the machine (gitignored; sample in
``config/risk-holds.example.yaml``). A hold folds one device + problem on the overview
until its review date. It never changes a risk level, the health rate, a score or the
report.

LAN-230 lets an administrator change that same file from the cockpit. The write checks
the file, copies it aside, then replaces it from a temporary file. A file that does not
parse is left as it is. Hand edits of a valid file still load.

A hold ends for good once the problem is absent from a later daily report in which the
device was collected. A missing report, or a day the device was not collected, proves
nothing and leaves the hold as it is.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from aion.cockpit.read_model import load_analysis
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.paths import is_demo_root

HOLDS_REL = Path("config") / "risk-holds.yaml"
# Chosen in the cockpit. The older four still load, so a hand-edited file keeps working.
UI_REASONS = ("等备件", "已报修", "接受风险", "其他")
LEGACY_REASONS = ("待备件", "待割接", "计划内", "其它")
REASONS = UI_REASONS + LEGACY_REASONS
_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DEVICE_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_WRITE_LOCK = threading.Lock()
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


# ---------------------------------------------------------------- writes (LAN-230)


_HEADER = (
    "# 风险挂起清单（LAN-223 / LAN-230）。驾驶舱管理员可改；手改本文件同样有效。\n"
    "# 只影响总览怎么显示。reason：等备件 / 已报修 / 接受风险 / 其他"
    "（手写仍可使用 待备件 / 待割接 / 计划内 / 其它）。\n"
    "# 规则见 docs/reporting.md「风险挂起清单」。\n"
)


@dataclass(frozen=True)
class _Store:
    path: Path
    holds: list[Hold]
    errors: list[str]
    damaged: bool


@dataclass(frozen=True)
class HoldChange:
    """``kind`` is empty when nothing was written and nothing should be audited."""

    status: int
    body: dict[str, Any]
    kind: str = ""
    before: dict[str, str] | None = None
    after: dict[str, str] | None = None
    target: str = ""


def _holds_path(root: Path, program_root: Path | None) -> Path:
    """The file ``load_holds`` would read, or where a new one is created."""
    primary = Path(root) / HOLDS_REL
    if primary.is_file() or program_root is None or is_demo_root(root):
        return primary
    fallback = Path(program_root) / HOLDS_REL
    return fallback if fallback.is_file() else fallback


def _inside(path: Path, root: Path, program_root: Path | None) -> bool:
    resolved = path.resolve()
    for base in (root, program_root):
        if base is None:
            continue
        try:
            resolved.relative_to(Path(base).resolve())
            return True
        except ValueError:
            continue
    return False


def _syntax_error(exc: yaml.YAMLError) -> str:
    mark = getattr(exc, "problem_mark", None)
    where = f"（第 {mark.line + 1} 行附近）" if mark is not None else ""
    return f"文件格式错误{where}"


def _read_store(root: Path, program_root: Path | None) -> _Store:
    """Structurally valid rows. ``damaged`` means a rewrite would drop something."""
    path = _holds_path(root, program_root)
    if not path.is_file():
        return _Store(path, [], [], False)
    if path.is_symlink() or not _inside(path, root, program_root):
        return _Store(path, [], ["文件无法读取"], True)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as exc:
        return _Store(path, [], [_syntax_error(exc)], True)
    except ValueError:
        return _Store(path, [], ["文件无法解析，请检查编码和日期"], True)
    except OSError:
        return _Store(path, [], ["文件无法读取"], True)
    holds, errors = parse_holds(raw, None)
    return _Store(path, holds, errors, bool(errors))


def _hostnames(root: Path, program_root: Path | None) -> dict[str, str]:
    path = inventory_file(root)
    if not path.is_file() and program_root is not None and not is_demo_root(root):
        alt = inventory_file(Path(program_root))
        if alt.is_file():
            path = alt
    try:
        rows = load_inventory(path)
    except (InventoryError, OSError):
        return {}
    return {str(row.get("id")): str(row.get("hostname") or "") for row in rows if row.get("id")}


def _public(hold: Hold) -> dict[str, str]:
    return {
        "device_id": hold.device_id,
        "code": hold.code,
        "reason": hold.reason,
        "note": hold.note,
        "since": hold.since.isoformat(),
        "until": hold.until.isoformat(),
        "by": hold.by,
    }


def catalog_holds(
    root: Path, day: date, *, program_root: Path | None = None, known_devices: set[str] | None = None
) -> dict[str, Any]:
    """Every structurally valid row, for the administrator's list. Not filtered by ``since``."""
    store = _read_store(root, program_root)
    names = _hostnames(root, program_root)
    reports = _Reports(root)
    items = []
    for hold in store.holds:
        items.append(
            {
                **_public(hold),
                "hostname": names.get(hold.device_id, ""),
                "state": _state(hold, day, reports),
            }
        )
    errors = store.errors
    if not store.damaged and known_devices is not None and store.path.is_file():
        try:
            raw = yaml.safe_load(store.path.read_text(encoding="utf-8-sig"))
        except (yaml.YAMLError, ValueError, OSError):
            raw = None
        if raw is not None:
            _kept, warned = parse_holds(raw, known_devices)
            errors = warned
    return {"items": items, "errors": errors, "damaged": store.damaged}


def _note(value: str) -> str | None:
    text = value.replace("\r", " ").replace("\n", " ").strip()
    if len(text) > _TEXT_CHARS or any(ord(ch) < 32 for ch in text):
        return None
    return text


def _dump(holds: list[Hold]) -> str:
    rows = [_public(hold) for hold in holds]
    body = yaml.safe_dump({"holds": rows}, allow_unicode=True, sort_keys=False, width=1000)
    return _HEADER + body


def _backup(path: Path) -> None:
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    number = 0
    while dest.exists():
        number += 1
        dest = path.with_name(f"{path.name}.bak-{stamp}-{number}")
    shutil.copy2(path, dest)


def _replace(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".risk-holds.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _fail(status: int, code: str, message: str, **extra: Any) -> HoldChange:
    body: dict[str, Any] = {"error": code, "message": message}
    body.update(extra)
    return HoldChange(status, body)


def apply_hold(
    root: Path,
    *,
    action: str,
    device_id: str,
    code: str,
    program_root: Path | None = None,
    known_devices: set[str] | None = None,
    reason: str = "",
    note: str = "",
    since: date | None = None,
    until: date | None = None,
    by: str = "",
    today: date | None = None,
) -> HoldChange:
    """Create, re-register, edit or remove one hold. A damaged file is never replaced."""
    today = today or date.today()
    device_id, code = device_id.strip(), code.strip()
    target = f"{device_id} {code}"[:80]
    if not _DEVICE_RE.fullmatch(device_id) or not _CODE_RE.fullmatch(code):
        return _fail(400, "bad_value", "设备或问题代码不正确")
    with _WRITE_LOCK:
        store = _read_store(root, program_root)
        if not _inside(store.path, root, program_root):
            return _fail(503, "unavailable", "没能写入挂起清单")
        if store.damaged:
            return _fail(409, "damaged", "挂起清单文件有问题，未保存，原文件还在", errors=store.errors)
        current = next((h for h in store.holds if h.device_id == device_id and h.code == code), None)
        if action == "restore":
            if current is None:
                return _fail(404, "unknown_hold", "这条挂起已经不在清单里")
            new_holds = [h for h in store.holds if h is not current]
            changed = HoldChange(200, {"ok": True}, "hold_restored", _public(current), None, target)
        elif action == "update":
            if current is None:
                return _fail(404, "unknown_hold", "这条挂起已经不在清单里")
            cleaned = _note(note)
            if cleaned is None or until is None or until <= current.since:
                return _fail(400, "bad_value", "复核日期须晚于登记日期，备注最多 200 字")
            updated = Hold(
                current.device_id, current.code, current.reason, cleaned, current.since, until, current.by
            )
            new_holds = [updated if h is current else h for h in store.holds]
            changed = HoldChange(200, {"ok": True, "item": _public(updated)}, "hold_updated", _public(current), _public(updated), target)
        elif action == "suspend":
            cleaned = _note(note)
            if reason not in UI_REASONS:
                return _fail(400, "bad_value", "原因只能是 " + " / ".join(UI_REASONS))
            if cleaned is None or since is None or until is None or not by.strip():
                return _fail(400, "bad_value", "请填写原因和复核日期")
            if since > today or until <= since:
                return _fail(400, "bad_value", "复核日期须晚于登记日期")
            if known_devices is not None and device_id not in known_devices:
                return _fail(400, "unknown_device", "这台设备不在设备清单里")
            created = Hold(device_id, code, reason, cleaned, since, until, by.strip()[:_TEXT_CHARS])
            if current is None:
                new_holds = [*store.holds, created]
                changed = HoldChange(200, {"ok": True, "item": _public(created)}, "hold_created", None, _public(created), target)
            else:
                new_holds = [created if h is current else h for h in store.holds]
                changed = HoldChange(
                    200, {"ok": True, "item": _public(created)}, "hold_updated", _public(current), _public(created), target
                )
        else:
            return _fail(400, "bad_value", "不认识的操作")
        try:
            if store.path.is_file():
                _backup(store.path)
            _replace(store.path, _dump(new_holds))
        except OSError:
            return _fail(503, "unavailable", "没能写入挂起清单")
        return changed
