"""Site API endpoint defaults and narrowly scoped legacy-domain migration."""
from __future__ import annotations

import os
from urllib.parse import urlsplit


SITE_API_ORIGIN = "https://cryptocartel.market"
LEGACY_SITE_API_ORIGIN = "https://cryptocartel.trade"
_LEGACY_SITE_API_HOST = urlsplit(LEGACY_SITE_API_ORIGIN).hostname


def site_api_url(env_name: str, path: str) -> str:
    """Resolve an endpoint override, migrating only its exact legacy URL."""
    normalized_path = "/" + path.lstrip("/")
    default = SITE_API_ORIGIN + normalized_path
    configured = os.environ.get(env_name, "").strip()
    if not configured:
        return default
    try:
        parts = urlsplit(configured)
        legacy_host = (
            parts.scheme == "https"
            and parts.hostname == _LEGACY_SITE_API_HOST
            and parts.port in (None, 443)
            and parts.path.rstrip("/") == normalized_path.rstrip("/")
            and not parts.query
            and not parts.fragment
            and parts.username is None
            and parts.password is None
        )
    except ValueError:
        legacy_host = False
    if legacy_host:
        return default
    return configured
