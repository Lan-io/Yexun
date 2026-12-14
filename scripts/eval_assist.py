"""Evaluate the briefing use case on a sample or demo data root (LAN-192). See ``aion.assist.evaluate``.

Development tool: refuses a data root without DEMO_MANIFEST.json. Exit 0 evaluated,
2 settings / arguments, 3 the model host did not answer, 1 other failure.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.assist.evaluate import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
