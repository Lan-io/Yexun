"""Registered use cases for the model side-commentary queue (LAN-191).

Each entry pairs a ``UseCase`` (prompt, schema, data level) with a builder that
turns one day's on-disk data into ``(key, model_input)`` pairs. Inputs must already
be masked and minimal; ``run_use_case`` refuses ciphertext and pseudonymizes at
send time.
"""

from __future__ import annotations

from aion.assist import baseline_explain, briefing, config_change, fault_guide, logs
from aion.assist.queue import Registered

REGISTRY: dict[str, Registered] = {
    briefing.NAME: briefing.REGISTERED,  # LAN-192
    logs.NAME: logs.REGISTERED,  # LAN-193
    fault_guide.NAME: fault_guide.REGISTERED,  # LAN-199, one item per risk row
    # LAN-195: config level. Built and queued only while the current host accepts it.
    config_change.NAME: config_change.REGISTERED,
    baseline_explain.NAME: baseline_explain.REGISTERED,
}
