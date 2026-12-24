"""Server 2 Adapter: NSE CM Market Live MCP (Delayed ~1-3m Stock Quotes, Gainers/Losers, Live Indices)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from connectors.nse_mcp.cache import get_cached, set_cached
from connectors.nse_mcp.client import NSEMCPClient
from connectors.nse_mcp.data_normalizer import normalize_cm_quote

DEFAULT_CLIENT = NSEMCPClient()


def fetch_live_stock_quote_mcp(
    symbol: str,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 90,
) -> Optional[Dict[str, Any]]:
    sym = symbol.strip().upper().removesuffix(".NS")
    params = {"symbol": sym}
    cached = get_cached("cm_quote", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("cmmkt", "cm_get_stock_quote", params)
    norm = normalize_cm_quote(payload)
    if norm and cached is None:
        set_cached("cm_quote", params, payload)
    return norm


def fetch_live_indices_mcp(
    group: Optional[str] = None,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 90,
) -> Optional[Any]:
    params = {"group": group} if group else {}
    cached = get_cached("cm_indices", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("cmmkt", "cm_get_live_indices", params)
    if payload is not None and cached is None:
        set_cached("cm_indices", params, payload)
    return payload


def fetch_live_gainers_losers_mcp(
    direction: str = "gainers",
    limit: int = 20,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 120,
) -> List[Dict[str, Any]]:
    tool = "nse_get_losers" if direction.lower() == "losers" else "nse_get_gainers"
    params = {"limit": max(1, min(50, int(limit)))}
    cached = get_cached(f"cm_{direction}", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("cmmkt", tool, params)
    if isinstance(payload, dict):
        rows = payload.get("stocks") or payload.get("data") or payload.get("gainers") or payload.get("losers") or []
        if isinstance(rows, list):
            if cached is None:
                set_cached(f"cm_{direction}", params, payload)
            return rows
    elif isinstance(payload, list):
        if cached is None:
            set_cached(f"cm_{direction}", params, payload)
        return payload
    return []
