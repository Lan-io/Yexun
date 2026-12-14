"""``scripts/eval_assist.py``: run the briefing use case over an evaluation set (LAN-192).

The evaluation set is a sample or demo data root only (``build_sample_dataset.py``
from LAN-178, or ``build_demo_dataset.py``); a root without ``DEMO_MANIFEST.json``
is refused, so a development machine never sends production data while
evaluating. One request per day, one at a time, through the same gates and checks
as the daytime task (``run_use_case``). Nothing is written under the data root.

Use it before and after changing the model, the model host or the prompt::

    python scripts/eval_assist.py --root <sample root> --out temp/assist-eval/before.json
    python scripts/eval_assist.py --root <sample root> --compare temp/assist-eval/before.json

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
from aion.assist.client import Transport, urllib_transport
from aion.assist.run import AssistRefused, run_use_case
from aion.assist.settings import AssistSettings, parse_assist
from aion.config import PROJECT_ROOT, ConfigError, load_settings
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.paths import is_demo_root

EVAL_SCHEMA_VERSION = 1


def eval_days(root: Path) -> list[str]:
    reports = Path(root) / "reports"
    if not reports.is_dir():
        return []
    return sorted(
        p.name for p in reports.iterdir() if p.is_dir() and (p / "analysis.json").is_file()
    )


def evaluate(
    root: Path,
    settings: AssistSettings,
    inventory: list[dict[str, Any]],
    *,
    transport: Transport = urllib_transport,
    monotonic: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """One row per day; raises ``AssistRefused`` only for ``offline`` / settings refusals."""
    host = settings.current_host()
    rows: list[dict[str, Any]] = []
    for day in eval_days(root):
        entries = briefing.build(root, day, inventory)
        if not entries:
            continue
        _key, model_input = entries[0]
        started = monotonic()
        row: dict[str, Any] = {"day": day}
        try:
            result = run_use_case(
                settings, briefing.USE_CASE, model_input, inventory=inventory, transport=transport
            )
        except AssistRefused as refused:
            if refused.code in ("offline", "disabled", "no_host", "no_token", "level_refused"):
                raise
            row.update(status="refused", errors=[refused.code])
        else:
            row.update(status=result.status, errors=result.errors)
            if result.answer is not None:
                row["summary"] = result.answer.get("summary")
                row["focus_count"] = len(result.answer.get("focus") or [])
                row["command_count"] = len(result.answer.get("commands") or [])
        row["seconds"] = round(monotonic() - started, 2)
        rows.append(row)

    ok = [r for r in rows if r["status"] == "ok"]
    reasons: Counter[str] = Counter()
    for r in rows:
        for err in r.get("errors") or []:
            reasons[str(err).split(":")[0][:60]] += 1
    seconds = [r["seconds"] for r in rows]
    return {
        "schema_version": EVAL_SCHEMA_VERSION,
        "use_case": briefing.NAME,
        "prompt_version": briefing.PROMPT_VERSION,
        "host": host.name if host else None,
        "model": host.model if host else None,
        "evaluated_at": datetime.now().replace(microsecond=0).isoformat(),
        "days": len(rows),
        "passed": len(ok),
        "pass_rate": round(len(ok) / len(rows), 3) if rows else None,
        "mean_seconds": round(sum(seconds) / len(seconds), 2) if seconds else None,
        "failure_reasons": dict(reasons.most_common()),
        "rows": rows,
    }


def compare_text(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    def fmt(report: dict[str, Any]) -> str:
        return (
            f"{report.get('model')} {report.get('prompt_version')}: "
            f"{report.get('passed')}/{report.get('days')} passed, "
            f"mean {report.get('mean_seconds')} s"
        )

    lines = [f"before  {fmt(before)}", f"after   {fmt(after)}"]
    old = {r["day"]: r for r in before.get("rows") or [] if isinstance(r, dict) and "day" in r}
    for row in after.get("rows") or []:
        prev = old.get(row["day"])
        if prev is not None and prev.get("status") != row.get("status"):
            lines.append(f"  {row['day']}: {prev.get('status')} -> {row.get('status')}")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate the briefing use case on a sample data root (LAN-192).")
    parser.add_argument("--root", type=Path, required=True, help="sample or demo data root (has DEMO_MANIFEST.json)")
    parser.add_argument("--config", type=Path, default=None, help="settings.yaml with the assist section")
    parser.add_argument("--host", default=None, help="host name in assist.hosts (default: assist.current)")
    parser.add_argument("--out", type=Path, default=None, help="write the report JSON here")
    parser.add_argument("--compare", type=Path, default=None, help="an earlier report JSON to compare with")
    return parser


def main(argv: list[str] | None = None, *, transport: Transport = urllib_transport) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    if not is_demo_root(root):
        print(f"[error] not a sample or demo data root (no DEMO_MANIFEST.json): {root}", file=sys.stderr)
        return 2
    try:
        settings = load_settings(args.config)
        assist = parse_assist(settings.get("assist"), program_root=PROJECT_ROOT)
        name = args.host or assist.current
        if not name or name not in assist.hosts:
            raise ConfigError(f"assist host not found: {name!r}")
        assist = replace(assist, enabled=True, current=name)
        inventory = load_inventory(inventory_file(root))
        before = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    except (ConfigError, InventoryError, OSError, ValueError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    try:
        report = evaluate(root, assist, inventory, transport=transport)
    except AssistRefused as refused:
        print(f"[error] {refused}", file=sys.stderr)
        return 3 if refused.code == "offline" else 2

    for row in report["rows"]:
        tail = row.get("summary") or "; ".join(row.get("errors") or [])
        print(f"{row['day']}  {row['status']:<7} {row['seconds']:>6.1f}s  {str(tail)[:100]}")
    print(
        f"[ok] {report['model']} {report['prompt_version']}: {report['passed']}/{report['days']} passed, "
        f"mean {report['mean_seconds']} s, reasons {report['failure_reasons']}"
    )
    if before is not None:
        for line in compare_text(before, report):
            print(line)
    if args.out is not None:
        out = args.out if args.out.is_absolute() else PROJECT_ROOT / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[ok] report={out}")
    return 0
