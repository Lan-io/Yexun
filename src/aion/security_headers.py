"""Shared offline HTTP security headers for standalone loopback services (LAN-306).

Matches the nginx reverse-proxy policy in ``deploy/aiom/nginx-aion-aiom-accounts.conf``
and ``deploy/aiom/nginx-aion-aiom.conf`` so direct loopback use gets the same
defense-in-depth headers without breaking inline styles or ``data:`` images.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

OFFLINE_CSP: str = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)

SECURITY_HEADERS: Mapping[str, str] = MappingProxyType(
    {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": OFFLINE_CSP,
    }
)
