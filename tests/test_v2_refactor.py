"""Unit tests for Common Sense Strategy v2+ refactor requirements."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from config.settings import CAP_TIER_ORDER, DISCOVERY_HISTORY_PATH, TIER_TURNOVER_MIN_CR
from reports.ibi_html import build_ibi_briefing_html
from stage1_discovery.accumulation_detector import (
    SignalClassification,
    analyze_stock_footprint,
    interpret_price_volume_delivery,
)
from stage1_discovery.catalyst_classifier import (
    ProvenanceTier,
    detect_procedural_notice,
    evaluate_catalyst_quality,
    resolve_cap_tier,
)
from stage1_discovery.macro_regime import (
    MacroRegimeAssessment,
    RegimeGateStatus,
    RegimeLabel,
    assess_macro_regime,
    detect_market_session_state,
)
from stage2_confirmation.market_confirm import evaluate_market_confirmation
from stage3_decision.decision_engine import evaluate_and_rank_candidates
from stage3_decision.follow_through import (
    append_discovery_history,
    evaluate_discovery_rollups,
    load_discovery_history,
)
from stage3_decision.questions_engine import evaluate_investigation_checklist
from stage3_decision.trade_planner import build_trade_plan
from utils.data_fetcher import DataFetcher

IST = timezone(timedelta(hours=5, minutes=30))


def _make_df(closes: np.ndarray, vols: np.ndarray, end_date: str = "2026-12-18") -> pd.DataFrame:
    dates = pd.bdate_range(end=end_date, periods=len(closes))
    return pd.DataFrame(
        {
            "Open": closes * 0.995,
            "High": closes * 1.01,
            "Low": closes * 0.99,
            "Close": closes,
            "Volume": vols,
        },
        index=dates,
    )


def test_micro_tier_and_separated_fundamentals_metadata():
    assert CAP_TIER_ORDER == ("LARGE", "MID", "SMALL", "MICRO")
    assert TIER_TURNOVER_MIN_CR["MICRO"] < TIER_TURNOVER_MIN_CR["SMALL"]
    assert resolve_cap_tier(350.0) == "MICRO"
    assert resolve_cap_tier(2500.0) == "SMALL"
    assert resolve_cap_tier(12000.0) == "MID"
    assert resolve_cap_tier(25000.0) == "LARGE"
    assert resolve_cap_tier(None, symbol="TOTALLYUNKNOWNXYZ") == "UNVERIFIED"

    fetcher = DataFetcher()
    meta = fetcher.resolve_fundamentals(["BEL", "TOTALLYUNKNOWNXYZ"], allow_network=False)
    assert meta["BEL"]["sector"] == "NIFTY INFRA"
    assert meta["BEL"]["cap_verified"] is True
    assert "NIFTY INFRA" in meta["BEL"]["index_memberships"]
    assert meta["TOTALLYUNKNOWNXYZ"]["sector"] == "UNMAPPED / NSE CASH"
    assert meta["TOTALLYUNKNOWNXYZ"]["market_cap_tier"] == "UNVERIFIED"
    assert meta["TOTALLYUNKNOWNXYZ"]["cap_verified"] is False


def test_statutory_procedural_notice_demotion_and_uncertain_sentiment():
    n = 210
    daily = _make_df(np.full(n, 215.0), np.full(n, 500_000.0))

    # Routine NCLT newspaper publication -> procedural notice, LOW materiality, cannot improve prospects
    ev_proc = {
        "symbol": "EPL",
        "headline": "Copy of Newspaper Publication: Notice issued to the Equity Shareholders and Unsecured Creditors pursuant to NCLT",
        "category": "corporate_developments",
        "broadcast_time": "2026-12-18 16:00:00",
        "verified_exchange_filing": True,
        "sentiment": "positive",
        "source": "NSE",
        "source_url": "https://www.nseindia.com/doc.pdf",
    }
    assert detect_procedural_notice(ev_proc["headline"]) is True
    cat_proc = evaluate_catalyst_quality(ev_proc, daily, fundamentals={"market_cap_cr": 6500.0, "cap_verified": True})
    assert cat_proc.is_procedural_notice is True
    assert cat_proc.provenance_tier == ProvenanceTier.R0_FILING.value
    assert cat_proc.materiality == "LOW"
    assert cat_proc.catalyst_quality == "Low (Procedural)"
    assert cat_proc.improves_business_prospects is False

    # Uncertain sentiment must NEVER count as business-improving
    ev_unc = {
        "symbol": "TESTUNC",
        "headline": "Company clarifies market rumours on potential JV talks",
        "category": "corporate_developments",
        "broadcast_time": "2026-12-18 16:00:00",
        "verified_exchange_filing": False,
        "sentiment": "uncertain",
        "source": "Media Report",
        "source_url": "https://example.com/news",
    }
    cat_unc = evaluate_catalyst_quality(ev_unc, daily, fundamentals={"market_cap_cr": 6500.0})
    assert cat_unc.provenance_tier == ProvenanceTier.R2_CHANNEL_LEAD.value
    assert cat_unc.improves_business_prospects is False

    # PreNewsSignal branch inside evaluate_catalyst_quality must use latest_vol_ratio cleanly
    c_ramp = np.concatenate([np.full(n - 3, 200.0), np.array([201.0, 202.5, 204.5])])
    v_ramp = np.concatenate([np.full(n - 3, 500_000.0), np.array([650_000.0, 900_000.0, 1_300_000.0])])
    df_ramp = _make_df(c_ramp, v_ramp)
    ev_pre = {
        "symbol": "RAMPCO",
        "headline": "Pre-news buildup detected",
        "category": "pre_news_activity",
        "broadcast_time": "2026-12-18T15:30:00+05:30",
        "verified_exchange_filing": False,
        "sentiment": "uncertain",
        "source": "Multi-Horizon Footprint Detector",
        "source_type": "Participation Detector",
        "source_url": "",
    }
    cat_pre = evaluate_catalyst_quality(ev_pre, df_ramp, fundamentals={"market_cap_cr": 15000.0}, delivery_pct=62.0)
    assert cat_pre.pre_news_signal is not None
    assert cat_pre.materiality == "MEDIUM"


def test_unmapped_sector_fallback_pv_helper_and_dma_gate():
    n = 210
    nifty_df = _make_df(np.full(n, 25000.0), np.full(n, 1e8))

    # Price downtrend deep below 200 DMA -> raw 3D spike fails DMA gate & routes to PRE-CATALYST WATCH
    down_c = np.concatenate([np.full(n - 3, 200.0), np.array([150.0, 152.0, 154.0])])
    spike_v = np.concatenate([np.full(n - 3, 1_000_000.0), np.array([1_400_000.0, 1_900_000.0, 3_000_000.0])])
    down_df = _make_df(down_c, spike_v)

    fp = analyze_stock_footprint(
        "UNMAPPEDMICRO",
        down_df,
        {"NIFTY 50": nifty_df},
        delivery_info={"delivery_pct": 68.0, "date": "2026-12-18"},
        fundamentals={"market_cap_cr": 300.0},
    )
    assert fp.cap_tier == "MICRO"
    assert fp.sector_name == "UNMAPPED / NSE CASH"
    assert fp.dma_structure_ok is False
    assert fp.classification != SignalClassification.EARLY_ACCUMULATION
    assert fp.classification == SignalClassification.PRE_CATALYST_WATCH

    assert interpret_price_volume_delivery(-2.2, -1.5, 2.0, 40.0, 0.2, 100.0, 99.0, False)[0] == "DISTRIBUTION"
    assert interpret_price_volume_delivery(2.0, 2.0, 2.5, 18.0, 0.6, 102.0, 99.0, False)[0] == "CHURN"
    assert interpret_price_volume_delivery(0.2, 0.5, 2.2, 62.0, 0.7, 102.0, 99.0, False, has_deals=True)[0] == "TRANSFER"
    assert interpret_price_volume_delivery(0.1, 0.3, 2.1, 55.0, 0.6, 102.0, 99.0, False)[0] == "ABSORPTION"
    assert interpret_price_volume_delivery(1.4, 2.5, 1.8, 60.0, 0.75, 102.0, 99.0, True)[0] == "DEMAND"


def test_cap_priority_ranking_and_quarantine_of_procedural_late():
    n = 210
    nifty_df = _make_df(np.full(n, 25000.0), np.full(n, 1e8))
    indices = {"NIFTY 50": nifty_df}
    mr = assess_macro_regime(indices=indices, flows={"fii_net_cr": 500.0, "dii_net_cr": 300.0}, session_type="post_close")

    def _build_tuple(sym: str, mcap_cr: float, headline: str, pre_ret_override: float | None = None):
        c = np.concatenate([np.full(n - 5, 200.0), np.array([200.0, 201.0, 202.0, 203.0, 205.0])])
        if pre_ret_override is not None:
            c = np.concatenate([np.full(n - 5, 200.0), np.linspace(200.0, 200.0 * (1.0 + pre_ret_override / 100.0), 5)])
        v = np.concatenate([np.full(n - 3, 2_000_000.0), np.array([2_500_000.0, 3_000_000.0, 4_000_000.0])])
        df = _make_df(c, v)
        ev = {
            "symbol": sym,
            "headline": headline,
            "category": "corporate_developments",
            "broadcast_time": "2026-12-18 16:00:00",
            "verified_exchange_filing": True,
            "sentiment": "positive",
            "source": "NSE",
            "source_url": "https://www.nseindia.com/doc.pdf",
        }
        fund = {"market_cap_cr": mcap_cr, "cap_verified": True}
        cat = evaluate_catalyst_quality(ev, df, fundamentals=fund, delivery_pct=60.0)
        conf = evaluate_market_confirmation(sym, df, None, cat, indices, {}, 60.0, macro_regime=mr, session_type="post_close")
        plan = build_trade_plan(df, cat, conf)
        inv = evaluate_investigation_checklist(df, cat, conf, plan, fundamentals=fund)
        return (cat, conf, plan, inv)

    t_proc = _build_tuple("PROCCO", 25000.0, "Copy of Newspaper Publication: NCLT notice to shareholders")
    t_small = _build_tuple("SMALLCO", 2000.0, "Expansion of manufacturing capacity commissioned")
    t_large = _build_tuple("LARGECO", 30000.0, "Expansion of manufacturing capacity commissioned")

    decisions = evaluate_and_rank_candidates([t_proc, t_small, t_large], macro_regime=mr)
    syms = [d.symbol for d in decisions]
    assert syms.index("LARGECO") < syms.index("SMALLCO")
    assert syms.index("SMALLCO") < syms.index("PROCCO")
    by_sym = {d.symbol: d for d in decisions}
    assert by_sym["PROCCO"].research_stage == "PROCEDURAL_FILING"
    assert by_sym["PROCCO"].execution_stance == "DEFER_WAIT"


def test_weekend_and_closed_session_detection_and_append_only_discovery_history(tmp_path):
    # Saturday afternoon IST -> WEEKEND
    sat = datetime(2026, 12, 19, 12, 30, tzinfo=IST)
    st_sat, sess_sat = detect_market_session_state(latest_nse_trade_date="2026-12-18", now_ist=sat)
    assert st_sat == "WEEKEND"
    assert sess_sat == "weekend"

    # Monday 11:00 IST with 5-day stale date -> CLOSED
    mon = datetime(2026, 12, 21, 11, 0, tzinfo=IST)
    st_hol, sess_hol = detect_market_session_state(latest_nse_trade_date="2026-12-15", now_ist=mon)
    assert st_hol == "CLOSED"
    assert sess_hol == "closed"

    # Append-only discovery history preserves multi-run snapshots and computes rollups
    n = 40
    nifty_df = _make_df(np.full(n, 25000.0), np.full(n, 1e8), end_date="2026-12-18")
    stk_c = np.concatenate([np.full(30, 100.0), np.linspace(101.0, 112.0, 10)])
    stk_v = np.concatenate([np.full(37, 1_000_000.0), np.array([1_500_000.0, 2_000_000.0, 2_600_000.0])])
    stk_df = _make_df(stk_c, stk_v, end_date="2026-12-18")

    fp = analyze_stock_footprint("HISTCO", stk_df, {"NIFTY 50": nifty_df}, delivery_info={"delivery_pct": 65.0, "date": "2026-12-18"}, fundamentals={"market_cap_cr": 15000.0})
    hist_file = tmp_path / "discovery_history.jsonl"
    assert DISCOVERY_HISTORY_PATH.name == "discovery_history.jsonl"

    c1 = append_discovery_history([fp], trade_date="2026-12-18", run_id="run1", path=hist_file)
    c2 = append_discovery_history([fp], trade_date="2026-12-18", run_id="run2", path=hist_file)
    if c1 > 0:
        loaded = load_discovery_history(hist_file)
        assert len(loaded) == c1 + c2
        rollups = evaluate_discovery_rollups(loaded, {"HISTCO": stk_df})
        assert rollups and hasattr(rollups[0], "ret_2d_pct")


def test_ibi_html_weekend_badge_and_empty_spotlight_slots():
    briefing = {
        "briefing_date": "2026-12-18",
        "data_as_of": "2026-12-18",
        "generated_at": "2026-12-20 15:00 IST",
        "market_session_state": "WEEKEND",
        "macro_regime": {
            "regime_label": "SELECTIVE / MIXED",
            "regime_gate_status": "SELECTIVE",
            "session_type": "weekend",
            "latest_nse_trade_date": "2026-12-18",
        },
        "flows": {"cash_trade_date": "18-Dec-2026"},
        "coverage": {"total_scanned": 1, "total_targeted": 1, "excluded_count": 0},
        "footprints": [],
    }
    # Only a LATE DISCOVERY candidate -> Spotlight early slots must remain EMPTY (not backfilled)
    decisions_df = pd.DataFrame(
        [
            {
                "Rank": 1,
                "Stock": "LATEONLY",
                "Cap_Tier": "LARGE",
                "Cap_Verified": True,
                "Catalyst": "Late spike",
                "Signal_Classification": "LATE DISCOVERY",
                "Research_Stage": "LATE_MOMENTUM",
                "Decision": "WATCH",
                "Execution_Stance": "INVESTIGATE_EARLY",
                "Provenance_Tier": "R3_FOOTPRINT_ONLY",
                "Materiality": "LOW",
                "Procedural_Notice": False,
                "Reason": "Extended 5D move",
            }
        ]
    )
    out = build_ibi_briefing_html(briefing, decisions_df, nse_s1_items=[])
    assert "Data As Of: 2026-12-18" in out
    assert "Session State: WEEKEND (MARKET CLOSED / CACHED)" in out
    assert "EMPTY SLOT" in out
