"""TTL Disk & In-Memory Cache for NSE India MCP Responses."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Optional

from config.settings import CACHE_DIR

NSE_MCP_CACHE_DIR = CACHE_DIR / "nse_mcp"
_MEM_CACHE: dict[str, tuple[float, Any]] = {}


def _cache_key(namespace: str, params: dict) -> str:
    raw = f"{namespace}|{json.dumps(params, sort_keys=True, default=str)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def get_cached(namespace: str, params: dict, ttl_seconds: int = 3600) -> Optional[Any]:
    if ttl_seconds <= 0:
        return None
    key = _cache_key(namespace, params)
    now = time.time()

    mem = _MEM_CACHE.get(key)
    if mem and (now - mem[0]) < ttl_seconds:
        return mem[1]

    f = NSE_MCP_CACHE_DIR / f"{namespace}_{key}.json"
    if not f.exists():
        return None
    try:
        if (now - f.stat().st_mtime) >= ttl_seconds:
            return None
        payload = json.loads(f.read_text(encoding="utf-8"))
        _MEM_CACHE[key] = (now, payload)
        return payload
    except Exception:
        return None


def set_cached(namespace: str, params: dict, payload: Any) -> None:
    if payload is None:
        return
    key = _cache_key(namespace, params)
    _MEM_CACHE[key] = (time.time(), payload)
    try:
        NSE_MCP_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        f = NSE_MCP_CACHE_DIR / f"{namespace}_{key}.json"
        f.write_text(json.dumps(payload, default=str), encoding="utf-8")
    except Exception:
        pass


def clear_memory_cache() -> None:
    _MEM_CACHE.clear()
