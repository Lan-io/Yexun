"""OpenAI-compatible chat client over stdlib ``urllib`` (LAN-190).

No SDK, no new dependency. Requests go only to the host's declared ``base_url``:
environment proxies are ignored and redirects are refused, so a misconfigured proxy or a
redirecting server cannot carry the payload anywhere else. One request at a time.

``Transport`` is the seam for tests: CI replays recorded answers and never opens a socket.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from aion.assist.settings import ModelHost

PROBE_TIMEOUT_S = 3.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

# (method, url, headers, body or None, timeout) -> (status, body bytes)
Transport = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


class AssistTransportError(Exception):
    """The model host could not be reached or answered with something unusable."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            data = resp.read(MAX_RESPONSE_BYTES + 1)
            return int(resp.status), data
    except urllib.error.HTTPError as exc:
        return int(exc.code), b""
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise AssistTransportError(f"{exc.__class__.__name__}") from exc


class ChatClient:
    def __init__(self, host: ModelHost, token: str, transport: Transport = urllib_transport) -> None:
        self.host = host
        self._token = token
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "yexun-assist",
        }

    def probe(self) -> bool:
        """True when ``GET /v1/models`` answers 200 within ``PROBE_TIMEOUT_S``."""
        try:
            status, _ = self._transport(
                "GET", f"{self.host.base_url}/models", self._headers(), None, PROBE_TIMEOUT_S
            )
        except AssistTransportError:
            return False
        return status == 200

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        schema_name: str,
        schema: dict[str, Any],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        """Send ``messages`` and return the answer content parsed as a JSON object."""
        body = {
            "model": self.host.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            },
        }
        status, raw = self._transport(
            "POST",
            f"{self.host.base_url}/chat/completions",
            self._headers(),
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            self.host.timeout_s,
        )
        if status != 200:
            raise AssistTransportError(f"HTTP {status}")
        if len(raw) > MAX_RESPONSE_BYTES:
            raise AssistTransportError("response too large")
        try:
            envelope = json.loads(raw.decode("utf-8"))
            content = envelope["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AssistTransportError("not an OpenAI chat completion") from exc
        if not isinstance(content, str):
            raise AssistTransportError("answer content is not text")
        text = content.strip()
        if text.startswith("```"):  # some servers wrap JSON in a fence despite the schema
            text = text.strip("`")
            text = text[4:] if text.lower().startswith("json") else text
        try:
            answer = json.loads(text)
        except ValueError as exc:
            raise AssistTransportError("answer is not JSON") from exc
        if not isinstance(answer, dict):
            raise AssistTransportError("answer is not a JSON object")
        return answer
