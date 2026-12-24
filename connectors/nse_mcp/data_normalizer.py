"""Canonical Data Normalizer converting Official NSE MCP payloads to Project DataFrames & Dicts."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd


def normalize_ohlcv_history(payload: Any) -> pd.DataFrame:
    """Convert NSE MCP get_stock_history / get_index_history JSON payload into canonical OHLCV DataFrame."""
    if not isinstance(payload, dict):
        return pd.DataFrame()
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows:
        return pd.DataFrame()

    records: List[Dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict) or not r.get("date"):
            continue
        try:
            op = float(r.get("open") or 0.0)
            hi = float(r.get("high") or 0.0)
            lo = float(r.get("low") or 0.0)
            cl = float(r.get("close") or 0.0)
            vol = float(r.get("volume") or 0.0)
        except (TypeError, ValueError):
            continue
        if cl <= 0:
            continue
        records.append(
            {
                "Date": pd.to_datetime(r["date"], errors="coerce"),
                "Open": op if op > 0 else cl,
                "High": hi if hi > 0 else cl,
                "Low": lo if lo > 0 else cl,
                "Close": cl,
                "Volume": vol,
            }
        )
    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(records).dropna(subset=["Date", "Close"]).set_index("Date").sort_index()
    df.index = df.index.normalize()
    df = df[~df.index.duplicated(keep="last")]
    return df[["Open", "High", "Low", "Close", "Volume"]]


def normalize_market_breadth(payload: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict) or not payload.get("total_stocks"):
        return None
    return {
        "date": str(payload.get("date") or ""),
        "total_stocks": int(payload.get("total_stocks") or 0),
        "advances": int(payload.get("advances") or 0),
        "declines": int(payload.get("declines") or 0),
        "unchanged": int(payload.get("unchanged") or 0),
        "ad_ratio": float(payload["ad_ratio"]) if payload.get("ad_ratio") is not None else None,
        "total_volume": int(payload.get("total_volume") or 0),
        "source": "NSE Official Bhavcopy MCP (S1)",
    }


def normalize_cm_quote(payload: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    stk = payload.get("stock") if isinstance(payload.get("stock"), dict) else payload
    if not isinstance(stk, dict) or not stk.get("symbol"):
        return None
    return {
        "symbol": str(stk.get("symbol", "")).upper(),
        "series": str(stk.get("series") or "EQ"),
        "ltp": float(stk.get("lastTradedPrice") or 0.0),
        "prev_close": float(stk.get("preClosePrice") or 0.0),
        "open": float(stk.get("openPrice") or 0.0),
        "high": float(stk.get("highPrice") or 0.0),
        "low": float(stk.get("lowPrice") or 0.0),
        "change": float(stk.get("change") or 0.0),
        "pct_change": float(stk.get("perChange") or 0.0),
        "volume": int(float(stk.get("volume") or 0)),
        "value_cr": float(stk.get("value") or 0.0),
        "high_52w": float(stk.get("fiftyTwoWeekHigh") or 0.0),
        "low_52w": float(stk.get("fiftyTwoWeekLow") or 0.0),
        "timestamp": str(stk.get("latestTimestamp") or payload.get("updatedAt") or ""),
        "delay_note": "Delayed ~1-3 minutes (CM Market MCP)",
        "source": "NSE CM Market MCP (S1)",
    }
