"""Stateless HTTP JSON-RPC 2.0 Client for Official NSE India MCP Servers."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

import requests

from connectors.nse_mcp.tool_registry import (
    NSE_BHAVCOPY_MCP_URL,
    NSE_CMMKT_MCP_URL,
    PROTOCOL_VERSION,
)

logger = logging.getLogger(__name__)


class NSEMCPClient:
    """Thread-safe HTTP JSON-RPC 2.0 client communicating with official NSE MCP endpoints."""

    def __init__(
        self,
        bhavcopy_url: str = NSE_BHAVCOPY_MCP_URL,
        cmmkt_url: str = NSE_CMMKT_MCP_URL,
        timeout: int = 8,
    ) -> None:
        self.bhavcopy_url = bhavcopy_url
        self.cmmkt_url = cmmkt_url
        self.timeout = timeout
        self._req_id = 0
        self._headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": "CommonSenseIBI-Research/1.0 (Informational Non-Commercial)",
        }

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    @staticmethod
    def _unwrap_mcp_result(rpc_payload: Dict[str, Any]) -> Optional[Any]:
        if not isinstance(rpc_payload, dict) or rpc_payload.get("error"):
            return None
        res = rpc_payload.get("result")
        if not isinstance(res, dict):
            return res
        if res.get("isError"):
            return None
        content = res.get("content")
        if isinstance(content, list) and content:
            txt = content[0].get("text") if isinstance(content[0], dict) else None
            if isinstance(txt, str):
                s = txt.strip()
                if s.startswith("{") or s.startswith("["):
                    try:
                        return json.loads(s)
                    except Exception:
                        return {"raw_text": txt}
                return {"raw_text": txt}
        return res

    def _post_rpc(self, url: str, method: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        body = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params if params is not None else {},
        }
        try:
            resp = requests.post(url, json=body, headers=self._headers, timeout=self.timeout)
            if resp.status_code != 200:
                logger.debug("NSE MCP %s returned HTTP %s", method, resp.status_code)
                return None
            return resp.json()
        except Exception as exc:
            logger.debug("NSE MCP request failed (%s -> %s): %s", method, url, exc)
            return None

    def initialize(self, server: str = "bhavcopy") -> Optional[Dict[str, Any]]:
        url = self.cmmkt_url if server == "cmmkt" else self.bhavcopy_url
        rpc = self._post_rpc(
            url,
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "common-sense-ibi", "version": "1.0"},
            },
        )
        return (rpc or {}).get("result")

    def list_tools(self, server: str = "bhavcopy") -> list[Dict[str, Any]]:
        url = self.cmmkt_url if server == "cmmkt" else self.bhavcopy_url
        rpc = self._post_rpc(url, "tools/list", {})
        result = (rpc or {}).get("result") or {}
        return list(result.get("tools") or [])

    def call_tool(
        self,
        server: str,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
    ) -> Optional[Any]:
        url = self.cmmkt_url if server == "cmmkt" else self.bhavcopy_url
        rpc = self._post_rpc(
            url,
            "tools/call",
            {"name": tool_name, "arguments": arguments or {}},
        )
        if not rpc:
            return None
        return self._unwrap_mcp_result(rpc)
