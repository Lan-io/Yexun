"""Run one use case end to end, with every gate in order (LAN-190).

Order: enabled -> current host -> data level accepted -> no unmasked cipher in the input
-> pseudonymize + leak scan (hosts without ``real_names``) -> probe -> chat -> restore real
names -> schema check -> fact check. A refusal before ``chat`` sends nothing. The result
always carries provenance; a failed check keeps no answer text.

Nothing here schedules, queues or touches the cockpit (LAN-191 / LAN-192).
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from aion.analysis.backup_continuity import mask_ciphers
from aion.assist.check import fact_errors, schema_errors
from aion.assist.client import AssistTransportError, ChatClient, Transport, urllib_transport
from aion.assist.pseudonym import Pseudonymizer
from aion.assist.settings import AssistSettings, DataLevel, ModelHost
from aion.config import ConfigError

RESULT_SCHEMA_VERSION = 1


class AssistRefused(Exception):
    """A gate refused before anything was sent. ``code`` is stable for logs and the cockpit."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class UseCase:
    name: str  # e.g. "briefing"
    level: DataLevel
    prompt_version: str  # bump on every prompt or schema change
    system_prompt: str
    answer_schema: dict[str, Any]
    max_tokens: int = 2048
    temperature: float = 0.2
    # LAN-290: optional temperatures tried on retries after ``answer cut off at max_tokens``
    # (index 0 for the first retry, index 1 for the second). Empty leaves retries unchanged.
    cutoff_retry_temperatures: tuple[float, ...] = ()
    # LAN-193: use-case checks after the common ones (errors → failed), and a step that
    # adds program-side data (never model text) to a checked answer before it is kept.
    extra_check: Callable[[dict[str, Any], Any], list[str]] | None = None
    annotate: Callable[[dict[str, Any], Any], dict[str, Any]] | None = None


@dataclass
class AssistResult:
    status: str  # "ok" | "failed"
    use_case: str
    provenance: dict[str, Any]
    answer: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": RESULT_SCHEMA_VERSION,
            "status": self.status,
            "use_case": self.use_case,
            "label": "AI 解读 · 仅供参考",
            "provenance": self.provenance,
            "answer": self.answer,
            "errors": self.errors,
        }


def input_hash(use_case: UseCase, model_input: Any) -> str:
    """Hash of the real (pre-pseudonym) input plus prompt version: the dedup key."""
    blob = json.dumps(
        {"use_case": use_case.name, "prompt": use_case.prompt_version, "input": model_input},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def gate(settings: AssistSettings, use_case: UseCase, *, evaluation: bool = False) -> ModelHost:
    """Host for ``use_case`` or ``AssistRefused``. Sends nothing.

    ``evaluation`` is set only by ``aion.assist.evaluate`` (sample / demo roots); an
    ``eval_only`` host is refused everywhere else (LAN-195).
    """
    if not settings.enabled:
        raise AssistRefused("disabled")
    host = settings.current_host()
    if host is None:
        raise AssistRefused("no_host")
    if host.eval_only and not evaluation:
        raise AssistRefused("eval_only", f"{host.name} is for evaluation on sample / demo roots only")
    if not host.accepts(use_case.level):
        raise AssistRefused("level_refused", f"{host.name} does not accept {use_case.level.value}")
    return host


def run_use_case(
    settings: AssistSettings,
    use_case: UseCase,
    model_input: Any,
    *,
    inventory: list[dict[str, Any]],
    transport: Transport = urllib_transport,
    salt: bytes | None = None,
    clock: Callable[[], str] = _now,
    evaluation: bool = False,
    temperature: float | None = None,
) -> AssistResult:
    """Run ``use_case`` on ``model_input`` (already masked and minimal, with real names).

    Raises ``AssistRefused`` when a gate refuses before sending. Transport and check
    problems after sending return ``status="failed"`` with provenance.
    """
    host = gate(settings, use_case, evaluation=evaluation)
    text = json.dumps(model_input, ensure_ascii=False, sort_keys=True)
    if mask_ciphers(text) != text:
        raise AssistRefused("unmasked_secret", "input holds ciphertext; mask it first")

    pseudo: Pseudonymizer | None = None
    outgoing: Any = model_input
    if not host.real_names:
        pseudo = Pseudonymizer(inventory, salt)
        pseudo.learn(model_input)
        outgoing = pseudo.apply(model_input)
        leaks = pseudo.leaks(json.dumps(outgoing, ensure_ascii=False))
        if leaks:
            raise AssistRefused("leak", ",".join(leaks))

    try:
        token = host.read_token()
    except ConfigError as exc:
        raise AssistRefused("no_token", str(exc)) from exc

    used_temperature = use_case.temperature if temperature is None else temperature
    provenance: dict[str, Any] = {
        "host": host.name,
        "model": host.model,
        "level": use_case.level.value,
        "pseudonymized": pseudo is not None,
        "prompt_version": use_case.prompt_version,
        "input_sha256": input_hash(use_case, model_input),
        "started_at": clock(),
    }
    if temperature is not None:
        provenance["temperature"] = used_temperature
    client = ChatClient(host, token, transport)
    if not client.probe():
        raise AssistRefused("offline", host.name)

    messages = [
        {"role": "system", "content": use_case.system_prompt},
        {"role": "user", "content": json.dumps(outgoing, ensure_ascii=False, sort_keys=True)},
    ]
    try:
        answer = client.chat_json(
            messages,
            schema_name=use_case.name,
            schema=use_case.answer_schema,
            temperature=used_temperature,
            max_tokens=use_case.max_tokens,
        )
    except AssistTransportError as exc:
        provenance["finished_at"] = clock()
        provenance["check"] = "not_run"
        return AssistResult("failed", use_case.name, provenance, None, [f"transport: {exc}"])

    if pseudo is not None:
        answer = pseudo.restore(answer)
    errors = schema_errors(answer, use_case.answer_schema)
    if not errors:
        errors = fact_errors(answer, model_input=model_input, inventory=inventory)
    if not errors and use_case.extra_check is not None:
        errors = use_case.extra_check(answer, model_input)
    provenance["finished_at"] = clock()
    provenance["check"] = "passed" if not errors else "failed"
    if errors:
        return AssistResult("failed", use_case.name, provenance, None, errors)
    if use_case.annotate is not None:
        answer = use_case.annotate(answer, model_input)
    return AssistResult("ok", use_case.name, provenance, answer, [])


def write_result(path: Path, result: AssistResult) -> None:
    """Atomic JSON write (temp file + ``os.replace``) of one result."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(result.to_json(), fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
