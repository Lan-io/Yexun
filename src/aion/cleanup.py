"""Retention cleanup for raw/data/backups/logs/reports. No model, no new deps.

Deletes only dated day directories (YYYY-MM-DD) or logs files whose names
contain a YYYY-MM-DD stamp. Never removes .gitkeep. Never removes the
date-ref day even when a retain value is 0.

GFS monthly snapshots are not implemented (day-count policy only).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from aion.cockpit.index import (
    DEFAULT_INDEX_LOCK_TIMEOUT_S,
    IndexLockError,
    _prune_index_days_unlocked,
    index_write_lock,
    prune_index_days,
)
from aion.config import ConfigError, load_settings, resolve_data_root
from aion.paths import (
    cockpit_index_file,
    is_within_root,
    safe_is_dir,
    safe_is_file,
    safe_is_symlink,
)

# Default keep window in days (inclusive of date-ref via age >= retain).
DEFAULT_RETENTION_DAYS: dict[str, int] = {
    "raw": 30,
    "data": 90,
    "backups": 180,
    "logs": 90,
    "reports": 365,
}

_SETTINGS_KEY: dict[str, str] = {
    "raw": "raw_days",
    "data": "data_days",
    "backups": "backups_days",
    "logs": "logs_days",
    "reports": "reports_days",
}

_DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_IN_NAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_ASSIST_QUEUE_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})_")
_FINAL_ASSIST_STATES = frozenset({"done", "failed", "expired"})
_ORPHAN_TMP_SUFFIXES = (".tmp", ".tmp-wal", ".tmp-shm", ".tmp-journal")
ORPHAN_TMP_AGE_S = 24 * 3600

# Day-directory trees (conventions.md).
_DIR_TARGETS = ("raw", "data", "backups", "reports")
# Dated filenames (and YYYY-MM-DD dirs if present).
_FILE_TARGETS = ("logs",)


class CleanupError(Exception):
    """Parameter or config error (CLI exit 2)."""


@dataclass(frozen=True)
class CleanupItem:
    path: Path
    target: str
    item_date: date
    age_days: int
    retain_days: int


def parse_iso_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CleanupError(f"Invalid date {value!r}, expected YYYY-MM-DD") from exc


def is_protected_day(item_date: date, date_ref: date) -> bool:
    """date-ref day and future labels are never deleted."""
    return item_date >= date_ref


def is_expired(item_date: date, date_ref: date, retain_days: int) -> bool:
    if is_protected_day(item_date, date_ref):
        return False
    days = int(retain_days)
    if days < 0:
        days = 0
    return (date_ref - item_date).days >= days


def resolve_retention(settings: dict[str, Any] | None) -> dict[str, int]:
    """Merge settings['retention'] onto code defaults. Invalid values raise."""
    out = dict(DEFAULT_RETENTION_DAYS)
    if not settings:
        return out
    section = settings.get("retention")
    if section is None:
        return out
    if not isinstance(section, dict):
        raise CleanupError("settings retention must be a mapping")
    for target, key in _SETTINGS_KEY.items():
        if key in section:
            raw = section[key]
        elif target in section:
            raw = section[target]
        else:
            continue
        out[target] = _as_retain_days(raw, key)
    return out


def _as_retain_days(raw: Any, key: str) -> int:
    if isinstance(raw, bool) or raw is None:
        raise CleanupError(f"retention.{key} must be a non-negative integer, got {raw!r}")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, float) and raw.is_integer():
        value = int(raw)
    elif isinstance(raw, str) and re.fullmatch(r"\d+", raw.strip()):
        value = int(raw.strip())
    else:
        raise CleanupError(f"retention.{key} must be a non-negative integer, got {raw!r}")
    if value < 0:
        raise CleanupError(f"retention.{key} must be >= 0, got {value}")
    return value


def _parse_dir_date(name: str) -> date | None:
    if not _DATE_DIR_RE.match(name):
        return None
    try:
        return parse_iso_date(name)
    except CleanupError:
        return None


def _parse_name_date(name: str) -> date | None:
    match = _DATE_IN_NAME_RE.search(name)
    if not match:
        return None
    try:
        return parse_iso_date(match.group(1))
    except CleanupError:
        return None


def _is_safe_cleanup_path(path: Path, root: Path) -> bool:
    """Return ``True`` only if ``path`` has no symlink components under ``root`` and resolves inside ``root``."""
    if safe_is_symlink(path) or not is_within_root(path, root):
        return False
    try:
        rel = path.relative_to(root)
    except ValueError:
        try:
            rel = path.resolve().relative_to(root.resolve())
        except (OSError, RuntimeError, ValueError):
            return False
    if not rel.parts or ".." in rel.parts:
        return False
    cur = root
    for part in rel.parts:
        cur = cur / part
        if safe_is_symlink(cur):
            return False
    return True


def iter_candidates(root: Path, target: str) -> Iterable[tuple[Path, date]]:
    base = root / target
    if safe_is_symlink(base) or not safe_is_dir(base) or not is_within_root(base, root):
        return
    try:
        children = sorted(base.iterdir(), key=lambda p: p.name)
    except OSError:
        return
    if target in _DIR_TARGETS:
        for child in children:
            if child.name == ".gitkeep" or safe_is_symlink(child):
                continue
            if not safe_is_dir(child) or not is_within_root(child, base):
                continue
            item_date = _parse_dir_date(child.name)
            if item_date is None:
                continue
            yield child, item_date
        return
    # logs: dated files, plus YYYY-MM-DD directories if any
    for child in children:
        if child.name == ".gitkeep" or safe_is_symlink(child):
            continue
        if not is_within_root(child, base):
            continue
        if safe_is_dir(child):
            item_date = _parse_dir_date(child.name)
            if item_date is not None:
                yield child, item_date
            continue
        if not safe_is_file(child):
            continue
        item_date = _parse_name_date(child.name)
        if item_date is None:
            continue
        yield child, item_date


def collect_expired(
    root: Path,
    *,
    date_ref: date,
    retention: dict[str, int],
) -> list[CleanupItem]:
    found: list[CleanupItem] = []
    for target, retain_days in retention.items():
        for path, item_date in iter_candidates(root, target):
            if not is_expired(item_date, date_ref, retain_days):
                continue
            found.append(
                CleanupItem(
                    path=path,
                    target=target,
                    item_date=item_date,
                    age_days=(date_ref - item_date).days,
                    retain_days=retain_days,
                )
            )
    return found


def _rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def apply_cleanup(
    items: list[CleanupItem],
    *,
    root: Path,
    dry_run: bool,
) -> list[Path]:
    removed, _failed = _apply_cleanup(items, root=root, dry_run=dry_run)
    return removed


def _apply_cleanup(
    items: list[CleanupItem],
    *,
    root: Path,
    dry_run: bool,
) -> tuple[list[Path], list[Path]]:
    """Delete each item on its own (LAN-172).

    One path that cannot be removed (a file held open, a permission error) used
    to raise out of the loop and leave every later expired directory in place.
    Now it is reported and the rest of the run continues; the caller exits 1.
    """
    removed: list[Path] = []
    failed: list[Path] = []
    for item in items:
        label = _rel(root, item.path)
        if not _is_safe_cleanup_path(item.path, root):
            print(
                f"[skip] {label} unsafe path (symlink or outside root)",
                file=sys.stderr,
            )
            continue
        if dry_run:
            print(
                f"[dry-run] {label} age={item.age_days}d retain={item.retain_days}d"
            )
            continue
        try:
            if not _is_safe_cleanup_path(item.path, root):
                print(
                    f"[skip] {label} unsafe path (symlink or outside root)",
                    file=sys.stderr,
                )
                continue
            if item.path.is_dir():
                shutil.rmtree(item.path)
            else:
                item.path.unlink()
        except OSError as exc:
            print(f"[error] {label} not deleted: {exc}", file=sys.stderr)
            failed.append(item.path)
            continue
        print(f"[delete] {label} age={item.age_days}d retain={item.retain_days}d")
        removed.append(item.path)
    return removed, failed


_safe_is_symlink = safe_is_symlink


def _load_queue_state(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    state = data.get("state")
    return str(state) if state is not None else None


def collect_expired_assist(
    root: Path,
    *,
    date_ref: date,
    retention: dict[str, int],
) -> list[CleanupItem]:
    """Collect expired dated directories/records/final queue files under ``assist/``.

    Never touches ``run.lock``, ``run-state.json``, ``status.json``,
    ``qa/model.lock``, ``qa/passcode.json``, ``.gitkeep``, symlinks, or
    days ``>= date_ref``.
    """
    assist_root = root / "assist"
    if not assist_root.is_dir() or _safe_is_symlink(assist_root):
        return []
    data_retain = retention.get("data", DEFAULT_RETENTION_DAYS["data"])
    logs_retain = retention.get("logs", DEFAULT_RETENTION_DAYS["logs"])
    found: list[CleanupItem] = []

    try:
        entries = sorted(assist_root.iterdir(), key=lambda p: p.name)
    except OSError:
        entries = []
    for child in entries:
        if child.name == ".gitkeep" or _safe_is_symlink(child):
            continue
        if not child.is_dir():
            continue
        item_date = _parse_dir_date(child.name)
        if item_date is None or not is_expired(item_date, date_ref, data_retain):
            continue
        found.append(
            CleanupItem(
                path=child,
                target="assist",
                item_date=item_date,
                age_days=(date_ref - item_date).days,
                retain_days=data_retain,
            )
        )

    records_dir = assist_root / "qa" / "records"
    if records_dir.is_dir() and not _safe_is_symlink(records_dir):
        try:
            record_entries = sorted(records_dir.iterdir(), key=lambda p: p.name)
        except OSError:
            record_entries = []
        for child in record_entries:
            if child.name == ".gitkeep" or _safe_is_symlink(child) or not child.is_file():
                continue
            if not child.name.endswith(".jsonl"):
                continue
            item_date = _parse_dir_date(child.stem)
            if item_date is None or not is_expired(item_date, date_ref, logs_retain):
                continue
            found.append(
                CleanupItem(
                    path=child,
                    target="assist",
                    item_date=item_date,
                    age_days=(date_ref - item_date).days,
                    retain_days=logs_retain,
                )
            )

    queue_dir = assist_root / "queue"
    if queue_dir.is_dir() and not _safe_is_symlink(queue_dir):
        try:
            queue_entries = sorted(queue_dir.iterdir(), key=lambda p: p.name)
        except OSError:
            queue_entries = []
        min_non_final_age = max(data_retain, 30)
        for child in queue_entries:
            if child.name == ".gitkeep" or _safe_is_symlink(child) or not child.is_file():
                continue
            if not child.name.endswith(".json"):
                continue
            match = _ASSIST_QUEUE_DATE_RE.match(child.name)
            if not match:
                continue
            try:
                item_date = parse_iso_date(match.group(1))
            except CleanupError:
                continue
            if not is_expired(item_date, date_ref, data_retain):
                continue
            age_days = (date_ref - item_date).days
            state = _load_queue_state(child)
            if state in _FINAL_ASSIST_STATES or age_days >= min_non_final_age:
                found.append(
                    CleanupItem(
                        path=child,
                        target="assist",
                        item_date=item_date,
                        age_days=age_days,
                        retain_days=data_retain,
                    )
                )
    return found


def _orphan_tmp_base(path: Path) -> Path | None:
    name = path.name
    for suffix in (".tmp-wal", ".tmp-shm", ".tmp-journal"):
        if name.endswith(suffix):
            return path.with_name(name[: -len(suffix)] + ".tmp")
    return None


def collect_orphan_temp_files(
    root: Path,
    *,
    now: float | None = None,
    max_age_s: float = ORPHAN_TMP_AGE_S,
) -> list[Path]:
    """Collect ``*.tmp`` (and ``*.tmp-wal/-shm/-journal``) files older than ``max_age_s``.

    Never scans ``temp/recovery/`` and never matches live DB, lock, or data files.
    """
    now_ts = time.time() if now is None else now
    candidate_dirs: list[Path] = [
        root / "data",
        root / "assist",
        root / "assist" / "queue",
        root / "assist" / "qa",
    ]
    reports_root = root / "reports"
    if reports_root.is_dir() and not _safe_is_symlink(reports_root):
        try:
            report_entries = sorted(reports_root.iterdir(), key=lambda p: p.name)
        except OSError:
            report_entries = []
        for entry in report_entries:
            if _safe_is_symlink(entry) or not entry.is_dir():
                continue
            if _parse_dir_date(entry.name) is None:
                continue
            assist_day = entry / "assist"
            if assist_day.is_dir() and not _safe_is_symlink(assist_day):
                candidate_dirs.append(assist_day)

    found: list[Path] = []
    for folder in candidate_dirs:
        if not folder.is_dir() or _safe_is_symlink(folder):
            continue
        try:
            children = sorted(folder.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for child in children:
            if _safe_is_symlink(child) or not child.is_file():
                continue
            if not child.name.endswith(_ORPHAN_TMP_SUFFIXES):
                continue
            try:
                st = child.stat()
            except OSError:
                continue
            if (now_ts - st.st_mtime) < max_age_s:
                continue
            base = _orphan_tmp_base(child)
            if base is not None and base.exists():
                try:
                    base_age = now_ts - base.stat().st_mtime
                except OSError:
                    continue
                if base_age < max_age_s:
                    continue
            found.append(child)
    return sorted(found)


def _cleanup_orphan_temp_files(
    paths: list[Path],
    *,
    root: Path,
    dry_run: bool,
) -> tuple[list[Path], list[Path]]:
    removed: list[Path] = []
    failed: list[Path] = []
    for path in paths:
        label = _rel(root, path)
        if dry_run:
            print(f"[dry-run] orphan-tmp {label}")
            continue
        try:
            path.unlink()
        except PermissionError as exc:
            print(f"[skip] orphan-tmp {label} in use: {exc}")
            continue
        except OSError as exc:
            if path.exists():
                print(f"[error] orphan-tmp {label} not deleted: {exc}", file=sys.stderr)
                failed.append(path)
            continue
        print(f"[delete] orphan-tmp {label}")
        removed.append(path)
    return removed, failed


def run_cleanup(
    *,
    root: Path,
    date_ref: date,
    retention: dict[str, int],
    dry_run: bool,
    now: float | None = None,
    lock_timeout_s: float = DEFAULT_INDEX_LOCK_TIMEOUT_S,
) -> dict[str, Any]:
    if dry_run:
        items = collect_expired(root, date_ref=date_ref, retention=retention)
        assist_items = collect_expired_assist(root, date_ref=date_ref, retention=retention)
        all_items = items + assist_items
        removed, failed = _apply_cleanup(all_items, root=root, dry_run=True)

        orphan_candidates = collect_orphan_temp_files(root, now=now)
        orphan_deleted, orphan_failed = _cleanup_orphan_temp_files(
            orphan_candidates, root=root, dry_run=True
        )
        failed.extend(orphan_failed)

        ignore_data_days = {
            item.item_date.isoformat() for item in items if item.target == "data"
        }
        ignore_report_days = {
            item.item_date.isoformat() for item in items if item.target == "reports"
        }
        pruned_index_days = prune_index_days(
            root,
            date_ref=date_ref,
            dry_run=True,
            ignore_data_days=ignore_data_days,
            ignore_report_days=ignore_report_days,
        )
        for day_key in pruned_index_days:
            print(f"[dry-run] index-prune {day_key}")
    else:
        index_path = cockpit_index_file(root)
        # Hold the unified index write lock across directory deletion, orphan
        # temp cleanup, and index pruning so concurrent rebuilds never see a
        # half-deleted day tree or overwrite pruned rows with a stale snapshot.
        with index_write_lock(index_path, timeout_s=lock_timeout_s):
            items = collect_expired(root, date_ref=date_ref, retention=retention)
            assist_items = collect_expired_assist(root, date_ref=date_ref, retention=retention)
            all_items = items + assist_items
            removed, failed = _apply_cleanup(all_items, root=root, dry_run=False)

            orphan_candidates = collect_orphan_temp_files(root, now=now)
            orphan_deleted, orphan_failed = _cleanup_orphan_temp_files(
                orphan_candidates, root=root, dry_run=False
            )
            failed.extend(orphan_failed)

            pruned_index_days = []
            try:
                pruned_index_days = _prune_index_days_unlocked(
                    root, date_ref=date_ref, index_path=index_path
                )
                if pruned_index_days:
                    print(f"[index-prune] days={','.join(pruned_index_days)}")
            except (OSError, sqlite3.Error) as exc:
                print(f"[error] cockpit index prune failed: {exc}", file=sys.stderr)
                failed.append(index_path)

    mode = "dry-run" if dry_run else "delete"
    print(
        f"[summary] mode={mode} date-ref={date_ref.isoformat()} "
        f"candidates={len(all_items)} deleted={0 if dry_run else len(removed)} failed={len(failed)}"
    )
    return {
        "mode": mode,
        "date_ref": date_ref.isoformat(),
        "candidates": all_items,
        "deleted": removed,
        "failed": failed,
        "pruned_index_days": pruned_index_days,
        "orphan_tmp_deleted": orphan_deleted,
    }


def _parse_cli_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid date {value!r}, expected YYYY-MM-DD"
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Delete expired raw/data/backups/logs/reports by day. "
            "Does not call a model. Does not collect."
        ),
        epilog=(
            "Exit codes: 0 = success (including dry-run); "
            "1 = some expired paths could not be deleted (the rest were) or index write lock could not be acquired; "
            "2 = invalid arguments or settings (including a --date-ref after today). "
            "Only YYYY-MM-DD directories (or dated log filenames) are removed. "
            ".gitkeep and the --date-ref day are never deleted. "
            "Policy is day-count only (no GFS monthly snapshots)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print paths that would be deleted; do not delete",
    )
    parser.add_argument(
        "--date-ref",
        type=_parse_cli_date,
        default=None,
        help="Reference day YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Data-tree root containing raw/ data/ backups/ logs/ reports/",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help=(
            "settings.yaml path (default: program-root config/settings.yaml; "
            "with --root: <root>/config/settings.yaml if present, else built-in retention defaults)"
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        if code in (0, 2):
            return int(code or 0)
        return 2

    # LAN-172: a future --date-ref ages today's directories past their retention.
    if args.date_ref is not None and args.date_ref > date.today():
        print(f"[error] --date-ref {args.date_ref.isoformat()} is after today", file=sys.stderr)
        return 2

    if args.root is not None:
        root = args.root.resolve()
        if not root.is_dir():
            print(f"[error] --root is not a directory: {root}", file=sys.stderr)
            return 2
        config_path = args.config
        if config_path is not None:
            config_path = config_path.resolve()
            if not config_path.is_file():
                print(f"[error] --config not found: {config_path}", file=sys.stderr)
                return 2
        else:
            candidate = root / "config" / "settings.yaml"
            config_path = candidate if candidate.is_file() else None
        try:
            settings = load_settings(config_path) if config_path is not None else {}
            # load_settings(None) would read the live project file; empty dict → defaults.
            if config_path is None:
                retention = dict(DEFAULT_RETENTION_DAYS)
            else:
                retention = resolve_retention(settings)
            date_ref = args.date_ref or date.today()
            result = run_cleanup(
                root=root,
                date_ref=date_ref,
                retention=retention,
                dry_run=bool(args.dry_run),
            )
        except (CleanupError, ConfigError) as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 2
        except IndexLockError as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 1
        return 1 if result["failed"] else 0

    config_path = args.config
    if config_path is not None:
        config_path = config_path.resolve()
        if not config_path.is_file():
            print(f"[error] --config not found: {config_path}", file=sys.stderr)
            return 2
    try:
        settings = load_settings(config_path)
        root = resolve_data_root(settings)
        retention = resolve_retention(settings)
        date_ref = args.date_ref or date.today()
        result = run_cleanup(
            root=root,
            date_ref=date_ref,
            retention=retention,
            dry_run=bool(args.dry_run),
        )
    except (CleanupError, ConfigError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    except IndexLockError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    return 1 if result["failed"] else 0
