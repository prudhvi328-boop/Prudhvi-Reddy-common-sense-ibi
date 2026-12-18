"""Tests for the Common Sense Strategy – Trend, Value & Execution Framework (TVE)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from reports.ibi_briefing import build_ibi_briefing_from_dict
from stage3_decision.tve_framework import (
    assess_tve_for_stock,
    calculate_position_size,
    get_current_session_window_guidance,
)
from utils.data_fetcher import DataFetcher

IST = timezone(timedelta(hours=5, minutes=30))


def _make_daily(closes: np.ndarray, volumes: np.ndarray, zero_last_range: bool = False) -> pd.DataFrame:
    dates = pd.bdate_range(end="2026-12-18", periods=len(closes))
    opens = np.roll(closes, 1)
    opens[0] = closes[0] * 0.998
    highs = np.maximum(opens, closes) * 1.008
    lows = np.minimum(opens, closes) * 0.992
    if zero_last_range:
        opens[-1] = highs[-1] = lows[-1] = closes[-1]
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


def test_rule7_position_sizing_exact_example():
    # Document example: Capital Rs 50,000, Risk 1% (Rs 500), Entry Rs 200, SL Rs 190 -> 50 shares, Rs 10,000
    plan = calculate_position_size(capital_inr=50_000.0, risk_pct=1.0, entry_price=200.0, stop_loss=190.0)
    assert plan is not None
    assert plan.max_risk_inr == 500.0
    assert plan.risk_per_share == 10.0
    assert plan.quantity == 50
    assert plan.investment_inr == 10_000.0
    assert plan.capital_deployed_pct == 20.0


def test_rule1_2_3_value_entry_ready_and_breakout_ready():
    n = 210
    # Smooth uptrend pulling back right onto 20 DMA (value area!)
    trend = np.linspace(150.0, 260.0, n - 5)
    pullback = np.array([258.0, 255.0, 253.0, 251.5, 252.0])
    closes = np.concatenate([trend, pullback])
    vols = np.full(n, 500_000)
    df = _make_daily(closes, vols)

    tve = assess_tve_for_stock("BEL", df, footprint={"cap_tier": "LARGE", "delivery_pct": 62.0})
    assert tve is not None
    assert tve.monthly_trend == "UPTREND"
    assert tve.weekly_trend in ("ESTABLISHED_UPTREND", "EARLY_UPTREND")
    assert tve.liquidity_status == "LIQUID_PASS"
    assert len(tve.value_zones_nearby) >= 1
    assert tve.tve_classification == "C – Value Entry Ready"
    assert tve.entry_readiness == "Immediate Opportunity"

    # Breakout Ready: tight base followed by breakout above 20D high on 2.5x volume
    base = np.concatenate([np.linspace(150.0, 220.0, n - 25), np.full(24, 220.0), np.array([228.0])])
    vols_bo = np.concatenate([np.full(n - 1, 500_000), np.array([1_300_000])])
    df_bo = _make_daily(base, vols_bo)
    tve_bo = assess_tve_for_stock("DATAPATTNS", df_bo, footprint={"cap_tier": "MID", "vol_ratio_1d": 2.6, "delivery_pct": 58.0})
    assert tve_bo is not None
    assert tve_bo.tve_classification == "D – Breakout Ready"
    assert tve_bo.entry_readiness == "Breakout Confirmation"


def test_rule5_6_liquidity_fail_and_distribution_alert():
    n = 60
    # Zero-range circuit + tiny turnover -> ILLIQUID_FAIL
    df_bad = _make_daily(np.full(n, 100.0), np.full(n, 5_000), zero_last_range=True)
    tve_bad = assess_tve_for_stock("ILLIQ", df_bad)
    assert tve_bad is not None
    assert tve_bad.liquidity_status == "ILLIQUID_FAIL"
    assert tve_bad.tve_classification == "Wait / Avoid"

    # Distribution warning from IBI footprint -> Distribution Alert
    df_dist = _make_daily(np.linspace(200.0, 220.0, n), np.full(n, 500_000))
    tve_dist = assess_tve_for_stock("PATANJALI", df_dist, footprint={"classification": "DISTRIBUTION WARNING"})
    assert tve_dist is not None
    assert tve_dist.tve_classification == "Distribution Alert"
    assert tve_dist.entry_readiness == "Avoid"


def test_rule4_session_window_guidance():
    assert "09:15–10:00" in get_current_session_window_guidance(datetime(2026, 12, 18, 9, 25, tzinfo=IST))
    assert "Last Hour" in get_current_session_window_guidance(datetime(2026, 12, 18, 15, 10, tzinfo=IST))
    assert "Pre-Open" in get_current_session_window_guidance(datetime(2026, 12, 18, 8, 50, tzinfo=IST))


def test_tve_appears_in_ibi_briefing_markdown():
    df = _make_daily(np.linspace(180.0, 240.0, 210), np.full(210, 400_000))
    tve = assess_tve_for_stock("BEL", df, footprint={"cap_tier": "LARGE", "delivery_pct": 60.0})
    assert tve is not None
    md = build_ibi_briefing_from_dict(
        {"briefing_date": "2026-12-18", "macro_regime": {"regime_label": "SELECTIVE / MIXED", "regime_gate_status": "SELECTIVE"}},
        tve_assessments=[tve],
    )
    assert "### Trend, Value & Execution (TVE) Readiness & Position Sizing" in md
    assert "[BEL](https://www.screener.in/company/BEL/consolidated/)" in md


def test_yahoo_chart_recovers_same_day_close_from_regular_market_price():
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"regularMarketPrice": 25728.55, "regularMarketTime": 1797588680},  # 2026-12-18 10:11 UTC
                    "timestamp": [1797479100, 1797565500],  # 2026-12-17 03:45 UTC, 2026-12-18 03:45 UTC
                    "indicators": {
                        "quote": [
                            {
                                "open": [25596.2, 25709.6],
                                "high": [25679.65, 25780.0],
                                "low": [25455.9, 25650.0],
                                "close": [25660.25, None],
                                "volume": [261800, 0],
                            }
                        ]
                    },
                }
            ]
        }
    }
    df = DataFetcher._parse_yahoo_chart(payload)
    assert len(df) == 2
    assert str(df.index[-1])[:10] == "2026-12-18"
    assert float(df["Close"].iloc[-1]) == 25728.55
