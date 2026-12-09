"""Owner notice from settings.report: configured values shown, neutral default otherwise."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from openpyxl import load_workbook  # noqa: E402

from aion.config import ConfigError, load_settings  # noqa: E402
from aion.registration.xlsx import write_registration_xlsx  # noqa: E402
from aion.report.branding import ReportContact, report_contact  # noqa: E402
from aion.report.renderer import render_html, render_markdown  # noqa: E402

# Placeholders only; the real values live in the gitignored config/settings.yaml.
_ORG = "示例单位信息中心"
_TEAM = "示例运维组"
_PHONE = "010-00000000"
_FULL = {"report": {"org_name": _ORG, "team_name": _TEAM, "contact_phone": _PHONE}}
_DEFAULT_NOTICE = "© 网络运维团队　开发建设及维护"


def _analysis() -> dict[str, object]:
    return {"date": "2026-01-01", "risk_level": "P3", "counts": {}, "recommendations": []}


class TestReportContact(unittest.TestCase):
    def test_missing_section_is_neutral(self) -> None:
        for settings in (None, {}, {"report": None}, {"report": {}}):
            contact = report_contact(settings)
            self.assertEqual(contact.footer_notice(), _DEFAULT_NOTICE)
            self.assertEqual(contact.xlsx_line("    "), "网络运维团队")

    def test_blank_values_fall_back(self) -> None:
        contact = report_contact(
            {"report": {"org_name": "  ", "team_name": "", "contact_phone": ""}}
        )
        self.assertEqual(contact, ReportContact())
        self.assertEqual(contact.footer_notice(), _DEFAULT_NOTICE)

    def test_configured_notice(self) -> None:
        contact = report_contact(_FULL)
        self.assertEqual(
            contact.footer_notice(),
            f"© {_ORG}　{_TEAM}　开发建设及维护　联系电话：{_PHONE}",
        )
        self.assertEqual(contact.xlsx_line("  "), f"{_ORG}  {_TEAM}  {_PHONE}")
        self.assertEqual(contact.xlsx_line("    "), f"{_ORG}  {_TEAM}    {_PHONE}")

    def test_org_without_phone(self) -> None:
        contact = report_contact({"report": {"org_name": _ORG}})
        self.assertEqual(contact.footer_notice(), f"© {_ORG}　网络运维团队　开发建设及维护")
        self.assertEqual(contact.xlsx_line("  "), f"{_ORG}  网络运维团队")


class TestRenderers(unittest.TestCase):
    def test_html_and_markdown_footer(self) -> None:
        contact = report_contact(_FULL)
        html = render_html(_analysis(), contact=contact)
        md = render_markdown(_analysis(), contact=contact)
        notice = contact.footer_notice()
        self.assertIn(f"        {notice}\n", html)
        self.assertIn(f"- {notice}\n", md)

    def test_default_footer_without_contact(self) -> None:
        html = render_html(_analysis())
        md = render_markdown(_analysis())
        self.assertIn(_DEFAULT_NOTICE, html)
        self.assertIn(f"- {_DEFAULT_NOTICE}", md)
        self.assertNotIn("联系电话", html + md)


class TestWorkbookOwner(unittest.TestCase):
    def _write(self, contact: ReportContact | None) -> tuple[str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "registration.xlsx"
            write_registration_xlsx(
                path, [], day=date(2026, 1, 1), generated_at=datetime(2026, 1, 1, 4, 15),
                contact=contact,
            )
            ws = load_workbook(path).active
            assert ws is not None
            odd = ws.oddFooter
            assert odd is not None and odd.left is not None
            return str(ws["A2"].value), str(odd.left.text)

    def test_configured(self) -> None:
        sub, footer = self._write(report_contact(_FULL))
        self.assertEqual(sub, f"{_ORG}  {_TEAM}    {_PHONE}")
        self.assertEqual(footer, f"{_ORG}  {_TEAM}  {_PHONE}")

    def test_default(self) -> None:
        sub, footer = self._write(None)
        self.assertEqual(sub, "网络运维团队")
        self.assertEqual(footer, "网络运维团队")


class TestSettingsReportSection(unittest.TestCase):
    def _load(self, text: str) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.yaml"
            path.write_text(text, encoding="utf-8")
            return load_settings(path)

    def test_defaults_without_section(self) -> None:
        settings = self._load("ssh:\n  connect_timeout: 20\n")
        self.assertEqual(report_contact(settings).footer_notice(), _DEFAULT_NOTICE)

    def test_partial_section_merges_defaults(self) -> None:
        settings = self._load(f'report:\n  org_name: "{_ORG}"\n  contact_phone: "{_PHONE}"\n')
        self.assertEqual(
            report_contact(settings).footer_notice(),
            f"© {_ORG}　网络运维团队　开发建设及维护　联系电话：{_PHONE}",
        )

    def test_empty_section_keeps_defaults(self) -> None:
        settings = self._load("report:\n")
        self.assertEqual(report_contact(settings).footer_notice(), _DEFAULT_NOTICE)

    def test_unquoted_phone_rejected(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            self._load("report:\n  contact_phone: 1390000111\n")
        self.assertIn("report.contact_phone", str(ctx.exception))

    def test_section_must_be_mapping(self) -> None:
        with self.assertRaises(ConfigError):
            self._load("report: yes\n")


if __name__ == "__main__":
    unittest.main()
