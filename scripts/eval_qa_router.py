"""Q&A router rates on the labelled questions (LAN-207). See ``aion.assist.qa.evaluate``."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.assist.qa.evaluate import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
