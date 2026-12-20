"""Hold list for known risks (LAN-223): display only.

The owner keeps ``config/holds/risk-holds.yaml`` on the machine (gitignored; sample in
``config/risk-holds.example.yaml``). An older ``config/risk-holds.yaml`` is still read
when the new file is absent. A hold folds one device + problem on the overview until
its review date. It never changes a risk level, the health rate, a score or the report.

LAN-230 lets an administrator change the list from the cockpit. The write checks the
file, copies it aside under ``config/holds/``, then replaces the new path from a
temporary file in that same directory. The old path is never deleted. A file that does
not parse, or that a person still needs to edit, is left as it is.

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
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from aion.cockpit.read_model import load_analysis
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.paths import is_demo_root

# The cockpit writes here. On aiom, aionweb may modify this directory and nothing above it.
HOLDS_DIR = Path("config") / "holds"
HOLDS_REL = HOLDS_DIR / "risk-holds.yaml"
# Read-only fallback. The first web save writes HOLDS_REL and leaves this file in place.
LEGACY_HOLDS_REL = Path("config") / "risk-holds.yaml"
_BACKUP_KEEP = 20
# Extra attempts after os.replace fails because the destination is in use (Windows).
_REPLACE_RETRIES = 3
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


def latest_review_day(day: date) -> date:
    """The last review date the cockpit accepts: one calendar year after ``day``.

    February 29 lands on February 28 in the following year.
    """
    try:
        return day.replace(year=day.year + 1)
    except ValueError:
        return day.replace(year=day.year + 1, day=28)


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


def _search_roots(root: Path, program_root: Path | None) -> list[Path]:
    """Data root first. A demo root never sees the real program list."""
    roots = [Path(root)]
    if program_root is None or is_demo_root(root):
        return roots
    other = Path(program_root)
    try:
        same = other.resolve() == Path(root).resolve()
    except OSError:
        same = other == Path(root)
    if not same:
        roots.append(other)
    return roots


def _present(path: Path) -> bool:
    """A symlink counts, so a rewrite cannot replace it with a real file."""
    return path.is_symlink() or path.is_file()


def _store_root(root: Path, program_root: Path | None) -> Path:
    """The root that already has the list, or where a new file is created.

    Nothing on disk yet, and a program root was given: create it there, as before.
    A demo root is not given the program root, so it creates its own file.
    """
    roots = _search_roots(root, program_root)
    for base in roots:
        if _present(base / HOLDS_REL) or _present(base / LEGACY_HOLDS_REL):
            return base
    return roots[-1]


def _readable(base: Path) -> Path | None:
    """New path first. The old file is only a read-only fallback."""
    current = base / HOLDS_REL
    if _present(current):
        return current
    legacy = base / LEGACY_HOLDS_REL
    if _present(legacy):
        return legacy
    return None


def load_holds(
    root: Path, program_root: Path | None = None, known_devices: set[str] | None = None
) -> tuple[list[Hold], list[str]]:
    path = _readable(_store_root(root, program_root))
    if path is None:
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


class _Dumper(yaml.SafeDumper):
    """Indent a list the way ``config/risk-holds.example.yaml`` does."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


@dataclass(frozen=True)
class _Store:
    path: Path
    holds: list[Hold]
    errors: list[str]
    damaged: bool
    source: Path | None = None


@dataclass(frozen=True)
class HoldChange:
    """``kind`` is empty when nothing was written and nothing should be audited."""

    status: int
    body: dict[str, Any]
    kind: str = ""
    before: dict[str, str] | None = None
    after: dict[str, str] | None = None
    target: str = ""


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


def _has_comment(text: str) -> bool:
    """True when a ``#`` is a YAML comment.

    A ``#`` counts only at the start of a line or after a space or tab, and only
    outside a quoted string. A quote opens a string only when it begins a key or
    a value, so the apostrophe in ``it's ok # 备注`` does not hide that comment,
    and the ``#`` in ``机柜#3`` is part of the text.
    """
    quote = ""
    token = True
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if quote:
            if quote == "'" and char == "'" and index + 1 < length and text[index + 1] == "'":
                index += 2
                continue
            if quote == '"' and char == "\\" and index + 1 < length:
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "\r\n":
            token = True
            index += 1
            continue
        if char in " \t":
            index += 1
            continue
        if char == "#" and (index == 0 or text[index - 1] in " \t\r\n"):
            return True
        if token and char in "'\"":
            quote = char
            token = False
        else:
            token = False
            nxt = index + 1
            follows = nxt >= length or text[nxt] in " \t\r\n"
            if char == ":" and follows:
                token = True
            elif (
                char == "-"
                and follows
                and (index == 0 or text[index - 1] in " \t\r\n")
            ):
                token = True
        index += 1
    return False


def _needs_a_person(text: str, raw: Any, *, comments: bool) -> str | None:
    """A hand edit the web must not rewrite. A web save drops comments and extra keys.

    Comments in the old ``config/risk-holds.yaml`` do not count: the first save
    writes a new file and leaves that one alone. Comments in the new file do.
    """
    if comments and _has_comment(text):
        return "文件里有注释。网页保存会去掉注释，所以没有覆盖，请先手工处理"
    if not isinstance(raw, dict):
        return None
    extra = [str(key) for key in raw if key != "holds"]
    if extra:
        return f"有 holds 以外的字段 {extra[0][:40]}。网页保存不会保留，请先手工处理"
    rows = raw.get("holds")
    if isinstance(rows, list):
        for number, row in enumerate(rows, start=1):
            note = row.get("note") if isinstance(row, dict) else None
            if isinstance(note, str) and len(note.strip()) > _TEXT_CHARS:
                return f"第 {number} 条备注超过 200 字，请先手工处理"
    return None


def _read_store(root: Path, program_root: Path | None) -> _Store:
    """Structurally valid rows. ``damaged`` means a rewrite would drop something.

    ``path`` is always the new file. ``source`` is what was read, which may be the
    old path. The old file is not deleted, and it is not written back to.
    """
    base = _store_root(root, program_root)
    path = base / HOLDS_REL
    source = _readable(base)
    if source is None:
        return _Store(path, [], [], False, None)
    if (
        path.is_symlink()
        or source.is_symlink()
        or not _inside(path, root, program_root)
        or not _inside(source, root, program_root)
    ):
        return _Store(path, [], ["文件无法读取"], True, source)
    try:
        text = source.read_text(encoding="utf-8-sig")
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return _Store(path, [], [_syntax_error(exc)], True, source)
    except ValueError:
        return _Store(path, [], ["文件无法解析，请检查编码和日期"], True, source)
    except OSError:
        return _Store(path, [], ["文件无法读取"], True, source)
    holds, errors = parse_holds(raw, None)
    # The old file is only read. Its comments are dropped when the new file is written.
    manual = _needs_a_person(text, raw, comments=source == path)
    if manual:
        errors = [manual, *errors]
    return _Store(path, holds, errors, bool(errors), source)


def _legacy_retired(path: Path) -> bool:
    """The new file is in use, and the old file is still on disk."""
    if not _present(path):
        return False
    try:
        base = path.parents[len(HOLDS_REL.parts) - 1]
    except IndexError:
        return False
    return _present(base / LEGACY_HOLDS_REL)


def inventory_device_ids(root: Path, program_root: Path | None = None) -> set[str] | None:
    """Device ids, or None when the inventory cannot be read.

    None is not an empty inventory. An empty set means the file was read and listed
    no devices. Callers must not mark every hold "不在设备清单内" for None.
    """
    path = inventory_file(root)
    if not path.is_file() and program_root is not None and not is_demo_root(root):
        alt = inventory_file(Path(program_root))
        if alt.is_file():
            path = alt
    try:
        rows = load_inventory(path)
    except InventoryError:
        return None
    return {str(row.get("id")) for row in rows if isinstance(row.get("id"), str)}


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
    # known_devices is None when the inventory could not be read. Do not warn every row.
    if not store.damaged and known_devices is not None and store.source is not None:
        try:
            raw = yaml.safe_load(store.source.read_text(encoding="utf-8-sig"))
        except (yaml.YAMLError, ValueError, OSError):
            raw = None
        if raw is not None:
            _kept, warned = parse_holds(raw, known_devices)
            errors = warned
    return {
        "items": items,
        "errors": errors,
        "damaged": store.damaged,
        "legacy_retired": _legacy_retired(store.path),
    }


def _clean_note(value: str) -> tuple[str | None, str]:
    text = value.replace("\r", " ").replace("\n", " ").strip()
    if "\t" in text or any(ord(ch) < 32 for ch in text):
        return None, "备注不能包含制表符或其他控制字符"
    if len(text) > _TEXT_CHARS:
        return None, "备注最多 200 字"
    return text, ""


def _dump(holds: list[Hold]) -> str:
    """No comments. Dates are YAML dates, and the list is indented like the sample."""
    rows = [
        {
            "device_id": hold.device_id,
            "code": hold.code,
            "reason": hold.reason,
            "note": hold.note,
            "since": hold.since,
            "until": hold.until,
            "by": hold.by,
        }
        for hold in holds
    ]
    body = yaml.dump(
        {"holds": rows},
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    )
    return body if body.endswith("\n") else body + "\n"


def _backup(path: Path) -> None:
    """Copy ``path`` beside itself, then keep the newest ``_BACKUP_KEEP`` copies."""
    folder = path.parent
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    dest = folder / f"{path.name}.bak-{stamp}"
    number = 0
    while dest.exists():
        number += 1
        dest = folder / f"{path.name}.bak-{stamp}-{number}"
    shutil.copy2(path, dest)
    found = sorted(folder.glob(f"{path.name}.bak-*"), key=lambda item: (item.stat().st_mtime, item.name))
    for old in found[:-_BACKUP_KEEP]:
        try:
            old.unlink()
        except OSError:
            pass


def _replace_file(tmp: Path, path: Path) -> None:
    """Replace ``path``. A file that is in use is retried, then the error is raised."""
    for attempt in range(_REPLACE_RETRIES + 1):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == _REPLACE_RETRIES:
                raise
            time.sleep(0.05)


def _replace(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".risk-holds.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        _replace_file(tmp, path)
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
            cleaned, note_problem = _clean_note(note)
            if note_problem:
                return _fail(400, "bad_value", note_problem)
            if until is None or until <= today or until > latest_review_day(today):
                return _fail(400, "bad_value", "复核日期须晚于今天，且不超过一年")
            if until <= current.since:
                return _fail(400, "bad_value", "复核日期须晚于登记日期")
            updated = Hold(
                current.device_id, current.code, current.reason, cleaned or "", current.since, until, current.by
            )
            new_holds = [updated if h is current else h for h in store.holds]
            changed = HoldChange(200, {"ok": True, "item": _public(updated)}, "hold_updated", _public(current), _public(updated), target)
        elif action == "suspend":
            cleaned, note_problem = _clean_note(note)
            if reason not in UI_REASONS:
                return _fail(400, "bad_value", "原因只能是 " + " / ".join(UI_REASONS))
            if note_problem:
                return _fail(400, "bad_value", note_problem)
            if not by.strip():
                return _fail(400, "bad_value", "请填写原因和复核日期")
            # The registration day is today, whatever the page sent.
            since = today
            if until is None or until <= today or until > latest_review_day(today):
                return _fail(400, "bad_value", "复核日期须晚于今天，且不超过一年")
            if known_devices is None:
                return _fail(503, "unavailable", "设备清单暂时读不到")
            if device_id not in known_devices:
                return _fail(400, "unknown_device", "这台设备不在设备清单里")
            created = Hold(device_id, code, reason, cleaned or "", since, until, by.strip()[:_TEXT_CHARS])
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
