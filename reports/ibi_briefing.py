"""6-Step Integrated IBI Briefing Generator (Optimised Analytical Format).

Implements:
  Comprehensive Indian Equity News, Institutional Flows & Early Accumulation Intelligence Briefing
  - STEP 1 — MACRO & MARKET REGIME (with plain-English backdrop, macro headwinds & key posture)
  - STEP 2 — SECTOR INTELLIGENCE (sector transmission + detected multi-stock theme clusters)
  - STEP 3 — IBI DETECTION ENGINE (universe coverage, footprints, S1 high-delivery vs low-delivery churn warning, bulk/block deals)
  - STEP 4 — NEWS & CATALYST INVESTIGATION (Priority Top 10 Research Candidates + Deeper Observations + Chronology)
  - STEP 5 — COMMON SENSE VALIDATION (Supporting/Contradicting evidence, Distribution & Downside Alerts, Radar, Follow-Through)
  - STEP 6 — PRIORITY WATCHLIST (A–F Classification, What I Want to See Next, What I Would NOT Do, TVE Position Sizing, Top 5 Spotlight & Governance)
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional

import pandas as pd

from config.settings import CACHE_DIR
from stage1_discovery.nse_unusual_scanner import (
    NSEUnusualItem,
    gocharting_url,
    nse_quote_url,
    scan_nse_s1_unusual_volume,
    screener_url,
)
from stage3_decision.tve_framework import (
    TVEAssessment,
    assess_tve_for_stock,
    get_current_session_window_guidance,
)


def _sym_link(symbol: Any) -> str:
    s = str(symbol or "").strip().upper()
    if not s:
        return "N/A"
    # Never use '|' inside Markdown table cells; use middle dot '·' so columns never shift.
    return f"[{s}]({screener_url(s)}) ([GoChart]({gocharting_url(s)}) · [NSE]({nse_quote_url(s)}))"


def _fmt_pct(val: Optional[float]) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val):+.2f}%"


def _fmt_num(val: Optional[float], suffix: str = "") -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val):,.2f}{suffix}"


def _clean_cell(val: Any, limit: int = 160) -> str:
    txt = str(val or "").replace("|", "/").replace("\n", " ").strip()
    return txt[:limit]


def _compute_tve_list(
    df: pd.DataFrame,
    footprints: List[Dict[str, Any]],
    capital_inr: float,
    risk_pct: float,
) -> List[TVEAssessment]:
    tve_list: List[TVEAssessment] = []
    if df.empty or "Stock" not in df.columns:
        return tve_list
    fp_lookup = {str(fp.get("symbol", "")).upper(): fp for fp in footprints if fp.get("symbol")}
    for _, drow in df.head(15).iterrows():
        sym = str(drow["Stock"]).upper()
        clean = sym.replace("^", "IDX_").replace("=", "_")
        cache_path = CACHE_DIR / f"daily_{clean}.csv"
        if not cache_path.exists():
            continue
        try:
            d_df = pd.read_csv(cache_path, index_col=0, parse_dates=True)
        except Exception:
            continue
        if not d_df.empty:
            tve = assess_tve_for_stock(
                symbol=sym,
                daily_df=d_df,
                footprint=fp_lookup.get(sym),
                decision_row=drow.to_dict(),
                capital_inr=capital_inr,
                risk_pct=risk_pct,
            )
            if tve is not None:
                tve_list.append(tve)
    return tve_list


def _map_af_label(tve_cls: str, sig_cls: str) -> str:
    up_tve = (tve_cls or "").upper()
    up_sig = (sig_cls or "").upper()
    if "DISTRIBUTION" in up_tve or "DISTRIBUTION" in up_sig or "FADING" in up_sig:
        return "F — Distribution Alert"
    if "VALUE ENTRY" in up_tve:
        return "C — Value Entry Ready"
    if "BREAKOUT" in up_tve:
        return "D — Breakout Ready"
    if "EARLY ACCUMULATION" in up_tve or up_sig in ("EARLY ACCUMULATION", "POSSIBLE ABSORPTION", "PRE-CATALYST WATCH"):
        return "A — Early Accumulation"
    if "TREND CONTINUATION" in up_tve or up_sig == "CONFIRMED MOMENTUM":
        return "B — Trend Continuation"
    return "E — Wait / Avoid"


def _what_to_see_next(af_label: str, fp: Dict[str, Any], row: Dict[str, Any]) -> str:
    if af_label.startswith("F"):
        return "Avoid longs; watch whether selling pressure subsides and support holds."
    if af_label.startswith("E"):
        if str(fp.get("classification", "")).upper() == "LATE DISCOVERY":
            return "Extended move; wait for healthy pullback or tight consolidation near 20 DMA."
        return "Weak alignment/liquidity; wait for volume+delivery improvement before entry."
    if af_label.startswith("D"):
        return "Confirm breakout holds above resistance on sustained volume/VWAP in next session."
    if af_label.startswith("C"):
        return "Check opening gap is contained and buyers defend value zone / VWAP."
    if af_label.startswith("B"):
        return "Order/catalyst continuation without excessive gap-up or fading close."
    if fp.get("delivery_pct") is not None and float(fp["delivery_pct"]) < 30.0:
        return "High volume with low delivery; watch next session delivery % and price stability."
    return "Monitor whether delivery accumulation persists and an official catalyst emerges."


def build_ibi_briefing_from_dict(
    briefing_data: Dict[str, Any],
    decisions_df: Optional[pd.DataFrame] = None,
    tve_assessments: Optional[List[TVEAssessment]] = None,
    nse_s1_items: Optional[List[NSEUnusualItem]] = None,
    capital_inr: float = 100_000.0,
    risk_pct: float = 1.0,
) -> str:
    """Render the optimised 6-Step IBI Briefing from persisted briefing JSON + decisions + cached S1/TVE."""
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

    # Load cached NSE S1 Unusual Volume & Delivery items if not explicitly injected (zero network calls)
    if nse_s1_items is None:
        s1_res = scan_nse_s1_unusual_volume(enable_live=False)
        s1_items: List[NSEUnusualItem] = list(s1_res.get("items") or [])
    else:
        s1_items = list(nse_s1_items)

    tve_list = list(tve_assessments) if tve_assessments is not None else _compute_tve_list(df, footprints, capital_inr, risk_pct)
    tve_by_sym: Dict[str, TVEAssessment] = {t.symbol.upper(): t for t in tve_list}
    fp_by_sym: Dict[str, Dict[str, Any]] = {str(fp.get("symbol", "")).upper(): fp for fp in footprints if fp.get("symbol")}

    # Extract narrative macro cues (Nifty, USD/INR, Brent, FII/DII)
    benchmarks = mr.get("benchmarks") or []
    nifty_bm = next((b for b in benchmarks if b.get("name") == "NIFTY 50"), {})
    globals_list = mr.get("global_indicators") or []
    usdinr = next((g for g in globals_list if "USD" in str(g.get("name", "")).upper()), {})
    crude = next((g for g in globals_list if "CRUDE" in str(g.get("name", "")).upper()), {})

    lines: List[str] = [
        f"# Comprehensive Indian Equity News, Institutional Flows & Early Accumulation Intelligence Briefing — {b_date}",
        f"**Workflow:** Macro Regime -> Sector Transmission -> IBI Detection Engine -> News & Catalyst Investigation -> Common Sense Validation -> Priority Watchlist  ",
        f"**Market Regime:** `{regime_lbl}` (Confidence: {mr.get('confidence', 'N/A')}) | **Long-Setup Gate:** `{gate_lbl}` | **Session:** `{session_type}` | **Latest NSE Date:** `{latest_nse_dt}` | **Generated:** {ts}",
        "",
        "---",
        "",
        "## STEP 1 — MACRO & MARKET REGIME",
        "",
    ]

    # Plain-English Market & Institutional Backdrop narrative
    n_close = _fmt_num(nifty_bm.get("close"))
    n_1d = _fmt_pct(nifty_bm.get("change_1d_pct"))
    n_5d = _fmt_pct(nifty_bm.get("ret_5d_pct"))
    fii_n = fl.get("fii_net_cr")
    dii_n = fl.get("dii_net_cr")
    headwind_bits: List[str] = []
    if usdinr.get("close") is not None:
        headwind_bits.append(f"USD/INR at {float(usdinr['close']):.2f} ({_fmt_pct(usdinr.get('change_1d_pct'))})")
    if crude.get("close") is not None:
        headwind_bits.append(f"Brent Crude at ${float(crude['close']):.2f} ({_fmt_pct(crude.get('change_1d_pct'))})")

    lines.append(
        f"**Market & Institutional Backdrop:** NIFTY 50 stands at **{n_close}** ({n_1d} 1D, {n_5d} 5D) under a `{regime_lbl}` regime "
        f"(`{gate_lbl}` long-setup gate). "
        + (
            f"FIIs recorded **{_fmt_num(fii_n, ' Cr')}** and DIIs **{_fmt_num(dii_n, ' Cr')}** on `{fl.get('cash_trade_date', 'latest')}` ({fl.get('cash_data_status', 'Provisional')}). "
            if fii_n is not None or dii_n is not None
            else ""
        )
        + (f"Macro headwinds to watch: {'; '.join(headwind_bits)}." if headwind_bits else "")
    )
    lines.extend(
        [
            "",
            "| Benchmark | Close | 1D % | 5D % | Source |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for bm in benchmarks:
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

    if globals_list:
        lines.extend(["", "**Global Markets & Macro Indicators:**", ""])
        for g in globals_list:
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

    lines.extend(["", f"**My Interpretation & Regime Gate (`{gate_lbl}`):** {mr.get('gate_reason', '')}"])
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
            "Identify sectors showing leadership and relative strength versus sectors facing persistent supply.",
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

    # Automatic Theme Cluster Detection across notable footprints
    sector_clusters: Dict[str, List[str]] = defaultdict(list)
    for fp in footprints:
        if fp.get("classification") not in ("INSUFFICIENT EVIDENCE", "DISTRIBUTION WARNING", "POST-REACTION / FADING"):
            sec = str(fp.get("sector_name") or "NIFTY 50")
            if sec != "NIFTY 50":
                sector_clusters[sec].append(str(fp.get("symbol")))
    multi_clusters = {k: v for k, v in sector_clusters.items() if len(v) >= 2}
    if multi_clusters:
        lines.extend(["", "**Active Sector / Theme Clusters (2+ Participating Stocks):**"])
        for sec_name, syms in sorted(multi_clusters.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"- **{sec_name}** ({len(syms)} stocks): {', '.join(_sym_link(s) for s in syms[:6])} — investigate whether demand is sector-wide or stock-specific.")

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

    # S1 Unusual Volume: Separate High-Delivery Participation vs Low-Delivery Intraday Churn!
    eligible_s1 = [x for x in s1_items if x.is_quality_eligible]
    if eligible_s1:
        high_deliv_s1 = [x for x in eligible_s1 if x.delivery_pct is not None and x.delivery_pct >= 45.0]
        low_deliv_churn = [x for x in eligible_s1 if x.delivery_pct is not None and x.delivery_pct < 25.0]

        if high_deliv_s1:
            lines.extend(
                [
                    "",
                    "### NSE S1 High-Delivery Unusual Participation (Delivery >= 45%)",
                    "",
                    "| Stock | 1D % | RVOL | Delivery % | Turnover (Cr) | CLV | Investigation Note |",
                    "|---|---:|---:|---:|---:|---:|---|",
                ]
            )
            for it in high_deliv_s1[:10]:
                clv_s = f"{it.clv:+.2f}" if it.clv is not None else "N/A"
                rv_s = f"{it.rvol:.2f}x" if it.rvol is not None else "N/A"
                lines.append(
                    f"| {_sym_link(it.symbol)} | {_fmt_pct(it.change_1d_pct)} | {rv_s} | {it.delivery_pct:.1f}% | Rs {it.turnover_cr:,.1f} | {clv_s} | High delivery + volume surge — check filings & follow-through |"
                )

        if low_deliv_churn:
            lines.extend(
                [
                    "",
                    "### Unusual Activity — Not Yet Accumulation (Low-Delivery Intraday Churn Warning)",
                    "*Extraordinary turnover with very low delivery (< 25%) typically reflects intraday churn rather than confirmed institutional accumulation.*",
                    "",
                    "| Stock | 1D % | RVOL | Delivery % | Turnover (Cr) | Common Sense Warning |",
                    "|---|---:|---:|---:|---:|---|",
                ]
            )
            for it in low_deliv_churn[:10]:
                rv_s = f"{it.rvol:.2f}x" if it.rvol is not None else "N/A"
                lines.append(
                    f"| {_sym_link(it.symbol)} | {_fmt_pct(it.change_1d_pct)} | {rv_s} | {it.delivery_pct:.1f}% | Rs {it.turnover_cr:,.1f} | Heavy intraday churn; verify exchange filings & next-session delivery before assuming accumulation |"
                )

    deals = fl.get("deal_analysis") or []
    if deals:
        lines.extend(["", "**Disclosed Bulk & Block Deals:**", ""])
        for da in deals[:15]:
            lines.append(
                f"- **{_sym_link(da.get('symbol'))}** ({da.get('deal_type')}, {da.get('exchange')}): {da.get('disclosed_activity')} -> `{da.get('classification')}` ({da.get('interpretation')})"
            )

    # -------------------------------------------------------------------------
    # STEP 4 — NEWS & CATALYST INVESTIGATION (Priority Ranked + Chronology)
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 4 — NEWS & CATALYST INVESTIGATION (Ranked by Evidence, Not % Gain)",
            "",
        ]
    )
    if not df.empty:
        # Top 10 Priority Research Candidates Table (Catalyst + Common Sense Assessment)
        non_avoid = df[df["Decision"] != "AVOID"] if "Decision" in df.columns else df
        top_cands = (non_avoid if not non_avoid.empty else df).head(10)
        lines.extend(
            [
                "### Strongest Research Candidates",
                "",
                "| Priority | Stock | What We Found (Catalyst & Footprint) | Common Sense Assessment (Next Evidence to Verify) |",
                "|---:|---|---|---|",
            ]
        )
        for idx, (_, row) in enumerate(top_cands.iterrows(), 1):
            sym = str(row.get("Stock", "")).upper()
            fp = fp_by_sym.get(sym, {})
            cat_desc = _clean_cell(row.get("Catalyst_Description", row.get("Catalyst", "")), 140)
            vr = fp.get("vol_ratio_1d")
            dl = fp.get("delivery_pct")
            r5 = fp.get("ret_5d_pct")
            found_bits = [cat_desc]
            if vr is not None:
                found_bits.append(f"Vol {float(vr):.2f}x")
            if dl is not None:
                found_bits.append(f"Deliv {float(dl):.1f}%")
            if r5 is not None:
                found_bits.append(f"5D {_fmt_pct(r5)}")
            assess_txt = _clean_cell(row.get("Reason", ""), 140)
            lines.append(f"| {idx} | {_sym_link(sym)} | {'; '.join(found_bits)} | {assess_txt} |")

        lines.extend(
            [
                "",
                "### Catalyst Verification & Pre-News Precedence",
                "",
                "| Stock | Source Type | Verification | Catalyst / Disclosure | Pre-News 5D Ret | Pre-News 5D Vol | Reaction Status |",
                "|---|---|---|---|---:|---:|---|",
            ]
        )
        for _, row in df.iterrows():
            cat_desc = _clean_cell(row.get("Catalyst_Description", row.get("Catalyst", "")), 130)
            lines.append(
                f"| {_sym_link(row.get('Stock'))} | {row.get('Source_Type', '')} | {row.get('Verification', '')} | {cat_desc} | {_fmt_pct(row.get('Pre_5D_Ret'))} | {_fmt_num(row.get('Pre_5D_Vol'), 'x')} | {row.get('Reaction status', '')} |"
            )

    if footprints:
        lines.extend(
            [
                "",
                "**Earliest-Signal Chronology (Which Appeared First?):**",
                "",
                "| Stock | Earliest Vol | Earliest Delivery | Earliest RS | First Deal | First News | Participation Preceded News? | Move Since 1st Signal |",
                "|---|---|---|---|---|---|---|---:|",
            ]
        )
        for fp in notable_fps[:25]:
            prec = "Yes" if fp.get("participation_preceded_news") is True else ("No" if fp.get("participation_preceded_news") is False else "No catalyst yet")
            lines.append(
                f"| {_sym_link(fp.get('symbol'))} | {fp.get('first_volume_signal_date') or '—'} | {fp.get('first_delivery_signal_date') or '—'} | {fp.get('first_rs_signal_date') or '—'} | {fp.get('first_deal_date') or '—'} | {fp.get('first_news_date') or '—'} | {prec} | {_fmt_pct(fp.get('move_since_first_signal_pct'))} |"
            )

    # -------------------------------------------------------------------------
    # STEP 5 — COMMON SENSE VALIDATION & DISTRIBUTION / DOWNSIDE ALERTS
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 5 — COMMON SENSE VALIDATION (Evidence, Risks & Downside Alerts)",
            "",
        ]
    )
    for fp in notable_fps[:15]:
        sup = "; ".join(fp.get("supporting_evidence") or ["None logged"])
        con = "; ".join(fp.get("contradicting_evidence") or ["None logged"])
        lines.append(
            f"- **{_sym_link(fp.get('symbol'))}** (`{fp.get('classification')}`, Quality: `{fp.get('evidence_quality')}`, 200 DMA Dist: `{_fmt_pct(fp.get('dist_200dma_pct'))}`): "
            f"**Supporting:** {sup} | **Contradicting / Risks:** {con} | **Invalidation:** {fp.get('invalidation_condition', 'N/A')}"
        )

    # Distribution & Downside Alerts Table
    dist_rows = []
    if not df.empty and "Signal_Classification" in df.columns:
        dist_df = df[
            df["Signal_Classification"].isin(["DISTRIBUTION WARNING", "POST-REACTION / FADING"])
            | (df["Decision"] == "AVOID")
        ]
        for _, dr in dist_df.head(12).iterrows():
            sym = str(dr.get("Stock", "")).upper()
            fp = fp_by_sym.get(sym, {})
            ev_txt = f"1D {_fmt_pct(fp.get('ret_1d_pct'))}, Vol {_fmt_num(fp.get('vol_ratio_1d'), 'x')}, Deliv {_fmt_num(fp.get('delivery_pct'), '%')}; {_clean_cell(dr.get('Key_Risks', ''), 90)}"
            dist_rows.append(
                (
                    _sym_link(sym),
                    ev_txt,
                    f"{dr.get('Signal_Classification')}: {_clean_cell(dr.get('Reason', ''), 120)}",
                )
            )
    if dist_rows:
        lines.extend(
            [
                "",
                "### Distribution & Downside Alerts",
                "",
                "| Stock | Evidence | Common Sense Interpretation |",
                "|---|---|---|",
            ]
        )
        for s_lnk, ev_txt, interp in dist_rows:
            lines.append(f"| {s_lnk} | {ev_txt} | {interp} |")

    if reassessed:
        lines.extend(["", "**Prior-Session Hypothesis Reassessment:**", ""])
        for rh in reassessed:
            lines.append(
                f"- **{_sym_link(rh.get('symbol'))}** ({rh.get('signal_date')}): `{rh.get('status')}` — {rh.get('reassessment_note')}"
            )

    if follow_through:
        lines.extend(["", "**Follow-Through Validation (1/3/5/10 Sessions):**", ""])
        for ft in follow_through:
            lines.append(
                f"- **{_sym_link(ft.get('symbol'))}** (Signal {ft.get('first_signal_date')}, {ft.get('sessions_elapsed')}d): "
                f"1D {_fmt_pct(ft.get('ret_1d_pct'))} | 5D {_fmt_pct(ft.get('ret_5d_pct'))} | MFE {_fmt_pct(ft.get('mfe_pct'))} | MAE {_fmt_pct(ft.get('mae_pct'))} -> `{ft.get('outcome_status')}`"
            )

    # -------------------------------------------------------------------------
    # STEP 6 — PRIORITY WATCHLIST, A–F READINESS, TVE SIZING & TOP 5 SPOTLIGHT
    # -------------------------------------------------------------------------
    lines.extend(
        [
            "",
            "---",
            "",
            "## STEP 6 — PRIORITY WATCHLIST & NEXT-SESSION RESEARCH PLAN",
            "",
        ]
    )

    if not df.empty and "Signal_Classification" in df.columns:
        # Consolidated A–F Next-Session Research Watchlist
        lines.extend(
            [
                "### Next-Session Research Watchlist (A–F Classification — Not Entry Instructions)",
                "",
                "| Stock | Classification (A–F) | What I Want to See Next |",
                "|---|---|---|",
            ]
        )
        for _, r in df.head(20).iterrows():
            sym = str(r.get("Stock", "")).upper()
            fp = fp_by_sym.get(sym, {})
            tve = tve_by_sym.get(sym)
            af = _map_af_label(tve.tve_classification if tve else "", str(r.get("Signal_Classification", "")))
            nxt = _what_to_see_next(af, fp, r.to_dict())
            lines.append(f"| {_sym_link(sym)} | **{af}** | {nxt} |")
        lines.append("")

        # What I Would NOT Do safeguard
        extended = [
            str(fp.get("symbol"))
            for fp in footprints
            if fp.get("classification") == "LATE DISCOVERY" or (fp.get("ret_5d_pct") is not None and float(fp["ret_5d_pct"]) >= 12.0)
        ]
        if extended:
            lines.append(
                f"**What I Would NOT Do:** Avoid chasing already-extended spikes ({', '.join(_sym_link(s) for s in extended[:8])}); wait for pullback / consolidation near a value zone."
            )
            lines.append("")

        buckets: List[tuple[str, List[str]]] = [
            ("Early Accumulation", ["EARLY ACCUMULATION"]),
            ("Pre-Catalyst Watch & Possible Absorption", ["PRE-CATALYST WATCH", "POSSIBLE ABSORPTION"]),
            ("Confirmed Momentum", ["CONFIRMED MOMENTUM"]),
            ("Late Discovery (Extended — Do Not Chase)", ["LATE DISCOVERY"]),
            ("Post-Reaction / Fading", ["POST-REACTION / FADING"]),
            ("Distribution Warnings", ["DISTRIBUTION WARNING"]),
        ]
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
                        f"| {_sym_link(r.get('Stock'))} | {r.get('Cap_Tier')} | {r.get('Catalyst_Quality')} | {r.get('Regime_Alignment')} | **{r.get('Opening_Stance')}** | {r.get('Decision')} | {_fmt_num(r.get('Entry_Trigger'))} | {_fmt_num(r.get('Stop_Loss'))} | {_fmt_num(r.get('Target'))} | {_fmt_num(r.get('RR'))} | {_clean_cell(r.get('Reason', ''), 110)} |"
                    )
            lines.append("")
    else:
        for label, cls_vals in (
            ("Early Accumulation", ["EARLY ACCUMULATION"]),
            ("Pre-Catalyst Watch & Possible Absorption", ["PRE-CATALYST WATCH", "POSSIBLE ABSORPTION"]),
            ("Confirmed Momentum", ["CONFIRMED MOMENTUM"]),
            ("Distribution Warnings", ["DISTRIBUTION WARNING"]),
        ):
            matched = [fp.get("symbol") for fp in footprints if fp.get("classification") in cls_vals]
            lines.append(f"- **{label}:** {', '.join(matched) if matched else 'None'}")

    if tve_list:
        lines.extend(
            [
                "",
                "### Trend, Value & Execution (TVE) Readiness & Position Sizing",
                f"- **Session Window Guidance:** {get_current_session_window_guidance()}",
                f"- **Sizing Baseline:** Rs {capital_inr:,.0f} capital | {risk_pct:.1f}% max risk per trade (`Quantity = Max Risk / (Entry - SL)`)",
                "",
                "| Stock | TVE Class | Readiness | HTF (M / W / D) | Value Area | Liquidity | Qty | Investment (Rs) |",
                "|---|---|---|---|---|---|---:|---:|",
            ]
        )
        for t in tve_list:
            vz = ", ".join(t.value_zones_nearby[:2]) if t.value_zones_nearby else "Extended"
            qty = t.position_plan.quantity if t.position_plan else 0
            inv_rs = f"{t.position_plan.investment_inr:,.0f}" if t.position_plan else "0"
            lines.append(
                f"| {_sym_link(t.symbol)} | {t.tve_classification} | {t.entry_readiness} | "
                f"{t.monthly_trend} / {t.weekly_trend} / {t.daily_trend} | {vz} | {t.liquidity_status} | {qty} | {inv_rs} |"
            )

    # Top 5 to Investigate Further Spotlight
    if not df.empty:
        top5_df = (df[df["Decision"] != "AVOID"] if "Decision" in df.columns else df).head(5)
        if not top5_df.empty:
            lines.extend(["", "### Top 5 to Investigate Further (Research Priorities — Not Buy Calls)", ""])
            for idx, (_, r) in enumerate(top5_df.iterrows(), 1):
                sym = str(r.get("Stock", "")).upper()
                fp = fp_by_sym.get(sym, {})
                tve = tve_by_sym.get(sym)
                tag = tve.tve_classification if tve else str(r.get("Signal_Classification", ""))
                lines.append(
                    f"{idx}. **{_sym_link(sym)}** (`{tag}` | 1D {_fmt_pct(fp.get('ret_1d_pct'))} | Vol {_fmt_num(fp.get('vol_ratio_1d'), 'x')} | Deliv {_fmt_num(fp.get('delivery_pct'), '%')}) — {_clean_cell(r.get('Reason', ''), 140)}"
                )

    lines.extend(
        [
            "",
            "---",
            "",
            "### Execution Limitations & Non-Negotiable Principles",
            "- **Honest Coverage Limitation:** Unless full-NSE universe scan is confirmed (`Full NSE Scan? True`), treat candidate counts as a source-verified scan of the active universe + S1 bhavcopy movers rather than an exhaustive manual audit of every NSE stock.",
            "- **Non-Fabrication:** Live VWAP, order-book depth, and unconfirmed institutional ownership changes are never invented; missing fields remain explicitly marked until verified in the next session.",
            "- **Research & Paper-First Governance:** Research discovery is never blocked by execution filters, but final trade decisions and profit-booking remain strictly yours.",
        ]
    )
    return "\n".join(lines)
