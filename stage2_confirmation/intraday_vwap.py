"""Stage 2A: Intraday 5m/15m VWAP & Opening Behaviour Confirmation (Strict Non-Fabrication)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from config.settings import Settings, settings


@dataclass
class IntradayVwapAssessment:
    """Intraday VWAP and post-9:20 AM opening behaviour assessment."""

    has_intraday: bool
    current_price: float
    vwap: Optional[float]
    above_vwap: bool
    vwap_sustain_pct: float
    opening_gap_pct: float
    opening_reversal: bool
    intraday_behaviour: str
    confirmation_deferred: bool = False


def analyze_intraday_vwap(
    daily_df: pd.DataFrame,
    intraday_df: Optional[pd.DataFrame],
    cfg: Settings = settings,
    session_type: str = "intraday",
) -> IntradayVwapAssessment:
    """
    Compute today's VWAP, % bars sustained above VWAP, and gap-up reversal flag.
    Strictly defers VWAP confirmation when timestamped intraday data is unavailable
    or when generating a pre-open report (never fabricates VWAP).
    """
    if daily_df is None or daily_df.empty:
        return IntradayVwapAssessment(
            has_intraday=False,
            current_price=0.0,
            vwap=None,
            above_vwap=False,
            vwap_sustain_pct=0.0,
            opening_gap_pct=0.0,
            opening_reversal=False,
            intraday_behaviour="VWAP confirmation deferred (daily & intraday OHLCV unavailable).",
            confirmation_deferred=True,
        )

    last_daily = daily_df.iloc[-1]
    prev_close = float(daily_df["Close"].iloc[-2]) if len(daily_df) >= 2 else float(last_daily["Close"])
    daily_open = float(last_daily["Open"])
    daily_close = float(last_daily["Close"])
    opening_gap_pct = round(((daily_open - prev_close) / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    # In pre-open mode or when intraday bars are unavailable, DO NOT fabricate VWAP
    if session_type == "pre_open" or intraday_df is None or intraday_df.empty:
        reason = (
            "Pre-open report: live VWAP & opening confirmation deferred until market open."
            if session_type == "pre_open"
            else "VWAP confirmation deferred: reliable timestamped intraday data unavailable."
        )
        return IntradayVwapAssessment(
            has_intraday=False,
            current_price=round(daily_close, 2),
            vwap=None,
            above_vwap=False,
            vwap_sustain_pct=0.0,
            opening_gap_pct=opening_gap_pct,
            opening_reversal=False,
            intraday_behaviour=reason,
            confirmation_deferred=True,
        )

    intra = intraday_df.copy()
    latest_date = pd.to_datetime(intra.index).date.max()
    session = intra[pd.to_datetime(intra.index).date == latest_date].copy()
    if session.empty:
        session = intra.tail(20).copy()

    tp = (session["High"].astype(float) + session["Low"].astype(float) + session["Close"].astype(float)) / 3.0
    vol = session["Volume"].astype(float).clip(lower=0.0)
    cum_vol = vol.cumsum()
    vwap_series = (tp * vol).cumsum() / cum_vol.replace(0, float("nan"))

    cur_price = round(float(session["Close"].iloc[-1]), 2)
    cur_vwap = round(float(vwap_series.iloc[-1]), 2) if not pd.isna(vwap_series.iloc[-1]) else None
    sess_open = float(session["Open"].iloc[0])
    opening_gap_pct = round(((sess_open - prev_close) / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    valid_mask = ~vwap_series.isna()
    if valid_mask.any():
        sustain_pct = round(float((session.loc[valid_mask, "Close"] >= vwap_series.loc[valid_mask]).mean()) * 100.0, 1)
    else:
        sustain_pct = 0.0

    above_vwap = cur_vwap is not None and cur_price >= cur_vwap
    reversal = bool(
        cur_vwap is not None
        and ((opening_gap_pct > 1.2 and cur_price < sess_open * 0.992 and not above_vwap) or (cur_price < sess_open * 0.985 and not above_vwap))
    )

    if cur_vwap is None:
        behaviour = "VWAP unavailable due to zero intraday volume."
    elif reversal:
        behaviour = f"Opening gap-up reversal: faded from open {sess_open:.2f} to {cur_price:.2f} below VWAP {cur_vwap:.2f}"
    elif above_vwap and sustain_pct >= cfg.MIN_VWAP_SUSTAIN_PCT:
        behaviour = f"Buyers in control: holding above VWAP {cur_vwap:.2f} ({sustain_pct:.0f}% of 5m bars)"
    elif above_vwap:
        behaviour = f"Reclaimed VWAP {cur_vwap:.2f} ({sustain_pct:.0f}% of bars above)"
    else:
        behaviour = f"Weak intraday control: trading below VWAP {cur_vwap:.2f} ({sustain_pct:.0f}% above)"

    return IntradayVwapAssessment(
        has_intraday=True,
        current_price=cur_price,
        vwap=cur_vwap,
        above_vwap=above_vwap,
        vwap_sustain_pct=sustain_pct,
        opening_gap_pct=opening_gap_pct,
        opening_reversal=reversal,
        intraday_behaviour=behaviour,
        confirmation_deferred=False,
    )
