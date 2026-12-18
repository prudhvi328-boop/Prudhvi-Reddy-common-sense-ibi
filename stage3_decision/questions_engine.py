"""Stage 3B: Checklist-Driven 7-Area Investigation Answer Sheet (Zero Scoring Formula)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from config.settings import BASE_DIR, Settings, settings
from stage1_discovery.catalyst_classifier import CatalystAssessment, ReactionStatus
from stage2_confirmation.market_confirm import MarketConfirmation
from stage3_decision.trade_planner import TradePlan

SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"


@dataclass
class InvestigationItem:
    """Single question & honest evidence answer across Investigation Areas A–G."""

    q_id: str
    area: str
    question: str
    status: str         # "CONFIRMED" | "SUPPORTIVE" | "UNVERIFIED" | "CONCERN" | "NEGATIVE" | "UNAVAILABLE"
    evidence_type: str  # "Confirmed Fact" | "Indirect Indicator" | "Unverified / Hypothetical" | "Unavailable"
    answer: str
    is_critical_concern: bool = False


@dataclass
class InvestigationSheet:
    """Structured evidence answer sheet (replaces arbitrary numeric scoring)."""

    items: List[InvestigationItem]
    area_counts: Dict[str, int]
    information_discovered: List[str]
    company_relevance: List[str]
    last_3_sessions_summary: Dict[str, str]
    market_behaviour_summary: Dict[str, str]
    confirmed_evidence: List[str]
    uncertainties: List[str]
    concerns: List[str]
    critical_blocks: List[str]
    investigation_status: str   # "CONFIRMED OPPORTUNITY" | "UNDER INVESTIGATION" | "AWAITING CONFIRMATION" | "CONCERN / DO NOT CHASE"


def _load_sector_beneficiaries() -> Dict[str, List[str]]:
    if SECTOR_INDICES_PATH.exists():
        return json.loads(SECTOR_INDICES_PATH.read_text(encoding="utf-8")).get("sector_beneficiaries", {})
    return {}


def evaluate_investigation_checklist(
    daily_df: pd.DataFrame,
    catalyst: CatalystAssessment,
    confirm: MarketConfirmation,
    plan: TradePlan,
    fundamentals: Optional[dict] = None,
    flows: Optional[dict] = None,
    cfg: Settings = settings,
) -> InvestigationSheet:
    """
    Investigate 51 structured questions across the 7 Common Sense Investigation Areas (A–G):
      A. News & information investigation (8)
      B. Institutional activity — last 3 sessions (7)
      C. Volume investigation — last 2–3 sessions (7)
      D. Stock trend & price behaviour (8)
      E. Business & sector investigation (7)
      F. Market behaviour & timing (7)
      G. Risk & final judgement (7)
    Never claims rumours or indirect volume as established institutional facts.
    """
    items: List[InvestigationItem] = []
    fund = fundamentals or {}
    fl = flows or {}
    sym = catalyst.symbol

    def add(
        qid: str,
        area: str,
        question: str,
        status: str,
        evidence_type: str,
        answer: str,
        is_critical: bool = False,
    ) -> None:
        items.append(InvestigationItem(qid, area, question, status, evidence_type, answer, is_critical))

    # Helpers for price, volume & flows
    closes = daily_df["Close"].astype(float)
    vols = daily_df["Volume"].astype(float)
    highs = daily_df["High"].astype(float)
    lows = daily_df["Low"].astype(float)

    v_today = float(vols.iloc[-1])
    v_yest = float(vols.iloc[-2]) if len(vols) >= 2 else v_today
    v_2ago = float(vols.iloc[-3]) if len(vols) >= 3 else v_yest
    consec_vol_up = (v_2ago < v_yest < v_today)
    vol_rising_with_price = (v_today > v_yest and confirm.ret_1d_pct > 0)
    vol_rising_with_fall = (v_today > v_yest and confirm.ret_1d_pct <= -0.5)
    high_20 = float(highs.tail(20).max())
    dist_20_high = ((high_20 - confirm.current_price) / confirm.current_price) * 100.0 if confirm.current_price > 0 else 0.0
    low_20 = float(lows.tail(20).min())
    dist_20_low = ((confirm.current_price - low_20) / low_20) * 100.0 if low_20 > 0 else 0.0

    # Institutional facts vs indirect signals (strictly separate matched two-sided deals from net buys/sells)
    bulk_for_sym = [d for d in fl.get("bulk_deals", []) if str(d.get("symbol", "")).upper() == sym]
    block_for_sym = [d for d in fl.get("block_deals", []) if str(d.get("symbol", "")).upper() == sym]
    deals_for_sym = bulk_for_sym + block_for_sym
    analyzed_for_sym = [d for d in fl.get("deal_analysis", []) if str(d.get("symbol", "")).upper() == sym]
    if analyzed_for_sym:
        deal_buys = [d for d in analyzed_for_sym if d.get("net_side") in ("BUY", "NET_BUY")]
        deal_sells = [d for d in analyzed_for_sym if d.get("net_side") in ("SELL", "NET_SELL")]
    else:
        deal_buys = [d for d in deals_for_sym if str(d.get("buy_sell", "")).upper() == "BUY"]
        deal_sells = [d for d in deals_for_sym if str(d.get("buy_sell", "")).upper() == "SELL"]
    mf_note = fl.get("mf_changes", {}).get(sym) if isinstance(fl.get("mf_changes"), dict) else None
    promoter_note = fl.get("promoter_activity", {}).get(sym) if isinstance(fl.get("promoter_activity"), dict) else None
    pledge = fund.get("promoter_pledge_pct")
    fii_net = float(fl.get("fii_net_cr", 0.0))
    dii_net = float(fl.get("dii_net_cr", 0.0))
    deliv = confirm.delivery_pct

    # =========================================================================
    # A. News and information investigation (8)
    # =========================================================================
    AA = "A. News and information investigation"
    is_negative = catalyst.sentiment == "negative" or catalyst.category == "negative_event"
    add(
        "A1", AA, "What is the actual news or signal?",
        "NEGATIVE" if is_negative else ("CONFIRMED" if catalyst.verified_exchange_filing else "UNVERIFIED"),
        "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical",
        catalyst.headline or "No headline recorded",
        is_critical=is_negative,
    )
    add(
        "A2", AA, "Where did it originate?",
        "CONFIRMED" if catalyst.verified_exchange_filing else "UNVERIFIED",
        "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical",
        f"{catalyst.source} ({catalyst.source_url or 'no URL'})",
    )
    add(
        "A3", AA, "Is it an official announcement, media report, industry rumour or pre-news signal?",
        "CONFIRMED" if catalyst.verified_exchange_filing else "UNVERIFIED",
        "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical",
        catalyst.verification_status,
    )
    add(
        "A4", AA, "Is the information new (before full market repricing)?",
        "CONCERN" if catalyst.reaction_status in (ReactionStatus.LATE_DISCOVERY, ReactionStatus.POST_REACTION) else "SUPPORTIVE",
        "Confirmed Fact",
        f"Disclosed {catalyst.broadcast_time or 'Unknown'} | Status: {catalyst.reaction_status.value}",
    )
    has_pre_buildup = catalyst.pre_news_signal is not None
    add(
        "A5", AA, "Has it appeared in other sources or independent market footprints?",
        "SUPPORTIVE" if (catalyst.verified_exchange_filing or has_pre_buildup) else "UNVERIFIED",
        "Confirmed Fact" if catalyst.verified_exchange_filing else ("Indirect Indicator" if has_pre_buildup else "Unverified / Hypothetical"),
        "Exchange filing backed" if catalyst.verified_exchange_filing else (
            f"Supported by 3D pre-news volume footprint ({catalyst.pre_news_signal.note})" if has_pre_buildup else "Single unconfirmed source only"
        ),
    )
    conflict_note = "Negative price reversal conflicts with headline" if confirm.confirmation_strength == "Contradicted" else (
        "No direct contradiction detected" if not is_negative else "Adverse development flagged"
    )
    add(
        "A6", AA, "Is there any conflicting information?",
        "NEGATIVE" if (confirm.confirmation_strength == "Contradicted" or is_negative) else "SUPPORTIVE",
        "Confirmed Fact",
        conflict_note,
        is_critical=confirm.confirmation_strength == "Contradicted",
    )
    add(
        "A7", AA, "What could happen if this information turns out to be correct?",
        "CONFIRMED" if catalyst.verified_exchange_filing else "UNVERIFIED",
        "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical",
        catalyst.benefit_clarity,
    )
    beneficiaries = _load_sector_beneficiaries()
    matched_group = [f"{k}: {', '.join(v)}" for k, v in beneficiaries.items() if sym in v]
    add(
        "A8", AA, "Who could benefit directly or indirectly?",
        "SUPPORTIVE",
        "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical",
        matched_group[0] if matched_group else f"{sym} ({confirm.sector_name})",
    )

    # =========================================================================
    # B. Institutional activity — last 3 trading sessions (7)
    # =========================================================================
    AB = "B. Institutional activity — last 3 sessions"
    if deal_buys:
        add(
            "B1", AB, "Institutional buying: any disclosed institutional purchases?",
            "CONFIRMED", "Confirmed Fact",
            f"Disclosed BUY deal(s) in {sym}: {deal_buys}",
        )
    else:
        add(
            "B1", AB, "Institutional buying: any disclosed institutional purchases?",
            "UNAVAILABLE", "Unavailable",
            "No confirmed stock-specific institutional purchase disclosure available today (high volume alone != institutional buying).",
        )
    if deal_sells:
        add(
            "B2", AB, "Institutional selling: are institutions reducing exposure?",
            "CONCERN", "Confirmed Fact",
            f"Disclosed SELL deal(s) in {sym}: {deal_sells}",
            is_critical=True,
        )
    else:
        add(
            "B2", AB, "Institutional selling: are institutions reducing exposure?",
            "UNAVAILABLE", "Unavailable",
            "No disclosed bulk/block institutional selling in latest exchange data.",
        )
    if analyzed_for_sym:
        deals_txt = "; ".join(f"{d.get('disclosed_activity')} — {d.get('interpretation')}" for d in analyzed_for_sym)
        add("B3", AB, "Bulk/block deals: who bought, who sold and at what price?", "CONFIRMED", "Confirmed Fact", deals_txt)
    elif deals_for_sym:
        deals_txt = "; ".join(
            f"{d.get('buy_sell')} {d.get('qty', 0):,} @ Rs {d.get('price', 0)}" for d in deals_for_sym
        )
        add("B3", AB, "Bulk/block deals: who bought, who sold and at what price?", "CONFIRMED", "Confirmed Fact", deals_txt)
    else:
        add("B3", AB, "Bulk/block deals: who bought, who sold and at what price?", "UNAVAILABLE", "Unavailable", f"No exchange-reported bulk or block deal for {sym}.")

    add(
        "B4", AB, "FII/DII activity: stock-specific evidence vs broad market flow?",
        "SUPPORTIVE" if (fii_net + dii_net) > 0 else "CONCERN",
        "Indirect Indicator",
        f"Broad market only (not stock-specific): FII {fii_net:+.1f} Cr, DII {dii_net:+.1f} Cr.",
    )
    add(
        "B5", AB, "Mutual funds: any disclosed changes in holdings?",
        "CONFIRMED" if mf_note else "UNAVAILABLE",
        "Confirmed Fact" if mf_note else "Unavailable",
        str(mf_note) if mf_note else "Monthly MF disclosure data not updated intraday for this session.",
    )
    pledge_txt = f"Promoter pledge {pledge:.1f}%" if pledge is not None else "Promoter pledge data unavailable"
    if promoter_note:
        prom_status = "CONFIRMED"
        prom_txt = f"{promoter_note} ({pledge_txt})"
    elif pledge is not None and pledge > 25.0:
        prom_status = "CONCERN"
        prom_txt = f"High promoter pledge warning: {pledge:.1f}%"
    else:
        prom_status = "UNAVAILABLE" if pledge is None else "SUPPORTIVE"
        prom_txt = f"No fresh promoter trade noted; {pledge_txt}"
    add("B6", AB, "Promoter activity: any buying, selling or pledge changes?", prom_status, "Confirmed Fact" if (promoter_note or pledge is not None) else "Unavailable", prom_txt, is_critical=(pledge is not None and pledge > 25.0))

    if deliv is not None:
        d_status = "SUPPORTIVE" if deliv >= 45.0 else "CONCERN"
        d_txt = f"Delivery {deliv:.1f}% (Indirect indicator only — supports genuine holding when paired with controlled volume, not proof of institutional identity)."
    else:
        d_status = "UNAVAILABLE"
        d_txt = "Daily delivery % unavailable."
    add("B7", AB, "Delivery participation: is delivery activity increasing?", d_status, "Indirect Indicator" if deliv is not None else "Unavailable", d_txt)

    # =========================================================================
    # C. Volume investigation — last 2–3 sessions (7)
    # =========================================================================
    AC = "C. Volume investigation — last 2–3 sessions"
    add("C1", AC, "Is today's volume higher than yesterday?", "SUPPORTIVE" if v_today > v_yest else "CONCERN", "Confirmed Fact", f"Today {v_today:,.0f} vs Yesterday {v_yest:,.0f}")
    add("C2", AC, "Is volume increasing for two or three consecutive sessions?", "SUPPORTIVE" if (consec_vol_up or (catalyst.pre_news_signal and catalyst.pre_news_signal.consecutive_vol_days >= 2)) else "CONCERN", "Confirmed Fact", "Progressive 3-day volume buildup" if consec_vol_up else f"Latest step: {v_2ago:,.0f} -> {v_yest:,.0f} -> {v_today:,.0f}")
    add("C3", AC, "Is volume significantly above the 20-day average?", "SUPPORTIVE" if confirm.vol_ratio >= cfg.MIN_VOLUME_EXPANSION_RATIO else "CONCERN", "Confirmed Fact", f"{confirm.vol_ratio:.2f}x 20D average")
    add("C4", AC, "Is volume increasing while price is rising?", "SUPPORTIVE" if vol_rising_with_price else "CONCERN", "Confirmed Fact", f"1D price {confirm.ret_1d_pct:+.2f}%, vol {confirm.vol_ratio:.2f}x")
    add("C5", AC, "Is volume increasing while price is falling (distribution risk)?", "CONCERN" if vol_rising_with_fall else "SUPPORTIVE", "Confirmed Fact", "Warning: heavy volume on red day" if vol_rising_with_fall else "No high-volume selloff today", is_critical=(vol_rising_with_fall and confirm.ret_1d_pct <= -1.0 and confirm.vol_ratio >= 1.5))
    add("C6", AC, "Is the stock showing unusual delivery participation?", "SUPPORTIVE" if (deliv is not None and deliv >= 50.0) else ("UNAVAILABLE" if deliv is None else "CONCERN"), "Indirect Indicator", f"Delivery={deliv:.1f}%" if deliv is not None else "Delivery % unavailable")
    accum_view = "Early accumulation footprint (requires verification, not an automatic BUY)" if (consec_vol_up or vol_rising_with_price) else ("Distribution warning" if vol_rising_with_fall else "Mixed / quiet volume")
    add("C7", AC, "Is there evidence of accumulation or distribution?", "CONCERN" if vol_rising_with_fall else "SUPPORTIVE", "Indirect Indicator", accum_view)

    # =========================================================================
    # D. Stock trend and price behaviour (8)
    # =========================================================================
    AD = "D. Stock trend and price behaviour"
    add("D1", AD, "What happened over the previous 3, 5 and 10 sessions?", "SUPPORTIVE" if confirm.ret_5d_pct <= 12.0 else "CONCERN", "Confirmed Fact", f"3D {confirm.ret_3d_pct:+.2f}% | 5D {confirm.ret_5d_pct:+.2f}% | 10D {confirm.ret_10d_pct:+.2f}%")
    add("D2", AD, "Is the stock making higher highs and higher lows?", "SUPPORTIVE" if confirm.higher_highs_lows else "CONCERN", "Confirmed Fact", f"HH/HL={confirm.higher_highs_lows}")
    add("D3", AD, "Is it recovering from a correction?", "SUPPORTIVE" if dist_20_low >= 2.0 else "CONCERN", "Confirmed Fact", f"+{dist_20_low:.2f}% above 20D low (Rs {low_20:.2f})")
    add("D4", AD, "Is it trading near a major resistance?", "SUPPORTIVE" if (dist_20_high <= 2.5 or confirm.breakout_confirmed) else "CONCERN", "Confirmed Fact", f"{dist_20_high:.2f}% below 20D high (Breakout={confirm.breakout_confirmed})")
    overext = catalyst.reaction_status in (ReactionStatus.LATE_DISCOVERY, ReactionStatus.POST_REACTION, ReactionStatus.FRAGILE_MOVE) or confirm.ret_10d_pct > 18.0
    add("D5", AD, "Is it already overextended?", "NEGATIVE" if overext else "SUPPORTIVE", "Confirmed Fact", f"{catalyst.reaction_status.value} (10D {confirm.ret_10d_pct:+.2f}%)", is_critical=overext)
    add("D6", AD, "Is it outperforming Nifty and its sector?", "SUPPORTIVE" if (confirm.outperforming_nifty and confirm.outperforming_sector) else "CONCERN", "Confirmed Fact", f"vs Nifty: {confirm.outperforming_nifty}, vs {confirm.sector_name}: {confirm.outperforming_sector}")
    pre_spike = catalyst.pre_news_5d_vol_ratio is not None and catalyst.pre_news_5d_vol_ratio >= 1.3
    add("D7", AD, "Did unusual volume appear before the news?", "SUPPORTIVE" if (pre_spike or has_pre_buildup) else "CONCERN", "Confirmed Fact", f"Pre-news 5D vol={catalyst.pre_news_5d_vol_ratio}x" if catalyst.pre_news_5d_vol_ratio else ("3D pre-news volume buildup detected" if has_pre_buildup else "Normal pre-news volume"))
    add("D8", AD, "Did the market react positively or negatively after the news?", "NEGATIVE" if confirm.confirmation_strength == "Contradicted" else ("SUPPORTIVE" if confirm.ret_1d_pct >= 0 else "CONCERN"), "Confirmed Fact", f"Post-news 1D {confirm.ret_1d_pct:+.2f}% ({confirm.confirmation_strength})")

    # =========================================================================
    # E. Business and sector investigation (7)
    # =========================================================================
    AE = "E. Business and sector investigation"
    add("E1", AE, "Which industry is affected?", "SUPPORTIVE", "Confirmed Fact", f"Sector Index: {confirm.sector_name}")
    add("E2", AE, "Which companies have the strongest exposure?", "SUPPORTIVE" if matched_group else "UNVERIFIED", "Confirmed Fact" if matched_group else "Unverified / Hypothetical", matched_group[0] if matched_group else f"{sym} exposure requires manual business check")
    add("E3", AE, "Who are the likely beneficiaries?", "CONFIRMED" if (catalyst.verified_exchange_filing and matched_group) else "UNVERIFIED", "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical", f"{sym} (+ sector peers: {matched_group[0]})" if matched_group else sym)
    add("E4", AE, "Who could be negatively affected?", "SUPPORTIVE", "Unverified / Hypothetical", "Legacy / non-compliant competitors without domestic manufacturing or import-dependent rivals.")
    add("E5", AE, "Is the opportunity short-term or long-term?", "SUPPORTIVE", "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical", "Multi-quarter / recurring business driver" if catalyst.is_recurring else "Short-term catalyst / developing policy theme")
    add("E6", AE, "Could the development affect revenue, margins or future orders?", "CONFIRMED" if (catalyst.verified_exchange_filing and catalyst.improves_business_prospects) else "UNVERIFIED", "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical", catalyst.benefit_clarity)
    add("E7", AE, "Are competitors likely to benefit more?", "UNVERIFIED" if not catalyst.verified_exchange_filing else "SUPPORTIVE", "Indirect Indicator", "Check peer relative strength inside sector index before scaling position.")

    # =========================================================================
    # F. Market behaviour and timing (7)
    # =========================================================================
    AF = "F. Market behaviour and timing"
    add("F1", AF, "Is the broader market supportive?", "NEGATIVE" if confirm.market_regime == "Bearish" else "SUPPORTIVE", "Confirmed Fact", f"Regime={confirm.market_regime} (Nifty 5D={confirm.nifty_ret_5d_pct}%)", is_critical=(confirm.market_regime == "Bearish"))
    add("F2", AF, "Is the relevant sector gaining strength?", "SUPPORTIVE" if (confirm.sector_ret_5d_pct is not None and confirm.sector_ret_5d_pct > 0) else "CONCERN", "Confirmed Fact", f"{confirm.sector_name} 5D={confirm.sector_ret_5d_pct}%")
    add("F3", AF, "Is the stock outperforming its peers / sector index?", "SUPPORTIVE" if confirm.outperforming_sector else "CONCERN", "Confirmed Fact", f"Stock 5D={confirm.ret_5d_pct:+.2f}% vs Sector={confirm.sector_ret_5d_pct}%")
    f4_status = "UNAVAILABLE" if confirm.vwap_info.confirmation_deferred else ("CONCERN" if not confirm.vwap_info.above_vwap else "SUPPORTIVE")
    f4_ev_type = "Unavailable" if confirm.vwap_info.confirmation_deferred else "Confirmed Fact"
    f4_crit = (not confirm.vwap_info.confirmation_deferred) and (not confirm.vwap_info.above_vwap) and (confirm.ret_1d_pct < 0)
    add("F4", AF, "Is price above VWAP?", f4_status, f4_ev_type, confirm.vwap_info.intraday_behaviour, is_critical=f4_crit)
    add("F5", AF, "Is volume supporting the intraday move?", "SUPPORTIVE" if (confirm.vwap_info.vwap_sustain_pct >= 55.0 and confirm.vol_ratio >= 1.2) else "CONCERN", "Confirmed Fact", f"VWAP sustain {confirm.vwap_info.vwap_sustain_pct:.0f}% | Daily vol {confirm.vol_ratio:.2f}x")
    add("F6", AF, "Is the stock opening with a gap and reversing?", "NEGATIVE" if confirm.vwap_info.opening_reversal else "SUPPORTIVE", "Confirmed Fact", f"Gap {confirm.vwap_info.opening_gap_pct:+.2f}% | Reversal={confirm.vwap_info.opening_reversal}", is_critical=confirm.vwap_info.opening_reversal)
    add("F7", AF, "Are buyers maintaining control?", "SUPPORTIVE" if (confirm.vwap_info.above_vwap and not confirm.vwap_info.opening_reversal) else "CONCERN", "Confirmed Fact", confirm.summary)

    # =========================================================================
    # G. Risk and final judgement (7)
    # =========================================================================
    AG = "G. Risk and final judgement"
    add("G1", AG, "What could make this news irrelevant?", "CONCERN" if not catalyst.verified_exchange_filing else "SUPPORTIVE", "Unverified / Hypothetical", "Execution delay, low margins, or policy scope narrower than market expects.")
    add("G2", AG, "What happens if the rumour is false?", "UNVERIFIED" if not catalyst.verified_exchange_filing else "SUPPORTIVE", "Unverified / Hypothetical", "Pre-news momentum can unwind rapidly; strict structural SL protects downside." if not catalyst.verified_exchange_filing else "Confirmed exchange filing reduces rumour-denial risk.")
    add("G3", AG, "Has the market already priced in the development?", "NEGATIVE" if overext else ("CONCERN" if catalyst.reaction_status == ReactionStatus.PARTLY_PRICED_IN else "SUPPORTIVE"), "Confirmed Fact", f"{catalyst.reaction_status.value} (Pre-5D: {catalyst.pre_news_5d_return_pct}%)")
    liquid_ok = confirm.avg_turnover_cr >= cfg.MIN_AVG_TURNOVER_CR and confirm.avg_vol_20d >= cfg.MIN_AVG_VOLUME_20D and confirm.current_price >= cfg.MIN_PRICE
    add("G4", AG, "Is there enough liquidity?", "SUPPORTIVE" if liquid_ok else "NEGATIVE", "Confirmed Fact", f"Avg turnover Rs {confirm.avg_turnover_cr:.2f} Cr | Price Rs {confirm.current_price:.2f}", is_critical=(not liquid_ok))
    add("G5", AG, "Where would our original investment thesis become invalid?", "SUPPORTIVE", "Confirmed Fact", plan.invalidation_condition)
    rr_ok = plan.reward_risk_ratio >= cfg.MIN_REWARD_RISK_RATIO and plan.risk_pct <= cfg.MAX_SL_PCT
    add("G6", AG, "Is the potential reward worth the risk?", "SUPPORTIVE" if rr_ok else "CONCERN", "Confirmed Fact", f"Risk {plan.risk_pct:.2f}% | Target +{plan.reward_pct:.2f}% | R:R {plan.reward_risk_ratio:.2f}", is_critical=(not rr_ok))
    add("G7", AG, "Decision readiness check: BUY, WAIT, WATCH or AVOID?", "SUPPORTIVE" if (catalyst.verified_exchange_filing and not overext and not confirm.vwap_info.opening_reversal) else "UNVERIFIED", "Confirmed Fact" if catalyst.verified_exchange_filing else "Unverified / Hypothetical", "Evaluated qualitatively from evidence above — never by a score.")

    # Aggregate into sections for the Answer Sheet Report
    counts: Dict[str, int] = {}
    confirmed_ev: List[str] = []
    uncertainties: List[str] = []
    concerns: List[str] = []
    critical_blocks: List[str] = []

    for it in items:
        counts[it.area] = counts.get(it.area, 0) + 1
        if it.is_critical_concern and it.status in ("NEGATIVE", "CONCERN"):
            critical_blocks.append(f"{it.q_id}: {it.question} ({it.answer})")
        elif it.status in ("CONCERN", "NEGATIVE"):
            concerns.append(f"{it.q_id}: {it.answer}")
        elif it.status == "UNVERIFIED":
            uncertainties.append(f"{it.q_id}: {it.answer}")
        elif it.status in ("CONFIRMED", "SUPPORTIVE") and it.evidence_type == "Confirmed Fact":
            confirmed_ev.append(f"{it.q_id}: {it.answer}")

    info_discovered = [
        f"Source type: {catalyst.source_type} | Verification: {catalyst.verification_status}",
        f"Summary: {catalyst.headline}",
        f"Disclosed / Observed: {catalyst.broadcast_time or 'Unknown'} (Polled: {catalyst.polled_time or 'Unknown'})",
    ]
    comp_rel = [
        f"Cap Tier & Size: {catalyst.cap_tier} | {catalyst.size_significance}",
        f"Business Impact: {catalyst.benefit_clarity}",
        f"Sector & Exposure: {confirm.sector_name} ({matched_group[0] if matched_group else sym})",
    ]
    if catalyst.last_3_sessions:
        bar_str = "; ".join(f"{b.label}: {b.price_change_pct:+.2f}% ({b.vol_vs_avg20:.2f}x)" for b in catalyst.last_3_sessions)
    else:
        bar_str = f"1D {confirm.ret_1d_pct:+.2f}% ({confirm.vol_ratio:.2f}x)"

    last_3_summary = {
        "price_and_volume": bar_str,
        "delivery": f"{deliv:.1f}% (Indirect indicator)" if deliv is not None else "Unavailable",
        "institutional_transactions": (
            f"Confirmed bulk/block deals: {deals_for_sym}" if deals_for_sym
            else "No confirmed stock-specific institutional transactions available (high volume alone does not prove institutional buying)."
        ),
    }
    mkt_summary = {
        "relative_strength": f"vs {confirm.sector_name}: {'Positive' if confirm.outperforming_sector else 'Lagging'} | vs Nifty: {'Positive' if confirm.outperforming_nifty else 'Lagging'}",
        "vwap": confirm.vwap_info.intraday_behaviour,
        "sector": f"{confirm.sector_name} 5D: {confirm.sector_ret_5d_pct}% | Regime: {confirm.market_regime}",
    }

    if critical_blocks:
        inv_status = "CONCERN / DO NOT CHASE"
    elif not catalyst.verified_exchange_filing:
        inv_status = "UNDER INVESTIGATION"
    elif confirm.confirmation_strength == "Strong" and catalyst.reaction_status in (ReactionStatus.EARLY_DISCOVERY, ReactionStatus.STEALTH_ACCUMULATION):
        inv_status = "CONFIRMED OPPORTUNITY"
    else:
        inv_status = "AWAITING CONFIRMATION"

    return InvestigationSheet(
        items=items,
        area_counts=counts,
        information_discovered=info_discovered,
        company_relevance=comp_rel,
        last_3_sessions_summary=last_3_summary,
        market_behaviour_summary=mkt_summary,
        confirmed_evidence=confirmed_ev,
        uncertainties=uncertainties,
        concerns=concerns,
        critical_blocks=critical_blocks,
        investigation_status=inv_status,
    )
