"""Token and similarity helpers for the Q&A (LAN-206). Standard library only."""

from __future__ import annotations

import re

_PIECE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*[A-Za-z0-9]|[A-Za-z0-9]|[\u4e00-\u9fff]+")
# Question words carry no topic; as bigrams they would match every other question.
_FILLER = re.compile(
    r"为什么|是什么|什么|怎么样|怎样|怎么|如何|哪些|哪个|哪台|哪里|多少|几个|几台|几点|是不是|有没有|能不能|可以|请问"
    r"|一下|意思|现在|今天|目前|这个|那个|吗|呢|吧|啊|的|了|是|在|有|和|会|要|能|被|把|给|我|你|它"
)


def tokens(text: str, *, drop_filler: bool = False) -> list[str]:
    """Lower-cased ASCII words plus CJK character bigrams (single characters stay whole)."""
    if drop_filler:
        text = _FILLER.sub(" ", text)
    out: list[str] = []
    for m in _PIECE.finditer(text):
        piece = m.group(0)
        if piece[0] < "\u4e00":
            out.append(piece.lower())
        elif len(piece) == 1:
            out.append(piece)
        else:
            out.extend(piece[i : i + 2] for i in range(len(piece) - 1))
    return out


def ngrams(text: str) -> dict[str, float]:
    """Character 1-3 gram counts, L2 normalized: the router's fallback vector."""
    squeezed = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text.lower())
    counts: dict[str, float] = {}
    for n, weight in ((1, 0.5), (2, 1.0), (3, 1.0)):
        for i in range(len(squeezed) - n + 1):
            gram = squeezed[i : i + n]
            counts[gram] = counts.get(gram, 0.0) + weight
    norm = sum(v * v for v in counts.values()) ** 0.5
    return {k: v / norm for k, v in counts.items()} if norm else {}


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(b) < len(a):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())
