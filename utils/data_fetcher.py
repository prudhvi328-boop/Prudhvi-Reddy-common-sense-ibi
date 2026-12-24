"""Live Daily + Intraday (5m/15m) NSE Data Fetcher, Market Cap Lookup & Delivery Bhavcopy Loader."""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import pandas as pd
import requests

from config.settings import BASE_DIR, CACHE_DIR, UNIVERSE_CSV_PATH, Settings, settings

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))
SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"
MARKET_CAPS_CACHE = CACHE_DIR / "market_caps.json"

try:
    import yfinance as yf  # type: ignore
    HAS_YFINANCE = True
except ImportError:
    HAS_YFINANCE = False


class DataFetcher:
    """Fetches 1Y daily OHLCV (for 200 DMA + 1/3/5/10D), 5m/15m intraday OHLCV, market caps, and NSE delivery bhavcopy."""

    YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    NSE_BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
    NSE_EQUITY_L_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

    def __init__(self, cfg: Settings = settings, use_nse_mcp: bool = True) -> None:
        self.cfg = cfg
        self.use_nse_mcp = use_nse_mcp
        self.cache_dir = CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._sector_cfg = self._load_sector_cfg()
        self._mcap_cache = self._load_mcap_cache()

    @staticmethod
    def _load_sector_cfg() -> dict:
        if SECTOR_INDICES_PATH.exists():
            try:
                return json.loads(SECTOR_INDICES_PATH.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    @staticmethod
    def _load_mcap_cache() -> Dict[str, dict]:
        if MARKET_CAPS_CACHE.exists():
            try:
                return json.loads(MARKET_CAPS_CACHE.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_mcap_cache(self) -> None:
        try:
            MARKET_CAPS_CACHE.write_text(json.dumps(self._mcap_cache, indent=2), encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def to_yahoo_symbol(symbol: str) -> str:
        s = symbol.strip().upper()
        if s.startswith("^") or "=" in s or s.endswith(".NS") or s.endswith(".BO"):
            return s
        return f"{s}.NS"

    @staticmethod
    def _parse_yahoo_chart(payload: dict) -> pd.DataFrame:
        result = payload.get("chart", {}).get("result")
        if not result:
            return pd.DataFrame()
        data = result[0]
        timestamps = data.get("timestamp", [])
        quote = data.get("indicators", {}).get("quote", [{}])[0]
        meta = data.get("meta") or {}
        if not timestamps or not quote:
            return pd.DataFrame()
        df = pd.DataFrame(
            {
                "Date": pd.to_datetime(timestamps, unit="s").tz_localize(None),
                "Open": quote.get("open", []),
                "High": quote.get("high", []),
                "Low": quote.get("low", []),
                "Close": quote.get("close", []),
                "Volume": quote.get("volume", []),
            }
        )
        # Yahoo Finance often leaves today's final daily bar Close as None after market close
        # while populating meta.regularMarketPrice and meta.regularMarketTime for the exact same date.
        reg_px = meta.get("regularMarketPrice")
        reg_ts = meta.get("regularMarketTime")
        if not df.empty and reg_px is not None and reg_ts is not None:
            last_idx = df.index[-1]
            last_bar_date = (pd.Timestamp(df.loc[last_idx, "Date"]) + pd.Timedelta(hours=5, minutes=30)).date()
            reg_date = (pd.to_datetime(int(reg_ts), unit="s") + pd.Timedelta(hours=5, minutes=30)).date()
            if (
                pd.isna(df.loc[last_idx, "Close"])
                and pd.notna(df.loc[last_idx, "Open"])
                and pd.notna(df.loc[last_idx, "High"])
                and pd.notna(df.loc[last_idx, "Low"])
                and last_bar_date == reg_date
                and float(reg_px) > 0
            ):
                df.loc[last_idx, "Close"] = float(reg_px)
        df = df.dropna(subset=["Open", "High", "Low", "Close"]).set_index("Date").sort_index()
        df["Volume"] = pd.to_numeric(df["Volume"], errors="coerce").fillna(0.0)
        return df

    def fetch_daily(self, symbol: str, range_str: str = "1y", use_cache: bool = True) -> pd.DataFrame:
        """Fetch daily OHLCV (default 1y for 200 DMA calculation) for an NSE symbol or index."""
        clean = symbol.strip().upper().replace("^", "IDX_").replace("=", "_")
        cache_path = self.cache_dir / f"daily_{clean}.csv"
        if use_cache and cache_path.exists():
            mtime = datetime.fromtimestamp(cache_path.stat().st_mtime)
            if datetime.now() - mtime < timedelta(hours=6):
                try:
                    cached = pd.read_csv(cache_path, index_col=0, parse_dates=True)
                    # Re-fetch if caller wants 1y (200 DMA) and cache only has short 6mo history
                    if range_str != "1y" or len(cached) >= 210:
                        return cached
                except Exception:
                    pass

        ysym = self.to_yahoo_symbol(symbol)
        df = pd.DataFrame()

        # Primary S1 NSE Official Bhavcopy MCP for NSE equities/indices (with graceful fallback)
        if self.use_nse_mcp:
            try:
                from connectors.nse_mcp import fetch_stock_ohlcv_mcp, is_nse_equity_candidate

                if is_nse_equity_candidate(symbol):
                    rng_months = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "2y": 24, "5y": 60}.get(range_str.lower(), 12)
                    df = fetch_stock_ohlcv_mcp(symbol, months=rng_months)
            except Exception as exc:
                logger.debug("NSE MCP daily fallback for %s: %s", symbol, exc)
                df = pd.DataFrame()

        if df.empty and HAS_YFINANCE:
            try:
                raw = yf.download(ysym, period=range_str, interval="1d", progress=False, threads=False)
                if isinstance(raw.columns, pd.MultiIndex):
                    raw.columns = raw.columns.get_level_values(0)
                if not raw.empty:
                    df = raw[["Open", "High", "Low", "Close", "Volume"]].dropna()
            except Exception:
                df = pd.DataFrame()

        if df.empty:
            try:
                resp = requests.get(
                    self.YAHOO_CHART_URL.format(symbol=ysym),
                    params={"range": range_str, "interval": "1d"},
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=10,
                )
                if resp.status_code == 200:
                    df = self._parse_yahoo_chart(resp.json())
                    if not df.empty:
                        df.index = df.index.normalize()
            except Exception:
                df = pd.DataFrame()

        if not df.empty:
            df.to_csv(cache_path)
        return df

    def fetch_intraday(self, symbol: str, interval: str = "5m", range_str: str = "5d") -> pd.DataFrame:
        """Fetch 5m or 15m intraday OHLCV for VWAP & opening behaviour checks."""
        ysym = self.to_yahoo_symbol(symbol)
        if HAS_YFINANCE:
            try:
                raw = yf.download(ysym, period=range_str, interval=interval, progress=False, threads=False)
                if isinstance(raw.columns, pd.MultiIndex):
                    raw.columns = raw.columns.get_level_values(0)
                if not raw.empty:
                    return raw[["Open", "High", "Low", "Close", "Volume"]].dropna()
            except Exception:
                pass

        try:
            resp = requests.get(
                self.YAHOO_CHART_URL.format(symbol=ysym),
                params={"range": range_str, "interval": interval},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10,
            )
            if resp.status_code == 200:
                return self._parse_yahoo_chart(resp.json())
        except Exception:
            pass
        return pd.DataFrame()

    def fetch_market_cap_cr(self, symbol: str, allow_network: bool = True) -> Optional[float]:
        """Fetch market cap in Rs Crore via yfinance/cache (returns None if unavailable)."""
        sym = symbol.strip().upper()
        cached = self._mcap_cache.get(sym)
        if isinstance(cached, dict) and cached.get("market_cap_cr"):
            try:
                ts = datetime.fromisoformat(cached["updated_at"])
                if datetime.now() - ts < timedelta(days=7):
                    return float(cached["market_cap_cr"])
            except Exception:
                pass

        if not allow_network or not HAS_YFINANCE:
            return None

        mcap_cr: Optional[float] = None
        try:
            ticker = yf.Ticker(self.to_yahoo_symbol(sym))
            fi = getattr(ticker, "fast_info", None)
            raw_mcap = fi.get("marketCap") if fi is not None and hasattr(fi, "get") else getattr(fi, "market_cap", None)
            if not raw_mcap:
                raw_mcap = (ticker.info or {}).get("marketCap")
            if raw_mcap and float(raw_mcap) > 0:
                mcap_cr = round(float(raw_mcap) / 1e7, 2)
        except Exception:
            mcap_cr = None

        if mcap_cr is not None:
            self._mcap_cache[sym] = {"market_cap_cr": mcap_cr, "updated_at": datetime.now().isoformat()}
            self._save_mcap_cache()
        return mcap_cr

    def resolve_fundamentals(self, symbols: List[str], allow_network: bool = True) -> Dict[str, dict]:
        """Build fundamentals map separating sector, market_cap_tier (incl. MICRO), cap_verified, and index_memberships."""
        cap_tiers_cfg = self._sector_cfg.get("cap_tiers", {})
        stock_to_sector = self._sector_cfg.get("stock_to_sector", {})
        cfg_memberships = self._sector_cfg.get("index_memberships", {})
        out: Dict[str, dict] = {}
        for s in symbols:
            sym = s.strip().upper()
            mcap_cr = self.fetch_market_cap_cr(sym, allow_network=allow_network)
            cfg_tier = cap_tiers_cfg.get(sym)
            sector = stock_to_sector.get(sym, "UNMAPPED / NSE CASH")

            cap_verified = False
            if mcap_cr is not None and mcap_cr > 0:
                cap_verified = True
                if mcap_cr >= 20_000.0:
                    tier = "LARGE"
                elif mcap_cr >= 5_000.0:
                    tier = "MID"
                elif mcap_cr >= 500.0:
                    tier = "SMALL"
                else:
                    tier = "MICRO"
            elif cfg_tier in ("LARGE", "MID", "SMALL", "MICRO"):
                tier = str(cfg_tier)
                cap_verified = True
            else:
                tier = "UNVERIFIED"

            raw_idx = cfg_memberships.get(sym, [])
            memberships: List[str] = list(raw_idx) if isinstance(raw_idx, list) else []
            if sector != "UNMAPPED / NSE CASH" and sector not in memberships:
                memberships.append(sector)

            entry: dict = {
                "sector": sector,
                "market_cap_tier": tier,
                "cap_verified": cap_verified,
                "index_memberships": memberships,
            }
            if mcap_cr is not None:
                entry["market_cap_cr"] = mcap_cr
            if cfg_tier:
                entry["configured_cap_tier"] = cfg_tier
            out[sym] = entry
        return out

    @staticmethod
    def fetch_market_breadth(date_iso: Optional[str] = None) -> Optional[dict]:
        """Fetch official all-NSE market breadth (advances/declines/unchanged) via NSE Bhavcopy MCP."""
        try:
            from connectors.nse_mcp import fetch_market_breadth_mcp

            return fetch_market_breadth_mcp(date_iso=date_iso)
        except Exception:
            return None

    @staticmethod
    def fetch_live_cm_quote(symbol: str) -> Optional[dict]:
        """Fetch delayed ~1-3m NSE CM stock quote via NSE CM Market MCP."""
        try:
            from connectors.nse_mcp import fetch_live_stock_quote_mcp

            return fetch_live_stock_quote_mcp(symbol)
        except Exception:
            return None

    def fetch_indices_map(self, tickers_map: Dict[str, str]) -> Dict[str, pd.DataFrame]:
        """Fetch 1Y daily OHLCV for a mapping of index display names to Yahoo tickers."""
        out: Dict[str, pd.DataFrame] = {}
        for name, ticker in tickers_map.items():
            range_str = "1y" if name == "NIFTY 50" else "3mo"
            df = self.fetch_daily(ticker, range_str=range_str)
            if not df.empty:
                out[name] = df
        return out

    @staticmethod
    def fetch_market_breadth(date_iso: Optional[str] = None) -> Optional[dict]:
        """Fetch official all-NSE market breadth (advances/declines/unchanged) via NSE Bhavcopy MCP."""
        try:
            from connectors.nse_mcp import fetch_market_breadth_mcp

            return fetch_market_breadth_mcp(date_iso=date_iso)
        except Exception:
            return None

    @staticmethod
    def fetch_live_cm_quote(symbol: str) -> Optional[dict]:
        """Fetch delayed ~1-3m NSE CM stock quote via NSE CM Market MCP."""
        try:
            from connectors.nse_mcp import fetch_live_stock_quote_mcp

            return fetch_live_stock_quote_mcp(symbol)
        except Exception:
            return None

    def fetch_nse_delivery_bhavcopy(self) -> tuple[str, Dict[str, dict]]:
        """Attempt to fetch latest official NSE sec_bhavdata_full CSV for delivery qty & %."""
        headers = {"User-Agent": "Mozilla/5.0"}
        now_ist = datetime.now(IST).date()
        for delta in range(0, 6):
            dt = now_ist - timedelta(days=delta)
            if dt.weekday() >= 5:
                continue
            url = self.NSE_BHAV_URL.format(ddmmyyyy=dt.strftime("%d%m%Y"))
            try:
                resp = requests.get(url, headers=headers, timeout=10)
                if resp.status_code == 200 and "DELIV_PER" in resp.text:
                    dt_str = dt.strftime("%Y-%m-%d")
                    out: Dict[str, dict] = {}
                    reader = csv.DictReader(io.StringIO(resp.text))
                    for raw in reader:
                        row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items() if k}
                        if row.get("SERIES") != "EQ":
                            continue
                        sym = str(row.get("SYMBOL", "")).upper()
                        if not sym:
                            continue
                        try:
                            deliv_per = float(row.get("DELIV_PER") or 0.0)
                            deliv_qty = int(float(row.get("DELIV_QTY") or 0))
                            trd_qty = int(float(row.get("TTL_TRD_QNTY") or 0))
                        except ValueError:
                            continue
                        out[sym] = {
                            "delivery_pct": deliv_per,
                            "delivery_qty": deliv_qty,
                            "traded_qty": trd_qty,
                            "date": dt_str,
                        }
                    if out:
                        return dt_str, out
            except Exception as exc:
                logger.debug("NSE delivery bhavcopy fetch skipped for %s: %s", dt, exc)
        return "", {}

    def fetch_nse_universe_symbols(self, mode: str = "watchlist", limit: int = 80) -> tuple[str, List[str]]:
        """Resolve symbol universe (local CSV / NSE EQUITY_L / sector_indices watchlist)."""
        if mode == "broad":
            if UNIVERSE_CSV_PATH.exists():
                try:
                    df = pd.read_csv(UNIVERSE_CSV_PATH)
                    col = next((c for c in df.columns if c.upper() == "SYMBOL"), df.columns[0])
                    syms = [str(s).strip().upper() for s in df[col].dropna().tolist() if str(s).strip()]
                    if syms:
                        return f"Local NSE Universe CSV ({len(syms)} symbols, capped at {limit})", syms[:limit]
                except Exception:
                    pass
            try:
                resp = requests.get(self.NSE_EQUITY_L_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
                if resp.status_code == 200 and "SYMBOL" in resp.text:
                    reader = csv.DictReader(io.StringIO(resp.text))
                    syms = [str(r.get("SYMBOL", "")).strip().upper() for r in reader if r.get("SERIES", "").strip() == "EQ"]
                    if syms:
                        return f"NSE Listed Equities (sampled first {min(limit, len(syms))} of {len(syms)})", syms[:limit]
            except Exception:
                pass

        syms = sorted(self._sector_cfg.get("stock_to_sector", {}).keys())
        if syms:
            return f"Configured Multi-Sector NSE Watchlist ({len(syms)} symbols)", syms[:limit]
        return "Default Watchlist", ["BEL", "RVNL", "EXIDEIND", "ARE&M", "BAJAJ-AUTO", "TRENT", "TCS", "SUNPHARMA"]
