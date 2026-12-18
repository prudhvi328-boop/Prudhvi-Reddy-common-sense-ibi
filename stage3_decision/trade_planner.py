"""Stage 3A: 2-5 Day Catalyst Entry/Exit Planner (Structural SL, Targets, R:R, Invalidation)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from config.settings import Settings, settings
from stage1_discovery.catalyst_classifier import CatalystAssessment
from stage2_confirmation.market_confirm import MarketConfirmation


@dataclass
class TradePlan:
    """Actionable 2-5 day swing trade plan with max acceptable entry & invalidation."""

    horizon: str
    entry_trigger: float
    max_acceptable_entry: float
    stop_loss: float
    sl_basis: str
    risk_pct: float
    target_price: float
    reward_pct: float
    reward_risk_ratio: float
    invalidation_condition: str


def build_trade_plan(
    daily_df: pd.DataFrame,
    catalyst: CatalystAssessment,
    confirm: MarketConfirmation,
    cfg: Settings = settings,
) -> TradePlan:
    """Compute entry trigger, max entry, structural+ATR stop-loss, target, and invalidation."""
    cur_price = confirm.current_price
    atr = confirm.atr_14 if confirm.atr_14 > 0 else cur_price * 0.02
    vwap = confirm.vwap_info.vwap or cur_price

    # Entry trigger: breakout / sustained VWAP level near current price
    prior_5d_high = float(daily_df["High"].iloc[-6:-1].max()) if len(daily_df) >= 6 else cur_price
    entry_trigger = round(max(cur_price, min(prior_5d_high, cur_price * 1.005)), 2)
    max_entry = round(entry_trigger * (1.0 + cfg.MAX_ACCEPTABLE_ENTRY_SLIP_PCT / 100.0), 2)

    # Structural stop-loss: recent 5-day swing low vs 1.25x ATR below entry, whichever is cleaner within MAX_SL_PCT
    swing_low_5d = float(daily_df["Low"].tail(5).min())
    struct_sl = min(swing_low_5d * 0.995, vwap * 0.992)
    atr_sl = entry_trigger - (1.25 * atr)
    sl = max(struct_sl, atr_sl) if ((entry_trigger - struct_sl) / entry_trigger * 100.0) > cfg.MAX_SL_PCT else struct_sl

    min_allowed_sl = entry_trigger * (1.0 - cfg.MAX_SL_PCT / 100.0)
    if sl < min_allowed_sl:
        sl = min_allowed_sl
    if sl >= entry_trigger:
        sl = entry_trigger - (1.25 * atr)
    sl = round(sl, 2)

    risk_per_share = max(entry_trigger - sl, 0.01)
    risk_pct = round((risk_per_share / entry_trigger) * 100.0, 2)

    # Target: nearest 60-day resistance if offering >= 1.5x R:R, else measured 2.0x R:R
    res_60d = float(daily_df["High"].tail(60).max())
    measured_2r = entry_trigger + (2.0 * risk_per_share)
    target = round(max(measured_2r, res_60d if res_60d > entry_trigger + 1.5 * risk_per_share else measured_2r), 2)
    reward_pct = round(((target - entry_trigger) / entry_trigger) * 100.0, 2)
    rr = round((target - entry_trigger) / risk_per_share, 2)

    invalidation = (
        f"Exit immediately if price breaks below structural SL Rs {sl:.2f}, loses VWAP on rising volume, "
        f"or '{catalyst.category}' catalyst thesis is withdrawn/contradicted. Do not widen stop-loss."
    )

    return TradePlan(
        horizon=cfg.HOLDING_HORIZON_DAYS,
        entry_trigger=entry_trigger,
        max_acceptable_entry=max_entry,
        stop_loss=sl,
        sl_basis=f"Structural 5D low / VWAP / ATR({round(atr, 2)})",
        risk_pct=risk_pct,
        target_price=target,
        reward_pct=reward_pct,
        reward_risk_ratio=rr,
        invalidation_condition=invalidation,
    )
