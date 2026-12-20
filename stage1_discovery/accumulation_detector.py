"""Stage 1E: Institutional Footprint & Early Accumulation Detector (1/3/5/10-Session Multi-Horizon)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

import pandas as pd

from config.settings import (
    BASE_DIR,
    TIER_DELIVERY_MIN_PCT,
    TIER_RET_3D_MAX_PCT,
    TIER_TURNOVER_MIN_CR,
    TIER_VOL_RATIO_MIN,
    Settings,
    settings,
)

SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"

DELIVERY_TIER_MIN = dict(TIER_DELIVERY_MIN_PCT)
VOL_TIER_MIN = dict(TIER_VOL_RATIO_MIN)
RET_3D_MAX = dict(TIER_RET_3D_MAX_PCT)
TURNOVER_TIER_MIN_CR = dict(TIER_TURNOVER_MIN_CR)


class SignalClassification(str, Enum):
    EARLY_ACCUMULATION = "EARLY ACCUMULATION"
    PRE_CATALYST_WATCH = "PRE-CATALYST WATCH"
    CONFIRMED_MOMENTUM = "CONFIRMED MOMENTUM"
    LATE_DISCOVERY = "LATE DISCOVERY"
    POST_REACTION_FADING = "POST-REACTION / FADING"
    POSSIBLE_ABSORPTION = "POSSIBLE ABSORPTION"
    DISTRIBUTION_WARNING = "DISTRIBUTION WARNING"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT EVIDENCE"


@dataclass
class UniverseScanCoverage:
    """Explicit coverage, exclusions, source, and staleness disclosure for the detector scan."""

    universe_name: str
    total_targeted: int
    total_scanned: int
    excluded_count: int
    is_full_universe_scan: bool
    data_source: str
    latest_price_date: str
    latest_delivery_date: str
    delivery_stale_sessions: int
    exclusion_reasons: List[str] = field(default_factory=list)
    missing_data_notes: List[str] = field(default_factory=list)


@dataclass
class AccumulationFootprint:
    """Multi-horizon participation, delivery, price-volume, RS, and chronology profile for one NSE stock."""

    symbol: str
    cap_tier: str
    sector_name: str
    classification: SignalClassification
    evidence_quality: str  # "High" | "Moderate" | "Low"
    latest_price: float
    latest_date: str

    # Returns across 1, 3, 5, 10 sessions
    ret_1d_pct: Optional[float]
    ret_3d_pct: Optional[float]
    ret_5d_pct: Optional[float]
    ret_10d_pct: Optional[float]

    # Volume & turnover vs 20D average
    vol_ratio_1d: Optional[float]
    vol_ratio_3d: Optional[float]
    vol_ratio_5d: Optional[float]
    vol_ratio_10d: Optional[float]
    turnover_1d_cr: Optional[float]
    avg_turnover_20d_cr: Optional[float]
    participation_tier: str  # "3x+" | "2x+" | "1.5x+" | "Normal"

    # Delivery metrics (only when official daily delivery data exists)
    delivery_pct: Optional[float]
    delivery_baseline_pct: Optional[float]
    delivery_qty_ratio: Optional[float]
    delivery_date: str
    delivery_stale_sessions: int

    # Price response, candle location, up/down volume, absorption, 200 DMA extension
    up_down_vol_ratio_5d: Optional[float]
    close_location_in_range: Optional[float]
    gap_pct: Optional[float]
    absorption_hypothesis: bool

    # Relative strength vs NIFTY and Sector
    rs_nifty_1d: Optional[float]
    rs_nifty_5d: Optional[float]
    rs_nifty_10d: Optional[float]
    rs_sector_1d: Optional[float]
    rs_sector_5d: Optional[float]
    rs_sector_10d: Optional[float]
    support_20d: Optional[float]
    resistance_20d: Optional[float]

    # F&O and disclosed deals / quarterly holdings
    fno_oi_buildup: str
    disclosed_deal_note: str
    quarterly_holding_note: str

    # Earliest-signal chronology
    first_volume_signal_date: str
    first_delivery_signal_date: str
    first_rs_signal_date: str
    first_deal_date: str
    first_news_date: str
    earliest_signal_date: str
    sessions_observed: int
    move_since_first_signal_pct: Optional[float]
    participation_preceded_news: Optional[bool]

    # Optional 200 DMA extension, structure/liquidity gates & evidence
    dist_200dma_pct: Optional[float] = None
    consecutive_vol_rising: bool = False
    supporting_evidence: List[str] = field(default_factory=list)
    contradicting_evidence: List[str] = field(default_factory=list)
    invalidation_condition: str = ""
    price_volume_hypothesis: str = ""
    cap_verified: bool = False
    index_memberships: List[str] = field(default_factory=list)
    dma_structure_ok: Optional[bool] = None
    liquidity_gate_ok: Optional[bool] = None


def _ret(series: pd.Series, bars: int) -> Optional[float]:
    if series is None or len(series) <= bars:
        return None
    now = float(series.iloc[-1])
    prev = float(series.iloc[-(bars + 1)])
    return round(((now / prev) - 1.0) * 100.0, 2) if prev > 0 else None


def _load_sector_cfg() -> dict:
    if SECTOR_INDICES_PATH.exists():
        try:
            return json.loads(SECTOR_INDICES_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _resolve_sector(symbol: str, cfg_dict: dict) -> str:
    return cfg_dict.get("stock_to_sector", {}).get(symbol.upper(), "UNMAPPED / NSE CASH")


def _resolve_cap_tier(symbol: str, fundamentals: dict, cfg_dict: dict) -> tuple[str, bool]:
    if fundamentals.get("market_cap_tier") in ("LARGE", "MID", "SMALL", "MICRO"):
        return str(fundamentals["market_cap_tier"]), bool(fundamentals.get("cap_verified", True))
    mcap = fundamentals.get("market_cap_cr")
    if mcap is not None and not pd.isna(mcap) and float(mcap) > 0:
        mc = float(mcap)
        if mc >= 20_000.0:
            return "LARGE", True
        if mc >= 5_000.0:
            return "MID", True
        if mc >= 500.0:
            return "SMALL", True
        return "MICRO", True
    cfg_t = fundamentals.get("configured_cap_tier") or cfg_dict.get("cap_tiers", {}).get(symbol.upper())
    if cfg_t in ("LARGE", "MID", "SMALL", "MICRO"):
        return str(cfg_t), True
    return "UNVERIFIED", False


def interpret_price_volume_delivery(
    ret_1d: Optional[float],
    ret_3d: Optional[float],
    vr_1d: Optional[float],
    deliv_pct: Optional[float],
    close_loc: float,
    latest_price: float,
    supp_20: float,
    consec_vol_rising: bool,
    has_deals: bool = False,
) -> tuple[str, str]:
    """2-3 session price-volume-delivery hypothesis helper (demand, absorption, distribution, transfer, churn)."""
    vr = vr_1d or 0.0
    if vr >= 1.5 and (ret_1d is not None and (ret_1d <= -1.5 or (ret_1d < 0 and close_loc < 0.35))):
        return (
            "DISTRIBUTION",
            f"Supply hypothesis: elevated {vr:.2f}x volume paired with weak close ({ret_1d:+.2f}%, CLV {close_loc:.2f}).",
        )
    if vr >= 1.8 and deliv_pct is not None and deliv_pct < 25.0:
        return (
            "CHURN",
            f"Intraday churn hypothesis: {vr:.2f}x volume with only {deliv_pct:.1f}% delivery (<25%).",
        )
    if has_deals and vr >= 2.0 and (not consec_vol_rising):
        return (
            "TRANSFER",
            f"Possible portfolio/block transfer hypothesis: {vr:.2f}x volume coinciding with disclosed deal without multi-day buildup.",
        )
    if vr >= 1.8 and (ret_1d is not None and -1.2 <= ret_1d <= 1.2) and close_loc >= 0.45 and latest_price > supp_20 and (deliv_pct is None or deliv_pct >= 45.0):
        return (
            "ABSORPTION",
            f"Possible absorption hypothesis: {vr:.2f}x volume compressed within {ret_1d:+.2f}% holding above Rs {supp_20:.2f}.",
        )
    if vr >= 1.3 and (ret_1d is not None and ret_1d > 0) and close_loc >= 0.50 and (consec_vol_rising or (deliv_pct is not None and deliv_pct >= 50.0)):
        return (
            "DEMAND",
            f"Constructive demand hypothesis: {vr:.2f}x volume, positive close ({ret_1d:+.2f}%), 3D {ret_3d if ret_3d is not None else 'N/A'}%.",
        )
    return ("ORDINARY", "Normal / inconclusive 2-3 session price-volume-delivery behaviour.")


def _classify_fno_oi(price_chg_pct: Optional[float], oi_chg_pct: Optional[float]) -> str:
    if price_chg_pct is None or oi_chg_pct is None:
        return "N/A (F&O OI unavailable)"
    if price_chg_pct > 0 and oi_chg_pct > 0:
        return f"Long Build-Up (Price {price_chg_pct:+.2f}%, OI {oi_chg_pct:+.2f}%)"
    if price_chg_pct < 0 and oi_chg_pct > 0:
        return f"Short Build-Up (Price {price_chg_pct:+.2f}%, OI {oi_chg_pct:+.2f}%)"
    if price_chg_pct > 0 and oi_chg_pct < 0:
        return f"Short Covering (Price {price_chg_pct:+.2f}%, OI {oi_chg_pct:+.2f}%)"
    if price_chg_pct < 0 and oi_chg_pct < 0:
        return f"Long Unwinding (Price {price_chg_pct:+.2f}%, OI {oi_chg_pct:+.2f}%)"
    return "Flat / Neutral OI"


def _fmt_dt(val: object) -> str:
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    if not s:
        return ""
    is_iso = len(s) >= 10 and s[:4].isdigit() and s[4] == "-"
    parsed = pd.to_datetime(s, errors="coerce", dayfirst=not is_iso)
    if not pd.isna(parsed):
        return parsed.strftime("%Y-%m-%d")
    return s[:10]


def analyze_stock_footprint(
    symbol: str,
    daily_df: pd.DataFrame,
    indices: Dict[str, pd.DataFrame],
    delivery_info: Optional[dict] = None,
    event: Optional[dict] = None,
    fundamentals: Optional[dict] = None,
    deal_summaries: Optional[List[dict]] = None,
    fno_oi_info: Optional[dict] = None,
    external_screen_info: Optional[dict] = None,
    latest_market_date: str = "",
    cfg: Settings = settings,
) -> AccumulationFootprint:
    """
    Build a multi-horizon (1/3/5/10-session) institutional-footprint & early-accumulation profile.
    Tightly enforces consecutive rising volume, controlled 3D return by cap tier,
    delivery % >= tier threshold, and <= +6% from 200 DMA before labeling EARLY ACCUMULATION.
    """
    sym = symbol.upper()
    fund = fundamentals or {}
    ev = event or {}
    ext = external_screen_info or {}
    sec_cfg = _load_sector_cfg()
    sector_name = str(fund.get("sector") or _resolve_sector(sym, sec_cfg))
    resolved_cap, resolved_verified = _resolve_cap_tier(sym, fund, sec_cfg)
    if ev.get("cap_tier") in ("LARGE", "MID", "SMALL", "MICRO"):
        cap_tier = str(ev["cap_tier"]).upper()
        cap_verified = True
    elif ext.get("cap_tier") in ("LARGE", "MID", "SMALL", "MICRO"):
        cap_tier = str(ext["cap_tier"]).upper()
        cap_verified = True
    else:
        cap_tier = resolved_cap
        cap_verified = resolved_verified
    index_memberships: List[str] = list(fund.get("index_memberships") or [])
    if not index_memberships and sector_name != "UNMAPPED / NSE CASH":
        index_memberships = [sector_name]

    if daily_df is None or daily_df.empty or len(daily_df) < 6:
        ext_vr = ext.get("vol_ratio_1d")
        ext_ret_1d = ext.get("ret_1d_pct")
        ext_ret_1w = ext.get("ret_5d_pct")
        deliv = delivery_info.get("delivery_pct") if isinstance(delivery_info, dict) else None
        deliv_ratio = delivery_info.get("delivery_qty_ratio") if isinstance(delivery_info, dict) else None
        deliv_date = str(delivery_info.get("date", "")) if isinstance(delivery_info, dict) else ""

        return AccumulationFootprint(
            symbol=sym,
            cap_tier=cap_tier,
            sector_name=sector_name,
            classification=SignalClassification.INSUFFICIENT_EVIDENCE,
            evidence_quality="Low",
            latest_price=float(ext.get("price") or 0.0),
            latest_date=latest_market_date or deliv_date or "Unknown",
            ret_1d_pct=ext_ret_1d,
            ret_3d_pct=None,
            ret_5d_pct=ext_ret_1w,
            ret_10d_pct=None,
            vol_ratio_1d=ext_vr,
            vol_ratio_3d=None,
            vol_ratio_5d=None,
            vol_ratio_10d=None,
            turnover_1d_cr=None,
            avg_turnover_20d_cr=None,
            participation_tier="Normal",
            delivery_pct=deliv,
            delivery_baseline_pct=None,
            delivery_qty_ratio=deliv_ratio,
            delivery_date=deliv_date,
            delivery_stale_sessions=0,
            up_down_vol_ratio_5d=None,
            close_location_in_range=None,
            gap_pct=None,
            absorption_hypothesis=False,
            rs_nifty_1d=None,
            rs_nifty_5d=None,
            rs_nifty_10d=None,
            rs_sector_1d=None,
            rs_sector_5d=None,
            rs_sector_10d=None,
            support_20d=None,
            resistance_20d=None,
            fno_oi_buildup="N/A (F&O OI unavailable)",
            disclosed_deal_note="None verified in current snapshot",
            quarterly_holding_note="Quarterly FII/MF holding changes unavailable (lagging evidence, not daily flow).",
            first_volume_signal_date="",
            first_delivery_signal_date="",
            first_rs_signal_date="",
            first_deal_date="",
            first_news_date="",
            earliest_signal_date="",
            sessions_observed=0,
            move_since_first_signal_pct=None,
            participation_preceded_news=None,
            supporting_evidence=[],
            contradicting_evidence=["Complete 1/3/5/10-session OHLCV history unavailable."],
            invalidation_condition="Obtain complete OHLCV and delivery history.",
            price_volume_hypothesis="INSUFFICIENT",
            cap_verified=cap_verified,
            index_memberships=index_memberships,
            dma_structure_ok=None,
            liquidity_gate_ok=None,
        )

    closes = pd.to_numeric(daily_df["Close"], errors="coerce").dropna()
    opens = pd.to_numeric(daily_df["Open"], errors="coerce").reindex(closes.index)
    highs = pd.to_numeric(daily_df["High"], errors="coerce").reindex(closes.index)
    lows = pd.to_numeric(daily_df["Low"], errors="coerce").reindex(closes.index)
    vols = pd.to_numeric(daily_df["Volume"], errors="coerce").reindex(closes.index).fillna(0.0)

    latest_price = round(float(closes.iloc[-1]), 2)
    latest_dt = _fmt_dt(closes.index[-1])

    ret_1d = _ret(closes, 1)
    ret_3d = _ret(closes, 3)
    ret_5d = _ret(closes, 5)
    ret_10d = _ret(closes, 10)

    # 50/200 DMA structure & extension check
    sma_50: Optional[float] = float(closes.tail(50).mean()) if len(closes) >= 50 else None
    dist_200dma: Optional[float] = None
    if len(closes) >= 180:
        sma_200 = float(closes.tail(200).mean())
        if sma_200 > 0:
            dist_200dma = round(((latest_price / sma_200) - 1.0) * 100.0, 2)

    base_vols = vols.iloc[-21:-1] if len(vols) >= 21 else vols.iloc[:-1]
    adv20 = float(base_vols.mean()) if not base_vols.empty else float(vols.mean())
    turn_series = (closes * vols) / 1e7
    avg_turn_20d = round(float(turn_series.iloc[-21:-1].mean()), 2) if len(turn_series) >= 21 else round(float(turn_series.mean()), 2)
    turn_1d = round(float(turn_series.iloc[-1]), 2)

    vr_1d = round(float(vols.iloc[-1]) / adv20, 2) if adv20 > 0 else None
    vr_prev1 = round(float(vols.iloc[-2]) / adv20, 2) if adv20 > 0 and len(vols) >= 2 else None
    vr_3d = round(float(vols.tail(3).mean()) / adv20, 2) if adv20 > 0 and len(vols) >= 3 else None
    vr_5d = round(float(vols.tail(5).mean()) / adv20, 2) if adv20 > 0 and len(vols) >= 5 else None
    vr_10d = round(float(vols.tail(10).mean()) / adv20, 2) if adv20 > 0 and len(vols) >= 10 else None

    # Consecutive 2-3 session rising volume check
    consec_vol_rising = False
    if len(vols) >= 3 and adv20 > 0:
        v3, v2, v1 = float(vols.iloc[-3]), float(vols.iloc[-2]), float(vols.iloc[-1])
        consec_vol_rising = bool(
            (v3 < v2 < v1 and (v1 / adv20) >= 1.25)
            or ((v2 / adv20) >= 1.25 and v1 > v2 and (v1 / adv20) >= 1.5)
        )

    if (vr_1d or 0.0) >= cfg.UNUSUAL_VOL_HIGH:
        p_tier = "3x+"
    elif (vr_1d or 0.0) >= cfg.UNUSUAL_VOL_MED:
        p_tier = "2x+"
    elif (vr_1d or 0.0) >= cfg.UNUSUAL_VOL_LOW:
        p_tier = "1.5x+"
    else:
        p_tier = "Normal"

    hi_1 = float(highs.iloc[-1])
    lo_1 = float(lows.iloc[-1])
    close_loc = round((latest_price - lo_1) / (hi_1 - lo_1), 2) if hi_1 > lo_1 else 0.5
    prev_c = float(closes.iloc[-2]) if len(closes) >= 2 else latest_price
    gap_pct = round(((float(opens.iloc[-1]) - prev_c) / prev_c) * 100.0, 2) if prev_c > 0 else 0.0

    chg_5 = closes.diff().tail(5)
    vol_5 = vols.tail(5)
    up_vol = float(vol_5[chg_5 > 0].sum())
    dn_vol = float(vol_5[chg_5 < 0].sum())
    up_dn_ratio = round(up_vol / dn_vol, 2) if dn_vol > 0 else (round(up_vol / max(adv20, 1.0), 2) if up_vol > 0 else None)

    deliv_pct: Optional[float] = None
    deliv_base: Optional[float] = None
    deliv_qty_ratio: Optional[float] = None
    deliv_date = ""
    deliv_stale = 0
    if isinstance(delivery_info, dict):
        deliv_pct = delivery_info.get("delivery_pct")
        deliv_base = delivery_info.get("baseline_pct")
        deliv_qty_ratio = delivery_info.get("delivery_qty_ratio")
        deliv_date = str(delivery_info.get("date") or "")
        if deliv_date and latest_dt and deliv_date < latest_dt:
            deliv_stale = 1
    elif isinstance(delivery_info, (int, float)):
        deliv_pct = float(delivery_info)
        deliv_date = latest_dt

    nifty_df = indices.get("NIFTY 50", pd.DataFrame())
    sector_df = indices.get(sector_name, pd.DataFrame())
    n_c = pd.to_numeric(nifty_df["Close"], errors="coerce").dropna() if not nifty_df.empty else pd.Series(dtype=float)
    s_c = pd.to_numeric(sector_df["Close"], errors="coerce").dropna() if not sector_df.empty else pd.Series(dtype=float)

    rs_n_1 = round(ret_1d - _ret(n_c, 1), 2) if ret_1d is not None and _ret(n_c, 1) is not None else None
    rs_n_5 = round(ret_5d - _ret(n_c, 5), 2) if ret_5d is not None and _ret(n_c, 5) is not None else None
    rs_n_10 = round(ret_10d - _ret(n_c, 10), 2) if ret_10d is not None and _ret(n_c, 10) is not None else None

    rs_s_1 = round(ret_1d - _ret(s_c, 1), 2) if ret_1d is not None and _ret(s_c, 1) is not None else None
    rs_s_5 = round(ret_5d - _ret(s_c, 5), 2) if ret_5d is not None and _ret(s_c, 5) is not None else None
    rs_s_10 = round(ret_10d - _ret(s_c, 10), 2) if ret_10d is not None and _ret(s_c, 10) is not None else None

    supp_20 = round(float(lows.tail(20).min()), 2)
    res_20 = round(float(highs.tail(20).max()), 2)

    sym_deals = [d for d in (deal_summaries or []) if d.get("symbol") == sym]
    if sym_deals:
        deal_note = "; ".join(f"{d['disclosed_activity']} ({d['interpretation']})" for d in sym_deals)
        first_deal_dt = sym_deals[0].get("trade_date") or latest_dt
    else:
        deal_note = "No disclosed bulk/block deals in current exchange feed."
        first_deal_dt = ""

    oi_chg = fno_oi_info.get("oi_change_pct") if isinstance(fno_oi_info, dict) else None
    fno_note = _classify_fno_oi(ret_1d, oi_chg)

    roll_adv20 = vols.shift(1).rolling(20, min_periods=5).mean().fillna(adv20)
    tail_idx = closes.index[-10:] if len(closes) >= 10 else closes.index
    first_vol_dt = ""
    first_rs_dt = ""
    for idx in tail_idx:
        b_v = float(roll_adv20.loc[idx])
        if b_v > 0 and (float(vols.loc[idx]) / b_v) >= 1.5 and not first_vol_dt:
            first_vol_dt = _fmt_dt(idx)
        if not n_c.empty and idx in n_c.index:
            pos = closes.index.get_loc(idx)
            npos = n_c.index.get_loc(idx)
            if isinstance(pos, int) and isinstance(npos, int) and pos > 0 and npos > 0:
                s_r = (float(closes.iloc[pos]) / float(closes.iloc[pos - 1]) - 1.0) * 100.0
                n_r = (float(n_c.iloc[npos]) / float(n_c.iloc[npos - 1]) - 1.0) * 100.0
                if s_r - n_r >= 1.0 and not first_rs_dt:
                    first_rs_dt = _fmt_dt(idx)

    tier_deliv_min = DELIVERY_TIER_MIN.get(cap_tier, 55.0)
    tier_vol_min = VOL_TIER_MIN.get(cap_tier, 1.5)
    tier_3d_max = RET_3D_MAX.get(cap_tier, 6.0)

    first_deliv_dt = deliv_date if (deliv_pct is not None and deliv_pct >= tier_deliv_min) else ""
    raw_news_dt = str(ev.get("broadcast_time", "")) if ev.get("headline") and ev.get("category") != "pre_news_activity" else ""
    first_news_dt = _fmt_dt(raw_news_dt) if raw_news_dt else ""
    candidate_dates = [d for d in (first_vol_dt, first_deliv_dt, first_rs_dt, first_deal_dt) if d]
    earliest_sig_dt = min(candidate_dates) if candidate_dates else ""

    sessions_obs = 0
    move_since = None
    if earliest_sig_dt:
        dt_strs = [_fmt_dt(i) for i in closes.index]
        if earliest_sig_dt in dt_strs:
            pos = dt_strs.index(earliest_sig_dt)
            sessions_obs = len(dt_strs) - pos
            base_p = float(closes.iloc[pos])
            if base_p > 0:
                move_since = round(((latest_price / base_p) - 1.0) * 100.0, 2)

    # Strictly compare chronology ONLY when an actual news catalyst exists
    preceded_news: Optional[bool] = None
    if earliest_sig_dt and first_news_dt:
        preceded_news = earliest_sig_dt < first_news_dt

    # Absorption hypothesis requires elevated volume (>=1.8x), tight flat close, upper/mid close, and >=45% delivery if available
    deliv_abs_ok = deliv_pct is None or deliv_pct >= 45.0
    absorption = bool(
        (vr_1d or 0.0) >= 1.8
        and (ret_1d is not None and -1.2 <= ret_1d <= 1.2)
        and close_loc >= 0.45
        and latest_price > supp_20
        and deliv_abs_ok
    )

    has_verified_catalyst = bool(ev.get("verified_exchange_filing"))
    has_company_news = bool(ev.get("headline")) and ev.get("category") != "pre_news_activity" and not ev.get("is_thematic_lead")
    is_neg_event = ev.get("sentiment") == "negative" or ev.get("category") == "negative_event"

    supporting: List[str] = []
    contradicting: List[str] = []

    if (vr_1d or 0.0) >= tier_vol_min:
        supporting.append(f"Volume {vr_1d:.2f}x 20D avg (Turnover Rs {turn_1d:.2f} Cr vs avg Rs {avg_turn_20d:.2f} Cr).")
    if consec_vol_rising:
        supporting.append("Volume rose over 2-3 consecutive sessions.")
    if deliv_pct is not None and deliv_pct >= tier_deliv_min:
        stale_txt = f" [stale by {deliv_stale} session]" if deliv_stale else ""
        supporting.append(f"Delivery {deliv_pct:.1f}% >= {tier_deliv_min:.0f}% {cap_tier} threshold{stale_txt} (indirect indicator only).")
    if rs_n_5 is not None and rs_n_5 > 0:
        supporting.append(f"5D Relative Strength vs NIFTY: {rs_n_5:+.2f}%.")
    if sym_deals:
        supporting.append(f"Disclosed deal check: {deal_note}")

    pv_hyp_label, pv_hyp_note = interpret_price_volume_delivery(
        ret_1d=ret_1d,
        ret_3d=ret_3d,
        vr_1d=vr_1d,
        deliv_pct=deliv_pct,
        close_loc=close_loc,
        latest_price=latest_price,
        supp_20=supp_20,
        consec_vol_rising=consec_vol_rising,
        has_deals=bool(sym_deals),
    )

    not_extended_200dma = dist_200dma is None or dist_200dma <= 6.0
    not_deep_below_200dma = dist_200dma is None or dist_200dma >= -5.0
    above_50dma_zone = (sma_50 is None) or (latest_price >= sma_50 * 0.97)
    dma_structure_ok = bool(not_extended_200dma and not_deep_below_200dma and above_50dma_zone)

    min_turn_cr = TURNOVER_TIER_MIN_CR.get(cap_tier, 3.0)
    liquidity_gate_ok = avg_turn_20d >= min_turn_cr
    if not liquidity_gate_ok:
        contradicting.append(f"20D avg turnover Rs {avg_turn_20d:.2f} Cr < {cap_tier} gate (Rs {min_turn_cr:.1f} Cr).")

    deliv_meets_tier = deliv_pct is not None and deliv_pct >= tier_deliv_min and deliv_stale == 0

    if is_neg_event or pv_hyp_label == "DISTRIBUTION" or ((vr_1d or 0.0) >= 1.5 and (ret_1d or 0.0) <= -2.0):
        classification = SignalClassification.DISTRIBUTION_WARNING
        contradicting.append(f"High-volume weakness / distribution signature: 1D {ret_1d}%, Vol {vr_1d}x.")
    elif ev.get("post_news_reversal") or (gap_pct > 1.2 and (ret_1d or 0.0) < -1.0 and close_loc < 0.35):
        classification = SignalClassification.POST_REACTION_FADING
        contradicting.append(f"Gap-up fade / weakening follow-through (gap {gap_pct:+.2f}%).")
    elif (ret_5d is not None and ret_5d >= 15.0) or (ret_10d is not None and ret_10d >= 20.0) or (
        cap_tier == "LARGE" and ret_5d is not None and ret_5d >= 8.0 and (vr_1d or 0.0) >= 2.0
    ):
        classification = SignalClassification.LATE_DISCOVERY
        contradicting.append(f"Substantial prior expansion already occurred (5D {ret_5d}%, 10D {ret_10d}%).")
    elif has_verified_catalyst and (vr_1d or 0.0) >= 1.25 and (ret_1d or 0.0) >= 1.0 and close_loc >= 0.55:
        classification = SignalClassification.CONFIRMED_MOMENTUM
    elif (
        not has_verified_catalyst
        and consec_vol_rising
        and (vr_1d or 0.0) >= tier_vol_min
        and (ret_3d is not None and 0.5 <= ret_3d <= tier_3d_max)
        and deliv_meets_tier
        and dma_structure_ok
        and liquidity_gate_ok
        and (rs_n_5 is None or rs_n_5 > 0)
        and (up_dn_ratio is None or up_dn_ratio >= 1.2)
    ):
        classification = SignalClassification.EARLY_ACCUMULATION
        supporting.append(
            f"Strict multi-session & DMA structure criteria met ({cap_tier}): rising volume, controlled 3D {ret_3d:+.2f}% (<= +{tier_3d_max:.0f}%), "
            f"delivery {deliv_pct:.1f}%, and constructive 50/200 DMA structure; institutional identity remains unconfirmed."
        )
    elif absorption:
        classification = SignalClassification.POSSIBLE_ABSORPTION
        supporting.append("Hypothesis only: elevated turnover (>=1.8x) with limited downside and support holding; requires follow-through.")
    elif has_verified_catalyst or has_company_news or ((vr_1d or 0.0) >= tier_vol_min):
        classification = SignalClassification.PRE_CATALYST_WATCH
        if not dma_structure_ok:
            contradicting.append("DMA structure gate failed for EARLY ACCUMULATION (extended or below 50/200 DMA zone); routed to investigation.")
        if pv_hyp_label in ("CHURN", "TRANSFER"):
            contradicting.append(pv_hyp_note)
    else:
        classification = SignalClassification.INSUFFICIENT_EVIDENCE
        if dist_200dma is not None and dist_200dma > 6.0:
            contradicting.append(f"Price is +{dist_200dma:.1f}% above 200 DMA (> +6% extension limit).")
        elif not dma_structure_ok:
            contradicting.append("Price structure below 50/200 DMA support zone.")
        if deliv_pct is not None and deliv_pct < tier_deliv_min:
            contradicting.append(f"Delivery {deliv_pct:.1f}% is below {cap_tier} tier threshold ({tier_deliv_min:.0f}%).")
        if not consec_vol_rising:
            contradicting.append("No 2-3 session consecutive rising volume buildup.")

    if pv_hyp_label not in ("ORDINARY", "DISTRIBUTION") and pv_hyp_note not in supporting and pv_hyp_note not in contradicting:
        supporting.append(pv_hyp_note)

    if deliv_pct is None:
        contradicting.append("Official daily delivery % unavailable in current feed.")
    elif deliv_stale > 0:
        contradicting.append(f"Delivery data ({deliv_date}) is stale by {deliv_stale} completed session relative to {latest_dt}.")

    eq = "High" if (len(supporting) >= 3 and deliv_meets_tier) else ("Moderate" if len(supporting) >= 2 else "Low")
    inval = f"Invalidated on close below 20D support Rs {supp_20:.2f} on rising volume, RS breakdown vs NIFTY/{sector_name}, or negative catalyst contradiction."

    return AccumulationFootprint(
        symbol=sym,
        cap_tier=cap_tier,
        sector_name=sector_name,
        classification=classification,
        evidence_quality=eq,
        latest_price=latest_price,
        latest_date=latest_dt,
        ret_1d_pct=ret_1d,
        ret_3d_pct=ret_3d,
        ret_5d_pct=ret_5d,
        ret_10d_pct=ret_10d,
        vol_ratio_1d=vr_1d,
        vol_ratio_3d=vr_3d,
        vol_ratio_5d=vr_5d,
        vol_ratio_10d=vr_10d,
        turnover_1d_cr=turn_1d,
        avg_turnover_20d_cr=avg_turn_20d,
        participation_tier=p_tier,
        delivery_pct=deliv_pct,
        delivery_baseline_pct=deliv_base,
        delivery_qty_ratio=deliv_qty_ratio,
        delivery_date=deliv_date,
        delivery_stale_sessions=deliv_stale,
        up_down_vol_ratio_5d=up_dn_ratio,
        close_location_in_range=close_loc,
        gap_pct=gap_pct,
        absorption_hypothesis=absorption,
        rs_nifty_1d=rs_n_1,
        rs_nifty_5d=rs_n_5,
        rs_nifty_10d=rs_n_10,
        rs_sector_1d=rs_s_1,
        rs_sector_5d=rs_s_5,
        rs_sector_10d=rs_s_10,
        support_20d=supp_20,
        resistance_20d=res_20,
        fno_oi_buildup=fno_note,
        disclosed_deal_note=deal_note,
        quarterly_holding_note="Quarterly FII/MF holding changes unavailable (lagging evidence, not daily flow).",
        first_volume_signal_date=first_vol_dt,
        first_delivery_signal_date=first_deliv_dt,
        first_rs_signal_date=first_rs_dt,
        first_deal_date=first_deal_dt,
        first_news_date=first_news_dt,
        earliest_signal_date=earliest_sig_dt,
        sessions_observed=sessions_obs,
        move_since_first_signal_pct=move_since,
        participation_preceded_news=preceded_news,
        dist_200dma_pct=dist_200dma,
        consecutive_vol_rising=consec_vol_rising,
        supporting_evidence=supporting,
        contradicting_evidence=contradicting,
        invalidation_condition=inval,
        price_volume_hypothesis=pv_hyp_label,
        cap_verified=cap_verified,
        index_memberships=index_memberships,
        dma_structure_ok=dma_structure_ok,
        liquidity_gate_ok=liquidity_gate_ok,
    )


def scan_universe_footprints(
    daily_map: Dict[str, pd.DataFrame],
    indices: Dict[str, pd.DataFrame],
    events_by_symbol: Optional[Dict[str, dict]] = None,
    delivery_map: Optional[Dict[str, object]] = None,
    fundamentals: Optional[Dict[str, dict]] = None,
    deal_summaries: Optional[List[dict]] = None,
    external_screens: Optional[Dict[str, dict]] = None,
    universe_name: str = "Configured NSE Research Watchlist",
    total_targeted: Optional[int] = None,
    data_source: str = "Yahoo Finance / Local OHLCV Cache",
    latest_delivery_date: str = "",
    cfg: Settings = settings,
) -> tuple[UniverseScanCoverage, List[AccumulationFootprint]]:
    """Scan all provided symbols, returning honest coverage metadata + multi-horizon footprints."""
    ev_map = {k.upper(): v for k, v in (events_by_symbol or {}).items()}
    deliv_map = {k.upper(): v for k, v in (delivery_map or {}).items()}
    fund_map = {k.upper(): v for k, v in (fundamentals or {}).items()}
    ext_map = {k.upper(): v for k, v in (external_screens or {}).items()}

    all_syms = sorted(set(daily_map.keys()) | set(ev_map.keys()) | set(ext_map.keys()))
    targeted = total_targeted if total_targeted is not None else len(all_syms)

    latest_price_dates: List[str] = []
    footprints: List[AccumulationFootprint] = []
    excluded = 0
    exclusion_reasons: List[str] = []

    for sym in all_syms:
        df = daily_map.get(sym, pd.DataFrame())
        if not df.empty:
            latest_price_dates.append(_fmt_dt(df.index[-1]))
        elif sym not in ext_map:
            excluded += 1
            exclusion_reasons.append(f"{sym}: missing OHLCV history")
            continue

    latest_price_dt = max(latest_price_dates) if latest_price_dates else ""
    stale_deliv = 1 if (latest_delivery_date and latest_price_dt and latest_delivery_date < latest_price_dt) else 0

    for sym in all_syms:
        df = daily_map.get(sym, pd.DataFrame())
        if df.empty and sym not in ext_map:
            continue
        raw_d = deliv_map.get(sym)
        d_info = raw_d if isinstance(raw_d, dict) else ({"delivery_pct": float(raw_d), "date": latest_delivery_date or latest_price_dt} if raw_d is not None else None)
        fp = analyze_stock_footprint(
            symbol=sym,
            daily_df=df,
            indices=indices,
            delivery_info=d_info,
            event=ev_map.get(sym),
            fundamentals=fund_map.get(sym),
            deal_summaries=deal_summaries,
            external_screen_info=ext_map.get(sym),
            latest_market_date=latest_price_dt,
            cfg=cfg,
        )
        footprints.append(fp)

    missing_notes: List[str] = []
    if stale_deliv > 0:
        missing_notes.append(
            f"Latest delivery data ({latest_delivery_date}) is stale by {stale_deliv} completed session relative to {latest_price_dt}; must not be used as current-session confirmation."
        )
    if not latest_delivery_date and not any(fp.delivery_pct is not None for fp in footprints):
        missing_notes.append("Official daily delivery % unavailable for scanned candidates.")

    is_full = targeted >= 1500 and len(footprints) >= 1500
    coverage = UniverseScanCoverage(
        universe_name=universe_name,
        total_targeted=targeted,
        total_scanned=len(footprints),
        excluded_count=excluded,
        is_full_universe_scan=is_full,
        data_source=data_source,
        latest_price_date=latest_price_dt or "Unavailable",
        latest_delivery_date=latest_delivery_date or ("Same as price" if any(fp.delivery_pct is not None for fp in footprints) else "Unavailable"),
        delivery_stale_sessions=stale_deliv,
        exclusion_reasons=exclusion_reasons[:10],
        missing_data_notes=missing_notes,
    )
    return coverage, footprints
