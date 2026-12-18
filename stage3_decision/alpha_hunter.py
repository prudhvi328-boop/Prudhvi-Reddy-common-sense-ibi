"""Daily Common Sense Alpha Hunter ('Beyond the Rulebook' Asymmetric Discovery).

Synthesizes:
  - Multi-horizon IBI Footprints (volume, delivery, RS, 200 DMA distance, chronology)
  - Live GreyOak Capital NSE Unusual Volume Movers
  - Existing Catalyst & Trade Plan Risk/Reward

Goal: Hunt the best daily asymmetric opportunities with explicit invalidation & defined risk
("No risk, no return" — calculated asymmetry, never reckless chasing of -BZ penny spikes
or overextended late-discovery rallies).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import pandas as pd

from stage1_discovery.greyoak_movers import GreyOakMoverItem, greyoak_stock_url


@dataclass
class AlphaHuntCandidate:
    rank: int
    symbol: str
    greyoak_url: str
    hunt_archetype: str
    conviction_tier: str  # HIGH CONVICTION HUNT | TACTICAL ASYMMETRIC | WATCHLIST DISCOVERY
    cap_tier: str
    sector: str
    price: Optional[float]
    ret_1d_pct: Optional[float]
    ret_5d_pct: Optional[float]
    rvol_1d: Optional[float]
    delivery_pct: Optional[float]
    rs_nifty_5d: Optional[float]
    dist_200dma_pct: Optional[float]
    rr_ratio: Optional[float]
    why_hunt_today: str
    asymmetric_edge: str
    what_could_go_wrong: str
    source_origin: str  # IBI Footprint | GreyOak Unusual Volume | Both


def _num(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def hunt_best_daily_stocks(
    footprints: List[Dict[str, Any]],
    decisions_df: Optional[pd.DataFrame] = None,
    greyoak_items: Optional[List[GreyOakMoverItem]] = None,
    nifty_1d_pct: Optional[float] = None,
    top_n: int = 12,
) -> List[AlphaHuntCandidate]:
    """Identify today's highest-asymmetry daily hunt candidates across IBI + GreyOak Unusual Volume."""
    dec_map: Dict[str, Dict[str, Any]] = {}
    if decisions_df is not None and not decisions_df.empty and "Stock" in decisions_df.columns:
        for _, row in decisions_df.iterrows():
            dec_map[str(row["Stock"]).upper()] = row.to_dict()

    go_map: Dict[str, GreyOakMoverItem] = {}
    for item in greyoak_items or []:
        if item.is_quality_eligible:
            go_map[item.symbol.upper()] = item

    fp_map: Dict[str, Dict[str, Any]] = {
        str(fp.get("symbol", "")).upper(): fp for fp in footprints if fp.get("symbol")
    }

    all_symbols = sorted(set(fp_map.keys()) | set(go_map.keys()))
    scored_candidates: List[tuple[float, AlphaHuntCandidate]] = []

    for sym in all_symbols:
        fp = fp_map.get(sym, {})
        go = go_map.get(sym)
        dec = dec_map.get(sym, {})

        cls = str(fp.get("classification", "")).upper()
        # Filter out traps: distribution warnings, fading post-reaction, and negative catalysts
        if cls in ("DISTRIBUTION WARNING", "POST-REACTION / FADING"):
            continue
        if str(dec.get("Decision", "")).upper() == "AVOID" and cls == "LATE DISCOVERY":
            continue

        price = _num(fp.get("latest_price")) or (go.price if go else None)
        if price is not None and price < 50.0:
            continue

        r1 = _num(fp.get("ret_1d_pct")) if fp else (go.change_1d_pct if go else None)
        r3 = _num(fp.get("ret_3d_pct"))
        r5 = _num(fp.get("ret_5d_pct"))
        rvol = _num(fp.get("vol_ratio_1d")) or (go.rvol_ratio if go else None)
        deliv = _num(fp.get("delivery_pct"))
        rs_n5 = _num(fp.get("rs_nifty_5d"))
        rs_s5 = _num(fp.get("rs_sector_5d"))
        dma200 = _num(fp.get("dist_200dma_pct"))
        clv = _num(fp.get("close_location_in_range"))
        rr = _num(dec.get("RR"))
        cap_tier = str(fp.get("cap_tier") or dec.get("Cap_Tier") or "NSE")
        sector = str(fp.get("sector_name") or (go.sector if go else "Unknown"))

        if (rvol is None or rvol < 1.35) and go is None and cls not in ("EARLY ACCUMULATION", "POSSIBLE ABSORPTION", "CONFIRMED MOMENTUM"):
            continue

        # Reject extreme 5D overextension (> +18% in 5 sessions = chasing)
        if r5 is not None and r5 > 18.0:
            continue

        edge_score = 0.0
        archetypes: List[str] = []
        reasons: List[str] = []

        # 1. Coiled Spring / Pre-News Footprint
        if cls in ("EARLY ACCUMULATION", "POSSIBLE ABSORPTION") or (
            rvol is not None and rvol >= 1.5 and (deliv is None or deliv >= 52.0) and (r3 is not None and 0.0 <= r3 <= 7.0)
        ):
            archetypes.append("Coiled Spring (Stealth Footprint)")
            edge_score += 3.0
            if deliv is not None and deliv >= 55.0:
                edge_score += 1.5
                reasons.append(f"Delivery {deliv:.1f}% shows strong hand absorption")
            if fp.get("participation_preceded_news"):
                edge_score += 1.2
                reasons.append("Volume/delivery preceded news catalyst")

        # 2. GreyOak Live Unusual Volume Surge
        if go is not None:
            archetypes.append("GreyOak Unusual Volume Discovery")
            edge_score += 2.5
            if go.rvol_ratio is not None and go.rvol_ratio >= 3.0:
                edge_score += 1.5
            reasons.append(f"Live NSE Unusual Vol {go.rvol_display} ({go.change_1d_pct:+.2f}%)" if go.change_1d_pct is not None else f"Live NSE Unusual Vol {go.rvol_display}")

        # 3. Red-Tape Resilience (Contrarian RS Leader)
        if (nifty_1d_pct is not None and nifty_1d_pct < 0 and (r1 or 0) > 0.5) or ((rs_n5 or 0) >= 2.5):
            archetypes.append("Contrarian RS Leader")
            edge_score += 2.0
            reasons.append(f"Outperforming broad tape (5D RS vs Nifty {rs_n5:+.2f}%)" if rs_n5 is not None else "Positive on negative market tape")

        # 4. Asymmetric Catalyst + R:R Setup
        if cls == "CONFIRMED MOMENTUM" or (rr is not None and rr >= 1.8 and str(dec.get("Catalyst_Quality", "")) in ("High", "Moderate")):
            archetypes.append("Asymmetric Catalyst R:R")
            edge_score += 2.2
            if rr is not None:
                reasons.append(f"Defined Risk/Reward {rr:.2f}:1 with {dec.get('Catalyst_Quality')} catalyst")

        if not archetypes:
            archetypes.append("Unusual Participation Watch")
            edge_score += 1.0

        # Quality & structural bonuses / penalties
        if rvol is not None and rvol >= 2.0:
            edge_score += 1.2
            reasons.append(f"RVOL {rvol:.2f}x 20D avg")
        if clv is not None and clv >= 0.35:
            edge_score += 0.8
            reasons.append("Strong candle close in upper range")
        if dma200 is not None:
            if -3.0 <= dma200 <= 8.0:
                edge_score += 1.0
                reasons.append(f"Healthy 200 DMA zone ({dma200:+.1f}%)")
            elif dma200 < -15.0:
                edge_score -= 1.0

        if not reasons:
            reasons.append("Elevated participation relative to recent 20-session baseline")

        # Determine conviction tier & source origin
        if edge_score >= 5.5:
            tier = "HIGH CONVICTION HUNT"
        elif edge_score >= 3.5:
            tier = "TACTICAL ASYMMETRIC"
        else:
            tier = "WATCHLIST DISCOVERY"

        if fp and go:
            origin = "IBI Footprint + GreyOak Unusual"
        elif go:
            origin = "GreyOak Unusual Volume"
        else:
            origin = "IBI Footprint"

        risk_notes: List[str] = []
        if deliv is None:
            risk_notes.append("Delivery % unverified for latest session")
        if dma200 is not None and dma200 < 0:
            risk_notes.append(f"Below 200 DMA ({dma200:+.1f}%) — overhead supply risk")
        if r1 is not None and r1 >= 10.0:
            risk_notes.append(f"Large 1D spike ({r1:+.1f}%) — wait for intraday pullback/VWAP hold, do not chase open")
        if fp.get("contradicting_evidence"):
            risk_notes.append(str(fp["contradicting_evidence"][0]))
        if not risk_notes:
            risk_notes.append(str(fp.get("invalidation_condition") or "Exit if unusual volume fails to hold day's support"))

        asymm_txt = (
            f"R:R {rr:.2f}:1 | SL {dec.get('Stop_Loss')} | Target {dec.get('Target')}"
            if rr is not None
            else (
                f"20D Support {fp.get('support_20d')} / Resistance {fp.get('resistance_20d')}"
                if fp.get("support_20d")
                else "Verify intraday VWAP & 20D range before sizing"
            )
        )

        cand = AlphaHuntCandidate(
            rank=0,
            symbol=sym,
            greyoak_url=greyoak_stock_url(sym),
            hunt_archetype=" + ".join(archetypes[:2]),
            conviction_tier=tier,
            cap_tier=cap_tier,
            sector=sector,
            price=price,
            ret_1d_pct=r1,
            ret_5d_pct=r5,
            rvol_1d=rvol,
            delivery_pct=deliv,
            rs_nifty_5d=rs_n5,
            dist_200dma_pct=dma200,
            rr_ratio=rr,
            why_hunt_today="; ".join(reasons[:3]),
            asymmetric_edge=asymm_txt,
            what_could_go_wrong="; ".join(risk_notes[:2]),
            source_origin=origin,
        )
        scored_candidates.append((edge_score, cand))

    scored_candidates.sort(key=lambda pair: (-pair[0], -(pair[1].rvol_1d or 0.0), pair[1].symbol))
    final: List[AlphaHuntCandidate] = []
    for idx, (_, cand) in enumerate(scored_candidates[:top_n], 1):
        cand.rank = idx
        final.append(cand)
    return final
