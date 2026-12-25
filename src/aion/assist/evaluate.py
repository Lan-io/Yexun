"""``scripts/eval_assist.py``: run use cases over an evaluation set (LAN-192, logs LAN-193).

The evaluation set is a sample or demo data root only (``build_sample_dataset.py``
from LAN-178, or ``build_demo_dataset.py``); a root without ``DEMO_MANIFEST.json``
is refused, so a development machine never sends production data while
evaluating. Every registered use case by default (``--use-case`` picks one): the
briefing per day's ``analysis.json``, log triage per day's log lines, fault guidance
for the three worst risk rows of each day (LAN-199). One request per input, one
at a time, through the same gates and checks as the daily queue task
(``run_use_case``). Nothing is written under the data root.

Use it before and after changing the model, the model host or the prompt::

    python scripts/eval_assist.py --root <sample root> --out temp/assist-eval/before.json
    python scripts/eval_assist.py --root <sample root> --compare temp/assist-eval/before.json

``--briefing-cases`` (LAN-254) needs no data root: it runs the briefing over the made-up
nights in ``briefing_cases.py`` (faults, none, several, one on hold, collection failures), prints every
answer in full and points out a risk that is said again::

    python scripts/eval_assist.py --briefing-cases --out temp/assist-eval/cases.json

``--host`` picks a host from the ``assist`` section (default: ``current``); the
section's ``enabled`` flag is not needed for an evaluation, the host's data
levels and every other gate still apply.

Exit codes: 0 evaluated (whatever the pass rate); 2 settings or arguments;
3 the model host did not answer; 1 any other failure.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from aion.assist import briefing
from aion.assist.briefing_cases import CASE_HOLDS, CASE_INVENTORY, CASES
from aion.assist.client import Transport, urllib_transport
from aion.assist.run import AssistRefused, run_use_case
from aion.assist.queue import Registered
from aion.assist.settings import AssistSettings, parse_assist
from aion.assist.usecases import REGISTRY
from aion.config import PROJECT_ROOT, ConfigError, load_settings
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.paths import is_demo_root

EVAL_SCHEMA_VERSION = 2


def eval_days(root: Path) -> list[str]:
    reports = Path(root) / "reports"
    if not reports.is_dir():
        return []
    return sorted(
        p.name for p in reports.iterdir() if p.is_dir() and (p / "analysis.json").is_file()
    )


def _row_text(answer: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"summary": answer.get("summary")}
    if out["summary"] is None and isinstance(answer.get("causes"), list) and answer["causes"]:
        out["summary"] = answer["causes"][0]  # LAN-199 fault guidance has no summary
    for key in ("focus", "commands", "groups", "steps"):
        if isinstance(answer.get(key), list):
            out[f"{key[:-1] if key.endswith('s') else key}_count"] = len(answer[key])
    return out


def _eval_one(
    settings: AssistSettings,
    reg: Registered,
    day: str,
    name: str,
    key: str | None,
    model_input: Any,
    inventory: list[dict[str, Any]],
    transport: Transport,
    monotonic: Callable[[], float],
    whole: bool = False,
) -> dict[str, Any]:
    started = monotonic()
    row: dict[str, Any] = {"day": day, "use_case": name}
    if key is not None:
        row["key"] = key  # LAN-199: several inputs per day (one per risk row)
    try:
        result = run_use_case(
            settings,
            reg.use_case,
            model_input,
            inventory=inventory,
            transport=transport,
            evaluation=True,
        )
    except AssistRefused as refused:
        if refused.code in ("offline", "disabled", "no_host", "no_token", "level_refused", "not_demo_root"):
            raise
        row.update(status="refused", errors=[refused.code])
    else:
        row.update(status=result.status, errors=result.errors)
        if result.answer is not None:
            row.update(_row_text(result.answer))
            if name == briefing.NAME:
                row["repeats"] = briefing.repeats(result.answer, model_input)
                row["strangers"] = briefing.strangers(result.answer, model_input, inventory)
            if whole:
                row["answer"] = result.answer
    row["seconds"] = round(monotonic() - started, 2)
    return row


def evaluate(
    root: Path,
    settings: AssistSettings,
    inventory: list[dict[str, Any]],
    *,
    use_cases: dict[str, Registered] | None = None,
    transport: Transport = urllib_transport,
    monotonic: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """One row per day; raises ``AssistRefused`` only for ``offline`` / settings refusals."""
    host = settings.current_host()
    if not is_demo_root(root):
        # Also enforced by the CLI; an eval_only host must never see field data.
        raise AssistRefused("not_demo_root", str(root))
    skipped: list[str] = []
    if use_cases is None:
        # Default run: every registered use case this host may receive (LAN-195). A use
        # case named with --use-case is run as asked and refused if the level is wrong.
        chosen = {}
        for name, reg in REGISTRY.items():
            if host is not None and host.accepts(reg.use_case.level):
                chosen[name] = reg
            else:
                skipped.append(name)
    else:
        chosen = use_cases
    rows: list[dict[str, Any]] = []
    for day, name in ((d, n) for d in eval_days(root) for n in sorted(chosen)):
        reg = chosen[name]
        entries = reg.builder(root, day, inventory)
        for key, model_input in entries[: max(1, reg.eval_entries)]:
            row_key = key if reg.eval_entries > 1 else None
            rows.append(_eval_one(settings, reg, day, name, row_key, model_input, inventory, transport, monotonic))

    by_use_case = {
        name: {
            "prompt_version": chosen[name].use_case.prompt_version,
            "days": sum(1 for r in rows if r["use_case"] == name),  # runs (one per risk for fault_guide)
            "passed": sum(1 for r in rows if r["use_case"] == name and r["status"] == "ok"),
        }
        for name in sorted(chosen)
    }
    ok = [r for r in rows if r["status"] == "ok"]
    reasons: Counter[str] = Counter()
    for r in rows:
        for err in r.get("errors") or []:
            reasons[str(err).split(":")[0][:60]] += 1
    seconds = [r["seconds"] for r in rows]
    return {
        "schema_version": EVAL_SCHEMA_VERSION,
        "use_cases": by_use_case,
        "host": host.name if host else None,
        "model": host.model if host else None,
        "evaluated_at": datetime.now().replace(microsecond=0).isoformat(),
        "runs": len(rows),
        "passed": len(ok),
        "pass_rate": round(len(ok) / len(rows), 3) if rows else None,
        "mean_seconds": round(sum(seconds) / len(seconds), 2) if seconds else None,
        "failure_reasons": dict(reasons.most_common()),
        "skipped_use_cases": sorted(skipped),
        "rows": rows,
    }


def case_builder(_root: Path, day: str, _inventory: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    return [(briefing.KEY, briefing.briefing_input(CASES[day], CASE_HOLDS.get(day)))]


def evaluate_cases(
    settings: AssistSettings,
    *,
    transport: Transport = urllib_transport,
    monotonic: Callable[[], float] = time.monotonic,
) -> list[dict[str, Any]]:
    """The briefing over the made-up nights of ``briefing_cases`` (LAN-254), whole answers kept."""
    reg = Registered(briefing.USE_CASE, case_builder)
    rows = []
    for name in CASES:
        [(_, model_input)] = case_builder(Path(), name, CASE_INVENTORY)
        rows.append(_eval_one(settings, reg, name, briefing.NAME, None, model_input, CASE_INVENTORY, transport, monotonic, whole=True))
    return rows


def _print_cases(rows: list[dict[str, Any]]) -> None:
    for row in rows:
        print(f"== {row['day']}: {row['status']}, {row['seconds']} s")
        for err in row.get("errors") or []:
            print(f"   error: {err}")
        answer = row.get("answer") or {}
        if answer:
            print(f"   {answer.get('summary')}")
        for item in answer.get("focus") or []:
            print(f"   - {item.get('device_id')}: {item.get('note')}")
        for item in answer.get("commands") or []:
            print(f"   $ {item.get('device_id')}: {item.get('command')}")
        for words in row.get("repeats") or []:
            print(f"   repeats the risk: {words}")
        for device in row.get("strangers") or []:
            print(f"   names a device without a risk to handle: {device}")
    passed = sum(1 for row in rows if row["status"] == "ok")
    repeat, strange = (sum(1 for r in rows if r.get(key)) for key in ("repeats", "strangers"))
    print(f"[ok] {briefing.PROMPT_VERSION}: {passed}/{len(rows)} passed the checks, {repeat} repeat a risk, {strange} name another device")


def _summary_line(report: dict[str, Any]) -> str:
    parts = [
        f"{name} {uc.get('prompt_version')} {uc.get('passed')}/{uc.get('days')}"
        for name, uc in sorted((report.get("use_cases") or {}).items())
    ]
    return f"{report.get('model')}: {', '.join(parts) or 'nothing run'}; mean {report.get('mean_seconds')} s"


def compare_text(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    lines = [f"before  {_summary_line(before)}", f"after   {_summary_line(after)}"]

    def key(row: dict[str, Any]) -> tuple[str, str, str]:
        # v1 reports were briefing only; "key" only on use cases with several inputs a day (LAN-199)
        return str(row.get("day")), str(row.get("use_case", "briefing")), str(row.get("key") or "")

    old = {key(r): r for r in before.get("rows") or [] if isinstance(r, dict) and "day" in r}
    for row in after.get("rows") or []:
        prev = old.get(key(row))
        if prev is not None and prev.get("status") != row.get("status"):
            tag = f"{row['use_case']} {row['key']}" if row.get("key") else row["use_case"]
            lines.append(f"  {row['day']} {tag}: {prev.get('status')} -> {row.get('status')}")
    return lines


def _write_report(path: Path, report: dict[str, Any]) -> None:
    out = path if path.is_absolute() else PROJECT_ROOT / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] report={out}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate model use cases on a sample data root (LAN-192 / LAN-193).")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--root", type=Path, help="sample or demo data root (has DEMO_MANIFEST.json)")
    what.add_argument("--briefing-cases", action="store_true", help="the briefing over built-in made-up nights, whole answers printed")
    parser.add_argument("--config", type=Path, default=None, help="settings.yaml with the assist section")
    parser.add_argument("--host", default=None, help="host name in assist.hosts (default: assist.current)")
    parser.add_argument("--out", type=Path, default=None, help="write the report JSON here")
    parser.add_argument("--use-case", choices=sorted(REGISTRY), default=None, help="one use case (default: all)")
    parser.add_argument("--compare", type=Path, default=None, help="an earlier report JSON to compare with")
    return parser


def main(argv: list[str] | None = None, *, transport: Transport = urllib_transport) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve() if args.root else None
    if root is not None and not is_demo_root(root):
        print(f"[error] not a sample or demo data root (no DEMO_MANIFEST.json): {root}", file=sys.stderr)
        return 2
    try:
        settings = load_settings(args.config)
        assist = parse_assist(settings.get("assist"), program_root=PROJECT_ROOT)
        name = args.host or assist.current
        if not name or name not in assist.hosts:
            raise ConfigError(f"assist host not found: {name!r}")
        assist = replace(assist, enabled=True, current=name)
        inventory = load_inventory(inventory_file(root)) if root is not None else CASE_INVENTORY
        before = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    except (ConfigError, InventoryError, OSError, ValueError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    try:
        if root is None:
            rows = evaluate_cases(assist, transport=transport)
            _print_cases(rows)
            if args.out is not None:
                _write_report(args.out, {"prompt_version": briefing.PROMPT_VERSION, "model": assist.hosts[name].model, "rows": rows})
            return 0
        chosen = {args.use_case: REGISTRY[args.use_case]} if args.use_case else None
        report = evaluate(root, assist, inventory, use_cases=chosen, transport=transport)
    except AssistRefused as refused:
        print(f"[error] {refused}", file=sys.stderr)
        return 3 if refused.code == "offline" else 2

    for row in report["rows"]:
        tail = row.get("summary") or "; ".join(row.get("errors") or [])
        name = f"{row['use_case']} {row['key']}" if row.get("key") else row["use_case"]
        print(f"{row['day']}  {name:<10} {row['status']:<7} {row['seconds']:>6.1f}s  {str(tail)[:90]}")
    print(f"[ok] {_summary_line(report)}, reasons {report['failure_reasons']}")
    if before is not None:
        for line in compare_text(before, report):
            print(line)
    if args.out is not None:
        _write_report(args.out, report)
    return 0
