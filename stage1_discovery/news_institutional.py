"""Stage 1B: Institutional Flows (FII/DII Gross/Net, Derivatives OI, Bulk/Block Deals) & Policy/Global Catalysts."""

from __future__ import annotations

import csv
import email.utils
import json
import logging
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import requests

from config.settings import BASE_DIR, settings

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))
KEYWORDS_PATH = BASE_DIR / "config" / "event_keywords.json"
SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"

NSE_HOME = "https://www.nseindia.com"
NSE_FIIDII = "https://www.nseindia.com/api/fiidiiTradeReact"
NSE_DEALS = "https://www.nseindia.com/api/snapshot-capital-market-largedeal"
NSE_PARTICIPANT_OI_URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{ddmmyyyy}.csv"
NSE_DISCLOSURES_URL = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
LIVEMINT_RSS = "https://www.livemint.com/rss/markets"


def _load_json(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _safe_float(v: object) -> float:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return 0.0


def _safe_int(v: object) -> int:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (TypeError, ValueError):
        return 0


def _kw_in_text(kw: str, text_low: str) -> bool:
    """Word-boundary match so short keywords like 'it' or 'mou' never match inside unrelated words."""
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])", text_low))


def _parse_pubdate_iso(pub_raw: str, fallback_iso: str) -> str:
    if not pub_raw:
        return fallback_iso
    try:
        dt = email.utils.parsedate_to_datetime(pub_raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        else:
            dt = dt.astimezone(IST)
        return dt.isoformat()
    except Exception:
        return pub_raw


def map_news_article_to_symbols(
    title: str,
    description: str = "",
    link: str = "",
    sector_cfg: Optional[dict] = None,
    keywords: Optional[dict] = None,
) -> tuple[List[str], str, bool, str]:
    """
    Strictly map a news article to NSE symbols:
      1. Match explicit company names / aliases / symbols in title, description, or URL slug.
      2. If specific companies are matched, return ONLY those companies (never spill over to peers!).
      3. Only when NO single company is named and a macro/policy keyword + full-word sector theme
         matches, map as a thematic sector lead (is_thematic=True).
    Returns: (matched_symbols, category, is_thematic, sentiment)
    """
    sec_cfg = sector_cfg if sector_cfg is not None else _load_json(SECTOR_INDICES_PATH)
    kw_cfg = keywords if keywords is not None else _load_json(KEYWORDS_PATH)

    url_slug = link.rsplit("/", 1)[-1].replace("-", " ") if link else ""
    combined_low = re.sub(r"['’]s\b", "", f"{title} {description} {url_slug}".lower()).replace("'", "").replace("’", "")

    if any(spam in combined_low for spam in ("share price", "stock price today", "stock forecast", "buy or sell")):
        return [], "general_update", False, "ambiguous"

    is_neg = any(_kw_in_text(kw, combined_low) for kw in kw_cfg.get("negative_triggers", []))
    matched_cat = "negative_event" if is_neg else ""
    if not matched_cat:
        for cat in ("company_orders", "financial_results", "corporate_developments", "government_decisions", "global_developments", "sector_developments"):
            if any(_kw_in_text(kw, combined_low) for kw in kw_cfg.get(cat, [])):
                matched_cat = cat
                break
    matched_cat = matched_cat or "general_update"

    # 1. Explicit company name / alias / symbol match
    company_names: Dict[str, List[str]] = sec_cfg.get("company_names", {})
    explicit_matches: List[str] = []
    for sym, aliases in company_names.items():
        all_terms = [sym.lower()] + [a.lower().replace("'", "").replace("’", "") for a in aliases]
        if any(_kw_in_text(term, combined_low) for term in all_terms if len(term) >= 3):
            explicit_matches.append(sym.upper())

    if explicit_matches:
        sentiment = "negative" if is_neg else "positive"
        return sorted(set(explicit_matches)), matched_cat, False, sentiment

    # 2. Only if NO specific company was named AND it's a macro/policy/sector-wide trigger
    if matched_cat in ("government_decisions", "global_developments", "sector_developments"):
        beneficiaries: Dict[str, List[str]] = sec_cfg.get("sector_beneficiaries", {})
        thematic_syms: List[str] = []
        for sec_key, syms in beneficiaries.items():
            if len(sec_key) >= 4 and _kw_in_text(sec_key, combined_low):
                thematic_syms.extend(s.upper() for s in syms)
        if thematic_syms:
            return sorted(set(thematic_syms)), matched_cat, True, ("negative" if is_neg else "uncertain")

    return [], matched_cat, False, "ambiguous"


def parse_participant_oi_csv(csv_text: str, trade_date: str, source_provider: str = "NSE Participant OI CSV") -> dict:
    """Parse NSE fao_participant_oi CSV into structured index/stock futures & FII options positioning."""
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    header_idx = next((i for i, ln in enumerate(lines) if "Client Type" in ln), None)
    if header_idx is None:
        return {}

    reader = csv.DictReader(lines[header_idx:])
    index_fut: Dict[str, dict] = {}
    stock_fut: Dict[str, dict] = {}
    fii_options: Dict[str, dict] = {}

    for raw in reader:
        row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items() if k}
        ptype = row.get("Client Type", "")
        if not ptype or ptype.upper() == "TOTAL":
            continue
        p_key = "Proprietary" if ptype.upper() in ("PRO", "PROPRIETARY") else ("Clients" if ptype.upper() in ("CLIENT", "CLIENTS") else ptype.upper())

        idx_l = _safe_int(row.get("Future Index Long"))
        idx_s = _safe_int(row.get("Future Index Short"))
        stk_l = _safe_int(row.get("Future Stock Long"))
        stk_s = _safe_int(row.get("Future Stock Short"))

        index_fut[p_key] = {"long": idx_l, "short": idx_s, "net": idx_l - idx_s, "net_change": None}
        stock_fut[p_key] = {"long": stk_l, "short": stk_s, "net": stk_l - stk_s, "net_change": None}

        if p_key == "FII":
            ic_l = _safe_int(row.get("Option Index Call Long"))
            ic_s = _safe_int(row.get("Option Index Call Short"))
            ip_l = _safe_int(row.get("Option Index Put Long"))
            ip_s = _safe_int(row.get("Option Index Put Short"))
            sc_l = _safe_int(row.get("Option Stock Call Long"))
            sc_s = _safe_int(row.get("Option Stock Call Short"))
            sp_l = _safe_int(row.get("Option Stock Put Long"))
            sp_s = _safe_int(row.get("Option Stock Put Short"))
            fii_options = {
                "index_calls": {"net": ic_l - ic_s, "net_change": None},
                "index_puts": {"net": ip_l - ip_s, "net_change": None},
                "stock_calls": {"net": sc_l - sc_s, "net_change": None},
                "stock_puts": {"net": sp_l - sp_s, "net_change": None},
            }

    if not index_fut:
        return {}

    return {
        "trade_date": trade_date,
        "source_provider": source_provider,
        "index_futures": index_fut,
        "stock_futures": stock_fut,
        "fii_options": fii_options,
        "caveat": (
            "Options can be multi-leg spreads/hedges; OI alone cannot establish directional conviction "
            "without price, premium, expiry and strategy context."
        ),
    }


def _fetch_latest_participant_oi(session: requests.Session, headers: dict) -> dict:
    """Attempt to download latest NSE participant-wise OI CSV across the last 5 weekdays."""
    now_ist = datetime.now(IST).date()
    for delta in range(0, 6):
        dt = now_ist - timedelta(days=delta)
        if dt.weekday() >= 5:
            continue
        url = NSE_PARTICIPANT_OI_URL.format(ddmmyyyy=dt.strftime("%d%m%Y"))
        try:
            resp = session.get(url, headers=headers, timeout=8)
            if resp.status_code == 200 and "Client Type" in resp.text:
                parsed = parse_participant_oi_csv(resp.text, trade_date=dt.strftime("%Y-%m-%d"), source_provider="NSE Clearing (fao_participant_oi)")
                if parsed:
                    return parsed
        except Exception:
            continue
    return {}


def analyze_bulk_block_deals(bulk_deals: List[dict], block_deals: List[dict]) -> List[dict]:
    """
    Classify disclosed bulk/block deals by symbol and client:
      - Detect matched / two-sided intraday or prop activity (never label as net accumulation)
      - Separate promoter / insider / strategic deals
      - Identify one-sided net buying vs net selling
    """
    all_deals = []
    for dtype, rows in (("BULK", bulk_deals), ("BLOCK", block_deals)):
        for r in rows:
            sym = str(r.get("symbol", "")).upper().strip()
            if not sym:
                continue
            qty = _safe_int(r.get("qty"))
            price = _safe_float(r.get("price"))
            val_cr = round((qty * price) / 1e7, 2) if qty > 0 and price > 0 else _safe_float(r.get("value_cr"))
            all_deals.append(
                {
                    "deal_type": dtype,
                    "trade_date": str(r.get("trade_date") or ""),
                    "exchange": str(r.get("exchange") or "NSE"),
                    "symbol": sym,
                    "client_name": str(r.get("client_name") or "Undisclosed / Aggregated"),
                    "buy_sell": str(r.get("buy_sell") or "").upper(),
                    "qty": qty,
                    "price": round(price, 2),
                    "value_cr": val_cr,
                    "category_tag": str(r.get("category_tag") or ""),
                    "source_url": str(r.get("source_url") or NSE_DISCLOSURES_URL),
                }
            )

    by_sym_client: Dict[tuple, Dict[str, dict]] = defaultdict(dict)
    for d in all_deals:
        key = (d["symbol"], d["client_name"])
        side = d["buy_sell"]
        if side in ("BUY", "SELL"):
            prev = by_sym_client[key].get(side)
            if prev is None:
                by_sym_client[key][side] = {"qty": d["qty"], "price": d["price"], "value_cr": d["value_cr"], "deal": d}
            else:
                prev["qty"] += d["qty"]
                prev["value_cr"] = round(prev["value_cr"] + d["value_cr"], 2)

    summaries: List[dict] = []
    seen_keys = set()
    for d in all_deals:
        key = (d["symbol"], d["client_name"])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        sides = by_sym_client.get(key, {})
        buy_info = sides.get("BUY")
        sell_info = sides.get("SELL")

        is_promoter = "promoter" in d["client_name"].lower() or "promoter" in d["category_tag"].lower() or "insider" in d["category_tag"].lower()
        if buy_info and sell_info:
            b_qty, s_qty = buy_info["qty"], sell_info["qty"]
            ratio = min(b_qty, s_qty) / max(b_qty, s_qty, 1)
            if ratio >= 0.85:
                interp = "Nearly matched two-sided activity; NOT evidence of net institutional accumulation"
                classification = "MATCHED_TWO_SIDED"
            elif b_qty > s_qty:
                interp = f"Two-sided activity with net buy tilt (+{b_qty - s_qty:,} shares); client identity caution applies"
                classification = "TWO_SIDED_NET_BUY"
            else:
                interp = f"Two-sided activity with net sell tilt (-{s_qty - b_qty:,} shares)"
                classification = "TWO_SIDED_NET_SELL"
            activity_desc = (
                f"{d['client_name']} bought {b_qty:,} @ Rs {buy_info['price']:.2f} "
                f"(~Rs {buy_info['value_cr']:.2f} Cr) and sold {s_qty:,} @ Rs {sell_info['price']:.2f} (~Rs {sell_info['value_cr']:.2f} Cr)"
            )
            net_side = "MATCHED" if classification == "MATCHED_TWO_SIDED" else ("NET_BUY" if b_qty > s_qty else "NET_SELL")
        elif buy_info:
            classification = "PROMOTER_OR_STRATEGIC_BUY" if is_promoter else "ONE_SIDED_BUY"
            interp = "Promoter/strategic disclosed purchase" if is_promoter else "One-sided disclosed BUY (verify long-only vs client nature)"
            activity_desc = f"{d['client_name']} bought {buy_info['qty']:,} @ Rs {buy_info['price']:.2f} (~Rs {buy_info['value_cr']:.2f} Cr)"
            net_side = "BUY"
        elif sell_info:
            classification = "PROMOTER_OR_STRATEGIC_SELL" if is_promoter else "ONE_SIDED_SELL"
            interp = "Promoter/strategic disclosed sale" if is_promoter else "One-sided disclosed SELL (supply / exit risk)"
            activity_desc = f"{d['client_name']} sold {sell_info['qty']:,} @ Rs {sell_info['price']:.2f} (~Rs {sell_info['value_cr']:.2f} Cr)"
            net_side = "SELL"
        else:
            continue

        summaries.append(
            {
                "symbol": d["symbol"],
                "deal_type": d["deal_type"],
                "trade_date": d["trade_date"],
                "exchange": d["exchange"],
                "client_name": d["client_name"],
                "net_side": net_side,
                "classification": classification,
                "disclosed_activity": activity_desc,
                "interpretation": interp,
                "source_url": d["source_url"],
                "is_promoter_or_strategic": is_promoter,
            }
        )
    return summaries


def fetch_flows_and_macro_catalysts(enable_live: bool = True) -> dict:
    """Fetch provisional FII/DII gross & net cash flows, participant-wise OI, bulk/block deals, and macro/policy news."""
    base = {
        "cash_trade_date": "",
        "cash_data_status": "Unavailable" if not enable_live else "Provisional (NSE)",
        "cash_source": "NSE Provisional Cash-Market Series",
        "fii_gross_buy_cr": None,
        "fii_gross_sell_cr": None,
        "fii_net_cr": 0.0,
        "dii_gross_buy_cr": None,
        "dii_gross_sell_cr": None,
        "dii_net_cr": 0.0,
        "combined_net_cr": 0.0,
        "derivatives_oi": {},
        "sector_flows_available": False,
        "sector_flows_note": (
            "Sector-wise institutional flows unavailable in verified live sources; "
            "sector-index performance and breadth are reported separately and never labeled as flows."
        ),
        "deals_trade_date": "",
        "bulk_deals": [],
        "block_deals": [],
        "deal_analysis": [],
        "news_events": [],
        "global_intelligence": {},
    }
    if not enable_live:
        return base

    fii_net = 0.0
    dii_net = 0.0
    fii_buy: Optional[float] = None
    fii_sell: Optional[float] = None
    dii_buy: Optional[float] = None
    dii_sell: Optional[float] = None
    cash_date = ""
    cash_source = "NSE fiidiiTradeReact"
    bulk_deals: List[dict] = []
    block_deals: List[dict] = []
    deals_date = ""
    derivatives_oi: dict = {}

    if settings.BHARATSTOCK_API_KEY:
        try:
            from bharatstock import BharatStock  # type: ignore

            client = BharatStock(api_key=settings.BHARATSTOCK_API_KEY)
            fd = client.market.fii_dii(limit=1)
            if fd.data:
                fii_net = float(fd.data[0].fii_net)
                dii_net = float(fd.data[0].dii_net)
                cash_date = str(getattr(fd.data[0], "date", "") or "")
                cash_source = "BharatStock (NSE Provisional)"
            bulk_deals = [
                {
                    "symbol": d.symbol,
                    "buy_sell": d.buy_sell,
                    "qty": d.quantity,
                    "price": d.price,
                    "client_name": getattr(d, "client_name", "Disclosed Client"),
                    "trade_date": str(getattr(d, "date", "") or ""),
                    "exchange": "NSE",
                }
                for d in client.deals.bulk(limit=100).data
            ]
            block_deals = [
                {
                    "symbol": d.symbol,
                    "buy_sell": d.buy_sell,
                    "qty": d.quantity,
                    "price": d.price,
                    "client_name": getattr(d, "client_name", "Disclosed Client"),
                    "trade_date": str(getattr(d, "date", "") or ""),
                    "exchange": "NSE",
                }
                for d in client.deals.block(limit=100).data
            ]
        except Exception as exc:
            logger.debug("BharatStock fetch skipped: %s", exc)

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/plain, */*",
        }
        s = requests.Session()
        s.get(NSE_HOME, headers=headers, timeout=8)

        if not (fii_net or dii_net):
            rf = s.get(NSE_FIIDII, headers={**headers, "Referer": "https://www.nseindia.com/reports/fii-dii"}, timeout=8)
            if rf.status_code == 200 and isinstance(rf.json(), list):
                for row in rf.json():
                    cat = str(row.get("category", "")).upper()
                    cash_date = cash_date or str(row.get("date") or "")
                    if "FII" in cat or "FPI" in cat:
                        fii_buy = _safe_float(row.get("buyValue"))
                        fii_sell = _safe_float(row.get("sellValue"))
                        fii_net = _safe_float(row.get("netValue"))
                    elif "DII" in cat:
                        dii_buy = _safe_float(row.get("buyValue"))
                        dii_sell = _safe_float(row.get("sellValue"))
                        dii_net = _safe_float(row.get("netValue"))

        if not (bulk_deals or block_deals):
            rd = s.get(NSE_DEALS, headers={**headers, "Referer": "https://www.nseindia.com/market-data/large-deals"}, timeout=8)
            if rd.status_code == 200 and isinstance(rd.json(), dict):
                payload = rd.json()
                deals_date = str(payload.get("as_on_date") or payload.get("date") or "")
                for it in payload.get("BULK_DEALS_DATA", []):
                    if it.get("symbol"):
                        bulk_deals.append(
                            {
                                "symbol": str(it["symbol"]).upper(),
                                "client_name": str(it.get("clientName") or it.get("client") or "Disclosed Client"),
                                "buy_sell": str(it.get("buySell", "")).upper(),
                                "qty": _safe_int(it.get("qty")),
                                "price": _safe_float(it.get("watp")),
                                "trade_date": str(it.get("dt") or deals_date),
                                "exchange": "NSE",
                                "source_url": NSE_DISCLOSURES_URL,
                            }
                        )
                for it in payload.get("BLOCK_DEALS_DATA", []):
                    if it.get("symbol"):
                        block_deals.append(
                            {
                                "symbol": str(it["symbol"]).upper(),
                                "client_name": str(it.get("clientName") or it.get("client") or "Disclosed Client"),
                                "buy_sell": str(it.get("buySell", "")).upper(),
                                "qty": _safe_int(it.get("qty")),
                                "price": _safe_float(it.get("watp")),
                                "trade_date": str(it.get("dt") or deals_date),
                                "exchange": "NSE",
                                "source_url": NSE_DISCLOSURES_URL,
                            }
                        )

        derivatives_oi = _fetch_latest_participant_oi(s, headers)
    except Exception as exc:
        logger.debug("NSE flows fetch failed: %s", exc)

    # Independent Global & India Intelligence Pipeline (Engines 1-8) + Strict Company-First Mapping
    news_events: List[dict] = []
    keywords = _load_json(KEYWORDS_PATH)
    sector_cfg = _load_json(SECTOR_INDICES_PATH)
    polled_at = datetime.now(IST).isoformat()
    global_intel: dict = {}

    try:
        from global_intelligence import run_global_intelligence_pipeline

        global_intel = run_global_intelligence_pipeline(enable_live=enable_live)
        # Apply strict company-first mapping on collected multi-source articles (in addition to LiveMint)
        for ev in global_intel.get("events", []):
            title = str(ev.get("canonical_title") or "")
            desc = str(ev.get("summary") or "")
            link = str(ev.get("primary_url") or "")
            pub = str(ev.get("published_at") or polled_at)
            src_name = str(ev.get("primary_source_name") or "Global RSS")
            syms, matched_cat, is_thematic, sent = map_news_article_to_symbols(
                title=title,
                description=desc,
                link=link,
                sector_cfg=sector_cfg,
                keywords=keywords,
            )
            for sym in syms:
                news_events.append(
                    {
                        "symbol": sym,
                        "category": matched_cat,
                        "headline": f"[Thematic Sector Lead] {title}" if is_thematic else title,
                        "broadcast_time": pub,
                        "polled_time": polled_at,
                        "verified_exchange_filing": False,
                        "source": f"{src_name} (Thematic)" if is_thematic else src_name,
                        "source_url": link,
                        "order_value_cr": None,
                        "is_recurring": False,
                        "sentiment": sent,
                        "is_thematic_lead": is_thematic,
                        "corroborated": int(ev.get("independent_sources", 1)) >= 2 or ev.get("reliability_tier") == "S1",
                    }
                )
        # Add Economic-Transmission-discovered 1st/2nd-order & Negative Exposure leads
        seen_pairs = {(e["symbol"], e["headline"][:80]) for e in news_events}
        for lead in global_intel.get("mapped_leads", []):
            k = (lead["symbol"], lead["headline"][:80])
            if k not in seen_pairs:
                seen_pairs.add(k)
                news_events.append(lead)
    except Exception as exc:
        logger.debug("Global Intelligence pipeline skipped: %s", exc)

    # Ensure LiveMint direct fallback runs if global collector yielded no articles
    if not news_events:
        try:
            resp = requests.get(LIVEMINT_RSS, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for item in root.findall("./channel/item")[:40]:
                    title = (item.findtext("title") or "").strip()
                    desc = (item.findtext("description") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = _parse_pubdate_iso((item.findtext("pubDate") or "").strip(), polled_at)
                    syms, matched_cat, is_thematic, sent = map_news_article_to_symbols(
                        title=title,
                        description=desc,
                        link=link,
                        sector_cfg=sector_cfg,
                        keywords=keywords,
                    )
                    for sym in syms:
                        news_events.append(
                            {
                                "symbol": sym,
                                "category": matched_cat,
                                "headline": f"[Thematic Sector Lead] {title}" if is_thematic else title,
                                "broadcast_time": pub,
                                "polled_time": polled_at,
                                "verified_exchange_filing": False,
                                "source": "LiveMint RSS (Thematic)" if is_thematic else "LiveMint RSS",
                                "source_url": link,
                                "order_value_cr": None,
                                "is_recurring": False,
                                "sentiment": sent,
                                "is_thematic_lead": is_thematic,
                            }
                        )
        except Exception as exc:
            logger.debug("LiveMint RSS fallback skipped: %s", exc)

    deal_analysis = analyze_bulk_block_deals(bulk_deals, block_deals)

    base.update(
        {
            "cash_trade_date": cash_date or "Unavailable",
            "cash_data_status": "Provisional (NSE)" if (fii_net or dii_net) else "Unavailable",
            "cash_source": cash_source,
            "fii_gross_buy_cr": fii_buy,
            "fii_gross_sell_cr": fii_sell,
            "fii_net_cr": fii_net,
            "dii_gross_buy_cr": dii_buy,
            "dii_gross_sell_cr": dii_sell,
            "dii_net_cr": dii_net,
            "combined_net_cr": round(fii_net + dii_net, 2),
            "derivatives_oi": derivatives_oi,
            "deals_trade_date": deals_date or (bulk_deals[0].get("trade_date") if bulk_deals else ""),
            "bulk_deals": bulk_deals,
            "block_deals": block_deals,
            "deal_analysis": deal_analysis,
            "news_events": news_events,
            "global_intelligence": global_intel,
        }
    )
    return base
