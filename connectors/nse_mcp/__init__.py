"""Official NSE India MCP Data Adapter (Bhavcopy Historical + CM Market Delayed Quotes)."""

from connectors.nse_mcp.bhavcopy import (
    fetch_corporate_actions_mcp,
    fetch_index_ohlcv_mcp,
    fetch_market_breadth_mcp,
    fetch_market_mood_mcp,
    fetch_stock_ohlcv_mcp,
    is_nse_equity_candidate,
)
from connectors.nse_mcp.client import NSEMCPClient
from connectors.nse_mcp.data_normalizer import (
    normalize_cm_quote,
    normalize_market_breadth,
    normalize_ohlcv_history,
)
from connectors.nse_mcp.health_check import check_nse_mcp_health
from connectors.nse_mcp.live_market import (
    fetch_live_gainers_losers_mcp,
    fetch_live_indices_mcp,
    fetch_live_stock_quote_mcp,
)
from connectors.nse_mcp.tool_registry import (
    DATASETS_NOT_IN_NSE_MCP,
    NSE_BHAVCOPY_MCP_URL,
    NSE_CMMKT_MCP_URL,
    NSE_MCP_LICENSING_NOTICE,
)

__all__ = [
    "NSEMCPClient",
    "fetch_stock_ohlcv_mcp",
    "fetch_index_ohlcv_mcp",
    "fetch_market_breadth_mcp",
    "fetch_market_mood_mcp",
    "fetch_corporate_actions_mcp",
    "fetch_live_stock_quote_mcp",
    "fetch_live_indices_mcp",
    "fetch_live_gainers_losers_mcp",
    "check_nse_mcp_health",
    "normalize_ohlcv_history",
    "normalize_market_breadth",
    "normalize_cm_quote",
    "is_nse_equity_candidate",
    "NSE_BHAVCOPY_MCP_URL",
    "NSE_CMMKT_MCP_URL",
    "NSE_MCP_LICENSING_NOTICE",
    "DATASETS_NOT_IN_NSE_MCP",
]
