"""Stage 2B: Multi-Factor Market Confirmation (Price Action, Volume, Sector/Benchmark RS, Regime Alignment)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from config.settings import BASE_DIR, Settings, settings
from stage1_discovery.accumulation_detector import AccumulationFootprint, SignalClassification
from stage1_discovery.catalyst_classifier import CatalystAssessment, ReactionStatus
from stage1_discovery.macro_regime import MacroRegimeAssessment, RegimeLabel
from stage2_confirmation.intraday_vwap import IntradayVwapAssessment, analyze_intraday_vwap

SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"

MANDATORY_OPEN_CHECKS = [
    "Gap vs previous close: avoid chasing a large gap without a fresh base",
    "First 5- and 15-minute volume vs comparable historical intraday baseline",
    "Price vs VWAP and VWAP slope (rising vs falling)",
    "Relative strength vs NIFTY 50 and relevant sector index",
    "Breakout acceptance or support holding (not a brief opening spike)",
    "Bid-ask spread, traded value, and available liquidity",
    "Circuit limits, event/disclosure risk, and whether the move is already extended",
]


@dataclass
class MarketConfirmation:
    """Complete Stage 2 market confirmation profile (independent of 200 SMA)."""

    symbol: str
    current_price: float
    ret_1d_pct: float
    ret_3d_pct: float
    ret_5d_pct: float
    ret_10d_pct: float
    vol_today: float
    avg_vol_20d: float
    vol_ratio: float
    avg_turnover_cr: float
    atr_14: float
    higher_highs_lows: bool
    breakout_confirmed: bool
    vwap_info: IntradayVwapAssessment
    sector_name: str
    sector_ret_5d_pct: Optional[float]
    nifty_ret_5d_pct: Optional[float]
    outperforming_sector: bool
    outperforming_nifty: bool
    market_regime: str
    delivery_pct: Optional[float]
    institutional_flow_support: bool
    confirmation_strength: str  # "Strong" | "Developing" | "Weak" | "Extended" | "Contradicted" | "Deferred"
    summary: str
    regime_alignment: str = "Neutral"  # "Supportive" | "Neutral" | "Adverse" | "Unclear"
    signal_classification: str = SignalClassification.INSUFFICIENT_EVIDENCE.value
    sector_ret_1d_pct: Optional[float] = None
    nifty_ret_1d_pct: Optional[float] = None
    open_checks: List[str] = field(default_factory=lambda: list(MANDATORY_OPEN_CHECKS))


def _ret(series: pd.Series, bars: int) -> Optional[float]:
    if series is None or len(series) <= bars:
        return None
    now = float(series.iloc[-1])
    prev = float(series.iloc[-(bars + 1)])
    return round(((now / prev) - 1.0) * 100.0, 2) if prev > 0 else None


def _resolve_sector(symbol: str) -> str:
    if SECTOR_INDICES_PATH.exists():
        cfg = json.loads(SECTOR_INDICES_PATH.read_text(encoding="utf-8"))
        return cfg.get("stock_to_sector", {}).get(symbol.upper(), "NIFTY 50")
    return "NIFTY 50"


def evaluate_market_confirmation(
    symbol: str,
    daily_df: pd.DataFrame,
    intraday_df: Optional[pd.DataFrame],
    catalyst: CatalystAssessment,
    indices: Dict[str, pd.DataFrame],
    flows: dict,
    delivery_pct: Optional[float] = None,
    cfg: Settings = settings,
    macro_regime: Optional[MacroRegimeAssessment] = None,
    footprint: Optional[AccumulationFootprint] = None,
    session_type: str = "intraday",
) -> MarketConfirmation:
    """Evaluate all Stage 2 confirmation dimensions cleanly, respecting macro regime & VWAP non-fabrication."""
    closes = daily_df["Close"].astype(float)
    highs = daily_df["High"].astype(float)
    lows = daily_df["Low"].astype(float)
    vols = daily_df["Volume"].astype(float)

    cur_price = float(closes.iloc[-1])
    ret_1d = _ret(closes, 1) or 0.0
    ret_3d = _ret(closes, 3) or 0.0
    ret_5d = _ret(closes, 5) or 0.0
    ret_10d = _ret(closes, 10) or 0.0

    vol_today = float(vols.iloc[-1])
    avg_vol_20d = float(vols.tail(20).mean()) if len(vols) >= 10 else vol_today
    vol_ratio = round(vol_today / avg_vol_20d, 2) if avg_vol_20d > 0 else 1.0
    avg_turn_cr = round(float(((closes * vols) / 1e7).tail(20).mean()), 2)

    prev_c = closes.shift(1)
    tr = pd.concat([highs - lows, (highs - prev_c).abs(), (lows - prev_c).abs()], axis=1).max(axis=1)
    atr_14 = round(float(tr.rolling(14, min_periods=5).mean().iloc[-1]), 2)

    hh_hl = False
    if len(daily_df) >= 4:
        hh_hl = bool(highs.iloc[-1] > highs.iloc[-2] and lows.iloc[-1] >= lows.iloc[-2])
    prior_10d_high = float(highs.iloc[-11:-1].max()) if len(highs) >= 11 else float(highs.iloc[:-1].max())
    breakout = cur_price > prior_10d_high

    vwap_info = analyze_intraday_vwap(daily_df, intraday_df, cfg=cfg, session_type=session_type)

    sector_name = _resolve_sector(symbol)
    nifty_df = indices.get("NIFTY 50", pd.DataFrame())
    sector_df = indices.get(sector_name, nifty_df)

    nifty_ret_1d = _ret(nifty_df["Close"].astype(float), 1) if not nifty_df.empty else None
    nifty_ret_5d = _ret(nifty_df["Close"].astype(float), 5) if not nifty_df.empty else None
    nifty_ret_10d = _ret(nifty_df["Close"].astype(float), 10) if not nifty_df.empty else None

    sector_ret_1d = _ret(sector_df["Close"].astype(float), 1) if not sector_df.empty else None
    sector_ret_5d = _ret(sector_df["Close"].astype(float), 5) if not sector_df.empty else None

    outperf_sector = (sector_ret_5d is not None and ret_5d > sector_ret_5d) or (
        sector_ret_1d is not None and ret_1d > sector_ret_1d + 0.5
    )
    outperf_nifty = (nifty_ret_5d is not None and ret_5d > nifty_ret_5d) or (
        nifty_ret_1d is not None and ret_1d > nifty_ret_1d + 0.5
    )

    if macro_regime is not None:
        if macro_regime.regime_label in (RegimeLabel.SHOCK_DISLOCATION, RegimeLabel.BROAD_RISK_OFF):
            regime = "Bearish"
        elif macro_regime.regime_label == RegimeLabel.BROAD_RISK_ON:
            regime = "Supportive"
        else:
            regime = "Neutral"
    elif nifty_ret_5d is not None and nifty_ret_10d is not None:
        if nifty_ret_5d < -2.0 and nifty_ret_10d < -3.0:
            regime = "Bearish"
        elif nifty_ret_5d > 0.5 and nifty_ret_10d > 0.5:
            regime = "Supportive"
        else:
            regime = "Neutral"
    else:
        regime = "Neutral"

    # Regime alignment (Section 10.F)
    if macro_regime is not None and macro_regime.regime_label == RegimeLabel.SHOCK_DISLOCATION:
        if outperf_sector and outperf_nifty and ret_1d > 1.0 and (sector_ret_1d is None or sector_ret_1d >= -0.2):
            regime_alignment = "Unclear"
        else:
            regime_alignment = "Adverse"
    elif regime == "Bearish":
        regime_alignment = "Neutral" if (outperf_sector and outperf_nifty and ret_1d > 0) else "Adverse"
    elif regime == "Supportive":
        regime_alignment = "Supportive" if (outperf_sector or (sector_ret_5d is not None and sector_ret_5d >= 0)) else "Neutral"
    else:
        regime_alignment = "Supportive" if (outperf_sector and outperf_nifty) else "Neutral"

    # Institutional money flow support (strictly exclude matched two-sided deals!)
    fii_net = float(flows.get("fii_net_cr", 0.0) or 0.0)
    dii_net = float(flows.get("dii_net_cr", 0.0) or 0.0)
    deal_analysis = flows.get("deal_analysis") or []
    if deal_analysis:
        deal_buys = {
            str(d.get("symbol", "")).upper()
            for d in deal_analysis
            if d.get("net_side") in ("BUY", "NET_BUY")
        }
    else:
        deal_buys = {
            str(d.get("symbol", "")).upper()
            for d in flows.get("bulk_deals", []) + flows.get("block_deals", [])
            if str(d.get("buy_sell", "")).upper() == "BUY"
        }
    inst_support = (symbol.upper() in deal_buys) or (
        (fii_net > 0 or (fii_net + dii_net) > 0) and catalyst.improves_business_prospects
    )

    # Confirmation strength (never claim Strong VWAP confirmation if VWAP is deferred!)
    if catalyst.reaction_status in (ReactionStatus.LATE_DISCOVERY, ReactionStatus.POST_REACTION) or ret_5d > 15.0:
        strength = "Extended"
    elif vwap_info.opening_reversal or (vwap_info.has_intraday and not vwap_info.above_vwap and ret_1d < 0) or (ret_1d <= -2.0 and vol_ratio >= 1.5):
        strength = "Contradicted"
    elif vwap_info.confirmation_deferred:
        strength = "Deferred"
    elif (
        vwap_info.above_vwap
        and vwap_info.vwap_sustain_pct >= cfg.MIN_VWAP_SUSTAIN_PCT
        and vol_ratio >= cfg.MIN_VOLUME_EXPANSION_RATIO
        and (hh_hl or breakout)
        and (outperf_nifty or outperf_sector)
    ):
        strength = "Strong"
    elif vwap_info.above_vwap or vol_ratio >= 1.1 or hh_hl:
        strength = "Developing"
    else:
        strength = "Weak"

    sig_class = footprint.classification.value if footprint is not None else (
        SignalClassification.LATE_DISCOVERY.value if catalyst.reaction_status == ReactionStatus.LATE_DISCOVERY
        else (SignalClassification.POST_REACTION_FADING.value if catalyst.reaction_status == ReactionStatus.POST_REACTION
              else (SignalClassification.DISTRIBUTION_WARNING.value if catalyst.sentiment == "negative"
                    else SignalClassification.PRE_CATALYST_WATCH.value))
    )

    vwap_disp = f"VWAP Rs {vwap_info.vwap:.2f} ({vwap_info.vwap_sustain_pct:.0f}% sustained)" if vwap_info.vwap else "VWAP Deferred"
    summary = (
        f"{strength}: Price {cur_price:.2f} | {vwap_disp}, Vol {vol_ratio:.2f}x 20D avg, "
        f"5D ret {ret_5d:+.2f}% vs {sector_name} ({sector_ret_5d if sector_ret_5d is not None else 'N/A'}%), "
        f"Regime alignment: {regime_alignment}."
    )

    return MarketConfirmation(
        symbol=symbol.upper(),
        current_price=round(cur_price, 2),
        ret_1d_pct=ret_1d,
        ret_3d_pct=ret_3d,
        ret_5d_pct=ret_5d,
        ret_10d_pct=ret_10d,
        vol_today=vol_today,
        avg_vol_20d=avg_vol_20d,
        vol_ratio=vol_ratio,
        avg_turnover_cr=avg_turn_cr,
        atr_14=atr_14,
        higher_highs_lows=hh_hl,
        breakout_confirmed=breakout,
        vwap_info=vwap_info,
        sector_name=sector_name,
        sector_ret_5d_pct=sector_ret_5d,
        nifty_ret_5d_pct=nifty_ret_5d,
        outperforming_sector=outperf_sector,
        outperforming_nifty=outperf_nifty,
        market_regime=regime,
        delivery_pct=delivery_pct,
        institutional_flow_support=inst_support,
        confirmation_strength=strength,
        summary=summary,
        regime_alignment=regime_alignment,
        signal_classification=sig_class,
        sector_ret_1d_pct=sector_ret_1d,
        nifty_ret_1d_pct=nifty_ret_1d,
    )
