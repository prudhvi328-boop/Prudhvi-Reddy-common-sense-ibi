"""Standalone Causal-Hierarchy Briefing & Investigation Dashboard for Prudhvi Reddy – Common Sense Strategy."""

from __future__ import annotations

import json
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from config.settings import BRIEFING_JSON_PATH, DATA_DIR, JOURNAL_PATH
from main import run_workflow
from reports.ibi_briefing import build_ibi_briefing_from_dict
from stage1_discovery.greyoak_movers import GREYOAK_UNUSUAL_URL, fetch_greyoak_unusual_volume
from stage1_discovery.pre_news_scanner import extract_last_3_sessions
from stage2_confirmation.market_confirm import MANDATORY_OPEN_CHECKS
from stage3_decision.alpha_hunter import hunt_best_daily_stocks
from ui_greyoak import (
    MOVER_MODES,
    attach_greyoak_links,
    columns_for_view,
    compute_mover_counts,
    filter_movers_dataframe,
    greyoak_link_column,
    inject_greyoak_css,
    pill_tone_for_classification,
    render_quick_research_card,
)
from utils.data_fetcher import DataFetcher

st.set_page_config(page_title="Prudhvi Reddy – Common Sense Strategy", page_icon="🧠", layout="wide")

DECISIONS_CSV = DATA_DIR / "common_sense_decisions.csv"
CHECKLIST_CSV = DATA_DIR / "investigation_checklist.csv"
LATEST_IBI_MD = DATA_DIR / "latest_ibi_briefing.md"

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

st.markdown(
    f"""
    <div class="go-topbar">
      <div>
        <span class="go-brand-tag">COMMON SENSE STRATEGY × IBI</span>
        <span class="go-muted" style="margin-left:8px;">Macro → Sector → IBI Detection → Catalyst → Validation → Watchlist</span>
      </div>
      <div>
        <a href="{GREYOAK_UNUSUAL_URL}" target="_blank" class="go-brand-tag" style="text-decoration:none; margin-right:6px;">GreyOak Unusual Vol ↗</a>
        <span class="go-pill {pill_tone_for_classification(regime_lbl)}">{regime_lbl}</span>
        <span class="go-pill {pill_tone_for_classification(gate_lbl)}">Gate: {gate_lbl}</span>
        <span class="go-pill go-pill-slate">NSE: {mr.get('latest_nse_trade_date', 'N/A')}</span>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.title("Prudhvi Reddy – Common Sense Strategy")
st.caption("Comprehensive Indian Equity News, Institutional Flows & Early Accumulation Intelligence (Zero Numeric Score)")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Market Regime", regime_lbl, help=f"Latest NSE date: {mr.get('latest_nse_trade_date', 'N/A')}")
c2.metric("Long-Setup Gate", gate_lbl, help=mr.get("gate_reason", ""))
c3.metric("Early / Pre-Catalyst", early_cnt, help="Early Accumulation, Pre-Catalyst Watch, or Possible Absorption")
c4.metric("Active Watch / Wait / Buy", trade_cands, help="Candidates on Opening Watchlist (non-REJECT)")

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
        with st.expander("📄 View Full 6-Step IBI Integrated Briefing (STEPS 1–6)"):
            ibi_md = LATEST_IBI_MD.read_text(encoding="utf-8") if LATEST_IBI_MD.exists() else build_ibi_briefing_from_dict(briefing_data, df)
            st.download_button(
                "Download 6-Step IBI Briefing (.md)",
                data=ibi_md,
                file_name=f"ibi_briefing_{mr.get('latest_nse_trade_date', 'latest')}.md",
                mime="text/markdown",
            )
            st.markdown(ibi_md)

elif section == "2. Intelligence & Catalysts":
    st.subheader("STEP 4 — Company Catalysts & News (Quality vs Regime Alignment)")
    st.info("Strong fundamental disclosures retain High Catalyst Quality even when near-term Regime Alignment is Adverse. Click any GreyOak link for full company details.")
    desc_col = "Catalyst_Description" if "Catalyst_Description" in df.columns else "Catalyst"
    cat_view = attach_greyoak_links(df[["Stock", "Cap_Tier", "Contract_Type", desc_col, "Catalyst_Quality", "Regime_Alignment", "Verification", "Opening_Stance"]], symbol_col="Stock")
    st.dataframe(
        cat_view,
        column_config={"GreyOak": greyoak_link_column("GreyOak Details")},
        width="stretch",
        hide_index=True,
    )

elif section == "3. FII/DII, Derivatives & Bulk/Block Deals":
    st.subheader("STEP 1 & 3 — FII/DII Cash Flows, Participant Derivatives OI & Bulk/Block Deals")
    st.warning("Never mix provisional NSE cash figures with final NSDL/CDSL data. Matched two-sided bulk deals are NOT net accumulation.")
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
        st.caption(f"Showing **{len(filtered_fp)}** instrument(s) | Mode: **{selected_mode}** | View: **{view}** | Click any symbol under GreyOak to open full research")
        if not filtered_fp.empty:
            linked_fp = attach_greyoak_links(filtered_fp, symbol_col="symbol")
            show_cols = columns_for_view(linked_fp, view=view)
            st.dataframe(
                linked_fp[show_cols],
                column_config={"GreyOak": greyoak_link_column("GreyOak")},
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No instruments matched the selected Mover Mode / Universe / Sector filter.")

    # Live GreyOak NSE Unusual Volume Feed (https://greyoakcapital.com/movers?asset=equities&market=NSE&mode=unusual&period=1d&view=overview)
    with st.expander(f"🔥 Live GreyOak NSE Unusual Volume Scanner ({GREYOAK_UNUSUAL_URL})", expanded=True):
        u_col1, u_col2 = st.columns([3, 1])
        u_col1.markdown(
            f"Pulls NSE Unusual Volume movers from **[GreyOak Capital Unusual Volume]({GREYOAK_UNUSUAL_URL})** "
            "and separates quality-eligible mainboard setups from `-BZ`/`-BE` & sub-Rs 50 traps."
        )
        fetch_live_go = u_col2.checkbox("Refresh Live Feed", value=False, key="go_unusual_live_toggle")
        go_payload = fetch_greyoak_unusual_volume(enable_live=fetch_live_go)
        go_items = go_payload.get("items", [])
        st.caption(f"Source: {go_payload.get('source')} | Fetched: {go_payload.get('fetched_at') or 'Not yet fetched (toggle Refresh Live Feed)'}")
        if go_items:
            go_rows = [
                {
                    "Symbol": it.symbol,
                    "GreyOak": it.greyoak_url,
                    "Company": it.company_name,
                    "Price": it.price,
                    "1D %": it.change_1d_pct,
                    "Volume": it.volume_display,
                    "RVOL": it.rvol_display,
                    "Sector": it.sector,
                    "Eligible?": "Yes" if it.is_quality_eligible else f"Excluded ({it.exclusion_reason})",
                }
                for it in go_items
            ]
            go_df = pd.DataFrame(go_rows)
            show_eligible_only = st.checkbox("Hide Penny / -BZ Surveillance Traps", value=True, key="go_hide_traps")
            view_go_df = go_df[go_df["Eligible?"] == "Yes"] if show_eligible_only else go_df
            st.dataframe(
                view_go_df,
                column_config={"GreyOak": greyoak_link_column("GreyOak Details")},
                width="stretch",
                hide_index=True,
            )

    st.markdown("### Quick Research Card")
    go_syms = [it.symbol for it in (go_payload.get("items", []) if "go_payload" in locals() else []) if it.is_quality_eligible]
    base_choices = filtered_fp["symbol"].tolist() if (not filtered_fp.empty and "symbol" in filtered_fp.columns) else df["Stock"].tolist()
    sym_choices = list(dict.fromkeys(base_choices + go_syms))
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

elif section == "7. Opening Watchlist & Decisions":
    st.subheader("STEP 6 — Priority Watchlist, Alpha Hunter & Regime-Gated Decisions")
    if "Signal_Classification" in df.columns:
        bucket_tabs = st.tabs(
            [
                "🎯 Today's Alpha Hunt (Beyond Rulebook)",
                "All Watchlist",
                "Early Accumulation",
                "Pre-Catalyst & Absorption",
                "Confirmed Momentum",
                "Late Discovery",
                "Fading & Distribution Warnings",
                "6-Step IBI Briefing",
            ]
        )
        cols = ["Rank", "Stock", "GreyOak", "Cap_Tier", "Candidate_Group", "Catalyst_Quality", "Regime_Alignment", "Signal_Classification", "Opening_Stance", "Decision", "Entry_Trigger", "Stop_Loss", "Target", "RR", "Reason"]
        linked_df = attach_greyoak_links(df, symbol_col="Stock")
        with bucket_tabs[0]:
            st.info(
                "**Common Sense Alpha Hunter ('No Risk, No Return' with Defined Invalidation):** "
                "Combines IBI Stealth Footprints, Live GreyOak Unusual Volume, Red-Tape RS Leaders, and Asymmetric Catalyst R:R setups."
            )
            go_cached = fetch_greyoak_unusual_volume(enable_live=False)
            nifty_bm = next((b for b in mr.get("benchmarks", []) if b.get("name") == "NIFTY 50"), {})
            hunts = hunt_best_daily_stocks(
                footprints=footprints,
                decisions_df=df,
                greyoak_items=go_cached.get("items", []),
                nifty_1d_pct=nifty_bm.get("change_1d_pct"),
            )
            if hunts:
                hunt_df = pd.DataFrame(
                    [
                        {
                            "Rank": h.rank,
                            "Symbol": h.symbol,
                            "GreyOak": h.greyoak_url,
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
                    column_config={"GreyOak": greyoak_link_column("GreyOak Details")},
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.warning("No high-asymmetry hunt setups qualified today. Refresh live feed or inspect Early Accumulation.")
        with bucket_tabs[1]:
            st.dataframe(linked_df[cols], column_config={"GreyOak": greyoak_link_column("GreyOak")}, width="stretch", hide_index=True)
        with bucket_tabs[2]:
            st.dataframe(linked_df[linked_df["Signal_Classification"] == "EARLY ACCUMULATION"][cols], column_config={"GreyOak": greyoak_link_column("GreyOak")}, width="stretch", hide_index=True)
        with bucket_tabs[3]:
            st.dataframe(linked_df[linked_df["Signal_Classification"].isin(["PRE-CATALYST WATCH", "POSSIBLE ABSORPTION"])][cols], column_config={"GreyOak": greyoak_link_column("GreyOak")}, width="stretch", hide_index=True)
        with bucket_tabs[4]:
            st.dataframe(linked_df[linked_df["Signal_Classification"] == "CONFIRMED MOMENTUM"][cols], column_config={"GreyOak": greyoak_link_column("GreyOak")}, width="stretch", hide_index=True)
        with bucket_tabs[5]:
            st.dataframe(linked_df[linked_df["Signal_Classification"] == "LATE DISCOVERY"][cols], column_config={"GreyOak": greyoak_link_column("GreyOak")}, width="stretch", hide_index=True)
        with bucket_tabs[6]:
            st.dataframe(linked_df[linked_df["Signal_Classification"].isin(["POST-REACTION / FADING", "DISTRIBUTION WARNING"])][cols], column_config={"GreyOak": greyoak_link_column("GreyOak")}, width="stretch", hide_index=True)
        with bucket_tabs[7]:
            if briefing_data:
                ibi_md = LATEST_IBI_MD.read_text(encoding="utf-8") if LATEST_IBI_MD.exists() else build_ibi_briefing_from_dict(briefing_data, df)
                st.download_button(
                    "Download 6-Step IBI Briefing (.md)",
                    data=ibi_md,
                    file_name=f"ibi_briefing_{mr.get('latest_nse_trade_date', 'latest')}.md",
                    mime="text/markdown",
                )
                st.markdown(ibi_md)
            else:
                st.info("Run the workflow to generate the 6-Step IBI Briefing.")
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
