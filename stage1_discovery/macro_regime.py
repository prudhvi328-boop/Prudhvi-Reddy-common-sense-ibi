"""Stage 0 / Mandatory First Gate: Causal Hierarchy — Macro Regime -> Sector Transmission -> Stock."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Dict, List, Optional

import pandas as pd

from config.settings import Settings, settings

IST = timezone(timedelta(hours=5, minutes=30))


class RegimeLabel(str, Enum):
    BROAD_RISK_ON = "BROAD RISK-ON"
    SELECTIVE_MIXED = "SELECTIVE / MIXED"
    BROAD_RISK_OFF = "BROAD RISK-OFF"
    SHOCK_DISLOCATION = "SHOCK / DISLOCATION"


class RegimeGateStatus(str, Enum):
    OPEN = "OPEN"
    SELECTIVE = "SELECTIVE"
    SUSPENDED = "SUSPENDED FOR IMMEDIATE LONG SETUPS"


@dataclass
class BenchmarkSnapshot:
    """Verified benchmark, sector, global, or volatility reading."""

    name: str
    close: Optional[float]
    change_1d_pct: Optional[float]
    ret_5d_pct: Optional[float] = None
    ret_10d_pct: Optional[float] = None
    source: str = "Yahoo Finance / NSE"
    timestamp: str = ""
    interpretation: str = ""
    discrepancy_note: str = ""


@dataclass
class MacroTransmissionItem:
    """Macro -> Sector -> Stock causal transmission row."""

    macro_development: str
    sector_transmission: str
    stocks_or_groups: str
    policy_or_exposure_qualification: str = ""
    source: str = ""


@dataclass
class MacroRegimeAssessment:
    """Mandatory first gate output before ranking or promoting individual stocks."""

    regime_label: RegimeLabel
    regime_gate_status: RegimeGateStatus
    session_type: str  # "pre_open" | "intraday" | "post_close"
    latest_nse_trade_date: str
    report_timestamp: str
    confidence: str  # "High" | "Moderate" | "Low"
    benchmarks: List[BenchmarkSnapshot] = field(default_factory=list)
    global_indicators: List[BenchmarkSnapshot] = field(default_factory=list)
    sector_performance: List[BenchmarkSnapshot] = field(default_factory=list)
    all_stock_advances: Optional[int] = None
    all_stock_declines: Optional[int] = None
    sector_advances: int = 0
    sector_declines: int = 0
    sector_decline_pct: Optional[float] = None
    india_vix_display: str = "Unavailable"
    vix_discrepancy: str = ""
    supporting_facts: List[str] = field(default_factory=list)
    contradictory_evidence: List[str] = field(default_factory=list)
    macro_shocks: List[str] = field(default_factory=list)
    transmissions: List[MacroTransmissionItem] = field(default_factory=list)
    institutional_posture_summary: str = ""
    gate_reason: str = ""
    gate_lift_conditions: List[str] = field(default_factory=list)
    nifty_vs_200dma_pct: Optional[float] = None
    exception_rule: str = (
        "A stock may be an exception only if there is verified stock-specific positive information "
        "and it materially outperforms both its sector and the broad market with credible participation."
    )
    data_limitations: List[str] = field(default_factory=list)
    market_session_state: str = ""
    data_as_of: str = ""
    generated_at: str = ""


def detect_market_session_state(
    latest_nse_trade_date: str = "",
    now_ist: Optional[datetime] = None,
) -> tuple[str, str]:
    """Derive explicit trading session state from IST calendar + latest completed exchange date.

    Returns `(market_session_state, normalized_session_type)`:
      - Weekends (Sat/Sun) -> `("WEEKEND", "weekend")`
      - Weekday before 09:15 IST -> `("PRE_OPEN", "pre_open")`
      - Weekday >= 15:30 IST -> `("POST_CLOSE", "post_close")`
      - Weekday 09:15-15:30 IST when latest_nse_trade_date indicates holiday/closed -> `("CLOSED", "closed")`, else `("INTRADAY", "intraday")`
    """
    dt = now_ist or datetime.now(IST)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    else:
        dt = dt.astimezone(IST)

    if dt.weekday() >= 5:
        return "WEEKEND", "weekend"

    hhmm = dt.hour * 100 + dt.minute
    if hhmm < 915:
        return "PRE_OPEN", "pre_open"
    if hhmm > 1530:
        return "POST_CLOSE", "post_close"

    # During 09:15-15:30 on Mon-Fri: check if latest exchange date matches today (weekday holiday guard)
    today_iso = dt.strftime("%Y-%m-%d")
    if latest_nse_trade_date and len(latest_nse_trade_date) >= 10:
        td = latest_nse_trade_date[:10]
        # Before EOD update finishes, latest_nse_trade_date may be prior trading day while live intraday is open;
        # only mark CLOSED if an explicit holiday flag isn't overridden or if it's > 3 calendar days old (e.g., long holiday shutdown).
        try:
            gap_days = (dt.date() - datetime.strptime(td, "%Y-%m-%d").date()).days
            if gap_days >= 4:
                return "CLOSED", "closed"
        except ValueError:
            pass
    _ = today_iso
    return "INTRADAY", "intraday"


def _pct_change(series: pd.Series, bars: int) -> Optional[float]:
    if series is None or len(series) <= bars:
        return None
    now = float(series.iloc[-1])
    prev = float(series.iloc[-(bars + 1)])
    return round(((now / prev) - 1.0) * 100.0, 2) if prev > 0 else None


def _snapshot_from_df(name: str, df: pd.DataFrame, source: str = "Market Data") -> BenchmarkSnapshot:
    if df is None or df.empty:
        return BenchmarkSnapshot(name=name, close=None, change_1d_pct=None, source=source)
    closes = pd.to_numeric(df["Close"], errors="coerce").dropna()
    if closes.empty:
        return BenchmarkSnapshot(name=name, close=None, change_1d_pct=None, source=source)
    last_dt = df.index[-1]
    ts = last_dt.strftime("%Y-%m-%d") if hasattr(last_dt, "strftime") else str(last_dt)[:10]
    return BenchmarkSnapshot(
        name=name,
        close=round(float(closes.iloc[-1]), 2),
        change_1d_pct=_pct_change(closes, 1),
        ret_5d_pct=_pct_change(closes, 5),
        ret_10d_pct=_pct_change(closes, 10),
        source=source,
        timestamp=ts,
    )


def _interpret_institutional_posture(flows: dict) -> str:
    fii_net = flows.get("fii_net_cr")
    dii_net = flows.get("dii_net_cr")
    flow_date = flows.get("cash_trade_date") or "latest available date"
    deriv = flows.get("derivatives_oi") or {}

    parts: List[str] = []
    if fii_net is not None and dii_net is not None and (fii_net != 0 or dii_net != 0):
        comb = float(fii_net) + float(dii_net)
        parts.append(
            f"Cash ({flow_date}, {flows.get('cash_data_status', 'provisional')}): "
            f"FII/FPI {float(fii_net):+,.2f} Cr vs DII {float(dii_net):+,.2f} Cr (combined {comb:+,.2f} Cr)."
        )
    else:
        parts.append("Cash FII/DII flow figures unavailable or zero in current snapshot.")

    fii_idx_fut = deriv.get("index_futures", {}).get("FII", {}).get("net")
    fii_stk_fut = deriv.get("stock_futures", {}).get("FII", {}).get("net")
    if fii_idx_fut is not None and fii_stk_fut is not None:
        if float(fii_stk_fut) > 0 and float(fii_idx_fut) < 0:
            parts.append(
                f"FII derivatives ({deriv.get('trade_date', flow_date)}): net-short index futures ({fii_idx_fut:,}) "
                f"alongside net-long stock futures ({fii_stk_fut:,}). This is compatible with selective single-stock "
                "exposure paired with defensive index hedging (plausible interpretation, not proof of intent; "
                "options/multi-leg positions cannot establish directional conviction from OI alone)."
            )
        else:
            parts.append(
                f"FII derivatives ({deriv.get('trade_date', flow_date)}): index futures net {fii_idx_fut:,}, "
                f"stock futures net {fii_stk_fut:,}. Multi-leg hedging limitations apply."
            )
    return " ".join(parts)


def assess_macro_regime(
    indices: Dict[str, pd.DataFrame],
    flows: Optional[dict] = None,
    global_indices: Optional[Dict[str, pd.DataFrame]] = None,
    market_context: Optional[dict] = None,
    session_type: Optional[str] = None,
    cfg: Settings = settings,
) -> MacroRegimeAssessment:
    """
    Evaluate global risk appetite, India benchmark/sector breadth, institutional posture,
    and macro/fiscal shocks BEFORE ranking or promoting any individual stock.
    """
    fl = flows or {}
    ctx = dict(market_context or {})
    now_dt = datetime.now(IST)
    now_ist = now_dt.strftime("%Y-%m-%d %H:%M IST")

    nifty_df = indices.get("NIFTY 50", pd.DataFrame())
    latest_date = ctx.get("latest_nse_trade_date") or ""
    if not latest_date and not nifty_df.empty:
        dt = nifty_df.index[-1]
        latest_date = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]
    if not latest_date:
        # Roll back off weekend if no index dataframe was supplied
        d_probe = now_dt.date()
        while d_probe.weekday() >= 5:
            d_probe -= timedelta(days=1)
        latest_date = d_probe.strftime("%Y-%m-%d")

    auto_state, auto_sess = detect_market_session_state(latest_nse_trade_date=latest_date, now_ist=now_dt)
    if ctx.get("market_session_state"):
        session_state = str(ctx["market_session_state"]).upper()
    elif session_type:
        session_state = str(session_type).upper()
    else:
        session_state = auto_state
    effective_session_type = session_type or auto_sess

    nifty_vs_200dma: Optional[float] = None
    if not nifty_df.empty and len(nifty_df) >= 180:
        n_closes = pd.to_numeric(nifty_df["Close"], errors="coerce").dropna()
        if len(n_closes) >= 180:
            sma200 = float(n_closes.tail(200).mean())
            if sma200 > 0:
                nifty_vs_200dma = round(((float(n_closes.iloc[-1]) / sma200) - 1.0) * 100.0, 2)

    benchmark_names = ["NIFTY 50", "SENSEX", "NIFTY BANK", "NIFTY MIDCAP 100", "NIFTY SMALLCAP 100"]
    benchmarks: List[BenchmarkSnapshot] = []
    for bname in benchmark_names:
        if bname in indices and not indices[bname].empty:
            benchmarks.append(_snapshot_from_df(bname, indices[bname], source=ctx.get("benchmark_source", "NSE / Yahoo")))
        elif bname in ctx.get("benchmark_overrides", {}):
            ov = ctx["benchmark_overrides"][bname]
            benchmarks.append(
                BenchmarkSnapshot(
                    name=bname,
                    close=ov.get("close"),
                    change_1d_pct=ov.get("change_1d_pct"),
                    ret_5d_pct=ov.get("ret_5d_pct"),
                    ret_10d_pct=ov.get("ret_10d_pct"),
                    source=ov.get("source", "Verified Market Wrap"),
                    timestamp=latest_date,
                    interpretation=ov.get("interpretation", ""),
                )
            )

    sector_snapshots: List[BenchmarkSnapshot] = []
    non_sector = set(benchmark_names) | {"INDIA VIX"}
    for name, df in indices.items():
        if name not in non_sector and not df.empty:
            sector_snapshots.append(_snapshot_from_df(name, df, source=ctx.get("sector_source", "NSE Sector Indices")))

    global_snaps: List[BenchmarkSnapshot] = []
    for gname, gdf in (global_indices or {}).items():
        if gdf is not None and not gdf.empty:
            global_snaps.append(_snapshot_from_df(gname, gdf, source="Global Market Feed"))

    sec_adv = ctx.get("sector_advances")
    sec_dec = ctx.get("sector_declines")
    if sec_adv is None or sec_dec is None:
        sec_adv = sum(1 for s in sector_snapshots if (s.change_1d_pct or 0.0) > 0)
        sec_dec = sum(1 for s in sector_snapshots if (s.change_1d_pct or 0.0) < 0)
    sec_total = sec_adv + sec_dec
    sec_decline_pct = round((sec_dec / sec_total) * 100.0, 1) if sec_total > 0 else None

    all_adv = ctx.get("all_stock_advances")
    all_dec = ctx.get("all_stock_declines")

    vix_snap = _snapshot_from_df("INDIA VIX", indices.get("INDIA VIX", pd.DataFrame()), source="NSE")
    vix_display = ctx.get("india_vix_display") or (f"{vix_snap.close:.2f}" if vix_snap.close is not None else "Unavailable")
    vix_disc = ctx.get("vix_discrepancy", "")

    nifty_1d = None
    nifty_5d = None
    nifty_10d = None
    for b in benchmarks:
        if b.name == "NIFTY 50":
            nifty_1d = b.change_1d_pct
            nifty_5d = b.ret_5d_pct
            nifty_10d = b.ret_10d_pct
            break

    shocks: List[str] = list(ctx.get("macro_shocks", []))
    transmissions: List[MacroTransmissionItem] = list(ctx.get("transmissions", []))
    if not transmissions:
        gi_chains = (fl.get("global_intelligence") or {}).get("transmission_chains", [])
        seen_rel_ev: set[tuple[str, str]] = set()
        for ch in gi_chains[:12]:
            rel_key = (str(ch.get("relationship_id", "")), str(ch.get("event_title", ""))[:60])
            if rel_key in seen_rel_ev:
                continue
            seen_rel_ev.add(rel_key)
            w1 = [x["symbol"] for x in ch.get("first_order_positive", [])[:4]]
            w2 = [x["symbol"] for x in ch.get("second_order_positive", [])[:3]]
            neg = [x["symbol"] for x in ch.get("negative_affected", [])[:3]]
            groups_parts = []
            if w1:
                groups_parts.append("1st+ " + ", ".join(w1))
            if w2:
                groups_parts.append("2nd+ " + ", ".join(w2))
            if neg:
                groups_parts.append("Risk- " + ", ".join(neg))
            transmissions.append(
                MacroTransmissionItem(
                    macro_development=f"{ch.get('relationship_title', '')}: {str(ch.get('event_title', ''))[:95]}",
                    sector_transmission=str(ch.get("transmission_chain", "")),
                    stocks_or_groups=" | ".join(groups_parts) or "Unmapped",
                    policy_or_exposure_qualification=f"Horizon: {ch.get('horizon', 'Medium-Term')} (Verify exposure & pass-through)",
                    source=f"{ch.get('primary_source', '')} [{ch.get('reliability_tier', 'S3')}]",
                )
            )
    supporting_facts: List[str] = list(ctx.get("supporting_facts", []))
    contradictory: List[str] = list(ctx.get("contradictory_evidence", []))
    data_limitations: List[str] = list(ctx.get("data_limitations", []))

    broad_sector_weakness = sec_decline_pct is not None and sec_decline_pct >= cfg.REGIME_BROAD_WEAK_SECTOR_PCT
    broad_breadth_weakness = (
        all_adv is not None and all_dec is not None and (all_adv + all_dec) > 0 and (all_adv / (all_adv + all_dec)) < 0.42
    )
    has_material_shock = bool(shocks)
    nifty_weak = (nifty_1d is not None and nifty_1d <= -0.75) or (
        nifty_5d is not None and nifty_5d <= cfg.REGIME_RISK_OFF_NIFTY_5D_PCT
    )
    nifty_strong = (
        (nifty_5d is None or nifty_5d >= cfg.REGIME_RISK_ON_NIFTY_5D_PCT)
        and (nifty_1d is None or nifty_1d >= -0.25)
    )

    if ctx.get("force_regime"):
        regime_label = RegimeLabel(ctx["force_regime"])
    elif (broad_sector_weakness or broad_breadth_weakness) and (has_material_shock or (nifty_1d is not None and nifty_1d <= -0.8)):
        regime_label = RegimeLabel.SHOCK_DISLOCATION
    elif broad_sector_weakness or (nifty_weak and (sec_decline_pct or 0.0) >= 55.0):
        regime_label = RegimeLabel.BROAD_RISK_OFF
    elif nifty_strong and not broad_sector_weakness and not has_material_shock and (sec_decline_pct is None or sec_decline_pct <= 40.0):
        regime_label = RegimeLabel.BROAD_RISK_ON
    else:
        regime_label = RegimeLabel.SELECTIVE_MIXED

    gate_lift_conditions: List[str] = []
    if regime_label == RegimeLabel.SHOCK_DISLOCATION:
        gate = RegimeGateStatus.SUSPENDED
        gate_reason = (
            "Broad market/sector weakness coincides with dislocation pressure. "
            "Research scan remains OPEN, but immediate long-setup promotion is SUSPENDED; "
            "prior-session accumulation hypotheses are marked REGIME-INVALIDATED / REASSESS pending stabilisation."
        )
        dma_note = f" (currently {nifty_vs_200dma:+.2f}% vs 200 DMA)" if nifty_vs_200dma is not None else ""
        gate_lift_conditions = [
            f"Nifty 50 closes above its 200 DMA for 2 consecutive sessions{dma_note}.",
            "Market breadth (stocks advancing / above 200 DMA) exceeds 50% AND sector-index breadth recovers > 50% advancing.",
            "FII cash-market net flows turn positive for 3 consecutive sessions without aggressive index-futures short escalation.",
        ]
    elif regime_label == RegimeLabel.BROAD_RISK_OFF:
        gate = RegimeGateStatus.SELECTIVE
        gate_reason = (
            "Broad risk-off conditions: downgrade prior-session absorption/early-accumulation hypotheses "
            "unless the stock and its sector demonstrate genuine relative strength and hold support."
        )
        gate_lift_conditions = [
            "Nifty 50 holds above 200 DMA for 2 consecutive sessions with positive 5D momentum.",
            "Sector-index breadth recovers > 50% advancing and FII cash flows stabilize.",
        ]
    elif regime_label == RegimeLabel.SELECTIVE_MIXED:
        gate = RegimeGateStatus.SELECTIVE
        gate_reason = (
            "Selective/mixed regime: elevate only stocks whose sector and stock relative strength "
            "withstand the market, with stronger independent evidence and explicit counter-regime risk."
        )
        gate_lift_conditions = [
            "Broaden to > 60% advancing sectors and positive 5D/10D Nifty trend to restore BROAD RISK-ON.",
        ]
    else:
        gate = RegimeGateStatus.OPEN
        gate_reason = (
            "Broad risk-on regime: normal early-accumulation and catalyst-driven research can proceed, "
            "subject to stock-level evidence and opening VWAP/volume confirmation."
        )

    if not supporting_facts:
        if nifty_1d is not None or nifty_5d is not None:
            dma_str = f", vs 200 DMA {nifty_vs_200dma:+.2f}%" if nifty_vs_200dma is not None else ""
            supporting_facts.append(f"NIFTY 50: 1D {nifty_1d if nifty_1d is not None else 'N/A'}%, 5D {nifty_5d if nifty_5d is not None else 'N/A'}%{dma_str}.")
        if sec_total > 0:
            supporting_facts.append(f"Sector breadth: {sec_adv} advancing / {sec_dec} declining ({sec_decline_pct:.1f}% declining).")
        if all_adv is not None and all_dec is not None:
            adv_pct = round(all_adv / max(all_adv + all_dec, 1) * 100.0, 1)
            supporting_facts.append(f"All-stock breadth: {all_adv:,} advances / {all_dec:,} declines ({adv_pct:.1f}% advancing).")
        if shocks:
            supporting_facts.append(f"Active macro/policy shocks: {'; '.join(shocks)}.")

    if not contradictory and regime_label in (RegimeLabel.SHOCK_DISLOCATION, RegimeLabel.BROAD_RISK_OFF):
        resilient = [s.name for s in sector_snapshots if (s.change_1d_pct or -99) > 0]
        if resilient:
            contradictory.append(
                f"Selective pockets remained positive ({', '.join(resilient)}) — selective stock/sector resilience, not broad recovery."
            )

    if not benchmarks:
        data_limitations.append("Headline India index series unavailable; regime confidence reduced.")
    if sec_total == 0:
        data_limitations.append("Sector-index breadth unavailable in current feed.")
    if vix_disc:
        data_limitations.append(f"India VIX source discrepancy retained: {vix_disc}")

    confidence = "High" if (benchmarks and sec_total >= 4) else ("Moderate" if benchmarks else "Low")

    return MacroRegimeAssessment(
        regime_label=regime_label,
        regime_gate_status=gate,
        session_type=effective_session_type,
        latest_nse_trade_date=latest_date,
        report_timestamp=now_ist,
        confidence=confidence,
        benchmarks=benchmarks,
        global_indicators=global_snaps,
        sector_performance=sector_snapshots,
        all_stock_advances=all_adv,
        all_stock_declines=all_dec,
        sector_advances=sec_adv,
        sector_declines=sec_dec,
        sector_decline_pct=sec_decline_pct,
        india_vix_display=vix_display,
        vix_discrepancy=vix_disc,
        supporting_facts=supporting_facts,
        contradictory_evidence=contradictory,
        macro_shocks=shocks,
        transmissions=transmissions,
        institutional_posture_summary=_interpret_institutional_posture(fl),
        gate_reason=gate_reason,
        gate_lift_conditions=gate_lift_conditions,
        nifty_vs_200dma_pct=nifty_vs_200dma,
        data_limitations=data_limitations,
        market_session_state=session_state,
        data_as_of=latest_date,
        generated_at=now_ist,
    )
