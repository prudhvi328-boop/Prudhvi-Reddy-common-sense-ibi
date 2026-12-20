"""Stage 3C: Regime-Gated Evidence-Based Judgement Engine (BUY / WATCH / WAIT / AVOID | Opening Stance)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from config.settings import CAP_TIER_ORDER, TIER_TURNOVER_MIN_CR, Settings, settings
from stage1_discovery.accumulation_detector import AccumulationFootprint, SignalClassification
from stage1_discovery.catalyst_classifier import CatalystAssessment, ReactionStatus
from stage1_discovery.macro_regime import MacroRegimeAssessment, RegimeGateStatus, RegimeLabel
from stage2_confirmation.market_confirm import MarketConfirmation
from stage3_decision.questions_engine import InvestigationSheet
from stage3_decision.trade_planner import TradePlan


def resolve_research_stage(sig_cls: str, is_procedural: bool = False) -> str:
    """Map IBI signal classification into clean Opportunity Stage buckets."""
    sc = (sig_cls or "").upper()
    if "DISTRIBUTION" in sc:
        return "DISTRIBUTION_CHURN"
    if "LATE DISCOVERY" in sc or "POST-REACTION" in sc or "FADING" in sc:
        return "LATE_MOMENTUM"
    if is_procedural:
        return "PROCEDURAL_FILING"
    if "EARLY ACCUMULATION" in sc:
        return "EARLY_DISCOVERY"
    if "ABSORPTION" in sc:
        return "DEVELOPING_ACCUMULATION"
    if "PRE-CATALYST" in sc:
        return "CATALYST_EMERGING"
    if "CONFIRMED MOMENTUM" in sc:
        return "CONFIRMED_MOMENTUM"
    return "INSUFFICIENT"


@dataclass
class CandidateDecision:
    """Final reasoned investigation outcome for a single NSE stock (no numeric score)."""

    rank: int
    symbol: str
    catalyst: CatalystAssessment
    confirmation: MarketConfirmation
    plan: TradePlan
    investigation: InvestigationSheet
    decision: str   # "BUY" | "WAIT" | "WATCH" | "AVOID"
    plain_reason: str
    key_risks: str
    opening_stance: str = "WAIT"  # "BUY" | "WATCH" | "WAIT" | "REJECT"
    catalyst_quality: str = "Moderate"
    regime_alignment: str = "Neutral"
    signal_classification: str = SignalClassification.PRE_CATALYST_WATCH.value
    fundamental_watch: bool = False
    exception_granted: bool = False
    candidate_group: str = "Confirmed Catalyst"  # "Early Accumulation / Pre-Catalyst" | "Confirmed Catalyst" | "Distribution / Fading Warning"
    research_stage: str = "CATALYST_EMERGING"
    execution_stance: str = "DEFER_WAIT"
    liquidity_gate_ok: bool = True


def _assign_candidate_group(cat: CatalystAssessment, conf: MarketConfirmation) -> str:
    sc = conf.signal_classification
    if (
        sc in (SignalClassification.DISTRIBUTION_WARNING.value, SignalClassification.POST_REACTION_FADING.value)
        or cat.sentiment == "negative"
        or conf.confirmation_strength == "Contradicted"
    ):
        return "Distribution / Fading Warning"
    if sc in (
        SignalClassification.EARLY_ACCUMULATION.value,
        SignalClassification.PRE_CATALYST_WATCH.value,
        SignalClassification.POSSIBLE_ABSORPTION.value,
    ) and not cat.verified_exchange_filing:
        return "Early Accumulation / Pre-Catalyst"
    return "Confirmed Catalyst"


def evaluate_and_rank_candidates(
    items: List[tuple[CatalystAssessment, MarketConfirmation, TradePlan, InvestigationSheet]],
    cfg: Settings = settings,
    macro_regime: Optional[MacroRegimeAssessment] = None,
    footprints_by_symbol: Optional[Dict[str, AccumulationFootprint]] = None,
) -> List[CandidateDecision]:
    """
    Reach an honest, regime-gated, evidence-based judgement without arbitrary scores:
      - In SHOCK / DISLOCATION: immediate long promotion (BUY) is SUSPENDED unless strict exception applies;
        confirmed strong catalysts retain high catalyst_quality (fundamental WATCH) with WAIT opening stance.
      - In BROAD RISK-OFF: downgrade absorption / early-accumulation unless stock & sector show genuine RS.
      - Separates Catalyst Quality from Regime Alignment and Opening Stance (WATCH / WAIT / REJECT / BUY).
    """
    raw_decisions: List[CandidateDecision] = []
    gate_status = macro_regime.regime_gate_status if macro_regime is not None else RegimeGateStatus.OPEN
    regime_label = macro_regime.regime_label if macro_regime is not None else RegimeLabel.BROAD_RISK_ON
    fp_map = footprints_by_symbol or {}

    for cat, conf, plan, inv in items:
        has_critical_block = bool(inv.critical_blocks)
        fp = fp_map.get(cat.symbol)
        sig_cls = fp.classification.value if fp is not None else conf.signal_classification
        c_group = _assign_candidate_group(cat, conf)

        is_proc = bool(getattr(cat, "is_procedural_notice", False))
        research_stage = resolve_research_stage(sig_cls, is_procedural=is_proc)
        tier_floor_cr = TIER_TURNOVER_MIN_CR.get(cat.cap_tier, 3.0)
        avg_turn_cr = getattr(fp, "avg_turnover_20d_cr", None) if fp is not None else getattr(conf, "avg_turnover_20d_cr", None)
        liq_ok = True if avg_turn_cr is None else (float(avg_turn_cr) >= tier_floor_cr)

        # Exception check for SHOCK / DISLOCATION (Section 10.D)
        is_exception = bool(
            regime_label == RegimeLabel.SHOCK_DISLOCATION
            and cat.verified_exchange_filing
            and not is_proc
            and cat.sentiment == "positive"
            and conf.outperforming_sector
            and conf.outperforming_nifty
            and conf.ret_1d_pct > 1.5
            and conf.vol_ratio >= 1.5
            and conf.confirmation_strength == "Strong"
            and not has_critical_block
        )

        # Check negative / distribution / extended blocks
        # Note: in SHOCK / DISLOCATION, Bearish market regime triggers F1 critical block for immediate trading,
        # but we must separate "timing/regime block" from stock-level distribution/overextension/illiquidity.
        non_regime_blocks = [b for b in inv.critical_blocks if not b.startswith("F1:")]

        is_adverse_or_extended = (
            bool(non_regime_blocks)
            or conf.confirmation_strength == "Contradicted"
            or cat.reaction_status in (ReactionStatus.LATE_DISCOVERY, ReactionStatus.POST_REACTION, ReactionStatus.FRAGILE_MOVE)
            or cat.sentiment == "negative"
            or sig_cls in (SignalClassification.DISTRIBUTION_WARNING.value, SignalClassification.POST_REACTION_FADING.value)
        )

        if is_adverse_or_extended:
            decision = "AVOID"
            opening_stance = "REJECT"
            fund_watch = bool(cat.verified_exchange_filing and (not is_proc) and cat.improves_business_prospects and cat.sentiment == "positive")
            block_detail = non_regime_blocks[0].split(": ", 1)[1] if non_regime_blocks else (
                inv.critical_blocks[0].split(": ", 1)[1] if inv.critical_blocks else conf.vwap_info.intraday_behaviour
            )
            reason = f"Avoid {cat.symbol} for immediate long setup: {block_detail}."
        elif is_proc:
            decision = "WAIT"
            opening_stance = "WAIT"
            fund_watch = False
            reason = f"Statutory/procedural disclosure on {cat.symbol} — demoted from high-conviction catalyst list; inspect only if independent footprint emerges."
        elif gate_status == RegimeGateStatus.SUSPENDED and not is_exception:
            fund_watch = cat.verified_exchange_filing and cat.improves_business_prospects
            if cat.verified_exchange_filing:
                decision = "WAIT"
                opening_stance = "WAIT"
                reason = (
                    f"Regime gate SUSPENDED ({regime_label.value}): {cat.symbol} has {cat.catalyst_quality} fundamental catalyst "
                    f"({cat.contract_type}), but regime alignment is {conf.regime_alignment}. "
                    f"Keep on fundamental WATCH; defer entry until market breadth stabilizes and open checks pass."
                )
            else:
                decision = "WATCH"
                opening_stance = "WATCH"
                reason = (
                    f"Research-only WATCH ({sig_cls}): immediate long setups suspended in {regime_label.value}. "
                    f"Await verified catalyst and regime/sector stabilization."
                )
        elif (
            cat.verified_exchange_filing
            and liq_ok
            and cat.reaction_status in (ReactionStatus.EARLY_DISCOVERY, ReactionStatus.STEALTH_ACCUMULATION)
            and conf.confirmation_strength == "Strong"
            and not has_critical_block
            and (gate_status != RegimeGateStatus.SELECTIVE or (conf.outperforming_sector and conf.outperforming_nifty))
        ):
            decision = "BUY"
            opening_stance = "BUY"
            fund_watch = True
            reason = (
                f"Confirmed {cat.category.replace('_', ' ')} ({cat.reaction_status.value}, {cat.cap_tier} cap) backed by "
                f"VWAP control ({conf.vwap_info.vwap_sustain_pct:.0f}% above), {conf.vol_ratio:.2f}x volume, and peer/sector outperformance."
            )
        elif not cat.verified_exchange_filing:
            decision = "WATCH"
            opening_stance = "WATCH"
            fund_watch = False
            pre_note = (
                f"3D pre-news volume footprint ({cat.pre_news_signal.note})"
                if cat.pre_news_signal is not None
                else f"classification {sig_cls}; no official exchange filing yet"
            )
            reason = (
                f"Investigate further ({cat.source_type}): {pre_note}. "
                "Uncertainty remains visible — await official confirmation or clear breakout before buying."
            )
        else:
            decision = "WAIT"
            opening_stance = "WAIT"
            fund_watch = cat.improves_business_prospects
            wait_notes = []
            if cat.reaction_status not in (ReactionStatus.EARLY_DISCOVERY, ReactionStatus.STEALTH_ACCUMULATION):
                wait_notes.append(f"reaction is {cat.reaction_status.value}")
            if conf.confirmation_strength != "Strong":
                wait_notes.append(f"market confirmation is {conf.confirmation_strength}")
            if conf.regime_alignment == "Adverse":
                wait_notes.append(f"regime alignment is {conf.regime_alignment}")
            reason = f"Wait on {cat.symbol}: " + (", ".join(wait_notes) if wait_notes else "awaiting cleaner confirmation and entry.")

        risk_list = inv.critical_blocks + inv.uncertainties[:2] + inv.concerns[:2]
        key_risks = "; ".join(r.split(": ", 1)[-1] for r in risk_list[:3]) or f"SL risk {plan.risk_pct:.2f}%"

        exec_map = {
            "BUY": "EXECUTE_ELIGIBLE",
            "WATCH": "INVESTIGATE_EARLY",
            "WAIT": "DEFER_WAIT",
            "AVOID": "DO_NOT_CHASE",
        }
        raw_decisions.append(
            CandidateDecision(
                rank=0,
                symbol=cat.symbol,
                catalyst=cat,
                confirmation=conf,
                plan=plan,
                investigation=inv,
                decision=decision,
                plain_reason=reason,
                key_risks=key_risks,
                opening_stance=opening_stance,
                catalyst_quality=cat.catalyst_quality,
                regime_alignment=conf.regime_alignment,
                signal_classification=sig_cls,
                fundamental_watch=fund_watch,
                exception_granted=is_exception,
                candidate_group=c_group,
                research_stage=research_stage,
                execution_stance=exec_map.get(decision, "DEFER_WAIT"),
                liquidity_gate_ok=liq_ok,
            )
        )

    dec_order = {"BUY": 0, "WAIT": 1, "WATCH": 2, "AVOID": 3}
    qual_order = {"High": 0, "Moderate": 1, "Speculative": 2, "Unverified": 3, "Low (Procedural)": 4, "Negative": 5}
    align_order = {"Supportive": 0, "Neutral": 1, "Unclear": 2, "Adverse": 3}
    cap_order = {tier: i for i, tier in enumerate(CAP_TIER_ORDER)}
    stage_order = {
        "CONFIRMED_MOMENTUM": 0,
        "EARLY_DISCOVERY": 1,
        "DEVELOPING_ACCUMULATION": 2,
        "CATALYST_EMERGING": 3,
        "INSUFFICIENT": 4,
        "LATE_MOMENTUM": 5,
        "PROCEDURAL_FILING": 6,
        "DISTRIBUTION_CHURN": 7,
    }
    raw_decisions.sort(
        key=lambda d: (
            dec_order[d.decision],
            stage_order.get(d.research_stage, 4),
            0 if d.liquidity_gate_ok else 1,
            cap_order.get(d.catalyst.cap_tier, len(CAP_TIER_ORDER)),
            qual_order.get(d.catalyst_quality, 3),
            align_order.get(d.regime_alignment, 2),
            -d.confirmation.vol_ratio,
            d.symbol,
        )
    )

    buy_count = 0
    for d in raw_decisions:
        if d.decision == "BUY":
            buy_count += 1
            if buy_count > cfg.MAX_DAILY_BUY_CANDIDATES:
                d.decision = "WAIT"
                d.opening_stance = "WAIT"
                d.plain_reason = f"Deferred to WAIT (capped at top {cfg.MAX_DAILY_BUY_CANDIDATES} BUY candidates per session)."

    for idx, d in enumerate(raw_decisions, 1):
        d.rank = idx

    return raw_decisions
