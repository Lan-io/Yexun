"""Which rows of an interface table are physical ports (LAN-242)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

# Ethernet port names of all three vendors, short and long form: GE1/0/1, XGigabitEthernet1/0/0/1,
# 40GE1/6/0/0, Ten-GigabitEthernet1/0/1, FGE1/0/49, M-GigabitEthernet0/0/0, MEth0/0/1, tengige0_0_1,
# meth0_0, with an optional speed note such as "(10G)". The number must end the name, so a
# sub-interface (GE1/0/1.100) does not match. veth, Virtual-Ethernet, Reth (a redundant pair) and
# Bridge are software interfaces.
_ETHERNET_PORT_RE = re.compile(
    r"(?!veth|virtual|reth|bridge)(?:\d+|[a-z-]*)(?:ethernet|gige|ge|eth)\d+(?:[/_:]\d+)*(?:\([^()]*\))?",
    re.IGNORECASE,
)


def is_physical_port(name: str) -> bool:
    """True for an Ethernet port, management port included.

    VLAN, loopback, NULL, aggregation (Eth-Trunk / BAGG / bond), tunnel, virtual and
    sub-interfaces are logical. Aux and cellular lines are not Ethernet ports either.
    """
    return _ETHERNET_PORT_RE.fullmatch(name) is not None


def physical_port_counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """``physical_total`` / ``physical_up`` of parsed interface rows (``name`` + ``state``)."""
    states = [row.get("state") for row in rows if is_physical_port(str(row.get("name") or ""))]
    return {"physical_total": len(states), "physical_up": states.count("up")}
