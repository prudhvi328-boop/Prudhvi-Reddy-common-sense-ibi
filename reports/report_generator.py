"""Comprehensive Daily Indian Equity Briefing & Evidence-Based Investigation Report Generator (No Numeric Scoring)."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from config.settings import BRIEFING_JSON_PATH, DATA_DIR, JOURNAL_PATH, REPORTS_DIR
from stage1_discovery.accumulation_detector import AccumulationFootprint, UniverseScanCoverage
from stage1_discovery.macro_regime import MacroRegimeAssessment
from stage1_discovery.nse_unusual_scanner import gocharting_url
from stage2_confirmation.market_confirm import MANDATORY_OPEN_CHECKS
from stage3_decision.decision_engine import CandidateDecision
from stage3_decision.follow_through import FollowThroughRecord, ReassessedHypothesis


@dataclass
class DailyBriefing:
    """Complete 10-section daily Indian equity research briefing payload."""

    briefing_date: str
    macro_regime: MacroRegimeAssessment
    flows: dict
    coverage: UniverseScanCoverage
    footprints: List[AccumulationFootprint]
    decisions: List[CandidateDecision]
    reassessed_hypotheses: List[ReassessedHypothesis] = field(default_factory=list)
    follow_through: List[FollowThroughRecord] = field(default_factory=list)
    delivery_raw: Dict[str, object] = field(default_factory=dict)


class ReportGenerator:
    """Generates 10-section Daily Briefings, CSV summaries, Checklist Audit CSV, JSON state, and Trade Journal."""

    def __init__(self, reports_dir: Path = REPORTS_DIR, data_dir: Path = DATA_DIR) -> None:
        self.reports_dir = reports_dir
        self.data_dir = data_dir
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def build_summary_dataframe(decisions: List[CandidateDecision]) -> pd.DataFrame:
        rows = [
            {
                "Rank": d.rank,
                "Stock": d.symbol,
                "Cap_Tier": d.catalyst.cap_tier,
                "Catalyst": f"{d.catalyst.category.replace('_', ' ').title()} ({d.catalyst.source})",
                "Catalyst_Description": d.catalyst.headline,
                "Contract_Type": d.catalyst.contract_type,
                "Catalyst_Quality": d.catalyst_quality,
                "Regime_Alignment": d.regime_alignment,
                "Signal_Classification": d.signal_classification,
                "Candidate_Group": d.candidate_group,
                "Source_Type": d.catalyst.source_type,
                "Provenance_Tier": d.catalyst.provenance_tier,
                "Materiality": d.catalyst.materiality,
                "Procedural_Notice": d.catalyst.is_procedural_notice,
                "Research_Stage": d.research_stage,
                "Execution_Stance": d.execution_stance,
                "Liquidity_Gate_OK": d.liquidity_gate_ok,
                "Cap_Verified": d.catalyst.cap_verified,
                "Claim_Summary": d.catalyst.claim_summary,
                "Verification": d.catalyst.verification_status,
                "Investigation_Status": d.investigation.investigation_status,
                "Reaction status": d.catalyst.reaction_status.value,
                "Pre_5D_Ret": d.catalyst.pre_news_5d_return_pct,
                "Pre_5D_Vol": d.catalyst.pre_news_5d_vol_ratio,
                "Market confirmation": d.confirmation.confirmation_strength,
                "Decision": d.decision,
                "Opening_Stance": d.opening_stance,
                "Fundamental_Watch": d.fundamental_watch,
                "Reason": d.plain_reason,
                "Key_Risks": d.key_risks,
                "Entry_Trigger": d.plan.entry_trigger,
                "Max_Entry": d.plan.max_acceptable_entry,
                "Stop_Loss": d.plan.stop_loss,
                "Target": d.plan.target_price,
                "RR": d.plan.reward_risk_ratio,
                "Broadcast_Time": d.catalyst.broadcast_time,
                "Polled_Time": d.catalyst.polled_time,
                "Source_URL": d.catalyst.source_url,
            }
            for d in decisions
        ]
        return pd.DataFrame(rows)

    @staticmethod
    def build_checklist_dataframe(decisions: List[CandidateDecision]) -> pd.DataFrame:
        rows = []
        for d in decisions:
            for it in d.investigation.items:
                rows.append(
                    {
                        "Stock": d.symbol,
                        "Decision": d.decision,
                        "Opening_Stance": d.opening_stance,
                        "Q_ID": it.q_id,
                        "Investigation_Area": it.area,
                        "Question": it.question,
                        "Status": it.status,
                        "Evidence_Type": it.evidence_type,
                        "Answer": it.answer,
                        "Critical_Concern": it.is_critical_concern,
                    }
                )
        return pd.DataFrame(rows)

    @staticmethod
    def format_detailed_stock(d: CandidateDecision) -> str:
        c = d.catalyst
        m = d.confirmation
        p = d.plan
        inv = d.investigation
        vwap_val = f"Rs {m.vwap_info.vwap:.2f}" if m.vwap_info.vwap else "Deferred / Unavailable"
        concerns_list = inv.critical_blocks + inv.uncertainties[:2] + inv.concerns[:3]
        if not concerns_list:
            concerns_list = [f"Structural risk: SL {p.risk_pct:.2f}%"]

        lines = [
            f"### {d.rank}. {d.symbol} — {c.headline}",
            f"**{inv.investigation_status}** | Decision: **`{d.decision}`** | Opening Stance: **`{d.opening_stance}`** | Cap Tier: **{c.cap_tier}** | Catalyst Quality: **{d.catalyst_quality}** | Regime Alignment: **{d.regime_alignment}** | Signal: **{d.signal_classification}**",
            "",
            "**1. Information discovered**",
        ]
        for ln in inv.information_discovered:
            lines.append(f"- {ln}")
        lines.append(f"- Contract / Disclosure Type: {c.contract_type}")
        lines.extend(["", "**2. Company relevance**"])
        for ln in inv.company_relevance:
            lines.append(f"- {ln}")
        lines.append(f"- Verify at open: {c.what_to_verify_at_open}")
        lines.extend(
            [
                "",
                "**3. Last 3 sessions**",
                f"- Price & Volume: {inv.last_3_sessions_summary.get('price_and_volume', 'N/A')}",
                f"- Delivery: {inv.last_3_sessions_summary.get('delivery', 'Unavailable')}",
                f"- Institutional transactions: {inv.last_3_sessions_summary.get('institutional_transactions', 'Unavailable')}",
                "",
                "**4. Market behaviour**",
                f"- Relative strength: {inv.market_behaviour_summary.get('relative_strength', 'N/A')}",
                f"- VWAP: {vwap_val} — {inv.market_behaviour_summary.get('vwap', 'N/A')}",
                f"- Sector & Regime: {inv.market_behaviour_summary.get('sector', 'N/A')}",
                f"- Price change (1D/3D/5D/10D): {m.ret_1d_pct:+.2f}% / {m.ret_3d_pct:+.2f}% / {m.ret_5d_pct:+.2f}% / {m.ret_10d_pct:+.2f}% | Volume: {m.vol_ratio:.2f}x 20D avg",
                "",
                "**5. Concerns**",
            ]
        )
        for con in concerns_list[:5]:
            lines.append(f"- {con}")
        lines.extend(
            [
                "",
                "**6. Final judgement**",
                f"- Decision: **{d.decision}** (Opening Stance: **{d.opening_stance}**)",
                f"- Reason: {d.plain_reason}",
                f"- Plan ({p.horizon}): Entry Rs {p.entry_trigger:.2f} (Max Rs {p.max_acceptable_entry:.2f}) | SL Rs {p.stop_loss:.2f} (-{p.risk_pct:.2f}%) | Target Rs {p.target_price:.2f} (+{p.reward_pct:.2f}%) | R:R {p.reward_risk_ratio:.2f}",
                f"- Invalidation: {p.invalidation_condition}",
                f"- Chart (Support/Resistance & Pivots): [GoCharting ({d.symbol})]({gocharting_url(d.symbol)})",
                f"- Source: {c.source_url or c.source}",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def generate_daily_briefing_markdown(b: DailyBriefing) -> str:
        """Render the complete 10-section causal-hierarchy daily Indian equity briefing."""
        mr = b.macro_regime
        fl = b.flows
        cov = b.coverage
        session_desc = {
            "pre_open": "Pre-open / ~9:00 AM IST research briefing (live opening VWAP/confirmation deferred until market open).",
            "post_close": "After-close review of the latest completed NSE session (not a pre-open live trade trigger).",
            "intraday": "Live intraday confirmation briefing (5m/15m VWAP & opening behaviour evaluated where available).",
        }.get(mr.session_type, mr.session_type)

        lines: List[str] = [
            f"# Indian Equity Daily Briefing — {b.briefing_date}",
            f"**Market Regime:** `{mr.regime_label.value}` (Confidence: {mr.confidence})  ",
            f"**Immediate Long-Accumulation Gate:** `{mr.regime_gate_status.value}`  ",
            f"**Latest Completed NSE Session:** {mr.latest_nse_trade_date} | **Generated:** {mr.report_timestamp}  ",
            f"**Report Context:** {session_desc}",
            "",
            "---",
            "",
            "## 1. Regime First: What Changed Overnight and Why It Matters",
            "",
            "| Indicator | Close / Reading | 1D % | 5D % | Source |",
            "|---|---|---|---|---|",
        ]
        for bm in mr.benchmarks:
            c_str = f"{bm.close:,.2f}" if bm.close is not None else "N/A"
            d1 = f"{bm.change_1d_pct:+.2f}%" if bm.change_1d_pct is not None else "N/A"
            d5 = f"{bm.ret_5d_pct:+.2f}%" if bm.ret_5d_pct is not None else "N/A"
            lines.append(f"| {bm.name} | {c_str} | {d1} | {d5} | {bm.source} |")

        lines.append(f"| India VIX | {mr.india_vix_display} | — | — | Market / NSE |")
        if mr.all_stock_advances is not None and mr.all_stock_declines is not None:
            tot = max(mr.all_stock_advances + mr.all_stock_declines, 1)
            adv_p = round(mr.all_stock_advances / tot * 100.0, 1)
            lines.append(f"| All-Stock Breadth | {mr.all_stock_advances:,} Adv / {mr.all_stock_declines:,} Dec ({adv_p}% advancing) | — | — | Broad Market |")
        if mr.sector_advances + mr.sector_declines > 0:
            lines.append(
                f"| Sector-Index Breadth | {mr.sector_advances} Adv / {mr.sector_declines} Dec ({mr.sector_decline_pct:.1f}% declining) | — | — | Sector Indices |"
            )

        if mr.global_indicators:
            lines.extend(["", "**Global Risk Appetite:**", ""])
            for g in mr.global_indicators:
                c_str = f"{g.close:,.2f}" if g.close is not None else "N/A"
                d1 = f"{g.change_1d_pct:+.2f}%" if g.change_1d_pct is not None else "N/A"
                lines.append(f"- **{g.name}:** {c_str} ({d1})")

        if mr.vix_discrepancy:
            lines.extend(["", f"> **Source Discrepancy Retained:** {mr.vix_discrepancy}"])

        lines.extend(["", f"**Why the regime is `{mr.regime_label.value}`:**"])
        for f in mr.supporting_facts:
            lines.append(f"- {f}")

        if mr.contradictory_evidence:
            lines.extend(["", "**Contradictory / Nuance Evidence:**"])
            for c in mr.contradictory_evidence:
                lines.append(f"- {c}")

        lines.extend(
            [
                "",
                f"**Regime Gate Outcome (`{mr.regime_gate_status.value}`):** {mr.gate_reason}",
                f"- *Exception Rule:* {mr.exception_rule}",
            ]
        )
        if mr.gate_lift_conditions:
            lines.append("")
            lines.append("**What Would Lift the Regime Gate:**")
            for gl in mr.gate_lift_conditions:
                lines.append(f"- {gl}")

        lines.extend(
            [
                "",
                "## 2. Macro → Sector → Stock Transmission",
                "",
            ]
        )
        if mr.transmissions:
            lines.extend(
                [
                    "| Macro / Market Development | Sector Transmission | Stocks or Groups to Monitor | Policy / Exposure Qualification |",
                    "|---|---|---|---|",
                ]
            )
            for t in mr.transmissions:
                lines.append(
                    f"| {t.macro_development} | {t.sector_transmission} | {t.stocks_or_groups} | {t.policy_or_exposure_qualification or 'Verify primary company exposure'} |"
                )
        else:
            lines.append("- No extraordinary overnight macro/fiscal dislocation shocks flagged; monitor sector relative strength.")

        lines.extend(
            [
                "",
                "## 3. FII/DII Cash Flows and Derivatives",
                "",
                f"**Latest Verified Cash-Flow Date:** `{fl.get('cash_trade_date', 'Unavailable')}` | **Status:** `{fl.get('cash_data_status', 'Unavailable')}` ({fl.get('cash_source', 'NSE')})",
                "",
                "| Cash-Market Participant | Gross Purchases (Rs Cr) | Gross Sales (Rs Cr) | Net (Rs Cr) |",
                "|---|---|---|---|",
            ]
        )
        fb = f"{fl['fii_gross_buy_cr']:,.2f}" if fl.get("fii_gross_buy_cr") is not None else "Unavailable"
        fs = f"{fl['fii_gross_sell_cr']:,.2f}" if fl.get("fii_gross_sell_cr") is not None else "Unavailable"
        fn = f"{float(fl.get('fii_net_cr', 0.0)):+,.2f}"
        db = f"{fl['dii_gross_buy_cr']:,.2f}" if fl.get("dii_gross_buy_cr") is not None else "Unavailable"
        ds = f"{fl['dii_gross_sell_cr']:,.2f}" if fl.get("dii_gross_sell_cr") is not None else "Unavailable"
        dn = f"{float(fl.get('dii_net_cr', 0.0)):+,.2f}"
        cn = f"{float(fl.get('combined_net_cr', float(fl.get('fii_net_cr', 0.0)) + float(fl.get('dii_net_cr', 0.0)))):+,.2f}"
        lines.extend(
            [
                f"| FII / FPI | {fb} | {fs} | {fn} |",
                f"| DII | {db} | {ds} | {dn} |",
                f"| **Combined** | — | — | **{cn}** |",
                "",
                "*Note:* Provisional NSE cash-market series are distinct from final NSDL/CDSL settlement/custody data and media estimates; dates and methodologies are never mixed.",
                "",
                f"**Institutional Posture Interpretation:** {mr.institutional_posture_summary}",
                "",
            ]
        )

        deriv = fl.get("derivatives_oi") or {}
        if deriv:
            lines.extend(
                [
                    f"**Participant-Wise Derivatives Positioning** (Date: `{deriv.get('trade_date', 'N/A')}`, Source: {deriv.get('source_provider', 'NSE')})",
                    "",
                    "| Segment | Participant | Long | Short | Net | Net Change |",
                    "|---|---|---|---|---|---|",
                ]
            )
            for seg_key, seg_label in (("index_futures", "Index Futures"), ("stock_futures", "Stock Futures")):
                for part, vals in (deriv.get(seg_key) or {}).items():
                    nc = f"{vals['net_change']:+,}" if vals.get("net_change") is not None else "N/A"
                    lines.append(
                        f"| {seg_label} | {part} | {vals.get('long', 0):,} | {vals.get('short', 0):,} | {vals.get('net', 0):+,} | {nc} |"
                    )
            fii_opt = deriv.get("fii_options") or {}
            if fii_opt:
                lines.append("")
                lines.append("**FII Options Positioning:**")
                for opt_k, opt_lbl in (
                    ("index_calls", "Index Calls"),
                    ("index_puts", "Index Puts"),
                    ("stock_calls", "Stock Calls"),
                    ("stock_puts", "Stock Puts"),
                ):
                    if opt_k in fii_opt:
                        ov = fii_opt[opt_k]
                        nc = f", net change {ov['net_change']:+,}" if ov.get("net_change") is not None else ""
                        lines.append(f"- {opt_lbl}: net {ov.get('net', 0):+,} contracts{nc}")
            lines.append(f"- *Limitation:* {deriv.get('caveat', 'Multi-leg/hedging caveat applies.')}")
            lines.append("")
        else:
            lines.extend(["**Participant-Wise Derivatives Positioning:** Unavailable in current run.", ""])

        lines.extend(
            [
                f"**Sector Institutional Flows:** {fl.get('sector_flows_note', 'Unavailable.')}",
                "",
                "**Sector-Index Performance & Breadth (Reported Separately from Flows):**",
                "",
            ]
        )
        if mr.sector_performance:
            lines.extend(["| Sector Index | 1D % | 5D % |", "|---|---|---|"])
            for sp in sorted(mr.sector_performance, key=lambda x: x.change_1d_pct if x.change_1d_pct is not None else -999, reverse=True):
                d1 = f"{sp.change_1d_pct:+.2f}%" if sp.change_1d_pct is not None else "N/A"
                d5 = f"{sp.ret_5d_pct:+.2f}%" if sp.ret_5d_pct is not None else "N/A"
                lines.append(f"| {sp.name} | {d1} | {d5} |")
        else:
            lines.append("- Sector index series unavailable.")

        lines.extend(["", "## 4. Institutional Bulk & Block Deals", ""])
        deal_analysis = fl.get("deal_analysis") or []
        deals_dt = fl.get("deals_trade_date") or fl.get("cash_trade_date") or "Unknown"
        if deal_analysis:
            lines.extend(
                [
                    f"Latest verified exchange deal date: `{deals_dt}`. Official cross-check: [NSE Corporate Filings & Disclosures](https://www.nseindia.com/companies-listing/corporate-filings-announcements).",
                    "",
                    "| Stock | Type | Exchange | Disclosed Activity | Classification & Interpretation |",
                    "|---|---|---|---|---|",
                ]
            )
            for da in deal_analysis:
                lines.append(
                    f"| {da['symbol']} | {da['deal_type']} | {da['exchange']} | {da['disclosed_activity']} | {da['classification']}: {da['interpretation']} |"
                )
        else:
            lines.append("- No disclosed bulk/block deals retrieved for the current session; verify via [NSE Large Deals / Disclosures](https://www.nseindia.com/companies-listing/corporate-filings-announcements).")

        lines.extend(
            [
                "",
                "## 5. Early-Accumulation Detector: Coverage & Data Integrity",
                "",
                f"- **Universe Scanned:** {cov.universe_name} (`{cov.total_scanned}` of `{cov.total_targeted}` targeted; `{cov.excluded_count}` excluded)",
                f"- **Full-Universe Scan Claimed?** {'Yes' if cov.is_full_universe_scan else 'No — targeted/partial universe scan only; do not extrapolate as full NSE cash-equity scan'}",
                f"- **Data Source:** {cov.data_source} | **Latest Price Date:** `{cov.latest_price_date}` | **Latest Delivery Date:** `{cov.latest_delivery_date}`",
            ]
        )
        for note in cov.missing_data_notes:
            lines.append(f"- **Data Integrity Note:** {note}")

        if b.footprints:
            lines.extend(
                [
                    "",
                    "### Multi-Horizon Participation & Signal Classification",
                    "",
                    "| Stock | Cap Tier | 1D % | 3D % | 5D % | 10D % | Vol vs 20D | 200 DMA % | Turnover (Cr) | RS vs NIFTY (5D) | Classification |",
                    "|---|---|---|---|---|---|---|---|---|---|---|",
                ]
            )
            for fp in b.footprints:
                r1 = f"{fp.ret_1d_pct:+.2f}%" if fp.ret_1d_pct is not None else "N/A"
                r3 = f"{fp.ret_3d_pct:+.2f}%" if fp.ret_3d_pct is not None else "N/A"
                r5 = f"{fp.ret_5d_pct:+.2f}%" if fp.ret_5d_pct is not None else "N/A"
                r10 = f"{fp.ret_10d_pct:+.2f}%" if fp.ret_10d_pct is not None else "N/A"
                vr = f"{fp.vol_ratio_1d:.2f}x" if fp.vol_ratio_1d is not None else "N/A"
                dma = f"{fp.dist_200dma_pct:+.1f}%" if fp.dist_200dma_pct is not None else "N/A"
                tn = f"Rs {fp.turnover_1d_cr:,.1f}" if fp.turnover_1d_cr is not None else "N/A"
                rsn = f"{fp.rs_nifty_5d:+.2f}%" if fp.rs_nifty_5d is not None else "N/A"
                lines.append(
                    f"| {fp.symbol} | {fp.cap_tier} | {r1} | {r3} | {r5} | {r10} | {vr} ({fp.participation_tier}) | {dma} | {tn} | {rsn} | **{fp.classification.value}** |"
                )

        early_group = [d for d in b.decisions if d.candidate_group == "Early Accumulation / Pre-Catalyst"]
        conf_group = [d for d in b.decisions if d.candidate_group == "Confirmed Catalyst"]
        dist_group = [d for d in b.decisions if d.candidate_group == "Distribution / Fading Warning"]
        lines.extend(["", "**Candidate Grouping Summary:**"])
        lines.append(f"- *Early Accumulation / Pre-Catalyst / Possible Absorption:* {', '.join(d.symbol for d in early_group) or 'None verified'}")
        lines.append(f"- *Confirmed Catalyst / Momentum:* {', '.join(d.symbol for d in conf_group) or 'None'}")
        lines.append(f"- *Distribution / Fading Warnings:* {', '.join(d.symbol for d in dist_group) or 'None'}")

        lines.extend(["", "## 6. Delivery Participation & Earliest-Signal Chronology", ""])
        if cov.delivery_stale_sessions > 0:
            lines.append(
                f"> **Staleness Warning:** Latest delivery data (`{cov.latest_delivery_date}`) lags latest price date (`{cov.latest_price_date}`) by {cov.delivery_stale_sessions} completed session. Do NOT use prior-session delivery as current-session confirmation."
            )
            lines.append("")

        deliv_items = [fp for fp in b.footprints if fp.delivery_pct is not None]
        if deliv_items:
            lines.extend(
                [
                    "| Stock | Delivery Date | Delivery % | Deliv Qty Ratio | 1D % | Interpretation (Indirect Indicator Only) |",
                    "|---|---|---|---|---|---|",
                ]
            )
            for fp in deliv_items:
                d_qr = f"{fp.delivery_qty_ratio:.1f}x" if fp.delivery_qty_ratio is not None else "N/A"
                r1 = f"{fp.ret_1d_pct:+.2f}%" if fp.ret_1d_pct is not None else "N/A"
                lines.append(f"| {fp.symbol} | {fp.delivery_date or 'N/A'} | {fp.delivery_pct:.1f}% | {d_qr} | {r1} | {fp.classification.value} |")
        else:
            lines.append("- Official daily delivery % unavailable in current dataset.")

        lines.extend(
            [
                "",
                "### Earliest-Signal Chronology",
                "",
                "| Stock | Earliest Vol Signal | Earliest Delivery | Earliest RS | First News Date | Preceded News? | Move Since 1st Signal |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for fp in b.footprints:
            prec = "Yes" if fp.participation_preceded_news is True else ("No" if fp.participation_preceded_news is False else "No catalyst yet")
            mv = f"{fp.move_since_first_signal_pct:+.2f}%" if fp.move_since_first_signal_pct is not None else "N/A"
            lines.append(
                f"| {fp.symbol} | {fp.first_volume_signal_date or '—'} | {fp.first_delivery_signal_date or '—'} | {fp.first_rs_signal_date or '—'} | {fp.first_news_date or '—'} | {prec} | {mv} |"
            )

        lines.extend(
            [
                "",
                "## 7. Company Catalysts & News (Quality vs Regime Alignment)",
                "",
                "| Stock | Cap Tier | Contract / Event Type | Catalyst Description & Date | Catalyst Quality | Regime Alignment | Stance | Source |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for d in b.decisions:
            c = d.catalyst
            src_link = f"[{c.source}]({c.source_url})" if c.source_url else c.source
            desc_clean = c.headline.replace("|", "/").strip()
            lines.append(
                f"| {d.symbol} | {c.cap_tier} | {c.contract_type} | {desc_clean[:180]} ({c.broadcast_time[:10]}) | **{d.catalyst_quality}** | {d.regime_alignment} | **{d.opening_stance}** | {src_link} |"
            )

        lines.extend(["", "## 8. Prior-Session Hypotheses Reassessed & Follow-Through", ""])
        if b.reassessed_hypotheses:
            lines.extend(
                [
                    "| Candidate | Signal Date | Original Evidence | Today's Regime | Stock 1D % | Status | Reassessment |",
                    "|---|---|---|---|---|---|---|",
                ]
            )
            for rh in b.reassessed_hypotheses:
                sm = f"{rh.stock_move_pct:+.2f}%" if rh.stock_move_pct is not None else "Unverified"
                lines.append(
                    f"| {rh.symbol} | {rh.signal_date} | {rh.original_evidence} | {rh.today_regime} | {sm} | **{rh.status}** | {rh.reassessment_note} |"
                )
            lines.extend(
                [
                    "",
                    "*Timing vs Fundamental Invalidation:* Timing invalidation in an adverse regime does not prove prior delivery was distribution or that company fundamentals deteriorated. Systematic de-risking can plausibly overwhelm stock-specific demand (interpretation).",
                    "",
                    "**Evidence Required to Restore Hypotheses:**",
                ]
            )
            for rc in b.reassessed_hypotheses[0].restoration_criteria:
                lines.append(f"- {rc}")
        else:
            lines.append("- No prior-session accumulation/absorption hypotheses logged for reassessment yet.")

        if b.follow_through:
            lines.extend(
                [
                    "",
                    "**Follow-Through Observation Log (1/3/5/10 Sessions):**",
                    "",
                    "| Stock | First Signal | Sessions | 1D % | 3D % | 5D % | 10D % | MFE % | MAE % | Outcome |",
                    "|---|---|---|---|---|---|---|---|---|---|",
                ]
            )
            for ft in b.follow_through:
                fmt = lambda v: f"{v:+.2f}%" if v is not None else "—"
                lines.append(
                    f"| {ft.symbol} | {ft.first_signal_date} | {ft.sessions_elapsed} | {fmt(ft.ret_1d_pct)} | {fmt(ft.ret_3d_pct)} | {fmt(ft.ret_5d_pct)} | {fmt(ft.ret_10d_pct)} | {fmt(ft.mfe_pct)} | {fmt(ft.mae_pct)} | {ft.outcome_status} |"
                )

        lines.extend(
            [
                "",
                "## 9. Opening Watchlist & Confirmation Framework",
                "",
                "| Rank | Stock | Cap Tier | Fundamental / Participation Reason | Catalyst Quality | Regime Alignment | Stance | VWAP / Confirmation |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for d in b.decisions:
            lines.append(
                f"| {d.rank} | {d.symbol} | {d.catalyst.cap_tier} | {d.plain_reason[:125]} | {d.catalyst_quality} | {d.regime_alignment} | **{d.opening_stance}** | {d.confirmation.confirmation_strength} |"
            )

        lines.extend(["", "**Mandatory Checks Before Any Long Setup at the Open:**"])
        for chk in MANDATORY_OPEN_CHECKS:
            lines.append(f"- {chk}")

        deferred_cnt = sum(1 for d in b.decisions if d.confirmation.vwap_info.confirmation_deferred)
        if deferred_cnt:
            lines.append(
                f"- *VWAP Deferral Notice:* Live VWAP and opening confirmation are deferred for {deferred_cnt} candidate(s) because timestamped intraday bars are unavailable or the session is pre-open/post-close."
            )

        resilient_secs = [s.name for s in mr.sector_performance if (s.change_1d_pct or -99) > 0]
        weak_secs = [s.name for s in mr.sector_performance if (s.change_1d_pct or 99) < -0.5]
        exceptions = [d.symbol for d in b.decisions if d.exception_granted]
        top_priorities = [d.symbol for d in b.decisions if d.decision in ("BUY", "WAIT", "WATCH")][:5]

        lines.extend(
            [
                "",
                "## 10. Final Assessment & Key Limitations",
                "",
                f"- **Market Regime:** `{mr.regime_label.value}` | **Research Scan:** `OPEN` | **Immediate Long Setups:** `{mr.regime_gate_status.value}`",
                f"- **Regime Exceptions Granted:** {', '.join(exceptions) if exceptions else 'None'}",
                f"- **Sector Leadership / Resilience:** {', '.join(resilient_secs) if resilient_secs else 'None clearly leading'}",
                f"- **Major Sector Weakness:** {', '.join(weak_secs) if weak_secs else 'None broad'}",
                f"- **Institutional-Flow Interpretation:** {mr.institutional_posture_summary}",
                f"- **Top Research Priorities:** {', '.join(top_priorities) if top_priorities else 'None'}",
            ]
        )
        if mr.gate_lift_conditions:
            lines.append(f"- **What Would Lift the Regime Gate:** {' '.join(mr.gate_lift_conditions)}")

        lines.extend(
            [
                "",
                "> **Disclaimer:** This is an evidence-led equity research briefing, not personalized financial advice. It does not place orders or claim execution.",
                "",
                "**Key Data Limitations:**",
            ]
        )
        all_lims = list(dict.fromkeys(mr.data_limitations + cov.missing_data_notes))
        if all_lims:
            for lim in all_lims:
                lines.append(f"- {lim}")
        else:
            lines.append("- None flagged beyond standard provisional vs final settlement timing.")

        lines.extend(["", "---", "", "## Appendix: 51-Question Stock Investigation Answer Sheets", ""])
        for d in b.decisions:
            lines.append(ReportGenerator.format_detailed_stock(d))
            lines.append("\n---\n")

        return "\n".join(lines)

    @staticmethod
    def save_briefing_json(b: DailyBriefing, path: Path = BRIEFING_JSON_PATH) -> Path:
        """Persist structured briefing metadata for the Streamlit dashboard."""
        stage_buckets: Dict[str, List[str]] = {}
        index_memberships_by_symbol: Dict[str, List[str]] = {}
        for fp in b.footprints:
            if getattr(fp, "index_memberships", None):
                index_memberships_by_symbol[fp.symbol] = list(fp.index_memberships)
        for d in b.decisions:
            st = getattr(d, "research_stage", "CATALYST_EMERGING")
            stage_buckets.setdefault(st, []).append(d.symbol)

        data_as_of = b.macro_regime.data_as_of or b.macro_regime.latest_nse_trade_date
        generated_at = b.macro_regime.generated_at or b.macro_regime.report_timestamp
        session_state = b.macro_regime.market_session_state or str(b.macro_regime.session_type or "").upper()

        flows_clean = {k: v for k, v in b.flows.items() if k not in ("news_events", "global_intelligence")}
        gi_raw = b.flows.get("global_intelligence") or {}
        if isinstance(gi_raw, dict) and gi_raw:
            flows_clean["global_intelligence"] = {
                "sources_count": gi_raw.get("sources_count", 0),
                "raw_articles_count": gi_raw.get("raw_articles_count", 0),
                "events": [
                    {k: v for k, v in ev.items() if k != "supporting_articles"}
                    for ev in (gi_raw.get("events") or [])[:25]
                ],
                "radar_alerts": (gi_raw.get("radar_alerts") or [])[:15],
                "transmission_chains": (gi_raw.get("transmission_chains") or [])[:25],
                "discovery_cases": (gi_raw.get("discovery_cases") or [])[:20],
                "source_health": gi_raw.get("source_health") or [],
                "learning_review": gi_raw.get("learning_review") or {},
            }

        payload = {
            "briefing_date": b.briefing_date,
            "data_as_of": data_as_of,
            "generated_at": generated_at,
            "market_session_state": session_state,
            "macro_regime": {
                "regime_label": b.macro_regime.regime_label.value,
                "regime_gate_status": b.macro_regime.regime_gate_status.value,
                "session_type": b.macro_regime.session_type,
                "market_session_state": session_state,
                "latest_nse_trade_date": b.macro_regime.latest_nse_trade_date,
                "data_as_of": data_as_of,
                "report_timestamp": b.macro_regime.report_timestamp,
                "generated_at": generated_at,
                "confidence": b.macro_regime.confidence,
                "india_vix_display": b.macro_regime.india_vix_display,
                "vix_discrepancy": b.macro_regime.vix_discrepancy,
                "all_stock_advances": b.macro_regime.all_stock_advances,
                "all_stock_declines": b.macro_regime.all_stock_declines,
                "sector_advances": b.macro_regime.sector_advances,
                "sector_declines": b.macro_regime.sector_declines,
                "sector_decline_pct": b.macro_regime.sector_decline_pct,
                "nifty_vs_200dma_pct": b.macro_regime.nifty_vs_200dma_pct,
                "supporting_facts": b.macro_regime.supporting_facts,
                "contradictory_evidence": b.macro_regime.contradictory_evidence,
                "macro_shocks": b.macro_regime.macro_shocks,
                "gate_reason": b.macro_regime.gate_reason,
                "gate_lift_conditions": b.macro_regime.gate_lift_conditions,
                "institutional_posture_summary": b.macro_regime.institutional_posture_summary,
                "data_limitations": b.macro_regime.data_limitations,
                "benchmarks": [asdict(bm) for bm in b.macro_regime.benchmarks],
                "sector_performance": [asdict(sp) for sp in b.macro_regime.sector_performance],
                "transmissions": [asdict(t) for t in b.macro_regime.transmissions],
            },
            "flows": flows_clean,
            "coverage": asdict(b.coverage),
            "footprints": [
                {**asdict(fp), "classification": fp.classification.value}
                for fp in b.footprints
            ],
            "stage_buckets": stage_buckets,
            "index_memberships": index_memberships_by_symbol,
            "reassessed_hypotheses": [asdict(r) for r in b.reassessed_hypotheses],
            "follow_through": [asdict(f) for f in b.follow_through],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return path

    def save_reports(
        self,
        decisions: List[CandidateDecision],
        prefix: str = "daily_briefing",
        briefing: Optional[DailyBriefing] = None,
    ) -> Dict[str, Path]:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        summary_df = self.build_summary_dataframe(decisions)
        checklist_df = self.build_checklist_dataframe(decisions)

        csv_latest = self.data_dir / "common_sense_decisions.csv"
        summary_df.to_csv(csv_latest, index=False)

        checklist_csv = self.data_dir / "investigation_checklist.csv"
        checklist_df.to_csv(checklist_csv, index=False)

        if briefing is not None:
            md_content = self.generate_daily_briefing_markdown(briefing)
            briefing_json = self.save_briefing_json(briefing)
        else:
            buy_count = sum(1 for d in decisions if d.decision == "BUY")
            watch_count = sum(1 for d in decisions if d.decision == "WATCH")
            headline_status = f"{buy_count} BUY candidate(s) | {watch_count} Under Investigation (WATCH)"
            lines = [
                "# Prudhvi Reddy – Common Sense Strategy (Investigation Report)",
                "",
                "- **Philosophy:** News -> Investigation -> Evidence -> Judgement (No numeric scoring)",
                f"- **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"- **Summary Status:** **{headline_status}**",
                "",
                "| Rank | Stock | Source Type | Reaction Status | Market Confirmation | Decision |",
                "|---|---|---|---|---|---|",
            ]
            for d in decisions:
                lines.append(
                    f"| {d.rank} | {d.symbol} | {d.catalyst.source_type} | "
                    f"{d.catalyst.reaction_status.value} | {d.confirmation.confirmation_strength} | **{d.decision}** |"
                )
            lines.extend(["", "## Stock Investigation Answer Sheets", ""])
            for d in decisions:
                lines.append(self.format_detailed_stock(d))
                lines.append("\n---\n")
            md_content = "\n".join(lines)
            briefing_json = None

        md_path = self.reports_dir / f"{prefix}_{ts}.md"
        md_path.write_text(md_content, encoding="utf-8")
        saved: Dict[str, Path] = {"csv": csv_latest, "checklist_csv": checklist_csv, "markdown": md_path}
        if briefing_json is not None:
            saved["briefing_json"] = briefing_json
            try:
                from reports.ibi_briefing import build_ibi_briefing_from_dict
                from reports.ibi_html import write_ibi_briefing_html
                from reports.ibi_pdf import write_ibi_briefing_pdf

                b_json = json.loads(briefing_json.read_text(encoding="utf-8"))
                ibi_md = build_ibi_briefing_from_dict(b_json, summary_df)
                ibi_path = self.reports_dir / f"ibi_briefing_{ts}.md"
                ibi_path.write_text(ibi_md, encoding="utf-8")
                latest_ibi = self.data_dir / "latest_ibi_briefing.md"
                latest_ibi.write_text(ibi_md, encoding="utf-8")
                saved["ibi_briefing"] = ibi_path

                ibi_html_path = self.reports_dir / f"ibi_briefing_{ts}.html"
                write_ibi_briefing_html(b_json, summary_df, ibi_html_path)
                write_ibi_briefing_html(b_json, summary_df, self.data_dir / "latest_ibi_briefing.html")
                saved["ibi_briefing_html"] = ibi_html_path

                ibi_pdf_path = self.reports_dir / f"ibi_briefing_{ts}.pdf"
                write_ibi_briefing_pdf(ibi_md, ibi_pdf_path)
                write_ibi_briefing_pdf(ibi_md, self.data_dir / "latest_ibi_briefing.pdf")
                saved["ibi_briefing_pdf"] = ibi_pdf_path
            except Exception:
                pass
        return saved

    @staticmethod
    def append_trade_journal(decisions: List[CandidateDecision], journal_path: Path = JOURNAL_PATH) -> int:
        """Stage 4 After-Session Review: record catalyst, investigation evidence, and post-session notes."""
        fieldnames = [
            "date",
            "symbol",
            "decision",
            "opening_stance",
            "catalyst_quality",
            "regime_alignment",
            "signal_classification",
            "investigation_status",
            "catalyst",
            "broadcast_time",
            "reaction_status",
            "confirmation_strength",
            "entry_trigger",
            "stop_loss",
            "target_price",
            "outcome",
            "price_behaviour_notes",
            "mistakes_or_lessons",
        ]
        file_exists = journal_path.exists() and journal_path.stat().st_size > 0
        today = datetime.now().strftime("%Y-%m-%d")
        with journal_path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()
            for d in decisions:
                writer.writerow(
                    {
                        "date": today,
                        "symbol": d.symbol,
                        "decision": d.decision,
                        "opening_stance": d.opening_stance,
                        "catalyst_quality": d.catalyst_quality,
                        "regime_alignment": d.regime_alignment,
                        "signal_classification": d.signal_classification,
                        "investigation_status": d.investigation.investigation_status,
                        "catalyst": d.catalyst.headline,
                        "broadcast_time": d.catalyst.broadcast_time,
                        "reaction_status": d.catalyst.reaction_status.value,
                        "confirmation_strength": d.confirmation.confirmation_strength,
                        "entry_trigger": d.plan.entry_trigger,
                        "stop_loss": d.plan.stop_loss,
                        "target_price": d.plan.target_price,
                        "outcome": "",
                        "price_behaviour_notes": d.confirmation.vwap_info.intraday_behaviour,
                        "mistakes_or_lessons": "",
                    }
                )
        return len(decisions)
