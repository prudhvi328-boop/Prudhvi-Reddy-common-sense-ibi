"""6-Step Integrated IBI Briefing Generator (Additive, Non-Breaking).

Implements:
  Comprehensive Indian Equity News, Institutional Flows & Early Accumulation Intelligence Briefing
  STEP 1 — MACRO & MARKET REGIME
  STEP 2 — SECTOR INTELLIGENCE
  STEP 3 — IBI DETECTION ENGINE
  STEP 4 — NEWS & CATALYST INVESTIGATION
  STEP 5 — COMMON SENSE VALIDATION
  STEP 6 — PRIORITY WATCHLIST
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd

from stage1_discovery.greyoak_movers import greyoak_stock_url


def _sym_link(symbol: Any) -> str:
    s = str(symbol or "").strip().upper()
    if not s:
        return "N/A"
    return f"[{s}]({greyoak_stock_url(s)})"


def _fmt_pct(val: Optional[float]) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val):+.2f}%"


def _fmt_num(val: Optional[float], suffix: str = "") -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val):,.2f}{suffix}"


def build_ibi_briefing_from_dict(
    briefing_data: Dict[str, Any],
    decisions_df: Optional[pd.DataFrame] = None,
) -> str:
    """Render the 6-Step IBI Briefing from persisted latest_briefing.json + decisions CSV."""
    b_date = str(briefing_data.get("briefing_date") or "N/A")
    mr = briefing_data.get("macro_regime") or {}
    fl = briefing_data.get("flows") or {}
    cov = briefing_data.get("coverage") or {}
    footprints: List[Dict[str, Any]] = briefing_data.get("footprints") or []
    reassessed: List[Dict[str, Any]] = briefing_data.get("reassessed_hypotheses") or []
    follow_through: List[Dict[str, Any]] = briefing_data.get("follow_through") or []

    df = decisions_df if decisions_df is not None else pd.DataFrame()
    regime_lbl = mr.get("regime_label", "UNKNOWN")
    gate_lbl = mr.get("regime_gate_status", "UNKNOWN")
    session_type = mr.get("session_type", "N/A")
    latest_nse_dt = mr.get("latest_nse_trade_date", b_date)
    ts = mr.get("report_timestamp", "")

    lines: List[str] = [
        f"# Comprehensive Indian Equity News, Institutional Flows & Early Accumulation Intelligence Briefing — {b_date}",
        f"**Integrated Workflow:** Macro Regime -> Sector Transmission -> IBI Detection Engine -> News & Catalyst Investigation -> Common Sense Validation -> Priority Watchlist  ",
        f"**Market Regime:** `{regime_lbl}` (Confidence: {mr.get('confidence', 'N/A')}) | **Long-Setup Gate:** `{gate_lbl}` | **Session:** `{session_type}` | **Latest NSE Date:** `{latest_nse_dt}` | **Generated:** {ts}",
        "",
        "---",
        "",
        "## STEP 1 — MACRO & MARKET REGIME",
        "",
        "Global markets, India indices, breadth, FII/DII cash flows, participant derivatives, and macroeconomic developments.",
        "",
        "| Benchmark | Close | 1D % | 5D % | Source |",
        "|---|---:|---:|---:|---|",
    ]
    for bm in mr.get("benchmarks") or []:
        lines.append(
            f"| {bm.get('name', 'N/A')} | {_fmt_num(bm.get('close'))} | {_fmt_pct(bm.get('change_1d_pct'))} | {_fmt_pct(bm.get('ret_5d_pct'))} | {bm.get('source', 'NSE / Yahoo')} |"
        )
    lines.append(f"| India VIX | {mr.get('india_vix_display', 'Unavailable')} | — | — | Market / NSE |")

    if mr.get("all_stock_advances") is not None and mr.get("all_stock_declines") is not None:
        adv = int(mr["all_stock_advances"])
        dec = int(mr["all_stock_declines"])
        adv_p = round(adv / max(adv + dec, 1) * 100.0, 1)
        lines.append(f"| All-Stock Breadth | {adv:,} Adv / {dec:,} Dec ({adv_p}% advancing) | — | — | Broad Market |")
    if (mr.get("sector_advances", 0) or 0) + (mr.get("sector_declines", 0) or 0) > 0:
        lines.append(
            f"| Sector-Index Breadth | {mr.get('sector_advances', 0)} Adv / {mr.get('sector_declines', 0)} Dec ({float(mr.get('sector_decline_pct', 0.0)):.1f}% declining) | — | — | Sector Indices |"
        )

    if mr.get("global_indicators"):
        lines.extend(["", "**Global Markets & Macro Indicators:**", ""])
        for g in mr["global_indicators"]:
            lines.append(f"- **{g.get('name')}:** {_fmt_num(g.get('close'))} ({_fmt_pct(g.get('change_1d_pct'))})")

    lines.extend(
        [
            "",
            f"**FII / DII Daily Cash Activity** (Date: `{fl.get('cash_trade_date', 'Unavailable')}`, Status: `{fl.get('cash_data_status', 'Unavailable')}`):",
            "",
            "| Participant | Gross Buy (Rs Cr) | Gross Sell (Rs Cr) | Net (Rs Cr) |",
            "|---|---:|---:|---:|",
            f"| FII / FPI | {_fmt_num(fl.get('fii_gross_buy_cr'))} | {_fmt_num(fl.get('fii_gross_sell_cr'))} | {_fmt_num(fl.get('fii_net_cr'))} |",
            f"| DII | {_fmt_num(fl.get('dii_gross_buy_cr'))} | {_fmt_num(fl.get('dii_gross_sell_cr'))} | {_fmt_num(fl.get('dii_net_cr'))} |",
            f"| **Combined** | — | — | **{_fmt_num(fl.get('combined_net_cr'))}** |",
            "",
            f"**Institutional Posture:** {mr.get('institutional_posture_summary', 'Unavailable')}",
        ]
    )

    deriv = fl.get("derivatives_oi") or {}
    if deriv:
        lines.extend(
            [
                "",
                f"**Participant-Wise Derivatives OI** (Date: `{deriv.get('trade_date', 'N/A')}`, Source: {deriv.get('source_provider', 'NSE')}):",
                "",
                "| Segment | Participant | Long | Short | Net |",
                "|---|---|---:|---:|---:|",
            ]
        )
        for seg_key, seg_label in (("index_futures", "Index Futures"), ("stock_futures", "Stock Futures")):
            for part, vals in (deriv.get(seg_key) or {}).items():
                lines.append(
                    f"| {seg_label} | {part} | {int(vals.get('long', 0)):,} | {int(vals.get('short', 0)):,} | {int(vals.get('net', 0)):+,} |"
                )
        lines.append(f"- *Derivatives Caveat:* {deriv.get('caveat', 'Participant positioning is not direct directional proof.')}")

    lines.extend(["", f"**Regime Gate Decision (`{gate_lbl}`):** {mr.get('gate_reason', '')}"])
    for cond in mr.get("gate_lift_conditions") or []:
        lines.append(f"- *Gate Lift Criterion:* {cond}")

    # -------------------------------------------------------------------------
    # STEP 2 — SECTOR INTELLIGENCE
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 2 — SECTOR INTELLIGENCE",
            "",
            "Identify sectors receiving relative participation/strength versus sectors showing weakness.",
            f"- **Sector Institutional Flows:** {fl.get('sector_flows_note', 'Unavailable in public live feeds; index performance reported separately.')}",
            "",
        ]
    )
    sec_perf = sorted(
        mr.get("sector_performance") or [],
        key=lambda x: x.get("ret_5d_pct") if x.get("ret_5d_pct") is not None else -999,
        reverse=True,
    )
    if sec_perf:
        lines.extend(["| Sector Index | 1D % | 5D % | Relative Transmission Posture |", "|---|---:|---:|---|"])
        for sp in sec_perf:
            r1 = sp.get("change_1d_pct")
            r5 = sp.get("ret_5d_pct")
            posture = "Strengthening / Resilient" if (r5 is not None and r5 > 0) else ("Weakness" if (r5 is not None and r5 < -0.5) else "Mixed / Flat")
            lines.append(f"| {sp.get('name')} | {_fmt_pct(r1)} | {_fmt_pct(r5)} | {posture} |")
    if mr.get("transmissions"):
        lines.extend(["", "**Macro -> Sector -> Stock Transmission Links:**", ""])
        for tr in mr["transmissions"]:
            lines.append(f"- **{tr.get('macro_development')}** -> {tr.get('sector_transmission')} (Monitor: {tr.get('stocks_or_groups')})")

    # -------------------------------------------------------------------------
    # STEP 3 — IBI DETECTION ENGINE
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 3 — IBI DETECTION ENGINE (Integrated Core Module)",
            "",
            f"- **Universe Coverage:** {cov.get('universe_name', 'Watchlist')} — `{cov.get('total_scanned', 0)}` scanned of `{cov.get('total_targeted', 0)}` targeted (`{cov.get('excluded_count', 0)}` excluded) | **Full NSE Scan?** `{cov.get('is_full_universe_scan', False)}`",
            f"- **Price Date:** `{cov.get('latest_price_date', 'N/A')}` | **Delivery Date:** `{cov.get('latest_delivery_date', 'Unavailable')}` | **Delivery Lag:** `{cov.get('delivery_stale_sessions', 0)}` session(s)",
            "",
        ]
    )
    for note in cov.get("missing_data_notes") or []:
        lines.append(f"- *Data Integrity Notice:* {note}")

    notable_fps = [
        fp
        for fp in footprints
        if fp.get("classification") != "INSUFFICIENT EVIDENCE" or (fp.get("vol_ratio_1d") or 0) >= 1.5
    ]
    if notable_fps:
        lines.extend(
            [
                "",
                "| Stock | Cap | 1D % | 3D % | 5D % | Vol vs 20D | Delivery % | RS vs Nifty (5D) | RS vs Sector (5D) | Absorption? | IBI Classification |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
            ]
        )
        for fp in sorted(notable_fps, key=lambda x: x.get("vol_ratio_1d") or 0.0, reverse=True)[:30]:
            deliv = f"{fp['delivery_pct']:.1f}%" if fp.get("delivery_pct") is not None else "Unavailable"
            vr = f"{fp['vol_ratio_1d']:.2f}x ({fp.get('participation_tier', '')})" if fp.get("vol_ratio_1d") is not None else "N/A"
            abs_flag = "Yes" if fp.get("absorption_hypothesis") else "No"
            lines.append(
                f"| {_sym_link(fp.get('symbol'))} | {fp.get('cap_tier')} | {_fmt_pct(fp.get('ret_1d_pct'))} | {_fmt_pct(fp.get('ret_3d_pct'))} | {_fmt_pct(fp.get('ret_5d_pct'))} | {vr} | {deliv} | {_fmt_pct(fp.get('rs_nifty_5d'))} | {_fmt_pct(fp.get('rs_sector_5d'))} | {abs_flag} | **{fp.get('classification')}** |"
            )

    deals = fl.get("deal_analysis") or []
    if deals:
        lines.extend(["", "**Disclosed Bulk & Block Deals:**", ""])
        for da in deals[:15]:
            lines.append(
                f"- **{da.get('symbol')}** ({da.get('deal_type')}, {da.get('exchange')}): {da.get('disclosed_activity')} -> `{da.get('classification')}` ({da.get('interpretation')})"
            )

    # -------------------------------------------------------------------------
    # STEP 4 — NEWS & CATALYST INVESTIGATION
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 4 — NEWS & CATALYST INVESTIGATION (Which Appeared First?)",
            "",
            "Connects unusual participation with official filings, announcements, and developing leads (unconfirmed reports kept strictly tagged as unverified).",
            "",
        ]
    )
    if not df.empty:
        lines.extend(
            [
                "| Stock | Source Type | Verification | Catalyst / Disclosure | Pre-News 5D Ret | Pre-News 5D Vol | Reaction Status |",
                "|---|---|---|---|---:|---:|---|",
            ]
        )
        for _, row in df.iterrows():
            cat_desc = str(row.get("Catalyst_Description", row.get("Catalyst", ""))).replace("|", "/")[:140]
            lines.append(
                f"| {row.get('Stock')} | {row.get('Source_Type', '')} | {row.get('Verification', '')} | {cat_desc} | {_fmt_pct(row.get('Pre_5D_Ret'))} | {_fmt_num(row.get('Pre_5D_Vol'), 'x')} | {row.get('Reaction status', '')} |"
            )

    if footprints:
        lines.extend(
            [
                "",
                "**Earliest-Signal Chronology (Participation vs News Precedence):**",
                "",
                "| Stock | Earliest Vol | Earliest Delivery | Earliest RS | First Deal | First News | Participation Preceded News? | Move Since 1st Signal |",
                "|---|---|---|---|---|---|---|---:|",
            ]
        )
        for fp in notable_fps[:25]:
            prec = "Yes" if fp.get("participation_preceded_news") is True else ("No" if fp.get("participation_preceded_news") is False else "No catalyst yet")
            lines.append(
                f"| {fp.get('symbol')} | {fp.get('first_volume_signal_date') or '—'} | {fp.get('first_delivery_signal_date') or '—'} | {fp.get('first_rs_signal_date') or '—'} | {fp.get('first_deal_date') or '—'} | {fp.get('first_news_date') or '—'} | {prec} | {_fmt_pct(fp.get('move_since_first_signal_pct'))} |"
            )

    # -------------------------------------------------------------------------
    # STEP 5 — COMMON SENSE VALIDATION
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 5 — COMMON SENSE VALIDATION (Supporting vs Contradictory Evidence)",
            "",
        ]
    )
    for fp in notable_fps[:15]:
        sup = "; ".join(fp.get("supporting_evidence") or ["None logged"])
        con = "; ".join(fp.get("contradicting_evidence") or ["None logged"])
        lines.append(
            f"- **{fp.get('symbol')}** (`{fp.get('classification')}`, Quality: `{fp.get('evidence_quality')}`, 200 DMA Dist: `{_fmt_pct(fp.get('dist_200dma_pct'))}`): "
            f"**Supporting:** {sup} | **Contradicting / Risks:** {con} | **Invalidation:** {fp.get('invalidation_condition', 'N/A')}"
        )

    if reassessed:
        lines.extend(["", "**Prior-Session Hypothesis Reassessment:**", ""])
        for rh in reassessed:
            lines.append(
                f"- **{rh.get('symbol')}** ({rh.get('signal_date')}): `{rh.get('status')}` — {rh.get('reassessment_note')}"
            )

    if follow_through:
        lines.extend(["", "**Follow-Through Validation (1/3/5/10 Sessions):**", ""])
        for ft in follow_through:
            lines.append(
                f"- **{ft.get('symbol')}** (Signal {ft.get('first_signal_date')}, {ft.get('sessions_elapsed')}d): "
                f"1D {_fmt_pct(ft.get('ret_1d_pct'))} | 5D {_fmt_pct(ft.get('ret_5d_pct'))} | MFE {_fmt_pct(ft.get('mfe_pct'))} | MAE {_fmt_pct(ft.get('mae_pct'))} -> `{ft.get('outcome_status')}`"
            )

    # -------------------------------------------------------------------------
    # STEP 6 — PRIORITY WATCHLIST
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 6 — PRIORITY WATCHLIST (Separated by Behavioural State)",
            "",
        ]
    )

    buckets: List[tuple[str, List[str]]] = [
        ("Early Accumulation", ["EARLY ACCUMULATION"]),
        ("Pre-Catalyst Watch & Possible Absorption", ["PRE-CATALYST WATCH", "POSSIBLE ABSORPTION"]),
        ("Confirmed Momentum", ["CONFIRMED MOMENTUM"]),
        ("Late Discovery (Extended — Do Not Chase)", ["LATE DISCOVERY"]),
        ("Post-Reaction / Fading", ["POST-REACTION / FADING"]),
        ("Distribution Warnings", ["DISTRIBUTION WARNING"]),
    ]

    if not df.empty and "Signal_Classification" in df.columns:
        for label, cls_vals in buckets:
            sub = df[df["Signal_Classification"].isin(cls_vals)]
            lines.append(f"### {label} ({len(sub)})")
            if sub.empty:
                lines.append("- None flagged in current scan.")
            else:
                lines.extend(
                    [
                        "| Stock | Cap | Catalyst Quality | Regime Alignment | Opening Stance | Decision | Entry | SL | Target | R:R | Reason |",
                        "|---|---|---|---|---|---|---:|---:|---:|---:|---|",
                    ]
                )
                for _, r in sub.iterrows():
                    lines.append(
                        f"| {_sym_link(r.get('Stock'))} | {r.get('Cap_Tier')} | {r.get('Catalyst_Quality')} | {r.get('Regime_Alignment')} | **{r.get('Opening_Stance')}** | {r.get('Decision')} | {_fmt_num(r.get('Entry_Trigger'))} | {_fmt_num(r.get('Stop_Loss'))} | {_fmt_num(r.get('Target'))} | {_fmt_num(r.get('RR'))} | {str(r.get('Reason', ''))[:110]} |"
                    )
            lines.append("")
    else:
        for label, cls_vals in buckets:
            matched = [fp.get("symbol") for fp in footprints if fp.get("classification") in cls_vals]
            lines.append(f"- **{label}:** {', '.join(matched) if matched else 'None'}")

    lines.extend(
        [
            "",
            "> **Research & Paper-First Governance:** Every signal distinguishes verified disclosures, calculated participation, and behavioural hypotheses. No automatic orders are placed.",
        ]
    )
    return "\n".join(lines)
