"""Tests for Prudhvi Reddy – Common Sense Strategy (Causal Hierarchy & Investigation Framework)."""

from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import settings
from reports.report_generator import DailyBriefing, ReportGenerator
from stage1_discovery import (
    ReactionStatus,
    RegimeGateStatus,
    RegimeLabel,
    SignalClassification,
    analyze_bulk_block_deals,
    analyze_stock_footprint,
    assess_macro_regime,
    classify_contract_type,
    evaluate_catalyst_quality,
    map_news_article_to_symbols,
    parse_participant_oi_csv,
    resolve_cap_tier,
    scan_pre_news_anomalies,
    scan_universe_footprints,
)
from stage1_discovery.bse_nse_filings import _format_filing_headline
from stage2_confirmation import analyze_intraday_vwap, evaluate_market_confirmation
from stage3_decision import (
    PriorHypothesis,
    build_trade_plan,
    evaluate_and_rank_candidates,
    evaluate_follow_through,
    evaluate_investigation_checklist,
    reassess_prior_hypotheses,
)


def _make_daily(closes: np.ndarray, volumes: np.ndarray, end_date: str = "2026-12-16") -> pd.DataFrame:
    dates = pd.bdate_range(end=end_date, periods=len(closes))
    opens = np.roll(closes, 1)
    opens[0] = closes[0] * 0.998
    highs = np.maximum(opens, closes) * 1.008
    lows = np.minimum(opens, closes) * 0.993
    return pd.DataFrame(
        {
            "Open": np.round(opens, 2),
            "High": np.round(highs, 2),
            "Low": np.round(lows, 2),
            "Close": np.round(closes, 2),
            "Volume": volumes.astype(int),
        },
        index=dates,
    )


def _make_intraday(base_open: float, closes: np.ndarray, volumes: np.ndarray, session_date: str = "2026-12-16") -> pd.DataFrame:
    times = pd.date_range(f"{session_date} 09:15:00", periods=len(closes), freq="5min")
    opens = np.roll(closes, 1)
    opens[0] = base_open
    highs = np.maximum(opens, closes) * 1.0025
    lows = np.minimum(opens, closes) * 0.9975
    return pd.DataFrame(
        {
            "Open": np.round(opens, 2),
            "High": np.round(highs, 2),
            "Low": np.round(lows, 2),
            "Close": np.round(closes, 2),
            "Volume": volumes.astype(int),
        },
        index=times,
    )


def test_cap_tier_resolution_never_mislabels_large_caps_as_small():
    assert resolve_cap_tier(None, symbol="TCS") == "LARGE"
    assert resolve_cap_tier(None, symbol="INFY") == "LARGE"
    assert resolve_cap_tier(None, symbol="HCLTECH") == "LARGE"
    assert resolve_cap_tier(None, symbol="SUNPHARMA") == "LARGE"
    assert resolve_cap_tier(None, symbol="LT") == "LARGE"
    assert resolve_cap_tier(None, symbol="SIEMENS") == "LARGE"
    assert resolve_cap_tier(None, symbol="UNKNOWNXYZ") == "UNVERIFIED"
    assert resolve_cap_tier(215000.0) == "LARGE"
    assert resolve_cap_tier(12000.0) == "MID"
    assert resolve_cap_tier(2500.0) == "SMALL"


def test_news_to_stock_mapping_does_not_spill_over_to_unrelated_stocks():
    title = "₹1 lakh invested in this pharma stock at the start of 2026 would be worth over ₹2 lakh today"
    link = "https://www.livemint.com/market/stock-market-news/divis-laboratories-rs-1-lakh-invested-in-this-pharma-major-11797431727168.html"
    syms, _, is_thematic, _ = map_news_article_to_symbols(title=title, description="", link=link)

    assert syms == ["DIVISLAB"]
    assert is_thematic is False
    for wrong_sym in ("TCS", "INFY", "HCLTECH", "CIPLA", "DRREDDY", "SUNPHARMA"):
        assert wrong_sym not in syms


def test_word_boundary_contract_type_and_filing_descriptions():
    # "amount" must NOT match "mou"
    ct = classify_contract_type("Board Meeting (Alteration of date of payment of interest or redemption amount)", "corporate_actions", True)
    assert ct != "LOI / L1 / MoU (Contingent)"

    desc_relaxo = _format_filing_headline(
        "General Updates",
        "Relaxo Footwears Limited has informed the Exchange about General Update",
        "https://nsearchives.nseindia.com/corporate/RELAXO_16122026210128_Relaxo_Disclosure_Signing.pdf",
    )
    assert "Relaxo Disclosure Signing" in desc_relaxo

    desc_greaves = _format_filing_headline(
        "General Updates",
        "Disclosure under Regulation 30 of SEBI (Listing Obligations and Disclosure Requirements) Regulations, 2015",
        "https://nsearchives.nseindia.com/corporate/GREAVESCOT_16122026210916_GCL_WOSinvestmentsd.pdf",
    )
    assert "WOSinvestmentsd" in desc_greaves or "WOS" in desc_greaves


def test_7_investigation_areas_and_regime_gated_workflow():
    n = 210
    bel_c = np.concatenate([np.linspace(280, 296, n - 5), np.array([295.0, 296.5, 297.0, 298.5, 306.0])])
    bel_v = np.concatenate([np.full(n - 1, 8_500_000), np.array([18_200_000])])
    bel_daily = _make_daily(bel_c, bel_v)
    bel_daily.iloc[-1, bel_daily.columns.get_loc("High")] = 306.8
    bel_daily.iloc[-1, bel_daily.columns.get_loc("Low")] = 299.0
    bel_intra = _make_intraday(300.0, np.linspace(300.5, 306.0, 18), np.linspace(900_000, 1_100_000, 18))

    nifty_df = _make_daily(np.linspace(24000, 24650, n), np.full(n, 250_000_000))
    infra_df = _make_daily(np.linspace(8600, 8980, n), np.full(n, 40_000_000))
    indices = {"NIFTY 50": nifty_df, "NIFTY INFRA": infra_df}

    ev = {
        "symbol": "BEL",
        "category": "company_orders",
        "headline": "Bharat Electronics bags Rs 1,850 Cr defence radar purchase order from Ministry of Defence",
        "broadcast_time": "2026-12-16T08:40:00+05:30",
        "polled_time": "2026-12-16T08:45:00+05:30",
        "verified_exchange_filing": True,
        "source": "NSE Announcement",
        "source_url": "https://nsearchives.nseindia.com/corporate/bel_order.pdf",
        "order_value_cr": 1850.0,
        "is_recurring": True,
        "sentiment": "positive",
    }
    flows = {
        "fii_net_cr": 1068.0,
        "dii_net_cr": -450.0,
        "bulk_deals": [{"symbol": "BEL", "client_name": "Fund A", "buy_sell": "BUY", "qty": 1_200_000, "price": 301.0}],
        "block_deals": [],
    }
    funds = {"market_cap_cr": 215000.0, "promoter_pledge_pct": 0.0}

    mr = assess_macro_regime(indices=indices, flows=flows, session_type="intraday")
    cat = evaluate_catalyst_quality(ev, bel_daily, funds, delivery_pct=58.2)
    conf = evaluate_market_confirmation("BEL", bel_daily, bel_intra, cat, indices, flows, 58.2, macro_regime=mr, session_type="intraday")
    plan = build_trade_plan(bel_daily, cat, conf)
    inv = evaluate_investigation_checklist(bel_daily, cat, conf, plan, funds, flows)

    assert len(inv.items) == 51
    assert not hasattr(inv, "weighted_score_pct")
    assert cat.cap_tier == "LARGE"
    assert cat.contract_type == "Purchase / Work Order (Executable)"
    b_items = {it.q_id: it for it in inv.items if it.area.startswith("B.")}
    assert b_items["B1"].evidence_type == "Confirmed Fact"
    assert b_items["B7"].evidence_type == "Indirect Indicator"

    decisions = evaluate_and_rank_candidates([(cat, conf, plan, inv)], cfg=settings, macro_regime=mr)
    assert decisions[0].decision == "BUY"


def test_tightened_early_accumulation_and_200dma_filter():
    n = 210
    nifty_df = _make_daily(np.full(n, 25000.0), np.full(n, 1e8))

    # 1. Valid EARLY ACCUMULATION: consecutive rising volume, controlled +2.5% 3D return, delivery 62%, <= +6% above 200 DMA
    good_c = np.concatenate([np.full(n - 3, 100.0), np.array([100.6, 101.4, 102.5])])
    good_v = np.concatenate([np.full(n - 3, 1_000_000), np.array([1_300_000, 1_750_000, 2_300_000])])
    good_df = _make_daily(good_c, good_v)
    fp_good = analyze_stock_footprint("GOODCO", good_df, {"NIFTY 50": nifty_df}, delivery_info={"delivery_pct": 62.0, "date": "2026-12-16"}, fundamentals={"market_cap_cr": 12000.0})
    assert fp_good.classification == SignalClassification.EARLY_ACCUMULATION

    # 2. Low delivery (16% vs 55% Mid threshold) -> must NOT be EARLY ACCUMULATION
    fp_low_deliv = analyze_stock_footprint("LOWDEL", good_df, {"NIFTY 50": nifty_df}, delivery_info={"delivery_pct": 16.0, "date": "2026-12-16"}, fundamentals={"market_cap_cr": 12000.0})
    assert fp_low_deliv.classification != SignalClassification.EARLY_ACCUMULATION

    # 3. Extended > +6% above 200 DMA -> must NOT be EARLY ACCUMULATION
    ext_c = np.concatenate([np.full(n - 10, 100.0), np.full(7, 112.0), np.array([112.5, 113.2, 114.0])])
    ext_df = _make_daily(ext_c, good_v)
    fp_ext = analyze_stock_footprint("EXTCO", ext_df, {"NIFTY 50": nifty_df}, delivery_info={"delivery_pct": 62.0, "date": "2026-12-16"}, fundamentals={"market_cap_cr": 25000.0})
    assert fp_ext.dist_200dma_pct > 6.0
    assert fp_ext.classification != SignalClassification.EARLY_ACCUMULATION

    # 4. Pre-news scanner respects strict rules
    alerts = scan_pre_news_anomalies(
        daily_map={"GOODCO": good_df, "LOWDEL": good_df},
        existing_symbols=set(),
        delivery_map={"GOODCO": 62.0, "LOWDEL": 16.0},
        cap_tier_by_symbol={"GOODCO": "MID", "LOWDEL": "MID"},
    )
    assert [a["symbol"] for a in alerts] == ["GOODCO"]


def test_shock_dislocation_regime_gate_and_lift_conditions():
    n = 210
    nifty_df = _make_daily(np.concatenate([np.full(n - 2, 26000.0), np.array([25899.8, 25666.7])]), np.full(n, 2e8))
    it_df = _make_daily(np.concatenate([np.full(n - 1, 42000.0), np.array([40861.0])]), np.full(n, 5e7))
    psu_df = _make_daily(np.concatenate([np.full(n - 1, 7000.0), np.array([6737.0])]), np.full(n, 5e7))
    auto_df = _make_daily(np.concatenate([np.full(n - 1, 24000.0), np.array([23695.0])]), np.full(n, 5e7))
    energy_df = _make_daily(np.concatenate([np.full(n - 1, 38000.0), np.array([37813.0])]), np.full(n, 5e7))
    fmcg_df = _make_daily(np.concatenate([np.full(n - 1, 55000.0), np.array([55154.0])]), np.full(n, 5e7))

    indices = {
        "NIFTY 50": nifty_df,
        "NIFTY IT": it_df,
        "NIFTY PSU BANK": psu_df,
        "NIFTY AUTO": auto_df,
        "NIFTY ENERGY": energy_df,
        "NIFTY FMCG": fmcg_df,
    }
    mr = assess_macro_regime(indices=indices, flows={"fii_net_cr": 1984.41, "dii_net_cr": -426.36}, session_type="post_close")
    assert mr.regime_label == RegimeLabel.SHOCK_DISLOCATION
    assert mr.regime_gate_status == RegimeGateStatus.SUSPENDED
    assert any("200 DMA" in cond for cond in mr.gate_lift_conditions)
    assert any("50%" in cond for cond in mr.gate_lift_conditions)
    assert any("3 consecutive sessions" in cond for cond in mr.gate_lift_conditions)

    # Render full briefing markdown and check sections + lift criteria
    stk_df = _make_daily(np.concatenate([np.full(n - 1, 200.0), np.array([202.0])]), np.concatenate([np.full(n - 1, 1_000_000), np.array([2_100_000])]))
    cov, fps = scan_universe_footprints({"RELAXO": stk_df}, indices, delivery_map={"RELAXO": {"delivery_pct": 60.0, "date": "2026-12-16"}})
    priors = [PriorHypothesis(symbol="RELAXO", signal_date="2026-12-15", original_classification="POSSIBLE ABSORPTION", original_evidence="75% delivery")]
    reassessed = reassess_prior_hypotheses(priors, mr, {"RELAXO": stk_df}, {fp.symbol: fp for fp in fps})
    assert reassessed[0].status == "REGIME-INVALIDATED / REASSESS"

    briefing = DailyBriefing(
        briefing_date=mr.latest_nse_trade_date,
        macro_regime=mr,
        flows={"cash_trade_date": "2026-12-16", "fii_net_cr": 1984.41, "dii_net_cr": -426.36, "combined_net_cr": 1558.05},
        coverage=cov,
        footprints=fps,
        decisions=[],
        reassessed_hypotheses=reassessed,
        follow_through=evaluate_follow_through(priors, {"RELAXO": stk_df}),
    )
    md = ReportGenerator.generate_daily_briefing_markdown(briefing)
    assert "**What Would Lift the Regime Gate:**" in md
    assert "## 1. Regime First: What Changed Overnight and Why It Matters" in md
    assert "## 10. Final Assessment & Key Limitations" in md


def test_non_fabrication_of_vwap_in_pre_open_or_missing_intraday():
    daily = _make_daily(np.linspace(100, 110, 30), np.full(30, 1_000_000))
    intra = _make_intraday(109.0, np.linspace(109.0, 110.5, 10), np.full(10, 100_000))

    pre_open_vwap = analyze_intraday_vwap(daily, intra, session_type="pre_open")
    assert pre_open_vwap.has_intraday is False
    assert pre_open_vwap.vwap is None
    assert pre_open_vwap.confirmation_deferred is True

    missing_vwap = analyze_intraday_vwap(daily, None, session_type="intraday")
    assert missing_vwap.has_intraday is False
    assert missing_vwap.vwap is None
    assert missing_vwap.confirmation_deferred is True


def test_matched_bulk_deals_and_participant_oi_csv_parsing():
    bulk = [
        {"symbol": "SWIGGY", "client_name": "Graviton Research Capital LLP", "buy_sell": "BUY", "qty": 18021720, "price": 212.21, "trade_date": "2026-12-16"},
        {"symbol": "SWIGGY", "client_name": "Graviton Research Capital LLP", "buy_sell": "SELL", "qty": 18001117, "price": 212.37, "trade_date": "2026-12-16"},
        {"symbol": "BEL", "client_name": "Domestic MF", "buy_sell": "BUY", "qty": 1200000, "price": 301.0, "trade_date": "2026-12-16"},
    ]
    analyzed = analyze_bulk_block_deals(bulk, [])
    by_sym = {a["symbol"]: a for a in analyzed}
    assert by_sym["SWIGGY"]["classification"] == "MATCHED_TWO_SIDED"
    assert by_sym["BEL"]["classification"] == "ONE_SIDED_BUY"

    sample_csv = (
        "Participant Wise Open Interest (no. of contracts) as on 16-12-2026\n"
        "Client Type,Future Index Long,Future Index Short,Future Stock Long,Future Stock Short,"
        "Option Index Call Long,Option Index Call Short,Option Index Put Long,Option Index Put Short,"
        "Option Stock Call Long,Option Stock Call Short,Option Stock Put Long,Option Stock Put Short,Total Long Contracts,Total Short Contracts\n"
        "FII,44675,140428,3457100,2735331,10000,202456,310000,13355,10000,199183,120000,14332,3951775,3299629\n"
    )
    oi = parse_participant_oi_csv(sample_csv, trade_date="2026-12-16")
    assert oi["index_futures"]["FII"]["net"] == -95753
    assert oi["stock_futures"]["FII"]["net"] == 721769


def test_streamlit_8_section_investigation_dashboard_renders():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=15)
    at.run()
    assert not at.exception
    assert len(at.metric) == 4
    assert len(at.sidebar.radio[0].options) == 8
