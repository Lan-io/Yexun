"""Loopback URL check shared by the settings parser and the Q&A embedding client (LAN-207)."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit


def is_loopback_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        _ = parts.port
        plain = not (parts.username or parts.password or parts.query or parts.fragment)
        return parts.scheme == "http" and plain and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
