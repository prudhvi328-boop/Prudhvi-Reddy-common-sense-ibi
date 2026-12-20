"""Additive tests for the 6-Step IBI Briefing and GreyOak Market Movers UI."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from config.settings import BRIEFING_JSON_PATH, DATA_DIR
from reports.ibi_briefing import build_ibi_briefing_from_dict
from stage1_discovery.greyoak_movers import GreyOakMoverItem, greyoak_stock_url, parse_greyoak_movers_html
from stage3_decision.alpha_hunter import hunt_best_daily_stocks
from ui_greyoak import (
    columns_for_view,
    compute_mover_counts,
    filter_movers_dataframe,
)


def test_6_step_ibi_briefing_sections_present():
    sample = {
        "briefing_date": "2026-12-17",
        "macro_regime": {
            "regime_label": "SELECTIVE / MIXED",
            "regime_gate_status": "SELECTIVE",
            "session_type": "post_close",
            "latest_nse_trade_date": "2026-12-17",
            "report_timestamp": "2026-12-17 15:45 IST",
            "confidence": "High",
            "india_vix_display": "14.74",
            "benchmarks": [{"name": "NIFTY 50", "close": 25529.6, "change_1d_pct": -0.53, "ret_5d_pct": -0.74, "source": "NSE"}],
            "sector_performance": [{"name": "NIFTY IT", "change_1d_pct": 1.1, "ret_5d_pct": 2.4}],
            "institutional_posture_summary": "FII net buyers in cash, cautious on index futures.",
            "gate_reason": "Selective regime.",
            "gate_lift_conditions": ["Broaden >60% advancing sectors"],
        },
        "flows": {
            "cash_trade_date": "16-Dec-2026",
            "cash_data_status": "Provisional (NSE)",
            "fii_gross_buy_cr": 15000.0,
            "fii_gross_sell_cr": 13000.0,
            "fii_net_cr": 2000.0,
            "dii_gross_buy_cr": 16000.0,
            "dii_gross_sell_cr": 16400.0,
            "dii_net_cr": -400.0,
            "combined_net_cr": 1600.0,
        },
        "coverage": {
            "universe_name": "Broad NSE",
            "total_scanned": 94,
            "total_targeted": 100,
            "excluded_count": 6,
            "is_full_universe_scan": False,
            "latest_price_date": "2026-12-17",
            "latest_delivery_date": "2026-12-16",
            "delivery_stale_sessions": 1,
        },
        "footprints": [
            {
                "symbol": "DATAPATTNS",
                "cap_tier": "MID",
                "sector_name": "NIFTY INFRA",
                "classification": "EARLY ACCUMULATION",
                "evidence_quality": "High",
                "latest_price": 2410.0,
                "ret_1d_pct": 1.8,
                "ret_3d_pct": 3.4,
                "ret_5d_pct": 4.9,
                "vol_ratio_1d": 2.35,
                "participation_tier": "2x+",
                "delivery_pct": 64.5,
                "rs_nifty_5d": 5.6,
                "rs_sector_5d": 3.2,
                "absorption_hypothesis": False,
                "first_volume_signal_date": "2026-12-15",
                "first_delivery_signal_date": "2026-12-15",
                "first_news_date": "2026-12-17",
                "participation_preceded_news": True,
                "move_since_first_signal_pct": 3.4,
                "dist_200dma_pct": 4.1,
                "supporting_evidence": ["2.35x volume", "64.5% delivery"],
                "contradicting_evidence": ["Selective market regime"],
                "invalidation_condition": "Close below 20D support",
            }
        ],
    }
    decisions_df = pd.DataFrame(
        [
            {
                "Stock": "DATAPATTNS",
                "Cap_Tier": "MID",
                "Catalyst_Quality": "HIGH",
                "Regime_Alignment": "SUPPORTIVE",
                "Signal_Classification": "EARLY ACCUMULATION",
                "Opening_Stance": "WATCH",
                "Decision": "WATCH",
                "Source_Type": "NSE Corporate Filing",
                "Verification": "Verified",
                "Catalyst_Description": "Defence radar subsystem order",
                "Pre_5D_Ret": 4.9,
                "Pre_5D_Vol": 1.9,
                "Reaction status": "EARLY",
                "Entry_Trigger": 2425.0,
                "Stop_Loss": 2320.0,
                "Target": 2635.0,
                "RR": 2.0,
                "Reason": "Strong participation before contract disclosure",
            }
        ]
    )
    md = build_ibi_briefing_from_dict(sample, decisions_df)
    for heading in (
        "## STEP 1 — MACRO & MARKET REGIME",
        "## STEP 2 — SECTOR INTELLIGENCE",
        "## STEP 3 — IBI DETECTION ENGINE",
        "## STEP 4 — NEWS & CATALYST INVESTIGATION",
        "## STEP 5 — COMMON SENSE VALIDATION",
        "## STEP 6 — PRIORITY WATCHLIST",
        "### Early Accumulation (1)",
        "### Strongest Research Candidates",
        "### Next-Session Research Watchlist",
        "### Top 5 to Investigate Further",
        "### Execution Limitations & Non-Negotiable Principles",
        "[DATAPATTNS](https://www.screener.in/company/DATAPATTNS/consolidated/)",
        "[GoChart](https://gocharting.com/terminal?ticker=NSE:DATAPATTNS)",
        "[NSE](https://www.nseindia.com/get-quotes/equity?symbol=DATAPATTNS)",
    ):
        assert heading in md
    # Verify every Markdown table row in STEP 3 has exact expected column pipe count (no shifted cells)
    step3_rows = [ln for ln in md.splitlines() if "DATAPATTNS" in ln and ln.startswith("|")]
    assert step3_rows and step3_rows[0].count("|") == 12


def test_greyoak_unusual_volume_parser_and_alpha_hunter():
    sample_html = """
    <table><tbody>
      <tr>
        <td><a href="/stocks/INOXINDIA">INOXINDIA Inox India</a></td>
        <td>₹1,140.50</td><td>+4.80%</td><td>12.5 L</td><td>3.85 ×</td><td>New</td><td></td><td>Capital Goods</td>
      </tr>
      <tr>
        <td><a href="/stocks/DHARAN-BZ">DHARAN-BZ DHARAN INFRA</a></td>
        <td>₹0.0700</td><td>+16.67%</td><td>5.36 Cr</td><td>1.20 ×</td><td>New</td><td></td><td>Real Estate</td>
      </tr>
    </tbody></table>
    """
    items = parse_greyoak_movers_html(sample_html)
    assert len(items) == 2
    assert items[0].symbol == "INOXINDIA"
    assert items[0].is_quality_eligible is True
    assert items[0].greyoak_url == greyoak_stock_url("INOXINDIA")
    assert items[1].is_quality_eligible is False

    fps = [
        {
            "symbol": "BEL",
            "cap_tier": "LARGE",
            "sector_name": "NIFTY INFRA",
            "classification": "EARLY ACCUMULATION",
            "latest_price": 310.0,
            "ret_1d_pct": 1.6,
            "ret_3d_pct": 3.2,
            "ret_5d_pct": 4.8,
            "vol_ratio_1d": 2.1,
            "delivery_pct": 63.0,
            "rs_nifty_5d": 5.5,
            "dist_200dma_pct": 4.0,
            "close_location_in_range": 0.72,
            "participation_preceded_news": True,
        },
        {
            "symbol": "BADCO",
            "cap_tier": "MID",
            "sector_name": "NIFTY IT",
            "classification": "DISTRIBUTION WARNING",
            "latest_price": 450.0,
            "ret_1d_pct": -3.2,
            "vol_ratio_1d": 2.9,
        },
    ]
    hunts = hunt_best_daily_stocks(fps, greyoak_items=items, nifty_1d_pct=-0.5)
    syms = [h.symbol for h in hunts]
    assert "BEL" in syms
    assert "INOXINDIA" in syms
    assert "DHARAN-BZ" not in syms
    assert "BADCO" not in syms
    assert all(h.greyoak_url.startswith("https://greyoakcapital.com/stocks/") for h in hunts)


def test_greyoak_movers_filters_and_views():
    fp_df = pd.DataFrame(
        [
            {"symbol": "BEL", "cap_tier": "LARGE", "sector_name": "NIFTY INFRA", "latest_price": 310.0, "ret_1d_pct": 2.5, "ret_3d_pct": 4.0, "ret_5d_pct": 5.5, "ret_10d_pct": 8.0, "vol_ratio_1d": 2.4, "gap_pct": 1.2, "resistance_20d": 312.0, "delivery_pct": 61.0, "rs_nifty_5d": 6.0, "rs_sector_5d": 3.0, "classification": "EARLY ACCUMULATION", "evidence_quality": "High"},
            {"symbol": "CIPLA", "cap_tier": "LARGE", "sector_name": "NIFTY PHARMA", "latest_price": 1520.0, "ret_1d_pct": -1.8, "ret_3d_pct": -2.1, "ret_5d_pct": -3.0, "ret_10d_pct": -1.0, "vol_ratio_1d": 2.1, "gap_pct": -0.4, "resistance_20d": 1600.0, "delivery_pct": 38.0, "rs_nifty_5d": -2.3, "rs_sector_5d": -1.5, "classification": "DISTRIBUTION WARNING", "evidence_quality": "Moderate"},
            {"symbol": "KPITTECH", "cap_tier": "MID", "sector_name": "NIFTY IT", "latest_price": 1410.0, "ret_1d_pct": 0.4, "ret_3d_pct": 1.0, "ret_5d_pct": 2.2, "ret_10d_pct": 4.0, "vol_ratio_1d": 1.6, "gap_pct": 0.2, "resistance_20d": 1420.0, "delivery_pct": 67.0, "rs_nifty_5d": 2.9, "rs_sector_5d": 1.1, "classification": "POSSIBLE ABSORPTION", "evidence_quality": "Moderate"},
        ]
    )
    counts = compute_mover_counts(fp_df)
    assert counts["Early Accumulation"] == 1
    assert counts["Distribution Warning"] == 1
    assert counts["Unusual Volume (2x+)"] == 2
    assert counts["Top Gainers"] == 2
    assert counts["Top Losers"] == 1
    assert counts["Gap Up (>1%)"] == 1

    mid_only = filter_movers_dataframe(fp_df, mode="All IBI Signals", universe="Mid caps")
    assert mid_only["symbol"].tolist() == ["KPITTECH"]
    assert "delivery_pct" in columns_for_view(fp_df, "Activity & Delivery")


def test_dashboard_greyoak_sections_render_cleanly():
    from streamlit.testing.v1 import AppTest

    root = Path(__file__).resolve().parent.parent
    at = AppTest.from_file(str(root / "dashboard.py"), default_timeout=20)
    at.run()
    assert not at.exception
    assert len(at.metric) == 4
    assert len(at.sidebar.radio[0].options) == 8

    # Switch to Section 2, Section 4 (Market Movers & Unusual Vol), and Section 7 (Alpha Hunt & 6-Step Briefing)
    at.sidebar.radio[0].set_value("2. Intelligence & Catalysts").run()
    assert not at.exception
    at.sidebar.radio[0].set_value("4. Early Accumulation & Delivery").run()
    assert not at.exception
    at.sidebar.radio[0].set_value("6. Intraday VWAP & Open Checks").run()
    assert not at.exception
    at.sidebar.radio[0].set_value("7. Opening Watchlist & Decisions").run()
    assert not at.exception


def test_gocharting_floor_pivots_and_figure():
    import numpy as np
    from ui_greyoak import build_gocharting_pivot_figure, compute_floor_pivots

    dates = pd.bdate_range("2026-12-01", periods=10)
    df = pd.DataFrame(
        {
            "Open": np.full(10, 540.0),
            "High": np.concatenate([np.full(8, 550.0), [572.0, 580.0]]),
            "Low": np.concatenate([np.full(8, 520.0), [530.0, 570.0]]),
            "Close": np.concatenate([np.full(8, 535.0), [559.0, 576.7]]),
            "Volume": np.full(10, 430_000),
        },
        index=dates,
    )
    pivs = compute_floor_pivots(df, pivot_tf="Daily")
    assert pivs
    last_piv = pivs[-1]
    assert last_piv["P"] == 553.67
    assert last_piv["R1"] == 577.33
    assert last_piv["S1"] == 535.33

    fig = build_gocharting_pivot_figure("HONASA", df, pivot_tf="Daily")
    assert len(fig.data) == 2
    assert len(fig.layout.shapes) >= 7


def test_ibi_briefing_pdf_renders_valid_pdf_bytes(tmp_path):
    from reports.ibi_pdf import render_ibi_briefing_pdf_bytes, write_ibi_briefing_pdf

    sample_md = (
        "# Comprehensive Indian Equity News — 2026-12-19\n\n"
        "## STEP 1 — MACRO & MARKET REGIME\n\n"
        "NIFTY 50 at ₹25,660 (+0.03%) · Selective regime.\n\n"
        "| Stock | Cap | 1D % | Vol vs 20D | Delivery % | Classification |\n"
        "|---|---|---:|---:|---:|---|\n"
        "| [TRENT](https://www.screener.in/company/TRENT/consolidated/) ([GoChart](https://gocharting.com/terminal?ticker=NSE:TRENT) · [NSE](https://www.nseindia.com/get-quotes/equity?symbol=TRENT)) | LARGE | -0.78% | 21.96x | 89.4% | **PRE-CATALYST WATCH** |\n\n"
        "> Research & paper-first only.\n"
    )
    pdf_bytes = render_ibi_briefing_pdf_bytes(sample_md)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1500

    out_pdf = write_ibi_briefing_pdf(sample_md, tmp_path / "briefing.pdf")
    assert out_pdf.exists() and out_pdf.stat().st_size == len(pdf_bytes)


def test_ibi_briefing_html_self_contained_and_xss_safe(tmp_path):
    from reports.ibi_html import build_ibi_briefing_html, write_ibi_briefing_html

    sample_briefing = {
        "briefing_date": "2026-12-18",
        "macro_regime": {
            "regime_label": "SELECTIVE / MIXED",
            "regime_gate_status": "SELECTIVE",
            "session_type": "post_close",
            "latest_nse_trade_date": "2026-12-18",
            "report_timestamp": "2026-12-20 14:15 IST",
            "india_vix_display": "13.39",
            "nifty_vs_200dma_pct": 7.15,
            "sector_advances": 6,
            "sector_declines": 3,
            "institutional_posture_summary": "Balanced FII cash inflow with index futures hedge.",
            "benchmarks": [{"name": "NIFTY 50", "close": 25728.55, "change_1d_pct": 0.27, "ret_5d_pct": -0.75, "ret_10d_pct": 0.12}],
            "sector_performance": [{"name": "NIFTY IT", "change_1d_pct": 1.35, "ret_5d_pct": -4.38}],
        },
        "flows": {
            "cash_trade_date": "18-Dec-2026",
            "cash_data_status": "Provisional (NSE)",
            "fii_net_cr": 4126.17,
            "dii_net_cr": -150.79,
            "combined_net_cr": 3975.38,
            "derivatives_oi": {
                "index_futures": {"FII": {"net": -94945}, "DII": {"net": 16998}},
                "stock_futures": {"FII": {"net": 722782}, "DII": {"net": -4113831}},
            },
            "deal_analysis": [
                {
                    "symbol": "ATOMBERG",
                    "deal_type": "BULK",
                    "client_name": "FIDELITY FUNDS",
                    "classification": "ONE_SIDED_BUY",
                    "disclosed_activity": "Bought 8.1M @ 173.83",
                    "interpretation": "One-sided disclosed buy",
                    "source_url": "https://www.nseindia.com/companies-listing/corporate-filings-announcements",
                }
            ],
        },
        "coverage": {"total_scanned": 91, "total_targeted": 92, "excluded_count": 0, "delivery_stale_sessions": 0},
        "footprints": [
            {
                "symbol": "POLICYBZR",
                "cap_tier": "LARGE",
                "sector_name": "NIFTY FIN SERVICE",
                "classification": "EARLY ACCUMULATION",
                "latest_price": 1242.18,
                "ret_1d_pct": 2.49,
                "ret_5d_pct": 0.35,
                "vol_ratio_1d": 2.28,
                "delivery_pct": 52.0,
                "rs_nifty_5d": 1.10,
                "rs_sector_5d": 1.35,
                "supporting_evidence": ["3-session volume buildup"],
                "contradicting_evidence": ["Check <script>alert(1)</script> breakout"],
            }
        ],
    }
    decisions_df = pd.DataFrame(
        [
            {
                "Rank": 1,
                "Stock": "POLICYBZR",
                "Cap_Tier": "LARGE",
                "Catalyst": "Pre News Activity",
                "Catalyst_Description": "Stealth 3D buildup </script><script>alert(1)</script>",
                "Source_Type": "Pre-News Activity Scan",
                "Verification": "UNVERIFIED",
                "Reaction status": "EARLY DISCOVERY",
                "Signal_Classification": "EARLY ACCUMULATION",
                "Decision": "WATCH",
                "Entry_Trigger": 1242.18,
                "Max_Entry": 1260.81,
                "Stop_Loss": 1183.12,
                "Target": 1904.90,
                "RR": 11.22,
                "Reason": "Volume step-up with 52% delivery",
                "Key_Risks": "HH/HL=False",
                "Broadcast_Time": "2026-12-20T14:07:06+05:30",
                "Source_URL": "https://www.nseindia.com/",
            }
        ]
    )
    html_out = build_ibi_briefing_html(sample_briefing, decisions_df, nse_s1_items=[])
    assert html_out.startswith("<!DOCTYPE html>")
    assert "https://gocharting.com/terminal?ticker=NSE:POLICYBZR" in html_out
    assert "https://www.screener.in/company/POLICYBZR/consolidated/" in html_out
    assert "https://www.nseindia.com/get-quotes/equity?symbol=POLICYBZR" in html_out
    # Must not contain raw unescaped </script> from embedded JSON payload
    assert "</script><script>alert(1)" not in html_out

    out_file = write_ibi_briefing_html(sample_briefing, decisions_df, tmp_path / "briefing.html", nse_s1_items=[])
    assert out_file.exists() and out_file.stat().st_size == len(html_out.encode("utf-8"))

