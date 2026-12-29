"""HubSpot CRM optional integration client (real API calls, never faked)."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import httpx


def verify_hubspot_connection(access_token: str, base_url: str = "https://api.hubapi.com") -> Tuple[bool, str]:
    if not access_token:
        return False, "HubSpot Private App access token not provided"
    url = f"{base_url.rstrip('/')}/crm/v3/objects/contacts?limit=1"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code == 200:
                return True, "Connected to HubSpot CRM API"
            if resp.status_code in (401, 403):
                return False, f"HubSpot authentication failed (HTTP {resp.status_code})"
            return False, f"HubSpot returned HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        return False, f"Unable to reach HubSpot API: {exc}"


def fetch_hubspot_contacts_and_deals(
    access_token: str, base_url: str = "https://api.hubapi.com", limit: int = 50
) -> Tuple[bool, List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Fetch authorized HubSpot contacts and deals."""
    if not access_token:
        return False, [], [], "HubSpot access token not configured"
    headers = {"Authorization": f"Bearer {access_token}"}
    contacts: List[Dict[str, Any]] = []
    deals: List[Dict[str, Any]] = []
    try:
        with httpx.Client(timeout=12.0) as client:
            c_resp = client.get(
                f"{base_url.rstrip('/')}/crm/v3/objects/contacts",
                headers=headers,
                params={"limit": limit, "properties": "email,firstname,lastname,company,lifecyclestage,country"},
            )
            if c_resp.status_code != 200:
                return False, [], [], f"HubSpot contacts error HTTP {c_resp.status_code}: {c_resp.text[:200]}"
            contacts = c_resp.json().get("results", [])

            d_resp = client.get(
                f"{base_url.rstrip('/')}/crm/v3/objects/deals",
                headers=headers,
                params={"limit": limit, "properties": "dealname,amount,dealstage,closedate"},
            )
            if d_resp.status_code == 200:
                deals = d_resp.json().get("results", [])
        return True, contacts, deals, f"Synced {len(contacts)} contacts and {len(deals)} deals from HubSpot"
    except Exception as exc:
        return False, [], [], f"HubSpot sync failed: {exc}"
