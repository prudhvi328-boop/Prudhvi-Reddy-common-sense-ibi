"""Server 1 Adapter: NSE Official Bhavcopy MCP (5-Year EOD OHLCV, Breadth, Mood, Index History, Corporate Actions)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd

from connectors.nse_mcp.cache import get_cached, set_cached
from connectors.nse_mcp.client import NSEMCPClient
from connectors.nse_mcp.data_normalizer import normalize_market_breadth, normalize_ohlcv_history
from connectors.nse_mcp.tool_registry import YAHOO_TO_NSE_INDEX

DEFAULT_CLIENT = NSEMCPClient()


def resolve_nse_index_name(symbol_or_name: str) -> Optional[str]:
    s = symbol_or_name.strip().upper()
    if s in YAHOO_TO_NSE_INDEX:
        return YAHOO_TO_NSE_INDEX[s]
    if s.startswith("NIFTY"):
        return s
    return None


def is_nse_equity_candidate(symbol: str) -> bool:
    s = symbol.strip().upper()
    if not s or "=" in s or s.endswith(".BO"):
        return False
    if s.startswith("^"):
        return s in YAHOO_TO_NSE_INDEX
    return True


def fetch_stock_ohlcv_mcp(
    symbol: str,
    months: int = 12,
    end_date: Optional[str] = None,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 14_400,
) -> pd.DataFrame:
    sym = symbol.strip().upper().removesuffix(".NS")
    idx_name = resolve_nse_index_name(sym)
    if idx_name:
        return fetch_index_ohlcv_mcp(idx_name, months=months, end_date=end_date, client=client, ttl_seconds=ttl_seconds)

    if not is_nse_equity_candidate(sym):
        return pd.DataFrame()

    params: Dict[str, Any] = {"symbol": sym, "months": max(1, min(60, int(months)))}
    if end_date:
        params["endDate"] = end_date

    cached = get_cached("stock_hist", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("bhavcopy", "get_stock_history", params)
    df = normalize_ohlcv_history(payload)
    if not df.empty and cached is None:
        set_cached("stock_hist", params, payload)
    return df


def fetch_index_ohlcv_mcp(
    index_name: str,
    months: int = 12,
    end_date: Optional[str] = None,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 14_400,
) -> pd.DataFrame:
    nse_name = resolve_nse_index_name(index_name)
    if not nse_name:
        return pd.DataFrame()

    params: Dict[str, Any] = {"indexName": nse_name, "months": max(1, min(60, int(months)))}
    if end_date:
        params["endDate"] = end_date

    cached = get_cached("idx_hist", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("bhavcopy", "get_index_history", params)
    df = normalize_ohlcv_history(payload)
    if not df.empty and cached is None:
        set_cached("idx_hist", params, payload)
    return df


def fetch_market_breadth_mcp(
    date_iso: Optional[str] = None,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 1800,
) -> Optional[Dict[str, Any]]:
    params = {"date": date_iso} if date_iso else {}
    cached = get_cached("breadth", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("bhavcopy", "get_market_breadth", params)
    norm = normalize_market_breadth(payload)
    if norm and cached is None:
        set_cached("breadth", params, payload)
    return norm


def fetch_market_mood_mcp(
    date_iso: Optional[str] = None,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 1800,
) -> Optional[Dict[str, Any]]:
    params = {"date": date_iso} if date_iso else {}
    cached = get_cached("mood", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("bhavcopy", "get_market_mood", params)
    if isinstance(payload, dict) and cached is None:
        set_cached("mood", params, payload)
    return payload if isinstance(payload, dict) else None


def fetch_corporate_actions_mcp(
    symbol: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    client: NSEMCPClient = DEFAULT_CLIENT,
    ttl_seconds: int = 21_600,
) -> List[Dict[str, Any]]:
    sym = symbol.strip().upper().removesuffix(".NS")
    params: Dict[str, Any] = {"symbol": sym}
    if from_date:
        params["fromDate"] = from_date
    if to_date:
        params["toDate"] = to_date
    cached = get_cached("corp_actions", params, ttl_seconds=ttl_seconds)
    payload = cached if cached is not None else client.call_tool("bhavcopy", "get_corporate_actions", params)
    if isinstance(payload, dict):
        actions = payload.get("actions") or payload.get("data") or []
        if isinstance(actions, list):
            if cached is None:
                set_cached("corp_actions", params, payload)
            return actions
    elif isinstance(payload, list):
        if cached is None:
            set_cached("corp_actions", params, payload)
        return payload
    return []
