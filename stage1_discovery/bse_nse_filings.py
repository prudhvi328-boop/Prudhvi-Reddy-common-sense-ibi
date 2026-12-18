"""Stage 1A: Exchange Filings Discovery (NSE Announcements + BSE Filings with Rich Descriptions)."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import requests

from config.settings import BASE_DIR, settings

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))
KEYWORDS_PATH = BASE_DIR / "config" / "event_keywords.json"

NSE_HOME = "https://www.nseindia.com"
NSE_ANN_URL = "https://www.nseindia.com/api/corporate-announcements?index=equities"
NSE_BM_URL = "https://www.nseindia.com/api/corporate-board-meetings?index=equities"


def _load_keywords() -> Dict[str, List[str]]:
    if KEYWORDS_PATH.exists():
        return json.loads(KEYWORDS_PATH.read_text(encoding="utf-8"))
    return {}


def _kw_match(kw: str, text_low: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])", text_low))


def _classify_headline(text: str, keywords: Dict[str, List[str]]) -> tuple[str, str]:
    low = text.lower()
    for kw in keywords.get("negative_triggers", []):
        if _kw_match(kw, low):
            return "negative_event", "negative"
    for cat in (
        "company_orders",
        "financial_results",
        "corporate_developments",
        "government_decisions",
        "global_developments",
        "institutional_activity",
        "sector_developments",
        "corporate_actions",
    ):
        for kw in keywords.get(cat, []):
            if _kw_match(kw, low):
                return cat, "positive"
    return "general_update", "ambiguous"


def _hint_from_attachment_url(url: str) -> str:
    """Extract readable topic hint from NSE attachment PDF filename when text is generic boilerplate."""
    if not url:
        return ""
    fname = url.rstrip("/").rsplit("/", 1)[-1]
    stem = re.sub(r"\.(pdf|xml|zip)$", "", fname, flags=re.IGNORECASE)
    # Strip leading symbol + 14-digit timestamp prefix (e.g. RELAXO_16122026210128_)
    stem = re.sub(r"^[A-Z0-9&-]+_\d{8,14}_", "", stem)
    # Strip trailing boilerplate words and camelCase split
    stem = re.sub(r"[_-]+", " ", stem).strip()
    stem = re.sub(r"([a-z])([A-Z])", r"\1 \2", stem).strip()
    if len(stem) < 4 or stem.lower() in ("outcome", "intimation", "submission", "letter"):
        return ""
    return stem


def _format_filing_headline(desc: str, txt: str, attch_url: str) -> str:
    """Build a clear catalyst description without truncating useful detail to bare boilerplate."""
    clean_txt = re.sub(r"\s+", " ", txt).strip()
    # Remove redundant NSE boilerplate prefix if real detail follows
    clean_txt = re.sub(
        r"^.*?\bhas informed the Exchange (?:about|regarding)\s+",
        "",
        clean_txt,
        flags=re.IGNORECASE,
    ).strip()
    clean_txt = re.sub(
        r"^Disclosure under Regulation 30 of SEBI \(Listing Obligations and Disclosure\s*Requirements\) Regulations,?\s*2015\s*[-:]*\s*",
        "Reg 30: ",
        clean_txt,
        flags=re.IGNORECASE,
    ).strip()

    hint = _hint_from_attachment_url(attch_url)
    base = f"{desc}: {clean_txt[:260]}".strip(": ") if clean_txt else desc
    if hint and hint.lower() not in base.lower() and (len(clean_txt) < 40 or "general update" in base.lower() or "reg 30" in base.lower()):
        base = f"{base} [Attachment topic: {hint}]"
    return base


def fetch_exchange_filings(
    watchlist: Optional[List[str]] = None,
    enable_live: bool = True,
) -> List[dict]:
    """Fetch official NSE & BSE filings with broadcast_time, polled_time, and descriptive catalyst text."""
    if not enable_live:
        return []

    keywords = _load_keywords()
    polled_at = datetime.now(IST).isoformat()
    events: List[dict] = []

    # 1. Optional Apify BSE Actor if token set
    if settings.APIFY_TOKEN and watchlist:
        try:
            from apify_client import ApifyClient  # type: ignore

            client = ApifyClient(settings.APIFY_TOKEN)
            run = client.actor("data_daemon/bse-corporate-announcements").call(
                run_input={"reports": ["announcements"], "symbols": watchlist, "onlyNew": True}
            )
            for it in client.dataset(run["defaultDatasetId"]).iterate_items():
                subj = str(it.get("subject") or it.get("headline") or "").strip()
                cat, sent = _classify_headline(subj, keywords)
                events.append(
                    {
                        "symbol": str(it.get("symbol", "")).upper(),
                        "category": cat,
                        "headline": subj,
                        "broadcast_time": it.get("broadcast_time") or it.get("news_submission_dt") or polled_at,
                        "polled_time": polled_at,
                        "verified_exchange_filing": True,
                        "source": "BSE (Apify)",
                        "source_url": it.get("pdf_link") or it.get("attachment") or "",
                        "order_value_cr": None,
                        "is_recurring": cat in ("company_orders", "financial_results"),
                        "sentiment": sent,
                    }
                )
        except Exception as exc:
            logger.debug("Apify BSE poll skipped: %s", exc)

    # 2. Live NSE Corporate Announcements & Board Meetings
    anns: List[dict] = []
    bms: List[dict] = []
    try:
        from nselite import NSE as NSELite  # type: ignore
        c = NSELite()
        anns = c.corporate.announcements() or []
        bms = c.corporate.board_meetings() or []
    except Exception:
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json, text/plain, */*",
            }
            s = requests.Session()
            s.get(NSE_HOME, headers=headers, timeout=8)
            r1 = s.get(
                NSE_ANN_URL,
                headers={**headers, "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"},
                timeout=8,
            )
            if r1.status_code == 200 and isinstance(r1.json(), list):
                anns = r1.json()
            r2 = s.get(
                NSE_BM_URL,
                headers={**headers, "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-bussiness-updates"},
                timeout=8,
            )
            if r2.status_code == 200 and isinstance(r2.json(), list):
                bms = r2.json()
        except Exception as exc:
            logger.debug("NSE announcements fetch failed: %s", exc)

    wl_set = {w.upper() for w in watchlist} if watchlist else None

    for a in anns:
        sym = str(a.get("symbol", "")).strip().upper()
        if not sym or (wl_set and sym not in wl_set):
            continue
        desc = str(a.get("desc", "")).strip()
        txt = str(a.get("attchmntText", "")).strip()
        att_url = str(a.get("attchmntFile") or "")
        cat, sent = _classify_headline(f"{desc} {txt}", keywords)
        if cat == "general_update" and "general update" not in desc.lower() and "outcome" not in desc.lower():
            continue
        headline = _format_filing_headline(desc, txt, att_url)
        bt = str(a.get("sort_date") or a.get("an_dt") or polled_at)
        events.append(
            {
                "symbol": sym,
                "category": cat if cat != "general_update" else "corporate_developments",
                "headline": headline,
                "broadcast_time": bt,
                "polled_time": polled_at,
                "verified_exchange_filing": True,
                "source": "NSE Announcement",
                "source_url": att_url,
                "order_value_cr": None,
                "is_recurring": cat in ("company_orders", "financial_results"),
                "sentiment": sent if sent != "ambiguous" else "uncertain",
            }
        )

    for b in bms:
        sym = str(b.get("bm_symbol") or b.get("symbol") or "").strip().upper()
        if not sym or (wl_set and sym not in wl_set):
            continue
        purpose = str(b.get("bm_purpose", "")).strip()
        bm_desc = str(b.get("bm_desc") or "").strip()
        cat, sent = _classify_headline(f"{purpose} {bm_desc}", keywords)
        # Skip routine blank board meeting notices unless material purpose
        if not purpose or purpose.lower() in ("board meeting intimation", "other business matters"):
            continue
        headline = f"Board Meeting ({purpose}) on {b.get('bm_date', '')}"
        if bm_desc and bm_desc.lower() not in headline.lower():
            headline = f"{headline} — {bm_desc[:140]}"
        events.append(
            {
                "symbol": sym,
                "category": cat if cat != "general_update" else "corporate_actions",
                "headline": headline,
                "broadcast_time": str(b.get("bm_timestamp") or polled_at),
                "polled_time": polled_at,
                "verified_exchange_filing": True,
                "source": "NSE Board Meeting",
                "source_url": str(b.get("attachment") or ""),
                "order_value_cr": None,
                "is_recurring": False,
                "sentiment": sent if sent != "ambiguous" else "uncertain",
            }
        )

    return events
