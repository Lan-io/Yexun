"""``scripts/ask.py``: ask one question from the command line (LAN-206).

``--dry-run`` stops after the lookup and prints the material; nothing is sent. On a sample
or demo data root (``--root`` with DEMO_MANIFEST.json) the ``enabled`` switch is ignored, as
in ``eval_assist.py``. Exit codes: 0 finished (answered, refused, no data, uncertain);
2 settings or arguments; 3 the model host is offline or refused.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from aion.assist.client import Transport, urllib_transport
from aion.assist.qa.docs_source import DocsSource
from aion.assist.qa.engine import generate, prepare
from aion.assist.qa.router import build_router
from aion.assist.settings import parse_assist
from aion.config import PROJECT_ROOT, ConfigError, inventory_path, load_settings, resolve_data_root
from aion.inventory import InventoryError, inventory_file, load_inventory
from aion.license import enforce_license
from aion.paths import is_demo_root


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ask the platform one question (LAN-206).")
    parser.add_argument("question")
    parser.add_argument("--config", type=Path, default=None, help="settings.yaml (default config/settings.yaml)")
    parser.add_argument("--root", type=Path, default=None, help="sample or demo data root")
    parser.add_argument("--dry-run", action="store_true", help="show the looked-up material, send nothing")
    parser.add_argument("--json", action="store_true", help="print the full outcome as JSON")
    return parser


def main(argv: list[str] | None = None, *, transport: Transport = urllib_transport) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(args.config)
        enforce_license(settings)
        assist = parse_assist(settings.get("assist"), program_root=PROJECT_ROOT)
        if args.root is not None:
            root = args.root.resolve()
            if not is_demo_root(root):
                raise ConfigError(f"not a sample or demo data root: {root}")
            inventory = load_inventory(inventory_file(root))
            if assist.current:
                assist = replace(assist, enabled=True)
        else:
            root = resolve_data_root(settings)
            inventory = load_inventory(inventory_path(settings))
    except (ConfigError, InventoryError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    prepared = prepare(
        args.question,
        router=build_router(assist.qa.embedding_url, lambda why: print(f"[warn] embedding server: {why}", file=sys.stderr)),
        docs=DocsSource(PROJECT_ROOT),
        root=root,
        inventory=inventory,
        today=datetime.now().date(),
        program_root=PROJECT_ROOT,
    )
    if args.dry_run:
        final = prepared.final
        print(f"label={prepared.label} result={final.status + '/' + final.code if final else 'material'}")
        if final is not None:
            print(final.text)
        for i, m in enumerate(prepared.materials, 1):
            print(f"\n[S{i}] {m.title}\n{m.text}")
        return 0
    outcome = generate(prepared, assist, inventory=inventory, transport=transport, evaluation=args.root is not None)
    if args.json:
        print(json.dumps(asdict(outcome), ensure_ascii=False, indent=2))
    else:
        print(f"[{outcome.status}] {outcome.text}")
        for source in outcome.sources:
            print(f"  来源：{source['title']}")
        for cmd in outcome.commands:
            print(f"  核实：{cmd['device_id']}  {cmd['command']}")
        for error in outcome.errors:
            print(f"  {error}", file=sys.stderr)
    return 3 if outcome.status in ("offline", "unavailable") else 0
