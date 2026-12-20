"""The daily model side-commentary pass (LAN-191, LAN-228). See ``aion.assist.cli``.

Not part of the nightly batch: started once a day, it waits for that day's batch to
finish, then works through the queue once. Exit 0 also when the model host is
offline, the nightly locks are held, assist is disabled or the batch did not finish
in time.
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
