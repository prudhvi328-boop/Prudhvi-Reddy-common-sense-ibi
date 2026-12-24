"""Official NSE India MCP Endpoint Registry, Tool Catalog & Compliance Boundaries."""

from __future__ import annotations

from typing import Dict, List

NSE_BHAVCOPY_MCP_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
NSE_CMMKT_MCP_URL = "https://mcp.nseindia.in/cmmkt/mcp"

PROTOCOL_VERSION = "2025-11-25"

NSE_MCP_LICENSING_NOTICE = (
    "Official NSE India MCP servers (informational, non-commercial research use only; "
    "no AI model training/fine-tuning; not for real-time automated trading; 1-3 min intraday delay)."
)

# Verified datasets NOT supplied by NSE MCP (must continue using dedicated providers)
DATASETS_NOT_IN_NSE_MCP: Dict[str, str] = {
    "fii_dii_flows": "NSE fiidiiTradeReact / NSDL/CDSL disclosures",
    "derivatives_participant_oi": "NSE Clearing fao_participant_oi CSV",
    "delivery_qty_pct": "NSE sec_bhavdata_full CSV (hot MCP cache has deliveryQty=0)",
    "bulk_block_deals": "NSE large-deals disclosure API",
    "corporate_announcements_full": "NSE/BSE corporate-announcements & Reg-30 PDFs",
    "tenders_and_global_news": "CPPP / GeM / PIB / RBI / Global RSS Registry",
}

BHAVCOPY_TOOLS: List[str] = [
    "get_stock_history",
    "get_index_history",
    "get_index_snapshot",
    "get_index_performance",
    "get_index_movers",
    "get_index_valuation",
    "compare_indices",
    "get_market_breadth",
    "get_market_mood",
    "get_top_by_volume",
    "get_top_movers",
    "get_bulk_quote",
    "get_ltp_by_date",
    "get_volume_analysis",
    "moving_average",
    "get_volatility",
    "get_price_performance",
    "get_52_week_high_low",
    "get_stock_vs_index",
    "compare_stocks",
    "get_corporate_actions",
    "search_symbols",
    "nse_lookup_symbol",
    "get_cache_status",
]

CMMKT_TOOLS: List[str] = [
    "cm_get_stock_quote",
    "cm_get_index_quote",
    "cm_get_live_indices",
    "cm_get_equity_stocks",
    "cm_get_sme_stocks",
    "cm_get_call_auction_stocks",
    "cm_get_bond_stocks",
    "cm_get_live_market_data",
    "cm_get_live_gainers",
    "cm_get_live_losers",
    "nse_get_gainers",
    "nse_get_losers",
    "nse_get_market_movers",
    "cm_get_data_status",
    "cm_get_allstocks_status",
    "cm_get_market_wrap",
    "cm_get_open_bell",
    "cm_get_closing_bell",
]

# Yahoo index ticker -> Official NSE Index Name mapping
YAHOO_TO_NSE_INDEX: Dict[str, str] = {
    "^NSEI": "NIFTY 50",
    "^NSEBANK": "NIFTY BANK",
    "^CRSMID": "NIFTY MIDCAP 100",
    "^CNXSC": "NIFTY SMALLCAP 100",
    "^CNXIT": "NIFTY IT",
    "^CNXAUTO": "NIFTY AUTO",
    "^CNXPHARMA": "NIFTY PHARMA",
    "^CNXMETAL": "NIFTY METAL",
    "^CNXFMCG": "NIFTY FMCG",
    "^CNXENERGY": "NIFTY ENERGY",
    "^CNXINFRA": "NIFTY INFRA",
    "^CNXPSUBANK": "NIFTY PSU BANK",
    "^CNXREALTY": "NIFTY REALTY",
    "^CNXMEDIA": "NIFTY MEDIA",
}
