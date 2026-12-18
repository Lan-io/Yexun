"""One piece of looked-up material handed to the model and cited in the answer (LAN-206)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Material:
    title: str  # shown as the source, e.g. "docs/reporting.md › 计分"
    text: str
    kind: str  # "doc" | "data"; a later knowledge base adds its own kind
    ref: str  # file path or data day
