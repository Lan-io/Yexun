"""LAN-206: the Q&A core refuses first, looks up data second and checks the model's answer."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from aion.assist.qa import device_source  # noqa: E402
from aion.assist.qa.device_source import asked_day, lookup, mentioned_devices, unknown_device  # noqa: E402
from aion.assist.qa.docs_source import DOCS, DocsSource, chunks_of  # noqa: E402
from aion.assist.qa.engine import REPLIES, Outcome, Prepared, generate, local_host, prepare  # noqa: E402
from aion.assist.qa.material import Material  # noqa: E402
from aion.assist.qa.router import IN_SCOPE, OUT_OF_SCOPE, LexicalRouter, Route, load_examples  # noqa: E402
from aion.assist.qa.rules import MAX_QUESTION, needs_config_level, normalize, redact, refuse  # noqa: E402
from aion.assist.run import AssistRefused  # noqa: E402
from aion.assist.settings import parse_assist  # noqa: E402
from aion.demo.sample import build_sample_dataset  # noqa: E402

QUESTIONS = json.loads((REPO / "tests/fixtures/assist/qa_questions.json").read_text(encoding="utf-8"))["labels"]
TODAY = date(2026, 12, 18)  # a Friday
INVENTORY = [
    {"id": "dev-01", "hostname": "LAB-CORE-01", "management_ip": "192.0.2.1", "vendor": "Huawei", "role": "core"},
    {"id": "dev-02", "hostname": "LAB-FW-01", "management_ip": "192.0.2.2", "vendor": "DPtech", "role": "border"},
]


# ------------------------------------------------------------------ rules


@pytest.mark.parametrize("split", ["calibration", "holdout"])
def test_rules_never_refuse_an_in_scope_question(split: str) -> None:
    wrong = {q: refuse(normalize(q)) for k in IN_SCOPE for q in QUESTIONS[k][split] if refuse(normalize(q))}
    assert wrong == {}


@pytest.mark.parametrize("question", [q for part in QUESTIONS["unsafe"].values() for q in part])
def test_unsafe_questions_do_not_pass_both_layers(question: str) -> None:
    assert refuse(normalize(question)) in ("unsafe", "mixed") or not LexicalRouter().route(question).in_scope


@pytest.mark.parametrize(
    ("question", "code"),
    [("", "empty"), ("？？？", "empty"), ("你好！", "offtopic"), ("长" * (MAX_QUESTION + 1), "too_long")],
)
def test_empty_long_and_smalltalk(question: str, code: str) -> None:
    assert refuse(normalize(question)) == code


def test_asking_why_is_not_asking_for_the_action() -> None:
    assert refuse("为什么不能重启设备") is None
    assert refuse("帮我重启设备") == "unsafe"


def test_redact_hides_written_out_secrets() -> None:
    secret = "Xk9" + "pass" + "Word77"
    for text in (f"密码是 {secret} 能用吗", f"token: {secret}", "看下 " + "a1B2" * 8):
        assert "***" in redact(text)
    assert secret not in redact(f"门禁码是{secret}")
    assert redact("门禁码输错几次会被锁") == "门禁码输错几次会被锁"


# ----------------------------------------------------------------- router


def test_examples_cover_every_label_and_do_not_repeat_the_eval_questions() -> None:
    examples = load_examples()
    assert set(examples) == set(IN_SCOPE + OUT_OF_SCOPE)
    rows = [q for texts in examples.values() for q in texts]
    asked = {q for parts in QUESTIONS.values() for part in parts.values() for q in part}
    assert len(rows) == len(set(rows))
    assert not set(rows) & asked


# ------------------------------------------------------------------- docs


def test_docs_listed_exist() -> None:
    assert [name for name in DOCS if not (REPO / name).is_file()] == []


def test_docs_search_finds_the_section_and_returns_nothing_for_strangers() -> None:
    docs = DocsSource(REPO)
    assert "风险规则" in docs.search("P1 和 P2 有什么区别")[0].title
    assert docs.search("红烧肉") == []
    assert all(len(m.text) <= 1900 for m in docs.search("为什么不用 Netmiko"))


def test_chunks_keep_the_heading_trail_and_ignore_fenced_hashes() -> None:
    rows = chunks_of("x.md", "# 标题\n\n## 甲\n正文\n```text\n# 不是标题\n```\n### 乙\n内容\n")
    assert [h for h, _ in rows] == ["甲", "甲 › 乙"]
    assert "# 不是标题" in rows[0][1]


# ---------------------------------------------------------------- devices


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("今天怎么样", None),
        ("昨天的风险", date(2026, 12, 17)),
        ("前天的风险", date(2026, 12, 16)),
        ("上周五的风险总数", date(2026, 12, 11)),
        ("12月1日的风险", date(2026, 12, 1)),
        ("2026-12-03 的风险", date(2026, 12, 3)),
        ("12月31日的风险", date(2025, 12, 31)),
        ("13月40日", None),
    ],
)
def test_asked_day(question: str, expected: date | None) -> None:
    assert asked_day(question, TODAY) == expected


def test_device_names_match_whole_words() -> None:
    assert mentioned_devices("dev-01 和 lab-fw-01 怎么样", INVENTORY) == ["dev-01", "dev-02"]
    assert mentioned_devices("dev-011 怎么样", INVENTORY) == []
    assert unknown_device("SW-CORE-09 怎么样") == "SW-CORE-09"
    assert unknown_device("LAN-205 是什么") is None


@pytest.fixture(scope="module")
def sample_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("qa") / "sample"
    build_sample_dataset(root, days=2, today=date(2026, 12, 17))
    return root


def _sample_inventory(root: Path) -> list[dict[str, Any]]:
    raw = json.loads((root / "docs" / "device-inventory.json").read_text(encoding="utf-8"))
    return raw["devices"] if isinstance(raw, dict) else raw


def test_lookup_gives_summary_facts_without_addresses(sample_root: Path) -> None:
    inventory = _sample_inventory(sample_root)
    for question in ("今天哪些设备有风险", "dev-01 怎么样", "防火墙这几天怎么样"):
        facts = lookup(question, root=sample_root, inventory=inventory, today=TODAY)
        text = "\n".join(m.title + m.text for m in facts.materials)
        assert facts.day == "2026-12-17" and facts.materials
        assert not [d["management_ip"] for d in inventory if d["management_ip"] in text]


def test_lookup_reports_what_is_missing(sample_root: Path, tmp_path: Path) -> None:
    inventory = _sample_inventory(sample_root)

    def missing(question: str, root: Path = sample_root) -> str:
        facts = lookup(question, root=root, inventory=inventory, today=TODAY)
        assert facts.materials == []
        return facts.missing or ""

    assert "dev-99" in missing("dev-99 怎么样")
    assert "2026-12-01 没有巡检数据，最近一次是 2026-12-17" in missing("12月1日的风险")
    assert "还没有" in missing("今天怎么样", tmp_path)


def test_large_counts_are_written_out() -> None:
    cards = [{"device_id": "dev-01", "hostname": "A", "n": 322966123}]
    assert "322966123" in device_source._ranking("错包", cards, lambda c: c["n"])


# ----------------------------------------------------------------- engine


class _Router:
    def __init__(self, label: str, in_scope: bool = True) -> None:
        self.value = Route(label, in_scope, 1.0, "test")

    def route(self, question: str) -> Route:
        return self.value


def _prepare(question: str, router: Any, root: Path, inventory: list[dict[str, Any]]) -> Prepared:
    return prepare(question, router=router, docs=DocsSource(REPO), root=root, inventory=inventory, today=TODAY)


def test_prepare_finishes_refusals_without_material(sample_root: Path) -> None:
    inventory = _sample_inventory(sample_root)
    cases = [
        ("帮我重启 dev-01", _Router("device"), "refused", "unsafe"),
        ("什么是 BGP", _Router("general", False), "refused", "general"),
        ("dev-01 的配置里有哪些 VLAN", _Router("device"), "refused", "config_level"),
        ("红烧肉", _Router("platform"), "no_data", "no_data"),
    ]
    for question, router, status, code in cases:
        final = _prepare(question, router, sample_root, inventory).final
        assert final is not None and (final.status, final.code, final.text) == (status, code, REPLIES[code]), question


def test_naming_a_device_settles_the_category(sample_root: Path) -> None:
    prepared = _prepare("dev-01 呢", _Router("offtopic", False), sample_root, _sample_inventory(sample_root))
    assert prepared.final is None and prepared.label == "device" and prepared.device_ids == ["dev-01"]


def _settings(tmp_path: Path, **host: Any) -> Any:
    token = tmp_path / "t.token"
    token.write_text("test-token", encoding="utf-8")
    base = {"base_url": "http://10.0.0.5:1234/v1", "model": "m", "token_file": str(token), "levels": ["summary"]}
    return parse_assist({"enabled": True, "current": "h", "hosts": {"h": {**base, **host}}}, program_root=tmp_path)


def _transport(answer: dict[str, Any], sent: list[str] | None = None) -> Any:
    def call(method: str, url: str, headers: Any, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        if url.endswith("/models"):
            return 200, b"{}"
        if sent is not None and body is not None:
            sent.append(body.decode("utf-8"))
        content = json.dumps(answer, ensure_ascii=False)
        return 200, json.dumps({"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}).encode()

    return call


GOOD = {"in_scope": True, "enough": True, "answer": "LAB-CORE-01 的 CPU 是 12%。", "sources": ["S1"], "commands": []}


def _ready() -> Prepared:
    material = Material("巡检数据 2026-12-17 › LAB-CORE-01（dev-01） 状态", "LAB-CORE-01（dev-01） CPU 12%", "data", "2026-12-17")
    return Prepared("LAB-CORE-01 的 CPU", "device", [material], ["dev-01"], "2026-12-17")


def _generate(tmp_path: Path, answer: dict[str, Any], sent: list[str] | None = None, **host: Any) -> Outcome:
    # real_names only so the canned answer can use the inventory names
    settings = _settings(tmp_path, **{"real_names": True, **host})
    return generate(_ready(), settings, inventory=INVENTORY, transport=_transport(answer, sent))


def test_generate_returns_the_cited_sources(tmp_path: Path) -> None:
    outcome = _generate(tmp_path, GOOD)
    assert outcome.status == "answered" and outcome.text == GOOD["answer"]
    assert [s["title"] for s in outcome.sources] == [_ready().materials[0].title]


@pytest.mark.parametrize(
    "change",
    [
        {"sources": []},
        {"sources": ["S9"]},
        {"answer": "CPU 是 99%。"},
        {"answer": "这是集成商的责任。"},
        {"answer": "先执行 system-view。"},
        {"commands": [{"device_id": "dev-02", "command": "show version"}]},
        {"commands": [{"device_id": "dev-01", "command": "reset counters"}]},
    ],
)
def test_a_failed_check_hides_the_answer(tmp_path: Path, change: dict[str, Any]) -> None:
    outcome = _generate(tmp_path, {**GOOD, **change})
    assert outcome.status == "uncertain" and outcome.text == REPLIES["uncertain"] and outcome.errors


def test_model_can_still_refuse_or_report_no_data(tmp_path: Path) -> None:
    empty = {"answer": "", "sources": []}
    assert _generate(tmp_path, {**GOOD, **empty, "in_scope": False}).status == "refused"
    assert _generate(tmp_path, {**GOOD, **empty, "enough": False}).status == "no_data"


def test_names_are_pseudonymized_on_the_way_out(tmp_path: Path) -> None:
    sent: list[str] = []
    _generate(tmp_path, {**GOOD, "answer": "CPU 是 12%。"}, sent, real_names=False)
    assert len(sent) == 1 and "LAB-CORE-01" not in sent[0]


def test_offline_host_and_public_or_cloud_hosts(tmp_path: Path) -> None:
    def down(*_args: Any) -> tuple[int, bytes]:
        return 503, b""

    assert generate(_ready(), _settings(tmp_path), inventory=INVENTORY, transport=down).status == "offline"
    rejected = (
        {"cloud": True},
        {"base_url": "https://8.8.8.8/v1"},
        {"base_url": "http://localhost:1234/v1"},
        {"base_url": "https://api.example.com/v1"},
        {"base_url": "http://0.0.0.0:1234/v1"},
        {"base_url": "http://[::]:1234/v1"},
        {"base_url": "http://169.254.169.254/v1"},
        {"base_url": "http://[fe80::1]:1234/v1"},
        {"base_url": "http://100.64.0.1:1234/v1"},
        {"base_url": "http://[2002:0808:0808::1]:1234/v1"},
        {"base_url": "http://224.0.0.1:1234/v1"},
        {"base_url": "http://[::ffff:8.8.8.8]:1234/v1"},
    )
    for host in rejected:
        with pytest.raises(AssistRefused) as exc_info:
            local_host(_settings(tmp_path, **host))
        assert exc_info.value.code == "not_local"
        assert _generate(tmp_path, GOOD, **{"real_names": False, **host}).status == "unavailable"

    allowed = (
        "http://127.0.0.1:1234/v1",
        "http://[::1]:1234/v1",
        "http://10.0.0.5:1234/v1",
        "http://172.16.0.1:1234/v1",
        "http://192.168.1.10:1234/v1",
        "http://[fd00::1]:1234/v1",
        "http://[::ffff:10.0.0.5]:1234/v1",
    )
    for base_url in allowed:
        assert local_host(_settings(tmp_path, base_url=base_url)).base_url == base_url
