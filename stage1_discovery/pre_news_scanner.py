"""Stage 1D: Pre-News Activity Investigation (Strict 3-session volume/price/delivery buildup before headlines)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))

DELIVERY_TIER_MIN = {"LARGE": 50.0, "MID": 55.0, "SMALL": 60.0, "MICRO": 65.0, "UNVERIFIED": 55.0}
RET_3D_MAX = {"LARGE": 4.0, "MID": 6.0, "SMALL": 12.0, "MICRO": 14.0, "UNVERIFIED": 6.0}


@dataclass
class PreNewsSessionBar:
    """Single session snapshot for the 3-day Volume & Price Investigation."""

    label: str
    date: str
    price_change_pct: float
    vol_vs_avg20: float
    close_price: float


@dataclass
class PreNewsSignal:
    """Detected unusual pre-news activity candidate (honest: never claims insider knowledge)."""

    symbol: str
    consecutive_vol_days: int
    consecutive_price_up_days: int
    latest_vol_ratio: float
    three_day_return_pct: float
    delivery_pct: Optional[float]
    sessions: List[PreNewsSessionBar]
    note: str


def extract_last_3_sessions(daily_df: pd.DataFrame) -> List[PreNewsSessionBar]:
    """Return Day -2, Day -1, Today price change % and volume vs 20D average."""
    if daily_df is None or len(daily_df) < 4:
        return []

    closes = daily_df["Close"].astype(float)
    vols = daily_df["Volume"].astype(float)
    adv20 = vols.shift(1).rolling(20, min_periods=5).mean().fillna(vols.mean())

    bars: List[PreNewsSessionBar] = []
    labels = ["Day 1 (-2)", "Day 2 (-1)", "Day 3 (Latest)"]
    for offset, lbl in zip((-3, -2, -1), labels):
        c_now = float(closes.iloc[offset])
        c_prev = float(closes.iloc[offset - 1])
        chg = round(((c_now / c_prev) - 1.0) * 100.0, 2) if c_prev > 0 else 0.0
        base_v = float(adv20.iloc[offset])
        v_ratio = round(float(vols.iloc[offset]) / base_v, 2) if base_v > 0 else 1.0
        dt_val = daily_df.index[offset]
        dt_str = dt_val.strftime("%Y-%m-%d") if hasattr(dt_val, "strftime") else str(dt_val)[:10]
        bars.append(
            PreNewsSessionBar(
                label=lbl,
                date=dt_str,
                price_change_pct=chg,
                vol_vs_avg20=v_ratio,
                close_price=round(c_now, 2),
            )
        )
    return bars


def inspect_pre_news_activity(
    symbol: str,
    daily_df: pd.DataFrame,
    delivery_pct: Optional[float] = None,
    cap_tier: str = "UNVERIFIED",
) -> Optional[PreNewsSignal]:
    """
    Detect gradual 2-3 session accumulation before an official headline:
      - Volume expanding over 2-3 consecutive sessions AND latest >= 1.5x 20D avg
      - Controlled positive 3-day move (+0.5% to +4% Large, +6% Mid/Unverified, +12% Small)
      - Delivery % >= tier threshold when delivery data is available
      - Not already > +6% above 200 DMA (when >= 180 bars exist)
    Never claims institutional or insider knowledge — flags for human investigation.
    """
    bars = extract_last_3_sessions(daily_df)
    if len(bars) < 3:
        return None

    vr1, vr2, vr3 = bars[0].vol_vs_avg20, bars[1].vol_vs_avg20, bars[2].vol_vs_avg20
    vol_rising = (vr1 < vr2 < vr3) or (vr2 >= 1.25 and vr3 >= 1.5 and vr3 > vr2)
    consec_vol = (1 if vr1 >= 1.1 else 0) + (1 if vr2 > vr1 else 0) + (1 if vr3 > vr2 else 0)

    up_days = sum(1 for b in bars if b.price_change_pct > 0)
    closes = daily_df["Close"].astype(float)
    c_3d_base = float(closes.iloc[-4])
    c_now = float(closes.iloc[-1])
    ret_3d = round(((c_now / c_3d_base) - 1.0) * 100.0, 2) if c_3d_base > 0 else 0.0

    max_3d = RET_3D_MAX.get(cap_tier.upper(), 6.0)
    min_deliv = DELIVERY_TIER_MIN.get(cap_tier.upper(), 55.0)
    deliv_ok = delivery_pct is None or float(delivery_pct) >= min_deliv

    sma200_ok = True
    if len(closes) >= 180:
        sma200 = float(closes.tail(200).mean())
        if sma200 > 0 and ((c_now / sma200) - 1.0) * 100.0 > 6.0:
            sma200_ok = False

    if not (vol_rising and vr3 >= 1.5 and up_days >= 2 and 0.5 <= ret_3d <= max_3d and deliv_ok and sma200_ok):
        return None

    deliv_note = f", delivery {delivery_pct:.1f}%" if delivery_pct is not None else ""
    return PreNewsSignal(
        symbol=symbol.upper(),
        consecutive_vol_days=consec_vol,
        consecutive_price_up_days=up_days,
        latest_vol_ratio=vr3,
        three_day_return_pct=ret_3d,
        delivery_pct=delivery_pct,
        sessions=bars,
        note=(
            f"Unusual 3-session activity: volume stepped up {vr1:.2f}x -> {vr2:.2f}x -> {vr3:.2f}x "
            f"with {ret_3d:+.2f}% 3D move{deliv_note}. Requires investigation without assuming insider/institutional buying."
        ),
    )


def scan_pre_news_anomalies(
    daily_map: Dict[str, pd.DataFrame],
    existing_symbols: set[str],
    delivery_map: Optional[Dict[str, float]] = None,
    rumour_context_by_symbol: Optional[Dict[str, dict]] = None,
    cap_tier_by_symbol: Optional[Dict[str, str]] = None,
) -> List[dict]:
    """Scan watched daily OHLCV frames for stocks showing unusual pre-news activity even without announcements."""
    delivs = delivery_map or {}
    rumours = rumour_context_by_symbol or {}
    tiers = cap_tier_by_symbol or {}
    now_iso = datetime.now(IST).isoformat()
    alerts: List[dict] = []

    for sym, df in daily_map.items():
        s_up = sym.upper()
        if s_up in existing_symbols:
            continue
        sig = inspect_pre_news_activity(
            s_up,
            df,
            delivery_pct=delivs.get(s_up),
            cap_tier=tiers.get(s_up, "UNVERIFIED"),
        )
        if sig is None:
            continue
        rumour = rumours.get(s_up, {})
        alerts.append(
            {
                "symbol": s_up,
                "category": rumour.get("category", "pre_news_activity"),
                "headline": rumour.get("headline") or f"Unusual 3-session volume/price buildup ({sig.note})",
                "broadcast_time": rumour.get("broadcast_time") or now_iso,
                "polled_time": now_iso,
                "verified_exchange_filing": False,
                "source_type": "Industry Rumour + Pre-News Activity" if rumour else "Pre-News Activity Scan",
                "source": rumour.get("source", "Pre-News Volume Monitor"),
                "source_url": rumour.get("source_url", ""),
                "order_value_cr": None,
                "is_recurring": False,
                "sentiment": "uncertain",
                "pre_news_signal": sig,
            }
        )
    return alerts
