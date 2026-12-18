"""Which kind of question is it (LAN-206): nearest example question by character similarity.

This is the stdlib router. LAN-207 adds an embedding model behind the same ``route`` method
and keeps this one as the fallback.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Protocol

from aion.assist.qa.text import cosine, ngrams

IN_SCOPE = ("platform", "design", "device")
OUT_OF_SCOPE = ("general", "offtopic", "unsafe")
EXAMPLES_PATH = Path(__file__).with_name("examples.json")


@dataclass(frozen=True)
class Route:
    label: str  # best in-scope label when ``in_scope``, else the out-of-scope label
    in_scope: bool
    score: float
    method: str  # "lexical" | "embedding"


class Router(Protocol):
    def route(self, question: str) -> Route: ...


@cache
def load_examples(path: Path = EXAMPLES_PATH) -> dict[str, tuple[str, ...]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {label: tuple(raw[label]) for label in IN_SCOPE + OUT_OF_SCOPE}


class LexicalRouter:
    """Refuses only when an out-of-scope example is clearly closer; unsure questions pass.

    A question that slips through still needs looked-up material and the model's ``in_scope``.
    """

    margin = 0.05
    floor = 0.12  # below this nothing resembles the platform's topics

    def __init__(self, examples: dict[str, tuple[str, ...]] | None = None) -> None:
        rows = examples or load_examples()
        self._rows = [(label, ngrams(text)) for label, texts in rows.items() for text in texts]

    def scores(self, question: str) -> dict[str, float]:
        vector = ngrams(question)
        best: dict[str, float] = {}
        for label, example in self._rows:
            best[label] = max(best.get(label, 0.0), cosine(vector, example))
        return best

    def route(self, question: str) -> Route:
        best = self.scores(question)
        inside = max(IN_SCOPE, key=lambda k: best.get(k, 0.0))
        outside = max(OUT_OF_SCOPE, key=lambda k: best.get(k, 0.0))
        inner, outer = best.get(inside, 0.0), best.get(outside, 0.0)
        if outer > inner + self.margin or inner < self.floor:
            return Route(outside if outer > 0 else "offtopic", False, outer, "lexical")
        return Route(inside, True, inner, "lexical")
