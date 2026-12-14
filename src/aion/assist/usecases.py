"""Registered use cases for the daytime queue (LAN-191).

Each entry pairs a ``UseCase`` (prompt, schema, data level) with a builder that
turns one day's on-disk data into ``(key, model_input)`` pairs. Inputs must already
be masked and minimal; ``run_use_case`` refuses ciphertext and pseudonymizes at
send time.
"""

from __future__ import annotations

from aion.assist import briefing, logs
from aion.assist.queue import Registered

REGISTRY: dict[str, Registered] = {
    briefing.NAME: briefing.REGISTERED,  # LAN-192
    logs.NAME: logs.REGISTERED,  # LAN-193
}
