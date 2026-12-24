"""Unit & Fallback Tests for the Official NSE India MCP Connector (connectors/nse_mcp)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pandas as pd

from connectors.nse_mcp import (
    DATASETS_NOT_IN_NSE_MCP,
    NSE_BHAVCOPY_MCP_URL,
    NSE_CMMKT_MCP_URL,
    NSE_MCP_LICENSING_NOTICE,
    NSEMCPClient,
    check_nse_mcp_health,
    fetch_live_stock_quote_mcp,
    fetch_market_breadth_mcp,
    fetch_stock_ohlcv_mcp,
    is_nse_equity_candidate,
    normalize_cm_quote,
    normalize_market_breadth,
    normalize_ohlcv_history,
)
from connectors.nse_mcp.cache import clear_memory_cache
from global_intelligence import load_sources_registry
from utils.data_fetcher import DataFetcher


def test_tool_registry_licensing_gaps_and_source_registration():
    assert NSE_BHAVCOPY_MCP_URL == "https://mcp.nseindia.in/bhavcopy/cm/mcp"
    assert NSE_CMMKT_MCP_URL == "https://mcp.nseindia.in/cmmkt/mcp"
    assert "non-commercial" in NSE_MCP_LICENSING_NOTICE.lower()
    assert {"fii_dii_flows", "derivatives_participant_oi", "delivery_qty_pct", "bulk_block_deals"}.issubset(
        DATASETS_NOT_IN_NSE_MCP.keys()
    )

    assert is_nse_equity_candidate("TCS") is True
    assert is_nse_equity_candidate("^NSEI") is True
    assert is_nse_equity_candidate("^CNXIT") is True
    assert is_nse_equity_candidate("^BSESN") is False
    assert is_nse_equity_candidate("INR=X") is False
    assert is_nse_equity_candidate("BZ=F") is False

    reg_ids = {s["source_id"] for s in load_sources_registry()}
    assert "nse_mcp_bhavcopy" in reg_ids
    assert "nse_mcp_cmmkt" in reg_ids


def test_normalizers_and_client_graceful_failure():
    clear_memory_cache()
    stock_payload = {
        "symbol": "TCS",
        "data": [
            {"date": "2026-12-22", "open": 2510.0, "high": 2540.0, "low": 2495.0, "close": 2533.0, "volume": 3200000},
            {"date": "2026-12-23", "open": 2544.0, "high": 2552.0, "low": 2490.1, "close": 2500.0, "volume": 2248501},
        ],
    }
    df = normalize_ohlcv_history(stock_payload)
    assert len(df) == 2
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert float(df["Close"].iloc[-1]) == 2500.0

    breadth = normalize_market_breadth({"date": "2026-12-23", "total_stocks": 3765, "advances": 1926, "declines": 1706, "unchanged": 133, "ad_ratio": 1.13})
    assert breadth is not None
    assert breadth["total_stocks"] == 3765
    assert breadth["ad_ratio"] == 1.13

    quote = normalize_cm_quote({"updatedAt": "2026-12-24T03:23:32Z", "stock": {"symbol": "TCS", "lastTradedPrice": 2500.0, "preClosePrice": 2533.0, "perChange": -1.3, "volume": 2248501}})
    assert quote is not None
    assert quote["symbol"] == "TCS"
    assert "Delayed" in quote["delay_note"]

    # Client handles network failures gracefully without raising
    cli = NSEMCPClient(timeout=1)
    with patch("connectors.nse_mcp.client.requests.post", side_effect=RuntimeError("network down")):
        assert cli.initialize("bhavcopy") is None
        assert cli.call_tool("bhavcopy", "get_market_breadth", {}) is None

    off = check_nse_mcp_health(enable_live=False)
    assert off["healthy"] is False
    assert off["bhavcopy"]["status"] == "OFFLINE_SKIPPED"


def test_bhavcopy_live_market_wrappers_and_data_fetcher_fallback(tmp_path, monkeypatch):
    clear_memory_cache()
    monkeypatch.setattr("connectors.nse_mcp.cache.NSE_MCP_CACHE_DIR", tmp_path / "mcp_cache")
    fake_cli = MagicMock(spec=NSEMCPClient)
    fake_cli.initialize.side_effect = lambda srv: {"serverInfo": {"name": f"nse-{srv}-mcp"}}
    fake_cli.call_tool.side_effect = lambda srv, tool, args=None: (
        {"data": [{"date": "2026-12-23", "open": 250.0, "high": 255.0, "low": 248.0, "close": 254.0, "volume": 1000000}]}
        if tool == "get_stock_history"
        else (
            {"date": "2026-12-23", "total_stocks": 3700, "advances": 1900, "declines": 1700, "unchanged": 100, "ad_ratio": 1.12}
            if tool == "get_market_breadth"
            else {"stock": {"symbol": "BEL", "lastTradedPrice": 254.0, "preClosePrice": 250.0, "perChange": 1.6, "volume": 1000000}}
        )
    )

    h = check_nse_mcp_health(enable_live=True, client=fake_cli)
    assert h["healthy"] is True
    assert h["bhavcopy"]["status"] == "OK"

    df_bel = fetch_stock_ohlcv_mcp("BEL", months=1, client=fake_cli, ttl_seconds=0)
    assert len(df_bel) == 1 and float(df_bel["Close"].iloc[-1]) == 254.0

    br = fetch_market_breadth_mcp(client=fake_cli, ttl_seconds=0)
    assert br and br["advances"] == 1900

    qt = fetch_live_stock_quote_mcp("BEL", client=fake_cli, ttl_seconds=0)
    assert qt and qt["ltp"] == 254.0

    # DataFetcher fallback test: if NSE MCP returns empty, Yahoo fallback path runs cleanly
    df_yahoo = pd.DataFrame(
        {"Open": [100.0], "High": [102.0], "Low": [99.0], "Close": [101.0], "Volume": [50000.0]},
        index=pd.to_datetime(["2026-12-23"]),
    )
    fetcher = DataFetcher(use_nse_mcp=True)
    fetcher.cache_dir = tmp_path
    with patch("connectors.nse_mcp.fetch_stock_ohlcv_mcp", return_value=pd.DataFrame()):
        with patch.object(fetcher, "_parse_yahoo_chart", return_value=df_yahoo):
            with patch("utils.data_fetcher.HAS_YFINANCE", False):
                resp_ok = MagicMock(status_code=200)
                resp_ok.json.return_value = {}
                with patch("utils.data_fetcher.requests.get", return_value=resp_ok):
                    out = fetcher.fetch_daily("RELIANCE", range_str="1y", use_cache=False)
                    assert not out.empty and float(out["Close"].iloc[-1]) == 101.0
