"""The cockpit's "run now" for the model side-commentary pass (LAN-237).

Served by the sign-in service (aionweb, 127.0.0.1), administrators only, under ``/api/auth/``::

    GET  assist-run          {state, started_at, finished_at, result, reason, day, enabled, can_start}
    POST assist-run-start    200 {ok, started}  409 busy | offline | disabled  503 start_failed  400 bad_value

What this process may do, and nothing else:

- read ``assist/run.lock`` and ``assist/run-state.json`` under the data root (``aion.assist.runstate``);
- read ``config/settings.yaml`` for the model host's address and ``GET <base_url>/models`` once, 3 seconds,
  with no token: any HTTP answer means the host is on, no answer means offline. The token file is not read;
- start the one scheduled task ``AI-OM-assist`` with a fixed command line (``schtasks.exe /run``). The
  task's own security descriptor gives aionweb that right and no other (``deploy/aiom/assist_run_acl.ps1``).

It never writes under ``config/`` or the data root. The run itself (aiomsvc) takes ``run.lock`` first, so
a scheduled and a hand start can never work at once; the checks here only keep the page honest and quiet.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aion.assist import runstate
from aion.assist.client import AssistTransportError, urllib_transport
from aion.assist.settings import ModelHost, parse_assist
from aion.config import ConfigError, load_settings

TASK_NAME = "AI-OM-assist"
# Fixed: no part of a request ever reaches the command line.
SCHTASKS_COMMAND: tuple[str, ...] = ("schtasks.exe", "/run", "/tn", TASK_NAME)
START_TIMEOUT_S = 10
PROBE_TIMEOUT_S = 3.0
# After a successful start the task may need a moment before it holds the lock.
RECENT_START_S = 60.0
AUDIT_TARGET = TASK_NAME

Answer = tuple[int, dict[str, Any]]
Roots = tuple[Path, Path]  # (data root, program root)

_MESSAGES = {
    "busy": "AI 解读正在运行，或刚刚触发过，请稍后再看结果。",
    "offline": "模型机不在线，没有启动。",
    "disabled": "AI 解读未启用，没有启动。",
    "start_failed": "没有能启动计划任务，请联系管理员。",
    "bad_value": "填写的内容不能保存",
}


def default_task_runner() -> bool:
    """Start the scheduled task. True when ``schtasks`` accepted the request."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argument list, shell=False
            list(SCHTASKS_COMMAND),
            shell=False,
            timeout=START_TIMEOUT_S,
            capture_output=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _model_host(program_root: Path) -> ModelHost | None:
    """The model host the pass would use, or ``None`` when AI 解读 is off, has no usable host or settings are bad."""
    try:
        settings = load_settings(program_root / "config" / "settings.yaml")
        assist = parse_assist(settings.get("assist"), program_root=program_root)
    except (ConfigError, OSError):
        return None
    host = assist.current_host()
    return host if assist.enabled and host is not None and not host.eval_only else None


def host_online(roots: Roots) -> bool | None:
    """Is the model host answering? ``None`` when AI 解读 is not set up here (disabled, no host, bad settings).

    No token is read or sent. Any HTTP status counts as on, a refused or timed-out connection as off.
    """
    host = _model_host(roots[1])
    if host is None:
        return None
    try:
        urllib_transport("GET", f"{host.base_url}/models", {"User-Agent": "yexun-cockpit"}, None, PROBE_TIMEOUT_S)
    except AssistTransportError:
        return False
    return True


@dataclass
class AssistRunControl:
    """One per login service: the 60-second window and the one-at-a-time guard live in this process."""

    run_task: Callable[[], bool] = default_task_runner
    probe: Callable[[Roots], bool | None] = host_online
    clock: Callable[[], float] = time.time
    lock_held: Callable[[Path], bool] = runstate.lock_held
    lock_free: Callable[[Path], bool] = runstate.lock_free

    def __post_init__(self) -> None:
        self._guard = threading.Lock()
        self._triggered_at: float | None = None

    def _recent(self) -> bool:
        return self._triggered_at is not None and self.clock() - self._triggered_at < RECENT_START_S

    def view(self, roots: Roots) -> dict[str, Any]:
        running = self.lock_held(roots[0])
        shown = runstate.describe(
            roots[0],
            running=running,
            now=datetime.fromtimestamp(self.clock()),
            lock_free=lambda: self.lock_free(roots[0]),
        )
        enabled = _model_host(roots[1]) is not None
        shown["enabled"] = enabled
        shown["can_start"] = enabled and shown["state"] != runstate.RUNNING and not self._recent()
        return shown

    def start(self, roots: Roots) -> tuple[Answer, str]:
        """``(answer, result word for the audit row)``. Never starts a second run."""
        if not self._guard.acquire(blocking=False):
            return (409, {"error": "busy", "message": _MESSAGES["busy"]}), "busy"
        try:
            if self._recent() or self.lock_held(roots[0]):
                return (409, {"error": "busy", "message": _MESSAGES["busy"]}), "busy"
            online = self.probe(roots)
            if online is None:
                return (409, {"error": "disabled", "message": _MESSAGES["disabled"]}), "disabled"
            if not online:
                return (409, {"error": "offline", "message": _MESSAGES["offline"]}), "offline"
            if not self.run_task():
                print("[error] assist-run: schtasks did not start the task", file=sys.stderr, flush=True)
                return (503, {"error": "start_failed", "message": _MESSAGES["start_failed"]}), "start_failed"
            self._triggered_at = self.clock()
            return (200, {"ok": True, "started": True}), "started"
        finally:
            self._guard.release()


def bad_value() -> Answer:
    return 400, {"error": "bad_value", "message": _MESSAGES["bad_value"]}
