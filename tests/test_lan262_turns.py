"""LAN-262: several pages at once, slow clients and downloads on the read-only API."""

from __future__ import annotations

import http.client
import json
import socket
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for folder in (REPO / "src", REPO / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from test_cockpit_deck import DAY, _tree  # noqa: E402  # pyright: ignore[reportPrivateUsage]

from aion.cockpit import api  # noqa: E402
from aion.cockpit.index import rebuild_index  # noqa: E402
from aion.cockpit.turns import Turns  # noqa: E402

WAIT = 10


def _threads(count: int, work: Callable[[int], object]) -> list[threading.Thread]:
    threads = [threading.Thread(target=work, args=(n,), daemon=True) for n in range(count)]
    for thread in threads:
        thread.start()
    return threads


def _until(true: Callable[[], bool]) -> None:
    end = time.monotonic() + WAIT
    while not true():
        assert time.monotonic() < end
        time.sleep(0.002)


# ---------------------------------------------------------------- turns


def test_one_at_a_time_and_everybody_gets_their_own_answer() -> None:
    turns: Turns[int] = Turns(patience_s=WAIT)
    running, most, answers = 0, 0, {}

    def work(n: int) -> int:
        nonlocal running, most
        running += 1
        most = max(most, running)
        time.sleep(0.003)
        running -= 1
        return n * n

    for thread in _threads(20, lambda n: answers.setdefault(n, turns.run(n, lambda: work(n)))):
        thread.join(WAIT)
    assert answers == {n: n * n for n in range(20)} and most == 1


@pytest.mark.parametrize("patience", [0.15, WAIT], ids=["a line longer than the patience", "a patient line"])
def test_first_come_first_served_while_others_keep_coming(patience: float) -> None:
    """With always somebody asking, the one who had waited longest used to wait until all the others had stopped."""
    turns: Turns[None] = Turns(patience_s=patience)
    people, seconds, rounds = 8, 0.05, 6
    waits: list[list[float]] = [[] for _ in range(people)]
    end = time.monotonic() + people * seconds * rounds

    def work() -> None:
        until = time.perf_counter() + seconds
        while time.perf_counter() < until:  # as real work does: it keeps the interpreter, so whoever is woken comes late
            pass

    def keep_asking(n: int) -> None:
        while (asked := time.monotonic()) < end:
            turns.run((n, len(waits[n])), work)
            waits[n].append(time.monotonic() - asked)

    for thread in _threads(people, keep_asking):
        thread.join(WAIT)
    counts = sorted(map(len, waits))
    assert counts[0] >= counts[-1] - 2 and counts[0] >= 2, counts
    typical = sorted(wait for mine in waits for wait in mine)[sum(counts) // 2]
    assert max(map(max, waits)) < 2.5 * typical, waits


def test_the_same_question_is_shared_only_before_its_work_begins() -> None:
    turns: Turns[int] = Turns(patience_s=WAIT)
    begun, go, answers, count = threading.Event(), threading.Event(), [], 0

    def work() -> int:
        nonlocal count
        count += 1
        mine = count
        begun.set()
        assert go.wait(WAIT)
        return mine

    first = _threads(1, lambda _: answers.append(("first", turns.run("a", work))))
    assert begun.wait(WAIT)
    # The first one may already have read the old file, so these five wait for the next answer and share it.
    later = _threads(5, lambda _: answers.append(("later", turns.run("a", work))))
    _until(lambda: "a" in turns._waiting)  # pyright: ignore[reportPrivateUsage]
    time.sleep(0.05)
    go.set()
    for thread in first + later:
        thread.join(WAIT)
    assert sorted(answers) == [("first", 1), *[("later", 2)] * 5] and count == 2


def test_an_error_reaches_all_who_waited_and_blocks_nobody_after() -> None:
    turns: Turns[int] = Turns(patience_s=WAIT)
    begun, go, seen = threading.Event(), threading.Event(), []

    def hold() -> int:
        begun.set()
        assert go.wait(WAIT)
        return 0

    def fail() -> int:
        raise OSError("disk")

    def ask(_: int) -> None:
        try:
            turns.run("b", fail)
        except OSError as exc:
            seen.append(str(exc))

    first = _threads(1, lambda _: turns.run("a", hold))
    assert begun.wait(WAIT)
    others = _threads(3, ask)
    _until(lambda: "b" in turns._waiting)  # pyright: ignore[reportPrivateUsage]
    go.set()
    for thread in first + others:
        thread.join(WAIT)
    assert seen == ["disk"] * 3
    assert turns.run("b", lambda: 7) == 7


def test_work_that_takes_too_long_does_not_hold_the_others() -> None:
    turns: Turns[str] = Turns(patience_s=0.05)
    begun, go, order = threading.Event(), threading.Event(), []

    def hold() -> str:
        begun.set()
        assert go.wait(WAIT)
        return "slow"

    slow = _threads(1, lambda _: order.append(turns.run("slow", hold)))
    assert begun.wait(WAIT)
    for thread in _threads(4, lambda n: order.append(turns.run(n, lambda: "quick"))):
        thread.join(WAIT)
    assert order == ["quick"] * 4
    go.set()
    slow[0].join(WAIT)
    assert order[-1] == "slow" and turns.run("next", lambda: "next") == "next"


# ---------------------------------------------------------------- the service


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[int, Path]]:
    _tree(tmp_path)
    rebuild_index(tmp_path, day=date.fromisoformat(DAY))
    server = api.serve(tmp_path, port=0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    yield server.server_address[1], tmp_path
    server.shutdown()
    server.server_close()
    thread.join(WAIT)


def _get(port: int, path: str) -> bytes:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=WAIT)
    try:
        conn.request("GET", path)
        answer = conn.getresponse()
        body = answer.read()
        assert answer.status == 200, (path, answer.status)
        return body
    finally:
        conn.close()


def test_what_the_batch_wrote_is_in_the_very_next_answer(served: tuple[int, Path]) -> None:
    port, root = served
    path = root / "reports" / DAY / "analysis.json"
    analysis = json.loads(path.read_text(encoding="utf-8"))
    for rate in (10, 20, 30, 40):
        analysis["healthy_rate"] = rate
        path.write_text(json.dumps(analysis), encoding="utf-8")
        assert json.loads(_get(port, f"/api/fleet?date={DAY}"))["analysis"]["healthy_rate"] == rate


def test_slow_and_vanished_clients_hold_nobody_up(served: tuple[int, Path], capfd: pytest.CaptureFixture[str]) -> None:
    port, root = served
    big = root / "reports" / DAY / "registration.xlsx"
    big.write_bytes(b"x" * 8_000_000)
    clients: list[socket.socket] = []
    for request in (b"", b"GET /api/fl", f"GET /export/registration.xlsx?date={DAY} HTTP/1.0\r\n\r\n".encode()) * 8:
        client = socket.create_connection(("127.0.0.1", port), timeout=WAIT)
        client.sendall(request)  # says nothing, stops in the middle, or takes nothing of what it asked for
        clients.append(client)
    begun = time.monotonic()
    for path in ("/api/days", f"/api/fleet?date={DAY}", f"/api/timeline?date={DAY}&days=30"):
        json.loads(_get(port, path))
    assert time.monotonic() - begun < 5
    for client in clients:
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
        client.close()
    json.loads(_get(port, "/api/days"))
    time.sleep(0.2)
    assert "Traceback" not in capfd.readouterr().err  # a closed page is no error


def test_the_service_gives_threads_back_and_takes_many_at_once() -> None:
    handler = api.make_handler(REPO)
    assert handler.timeout == api.READ_TIMEOUT_S <= 60 <= api.WRITE_TIMEOUT_S
    assert api.CockpitServer.request_queue_size >= 100 and api.CockpitServer.daemon_threads
