"""Offline 7-dimension parse & collection quality assessment (LAN-282).

Independent read-only sidecar over ``data/`` (and ``raw/`` when still retained).
Never modifies business JSON, ``analysis.json``, risk levels, fleet health,
or SSH commands; never calls a model.
"""

from __future__ import annotations

from aion.quality.contracts import (
    CONTROLLED_QUALITY_REASONS,
    CONTROLLED_QUALITY_STATUSES,
    PROFILES,
    QUALITY_SCHEMA_VERSION,
    STATUS_EVALUATED,
    STATUS_NOT_EVALUATED,
    UNKNOWN_BUCKET,
    CapabilityContract,
    FieldSpec,
    capability_contract,
    is_known_profile_inapplicable,
    is_safe_quality_identifier,
    section_field_contract,
)
from aion.quality.evaluator import (
    evaluate_day,
    is_valid_quality,
    load_day_quality,
    write_day_quality,
)

__all__ = [
    "CONTROLLED_QUALITY_REASONS",
    "CONTROLLED_QUALITY_STATUSES",
    "PROFILES",
    "QUALITY_SCHEMA_VERSION",
    "STATUS_EVALUATED",
    "STATUS_NOT_EVALUATED",
    "UNKNOWN_BUCKET",
    "CapabilityContract",
    "FieldSpec",
    "capability_contract",
    "evaluate_day",
    "is_known_profile_inapplicable",
    "is_safe_quality_identifier",
    "is_valid_quality",
    "load_day_quality",
    "section_field_contract",
    "write_day_quality",
]
