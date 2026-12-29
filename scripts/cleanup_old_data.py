#!/usr/bin/env python3
"""
Delete expired raw/data/backups/logs/reports/assist/orphan-tmp files by retention days,
and prune expired ghost rows from cockpit.sqlite (LAN-275).

Examples:
  python scripts/cleanup_old_data.py --dry-run
  python scripts/cleanup_old_data.py --date-ref 2026-08-19 --dry-run
  python scripts/cleanup_old_data.py

Exit codes:
  0 — success (including dry-run)
  1 — partial deletion failure, index prune failure, or index lock timeout
  2 — invalid arguments or settings
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cleanup import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
