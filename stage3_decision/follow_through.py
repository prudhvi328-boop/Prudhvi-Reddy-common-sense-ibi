"""Stage 4 / Section 8 & 10E: Prior-Session Hypothesis Reassessment & Multi-Session Follow-Through Tracker."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from config.settings import DISCOVERY_HISTORY_PATH, HYPOTHESES_PATH
from stage1_discovery.accumulation_detector import AccumulationFootprint, SignalClassification
from stage1_discovery.macro_regime import MacroRegimeAssessment, RegimeLabel

IST = timezone(timedelta(hours=5, minutes=30))


DEFAULT_RESTORATION_CRITERIA = [
    "Market breadth stabilizes and sector breadth improves.",
    "Stock holds important 20D/swing support while its sector stabilizes or recovers.",
    "Relative strength improves over 1, 3, and 5 sessions vs NIFTY and sector.",
    "Delivery quantity and volume again improve relative to stock's own baseline.",
    "Credible company-specific catalyst is confirmed where original thesis depended on one.",
]


@dataclass
class PriorHypothesis:
    """Previously surfaced accumulation/absorption or momentum hypothesis."""

    symbol: str
    signal_date: str
    original_classification: str
    original_evidence: str
    sector_name: str = "NIFTY 50"
    entry_ref_price: Optional[float] = None


@dataclass
class ReassessedHypothesis:
    """Reassessment of a prior-session hypothesis without rewriting history."""

    symbol: str
    signal_date: str
    original_evidence: str
    today_regime: str
    sector_move_pct: Optional[float]
    stock_move_pct: Optional[float]
    rs_vs_nifty_pct: Optional[float]
    reassessment_note: str
    status: str  # "REGIME-INVALIDATED / REASSESS" | "WEAKENED" | "UNRESOLVED" | "RESTORED"
    timing_vs_fundamental_note: str
    restoration_criteria: List[str] = field(default_factory=lambda: list(DEFAULT_RESTORATION_CRITERIA))


@dataclass
class FollowThroughRecord:
    """1/3/5/10-session empirical follow-through observation (never fabricated)."""

    symbol: str
    first_signal_date: str
    original_classification: str
    sessions_elapsed: int
    ret_1d_pct: Optional[float]
    ret_3d_pct: Optional[float]
    ret_5d_pct: Optional[float]
    ret_10d_pct: Optional[float]
    mfe_pct: Optional[float]
    mae_pct: Optional[float]
    outcome_status: str  # "UNRESOLVED" | "PERSISTED" | "REVERSED" | "FALSE_POSITIVE"
    note: str
    ret_2d_pct: Optional[float] = None


def load_prior_hypotheses(path: Path = HYPOTHESES_PATH) -> List[PriorHypothesis]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [PriorHypothesis(**item) for item in raw if isinstance(item, dict) and item.get("symbol")]
    except Exception:
        return []


def save_prior_hypotheses(footprints: List[AccumulationFootprint], trade_date: str, path: Path = HYPOTHESES_PATH) -> int:
    """Persist today's early-accumulation / absorption / pre-catalyst hypotheses for next-session reassessment."""
    watch_classes = {
        SignalClassification.EARLY_ACCUMULATION,
        SignalClassification.POSSIBLE_ABSORPTION,
        SignalClassification.PRE_CATALYST_WATCH,
    }
    records = [
        {
            "symbol": fp.symbol,
            "signal_date": fp.earliest_signal_date or trade_date,
            "original_classification": fp.classification.value,
            "original_evidence": "; ".join(fp.supporting_evidence[:2]) or f"Vol {fp.vol_ratio_1d}x, Deliv {fp.delivery_pct}%",
            "sector_name": fp.sector_name,
            "entry_ref_price": fp.latest_price if fp.latest_price > 0 else None,
        }
        for fp in footprints
        if fp.classification in watch_classes
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return len(records)


def append_discovery_history(
    footprints: List[AccumulationFootprint],
    decisions: Optional[List[Any]] = None,
    trade_date: str = "",
    run_id: Optional[str] = None,
    path: Path = DISCOVERY_HISTORY_PATH,
) -> int:
    """Append immutable discovery snapshots (never overwriting history) to JSONL for T+1/2/3/5/10 & MFE/MAE rollups."""
    rid = run_id or datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    recorded_at = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    dec_map: Dict[str, Any] = {
        str(getattr(d, "symbol", "")).upper(): d
        for d in (decisions or [])
        if getattr(d, "symbol", "")
    }
    fp_map: Dict[str, AccumulationFootprint] = {fp.symbol.upper(): fp for fp in footprints}

    rows: List[dict] = []
    seen: set[str] = set()
    for sym, d in dec_map.items():
        seen.add(sym)
        fp = fp_map.get(sym)
        cat = getattr(d, "catalyst", None)
        px = fp.latest_price if (fp and fp.latest_price > 0) else (getattr(getattr(d, "plan", None), "entry_trigger", None))
        rows.append({
            "run_id": rid,
            "recorded_at": recorded_at,
            "data_as_of": trade_date or (fp.latest_date if fp else ""),
            "signal_date": (fp.earliest_signal_date if fp else "") or trade_date,
            "symbol": sym,
            "provenance_tier": getattr(cat, "provenance_tier", "R2_CHANNEL_LEAD") if cat else "R2_CHANNEL_LEAD",
            "cap_tier": getattr(cat, "cap_tier", "UNVERIFIED") if cat else (fp.cap_tier if fp else "UNVERIFIED"),
            "cap_verified": bool(getattr(cat, "cap_verified", False)) if cat else bool(getattr(fp, "cap_verified", False)),
            "sector": fp.sector_name if fp else "UNMAPPED / NSE CASH",
            "index_memberships": list(getattr(fp, "index_memberships", []) or []) if fp else [],
            "research_stage": getattr(d, "research_stage", "CATALYST_EMERGING"),
            "signal_classification": getattr(d, "signal_classification", ""),
            "decision": getattr(d, "decision", "WAIT"),
            "execution_stance": getattr(d, "execution_stance", "DEFER_WAIT"),
            "entry_ref_price": px,
            "vol_ratio_1d": fp.vol_ratio_1d if fp else None,
            "delivery_pct": fp.delivery_pct if fp else None,
            "is_procedural_notice": bool(getattr(cat, "is_procedural_notice", False)) if cat else False,
        })

    interesting = {
        SignalClassification.EARLY_ACCUMULATION,
        SignalClassification.POSSIBLE_ABSORPTION,
        SignalClassification.PRE_CATALYST_WATCH,
        SignalClassification.CONFIRMED_MOMENTUM,
    }
    for sym, fp in fp_map.items():
        if sym in seen or fp.classification not in interesting:
            continue
        rows.append({
            "run_id": rid,
            "recorded_at": recorded_at,
            "data_as_of": trade_date or fp.latest_date,
            "signal_date": fp.earliest_signal_date or trade_date or fp.latest_date,
            "symbol": sym,
            "provenance_tier": "R3_FOOTPRINT_ONLY",
            "cap_tier": fp.cap_tier,
            "cap_verified": fp.cap_verified,
            "sector": fp.sector_name,
            "index_memberships": list(fp.index_memberships or []),
            "research_stage": "EARLY_DISCOVERY" if fp.classification == SignalClassification.EARLY_ACCUMULATION else "DEVELOPING_ACCUMULATION",
            "signal_classification": fp.classification.value,
            "decision": "WATCH",
            "execution_stance": "INVESTIGATE_EARLY",
            "entry_ref_price": fp.latest_price if fp.latest_price > 0 else None,
            "vol_ratio_1d": fp.vol_ratio_1d,
            "delivery_pct": fp.delivery_pct,
            "is_procedural_notice": False,
        })

    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, default=str) + "\n")
    return len(rows)


def load_discovery_history(path: Path = DISCOVERY_HISTORY_PATH, latest_per_symbol: bool = False) -> List[dict]:
    """Load append-only JSONL discovery records."""
    if not path.exists():
        return []
    out: List[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict) and obj.get("symbol"):
                out.append(obj)
        except Exception:
            continue
    if not latest_per_symbol:
        return out
    seen_last: Dict[str, dict] = {}
    for item in out:
        seen_last[str(item["symbol"]).upper()] = item
    return list(seen_last.values())


def evaluate_discovery_rollups(
    history_records: List[dict],
    daily_map: Dict[str, pd.DataFrame],
) -> List[FollowThroughRecord]:
    """Evaluate T+1/2/3/5/10 and MFE/MAE rollups from append-only discovery_history.jsonl records."""
    earliest_by_sym: Dict[str, dict] = {}
    for rec in history_records:
        sym = str(rec.get("symbol", "")).upper()
        sig_dt = str(rec.get("signal_date") or rec.get("data_as_of") or "")
        if not sym or not sig_dt:
            continue
        prev = earliest_by_sym.get(sym)
        if prev is None or sig_dt < str(prev.get("signal_date") or ""):
            earliest_by_sym[sym] = rec

    priors = [
        PriorHypothesis(
            symbol=sym,
            signal_date=str(r.get("signal_date") or r.get("data_as_of") or ""),
            original_classification=str(r.get("signal_classification") or r.get("research_stage") or ""),
            original_evidence=f"{r.get('provenance_tier', '')} | {r.get('cap_tier', '')}",
            sector_name=str(r.get("sector") or "UNMAPPED / NSE CASH"),
            entry_ref_price=r.get("entry_ref_price"),
        )
        for sym, r in earliest_by_sym.items()
    ]
    return evaluate_follow_through(priors=priors, daily_map=daily_map)


def reassess_prior_hypotheses(
    priors: List[PriorHypothesis],
    macro_regime: MacroRegimeAssessment,
    daily_map: Dict[str, pd.DataFrame],
    footprints_by_symbol: Optional[Dict[str, AccumulationFootprint]] = None,
) -> List[ReassessedHypothesis]:
    """Reassess prior-session accumulation/absorption hypotheses against latest regime and verified stock/sector data."""
    if not priors:
        return []

    fp_map = footprints_by_symbol or {}
    sector_chg_map = {s.name: s.change_1d_pct for s in macro_regime.sector_performance}
    nifty_1d = next((b.change_1d_pct for b in macro_regime.benchmarks if b.name == "NIFTY 50"), None)

    reassessed: List[ReassessedHypothesis] = []
    for p in priors:
        sym = p.symbol.upper()
        fp = fp_map.get(sym)
        df = daily_map.get(sym, pd.DataFrame())
        sec_chg = sector_chg_map.get(p.sector_name)

        stk_chg: Optional[float] = None
        if fp is not None and fp.ret_1d_pct is not None:
            stk_chg = fp.ret_1d_pct
        elif not df.empty and len(df) >= 2:
            c_now = float(df["Close"].iloc[-1])
            c_prev = float(df["Close"].iloc[-2])
            if c_prev > 0:
                stk_chg = round(((c_now / c_prev) - 1.0) * 100.0, 2)

        rs_nifty = round(stk_chg - nifty_1d, 2) if (stk_chg is not None and nifty_1d is not None) else None

        if macro_regime.regime_label == RegimeLabel.SHOCK_DISLOCATION:
            if stk_chg is not None and rs_nifty is not None and rs_nifty >= 2.0 and stk_chg > 1.0:
                status = "RESTORED"
                note = f"Material outperformance ({stk_chg:+.2f}%, RS vs NIFTY {rs_nifty:+.2f}%) despite SHOCK/DISLOCATION."
            elif stk_chg is None:
                status = "REGIME-INVALIDATED / REASSESS"
                note = "Market regime deteriorated to SHOCK / DISLOCATION; today's individual relative strength and delivery not verified."
            else:
                status = "REGIME-INVALIDATED / REASSESS"
                note = f"Market regime deteriorated to SHOCK / DISLOCATION (stock 1D {stk_chg:+.2f}%, RS {rs_nifty if rs_nifty is not None else 'N/A'}%)."
        elif macro_regime.regime_label == RegimeLabel.BROAD_RISK_OFF:
            if stk_chg is not None and stk_chg > 0 and (rs_nifty is None or rs_nifty > 0.5):
                status = "UNRESOLVED"
                note = f"Held positive ({stk_chg:+.2f}%) in BROAD RISK-OFF; requires continued support hold."
            else:
                status = "WEAKENED"
                note = f"Downgraded in BROAD RISK-OFF (stock {stk_chg if stk_chg is not None else 'unverified'}%)."
        else:
            if stk_chg is not None and stk_chg > 0:
                status = "RESTORED"
                note = f"Constructive follow-through ({stk_chg:+.2f}%) under {macro_regime.regime_label.value}."
            elif stk_chg is None:
                status = "UNRESOLVED"
                note = "Current-session follow-through not yet verified."
            else:
                status = "WEAKENED"
                note = f"Follow-through weakened ({stk_chg:+.2f}%)."

        reassessed.append(
            ReassessedHypothesis(
                symbol=sym,
                signal_date=p.signal_date,
                original_evidence=p.original_evidence,
                today_regime=macro_regime.regime_label.value,
                sector_move_pct=sec_chg,
                stock_move_pct=stk_chg,
                rs_vs_nifty_pct=rs_nifty,
                reassessment_note=note,
                status=status,
                timing_vs_fundamental_note=(
                    "Timing invalidation only: market-wide systematic de-risking can plausibly overwhelm stock-specific demand "
                    "(interpretation, not proof that prior delivery was distribution or trapped institutions)."
                ),
            )
        )
    return reassessed


def evaluate_follow_through(
    priors: List[PriorHypothesis],
    daily_map: Dict[str, pd.DataFrame],
) -> List[FollowThroughRecord]:
    """Compute actual 1/3/5/10-session forward returns and MFE/MAE when verified price history exists."""
    records: List[FollowThroughRecord] = []
    for p in priors:
        sym = p.symbol.upper()
        df = daily_map.get(sym, pd.DataFrame())
        if df.empty or not p.signal_date:
            records.append(
                FollowThroughRecord(
                    symbol=sym,
                    first_signal_date=p.signal_date,
                    original_classification=p.original_classification,
                    sessions_elapsed=0,
                    ret_1d_pct=None,
                    ret_3d_pct=None,
                    ret_5d_pct=None,
                    ret_10d_pct=None,
                    mfe_pct=None,
                    mae_pct=None,
                    outcome_status="UNRESOLVED",
                    note="Comparable post-signal daily price series unavailable; no follow-through win/loss assigned.",
                )
            )
            continue

        dt_strs = [idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10] for idx in df.index]
        after_indices = [i for i, d in enumerate(dt_strs) if d >= p.signal_date]
        if not after_indices:
            records.append(
                FollowThroughRecord(
                    symbol=sym,
                    first_signal_date=p.signal_date,
                    original_classification=p.original_classification,
                    sessions_elapsed=0,
                    ret_1d_pct=None,
                    ret_3d_pct=None,
                    ret_5d_pct=None,
                    ret_10d_pct=None,
                    mfe_pct=None,
                    mae_pct=None,
                    outcome_status="UNRESOLVED",
                    note="Signal date post-dates available OHLCV series.",
                )
            )
            continue

        start_i = after_indices[0]
        base_c = float(df["Close"].iloc[start_i])
        sub = df.iloc[start_i:]
        elapsed = len(sub) - 1

        def _fwd(k: int) -> Optional[float]:
            if elapsed >= k and base_c > 0:
                return round(((float(sub["Close"].iloc[k]) / base_c) - 1.0) * 100.0, 2)
            return None

        r1, r2, r3, r5, r10 = _fwd(1), _fwd(2), _fwd(3), _fwd(5), _fwd(10)
        if elapsed >= 1 and base_c > 0:
            max_h = float(sub["High"].iloc[1:].max())
            min_l = float(sub["Low"].iloc[1:].min())
            mfe = round(((max_h / base_c) - 1.0) * 100.0, 2)
            mae = round(((min_l / base_c) - 1.0) * 100.0, 2)
            last_ret = round(((float(sub["Close"].iloc[-1]) / base_c) - 1.0) * 100.0, 2)
            outcome = "PERSISTED" if last_ret > 1.5 else ("REVERSED" if last_ret < -2.0 else "UNRESOLVED")
            note = f"Observed {elapsed} session(s) post-signal ({last_ret:+.2f}% cumulative)."
        else:
            mfe = None
            mae = None
            outcome = "UNRESOLVED"
            note = "Same-session signal; forward 1/3/5/10-session return not yet elapsed."

        records.append(
            FollowThroughRecord(
                symbol=sym,
                first_signal_date=p.signal_date,
                original_classification=p.original_classification,
                sessions_elapsed=elapsed,
                ret_1d_pct=r1,
                ret_3d_pct=r3,
                ret_5d_pct=r5,
                ret_10d_pct=r10,
                mfe_pct=mfe,
                mae_pct=mae,
                outcome_status=outcome,
                note=note,
                ret_2d_pct=r2,
            )
        )
    return records
