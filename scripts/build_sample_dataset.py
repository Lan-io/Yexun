#!/usr/bin/env python3
"""
Build a sample cockpit data root from the repository's test fixtures (LAN-178).

No network device, no SSH, no model: the captured device output in tests/fixtures/ is
replayed through the real collector, then the daily report, registration workbook and
cockpit index are built as usual. Hostnames and addresses are placeholders (RFC 5737);
configuration backups are placeholders. The root carries DEMO_MANIFEST.json
("dataset": "sample"), so the cockpit labels it as sample data.

Examples:
  python scripts/build_sample_dataset.py --out ./sample-data
  python scripts/build_sample_dataset.py --out ./sample-data --days 3
  AION_DATA_ROOT=./sample-data python scripts/serve_cockpit_api.py   # not --root

Exit codes:
  0 — sample root written
  2 — invalid arguments (non-empty --out, --days out of range)
  1 — a build step failed (partial output removed)
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.demo.sample import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
