"""LAN-201: the cockpit shows a host's display name, never the model file name.

``assist.hosts.<name>.display_name`` (default 「本地模型」) is written by the daytime
task into ``assist/status.json`` (``model_labels``); ``/api/assist`` maps each
answer's provenance host to it. The cockpit does not import the model package, so
the default is repeated there and kept equal here.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.assist import settings as assist_settings  # noqa: E402
from aion.assist.queue import RunReport, write_status  # noqa: E402
from aion.assist.settings import parse_assist  # noqa: E402
from aion.cockpit import assist_view  # noqa: E402
from aion.cockpit.assist_view import assemble_assist, briefing_item_id, model_label  # noqa: E402
from aion.config import ConfigError  # noqa: E402

_DAY = "2026-12-18"
_RAW = "ornith-1.5-35b-a3b-uncensored-mlx"


def _host(**extra: Any) -> dict[str, Any]:
    return {
        "base_url": "http://192.0.2.200:1234/v1",
        "model": _RAW,
        "token_file": "config/x.token",
        "levels": ["summary"],
        "personal": True,
        **extra,
    }


class DisplayNameSettingTests(unittest.TestCase):
    def parse(self, **extra: Any):  # type: ignore[no-untyped-def]
        return parse_assist({"current": "dev-mac", "hosts": {"dev-mac": _host(**extra)}}, program_root=_ROOT)

    def test_default_is_local_model(self) -> None:
        self.assertEqual(self.parse().hosts["dev-mac"].display_name, "本地模型")

    def test_custom_name_is_trimmed(self) -> None:
        self.assertEqual(self.parse(display_name="  办公室推理机 ").hosts["dev-mac"].display_name, "办公室推理机")

    def test_bad_names_are_refused(self) -> None:
        for bad in ("", "   ", "x" * 25, "a\nb", 3):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                self.parse(display_name=bad)

    def test_cockpit_repeats_the_same_default(self) -> None:
        self.assertEqual(assist_view.DEFAULT_MODEL_LABEL, assist_settings.DEFAULT_DISPLAY_NAME)
        self.assertEqual(assist_view.DISPLAY_NAME_MAX, assist_settings.DISPLAY_NAME_MAX)


class CockpitLabelTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        iid = briefing_item_id(_DAY)
        result = self.root / "reports" / _DAY / "assist" / f"{iid}.json"
        result.parent.mkdir(parents=True)
        result.write_text(
            json.dumps(
                {
                    "status": "ok",
                    "answer": {"summary": "全网正常。", "focus": [], "commands": []},
                    "provenance": {"host": "dev-mac", "model": _RAW, "finished_at": "2026-12-18T10:00:00+08:00"},
                }
            ),
            encoding="utf-8",
        )
        self.items = [{"id": iid, "use_case": "briefing", "day": _DAY, "state": "done"}]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, labels: dict[str, str] | None) -> None:
        from datetime import datetime

        write_status(
            self.root,
            self.items,
            now=datetime(2026, 12, 18, 10, 0),
            report=RunReport(outcome="drained"),
            model_labels=labels,
        )

    def test_status_carries_the_labels_and_the_view_uses_them(self) -> None:
        self.write({"dev-mac": "办公室推理机"})
        status = json.loads((self.root / "assist" / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["model_labels"], {"dev-mac": "办公室推理机"})
        view = assemble_assist(self.root, _DAY)
        self.assertEqual(view["briefing"]["model"], "办公室推理机")
        self.assertNotIn(_RAW, json.dumps(view, ensure_ascii=False))

    def test_no_label_falls_back_to_local_model(self) -> None:
        self.write(None)
        view = assemble_assist(self.root, _DAY)
        self.assertEqual(view["briefing"]["model"], "本地模型")
        self.assertNotIn(_RAW, json.dumps(view, ensure_ascii=False))

    def test_label_helper_ignores_odd_values(self) -> None:
        self.assertEqual(model_label({"host": "a"}, {"model_labels": {"a": ""}}), "本地模型")
        self.assertEqual(model_label({"host": "a"}, {"model_labels": ["a"]}), "本地模型")
        self.assertEqual(model_label({}, None), "本地模型")
        self.assertEqual(model_label({"host": "a"}, {"model_labels": {"a": "x" * 40}}), "x" * 24)


if __name__ == "__main__":
    unittest.main()
