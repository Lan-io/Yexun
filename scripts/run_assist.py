"""One pass of the daytime model side-commentary queue (LAN-191). See ``aion.assist.cli``.

Not part of the nightly batch. Exit 0 also when the model host is offline, the
nightly locks are held, assist is disabled or the time is outside 08:00-22:00.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.assist.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
