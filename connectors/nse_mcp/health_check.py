"""Health Check & Honest Missing-Dataset Disclosure for Official NSE India MCP Servers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from connectors.nse_mcp.client import NSEMCPClient
from connectors.nse_mcp.tool_registry import (
    DATASETS_NOT_IN_NSE_MCP,
    NSE_BHAVCOPY_MCP_URL,
    NSE_CMMKT_MCP_URL,
    NSE_MCP_LICENSING_NOTICE,
)

IST = timezone(timedelta(hours=5, minutes=30))


def check_nse_mcp_health(
    enable_live: bool = True,
    client: NSEMCPClient | None = None,
) -> Dict[str, Any]:
    """Verify reachability of both NSE MCP servers without blocking if offline or unavailable."""
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    if not enable_live:
        return {
            "checked_at": now_ist,
            "bhavcopy": {"url": NSE_BHAVCOPY_MCP_URL, "status": "OFFLINE_SKIPPED", "server": "nse-bhavcopy-redis-mcp"},
            "cmmkt": {"url": NSE_CMMKT_MCP_URL, "status": "OFFLINE_SKIPPED", "server": "cm-market-mcp"},
            "healthy": False,
            "licensing_notice": NSE_MCP_LICENSING_NOTICE,
            "gaps_handled_elsewhere": DATASETS_NOT_IN_NSE_MCP,
        }

    cli = client or NSEMCPClient(timeout=5)
    b_init = cli.initialize("bhavcopy")
    c_init = cli.initialize("cmmkt")
    b_ok = isinstance(b_init, dict) and bool(b_init.get("serverInfo"))
    c_ok = isinstance(c_init, dict) and bool(c_init.get("serverInfo"))

    return {
        "checked_at": now_ist,
        "bhavcopy": {
            "url": NSE_BHAVCOPY_MCP_URL,
            "status": "OK" if b_ok else "UNAVAILABLE",
            "server": (b_init.get("serverInfo") or {}).get("name", "nse-bhavcopy-redis-mcp") if b_ok else "Unavailable",
        },
        "cmmkt": {
            "url": NSE_CMMKT_MCP_URL,
            "status": "OK" if c_ok else "UNAVAILABLE",
            "server": (c_init.get("serverInfo") or {}).get("name", "cm-market-mcp") if c_ok else "Unavailable",
        },
        "healthy": b_ok or c_ok,
        "licensing_notice": NSE_MCP_LICENSING_NOTICE,
        "gaps_handled_elsewhere": DATASETS_NOT_IN_NSE_MCP,
    }
