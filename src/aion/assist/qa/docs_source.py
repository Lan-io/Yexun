"""Keyword search over the repository documents (LAN-206): platform and design questions.

The documents ship with the code, so aiom needs no extra index file. Sections are split at
headings; ranking is BM25 over ASCII words and CJK bigrams. ``search`` returns nothing when
the best section covers too little of the question, which the caller reports as 「无数据」.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from aion.analysis.backup_continuity import mask_ciphers
from aion.assist.qa.material import Material
from aion.assist.qa.text import tokens

DOCS = (
    "docs/cockpit-guide.md",
    "docs/reporting.md",
    "docs/assist.md",
    "docs/profiles.md",
    "docs/conventions.md",
    "docs/ops-migrate-gw-to-vm.md",
    "docs/ops-windows-cockpit.md",
    "docs/ops-windows-recovery.md",
    "docs/ops-windows-report-schedule.md",
    "docs/ops-windows-cleanup-schedule.md",
    "docs/ops-ssh-hostkeys.md",
    "docs/ops-cloud-demo.md",
    "PROJECT.md",
    "AGENTS.md",
    "PROGRESS.md",
    "README.zh-CN.md",
)
_WEIGHT = {"docs/cockpit-guide.md": 1.3, "PROGRESS.md": 0.8, "docs/ops-cloud-demo.md": 0.8}

CHUNK_CHARS = 900
TOP_K = 5
MIN_COVERAGE = 0.1  # share of the question's informative weight found in one section; the model's
# own ``enough`` flag rejects weak matches that get past this
_K1, _B = 1.4, 0.6
_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*$")


@dataclass(frozen=True)
class _Chunk:
    path: str
    heading: str
    text: str
    counts: Counter[str]
    length: int


def _split(body: str) -> list[str]:
    """Pieces of at most about ``CHUNK_CHARS``, cut between lines."""
    pieces: list[str] = []
    current: list[str] = []
    size = 0
    for line in body.split("\n"):
        line = line if len(line) <= CHUNK_CHARS else line[: CHUNK_CHARS - 1] + "…"
        if current and size + len(line) > CHUNK_CHARS:
            pieces.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    pieces.append("\n".join(current))
    return [p.strip() for p in pieces if p.strip()]


def chunks_of(path: str, content: str) -> list[tuple[str, str]]:
    """``(heading trail, text)`` for each section of one Markdown file."""
    out: list[tuple[str, str]] = []
    trail: list[str] = []
    body: list[str] = []
    fenced = False

    def flush() -> None:
        heading = " › ".join(trail[1:] or trail) or path
        out.extend((heading, piece) for piece in _split("\n".join(body)))
        body.clear()

    for line in content.replace("\r\n", "\n").split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else _HEADING.match(line)
        if m is None:
            body.append(line)
            continue
        flush()
        level = len(m.group(1))
        del trail[level - 1 :]
        trail.append(m.group(2))
    flush()
    return out


class DocsSource:
    def __init__(self, program_root: Path, files: tuple[str, ...] = DOCS) -> None:
        self._chunks: list[_Chunk] = []
        for name in files:
            try:
                content = (Path(program_root) / name).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for heading, text in chunks_of(name, mask_ciphers(content)):
                counts = Counter(tokens(text))
                for tok in tokens(heading):
                    counts[tok] += 3  # a heading names the topic
                self._chunks.append(_Chunk(name, heading, text, counts, sum(counts.values())))
        total = len(self._chunks)
        self._avg = sum(c.length for c in self._chunks) / total if total else 1.0
        df: Counter[str] = Counter()
        for c in self._chunks:
            df.update(c.counts.keys())
        self._idf = {t: math.log(1 + (total - n + 0.5) / (n + 0.5)) for t, n in df.items()}
        self._unseen = math.log(1 + total + 0.5) if total else 1.0

    def search(self, question: str, top_k: int = TOP_K) -> list[Material]:
        query = list(dict.fromkeys(tokens(question, drop_filler=True)))
        if not query or not self._chunks:
            return []
        weight = sum(self._idf.get(t, self._unseen) for t in query)
        scored: list[tuple[float, float, int]] = []
        for i, c in enumerate(self._chunks):
            score = covered = 0.0
            for t in query:
                tf = c.counts.get(t, 0)
                if tf:
                    idf = self._idf[t]
                    covered += idf
                    score += idf * tf * (_K1 + 1) / (tf + _K1 * (1 - _B + _B * c.length / self._avg))
            if score:
                scored.append((score * _WEIGHT.get(c.path, 1.0), covered / weight, i))
        if not scored or max(cov for _s, cov, _i in scored) < MIN_COVERAGE:
            return []
        scored.sort(key=lambda row: (-row[0], row[2]))
        best = scored[0][0]
        return [
            Material(f"{self._chunks[i].path} › {self._chunks[i].heading}", self._chunks[i].text, "doc", self._chunks[i].path)
            for score, _cov, i in scored[:top_k]
            if score >= best * 0.4
        ]
