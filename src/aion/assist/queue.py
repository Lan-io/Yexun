"""Offline work queue for model side-commentary on the collection host (LAN-191).

The model host may be asleep or off the office network. Work waits here, under
the data root, and the daily pass (``scripts/run_assist.py``, 13:00 since LAN-237, or an
administrator's run button) works through it when the host answers. Nothing here runs in the nightly
batch itself.

Layout under the data root::

    assist/queue/<id>.json            one item: input, state, attempts
    reports/<day>/assist/<id>.json    one result (``aion.assist.run.write_result``), next to that day's report
    assist/status.json                summary the cockpit reads (LAN-192)

States: ``queued`` → ``done`` | ``failed`` (3 attempts, or a refusal that cannot
pass on retry) | ``expired`` (still queued after 7 days). An item's input is the
masked minimal input with real names; pseudonymizing happens at send time for the
host in use (``run_use_case``), so a host change needs no re-queue. Inputs leave
the file once an item is final. The same input hash is processed once.

One run (``run_once``): nothing while disabled or while the nightly locks are
held; enqueue today's inputs; expire; then oldest first, one at a time, until the
queue is empty, the host stops answering, or the time budget is spent.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aion.assist.channel import ChannelBusy, ModelChannel
from aion.assist.client import Transport, urllib_transport
from aion.assist.run import AssistRefused, UseCase, input_hash, run_use_case, write_result
from aion.assist.settings import AssistSettings

QUEUE_SCHEMA_VERSION = 1
MAX_ATTEMPTS = 3
EXPIRE_AFTER = timedelta(days=7)
# Final items older than this leave the queue directory and the status file.
PRUNE_AFTER = timedelta(days=30)
# One pass a day since LAN-228: room for the whole day's queue (briefing, log grouping
# ~4 min, fault guidance ~15 s per risk row). AI-OM-assist's 2-hour task limit (LAN-237) covers the
# 30-minute wait for the batch, this budget and the last item (host timeout_s).
DEFAULT_BUDGET_S = 60 * 60
# How long an item waits while the cockpit Q&A service uses the model host (LAN-208).
CHANNEL_WAIT_S = 180.0

QUEUED = "queued"
DONE = "done"
FAILED = "failed"
EXPIRED = "expired"
FINAL = frozenset({DONE, FAILED, EXPIRED})

# Refusals that stop the whole run and leave the item queued (host or settings side).
_STOP_REFUSALS = frozenset({"disabled", "no_host", "no_token", "offline", "eval_only"})
# Refusals that the same input would hit again: the item fails at once.
_FINAL_REFUSALS = frozenset({"level_refused", "leak", "unmasked_secret"})

# Transport errors about the answer itself; the host is up, so the run goes on.
_CONTENT_ERRORS = (
    "response too large",
    "not an OpenAI chat completion",
    "answer content is not text",
    "answer is not JSON",
    "answer is not a JSON object",
    "answer cut off at max_tokens",
)

_CUTOFF_ERROR = "transport: answer cut off at max_tokens"
_MAX_RETRY_TEMPERATURE = 0.8


def retry_temperature(use_case: UseCase, *, attempts: int, last_error: Any) -> float | None:
    """Next temperature after a prior ``max_tokens`` cutoff, or ``None`` to keep the base value."""
    schedule = use_case.cutoff_retry_temperatures
    if not schedule or attempts <= 0 or last_error != _CUTOFF_ERROR:
        return None
    picked = min(float(schedule[min(attempts - 1, len(schedule) - 1)]), _MAX_RETRY_TEMPERATURE)
    return round(picked, 2) if picked > use_case.temperature else None


# A builder returns (key, model_input) pairs for one day; key is short and stable.
Builder = Callable[[Path, str, list[dict[str, Any]]], list[tuple[str, Any]]]


@dataclass(frozen=True)
class Registered:
    use_case: UseCase
    builder: Builder
    # How many of a day's inputs the evaluation set runs (``aion.assist.evaluate``):
    # the first ``eval_entries`` the builder returns (LAN-199 fault guidance: 3).
    eval_entries: int = 1


@dataclass
class RunReport:
    outcome: str  # disabled | pipeline_busy | idle | offline | drained | budget | stopped:<code>
    enqueued: int = 0
    expired: int = 0
    done: int = 0
    failed: int = 0
    retried: int = 0
    errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # use cases the host may not receive

    def line(self) -> str:
        parts = [
            f"outcome={self.outcome}",
            f"enqueued={self.enqueued}",
            f"done={self.done}",
            f"failed={self.failed}",
            f"retried={self.retried}",
            f"expired={self.expired}",
        ]
        if self.skipped:
            parts.append("skipped=" + ",".join(self.skipped))
        if self.errors:
            parts.append("errors=" + ";".join(self.errors)[:300])
        return " ".join(parts)


def assist_dir(root: Path) -> Path:
    return Path(root) / "assist"


def queue_dir(root: Path) -> Path:
    return assist_dir(root) / "queue"


def status_path(root: Path) -> Path:
    return assist_dir(root) / "status.json"


def result_path(root: Path, day: str, item_id: str) -> Path:
    return Path(root) / "reports" / day / "assist" / f"{item_id}.json"


_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def item_id(day: str, use_case: str, key: str) -> str:
    return _SAFE.sub("_", f"{day}_{use_case}_{key}")[:120]


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _parse_iso(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load_items(root: Path) -> list[dict[str, Any]]:
    """Every readable item, oldest first. Unreadable files are skipped (and logged by the caller)."""
    items: list[dict[str, Any]] = []
    folder = queue_dir(root)
    if not folder.is_dir():
        return items
    for path in sorted(folder.glob("*.json")):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            items.append(item)
    items.sort(key=lambda it: (str(it.get("created_at") or ""), str(it["id"])))
    return items


def _save(root: Path, item: dict[str, Any]) -> None:
    if item.get("state") in FINAL:
        item.pop("input", None)
    _write_json(queue_dir(root) / f"{item['id']}.json", item)


def enqueue(
    root: Path,
    use_case: UseCase,
    day: str,
    entries: Iterable[tuple[str, Any]],
    *,
    now: datetime,
    known: list[dict[str, Any]],
) -> int:
    """Queue new inputs; skip an id already queued and any input hash seen before."""
    seen_ids = {str(it["id"]) for it in known}
    seen_hashes = {str(it.get("input_sha256")) for it in known}
    added = 0
    for key, model_input in entries:
        iid = item_id(day, use_case.name, key)
        digest = input_hash(use_case, model_input)
        if iid in seen_ids or digest in seen_hashes:
            continue
        item = {
            "schema_version": QUEUE_SCHEMA_VERSION,
            "id": iid,
            "use_case": use_case.name,
            "prompt_version": use_case.prompt_version,
            "day": day,
            "key": key,
            "created_at": _iso(now),
            "input_sha256": digest,
            "input": model_input,
            "state": QUEUED,
            "attempts": 0,
            "last_attempt_at": None,
            "last_error": None,
            "result": None,
        }
        _save(root, item)
        known.append(item)
        seen_ids.add(iid)
        seen_hashes.add(digest)
        added += 1
    return added


def write_status(
    root: Path,
    items: list[dict[str, Any]],
    *,
    now: datetime,
    report: RunReport,
    model_labels: dict[str, str] | None = None,
) -> None:
    counts = {state: 0 for state in (QUEUED, DONE, FAILED, EXPIRED)}
    rows = []
    for it in items:
        state = str(it.get("state"))
        if state in counts:
            counts[state] += 1
        rows.append(
            {
                key: it.get(key)
                for key in (
                    "id",
                    "use_case",
                    "day",
                    "key",
                    "state",
                    "attempts",
                    "created_at",
                    "last_attempt_at",
                    "last_error",
                    "result",
                )
            }
        )
    _write_json(
        status_path(root),
        {
            "schema_version": QUEUE_SCHEMA_VERSION,
            "updated_at": _iso(now),
            "last_run": {"at": _iso(now), "outcome": report.outcome, "skipped": list(report.skipped)},
            "counts": counts,
            # LAN-201: host name -> display name; the cockpit never shows the model file name.
            "model_labels": dict(model_labels or {}),
            "items": rows,
        },
    )


def run_once(
    root: Path,
    settings: AssistSettings,
    inventory: list[dict[str, Any]],
    registry: dict[str, Registered],
    *,
    now: datetime,
    lock_busy: Callable[[], bool],
    transport: Transport = urllib_transport,
    budget_s: float = DEFAULT_BUDGET_S,
    monotonic: Callable[[], float] = time.monotonic,
    on_progress: Callable[[dict[str, int]], None] | None = None,
) -> RunReport:
    """One pass of the daily model task. Never raises for a host or model problem."""
    if not settings.enabled:
        return RunReport("disabled")
    if lock_busy():
        return RunReport("pipeline_busy")

    host = settings.current_host()
    if host is not None and host.eval_only:
        # LAN-195: an evaluation-only host never serves the queue.
        return RunReport("stopped:eval_only")

    report = RunReport("idle")
    items = load_items(root)
    day = now.date().isoformat()

    for name in sorted(registry):
        reg = registry[name]
        if host is None or not host.accepts(reg.use_case.level):
            # LAN-195: a use case the current host may not receive is not even built, so
            # its (e.g. config-level) input never lands in the queue. Switching
            # ``assist.current`` to a host that accepts the level turns it on.
            report.skipped.append(name)
            continue
        try:
            entries = reg.builder(Path(root), day, inventory)
        except Exception as exc:  # a builder bug must not stop the other use cases
            report.errors.append(f"build:{name}:{type(exc).__name__}")
            continue
        report.enqueued += enqueue(root, reg.use_case, day, entries, now=now, known=items)

    for it in items:
        created = _parse_iso(it.get("created_at"))
        if it.get("state") == QUEUED and created is not None and now - created > EXPIRE_AFTER:
            it["state"] = EXPIRED
            it["last_error"] = "expired"
            _save(root, it)
            report.expired += 1

    def _actionable(it: dict[str, Any]) -> bool:
        if it.get("state") != QUEUED:
            return False
        reg = registry.get(str(it.get("use_case")))
        if reg is not None and host is not None and not host.accepts(reg.use_case.level):
            return False
        return True

    total = sum(1 for it in items if _actionable(it))
    processed = 0

    def _emit() -> None:
        if on_progress is None:
            return
        on_progress(
            {
                "processed": processed,
                "total": total,
                "done": report.done,
                "failed": report.failed,
                "retried": report.retried,
            }
        )

    _emit()
    channel = ModelChannel(root)
    started = monotonic()
    for it in items:
        if it.get("state") != QUEUED:
            continue
        if monotonic() - started > budget_s:
            report.outcome = "budget"
            break
        if report.done or report.failed or report.retried:
            # Between items, give way to a nightly stage started by hand.
            if lock_busy():
                report.outcome = "pipeline_busy"
                break
        reg = registry.get(str(it.get("use_case")))
        if reg is not None and host is not None and not host.accepts(reg.use_case.level):
            # Queued for a host that took this level; it waits for one again (or expires)
            # instead of failing for good after an ``assist.current`` switch.
            continue
        if reg is None or "input" not in it:
            it["state"] = FAILED
            it["last_error"] = "unknown_use_case" if reg is None else "no_input"
            _save(root, it)
            report.failed += 1
            processed += 1
            _emit()
            continue

        override_temp = retry_temperature(
            reg.use_case,
            attempts=int(it.get("attempts") or 0),
            last_error=it.get("last_error"),
        )
        try:
            # LAN-208: one request at a time on the model host, cockpit questions first.
            with channel.turn(question=False, wait_s=CHANNEL_WAIT_S):
                result = run_use_case(
                    settings,
                    reg.use_case,
                    it["input"],
                    inventory=inventory,
                    transport=transport,
                    temperature=override_temp,
                )
        except ChannelBusy:
            report.outcome = "qa_busy"  # the item stays queued for the next run
            break
        except AssistRefused as refused:
            if refused.code in _STOP_REFUSALS:
                report.outcome = "offline" if refused.code == "offline" else f"stopped:{refused.code}"
                break
            it["attempts"] = int(it.get("attempts") or 0) + 1
            it["last_attempt_at"] = _iso(now)
            it["last_error"] = refused.code
            if refused.code in _FINAL_REFUSALS:
                it["state"] = FAILED
                report.failed += 1
            else:
                report.retried += 1
                if it["attempts"] >= MAX_ATTEMPTS:
                    it["state"] = FAILED
                    report.failed += 1
            _save(root, it)
            processed += 1
            _emit()
            continue

        it["attempts"] = int(it.get("attempts") or 0) + 1
        it["last_attempt_at"] = _iso(now)
        if result.status == "ok":
            out = result_path(root, str(it["day"]), str(it["id"]))
            write_result(out, result)
            it["state"] = DONE
            it["last_error"] = None
            it["result"] = out.relative_to(Path(root)).as_posix()
            _save(root, it)
            report.done += 1
            processed += 1
            _emit()
            continue

        it["last_error"] = (result.errors[0] if result.errors else "failed")[:200]
        first = result.errors[0] if result.errors else ""
        transport_failed = first.startswith("transport:") and not first.endswith(_CONTENT_ERRORS)
        if it["attempts"] >= MAX_ATTEMPTS:
            it["state"] = FAILED
            report.failed += 1
            # Keep the provenance of the last try for the record; never the rejected text.
            out = result_path(root, str(it["day"]), str(it["id"]))
            write_result(out, result)
            it["result"] = out.relative_to(Path(root)).as_posix()
        else:
            report.retried += 1
        _save(root, it)
        processed += 1
        _emit()
        if transport_failed:
            # The host stopped answering mid-run; try again next time.
            report.outcome = "offline"
            break
    else:
        if report.outcome == "idle" and (report.done or report.failed or report.retried):
            report.outcome = "drained"

    cutoff = now - PRUNE_AFTER
    kept: list[dict[str, Any]] = []
    for it in items:
        created = _parse_iso(it.get("created_at"))
        if it.get("state") in FINAL and created is not None and created < cutoff:
            (queue_dir(root) / f"{it['id']}.json").unlink(missing_ok=True)
            continue
        kept.append(it)
    write_status(
        root,
        kept,
        now=now,
        report=report,
        model_labels={name: host.display_name for name, host in settings.hosts.items()},
    )
    return report
