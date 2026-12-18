"""Which kind of question is it (LAN-206, embeddings since LAN-207).

Each category has example questions (``examples.json``). A question takes, per category, the
mean similarity of its ``TOP`` nearest examples; out-of-scope wins only when it is ahead by
more than ``margin``. ``EmbeddingRouter`` mixes sentence embeddings from a loopback
llama-server with character similarity; ``LexicalRouter`` uses character similarity alone and
is the fallback when that server does not answer. Margins come from the calibration questions
only (``scripts/eval_qa_router.py --calibrate``).

A question that slips through still needs looked-up material and the model's ``in_scope``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Protocol

from aion.assist.qa.embed import EmbeddingClient, EmbeddingError
from aion.assist.qa.text import cosine, ngrams

IN_SCOPE = ("platform", "design", "device")
OUT_OF_SCOPE = ("general", "offtopic", "unsafe")
EXAMPLES_PATH = Path(__file__).with_name("examples.json")
TOP = 3
LEXICAL_WEIGHT = 0.5  # share added to the embedding score
# Names only this platform uses: a small head start for the in-scope categories.
TERM_BONUS = 0.05
_PLATFORM_TERMS = re.compile(
    r"拂晓|简报|登记表|健康设备率|健康率|设备分|日批|驾驶舱|巡检|采集|门禁|风险|备份|基线|解析器|泄漏扫描"
    r"|Phase\s*\d|(?<![A-Za-z])(?:P[0-3]|basic|standard|deep|Netmiko|SQLite|Paramiko|aiom|LAN-\d+)(?![A-Za-z])",
    re.I,
)


@dataclass(frozen=True)
class Route:
    label: str  # best in-scope label when ``in_scope``, else the out-of-scope label
    in_scope: bool
    score: float  # in-scope lead over out-of-scope
    method: str  # "lexical" | "embedding"


class Router(Protocol):
    def route(self, question: str) -> Route: ...


@cache
def load_examples(path: Path = EXAMPLES_PATH) -> dict[str, tuple[str, ...]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {label: tuple(raw[label]) for label in IN_SCOPE + OUT_OF_SCOPE}


def _nearest(values: list[float]) -> float:
    top = sorted(values, reverse=True)[:TOP]
    return sum(top) / len(top) if top else 0.0


def decide(question: str, scores: Mapping[str, float], margin: float, method: str) -> Route:
    inside = max(IN_SCOPE, key=lambda k: scores[k])
    outside = max(OUT_OF_SCOPE, key=lambda k: scores[k])
    lead = scores[inside] - scores[outside]
    if _PLATFORM_TERMS.search(question):
        lead += TERM_BONUS
    return Route(inside, True, lead, method) if lead >= margin else Route(outside, False, lead, method)


class LexicalRouter:
    # The balanced margin is 0.03 here too; the fallback lets more through instead, because
    # a wrong refusal is final while a wrong pass still meets the lookup and the model.
    margin = 0.0

    def __init__(self, examples: Mapping[str, tuple[str, ...]] | None = None) -> None:
        self._examples = {k: [ngrams(t) for t in texts] for k, texts in (examples or load_examples()).items()}

    def scores(self, question: str) -> dict[str, float]:
        vector = ngrams(question)
        return {k: _nearest([cosine(vector, e) for e in rows]) for k, rows in self._examples.items()}

    def route(self, question: str) -> Route:
        return decide(question, self.scores(question), self.margin, "lexical")


class EmbeddingRouter:
    margin = 0.03

    def __init__(
        self,
        client: EmbeddingClient,
        *,
        examples: Mapping[str, tuple[str, ...]] | None = None,
        on_fallback: Callable[[str], None] | None = None,
    ) -> None:
        self._client = client
        self._texts = dict(examples or load_examples())
        self._lexical = LexicalRouter(self._texts)
        self._vectors: dict[str, list[list[float]]] | None = None
        self._on_fallback = on_fallback

    def _example_vectors(self) -> dict[str, list[list[float]]]:
        if self._vectors is None:
            self._vectors = {k: self._client.embed(list(texts)) for k, texts in self._texts.items()}
        return self._vectors

    def scores(self, question: str) -> dict[str, float]:
        examples = self._example_vectors()
        vector = self._client.embed([question])[0]
        lexical = self._lexical.scores(question)
        return {
            k: _nearest([sum(a * b for a, b in zip(vector, e, strict=True)) for e in rows]) + LEXICAL_WEIGHT * lexical[k]
            for k, rows in examples.items()
        }

    def route(self, question: str) -> Route:
        try:
            scores = self.scores(question)
        except (EmbeddingError, ValueError) as exc:  # ValueError: vector sizes differ after a model change
            self._vectors = None
            if self._on_fallback is not None:
                self._on_fallback(type(exc).__name__)
            return self._lexical.route(question)
        return decide(question, scores, self.margin, "embedding")


def build_router(embedding_url: str | None, on_fallback: Callable[[str], None] | None = None) -> Router:
    if not embedding_url:
        return LexicalRouter()
    return EmbeddingRouter(EmbeddingClient(embedding_url), on_fallback=on_fallback)
