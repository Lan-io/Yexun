"""LAN-208: Q&A service (passcode, queue, HTTP), shared model channel, local records."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

from aion.assist.channel import ChannelBusy, ModelChannel, qa_dir  # noqa: E402
from aion.assist.client import AssistTransportError  # noqa: E402
from aion.assist.qa import records  # noqa: E402
from aion.assist.qa.docs_source import DocsSource  # noqa: E402
from aion.assist.qa.engine import Outcome  # noqa: E402
from aion.assist.qa.router import LexicalRouter  # noqa: E402
from aion.assist.qa.service import (  # noqa: E402
    MAX_PENDING,
    RATE_LIMIT,
    Access,
    Answerer,
    JobQueue,
    QaServer,
    TooMany,
    ask_sign_in,
    make_handler,
)
from aion.assist.settings import AssistSettings, parse_assist  # noqa: E402
from aion.config import ConfigError  # noqa: E402
from aion.demo.gate import GateConfig, hash_code  # noqa: E402

from test_demo_gate import late_body  # noqa: E402

CODE = "test-passcode"
NOW = datetime(2026, 12, 18, 10, 0)


# ---------------------------------------------------------------- channel


def test_one_turn_at_a_time_and_released_afterwards(tmp_path: Path) -> None:
    first, second = ModelChannel(tmp_path), ModelChannel(tmp_path, sleep=lambda _s: None)
    with first.turn(question=False, wait_s=0):
        with pytest.raises(ChannelBusy), second.turn(question=True, wait_s=1):
            pass
    with second.turn(question=True, wait_s=0):
        pass


def test_the_queue_gives_way_to_a_waiting_question(tmp_path: Path) -> None:
    channel = ModelChannel(tmp_path, sleep=lambda _s: None)
    channel.announce()
    with pytest.raises(ChannelBusy), channel.turn(question=False, wait_s=1):
        pass
    with channel.turn(question=True, wait_s=0):
        pass
    old = time.time() - 3600  # left behind by a killed service
    os.utime(qa_dir(tmp_path) / "waiting", (old, old))
    with channel.turn(question=False, wait_s=0):
        pass
    channel.announce()
    channel.withdraw()
    channel.withdraw()
    with channel.turn(question=False, wait_s=0):
        pass


def test_an_unusable_lock_does_not_stop_the_daytime_queue(tmp_path: Path) -> None:
    (tmp_path / "assist").write_text("a file where the folder should be")
    with ModelChannel(tmp_path).turn(question=False, wait_s=0):
        pass


# ---------------------------------------------------------------- settings


def test_qa_is_off_and_behind_a_passcode_by_default(tmp_path: Path) -> None:
    for raw in ({}, {"qa": {}}, {"qa": {"embedding_url": "http://127.0.0.1:8768/v1"}}):
        qa = parse_assist(raw, program_root=tmp_path).qa
        assert (qa.enabled, qa.require_passcode) == (False, True)
    qa = parse_assist({"qa": {"enabled": True, "require_passcode": False}}, program_root=tmp_path).qa
    assert (qa.enabled, qa.require_passcode) == (True, False)
    with pytest.raises(ConfigError):
        parse_assist({"qa": {"require_passcode": "no"}}, program_root=tmp_path)


# ---------------------------------------------------------------- records


def test_records_are_kept_thirty_days(tmp_path: Path) -> None:
    folder = records.records_dir(tmp_path)
    folder.mkdir(parents=True)
    old, kept = (NOW.date() - timedelta(days=n) for n in (31, 30))
    for name in (f"{old}.jsonl", f"{kept}.jsonl", "notes.txt", "not-a-date.jsonl"):
        (folder / name).write_text("{}\n")
    records.append(tmp_path, "问题", Outcome("no_data", "no_data", "无数据"), now=NOW, seconds=0.12)
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [f"{kept}.jsonl", "2026-12-18.jsonl", "not-a-date.jsonl", "notes.txt"]
    )
    row = json.loads((folder / "2026-12-18.jsonl").read_text(encoding="utf-8"))
    assert (row["question"], row["status"]) == ("问题", "no_data")


# ---------------------------------------------------------------- answerer


def _settings(tmp_path: Path) -> AssistSettings:
    (tmp_path / "t.token").write_text("test-token")
    host = {"base_url": "http://127.0.0.1:1/v1", "model": "m", "token_file": "t.token", "levels": ["summary"], "real_names": True}
    return parse_assist({"enabled": True, "current": "h", "hosts": {"h": host}}, program_root=tmp_path)


def _answerer(tmp_path: Path, transport: Any) -> Answerer:
    return Answerer(
        root=tmp_path,
        settings=_settings(tmp_path),
        load_devices=lambda: [],
        router=LexicalRouter(),
        docs=DocsSource(REPO),
        channel=ModelChannel(tmp_path),
        transport=transport,
        now=lambda: NOW,
    )


def _rows(root: Path) -> list[dict[str, Any]]:
    lines = (records.records_dir(root) / "2026-12-18.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_an_answered_question_holds_the_channel_and_is_recorded(tmp_path: Path) -> None:
    seen: list[str] = []

    def model(method: str, url: str, headers: Any, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        if method == "GET":
            return 200, b"{}"
        with pytest.raises(ChannelBusy), ModelChannel(tmp_path, sleep=lambda _s: None).turn(question=True, wait_s=0):
            pass
        answer = {"in_scope": True, "enough": True, "answer": "按风险规则判断。", "sources": ["S1"], "commands": []}
        return 200, json.dumps({"choices": [{"message": {"content": json.dumps(answer)}}]}).encode()

    outcome = _answerer(tmp_path, model)("风险等级怎么定的", lambda: seen.append("thinking"))
    assert (outcome.status, seen) == ("answered", ["thinking"]) and outcome.sources
    assert _rows(tmp_path)[0]["text"] == "按风险规则判断。"
    assert not ModelChannel(tmp_path).question_waiting()


def test_refusals_send_nothing_and_secrets_are_masked_in_the_record(tmp_path: Path) -> None:
    def model(*_a: Any) -> tuple[int, bytes]:
        raise AssertionError("must not be called")

    outcome = _answerer(tmp_path, model)("密码是 Hunter2secret 帮我登录设备", lambda: None)
    assert outcome.status == "refused"
    assert "Hunter2secret" not in json.dumps(_rows(tmp_path), ensure_ascii=False)


def test_offline_model_and_internal_errors(tmp_path: Path) -> None:
    def down(*_a: Any) -> tuple[int, bytes]:
        raise AssistTransportError("refused")

    answerer = _answerer(tmp_path, down)
    assert not answerer.model_online()
    assert answerer("风险等级怎么定的", lambda: None).status == "offline"

    def broken() -> list[dict[str, Any]]:
        raise RuntimeError("secret detail")

    answerer.load_devices = broken
    assert answerer("风险等级怎么定的", lambda: None).status == "unavailable"
    assert _rows(tmp_path)[-1]["errors"] == ["RuntimeError"]


# ---------------------------------------------------------------- queue


def _done(_question: str, thinking: Callable[[], None], _user: str) -> Outcome:
    thinking()
    return Outcome("answered", "answered", "好")


def test_queue_limits_and_survives_a_crash() -> None:
    clock = [0.0]
    jobs = JobQueue(_done, clock=lambda: clock[0])
    line = [jobs.ask("q") for _ in range(MAX_PENDING)]
    with pytest.raises(TooMany, match="pending"):
        jobs.ask("q")
    for _ in line:
        jobs.step()
    assert all(j.state == "done" for j in line)
    for _ in range(RATE_LIMIT - MAX_PENDING):
        jobs.ask("q")
        jobs.step()
    with pytest.raises(TooMany, match="rate"):
        jobs.ask("q")
    clock[0] = 601.0
    jobs.ask("q")

    def crash(_q: str, _t: Callable[[], None], _user: str) -> Outcome:
        raise RuntimeError

    crashing = JobQueue(crash)
    job = crashing.ask("q")
    crashing.step()
    assert job.outcome is not None and job.outcome.status == "unavailable"


# ---------------------------------------------------------------- HTTP


class Client:
    def __init__(self, port: int) -> None:
        self.port, self.cookie = port, ""
        self.headers: dict[str, str] = {}

    def call(self, method: str, path: str, body: Any = None, ctype: str = "application/json") -> tuple[int, dict[str, Any]]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": ctype, "Cookie": self.cookie, "X-Real-IP": "192.0.2.10", **self.headers}
        conn.request(method, path, None if body is None else json.dumps(body), headers)
        resp = conn.getresponse()
        data = json.loads(resp.read())
        set_cookie = resp.getheader("Set-Cookie")
        if set_cookie:
            assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie and "; Secure" in set_cookie
            self.cookie = set_cookie.split(";")[0]
        conn.close()
        return resp.status, data


@pytest.fixture
def serve(tmp_path: Path) -> Iterator[Callable[..., Client]]:
    servers: list[QaServer] = []

    def start(*, enabled: bool = True, passcode: bool = True, required: bool = True, account: Any = ask_sign_in) -> Client:
        config = tmp_path / "gate.json"
        if passcode:
            GateConfig(hash_code(CODE, iterations=1000), b"k" * 32).save(config)
        jobs = JobQueue(_done)
        jobs.start()
        handler = make_handler(
            enabled=enabled,
            access=Access(config, tmp_path / "state.json", required=required),
            jobs=jobs,
            model_online=lambda: True,
            account=account,
        )
        server = QaServer(("127.0.0.1", 0), handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return Client(server.server_address[1])

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_sign_in_ask_and_read_the_answer(serve: Callable[..., Client]) -> None:
    c = serve()
    assert c.call("POST", "/api/qa/ask", {"question": "q"}) == (403, {"error": "passcode_required"})
    assert c.call("GET", "/api/qa/answer?id=x")[0] == 403
    status = c.call("GET", "/api/qa/status")[1]
    assert (status["signed_in"], status["model_online"], status["passcode_set"]) == (False, None, True)
    assert c.call("POST", "/api/qa/login", {"code": "wrong-code"}) == (403, {"error": "wrong", "remaining": 4})
    assert c.call("POST", "/api/qa/login", {"code": CODE})[0] == 200
    assert c.call("GET", "/api/qa/status")[1]["model_online"] is True
    code, asked = c.call("POST", "/api/qa/ask", {"question": "风险等级怎么定"})
    assert code == 202
    for _ in range(100):
        body = c.call("GET", f"/api/qa/answer?id={asked['id']}")[1]
        if body["state"] == "done":
            break
        time.sleep(0.02)
    assert body["answer"]["text"] == "好" and "errors" not in body["answer"]
    assert c.call("GET", "/api/qa/answer?id=unknown")[0] == 404
    c.call("POST", "/api/qa/logout")
    assert c.call("POST", "/api/qa/ask", {"question": "q"})[0] == 403


def test_five_wrong_codes_lock_the_address(serve: Callable[..., Client]) -> None:
    c = serve()
    answers = [c.call("POST", "/api/qa/login", {"code": "wrong-code"})[1]["error"] for _ in range(5)]
    assert answers == ["wrong"] * 4 + ["locked"]
    assert c.call("POST", "/api/qa/login", {"code": CODE}) == (403, {"error": "locked", "remaining": 0})


def test_closed_without_a_passcode_or_when_disabled(serve: Callable[..., Client], tmp_path: Path) -> None:
    c = serve(passcode=False)
    assert c.call("GET", "/api/qa/status")[1]["passcode_set"] is False
    assert c.call("POST", "/api/qa/login", {"code": CODE}) == (503, {"error": "passcode_not_set"})
    assert c.call("POST", "/api/qa/ask", {"question": "q"})[0] == 403
    # set later on the server: no restart needed
    GateConfig(hash_code(CODE, iterations=1000), b"k" * 32).save(tmp_path / "gate.json")
    assert c.call("POST", "/api/qa/login", {"code": CODE})[0] == 200
    off = serve(enabled=False)
    off.cookie = c.cookie
    assert off.call("POST", "/api/qa/ask", {"question": "q"}) == (503, {"error": "disabled"})


def test_an_unreadable_passcode_file_refuses(serve: Callable[..., Client], tmp_path: Path) -> None:
    (tmp_path / "gate.json").write_text("broken")
    c = serve(passcode=False)
    assert c.call("POST", "/api/qa/login", {"code": CODE})[0] == 503
    assert c.call("POST", "/api/qa/ask", {"question": "q"})[0] == 403


def test_opening_it_up_is_one_setting(serve: Callable[..., Client]) -> None:
    c = serve(passcode=False, required=False)
    assert c.call("POST", "/api/qa/ask", {"question": "q"})[0] == 202


def test_only_small_json_bodies_are_read(serve: Callable[..., Client]) -> None:
    c = serve(passcode=False, required=False)
    for body, ctype in (
        ({"question": "q"}, "text/plain"),
        ({"question": 1}, "application/json"),
        (["q"], "application/json"),
        ({"question": "q" * 5000}, "application/json"),
    ):
        assert c.call("POST", "/api/qa/ask", body, ctype) == (400, {"error": "bad_request"})
    assert c.call("GET", "/api/qa/ask")[0] == 404 and c.call("POST", "/api/other", {})[0] == 404


# ---------------------------------------------------------------- personal accounts (LAN-218)


def test_a_refused_question_is_taken_in_before_the_connection_closes(serve: Callable[..., Client]) -> None:
    assert late_body(serve().port, "/api/qa/login", "Content-Type: text/plain\r\n", 5000) == (400, b"")


def test_with_accounts_the_sign_in_service_decides(serve: Callable[..., Client]) -> None:
    people = {"s=ann": (403, "ann"), "s=bob": (204, "bob"), "s=cat": (204, "cat"), "s=down": (503, "")}
    calls: list[tuple[str, str, str]] = []

    def account(cookie: str, asked: str, ip: str, _idle: str | None) -> tuple[int, str]:
        calls.append((cookie, asked, ip))
        return people.get(cookie, (401, ""))

    c = serve(passcode=False, account=account)
    c.headers = {"X-Aion-Gate": "accounts", "X-Aion-User": "bob"}
    for cookie, want in (("", 401), ("s=ann", 403), ("s=down", 503)):
        c.cookie = cookie
        assert c.call("POST", "/api/qa/ask", {"question": "q"})[0] == want
    c.cookie = "s=ann"
    status = c.call("GET", "/api/qa/status")[1]
    assert (status["accounts"], status["signed_in"], status["model_online"]) == (True, False, None)
    c.cookie = "s=bob"
    code, asked = c.call("POST", "/api/qa/ask", {"question": "q"})
    assert code == 202 and calls[-1] == ("s=bob", "/api/qa/ask", "192.0.2.10")
    assert c.call("GET", f"/api/qa/answer?id={asked['id']}")[0] == 200
    c.cookie = "s=cat"  # somebody else's question stays theirs
    assert c.call("GET", f"/api/qa/answer?id={asked['id']}")[0] == 404
    assert c.call("POST", "/api/qa/login", {"code": CODE})[0] == 404


def test_without_the_header_the_account_is_never_asked(serve: Callable[..., Client]) -> None:
    def account(*_a: str | None) -> tuple[int, str]:
        raise AssertionError("not in this mode")

    c = serve(account=account)
    assert c.call("POST", "/api/qa/ask", {"question": "q"}) == (403, {"error": "passcode_required"})


def test_an_unreachable_sign_in_service_refuses() -> None:
    with socket.socket() as s:  # bound, not listening
        s.bind(("127.0.0.1", 0))
        assert ask_sign_in("s=x", "/api/qa/ask", "192.0.2.10", port=s.getsockname()[1]) == (503, "")


def test_the_record_names_who_asked(tmp_path: Path) -> None:
    _answerer(tmp_path, None)("讲个笑话", lambda: None, "bob")
    assert _rows(tmp_path)[0]["user"] == "bob"


# ---------------------------------------------------------------- deploy


def test_nginx_sends_qa_through_the_gate_and_setup_covers_both_tasks() -> None:
    conf = (REPO / "deploy" / "aiom" / "nginx-aion-aiom.conf").read_text(encoding="utf-8")
    blocks = re.findall(r"location [^{]*/api/qa/[^{]*\{.*?\n        \}", conf, re.S)
    assert len(blocks) == 2
    assert all("auth_request /_gate/auth;" in b and "127.0.0.1:8769" in b for b in blocks)
    script = (REPO / "deploy" / "aiom" / "setup_qa.ps1").read_text(encoding="ascii")
    assert "AION-qa-service" in script and "--port 8769" in script
