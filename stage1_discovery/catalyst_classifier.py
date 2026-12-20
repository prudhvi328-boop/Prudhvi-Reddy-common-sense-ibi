"""Stage 1C: 8-Question Catalyst Quality, Contract-Type & Tiered Price+Volume Reaction Status Classifier."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, Optional

import pandas as pd

from config.settings import BASE_DIR, Settings, settings
from stage1_discovery.pre_news_scanner import PreNewsSessionBar, PreNewsSignal, extract_last_3_sessions, inspect_pre_news_activity

SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"


class ReactionStatus(str, Enum):
    EARLY_DISCOVERY = "EARLY DISCOVERY"
    STEALTH_ACCUMULATION = "STEALTH ACCUMULATION"
    PARTLY_PRICED_IN = "PARTLY PRICED-IN"
    FRAGILE_MOVE = "FRAGILE MOVE"
    LATE_DISCOVERY = "LATE DISCOVERY"
    POST_REACTION = "POST-REACTION"
    UNCERTAIN = "UNCERTAIN"
    UNVERIFIED = "UNVERIFIED"


PRICE_THRESHOLDS: Dict[str, Dict[str, float]] = {
    "LARGE": {"early": 3.0, "partly": 6.0, "late": 10.0, "post": 10.0},
    "MID":   {"early": 5.0, "partly": 10.0, "late": 15.0, "post": 15.0},
    "SMALL": {"early": 8.0, "partly": 15.0, "late": 25.0, "post": 25.0},
    "MICRO": {"early": 10.0, "partly": 18.0, "late": 30.0, "post": 30.0},
}

VOL_THRESHOLDS: Dict[str, Dict[str, float]] = {
    "LARGE": {"vol_ratio": 1.3, "delivery": 50.0},
    "MID":   {"vol_ratio": 1.5, "delivery": 55.0},
    "SMALL": {"vol_ratio": 2.0, "delivery": 60.0},
    "MICRO": {"vol_ratio": 2.5, "delivery": 65.0},
}


class ProvenanceTier(str, Enum):
    R0_FILING = "R0_FILING"
    R1_CORROBORATED = "R1_CORROBORATED"
    R2_CHANNEL_LEAD = "R2_CHANNEL_LEAD"
    R3_FOOTPRINT_ONLY = "R3_FOOTPRINT_ONLY"
    R4_NOISE = "R4_NOISE"


PROCEDURAL_NOTICE_PATTERNS = (
    "newspaper publication",
    "postal ballot",
    "e-voting",
    "evoting",
    "equity shareholders and unsecured creditors",
    "national company law tribunal",
    "nclt",
    "closure of trading window",
    "trading window",
    "reconciliation of share capital",
    "investor grievance",
    "loss of share certificate",
    "duplicate share certificate",
    "schedule of meet",
    "analyst/institutional investor meet",
    "analysts/institutional investor meet",
    "con. call",
    "conference call intimation",
    "book closure",
    "intimation under regulation 30",
    "outcome of agm",
    "notice of agm",
    "notice of egm",
    "scrutinizer",
)


def _load_cfg_cap_tiers() -> Dict[str, str]:
    if SECTOR_INDICES_PATH.exists():
        try:
            return json.loads(SECTOR_INDICES_PATH.read_text(encoding="utf-8")).get("cap_tiers", {})
        except Exception:
            return {}
    return {}


def resolve_cap_tier(
    market_cap_cr: Optional[float],
    symbol: str = "",
    configured_tier: Optional[str] = None,
) -> str:
    """Resolve Large (>=20k Cr), Mid (5k-20k Cr), Small (500-5k Cr), Micro (<500 Cr), or UNVERIFIED."""
    if market_cap_cr is not None and not pd.isna(market_cap_cr) and float(market_cap_cr) > 0:
        mc = float(market_cap_cr)
        if mc >= 20_000.0:
            return "LARGE"
        if mc >= 5_000.0:
            return "MID"
        if mc >= 500.0:
            return "SMALL"
        return "MICRO"
    if configured_tier and configured_tier.upper() in ("LARGE", "MID", "SMALL", "MICRO"):
        return configured_tier.upper()
    if symbol:
        cfg_t = _load_cfg_cap_tiers().get(symbol.strip().upper())
        if cfg_t in ("LARGE", "MID", "SMALL", "MICRO"):
            return cfg_t
    return "UNVERIFIED"


def detect_procedural_notice(headline: str, category: str = "") -> bool:
    """Detect routine statutory/procedural notices (NCLT/newspaper ads, trading window, investor meet schedules)."""
    low = (headline or "").lower()
    if not low:
        return False
    # Never demote concrete business events if they explicitly carry an order/results/capex trigger
    if any(_kw_match(k, low) for k in ("purchase order", "work order", "bags order", "definitive agreement", "financial results", "qip", "preferential")):
        return False
    return any(tok in low for tok in PROCEDURAL_NOTICE_PATTERNS)


def resolve_provenance_tier(
    verified_filing: bool,
    category: str,
    source_type: str,
    source_url: str = "",
    corroborated: bool = False,
) -> str:
    st_low = (source_type or "").lower()
    if verified_filing:
        return ProvenanceTier.R0_FILING.value
    if corroborated:
        return ProvenanceTier.R1_CORROBORATED.value
    if category == "pre_news_activity" or "participation" in st_low or "footprint" in st_low or "pre-news" in st_low:
        return ProvenanceTier.R3_FOOTPRINT_ONLY.value
    if "rumour" in st_low or "social" in st_low or not source_url:
        return ProvenanceTier.R4_NOISE.value
    return ProvenanceTier.R2_CHANNEL_LEAD.value


def _kw_match(kw: str, text_low: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])", text_low))


def classify_contract_type(headline: str, category: str, verified: bool) -> str:
    """Distinguish executable purchase/work orders from LOAs, LOIs, MoUs, L1 bids, and rumours."""
    low = headline.lower()
    if category == "negative_event":
        return "Negative / Risk Development"
    if any(_kw_match(k, low) for k in ("purchase order", "work order", "definitive agreement", "bags order", "defence radar order")):
        return "Purchase / Work Order (Executable)"
    if any(_kw_match(k, low) for k in ("letter of award", "loa", "letter of acceptance")):
        return "LOA / Letter of Acceptance"
    if any(_kw_match(k, low) for k in ("letter of intent", "loi", "l1", "mou", "memorandum of understanding", "proposal")):
        return "LOI / L1 / MoU (Contingent)"
    if category == "financial_results":
        return "Quarterly Results / Guidance"
    if category == "pre_news_activity":
        return "Price / Volume Participation Signal"
    if not verified:
        return "Unconfirmed Media / Rumour / Theme"
    return "Exchange Corporate Disclosure"


def classify_tiered_reaction(
    pre_ret_pct: Optional[float],
    vol_ratio: Optional[float],
    delivery_pct: Optional[float],
    cap_tier: str,
    age_hours: Optional[float] = None,
    post_move_pct: Optional[float] = None,
) -> ReactionStatus:
    """Combined Market-Cap Tiered Price + Volume + Delivery Freshness Matrix."""
    if pre_ret_pct is None:
        return ReactionStatus.UNVERIFIED

    # If cap tier is UNVERIFIED, apply conservative MID thresholds (never loose SMALL thresholds)
    tier = cap_tier if cap_tier in PRICE_THRESHOLDS else "MID"
    pt = PRICE_THRESHOLDS[tier]
    vt = VOL_THRESHOLDS[tier]

    price_moved = pre_ret_pct >= pt["partly"]
    vr = 1.0 if vol_ratio is None else float(vol_ratio)
    vol_moved = vr >= vt["vol_ratio"]
    delivery_ok = delivery_pct is None or float(delivery_pct) >= vt["delivery"]

    if not price_moved and not vol_moved:
        return ReactionStatus.EARLY_DISCOVERY if pre_ret_pct < pt["early"] else ReactionStatus.PARTLY_PRICED_IN
    if not price_moved and vol_moved:
        return ReactionStatus.STEALTH_ACCUMULATION if delivery_ok else ReactionStatus.UNCERTAIN
    if price_moved and not vol_moved:
        return ReactionStatus.FRAGILE_MOVE

    if pre_ret_pct >= pt["late"] or (
        age_hours is not None and age_hours > 36.0 and post_move_pct is not None and post_move_pct > 4.0
    ):
        return ReactionStatus.POST_REACTION
    return ReactionStatus.LATE_DISCOVERY


@dataclass
class CatalystAssessment:
    """Structured answers to the 8 Catalyst Quality questions + Tiered Reaction Status."""

    symbol: str
    cap_tier: str
    category: str
    headline: str
    broadcast_time: str
    polled_time: str
    verified_exchange_filing: bool
    source_type: str
    verification_status: str
    source: str
    source_url: str
    sentiment: str
    reaction_status: ReactionStatus
    pre_news_5d_return_pct: Optional[float]
    pre_news_5d_vol_ratio: Optional[float]
    pre_news_5d_delivery_pct: Optional[float]
    post_news_move_pct: Optional[float]
    size_significance: str
    improves_business_prospects: bool
    benefit_clarity: str
    is_recurring: bool
    contract_type: str = "Exchange Corporate Disclosure"
    catalyst_quality: str = "Moderate"  # "High" | "Moderate" | "Speculative" | "Negative" | "Unverified"
    earliest_news_date: str = ""
    what_to_verify_at_open: str = ""
    order_value_cr: Optional[float] = None
    pre_news_signal: Optional[PreNewsSignal] = None
    last_3_sessions: list[PreNewsSessionBar] = field(default_factory=list)
    quality_answers: Dict[str, str] = field(default_factory=dict)
    provenance_tier: str = ProvenanceTier.R2_CHANNEL_LEAD.value
    materiality: str = "LOW"  # "HIGH" | "MEDIUM" | "LOW"
    is_procedural_notice: bool = False
    claim_summary: str = ""
    cap_verified: bool = False


def evaluate_catalyst_quality(
    event: dict,
    daily_df: Optional[pd.DataFrame],
    fundamentals: Optional[dict] = None,
    delivery_pct: Optional[float] = None,
    reference_now: Optional[datetime] = None,
    cfg: Settings = settings,
) -> CatalystAssessment:
    """Answer the 8 Catalyst Quality questions and classify tiered price+volume reaction status."""
    sym = str(event.get("symbol", "")).upper()
    headline = str(event.get("headline", "")).strip()
    bt_raw = str(event.get("broadcast_time", "")).strip()
    pt_raw = str(event.get("polled_time", "")).strip()
    verified = bool(event.get("verified_exchange_filing", False))
    source_name = str(event.get("source", ""))
    source_type = str(
        event.get("source_type")
        or ("Official Announcement" if verified else ("Industry Rumour" if "rumour" in source_name.lower() else "Media Report"))
    )
    verification_status = (
        "CONFIRMED EXCHANGE FILING"
        if verified
        else f"UNVERIFIED ({source_type.upper()} — KEEP UNCERTAINTY VISIBLE)"
    )
    sentiment = str(event.get("sentiment", "ambiguous")).lower()
    cat = str(event.get("category", "general_update"))
    is_recurring = bool(event.get("is_recurring", cat in ("company_orders", "financial_results", "corporate_developments")))

    last_3_sessions = extract_last_3_sessions(daily_df) if (daily_df is not None and not daily_df.empty) else []
    pre_sig = event.get("pre_news_signal") or (
        inspect_pre_news_activity(sym, daily_df, delivery_pct=delivery_pct)
        if (daily_df is not None and not daily_df.empty)
        else None
    )

    fund = fundamentals or {}
    mcap = fund.get("market_cap_cr")
    cap_tier = str(
        event.get("cap_tier")
        or resolve_cap_tier(mcap, symbol=sym, configured_tier=fund.get("configured_cap_tier"))
    ).upper()
    order_val = event.get("order_value_cr")
    if order_val and mcap and mcap > 0:
        ratio = (float(order_val) / float(mcap)) * 100.0
        if ratio >= 2.0:
            size_sig = f"High ({ratio:.2f}% of market cap)"
        elif ratio >= 0.5:
            size_sig = f"Moderate ({ratio:.2f}% of market cap)"
        else:
            size_sig = f"Small ({ratio:.2f}% of market cap)"
    elif order_val:
        size_sig = f"Order/Deal Rs {float(order_val):,.2f} Cr (market cap/orderbook comparison requires verification)"
    else:
        size_sig = f"Market cap Rs {float(mcap):,.0f} Cr | Qualitative catalyst" if mcap else "Qualitative / hypothetical — financial benefit not yet quantified"

    is_proc = detect_procedural_notice(headline, cat)

    # Uncertain sentiment must NEVER automatically count as business-improving
    improves = (not is_proc) and (sentiment == "positive") and cat in (
        "company_orders",
        "financial_results",
        "corporate_developments",
        "government_decisions",
        "global_developments",
        "sector_developments",
        "institutional_activity",
    )
    if is_proc:
        benefit_clarity = "Routine statutory / procedural disclosure — no direct earnings or business catalyst"
    elif verified and improves:
        benefit_clarity = "Confirmed business driver (exchange-disclosed)"
    elif sentiment == "uncertain":
        benefit_clarity = "Uncertain / unverified — requires commercial & financial confirmation before treating as tailwind"
    elif improves:
        benefit_clarity = "Positive narrative lead — unverified externally, requires exchange filing corroboration"
    else:
        benefit_clarity = "Unclear or negative"

    src_url = str(event.get("source_url", ""))
    prov_tier = resolve_provenance_tier(
        verified_filing=verified,
        category=cat,
        source_type=source_type,
        source_url=src_url,
        corroborated=bool(event.get("corroborated", False)),
    )
    cap_verified = bool(fund.get("cap_verified", cap_tier in ("LARGE", "MID", "SMALL", "MICRO")))

    contract_type = str(event.get("contract_type") or classify_contract_type(headline, cat, verified))

    bt = pd.to_datetime(bt_raw, errors="coerce")
    if not pd.isna(bt) and getattr(bt, "tzinfo", None) is not None:
        bt = bt.tz_localize(None)

    now_naive = reference_now or datetime.now()
    if getattr(now_naive, "tzinfo", None) is not None:
        now_naive = now_naive.replace(tzinfo=None)

    ret_5d: Optional[float] = None
    pre_vol_ratio: Optional[float] = None
    post_move: Optional[float] = None
    age_hours: Optional[float] = None

    if not pd.isna(bt) and daily_df is not None and not daily_df.empty:
        age_hours = (now_naive - bt.to_pydatetime()).total_seconds() / 3600.0
        idx_dates = pd.Series(pd.to_datetime(daily_df.index, errors="coerce"), index=daily_df.index)
        if getattr(idx_dates.dt, "tz", None) is not None:
            idx_dates = idx_dates.dt.tz_localize(None)
        closes = pd.to_numeric(daily_df["Close"], errors="coerce")
        vols = pd.to_numeric(daily_df["Volume"], errors="coerce") if "Volume" in daily_df.columns else 0.0
        work = pd.DataFrame({"dt": idx_dates, "c": closes, "v": vols}).dropna(subset=["dt", "c"]).sort_values("dt")

        is_pre_market = bt.hour < 9 or (bt.hour == 9 and bt.minute < 15)
        pre = work[work["dt"] < bt.normalize()] if is_pre_market else work[work["dt"] <= bt.normalize()]
        if len(pre) < 6:
            pre = work[work["dt"] <= bt.normalize()]
        if len(pre) >= 6:
            c_now = float(pre["c"].iloc[-1])
            c_5d = float(pre["c"].iloc[-6])
            if c_5d > 0:
                ret_5d = round((c_now / c_5d - 1.0) * 100.0, 2)
            avg_5d_v = float(pre["v"].tail(5).mean())
            adv_50 = float(pre["v"].tail(50).mean()) if len(pre) >= 10 else float(pre["v"].mean())
            if adv_50 > 0:
                pre_vol_ratio = round(avg_5d_v / adv_50, 2)

        post = work[work["dt"] >= bt.normalize()] if is_pre_market else work[work["dt"] > bt.normalize()]
        if not pre.empty and not post.empty:
            base_c = float(pre["c"].iloc[-1])
            last_c = float(post["c"].iloc[-1])
            if base_c > 0:
                post_move = round((last_c / base_c - 1.0) * 100.0, 2)

    if not headline or (not verified and pre_sig is None):
        status = ReactionStatus.UNVERIFIED
    else:
        status = classify_tiered_reaction(
            pre_ret_pct=ret_5d,
            vol_ratio=pre_vol_ratio,
            delivery_pct=delivery_pct,
            cap_tier=cap_tier,
            age_hours=age_hours,
            post_move_pct=post_move,
        )

    if sentiment == "negative" or cat == "negative_event":
        cat_quality = "Negative"
        materiality = "HIGH"
    elif is_proc:
        cat_quality = "Low (Procedural)"
        materiality = "LOW"
    elif verified and improves and (order_val is not None or cat in ("company_orders", "financial_results")):
        cat_quality = "High"
        materiality = "HIGH" if (not order_val or not mcap or (float(order_val) / float(mcap)) * 100.0 >= 1.0) else "MEDIUM"
    elif verified and improves:
        cat_quality = "Moderate"
        materiality = "MEDIUM"
    elif pre_sig is not None or cat == "pre_news_activity":
        cat_quality = "Speculative"
        pre_vr = float(getattr(pre_sig, "latest_vol_ratio", 0.0) or 0.0) if pre_sig is not None else 0.0
        materiality = "MEDIUM" if pre_vr >= 2.0 else "LOW"
    else:
        cat_quality = "Unverified"
        materiality = "MEDIUM" if order_val is not None else "LOW"

    claim_summary = (
        f"[{prov_tier}] Claimed {contract_type}: {headline[:180]}"
        if headline
        else f"[{prov_tier}] Footprint observation only — no text claim"
    )

    verify_open = str(
        event.get("what_to_verify_at_open")
        or (
            "Check order execution capacity, margin/working-capital impact, gap vs prior close, 5/15m volume, and VWAP slope."
            if verified
            else "Seek official exchange filing corroboration; check gap, first 15m volume, VWAP, and relative strength."
        )
    )

    answers = {
        "1_what_happened": headline or "Unknown",
        "2_when_disclosed": bt_raw or "Unknown",
        "3_exchange_verified": f"{verification_status} [{contract_type}]",
        "4_size_significance": f"{cap_tier} CAP | {size_sig}",
        "5_improves_prospects": benefit_clarity,
        "6_recurring_vs_onetime": "Recurring business driver" if is_recurring else "One-time / Policy / Developing theme",
        "7_market_already_reacted": f"{status.value} (Pre-5D: {ret_5d:+.2f}%, Vol: {pre_vol_ratio}x)" if ret_5d is not None else status.value,
        "8_sentiment": sentiment.title(),
    }

    return CatalystAssessment(
        symbol=sym,
        cap_tier=cap_tier,
        category=cat,
        headline=headline,
        broadcast_time=bt_raw,
        polled_time=pt_raw,
        verified_exchange_filing=verified,
        source_type=source_type,
        verification_status=verification_status,
        source=source_name,
        source_url=str(event.get("source_url", "")),
        sentiment=sentiment,
        reaction_status=status,
        pre_news_5d_return_pct=ret_5d,
        pre_news_5d_vol_ratio=pre_vol_ratio,
        pre_news_5d_delivery_pct=delivery_pct,
        post_news_move_pct=post_move,
        size_significance=size_sig,
        improves_business_prospects=improves,
        benefit_clarity=benefit_clarity,
        is_recurring=is_recurring,
        contract_type=contract_type,
        catalyst_quality=cat_quality,
        earliest_news_date=str(event.get("earliest_news_date") or bt_raw[:10]),
        what_to_verify_at_open=verify_open,
        order_value_cr=float(order_val) if order_val is not None else None,
        pre_news_signal=pre_sig,
        last_3_sessions=last_3_sessions,
        quality_answers=answers,
        provenance_tier=prov_tier,
        materiality=materiality,
        is_procedural_notice=is_proc,
        claim_summary=claim_summary,
        cap_verified=cap_verified,
    )
