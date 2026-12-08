"""Owner notice for the daily report footer and registration workbook.

The organisation name and contact phone live in the gitignored ``config/settings.yaml``
(``report`` section), not in the public repo. Without them the notice shows only the
neutral team name and no phone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_TEAM_NAME = "网络运维团队"


@dataclass(frozen=True)
class ReportContact:
    org_name: str = ""
    team_name: str = DEFAULT_TEAM_NAME
    contact_phone: str = ""

    def _names(self, sep: str) -> str:
        parts = [p for p in (self.org_name, self.team_name) if p]
        return sep.join(parts) if parts else DEFAULT_TEAM_NAME

    def footer_notice(self) -> str:
        """One-line notice for the HTML / Markdown report footer."""
        text = f"© {self._names('　')}　开发建设及维护"
        if self.contact_phone:
            text += f"　联系电话：{self.contact_phone}"
        return text

    def xlsx_line(self, gap: str) -> str:
        """Owner line for the workbook; ``gap`` separates the names from the phone."""
        names = self._names("  ")
        return f"{names}{gap}{self.contact_phone}" if self.contact_phone else names


def report_contact(settings: Mapping[str, Any] | None) -> ReportContact:
    """Read ``settings["report"]``; missing or blank fields fall back to the neutral default."""
    section = (settings or {}).get("report")
    if not isinstance(section, Mapping):
        return ReportContact()

    def text(key: str, default: str = "") -> str:
        raw = section.get(key)
        value = raw.strip() if isinstance(raw, str) else ""
        return value or default

    return ReportContact(
        org_name=text("org_name"),
        team_name=text("team_name", DEFAULT_TEAM_NAME),
        contact_phone=text("contact_phone"),
    )
