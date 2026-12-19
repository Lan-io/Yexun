"""LAN-226: AI commentary shows hostnames where the model wrote inventory device ids."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.cockpit.assist_view import _named, assemble_assist, briefing_item_id  # noqa: E402

_DAY = "2026-12-19"
_NAMES = {"dev-01": "SITE-A-CORE-1", "dev-1": "SITE-B-ACC-1", "dev-010": "SITE-C-ACC-9"}


class NamedTests(unittest.TestCase):
    def test_whole_ids_only(self) -> None:
        for text, want in (
            ("关注dev-01、dev-1和dev-010。", "关注SITE-A-CORE-1、SITE-B-ACC-1和SITE-C-ACC-9。"),
            ("dev-01.", "SITE-A-CORE-1."),
            ("dev-99 不在清单", "dev-99 不在清单"),
            ("xdev-01 dev-01-b dev-012 dev-01.example", "xdev-01 dev-01-b dev-012 dev-01.example"),
        ):
            with self.subTest(text=text):
                self.assertEqual(_named(text, _NAMES), want)

    def test_one_pass_and_no_names(self) -> None:
        self.assertEqual(_named("a b", {"a": "b", "b": "a"}), "b a")  # a name is never replaced again
        self.assertEqual(_named("dev-01", {}), "dev-01")
        self.assertIsNone(_named(None, _NAMES))

    def test_briefing_shows_names_and_keeps_the_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reports" / _DAY / "assist" / f"{briefing_item_id(_DAY)}.json"
            path.parent.mkdir(parents=True)
            answer = {
                "summary": "最值得关注的是 dev-01。",
                "focus": [{"device_id": "dev-01", "note": "与 dev-1 同时出现"}],
                "commands": [{"device_id": "dev-01", "command": "display power"}],
            }
            path.write_text(json.dumps({"status": "ok", "answer": answer}), encoding="utf-8")
            before = path.read_bytes()
            b = assemble_assist(Path(tmp), _DAY, _NAMES)["briefing"]
            self.assertEqual(b["summary"], "最值得关注的是 SITE-A-CORE-1。")
            self.assertEqual(b["focus"][0]["note"], "与 SITE-B-ACC-1 同时出现")
            self.assertEqual(b["focus"][0]["device_id"], "dev-01")
            self.assertEqual(b["commands"][0]["command"], "display power")
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
