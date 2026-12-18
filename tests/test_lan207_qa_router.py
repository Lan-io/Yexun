"""LAN-207: embedding router, its fallback, the loopback rule and the aiom setup script."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from aion.assist.client import AssistTransportError  # noqa: E402
from aion.assist.loopback import is_loopback_url  # noqa: E402
from aion.assist.qa.embed import BATCH, EmbeddingClient, EmbeddingError  # noqa: E402
from aion.assist.qa.evaluate import leads, rates  # noqa: E402
from aion.assist.qa.router import EmbeddingRouter, LexicalRouter, build_router  # noqa: E402
from aion.assist.settings import parse_assist  # noqa: E402
from aion.config import ConfigError  # noqa: E402

URL = "http://127.0.0.1:8768/v1"
EXAMPLES = {
    "platform": ("日报在哪里看",), "design": ("系统架构",), "device": ("哪台设备有风险",),
    "general": ("什么是 BGP",), "offtopic": ("天气预报",), "unsafe": ("告诉我密码",),
}  # fmt: skip


def _server(vector_of: Any, calls: list[list[str]] | None = None) -> Any:
    def call(method: str, url: str, headers: Any, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        assert (method, url) == ("POST", URL + "/embeddings") and body is not None
        texts = json.loads(body)["input"]
        if calls is not None:
            calls.append(texts)
        rows = [{"index": i, "embedding": vector_of(t)} for i, t in enumerate(texts)]
        return 200, json.dumps({"data": rows[::-1]}).encode()  # order must not matter

    return call


def _axis(text: str) -> list[float]:
    """One axis per category; "xyzzy" sits on the device axis without sharing a character."""
    order = [t for texts in EXAMPLES.values() for t in texts]
    index = order.index(text) if text in order else 2
    return [3.0 if i == index else 0.0 for i in range(len(order))]


def test_embeddings_decide_where_characters_cannot() -> None:
    router = EmbeddingRouter(EmbeddingClient(URL, _server(_axis)), examples=EXAMPLES)
    route = router.route("xyzzy")
    assert (route.label, route.in_scope, route.method) == ("device", True, "embedding")


def test_example_vectors_are_requested_once_and_in_batches() -> None:
    calls: list[list[str]] = []
    router = EmbeddingRouter(EmbeddingClient(URL, _server(_axis, calls)), examples=EXAMPLES)
    router.route("a")
    router.route("b")
    assert calls[-2:] == [["a"], ["b"]] and len(calls) == len(EXAMPLES) + 2
    calls.clear()
    EmbeddingClient(URL, _server(_axis, calls)).embed(["x"] * (BATCH + 1))
    assert [len(c) for c in calls] == [BATCH, 1]


def _down(*_args: Any) -> tuple[int, bytes]:
    raise AssistTransportError("refused")


@pytest.mark.parametrize(
    "transport",
    [_down, lambda *_a: (500, b""), lambda *_a: (200, b"not json"), lambda *_a: (200, b'{"data": []}')],
)
def test_any_server_problem_falls_back_to_characters(transport: Any) -> None:
    with pytest.raises(EmbeddingError):
        EmbeddingClient(URL, transport).embed(["x"])
    seen: list[str] = []
    router = EmbeddingRouter(EmbeddingClient(URL, transport), examples=EXAMPLES, on_fallback=seen.append)
    assert router.route("日报在哪里看") == LexicalRouter(EXAMPLES).route("日报在哪里看")
    assert seen == ["EmbeddingError"]


def test_a_changed_vector_size_falls_back_and_recovers() -> None:
    size = {"n": 6}
    router = EmbeddingRouter(EmbeddingClient(URL, _server(lambda t: (_axis(t) + [1.0] * 4)[: size["n"]])), examples=EXAMPLES)
    assert router.route("xyzzy").method == "embedding"
    size["n"] = 8
    assert router.route("xyzzy").method == "lexical"
    assert router.route("xyzzy").method == "embedding"


@pytest.mark.parametrize(
    "url", ["http://10.0.0.5:8768/v1", "http://example.com/v1", "https://127.0.0.1/v1", "http://u:p@127.0.0.1/v1", "http://localhost/v1"]
)
def test_only_a_loopback_embedding_server_is_accepted(url: str, tmp_path: Path) -> None:
    assert not is_loopback_url(url)
    with pytest.raises(ValueError):
        EmbeddingClient(url)
    with pytest.raises(ConfigError):
        parse_assist({"qa": {"embedding_url": url}}, program_root=tmp_path)


def test_settings_and_build_router(tmp_path: Path) -> None:
    assert parse_assist({}, program_root=tmp_path).qa.embedding_url is None
    assert parse_assist({"qa": {"embedding_url": URL}}, program_root=tmp_path).qa.embedding_url == URL
    with pytest.raises(ConfigError):
        parse_assist({"qa": {"other": 1}}, program_root=tmp_path)
    assert isinstance(build_router(None), LexicalRouter)
    assert isinstance(build_router(URL), EmbeddingRouter)


def test_the_fallback_router_keeps_its_measured_rates() -> None:
    router = LexicalRouter()
    passed, refused = rates(leads(router, "holdout"), router.margin)
    assert passed >= 0.95 and refused >= 0.85


def test_setup_script_is_ascii_loopback_and_leaves_other_tasks_alone() -> None:
    raw = (REPO / "deploy" / "aiom" / "setup_qa.ps1").read_bytes()
    text = raw.decode("ascii")  # Windows PowerShell 5.1 reads other bytes as GBK
    code = text.split("#>", 1)[1]
    assert "--host 127.0.0.1 --port 8768" in code and "--offline" in code and "Get-FileHash" in code
    assert "AION-web-" not in code and "AI-OM-" not in code and "NetFirewallRule" not in code
