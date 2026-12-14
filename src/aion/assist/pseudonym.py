"""Pseudonyms for model input and restore of real names in answers (LAN-190).

Reuses the cloud-demo sanitizer (``aion.demo.sanitize``): hostnames, sites, management and
other IPv4 / IPv6 addresses, MACs, serials and inventory accounts become demo values.
``leaks`` scans the outgoing text for every original identifier the plan knows and for
IPv4 outside the demo range; a non-empty result means the input must not be sent.
``restore`` maps demo values in an answer back to real names on aiom.
"""

from __future__ import annotations

import ipaddress
import os
import re
from typing import Any

from aion.demo.sanitize import (
    Plan,
    build_plan,
    learn_identifiers,
    sanitize_json,
    sanitize_text,
)

_IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
_DEMO_V4 = ipaddress.ip_network("198.18.0.0/15")


def _is_mask(value: str) -> bool:
    try:
        n = int(ipaddress.IPv4Address(value))
    except ValueError:
        return True
    ones = bin(n)[2:].zfill(32)
    return n == 0 or "01" not in ones or "10" not in ones


def _word(value: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(value) + r"(?![A-Za-z0-9])", flags)


class Pseudonymizer:
    """One mapping per queued item; keep the instance (or its salt) to restore answers."""

    def __init__(self, inventory: list[dict[str, Any]], salt: bytes | None = None) -> None:
        self.salt = salt or os.urandom(16)
        self.plan: Plan = build_plan(inventory, self.salt)
        # host_map keys are lower-cased; restore the spelling the inventory uses.
        self._inventory_names = {
            str(row["hostname"]).lower(): str(row["hostname"])
            for row in inventory
            if isinstance(row, dict) and row.get("hostname")
        }
        self._compiled = False

    def learn(self, payload: Any) -> None:
        """Learn hostnames / serials that occur only in ``payload`` (call before ``apply``)."""
        learn_identifiers(payload, self.plan)
        self._compiled = False

    def apply(self, payload: Any) -> Any:
        if not self._compiled:
            self.plan.compile()
            self._compiled = True
        if isinstance(payload, str):
            return sanitize_text(payload, self.plan)
        return sanitize_json(payload, self.plan)

    # -------------------------------------------------------------- leak scan

    def _pseudonyms(self) -> set[str]:
        p = self.plan
        values = set(p.host_map.values()) | set(p.site_map.values()) | set(p.ip_map.values())
        values |= set(p.serial_map.values()) | set(p.ip6_map.values()) | set(p.mac_map.values())
        return {v.lower() for v in values}

    def leaks(self, text: str) -> list[str]:
        """Original identifiers (or non-demo IPv4) still present in ``text``; labels only."""
        p = self.plan
        pseudo = self._pseudonyms()
        found: list[str] = []
        checks: list[tuple[str, str, int]] = []
        checks += [("hostname", h, re.I) for h in p.host_map]
        checks += [("site", s, re.I if len(s) >= 4 else 0) for s in p.site_map]
        checks += [("account", u, re.I) for u in p.usernames]
        checks += [("serial", s, 0) for s in p.serial_map]
        checks += [("ipv6", s, re.I) for s in p.ip6_map]
        checks += [("mac", s, re.I) for s in p.mac_map]
        for kind, value, flags in checks:
            # An identifier that already looks like its pseudonym (e.g. site "SITE-A") is not a leak.
            if value and value.lower() not in pseudo and _word(value, flags).search(text):
                found.append(kind)
        for m in _IPV4.finditer(text):
            ip = m.group(1)
            try:
                addr = ipaddress.IPv4Address(ip)
            except ValueError:
                continue
            if addr not in _DEMO_V4 and not _is_mask(ip) and not addr.is_loopback:
                found.append("ipv4")
        return sorted(set(found))

    # ----------------------------------------------------------------- restore

    def _reverse(self) -> list[tuple[re.Pattern[str], str]]:
        p = self.plan
        pairs: dict[str, str] = {}
        # Prefer the inventory hostname for a device pseudonym; variants map to the same value.
        for original, pseudo in p.host_map.items():
            pairs.setdefault(pseudo, self._inventory_names.get(original.lower(), original))
        for original, pseudo in p.site_map.items():
            pairs.setdefault(pseudo, original)
        for mapping in (p.ip_map, p.serial_map, p.ip6_map, p.mac_map):
            for original, pseudo in mapping.items():
                pairs.setdefault(pseudo, original)
        out: list[tuple[re.Pattern[str], str]] = []
        for pseudo in sorted(pairs, key=len, reverse=True):
            if pseudo == pairs[pseudo]:
                continue
            if re.fullmatch(r"[\d.]+", pseudo):
                pattern = re.compile(r"(?<![\d.])" + re.escape(pseudo) + r"(?![\d]|\.\d)")
            else:
                pattern = _word(pseudo, re.I)
            out.append((pattern, pairs[pseudo]))
        return out

    def restore(self, answer: Any) -> Any:
        """Replace demo values in every string of ``answer`` by the real ones."""
        reverse = self._reverse()

        def fix(text: str) -> str:
            for pattern, original in reverse:
                text = pattern.sub(lambda _m, o=original: o, text)
            return text

        def walk(obj: Any) -> Any:
            if isinstance(obj, str):
                return fix(obj)
            if isinstance(obj, list):
                return [walk(v) for v in obj]
            if isinstance(obj, dict):
                return {k: walk(v) for k, v in obj.items()}
            return obj

        return walk(answer)
