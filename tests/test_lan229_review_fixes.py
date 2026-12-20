"""LAN-229: three small bugs from the 2026-12-19 code review (PR #249: H1, M3, L9).

- Q&A dates: 「一周一共」「这一周三台」 are a number of weeks, not Monday or Wednesday.
- Q&A redaction: 「密码改成 X」「密码设为 X」 and ``community read X`` hide the value.
- Sign-in: a damaged stored hash is a refusal, never an exception that drops the connection.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from unittest import mock

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from aion.assist.qa.device_source import asked_day  # noqa: E402
from aion.assist.qa.rules import redact  # noqa: E402
from aion.auth import passwords  # noqa: E402

SATURDAY = date(2026, 12, 19)
SECRET = "Abc" + "12345x"


@pytest.mark.parametrize(
    "question",
    [
        "最近一周一共出现过几次风险",
        "过去这一周三台核心的 CPU 怎么样",
        "这一周天气",
        "两周三次",
        "每周一都巡检吗",
        "半周一次",
        "近1周一共几次",
        "这一星期五台设备",
    ],
)
def test_a_count_of_weeks_is_not_a_weekday(question: str) -> None:
    assert asked_day(question, SATURDAY) is None


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("周三有什么变化", date(2026, 12, 16)),
        ("上周一的风险", date(2026, 12, 7)),
        ("这个星期五", date(2026, 12, 18)),
        ("上上周日", date(2026, 12, 6)),
        ("查一下周二", date(2026, 12, 15)),
    ],
)
def test_weekdays_still_work(question: str, expected: date) -> None:
    assert asked_day(question, SATURDAY) == expected


@pytest.mark.parametrize(
    "text",
    [
        f"密码改成 {SECRET}",
        f"密码设为{SECRET}",
        f"口令设置为 {SECRET} 了",
        f"把密码换成 {SECRET}",
        f"snmp-agent community read {SECRET}",
        f"snmp-agent community write simple {SECRET}",
        f"community read cipher {SECRET}",
    ],
)
def test_written_out_secrets_are_hidden(text: str) -> None:
    out = redact(text)
    assert SECRET not in out and "***" in out


@pytest.mark.parametrize("text", ["community read 怎么配", "密码改成什么好", "门禁码输错几次会被锁", "community read 和 write 有什么区别"])
def test_questions_without_a_value_stay_as_asked(text: str) -> None:
    assert redact(text) == text


class TestDamagedHash:
    @pytest.fixture(autouse=True)
    def cheap(self) -> object:
        with mock.patch.multiple(passwords, _N=16, _P=1):
            yield

    def _fields(self) -> list[str]:
        return passwords.hash_password("Correct-Horse-9").split("$")

    def test_good_hash_still_opens(self) -> None:
        assert passwords.verify_password("Correct-Horse-9", "$".join(self._fields()))

    @pytest.mark.parametrize("cost", ["-16", str(2**70)])
    def test_negative_or_huge_cost_is_refused(self, cost: str) -> None:
        scheme, _n, r, p, salt, digest = self._fields()
        assert passwords.verify_password("Correct-Horse-9", "$".join((scheme, cost, r, p, salt, digest))) is False
        assert passwords.verify_password("Correct-Horse-9", "$".join((scheme, "16", cost, p, salt, digest))) is False

    def test_non_ascii_digest_is_refused(self) -> None:
        stored = "$".join(self._fields())
        assert passwords.verify_password("Correct-Horse-9", stored[:-1] + "é") is False
