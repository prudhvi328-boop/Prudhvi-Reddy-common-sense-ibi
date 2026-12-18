"""Live GreyOak Capital NSE Market Movers Fetcher (Unusual Volume & Gainers).

Pulls public SSR market mover tables from:
  https://greyoakcapital.com/movers?asset=equities&market=NSE&mode=unusual&period=1d&view=overview
and caches results locally so we never spam requests.
Applies Common Sense hygiene (separates liquid mainboard equities from -BZ/-BE penny traps).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from config.settings import DATA_DIR

IST = timezone(timedelta(hours=5, minutes=30))
GREYOAK_BASE_URL = "https://greyoakcapital.com"
GREYOAK_UNUSUAL_URL = "https://greyoakcapital.com/movers?asset=equities&market=NSE&mode=unusual&period=1d&view=overview"
GREYOAK_CACHE_PATH = DATA_DIR / "cache" / "greyoak_unusual_volume.json"


def greyoak_stock_url(symbol: str) -> str:
    """Return direct GreyOak stock research URL for an NSE symbol."""
    clean = symbol.strip().upper()
    return f"{GREYOAK_BASE_URL}/stocks/{clean}"


@dataclass
class GreyOakMoverItem:
    symbol: str
    company_name: str
    price: Optional[float]
    change_1d_pct: Optional[float]
    volume_display: str
    rvol_ratio: Optional[float]
    rvol_display: str
    rank_delta: str
    sector: str
    greyoak_url: str
    is_quality_eligible: bool
    exclusion_reason: str = ""


def _parse_rupee_price(txt: str) -> Optional[float]:
    cleaned = re.sub(r"[^0-9.]", "", txt or "")
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def _parse_pct(txt: str) -> Optional[float]:
    cleaned = re.sub(r"[^0-9.+-]", "", txt or "")
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def _parse_rvol(txt: str) -> Optional[float]:
    cleaned = re.sub(r"[^0-9.]", "", txt or "")
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_greyoak_movers_html(html: str, min_price: float = 50.0) -> List[GreyOakMoverItem]:
    """Parse GreyOak Market Movers SSR HTML table into structured GreyOakMoverItem records."""
    soup = BeautifulSoup(html, "html.parser")
    items: List[GreyOakMoverItem] = []
    seen = set()

    for tr in soup.select("table tbody tr"):
        link = tr.find("a", href=True)
        if not link:
            continue
        href = str(link["href"])
        if "/stocks/" not in href:
            continue
        sym = href.rsplit("/stocks/", 1)[-1].split("?")[0].strip().upper()
        if not sym or sym in seen:
            continue
        seen.add(sym)

        cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
        raw_name = cells[0] if len(cells) > 0 else sym
        company = raw_name[len(sym):].strip() if raw_name.upper().startswith(sym) else raw_name
        price = _parse_rupee_price(cells[1]) if len(cells) > 1 else None
        chg_pct = _parse_pct(cells[2]) if len(cells) > 2 else None
        vol_disp = cells[3] if len(cells) > 3 else ""
        rvol_disp = cells[4] if len(cells) > 4 else ""
        rvol_val = _parse_rvol(rvol_disp)
        rank_delta = cells[5] if len(cells) > 5 else ""
        sector = cells[-1] if len(cells) > 6 else "Unknown"

        # Common Sense quality hygiene: exclude -BZ/-BE surveillance & sub-Rs 50 penny spikes
        excl_reasons: List[str] = []
        if sym.endswith(("-BZ", "-BE", "-SM", "-ST")):
            excl_reasons.append("Surveillance/Restricted or SME series")
        if price is not None and price < min_price:
            excl_reasons.append(f"Price Rs {price:.2f} < Rs {min_price:.0f} floor")

        items.append(
            GreyOakMoverItem(
                symbol=sym,
                company_name=company or sym,
                price=price,
                change_1d_pct=chg_pct,
                volume_display=vol_disp,
                rvol_ratio=rvol_val,
                rvol_display=rvol_disp,
                rank_delta=rank_delta,
                sector=sector or "Unknown",
                greyoak_url=greyoak_stock_url(sym),
                is_quality_eligible=not bool(excl_reasons),
                exclusion_reason="; ".join(excl_reasons),
            )
        )
    return items


def fetch_greyoak_unusual_volume(
    enable_live: bool = True,
    max_cache_age_minutes: int = 20,
    min_price: float = 50.0,
) -> Dict[str, object]:
    """Fetch NSE Unusual Volume movers from GreyOak Capital with polite local caching."""
    GREYOAK_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if GREYOAK_CACHE_PATH.exists():
        try:
            cached = json.loads(GREYOAK_CACHE_PATH.read_text(encoding="utf-8"))
            ts = datetime.fromisoformat(cached.get("fetched_at", ""))
            if not enable_live or (datetime.now(IST) - ts) < timedelta(minutes=max_cache_age_minutes):
                items = [GreyOakMoverItem(**x) for x in cached.get("items", [])]
                return {
                    "source": "GreyOak Capital (Cached)",
                    "source_url": GREYOAK_UNUSUAL_URL,
                    "fetched_at": cached.get("fetched_at"),
                    "items": items,
                }
        except Exception:
            pass

    if enable_live:
        try:
            resp = requests.get(
                GREYOAK_UNUSUAL_URL,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                timeout=12,
            )
            if resp.status_code == 200 and "/stocks/" in resp.text:
                items = parse_greyoak_movers_html(resp.text, min_price=min_price)
                fetched_at = datetime.now(IST).isoformat(timespec="seconds")
                GREYOAK_CACHE_PATH.write_text(
                    json.dumps(
                        {
                            "fetched_at": fetched_at,
                            "source_url": GREYOAK_UNUSUAL_URL,
                            "items": [asdict(i) for i in items],
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                return {
                    "source": "GreyOak Capital (Live NSE Unusual Volume)",
                    "source_url": GREYOAK_UNUSUAL_URL,
                    "fetched_at": fetched_at,
                    "items": items,
                }
        except Exception:
            pass

    if GREYOAK_CACHE_PATH.exists():
        try:
            cached = json.loads(GREYOAK_CACHE_PATH.read_text(encoding="utf-8"))
            items = [GreyOakMoverItem(**x) for x in cached.get("items", [])]
            return {
                "source": "GreyOak Capital (Stale Cache Fallback)",
                "source_url": GREYOAK_UNUSUAL_URL,
                "fetched_at": cached.get("fetched_at"),
                "items": items,
            }
        except Exception:
            pass

    return {
        "source": "GreyOak Capital (Unavailable)",
        "source_url": GREYOAK_UNUSUAL_URL,
        "fetched_at": None,
        "items": [],
    }
