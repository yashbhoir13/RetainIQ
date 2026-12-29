"""PostHog API integration client (optional, truthful connectivity verification)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import httpx


def forward_event_to_posthog(
    api_key: str,
    host: str,
    distinct_id: str,
    event_name: str,
    properties: Dict[str, Any],
    timestamp_iso: str,
) -> Tuple[bool, Optional[str]]:
    """Forward a validated RetainIQ event to PostHog's /capture/ API."""
    if not api_key:
        return False, "PostHog API key not configured"
    url = f"{host.rstrip('/')}/capture/"
    payload = {
        "api_key": api_key,
        "event": event_name,
        "distinct_id": distinct_id,
        "properties": {**properties, "$source": "retainiq"},
        "timestamp": timestamp_iso,
    }
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, json=payload)
            if 200 <= resp.status_code < 300:
                return True, None
            return False, f"PostHog returned HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        return False, f"PostHog network error: {exc}"


def verify_posthog_connection(api_key: str, host: str) -> Tuple[bool, str]:
    """Check real connectivity to PostHog without fabricating success."""
    if not api_key:
        return False, "No PostHog project API key provided"
    url = f"{host.rstrip('/')}/decide/?v=3"
    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.post(url, json={"api_key": api_key, "distinct_id": "retainiq_healthcheck"})
            if resp.status_code == 200:
                return True, "PostHog API accepted health check"
            if resp.status_code in (401, 403):
                return False, f"PostHog rejected credentials (HTTP {resp.status_code})"
            return False, f"Unexpected PostHog response (HTTP {resp.status_code})"
    except Exception as exc:
        return False, f"Unable to reach PostHog at {host}: {exc}"
