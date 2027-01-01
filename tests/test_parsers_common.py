"""Unit tests for shared parser helpers in aion.parsers._common."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.parsers._common import filter_recent_lines, within_last_hours  # noqa: E402

_TZ8 = timezone(timedelta(hours=8))
_REF = datetime(2026, 8, 15, 12, 0, 0, tzinfo=_TZ8)


class TestWithinLastHours(unittest.TestCase):
    def test_lower_bound(self) -> None:
        self.assertTrue(within_last_hours(_REF - timedelta(hours=24), _REF, hours=24))
        self.assertFalse(
            within_last_hours(_REF - timedelta(hours=24, seconds=1), _REF, hours=24)
        )

    def test_default_future_skew_tolerance(self) -> None:
        self.assertTrue(within_last_hours(_REF, _REF))
        self.assertTrue(within_last_hours(_REF + timedelta(minutes=5), _REF))
        self.assertFalse(within_last_hours(_REF + timedelta(minutes=5, seconds=1), _REF))
        self.assertFalse(within_last_hours(_REF + timedelta(days=365), _REF))

    def test_custom_future_skew(self) -> None:
        ts = _REF + timedelta(minutes=10)
        self.assertFalse(within_last_hours(ts, _REF))
        self.assertTrue(
            within_last_hours(ts, _REF, max_future_skew=timedelta(minutes=10))
        )
        self.assertFalse(
            within_last_hours(
                _REF + timedelta(seconds=1),
                _REF,
                max_future_skew=timedelta(0),
            )
        )

    def test_filter_recent_lines_drops_far_future(self) -> None:
        def parse_iso(line: str) -> datetime | None:
            try:
                return datetime.fromisoformat(line.split(" ", 1)[0])
            except ValueError:
                return None

        lines = [
            f"{(_REF - timedelta(hours=1)).isoformat()} ok-past",
            f"{(_REF + timedelta(minutes=3)).isoformat()} ok-small-skew",
            f"{(_REF + timedelta(days=365)).isoformat()} reject-future",
            f"{(_REF - timedelta(hours=25)).isoformat()} reject-old",
        ]
        result = filter_recent_lines(lines, parse_iso, _REF, hours=24)
        self.assertEqual(result.time_filter, "parsed")
        self.assertEqual(result.count, 2)
        self.assertEqual(len(result.events), 2)
        self.assertTrue(any("ok-small-skew" in line for line in result.events))
        self.assertTrue(any("ok-past" in line for line in result.events))
        self.assertFalse(any("reject-future" in line for line in result.events))
        self.assertFalse(any("reject-old" in line for line in result.events))


if __name__ == "__main__":
    unittest.main()
