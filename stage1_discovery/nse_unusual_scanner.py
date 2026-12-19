"""Primary S1 NSE Full-Market Unusual Volume & Delivery Scanner (sec_bhavdata_full).

Uses official NSE security-wise delivery bhavcopies across ALL ~2,000+ NSE EQ stocks
to compute true S1 RVOL, Turnover (Cr), Delivery %, Delivery Ratio, Delivery Deviation,
and Close Location Value (CLV) — replacing reliance on third-party aggregators.

Also provides verified research hyperlinks:
- Screener.in (Fundamentals & Quarterly Shareholding)
- TradingView (Multi-timeframe Monthly/Weekly/Daily charts)
- NSE Official Quote (Filings, Delivery, Surveillance Status)
- GreyOak (Optional secondary reference)
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

import pandas as pd
import requests

from config.settings import CACHE_DIR

IST = timezone(timedelta(hours=5, minutes=30))
NSE_BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
ETF_NAME_TOKENS = ("BEES", "ETF", "IETF", "GILT", "LIQUID", "NIFTYADD")


def screener_url(symbol: str) -> str:
    return f"https://www.screener.in/company/{quote(symbol.strip().upper(), safe='')}/consolidated/"


def tradingview_url(symbol: str) -> str:
    return f"https://www.tradingview.com/chart/?symbol={quote('NSE:' + symbol.strip().upper(), safe='')}"


def gocharting_url(symbol: str) -> str:
    return f"https://gocharting.com/terminal?ticker={quote('NSE:' + symbol.strip().upper(), safe=':')}"


def nse_quote_url(symbol: str) -> str:
    return f"https://www.nseindia.com/get-quotes/equity?symbol={quote(symbol.strip().upper(), safe='')}"


@dataclass
class NSEUnusualItem:
    symbol: str
    trade_date: str
    close_price: float
    prev_close: float
    change_1d_pct: float
    traded_qty: int
    turnover_cr: float
    delivery_qty: Optional[int]
    delivery_pct: Optional[float]
    rvol: Optional[float]
    delivery_ratio: Optional[float]
    delivery_dev_pp: Optional[float]
    clv: Optional[float]
    screener_url: str
    tradingview_url: str
    nse_url: str
    is_quality_eligible: bool
    exclusion_reason: str = ""
    source: str = "NSE Official Bhavcopy (S1)"
    gocharting_url: str = ""

    def __post_init__(self) -> None:
        if not self.gocharting_url:
            self.gocharting_url = gocharting_url(self.symbol)


def parse_bhavcopy_eq_rows(csv_text: str, trade_date_iso: str) -> Dict[str, dict]:
    """Parse NSE sec_bhavdata_full CSV into per-symbol dicts (EQ series + non-EQ tagged)."""
    out: Dict[str, dict] = {}
    reader = csv.DictReader(io.StringIO(csv_text))
    for raw in reader:
        row = {str(k).strip().upper(): str(v).strip() for k, v in raw.items() if k}
        sym = row.get("SYMBOL", "").upper()
        series = row.get("SERIES", "").upper()
        if not sym or series not in ("EQ", "BE", "BZ", "SM", "ST"):
            continue
        try:
            prev_c = float(row.get("PREV_CLOSE") or 0.0)
            op = float(row.get("OPEN_PRICE") or 0.0)
            hi = float(row.get("HIGH_PRICE") or 0.0)
            lo = float(row.get("LOW_PRICE") or 0.0)
            cl = float(row.get("CLOSE_PRICE") or 0.0)
            qty = int(float(row.get("TTL_TRD_QNTY") or 0))
            turn_lacs = float(row.get("TURNOVER_LACS") or 0.0)
        except ValueError:
            continue

        deliv_raw = row.get("DELIV_QTY", "-")
        pct_raw = row.get("DELIV_PER", "-")
        deliv_qty: Optional[int] = None
        deliv_pct: Optional[float] = None
        if deliv_raw not in ("-", "", "NA") and pct_raw not in ("-", "", "NA"):
            try:
                deliv_qty = int(float(deliv_raw))
                deliv_pct = float(pct_raw)
            except ValueError:
                pass

        chg_pct = round(((cl / prev_c) - 1.0) * 100.0, 2) if prev_c > 0 else 0.0
        span = hi - lo
        clv = round(((cl - lo) - (hi - cl)) / span, 3) if span > 0 else None

        out[sym] = {
            "symbol": sym,
            "series": series,
            "trade_date": trade_date_iso,
            "open": op,
            "high": hi,
            "low": lo,
            "close": cl,
            "prev_close": prev_c,
            "change_1d_pct": chg_pct,
            "traded_qty": qty,
            "turnover_cr": round(turn_lacs / 100.0, 2),
            "delivery_qty": deliv_qty,
            "delivery_pct": deliv_pct,
            "clv": clv,
        }
    return out


def fetch_recent_nse_bhavcopies(
    sessions_needed: int = 8,
    enable_live: bool = True,
    cache_dir: Optional[Path] = None,
) -> List[Tuple[str, Dict[str, dict]]]:
    """Load/cache up to `sessions_needed` recent completed NSE sec_bhavdata_full CSVs."""
    cdir = cache_dir or CACHE_DIR
    cdir.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    today = datetime.now(IST).date()

    sessions: List[Tuple[str, Dict[str, dict]]] = []
    for offset in range(0, 24):
        if len(sessions) >= sessions_needed:
            break
        d: date = today - timedelta(days=offset)
        if d.weekday() >= 5:
            continue
        ddmmyyyy = d.strftime("%d%m%Y")
        iso_dt = d.isoformat()
        cache_file = cdir / f"sec_bhavdata_full_{ddmmyyyy}.csv"

        csv_text: Optional[str] = None
        if cache_file.exists():
            csv_text = cache_file.read_text(encoding="utf-8", errors="ignore")
        elif enable_live:
            try:
                resp = requests.get(
                    NSE_BHAV_URL.format(ddmmyyyy=ddmmyyyy),
                    headers=headers,
                    timeout=10,
                )
                if resp.status_code == 200 and "DELIV_PER" in resp.text:
                    csv_text = resp.text
                    cache_file.write_text(csv_text, encoding="utf-8")
            except Exception:
                csv_text = None

        if csv_text:
            parsed = parse_bhavcopy_eq_rows(csv_text, iso_dt)
            if parsed:
                sessions.append((iso_dt, parsed))

    return sessions


def scan_nse_s1_unusual_volume(
    sessions: Optional[List[Tuple[str, Dict[str, dict]]]] = None,
    enable_live: bool = True,
    min_price: float = 50.0,
    min_turnover_cr: float = 2.0,
    min_rvol: float = 1.8,
    top_n: int = 30,
) -> Dict[str, object]:
    """Scan all NSE securities from official S1 bhavcopies for unusual volume + delivery."""
    loaded = sessions if sessions is not None else fetch_recent_nse_bhavcopies(sessions_needed=8, enable_live=enable_live)
    if not loaded:
        return {
            "source": "NSE Official Bhavcopy (Unavailable)",
            "trade_date": "",
            "baseline_sessions": 0,
            "total_securities": 0,
            "items": [],
        }

    latest_date, latest_map = loaded[0]
    prior_maps = [m for _, m in loaded[1:]]

    items: List[NSEUnusualItem] = []
    for sym, cur in latest_map.items():
        series = cur["series"]
        cl = float(cur["close"])
        turn_cr = float(cur["turnover_cr"])
        qty = int(cur["traded_qty"])

        hist_rows = [pm[sym] for pm in prior_maps if sym in pm and pm[sym]["traded_qty"] > 0]
        rvol: Optional[float] = None
        deliv_ratio: Optional[float] = None
        deliv_dev_pp: Optional[float] = None

        if hist_rows:
            avg_qty = sum(r["traded_qty"] for r in hist_rows) / len(hist_rows)
            if avg_qty > 0:
                rvol = round(qty / avg_qty, 2)
            deliv_hist = [r for r in hist_rows if r.get("delivery_qty") is not None and r.get("delivery_pct") is not None]
            if deliv_hist and cur.get("delivery_qty") is not None and cur.get("delivery_pct") is not None:
                avg_dq = sum(int(r["delivery_qty"]) for r in deliv_hist) / len(deliv_hist)
                avg_dp = sum(float(r["delivery_pct"]) for r in deliv_hist) / len(deliv_hist)
                if avg_dq > 0:
                    deliv_ratio = round(int(cur["delivery_qty"]) / avg_dq, 2)
                deliv_dev_pp = round(float(cur["delivery_pct"]) - avg_dp, 1)

        excl: List[str] = []
        if series != "EQ":
            excl.append(f"Non-EQ series ({series})")
        if any(tok in sym for tok in ETF_NAME_TOKENS) or sym.startswith("NIFTY"):
            excl.append("ETF / Index Fund")
        if cl < min_price:
            excl.append(f"Price Rs {cl:.2f} < Rs {min_price:.0f}")
        if turn_cr < min_turnover_cr:
            excl.append(f"Turnover Rs {turn_cr:.2f} Cr < Rs {min_turnover_cr:.1f} Cr")

        # Keep items with unusual RVOL (or when only 1 session exists, top turnover/delivery movers)
        qualifies_unusual = (rvol is not None and rvol >= min_rvol) or (not prior_maps and turn_cr >= 25.0)
        if not qualifies_unusual:
            continue

        items.append(
            NSEUnusualItem(
                symbol=sym,
                trade_date=latest_date,
                close_price=cl,
                prev_close=float(cur["prev_close"]),
                change_1d_pct=float(cur["change_1d_pct"]),
                traded_qty=qty,
                turnover_cr=turn_cr,
                delivery_qty=cur.get("delivery_qty"),
                delivery_pct=cur.get("delivery_pct"),
                rvol=rvol,
                delivery_ratio=deliv_ratio,
                delivery_dev_pp=deliv_dev_pp,
                clv=cur.get("clv"),
                screener_url=screener_url(sym),
                tradingview_url=tradingview_url(sym),
                nse_url=nse_quote_url(sym),
                is_quality_eligible=not bool(excl),
                exclusion_reason="; ".join(excl),
            )
        )

    items.sort(
        key=lambda x: (
            0 if x.is_quality_eligible else 1,
            -(x.rvol or 0.0),
            -x.turnover_cr,
            x.symbol,
        )
    )

    return {
        "source": f"NSE Official Bhavcopy S1 ({len(loaded)} session baseline)",
        "trade_date": latest_date,
        "baseline_sessions": len(prior_maps),
        "total_securities": len(latest_map),
        "items": items[:top_n],
    }
