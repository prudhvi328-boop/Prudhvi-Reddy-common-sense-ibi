"""Engines 2, 3 & 4: Article Normalization, Cross-Source Deduplication, Global Event Classification, Tender Lifecycle & Event Radar."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any, Dict, List, Set

STOPWORDS = {
    "the", "a", "an", "in", "on", "of", "for", "to", "and", "or", "with", "by", "from", "at", "as",
    "is", "are", "was", "were", "will", "be", "that", "this", "says", "said", "amid", "after", "over",
    "into", "new", "more", "india", "indian", "govt", "government",
}

EVENT_CATEGORY_KEYWORDS: Dict[str, tuple[str, ...]] = {
    "Monetary": ("repo rate", "rate cut", "rate hike", "rbi", "federal reserve", "fed", "ecb", "crr", "liquidity", "inflation", "cpi", "bond yield"),
    "Fiscal": ("budget", "subsidy", "pli scheme", "cabinet", "tax", "gst", "allocation", "capex outlay", "fiscal"),
    "Geopolitical": ("war", "sanction", "conflict", "strait", "middle east", "china", "us", "tariff", "border", "geopolitical", "export curb", "export ban"),
    "Energy": ("crude", "brent", "opec", "oil", "lng", "natural gas", "power", "electricity", "solar", "bess", "energy storage", "grid"),
    "Agriculture": ("monsoon", "drought", "crop", "fertiliser", "fertilizer", "urea", "kharif", "rabi", "irrigation", "msp", "el nino"),
    "Climate": ("drought", "flood", "heatwave", "cyclone", "el nino", "rainfall deficit"),
    "Trade": ("tariff", "import duty", "export ban", "export restriction", "fta", "cepa", "anti-dumping", "customs duty", "biosecure"),
    "Industrial": ("manufacturing", "capacity expansion", "plant", "defence", "copper", "aluminium", "steel", "semiconductor"),
    "Technology": ("semiconductor", "chip", "ai capex", "data center", "electronics", "ems", "fab", "osat"),
    "Regulatory": ("sebi", "usfda", "rbi norm", "dgca", "cea", "cerc", "compliance", "approval"),
    "Political": ("election", "parliament", "cabinet approval", "policy bill"),
    "Infrastructure": ("railway", "highway", "airport", "port", "transmission", "hvdc", "transformer", "metro", "epc", "irrigation"),
}

TENDER_STAGE_PATTERNS: List[tuple[str, tuple[str, ...]]] = [
    ("WORK_ORDER_SIGNED", ("work order", "purchase order", "executed contract", "definitive agreement", "bags order", "awarded contract")),
    ("LOI_ISSUED", ("letter of intent", "loi issued", "letter of award", "loa ", "letter of acceptance")),
    ("BID_EVALUATION", ("l1 bidder", "lowest bidder", "bid evaluation", "shortlisted", "dac approval", "aon")),
    ("TENDER_ANNOUNCED", ("invites bids", "tender invited", "e-procurement", "rfp", "rfq", "tender announced", "floats tender")),
    ("BUDGET_ALLOCATED", ("budget allocated", "cabinet approves", "cabinet clears", "outlay of", "funding approved")),
    ("PROPOSED", ("proposed", "plans to build", "under consideration", "draft policy")),
]

KNOWN_COUNTRIES = ("India", "US", "United States", "China", "Europe", "Middle East", "Iran", "Russia", "Japan", "OPEC")
KNOWN_COMMODITIES = ("Crude Oil", "Brent", "Natural Gas", "Copper", "Aluminium", "Steel", "Gold", "Silver", "Coal", "Lithium", "Fertiliser", "Urea")


def _title_tokens(text: str) -> Set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def classify_event_categories(text: str) -> List[str]:
    low = (text or "").lower()
    cats: List[str] = []
    for cat, kws in EVENT_CATEGORY_KEYWORDS.items():
        if any(kw in low for kw in kws):
            cats.append(cat)
    return cats or ["General Economic"]


def detect_tender_stage(text: str) -> str:
    low = f" {(text or '').lower()} "
    for stage, kws in TENDER_STAGE_PATTERNS:
        if any(kw in low for kw in kws):
            return stage
    return ""


def extract_entities(text: str) -> Dict[str, List[str]]:
    raw = text or ""
    low = raw.lower()
    countries = [c for c in KNOWN_COUNTRIES if re.search(rf"\b{re.escape(c.lower())}\b", low)]
    commodities = [c for c in KNOWN_COMMODITIES if c.lower() in low]
    amounts = re.findall(r"(?:rs\.?|inr|\$)\s?[\d,]+(?:\.\d+)?\s*(?:cr|crore|lakh\s*crore|bn|billion|mn|million)?", low)
    return {
        "countries": countries or ["India" if "india" in low or "rbi" in low or "pib" in low else "Global"],
        "commodities": commodities,
        "amounts": [a.strip() for a in amounts[:4]],
    }


def _origin_priority(article: Dict[str, Any]) -> tuple[int, str]:
    rel_rank = {"S1": 0, "S2": 1, "S3": 2, "S4": 3, "S5": 4}.get(str(article.get("reliability_tier", "S3")), 3)
    return (rel_rank, str(article.get("published_at", "")))


def deduplicate_articles_to_events(raw_articles: List[Dict[str, Any]], similarity_threshold: float = 0.42) -> List[Dict[str, Any]]:
    """Group multiple reports of the same real-world development into ONE canonical event.

    Preserves all supporting articles so 15 repetitions of 1 PIB notice never count as 15 confirmations.
    """
    clusters: List[Dict[str, Any]] = []
    for art in raw_articles:
        title = str(art.get("title", "")).strip()
        summary = str(art.get("summary", "")).strip()
        if not title:
            continue
        toks = _title_tokens(title)
        matched_cluster = None
        for cl in clusters:
            if _jaccard(toks, cl["tokens"]) >= similarity_threshold:
                matched_cluster = cl
                break
        if matched_cluster is None:
            clusters.append({
                "tokens": set(toks),
                "articles": [art],
            })
        else:
            matched_cluster["tokens"] |= toks
            matched_cluster["articles"].append(art)

    events_out: List[Dict[str, Any]] = []
    for cl in clusters:
        arts = sorted(cl["articles"], key=_origin_priority)
        primary = arts[0]
        combined_txt = " ".join(f"{a.get('title', '')} {a.get('summary', '')}" for a in arts[:3])
        cats = classify_event_categories(combined_txt)
        tender_stage = detect_tender_stage(combined_txt)
        entities = extract_entities(combined_txt)

        # Unique originating source groups (separate true cross-source corroboration vs syndicated echoes)
        distinct_sources = sorted({str(a.get("source_id", "")) for a in arts if a.get("source_id")})
        rel_tiers = {str(a.get("reliability_tier", "S3")) for a in arts}
        best_rel = min(rel_tiers, key=lambda r: {"S1": 0, "S2": 1, "S3": 2, "S4": 3, "S5": 4}.get(r, 9))

        ev_seed = f"{primary['title'][:100]}|{primary.get('published_at', '')[:10]}"
        ev_id = "EVT-" + hashlib.sha1(ev_seed.encode("utf-8", errors="ignore")).hexdigest()[:10].upper()

        events_out.append({
            "event_id": ev_id,
            "canonical_title": primary["title"],
            "summary": primary.get("summary", ""),
            "categories": cats,
            "country": ", ".join(entities["countries"][:2]),
            "entities": entities,
            "status": tender_stage or "ANNOUNCED",
            "tender_stage": tender_stage,
            "event_date": str(primary.get("published_at") or primary.get("collected_at") or "")[:10],
            "published_at": str(primary.get("published_at") or ""),
            "collected_at": str(primary.get("collected_at") or ""),
            "primary_source_id": primary.get("source_id", ""),
            "primary_source_name": primary.get("source_name", primary.get("source_id", "")),
            "primary_url": primary.get("url", ""),
            "reliability_tier": best_rel,
            "source_count": len(arts),
            "independent_sources": len(distinct_sources),
            "supporting_articles": arts,
        })

    return events_out


def build_global_event_radar(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect gradual multi-signal situational themes (creeping export curbs, droughts, grid buildouts, crude stress)."""
    radar_buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    radar_rules = [
        ("Export Restrictions / Trade Curbs", ("export ban", "export curb", "export restriction", "tariff", "sanction")),
        ("Energy Supply / Crude Volatility", ("opec", "crude", "brent", "refinery", "lng", "strait")),
        ("Climate / Drought / Monsoon Shift", ("drought", "el nino", "monsoon", "deficit", "heatwave", "flood")),
        ("Power Grid / Infrastructure Buildout", ("power transmission", "grid", "transformer", "railway", "irrigation", "capex")),
        ("Monetary / Liquidity Regime Shift", ("rate cut", "rate hike", "fed", "rbi", "omo", "liquidity", "yield")),
        ("Semiconductor / Supply-Chain Realignment", ("semiconductor", "chip", "china+1", "electronics manufacturing", "pli")),
    ]
    for ev in events:
        txt = f"{ev.get('canonical_title', '')} {ev.get('summary', '')}".lower()
        for label, kws in radar_rules:
            if any(kw in txt for kw in kws):
                radar_buckets[label].append(ev)

    alerts: List[Dict[str, Any]] = []
    for theme, matched in radar_buckets.items():
        if not matched:
            continue
        alerts.append({
            "theme": theme,
            "event_count": len(matched),
            "signal_strength": "CONVERGING (MULTI-EVENT)" if len(matched) >= 2 else "DEVELOPING (SINGLE EVENT)",
            "sample_titles": [m["canonical_title"] for m in matched[:3]],
            "event_ids": [m["event_id"] for m in matched],
        })
    alerts.sort(key=lambda x: -x["event_count"])
    return alerts
