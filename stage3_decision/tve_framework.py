"""Common Sense Strategy – Trend, Value & Execution Framework (TVE).

Additive execution and risk-management layer complementing Catalyst & IBI Discovery.
Never rejects an interesting early discovery solely for lacking immediate entry setup;
explicitly separates Research Interest from Trade Readiness:
  - A – Early Accumulation
  - B – Trend Continuation
  - C – Value Entry Ready
  - D – Breakout Ready
  - Wait / Avoid
  - Distribution Alert

Includes:
  1. Multi-timeframe hierarchy (Monthly background, Weekly trend, Daily decision, 5m execution check)
  2. Area-of-value detection (20/50 DMA, CPR pivots, 20D support/demand, breakout retest)
  3. Session-window confirmation guide (9:15–3:30 IST, confirmation not clock-rigid)
  4. Cap-tier risk & mandatory Liquidity / Execution-Quality gate
  5. Risk-based Position Sizing: Quantity = floor(Max_Rs_Risk / (Entry - Stop_Loss))
  6. Failed-opportunity RCA tags
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from stage1_discovery.greyoak_movers import greyoak_stock_url

IST = timezone(timedelta(hours=5, minutes=30))

SESSION_CONFIRMATION_WINDOWS = [
    ("09:15–10:00", "Opening gap, initial volatility, and opening participation"),
    ("10:00–12:00", "Whether initial buying interest sustains beyond opening noise"),
    ("12:00–14:00", "Midday consolidation, supply absorption, and volume behaviour"),
    ("14:00–15:00", "Breakout sustainability and VWAP control"),
    ("15:00–15:30", "Last-hour closing strength and delivery/participation confirmation"),
]


@dataclass
class PositionSizePlan:
    capital_inr: float
    risk_pct: float
    max_risk_inr: float
    entry_price: float
    stop_loss: float
    risk_per_share: float
    quantity: int
    investment_inr: float
    capital_deployed_pct: float
    caveat: str


@dataclass
class TVEAssessment:
    symbol: str
    greyoak_url: str
    cap_tier: str
    cap_risk_profile: str
    monthly_trend: str  # UPTREND | CONSOLIDATION | DOWNTREND | INSUFFICIENT
    weekly_trend: str  # ESTABLISHED_UPTREND | EARLY_UPTREND | SIDEWAYS | ESTABLISHED_DOWNTREND | INSUFFICIENT
    daily_trend: str  # UPTREND | EARLY_REVERSAL | RANGE | DOWNTREND
    price: float
    dma_20: Optional[float]
    dma_50: Optional[float]
    dma_200: Optional[float]
    dist_20dma_pct: Optional[float]
    dist_50dma_pct: Optional[float]
    cpr_pivot: Optional[float]
    cpr_bc: Optional[float]
    cpr_tc: Optional[float]
    value_zones_nearby: List[str]
    entry_readiness: str  # Immediate Opportunity | Breakout Confirmation | Wait for Pullback | Monitor Early Discovery | Avoid
    tve_classification: str  # A – Early Accumulation | B – Trend Continuation | C – Value Entry Ready | D – Breakout Ready | Wait / Avoid | Distribution Alert
    avg_turnover_20d_cr: float
    today_turnover_cr: float
    delivery_pct: Optional[float]
    liquidity_status: str  # LIQUID_PASS | CAUTION_THIN | ILLIQUID_FAIL
    liquidity_notes: List[str]
    session_window_focus: str
    position_plan: Optional[PositionSizePlan]
    notes: List[str] = field(default_factory=list)


def calculate_position_size(
    capital_inr: float,
    risk_pct: float,
    entry_price: float,
    stop_loss: float,
) -> Optional[PositionSizePlan]:
    """Rule 7 Position Sizing: Quantity = Max Rs Risk / (Entry Price - Stop Loss)."""
    if capital_inr <= 0 or risk_pct <= 0 or entry_price <= 0 or stop_loss <= 0:
        return None
    risk_per_share = entry_price - stop_loss
    if risk_per_share <= 0:
        return None

    max_risk_inr = round(capital_inr * (risk_pct / 100.0), 2)
    raw_qty = math.floor(max_risk_inr / risk_per_share)
    # Never let investment exceed total capital
    max_affordable_qty = math.floor(capital_inr / entry_price)
    qty = max(0, min(raw_qty, max_affordable_qty))
    investment = round(qty * entry_price, 2)
    deployed_pct = round((investment / capital_inr) * 100.0, 2) if capital_inr > 0 else 0.0

    return PositionSizePlan(
        capital_inr=round(capital_inr, 2),
        risk_pct=round(risk_pct, 2),
        max_risk_inr=max_risk_inr,
        entry_price=round(entry_price, 2),
        stop_loss=round(stop_loss, 2),
        risk_per_share=round(risk_per_share, 2),
        quantity=qty,
        investment_inr=investment,
        capital_deployed_pct=deployed_pct,
        caveat="Before brokerage, STT/taxes & slippage; overnight gaps can exceed planned risk.",
    )


def get_current_session_window_guidance(now_ist: Optional[datetime] = None) -> str:
    """Rule 4 Session Confirmation Guidance (informative, not rigid clock-blocking)."""
    dt = now_ist or datetime.now(IST)
    hhmm = dt.hour * 100 + dt.minute
    if hhmm < 915:
        return "Pre-Open: Prepare levels & watch 09:15–10:00 opening gap/participation."
    if hhmm < 1000:
        return "09:15–10:00: Inspect opening gap, volatility, and initial participation."
    if hhmm < 1200:
        return "10:00–12:00: Check whether morning buying interest continues cleanly."
    if hhmm < 1400:
        return "12:00–14:00: Observe midday consolidation, selling pressure, and volume behaviour."
    if hhmm < 1500:
        return "14:00–15:00: Assess breakout sustainability and VWAP control."
    if hhmm <= 1530:
        return "15:00–15:30 (Last Hour): Evaluate closing strength and closing participation."
    return "Post-Close: Review full-day closing strength, delivery %, and next-day value zones."


def _cap_risk_profile(cap_tier: str) -> str:
    ct = (cap_tier or "UNVERIFIED").upper()
    if ct == "LARGE":
        return "Large Cap — Institutional stability & continuation"
    if ct == "MID":
        return "Mid Cap — Growth catalysts, accumulation & momentum"
    if ct == "SMALL":
        return "Small Cap — Asymmetric upside, higher operator/circuit/exit risk"
    return "Unverified / Microcap — Stricter liquidity & verification required"


def assess_tve_for_stock(
    symbol: str,
    daily_df: pd.DataFrame,
    footprint: Optional[Dict[str, Any]] = None,
    decision_row: Optional[Dict[str, Any]] = None,
    capital_inr: float = 100_000.0,
    risk_pct: float = 1.0,
) -> Optional[TVEAssessment]:
    """Evaluate a stock under the 7-rule TVE Framework without modifying existing decisions."""
    if daily_df is None or len(daily_df) < 10:
        return None

    df = daily_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df = df.sort_index()

    closes = df["Close"].astype(float)
    highs = df["High"].astype(float)
    lows = df["Low"].astype(float)
    vols = df["Volume"].astype(float)

    price = round(float(closes.iloc[-1]), 2)
    dma_20 = round(float(closes.tail(20).mean()), 2) if len(closes) >= 20 else None
    dma_50 = round(float(closes.tail(50).mean()), 2) if len(closes) >= 50 else None
    dma_200 = round(float(closes.tail(200).mean()), 2) if len(closes) >= 180 else None

    dist_20 = round(((price / dma_20) - 1.0) * 100.0, 2) if dma_20 and dma_20 > 0 else None
    dist_50 = round(((price / dma_50) - 1.0) * 100.0, 2) if dma_50 and dma_50 > 0 else None

    # CPR from previous completed session
    cpr_pivot = cpr_bc = cpr_tc = None
    if len(df) >= 2:
        ph = float(highs.iloc[-2])
        pl = float(lows.iloc[-2])
        pc = float(closes.iloc[-2])
        piv = (ph + pl + pc) / 3.0
        bc = (ph + pl) / 2.0
        tc = (piv - bc) + piv
        cpr_pivot = round(piv, 2)
        cpr_bc = round(min(bc, tc), 2)
        cpr_tc = round(max(bc, tc), 2)

    # Rule 3: Monthly & Weekly trend context
    monthly_close = closes.resample("ME").last().dropna()
    if len(monthly_close) >= 6:
        m_sma6 = float(monthly_close.tail(6).mean())
        if float(monthly_close.iloc[-1]) > m_sma6 * 1.02:
            monthly_trend = "UPTREND"
        elif float(monthly_close.iloc[-1]) < m_sma6 * 0.98:
            monthly_trend = "DOWNTREND"
        else:
            monthly_trend = "CONSOLIDATION"
    else:
        monthly_trend = "INSUFFICIENT"

    weekly_close = closes.resample("W-FRI").last().dropna()
    if len(weekly_close) >= 12:
        w_sma10 = float(weekly_close.tail(10).mean())
        w_prev10 = float(weekly_close.iloc[-11:-1].mean())
        w_now = float(weekly_close.iloc[-1])
        if w_now > w_sma10 and w_sma10 >= w_prev10:
            weekly_trend = "ESTABLISHED_UPTREND"
        elif w_now > w_sma10 and w_sma10 < w_prev10:
            weekly_trend = "EARLY_UPTREND"
        elif w_now < w_sma10 * 0.97:
            weekly_trend = "ESTABLISHED_DOWNTREND"
        else:
            weekly_trend = "SIDEWAYS"
    else:
        weekly_trend = "INSUFFICIENT"

    # Rule 1: Daily Trend
    fp = footprint or {}
    rvol = float(fp.get("vol_ratio_1d") or (vols.iloc[-1] / max(vols.tail(20).mean(), 1.0)))
    if dma_20 and dma_50:
        if price >= dma_20 >= dma_50:
            daily_trend = "UPTREND"
        elif dma_20 > dma_50 and price >= dma_50 * 0.985:
            daily_trend = "UPTREND_PULLBACK"
        elif price >= dma_20 and price < dma_50:
            daily_trend = "EARLY_REVERSAL"
        elif price < dma_20 and price < dma_50:
            daily_trend = "DOWNTREND"
        else:
            daily_trend = "RANGE"
    else:
        daily_trend = "RANGE"

    # Rule 2: Area of Value Detection
    value_zones: List[str] = []
    if dist_20 is not None and -2.5 <= dist_20 <= 2.5:
        value_zones.append(f"Near 20 DMA ({dist_20:+.1f}%)")
    if dist_50 is not None and -2.5 <= dist_50 <= 3.0:
        value_zones.append(f"Near 50 DMA ({dist_50:+.1f}%)")
    if cpr_bc is not None and cpr_tc is not None and (cpr_bc * 0.992) <= price <= (cpr_tc * 1.008):
        value_zones.append(f"Inside/Near CPR ({cpr_bc:.1f}–{cpr_tc:.1f})")

    prior_20d_low = float(lows.iloc[-21:-1].min()) if len(lows) >= 21 else float(lows.min())
    prior_20d_high = float(highs.iloc[-21:-1].max()) if len(highs) >= 21 else float(highs.max())
    if prior_20d_low > 0 and ((price / prior_20d_low) - 1.0) * 100.0 <= 3.5:
        value_zones.append(f"Near 20D Demand/Support (Rs {prior_20d_low:.1f})")
    if prior_20d_high > 0 and -1.5 <= ((price / prior_20d_high) - 1.0) * 100.0 <= 2.5:
        value_zones.append(f"Breakout / Retest Zone (20D High Rs {prior_20d_high:.1f})")

    # Rule 5 & 6: Liquidity & Execution Quality Gate
    turnover_series_cr = (closes * vols) / 1e7
    avg_turn_20d_cr = round(float(turnover_series_cr.tail(20).mean()), 2)
    today_turn_cr = round(float(turnover_series_cr.iloc[-1]), 2)
    deliv_pct = fp.get("delivery_pct")
    if deliv_pct is not None and pd.notna(deliv_pct):
        deliv_pct = round(float(deliv_pct), 1)
    else:
        deliv_pct = None

    liq_notes: List[str] = []
    zero_range = float(highs.iloc[-1]) <= float(lows.iloc[-1])
    if zero_range:
        liq_notes.append("Zero-range / circuit-locked session detected — high exit risk.")
    if avg_turn_20d_cr < 2.0:
        liq_notes.append(f"Thin 20D average turnover (Rs {avg_turn_20d_cr:.2f} Cr < Rs 2.0 Cr).")
    elif avg_turn_20d_cr < 5.0:
        liq_notes.append(f"Moderate turnover (Rs {avg_turn_20d_cr:.2f} Cr) — size conservatively.")
    else:
        liq_notes.append(f"Healthy 20D liquidity (Rs {avg_turn_20d_cr:.2f} Cr/day).")

    if deliv_pct is not None and deliv_pct < 25.0:
        liq_notes.append(f"Low delivery ({deliv_pct:.1f}%) — mostly intraday churn.")

    if zero_range or avg_turn_20d_cr < 1.5:
        liquidity_status = "ILLIQUID_FAIL"
    elif avg_turn_20d_cr < 5.0 or (deliv_pct is not None and deliv_pct < 25.0):
        liquidity_status = "CAUTION_THIN"
    else:
        liquidity_status = "LIQUID_PASS"

    # Section 3 Classification (4 Positive + 2 Negative) & Entry Readiness
    ibi_cls = str(fp.get("classification") or (decision_row or {}).get("Signal_Classification") or "").upper()
    existing_decision = str((decision_row or {}).get("Decision") or "").upper()
    existing_stance = str((decision_row or {}).get("Opening_Stance") or "").upper()
    ret_5d = float(fp.get("ret_5d_pct") or ((price / float(closes.iloc[-6]) - 1.0) * 100.0 if len(closes) >= 6 else 0.0))
    is_breakout = price > prior_20d_high and rvol >= 1.5
    is_extended = (dist_20 is not None and dist_20 > 8.0) or ret_5d >= 12.0

    if ibi_cls in ("DISTRIBUTION WARNING", "POST-REACTION / FADING"):
        tve_cls = "Distribution Alert"
        readiness = "Avoid"
    elif existing_decision == "AVOID" or existing_stance == "REJECT":
        tve_cls = "Wait / Avoid"
        readiness = "Avoid"
    elif liquidity_status == "ILLIQUID_FAIL":
        tve_cls = "Wait / Avoid"
        readiness = "Avoid"
    elif is_breakout and daily_trend in ("UPTREND", "UPTREND_PULLBACK", "EARLY_REVERSAL") and not is_extended:
        tve_cls = "D – Breakout Ready"
        readiness = "Breakout Confirmation"
    elif value_zones and daily_trend in ("UPTREND", "UPTREND_PULLBACK", "EARLY_REVERSAL") and weekly_trend in ("ESTABLISHED_UPTREND", "EARLY_UPTREND", "SIDEWAYS"):
        tve_cls = "C – Value Entry Ready"
        readiness = "Immediate Opportunity"
    elif ibi_cls in ("EARLY ACCUMULATION", "POSSIBLE ABSORPTION", "PRE-CATALYST WATCH"):
        tve_cls = "A – Early Accumulation"
        readiness = "Wait for Pullback" if is_extended else "Monitor Early Discovery"
    elif is_extended:
        tve_cls = "Wait / Avoid"
        readiness = "Wait for Pullback"
    elif weekly_trend in ("ESTABLISHED_UPTREND", "EARLY_UPTREND") and daily_trend == "UPTREND":
        tve_cls = "B – Trend Continuation"
        readiness = "Wait for Pullback"
    else:
        tve_cls = "Wait / Avoid"
        readiness = "Avoid" if daily_trend == "DOWNTREND" else "Monitor Early Discovery"

    # Rule 7: Risk-Based Position Sizing (use decision_row entry/SL if present, else structural 5D low/ATR)
    dec = decision_row or {}
    entry_px = float(dec["Entry_Trigger"]) if dec.get("Entry_Trigger") else price
    if dec.get("Stop_Loss"):
        sl_px = float(dec["Stop_Loss"])
    else:
        swing_5d = float(lows.tail(5).min()) * 0.995
        sl_px = round(max(swing_5d, entry_px * 0.95), 2)
    pos_plan = calculate_position_size(capital_inr, risk_pct, entry_px, sl_px)

    cap_tier = str(fp.get("cap_tier") or dec.get("Cap_Tier") or "UNVERIFIED")
    notes = [
        f"Rule 1 Trend: Monthly={monthly_trend}, Weekly={weekly_trend}, Daily={daily_trend}.",
        f"Rule 2 Value Zones: {', '.join(value_zones) if value_zones else 'Extended / No immediate value area nearby'}.",
    ]
    if is_extended and ibi_cls in ("EARLY ACCUMULATION", "CONFIRMED MOMENTUM"):
        notes.append("Strong discovery/catalyst, but extended from value area -> Wait for pullback, do not reject research.")

    return TVEAssessment(
        symbol=symbol.upper(),
        greyoak_url=greyoak_stock_url(symbol),
        cap_tier=cap_tier,
        cap_risk_profile=_cap_risk_profile(cap_tier),
        monthly_trend=monthly_trend,
        weekly_trend=weekly_trend,
        daily_trend=daily_trend,
        price=price,
        dma_20=dma_20,
        dma_50=dma_50,
        dma_200=dma_200,
        dist_20dma_pct=dist_20,
        dist_50dma_pct=dist_50,
        cpr_pivot=cpr_pivot,
        cpr_bc=cpr_bc,
        cpr_tc=cpr_tc,
        value_zones_nearby=value_zones,
        entry_readiness=readiness,
        tve_classification=tve_cls,
        avg_turnover_20d_cr=avg_turn_20d_cr,
        today_turnover_cr=today_turn_cr,
        delivery_pct=deliv_pct,
        liquidity_status=liquidity_status,
        liquidity_notes=liq_notes,
        session_window_focus=get_current_session_window_guidance(),
        position_plan=pos_plan,
        notes=notes,
    )
