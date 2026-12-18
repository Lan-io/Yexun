"""Client for the loopback embedding server (LAN-207): llama-server ``POST /v1/embeddings``.

Loopback only, checked here and in the settings parser, so a question cannot leave the
machine through this path. Any problem raises ``EmbeddingError`` and the router falls back.
"""

from __future__ import annotations

import json
from typing import Any

from aion.assist.client import AssistTransportError, Transport, urllib_transport
from aion.assist.loopback import is_loopback_url

TIMEOUT_S = 5.0
BATCH = 32


class EmbeddingError(Exception):
    pass


class EmbeddingClient:
    def __init__(self, base_url: str, transport: Transport = urllib_transport) -> None:
        if not is_loopback_url(base_url):
            raise ValueError("the embedding server must be on a loopback address")
        self._url = base_url.rstrip("/") + "/embeddings"
        self._transport = transport

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH):
            out += self._batch(texts[i : i + BATCH])
        return out

    def _batch(self, texts: list[str]) -> list[list[float]]:
        body = json.dumps({"model": "embedding", "input": texts}, ensure_ascii=False).encode("utf-8")
        try:
            status, raw = self._transport("POST", self._url, {"Content-Type": "application/json"}, body, TIMEOUT_S)
        except AssistTransportError as exc:
            raise EmbeddingError(str(exc)) from exc
        if status != 200:
            raise EmbeddingError(f"HTTP {status}")
        try:
            rows: list[dict[str, Any]] = sorted(json.loads(raw)["data"], key=lambda row: row["index"])
            vectors = [[float(x) for x in row["embedding"]] for row in rows]
        except (ValueError, KeyError, TypeError) as exc:
            raise EmbeddingError("unexpected answer") from exc
        if len(vectors) != len(texts) or not all(vectors):
            raise EmbeddingError("wrong number of vectors")
        return [_unit(v) for v in vectors]


def _unit(vector: list[float]) -> list[float]:
    norm = sum(x * x for x in vector) ** 0.5
    return [x / norm for x in vector] if norm else vector
