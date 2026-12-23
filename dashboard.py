"""Standalone Causal-Hierarchy Briefing & Investigation Dashboard for Prudhvi Reddy – Common Sense Strategy."""

from __future__ import annotations

import json
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

import streamlit.components.v1 as components

from config.settings import BRIEFING_JSON_PATH, DATA_DIR, JOURNAL_PATH
from main import run_workflow
from reports.ibi_briefing import build_ibi_briefing_from_dict
from reports.ibi_html import build_ibi_briefing_html
from stage1_discovery.greyoak_movers import GREYOAK_UNUSUAL_URL, fetch_greyoak_unusual_volume
from stage1_discovery.nse_unusual_scanner import gocharting_url, nse_quote_url, scan_nse_s1_unusual_volume, screener_url
from stage1_discovery.pre_news_scanner import extract_last_3_sessions
from stage2_confirmation.market_confirm import MANDATORY_OPEN_CHECKS
from stage3_decision.alpha_hunter import hunt_best_daily_stocks
from stage3_decision.tve_framework import assess_tve_for_stock, get_current_session_window_guidance
from ui_greyoak import (
    MOVER_MODES,
    attach_greyoak_links,
    attach_research_links,
    build_gocharting_pivot_figure,
    columns_for_view,
    compute_mover_counts,
    filter_movers_dataframe,
    greyoak_link_column,
    inject_greyoak_css,
    pill_tone_for_classification,
    render_ibi_flow_visuals,
    render_ibi_sector_heatmap,
    render_ibi_top5_cards,
    render_quick_research_card,
    research_link_columns,
)
from utils.data_fetcher import DataFetcher

st.set_page_config(page_title="Prudhvi Reddy – Common Sense Strategy", page_icon="🧠", layout="wide")

DECISIONS_CSV = DATA_DIR / "common_sense_decisions.csv"
CHECKLIST_CSV = DATA_DIR / "investigation_checklist.csv"
LATEST_IBI_MD = DATA_DIR / "latest_ibi_briefing.md"
LATEST_IBI_HTML = DATA_DIR / "latest_ibi_briefing.html"

NAV_SECTIONS = [
    "1. Regime Gate & Macro Transmission",
    "2. Intelligence & Catalysts",
    "3. FII/DII, Derivatives & Bulk/Block Deals",
    "4. Early Accumulation & Delivery",
    "5. Stock Investigation (51Q)",
    "6. Intraday VWAP & Open Checks",
    "7. Opening Watchlist & Decisions",
    "8. Prior Hypotheses & Trade Journal",
]

theme_choice = st.sidebar.selectbox("UI Theme (GreyOak)", ["Light", "Dark"], index=0)
inject_greyoak_css(theme_choice)

universe_choice = st.sidebar.selectbox("Universe Mode", ["watchlist", "broad"])
session_choice = st.sidebar.selectbox("Session Context", ["auto", "pre_open", "intraday", "post_close"])

if st.sidebar.button("🔄 Run Live Daily Briefing Workflow", type="primary", width="stretch"):
    with st.spinner("Fetching live NSE/BSE filings, FII/DII, OI, delivery & 1Y OHLCV..."):
        sess = None if session_choice == "auto" else session_choice
        run_workflow(mode="full", enable_live=True, session_type=sess, universe_mode=universe_choice)
    st.rerun()

section = st.sidebar.radio("Main Navigation", NAV_SECTIONS, index=0)

df = pd.read_csv(DECISIONS_CSV) if DECISIONS_CSV.exists() else pd.DataFrame()
chk_df = pd.read_csv(CHECKLIST_CSV) if CHECKLIST_CSV.exists() else pd.DataFrame()
briefing_data = json.loads(BRIEFING_JSON_PATH.read_text(encoding="utf-8")) if BRIEFING_JSON_PATH.exists() else {}

mr = briefing_data.get("macro_regime", {})
fl = briefing_data.get("flows", {})
cov = briefing_data.get("coverage", {})
footprints = briefing_data.get("footprints", [])
reassessed = briefing_data.get("reassessed_hypotheses", [])
follow_through = briefing_data.get("follow_through", [])

regime_lbl = mr.get("regime_label", "NOT RUN")
gate_lbl = mr.get("regime_gate_status", "N/A")
early_cnt = int(df["Signal_Classification"].isin(["EARLY ACCUMULATION", "PRE-CATALYST WATCH", "POSSIBLE ABSORPTION"]).sum()) if (not df.empty and "Signal_Classification" in df.columns) else 0
trade_cands = int(df["Opening_Stance"].isin(["BUY", "WATCH", "WAIT"]).sum()) if (not df.empty and "Opening_Stance" in df.columns) else 0
fii_net_v = fl.get("fii_net_cr")
dii_net_v = fl.get("dii_net_cr")
fii_dii_badge = (
    f"FII {float(fii_net_v):+,.0f} Cr | DII {float(dii_net_v):+,.0f} Cr"
    if fii_net_v is not None and dii_net_v is not None
    else "FII/DII Pending"
)

st.markdown(
    f"""
    <div class="go-topbar">
      <div>
        <span class="go-brand-tag">COMMON SENSE IBI INTELLIGENCE</span>
        <span class="go-muted" style="margin-left:8px;">Macro → Sector Heatmap → S1 Footprints → TVE &amp; Common Sense Investigation → Watchlist</span>
      </div>
      <div>
        <a href="https://gocharting.com/" target="_blank" class="go-brand-tag" style="text-decoration:none; margin-right:6px;">GoCharting Terminal ↗</a>
        <span class="go-pill {pill_tone_for_classification(regime_lbl)}">{regime_lbl}</span>
        <span class="go-pill {pill_tone_for_classification(gate_lbl)}">Gate: {gate_lbl}</span>
        <span class="go-pill go-pill-slate">NSE: {mr.get('latest_nse_trade_date', 'N/A')}</span>
        <span class="go-pill go-pill-slate">Lag: {cov.get('delivery_stale_sessions', 'N/A')} sess</span>
        <span class="go-pill go-pill-slate">{fii_dii_badge}</span>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.title("Prudhvi Reddy – Common Sense Strategy")
st.caption("Institutional Behaviour Intelligence (IBI) — Interactive Dashboard Modeled on Single-File Intelligence Briefing (Zero Numeric Score)")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Market Regime", regime_lbl, delta=f"VIX {mr.get('india_vix_display', 'N/A')} · {mr.get('sector_advances', 0)}A/{mr.get('sector_declines', 0)}D", help=f"Latest NSE date: {mr.get('latest_nse_trade_date', 'N/A')}")
c2.metric("Long-Setup Gate", gate_lbl, delta=f"Coverage {cov.get('total_scanned', 0)}/{cov.get('total_targeted', 0)}", help=mr.get("gate_reason", ""))
c3.metric("Early / Pre-Catalyst", early_cnt, delta=f"S1 Cash: {fii_dii_badge}", help="Early Accumulation, Pre-Catalyst Watch, or Possible Absorption")
c4.metric("Active Watch / Wait / Buy", trade_cands, delta=f"{int((df['Decision'] == 'AVOID').sum()) if ('Decision' in df.columns and not df.empty) else 0} AVOID", help="Candidates on Opening Watchlist (non-REJECT)")

st.divider()

if df.empty:
    st.info("No saved briefing found yet. Click '🔄 Run Live Daily Briefing Workflow' in the sidebar or run `python main.py` from CLI.")
    st.stop()

fetcher = DataFetcher()

# =============================================================================
# 8 Navigation Views
# =============================================================================
if section == "1. Regime Gate & Macro Transmission":
    st.subheader(f"STEP 1 & 2 — Macro Regime ({regime_lbl}) & Sector Transmission")
    st.info(f"**Latest Completed NSE Date:** {mr.get('latest_nse_trade_date', 'N/A')} | **Session:** {mr.get('session_type', 'N/A')} | **Gate Reason:** {mr.get('gate_reason', '')}")
    if briefing_data:
        render_ibi_flow_visuals(fl, mr.get("institutional_posture_summary", ""))
        sec_perf_s1 = mr.get("sector_performance", [])
        if sec_perf_s1:
            st.markdown("### Sector Heatmap (1D / 5D Transmission)")
            render_ibi_sector_heatmap(sec_perf_s1)

    if mr.get("gate_lift_conditions"):
        st.markdown("**What Would Lift the Regime Gate:**")
        for cond in mr["gate_lift_conditions"]:
            st.write(f"- {cond}")
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("**Benchmarks & Breadth**")
        bms = mr.get("benchmarks", [])
        if bms:
            st.dataframe(pd.DataFrame(bms)[["name", "close", "change_1d_pct", "ret_5d_pct", "source"]], width="stretch", hide_index=True)
        st.write(f"**India VIX:** {mr.get('india_vix_display', 'Unavailable')}")
        if mr.get("vix_discrepancy"):
            st.warning(mr["vix_discrepancy"])
    with col_b:
        st.markdown("**Supporting Facts & Contradictory Evidence**")
        for f in mr.get("supporting_facts", []):
            st.write(f"- {f}")
        if mr.get("contradictory_evidence"):
            st.markdown("*Contradictory / Nuance Evidence:*")
            for ce in mr.get("contradictory_evidence", []):
                st.write(f"- {ce}")

    st.markdown("### Macro → Sector → Stock Transmission")
    trans = mr.get("transmissions", [])
    if trans:
        st.dataframe(pd.DataFrame(trans), width="stretch", hide_index=True)
    else:
        st.write("No extraordinary macro/fiscal shocks active.")

    if briefing_data:
        with st.expander("🌐 Interactive HTML Intelligence Briefing (Mobile & Desktop Report)", expanded=False):
            ibi_html = LATEST_IBI_HTML.read_text(encoding="utf-8") if LATEST_IBI_HTML.exists() else build_ibi_briefing_html(briefing_data, df)
            ibi_md = LATEST_IBI_MD.read_text(encoding="utf-8") if LATEST_IBI_MD.exists() else build_ibi_briefing_from_dict(briefing_data, df)
            dl1, dl2 = st.columns(2)
            dl1.download_button(
                "🌐 Download Interactive IBI Briefing (.html)",
                data=ibi_html.encode("utf-8"),
                file_name=f"ibi_briefing_{mr.get('latest_nse_trade_date', 'latest')}.html",
                mime="text/html",
                key="dl_ibi_html_s1",
            )
            dl2.download_button(
                "📝 Download Raw Notes (.md)",
                data=ibi_md.encode("utf-8"),
                file_name=f"ibi_briefing_{mr.get('latest_nse_trade_date', 'latest')}.md",
                mime="text/markdown",
                key="dl_ibi_md_s1",
            )
            if hasattr(st, "iframe"):
                st.iframe(ibi_html, height=780)
            else:
                components.html(ibi_html, height=780, scrolling=True)

elif section == "2. Intelligence & Catalysts":
    st.subheader("STEP 4 — Global Intelligence, Economic Transmission & Company Catalysts")
    st.info("Independent global/government/commodity discovery connected to NSE 1st-order, 2nd-order & negative exposures alongside exchange filings.")
    gi = fl.get("global_intelligence") or {}
    intel_tabs = st.tabs([
        "Company Catalysts & Filings",
        "Opportunity Discovery Cases",
        "Global Events & Transmission Radar",
        "Source Registry & Health",
    ])
    with intel_tabs[0]:
        desc_col = "Catalyst_Description" if "Catalyst_Description" in df.columns else "Catalyst"
        cat_view = attach_research_links(df[["Stock", "Cap_Tier", "Contract_Type", desc_col, "Catalyst_Quality", "Regime_Alignment", "Verification", "Opening_Stance"]], symbol_col="Stock")
        st.dataframe(
            cat_view,
            column_config=research_link_columns(),
            width="stretch",
            hide_index=True,
        )
    with intel_tabs[1]:
        cases = gi.get("discovery_cases") or []
        if not cases:
            try:
                from global_intelligence.storage import load_recent_cases

                cases = load_recent_cases(limit=20)
            except Exception:
                cases = []
        if cases:
            for c in cases[:12]:
                w1 = ", ".join(x.get("symbol", "") for x in (c.get("first_order_winners") or [])) or "None"
                w2 = ", ".join(x.get("symbol", "") for x in (c.get("second_order_winners") or [])) or "None"
                neg = ", ".join(x.get("symbol", "") for x in (c.get("negative_exposures") or [])) or "None"
                with st.expander(f"{c.get('case_id')} — {c.get('title', '')[:90]} [{c.get('outcome_label')}]", expanded=False):
                    st.write(f"**1st-Order Winners (+):** {w1} | **2nd-Order Beneficiaries (+):** {w2} | **Negative Risk Exposures (-):** {neg}")
                    for se in (c.get("supporting_evidence") or [])[:4]:
                        st.write(f"- **Support:** {se}")
                    for ce in (c.get("contradicting_evidence") or [])[:3]:
                        st.write(f"- **Contradiction / Caution:** {ce}")
                    for q in (c.get("outstanding_questions") or [])[:3]:
                        st.write(f"- *Question:* {q}")
        else:
            st.info("Run live workflow to generate Opportunity Discovery Cases from global & official sources.")
    with intel_tabs[2]:
        radar = gi.get("radar_alerts") or []
        if radar:
            st.markdown("**Global Event Radar (Converging Situations)**")
            st.dataframe(pd.DataFrame(radar)[["theme", "event_count", "signal_strength"]], width="stretch", hide_index=True)
        ev_rows = gi.get("events") or []
        if ev_rows:
            st.markdown("**Deduplicated Global & India Events (1 Event vs N Supporting Articles)**")
            st.dataframe(
                pd.DataFrame(ev_rows)[["event_id", "canonical_title", "categories", "tender_stage", "reliability_tier", "source_count", "independent_sources", "event_date"]],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No deduplicated global events in current snapshot yet.")
    with intel_tabs[3]:
        try:
            from global_intelligence.source_registry import load_sources_registry

            reg = load_sources_registry()
        except Exception:
            reg = []
        health_map = {h["source_id"]: h for h in (gi.get("source_health") or []) if h.get("source_id")}
        if reg:
            reg_rows = [
                {
                    "Source": s["name"],
                    "Group": s["group"],
                    "Reliability": s["reliability_tier"],
                    "Method": s["method"],
                    "Enabled": s.get("enabled", True),
                    "Live Status": health_map.get(s["source_id"], {}).get("status", "REGISTERED"),
                    "Articles": health_map.get(s["source_id"], {}).get("articles_fetched", 0),
                    "Licensing Note": s.get("licensing_note", ""),
                }
                for s in reg
            ]
            st.dataframe(pd.DataFrame(reg_rows), width="stretch", hide_index=True)

elif section == "3. FII/DII, Derivatives & Bulk/Block Deals":
    st.subheader("STEP 1 & 3 — FII/DII Cash Flows, Participant Derivatives OI & Bulk/Block Deals")
    st.warning("Never mix provisional NSE cash figures with final NSDL/CDSL data. Matched two-sided bulk deals are NOT net accumulation.")
    render_ibi_flow_visuals(fl, mr.get("institutional_posture_summary", ""))
    st.write(f"**Cash Flow Date:** `{fl.get('cash_trade_date', 'Unavailable')}` | **Status:** `{fl.get('cash_data_status', 'Unavailable')}`")
    cash_rows = [
        {"Participant": "FII / FPI", "Gross Buy (Cr)": fl.get("fii_gross_buy_cr"), "Gross Sell (Cr)": fl.get("fii_gross_sell_cr"), "Net (Cr)": fl.get("fii_net_cr")},
        {"Participant": "DII", "Gross Buy (Cr)": fl.get("dii_gross_buy_cr"), "Gross Sell (Cr)": fl.get("dii_gross_sell_cr"), "Net (Cr)": fl.get("dii_net_cr")},
        {"Participant": "Combined", "Gross Buy (Cr)": None, "Gross Sell (Cr)": None, "Net (Cr)": fl.get("combined_net_cr")},
    ]
    st.dataframe(pd.DataFrame(cash_rows), width="stretch", hide_index=True)
    st.write(f"**Posture Interpretation:** {mr.get('institutional_posture_summary', '')}")
    st.write(f"**Sector Institutional Flows:** {fl.get('sector_flows_note', 'Unavailable')}")

    sec_perf = mr.get("sector_performance", [])
    if sec_perf:
        st.markdown("**Sector Index Performance (Reported Separately from Flows):**")
        st.dataframe(pd.DataFrame(sec_perf)[["name", "change_1d_pct", "ret_5d_pct"]], width="stretch", hide_index=True)

    deals = fl.get("deal_analysis", [])
    if deals:
        st.markdown("**Bulk & Block Deals Analysis (Matched vs Net Accumulation):**")
        st.dataframe(pd.DataFrame(deals)[["symbol", "deal_type", "exchange", "disclosed_activity", "classification", "interpretation"]], width="stretch", hide_index=True)

elif section == "4. Early Accumulation & Delivery":
    st.subheader("STEP 3 — IBI Detection Engine & NSE Market Movers")
    st.write(
        f"**Coverage:** {cov.get('universe_name', 'Watchlist')} — `{cov.get('total_scanned', 0)}` of `{cov.get('total_targeted', 0)}` | "
        f"**Full-Universe Scan?** `{cov.get('is_full_universe_scan', False)}` | **Latest Delivery Date:** `{cov.get('latest_delivery_date', 'Unavailable')}`"
    )
    if cov.get("delivery_stale_sessions", 0) > 0:
        st.warning("Delivery data is stale by 1 completed session relative to latest close. Do NOT use as current-session confirmation.")

    fp_df = pd.DataFrame(footprints) if footprints else pd.DataFrame()
    counts = compute_mover_counts(fp_df)

    # GreyOak Market Movers Layout: Left Mode Rail + Top Pill Controls + Multi-View Table
    rail_col, main_col = st.columns([1.2, 3.8])
    with rail_col:
        st.markdown("**Market Movers & IBI Modes**")
        mode_labels = [f"{m} ({counts.get(m, 0)})" for m in MOVER_MODES]
        picked_idx = st.radio(
            "Mover Mode",
            list(range(len(MOVER_MODES))),
            format_func=lambda i: mode_labels[i],
            label_visibility="collapsed",
        )
        selected_mode = MOVER_MODES[picked_idx]

    with main_col:
        p1, p2, p3, p4 = st.columns(4)
        period = p1.selectbox("Period", ["1D", "3D", "5D", "10D"], index=0)
        universe = p2.selectbox("Universe", ["All stocks", "Large caps", "Mid caps", "Small caps"], index=0)
        sector_opts = ["All sectors"] + (sorted(fp_df["sector_name"].dropna().unique().tolist()) if (not fp_df.empty and "sector_name" in fp_df.columns) else [])
        sector = p3.selectbox("Sector", sector_opts, index=0)
        view = p4.selectbox("View", ["Overview", "Performance", "Activity & Delivery", "Technical & 200 DMA"], index=0)

        filtered_fp = filter_movers_dataframe(fp_df, mode=selected_mode, period=period, universe=universe, sector=sector)
        st.caption(f"Showing **{len(filtered_fp)}** instrument(s) | Mode: **{selected_mode}** | View: **{view}** | Links open Screener, TradingView, and NSE")
        if not filtered_fp.empty:
            linked_fp = attach_research_links(filtered_fp, symbol_col="symbol")
            show_cols = columns_for_view(linked_fp, view=view)
            st.dataframe(
                linked_fp[show_cols],
                column_config=research_link_columns(),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No instruments matched the selected Mover Mode / Universe / Sector filter.")

    # Primary S1 NSE Full-Market Unusual Volume & Delivery Scanner (with GreyOak Cloud Backup)
    with st.expander("🔥 NSE Full-Market Unusual Volume & Delivery Scanner (Primary S1 Bhavcopy + GreyOak Backup)", expanded=True):
        u_col1, u_col2 = st.columns([3, 1])
        u_col1.markdown(
            "Scans **all ~2,800 NSE securities** from official `sec_bhavdata_full` (S1: RVOL + Delivery % + Turnover Cr), "
            f"falling back to **[GreyOak Unusual Volume]({GREYOAK_UNUSUAL_URL})** if NSE archives are rate-limited."
        )
        fetch_live_u = u_col2.checkbox("Refresh Live S1 + Backup", value=False, key="nse_s1_live_toggle")
        s1_payload = scan_nse_s1_unusual_volume(enable_live=fetch_live_u)
        s1_items = s1_payload.get("items", [])
        go_payload = fetch_greyoak_unusual_volume(enable_live=fetch_live_u)
        go_items = go_payload.get("items", [])

        show_eligible_only = st.checkbox("Hide Penny / Non-EQ / Illiquid Traps", value=True, key="go_hide_traps")
        if s1_items:
            st.caption(f"Primary Source: **{s1_payload.get('source')}** | Trade Date: `{s1_payload.get('trade_date')}` | Securities scanned: `{s1_payload.get('total_securities')}`")
            s1_rows = [
                {
                    "Symbol": it.symbol,
                    "Screener": it.screener_url,
                    "Chart": it.gocharting_url,
                    "NSE": it.nse_url,
                    "Close": it.close_price,
                    "1D %": it.change_1d_pct,
                    "RVOL": it.rvol,
                    "Deliv %": it.delivery_pct,
                    "Deliv Ratio": it.delivery_ratio,
                    "Turnover (Cr)": it.turnover_cr,
                    "CLV": it.clv,
                    "Eligible?": "Yes" if it.is_quality_eligible else f"Excluded ({it.exclusion_reason})",
                }
                for it in s1_items
            ]
            s1_df = pd.DataFrame(s1_rows)
            view_s1_df = s1_df[s1_df["Eligible?"] == "Yes"] if show_eligible_only else s1_df
            st.dataframe(view_s1_df, column_config=research_link_columns(), width="stretch", hide_index=True)
        elif go_items:
            st.caption(f"Backup Source: {go_payload.get('source')} | Fetched: {go_payload.get('fetched_at') or 'Cached'}")
            go_rows = [
                {
                    "Symbol": it.symbol,
                    "Screener": screener_url(it.symbol),
                    "Chart": gocharting_url(it.symbol),
                    "NSE": nse_quote_url(it.symbol),
                    "Price": it.price,
                    "1D %": it.change_1d_pct,
                    "RVOL": it.rvol_display,
                    "Sector": it.sector,
                    "Eligible?": "Yes" if it.is_quality_eligible else f"Excluded ({it.exclusion_reason})",
                }
                for it in go_items
            ]
            go_df = pd.DataFrame(go_rows)
            view_go_df = go_df[go_df["Eligible?"] == "Yes"] if show_eligible_only else go_df
            st.dataframe(view_go_df, column_config=research_link_columns(), width="stretch", hide_index=True)
        else:
            st.info("No cached NSE bhavcopy or GreyOak feed yet — toggle 'Refresh Live S1 + Backup' above.")

    st.markdown("### Quick Research Card")
    s1_syms = [it.symbol for it in (s1_items if "s1_items" in locals() else []) if it.is_quality_eligible]
    go_syms = [it.symbol for it in (go_items if "go_items" in locals() else []) if it.is_quality_eligible]
    base_choices = filtered_fp["symbol"].tolist() if (not filtered_fp.empty and "symbol" in filtered_fp.columns) else df["Stock"].tolist()
    sym_choices = list(dict.fromkeys(base_choices + s1_syms + go_syms))
    sym = st.selectbox("Inspect Stock Quick Research Card & 30-Day Tape", sym_choices)
    daily = fetcher.fetch_daily(sym, range_str="1y")
    bars = extract_last_3_sessions(daily) if not daily.empty else []
    fp_match = next((fp for fp in footprints if fp.get("symbol") == sym), {"symbol": sym})
    dec_match = df[df["Stock"] == sym].iloc[0].to_dict() if sym in df["Stock"].values else None
    render_quick_research_card(fp_match, decision_row=dec_match, daily_df=daily, session_bars=bars)

elif section == "5. Stock Investigation (51Q)":
    st.subheader("STEP 5 — Stock Investigation Answer Sheet (7 Areas, Zero Numeric Score)")
    sym = st.selectbox("Select Stock to Investigate", df["Stock"].tolist())
    row = df[df["Stock"] == sym].iloc[0]
    st.markdown(f"### {sym} ({row['Cap_Tier']}) — `{row['Investigation_Status']}` | Stance: **`{row['Opening_Stance']}`** | Quality: **{row['Catalyst_Quality']}**")
    st.write(f"**Verification:** {row['Verification']} | **Reason:** {row['Reason']}")
    if not chk_df.empty:
        sub = chk_df[chk_df["Stock"] == sym]
        areas = sub["Investigation_Area"].unique().tolist()
        selected_area = st.selectbox("Filter Investigation Area", ["All (A–G)"] + areas)
        view = sub if selected_area == "All (A–G)" else sub[sub["Investigation_Area"] == selected_area]
        st.dataframe(view[["Q_ID", "Investigation_Area", "Question", "Status", "Evidence_Type", "Answer"]], width="stretch", hide_index=True)

elif section == "6. Intraday VWAP & Open Checks":
    st.subheader("6. Intraday Market Confirmation & Mandatory Open Checks")
    sym = st.selectbox("Select Stock for Intraday VWAP", df["Stock"].tolist())
    intra = fetcher.fetch_intraday(sym, interval="5m", range_str="1d") if mr.get("session_type") == "intraday" else pd.DataFrame()
    if not intra.empty:
        tp = (intra["High"] + intra["Low"] + intra["Close"]) / 3.0
        vwap = (tp * intra["Volume"]).cumsum() / intra["Volume"].cumsum().replace(0, float("nan"))
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28])
        fig.add_trace(go.Candlestick(x=intra.index, open=intra["Open"], high=intra["High"], low=intra["Low"], close=intra["Close"], name=sym), row=1, col=1)
        fig.add_trace(go.Scatter(x=intra.index, y=vwap, mode="lines", name="VWAP", line=dict(color="#ff7f0e", width=2)), row=1, col=1)
        fig.add_trace(go.Bar(x=intra.index, y=intra["Volume"], name="5m Volume"), row=2, col=1)
        fig.update_layout(height=480, xaxis_rangeslider_visible=False)
        st.plotly_chart(fig, width="stretch")
    else:
        st.info(f"VWAP confirmation deferred for {sym}: reliable timestamped intraday bars unavailable in {mr.get('session_type', 'current')} mode.")
    st.markdown("**7 Mandatory Open Checks Before Any Long Setup:**")
    for chk in MANDATORY_OPEN_CHECKS:
        st.write(f"- {chk}")
    with st.expander("📊 GoCharting-Style Pivot & Support/Resistance Chart (Additional Reference)"):
        daily_ref = fetcher.fetch_daily(sym, range_str="1y")
        if not daily_ref.empty:
            piv_tf_s6 = st.radio("Pivot Period", ["Weekly", "Daily"], horizontal=True, key="s6_piv_tf")
            st.plotly_chart(build_gocharting_pivot_figure(sym, daily_ref, pivot_tf=piv_tf_s6), width="stretch")

elif section == "7. Opening Watchlist & Decisions":
    st.subheader("STEP 6 — Priority Watchlist, Alpha Hunter & Regime-Gated Decisions")
    render_ibi_top5_cards(df, footprints)
    if "Signal_Classification" in df.columns:
        bucket_tabs = st.tabs(
            [
                "🎯 Today's Alpha Hunt (Beyond Rulebook)",
                "📐 TVE Swing Rules (Trend, Value & Execution)",
                "All Watchlist",
                "Early Accumulation",
                "Pre-Catalyst & Absorption",
                "Confirmed Momentum",
                "Late Discovery",
                "Fading & Distribution Warnings",
                "6-Step IBI Briefing",
            ]
        )
        cols = ["Rank", "Stock", "Screener", "Chart", "NSE", "Cap_Tier", "Candidate_Group", "Catalyst_Quality", "Regime_Alignment", "Signal_Classification", "Opening_Stance", "Decision", "Entry_Trigger", "Stop_Loss", "Target", "RR", "Reason"]
        linked_df = attach_research_links(df, symbol_col="Stock")
        with bucket_tabs[0]:
            st.info(
                "**Common Sense Alpha Hunter ('No Risk, No Return' with Defined Invalidation):** "
                "Prioritizes Primary NSE S1 Bhavcopy Unusual Volume + Delivery & IBI Stealth Footprints (with GreyOak as backup)."
            )
            s1_cached = scan_nse_s1_unusual_volume(enable_live=False)
            go_cached = fetch_greyoak_unusual_volume(enable_live=False)
            nifty_bm = next((b for b in mr.get("benchmarks", []) if b.get("name") == "NIFTY 50"), {})
            hunts = hunt_best_daily_stocks(
                footprints=footprints,
                decisions_df=df,
                greyoak_items=go_cached.get("items", []),
                nse_s1_items=s1_cached.get("items", []),
                nifty_1d_pct=nifty_bm.get("change_1d_pct"),
            )
            if hunts:
                hunt_df = pd.DataFrame(
                    [
                        {
                            "Rank": h.rank,
                            "Symbol": h.symbol,
                            "Screener": h.screener_url,
                            "Chart": h.gocharting_url,
                            "NSE": h.nse_url,
                            "Conviction": h.conviction_tier,
                            "Archetype": h.hunt_archetype,
                            "Origin": h.source_origin,
                            "Price": h.price,
                            "1D %": h.ret_1d_pct,
                            "RVOL": h.rvol_1d,
                            "Deliv %": h.delivery_pct,
                            "5D RS Nifty": h.rs_nifty_5d,
                            "Why Hunt Today": h.why_hunt_today,
                            "Asymmetric Edge": h.asymmetric_edge,
                            "What Could Go Wrong": h.what_could_go_wrong,
                        }
                        for h in hunts
                    ]
                )
                st.dataframe(
                    hunt_df,
                    column_config=research_link_columns(),
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.warning("No high-asymmetry hunt setups qualified today. Refresh live feed or inspect Early Accumulation.")
        with bucket_tabs[1]:
            st.info(
                "**Common Sense Strategy – Trend, Value & Execution (TVE) Layer:** Separates **Research Interest** from **Trade Readiness** "
                "(A: Early Accumulation, B: Trend Continuation, C: Value Entry Ready, D: Breakout Ready) without forcing rigid filters."
            )
            st.caption(f"**Session Confirmation Focus:** {get_current_session_window_guidance()}")
            pc1, pc2, pc3 = st.columns(3)
            tve_capital = pc1.number_input("Trading Capital (Rs)", min_value=10_000.0, max_value=100_000_000.0, value=100_000.0, step=25_000.0, key="tve_cap")
            tve_risk_pct = pc2.selectbox("Max Risk per Trade (%)", [0.5, 1.0, 1.5, 2.0], index=1, key="tve_risk")
            tve_max_rows = pc3.slider("Stocks to Evaluate (Cached Daily)", 5, 30, 15, key="tve_n")

            fp_lookup = {str(fp.get("symbol", "")).upper(): fp for fp in footprints if fp.get("symbol")}
            tve_rows = []
            for _, drow in df.head(tve_max_rows).iterrows():
                sym = str(drow["Stock"]).upper()
                cache_csv = DATA_DIR / "cache" / f"daily_{sym}.csv"
                d_df = pd.read_csv(cache_csv, index_col=0, parse_dates=True) if cache_csv.exists() else pd.DataFrame()
                if d_df.empty:
                    d_df = fetcher.fetch_daily(sym, range_str="1y")
                tve = assess_tve_for_stock(
                    symbol=sym,
                    daily_df=d_df,
                    footprint=fp_lookup.get(sym),
                    decision_row=drow.to_dict(),
                    capital_inr=float(tve_capital),
                    risk_pct=float(tve_risk_pct),
                )
                if tve is None:
                    continue
                tve_rows.append(
                    {
                        "Stock": tve.symbol,
                        "Screener": screener_url(tve.symbol),
                        "Chart": gocharting_url(tve.symbol),
                        "NSE": nse_quote_url(tve.symbol),
                        "TVE Class": tve.tve_classification,
                        "Entry Readiness": tve.entry_readiness,
                        "Monthly / Weekly / Daily": f"{tve.monthly_trend} / {tve.weekly_trend} / {tve.daily_trend}",
                        "Value Zones": ", ".join(tve.value_zones_nearby) or "Extended",
                        "CPR (BC-TC)": f"{tve.cpr_bc}-{tve.cpr_tc}" if tve.cpr_bc and tve.cpr_tc else "N/A",
                        "Liquidity": f"{tve.liquidity_status} ({tve.avg_turnover_20d_cr:.1f} Cr)",
                        "Entry": tve.position_plan.entry_price if tve.position_plan else tve.price,
                        "SL": tve.position_plan.stop_loss if tve.position_plan else None,
                        "Qty (Shares)": tve.position_plan.quantity if tve.position_plan else 0,
                        "Investment (Rs)": tve.position_plan.investment_inr if tve.position_plan else 0.0,
                        "Max Loss (Rs)": tve.position_plan.max_risk_inr if tve.position_plan else 0.0,
                    }
                )
            if tve_rows:
                st.dataframe(
                    pd.DataFrame(tve_rows),
                    column_config=research_link_columns(),
                    width="stretch",
                    hide_index=True,
                )
                st.caption("Position Size = floor(Max Risk Rs / (Entry - Stop Loss)) — before brokerage, STT/taxes & slippage; overnight gaps can exceed planned risk.")
            else:
                st.info("No cached daily OHLCV found for TVE evaluation yet.")
        with bucket_tabs[2]:
            st.dataframe(linked_df[cols], column_config=research_link_columns(), width="stretch", hide_index=True)
        with bucket_tabs[3]:
            st.dataframe(linked_df[linked_df["Signal_Classification"] == "EARLY ACCUMULATION"][cols], column_config=research_link_columns(), width="stretch", hide_index=True)
        with bucket_tabs[4]:
            st.dataframe(linked_df[linked_df["Signal_Classification"].isin(["PRE-CATALYST WATCH", "POSSIBLE ABSORPTION"])][cols], column_config=research_link_columns(), width="stretch", hide_index=True)
        with bucket_tabs[5]:
            st.dataframe(linked_df[linked_df["Signal_Classification"] == "CONFIRMED MOMENTUM"][cols], column_config=research_link_columns(), width="stretch", hide_index=True)
        with bucket_tabs[6]:
            st.dataframe(linked_df[linked_df["Signal_Classification"] == "LATE DISCOVERY"][cols], column_config=research_link_columns(), width="stretch", hide_index=True)
        with bucket_tabs[7]:
            st.dataframe(linked_df[linked_df["Signal_Classification"].isin(["POST-REACTION / FADING", "DISTRIBUTION WARNING"])][cols], column_config=research_link_columns(), width="stretch", hide_index=True)
        with bucket_tabs[8]:
            if briefing_data:
                ibi_html = LATEST_IBI_HTML.read_text(encoding="utf-8") if LATEST_IBI_HTML.exists() else build_ibi_briefing_html(briefing_data, df)
                ibi_md = LATEST_IBI_MD.read_text(encoding="utf-8") if LATEST_IBI_MD.exists() else build_ibi_briefing_from_dict(briefing_data, df)
                d_html, d_md = st.columns(2)
                d_html.download_button(
                    "🌐 Download Interactive IBI Briefing (.html)",
                    data=ibi_html.encode("utf-8"),
                    file_name=f"ibi_briefing_{mr.get('latest_nse_trade_date', 'latest')}.html",
                    mime="text/html",
                    key="dl_ibi_html_s7",
                )
                d_md.download_button(
                    "📝 Download Raw Notes (.md)",
                    data=ibi_md.encode("utf-8"),
                    file_name=f"ibi_briefing_{mr.get('latest_nse_trade_date', 'latest')}.md",
                    mime="text/markdown",
                    key="dl_ibi_md_s7",
                )
                if hasattr(st, "iframe"):
                    st.iframe(ibi_html, height=820)
                else:
                    components.html(ibi_html, height=820, scrolling=True)
            else:
                st.info("Run the workflow to generate the Interactive IBI Briefing.")
    else:
        st.dataframe(
            df[["Rank", "Stock", "Cap_Tier", "Candidate_Group", "Catalyst_Quality", "Regime_Alignment", "Signal_Classification", "Opening_Stance", "Decision", "Entry_Trigger", "Stop_Loss", "Target", "RR", "Reason"]],
            width="stretch",
            hide_index=True,
        )

elif section == "8. Prior Hypotheses & Trade Journal":
    st.subheader("8. Prior-Session Hypotheses Reassessed, Follow-Through & Trade Journal")
    if reassessed:
        st.markdown("**Prior-Session Hypotheses Reassessed:**")
        st.dataframe(pd.DataFrame(reassessed)[["symbol", "signal_date", "original_evidence", "today_regime", "stock_move_pct", "status", "reassessment_note"]], width="stretch", hide_index=True)
    if follow_through:
        st.markdown("**1/3/5/10-Session Follow-Through Observations:**")
        st.dataframe(pd.DataFrame(follow_through)[["symbol", "first_signal_date", "sessions_elapsed", "ret_1d_pct", "ret_3d_pct", "ret_5d_pct", "outcome_status", "note"]], width="stretch", hide_index=True)
    if JOURNAL_PATH.exists():
        st.markdown("**Logged Trade Journal:**")
        st.dataframe(pd.read_csv(JOURNAL_PATH), width="stretch", hide_index=True)
    else:
        st.info("No logged trade journal sessions yet. Run `python main.py --log-journal` to append entries.")
