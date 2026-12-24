"""Daily Investigation & Macro-Regime-Gated Briefing CLI for Prudhvi Reddy – Common Sense Strategy."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import pandas as pd

from config.settings import BASE_DIR, settings
from reports.report_generator import DailyBriefing, ReportGenerator
from stage1_discovery import (
    AccumulationFootprint,
    CatalystAssessment,
    MacroRegimeAssessment,
    SignalClassification,
    assess_macro_regime,
    evaluate_catalyst_quality,
    fetch_exchange_filings,
    fetch_flows_and_macro_catalysts,
    resolve_cap_tier,
    scan_pre_news_anomalies,
    scan_universe_footprints,
)
from stage1_discovery.macro_regime import detect_market_session_state
from stage2_confirmation import evaluate_market_confirmation
from stage3_decision import (
    CandidateDecision,
    append_discovery_history,
    build_trade_plan,
    evaluate_and_rank_candidates,
    evaluate_discovery_rollups,
    evaluate_follow_through,
    evaluate_investigation_checklist,
    load_discovery_history,
    load_prior_hypotheses,
    reassess_prior_hypotheses,
    save_prior_hypotheses,
)
from utils.data_fetcher import DataFetcher

IST = timezone(timedelta(hours=5, minutes=30))
SECTOR_INDICES_PATH = BASE_DIR / "config" / "sector_indices.json"


def _detect_ist_session_type(latest_trade_date: str = "", now_ist: Optional[datetime] = None) -> str:
    _, norm_sess = detect_market_session_state(latest_nse_trade_date=latest_trade_date, now_ist=now_ist)
    return norm_sess


def _load_index_configs() -> tuple[Dict[str, str], Dict[str, str]]:
    if SECTOR_INDICES_PATH.exists():
        cfg = json.loads(SECTOR_INDICES_PATH.read_text(encoding="utf-8"))
        return cfg.get("indices", {"NIFTY 50": "^NSEI"}), cfg.get("global_indices", {})
    return {"NIFTY 50": "^NSEI"}, {}


def run_workflow(
    mode: str = "full",
    symbols: Optional[List[str]] = None,
    enable_live: bool = True,
    log_journal: bool = False,
    session_type: Optional[str] = None,
    universe_mode: str = "watchlist",
) -> Dict[str, object]:
    """
    Execute the Live Causal-Hierarchy Daily Briefing & Investigation workflow:
      Stage 0: Macro Regime -> Sector Transmission -> Regime Gate (MANDATORY FIRST GATE)
      Stage 1: Flows, Derivatives OI, Bulk/Block Deals, Filings, News & Multi-Horizon Accumulation Detector
      Stage 2: Market Confirmation (Price/Volume/RS + Non-Fabricated VWAP)
      Stage 3: 51-Question Checklist & Regime-Gated Decisions (BUY / WATCH / WAIT / AVOID | Opening Stance)
      Stage 4: Prior-Session Hypothesis Reassessment, Follow-Through & 10-Section Daily Briefing
    """
    fetcher = DataFetcher(settings)

    events = fetch_exchange_filings(watchlist=symbols, enable_live=enable_live)
    flows = fetch_flows_and_macro_catalysts(enable_live=enable_live)
    events.extend(flows.get("news_events", []))
    if symbols:
        sym_set = {s.upper() for s in symbols}
        events = [e for e in events if str(e.get("symbol", "")).upper() in sym_set]

    idx_cfg, glob_cfg = _load_index_configs()
    indices = fetcher.fetch_indices_map(idx_cfg) if enable_live else {"NIFTY 50": fetcher.fetch_daily("^NSEI")}
    global_indices = fetcher.fetch_indices_map(glob_cfg) if enable_live else {}

    nifty_df_ref = indices.get("NIFTY 50", pd.DataFrame())
    latest_idx_dt = ""
    if not nifty_df_ref.empty:
        _ldt = nifty_df_ref.index[-1]
        latest_idx_dt = _ldt.strftime("%Y-%m-%d") if hasattr(_ldt, "strftime") else str(_ldt)[:10]
    effective_session = session_type or _detect_ist_session_type(latest_trade_date=latest_idx_dt)

    if symbols:
        universe_name = f"User Symbol Filter ({len(symbols)} symbols)"
        watch = [s.upper() for s in symbols]
    else:
        universe_name, watch = fetcher.fetch_nse_universe_symbols(mode=universe_mode)

    # Ensure symbols from verified filings/news are also loaded for OHLCV + cap tier resolution
    event_syms = {str(e.get("symbol", "")).upper() for e in events if e.get("symbol")}
    all_target_syms = sorted(set(watch) | event_syms)

    daily_map: Dict[str, pd.DataFrame] = {}
    for s in all_target_syms:
        df = fetcher.fetch_daily(s, range_str="1y")
        if not df.empty:
            daily_map[s.upper()] = df

    fundamentals = fetcher.resolve_fundamentals(all_target_syms, allow_network=enable_live)
    latest_deliv_date, delivery = fetcher.fetch_nse_delivery_bhavcopy() if enable_live else ("", {})
    priors = load_prior_hypotheses()
    data_source_label = "Official NSE Bhavcopy MCP + Yahoo Finance (1Y OHLCV) + NSE Public Filings/Delivery"

    market_ctx: Dict[str, object] = {}
    if enable_live:
        try:
            from connectors.nse_mcp import check_nse_mcp_health

            mcp_health = check_nse_mcp_health(enable_live=True)
            flows["nse_mcp_health"] = mcp_health
            breadth = fetcher.fetch_market_breadth()
            if isinstance(breadth, dict) and breadth.get("total_stocks"):
                market_ctx["all_stock_advances"] = breadth.get("advances")
                market_ctx["all_stock_declines"] = breadth.get("declines")
        except Exception:
            pass

    # =========================================================================
    # STAGE 0: MANDATORY MACRO REGIME FIRST GATE
    # =========================================================================
    macro_regime: MacroRegimeAssessment = assess_macro_regime(
        indices=indices,
        flows=flows,
        global_indices=global_indices,
        market_context=market_ctx or None,
        session_type=effective_session,
        cfg=settings,
    )

    # Dedupe events by symbol (keep verified filing priority, then company-specific media, then thematic)
    best_by_sym: Dict[str, dict] = {}
    for ev in events:
        sym = str(ev.get("symbol", "")).upper()
        if not sym:
            continue
        prev = best_by_sym.get(sym)
        if prev is None:
            best_by_sym[sym] = ev
        elif ev.get("verified_exchange_filing") and not prev.get("verified_exchange_filing"):
            best_by_sym[sym] = ev
        elif (not ev.get("is_thematic_lead")) and prev.get("is_thematic_lead") and not prev.get("verified_exchange_filing"):
            best_by_sym[sym] = ev

    flat_delivery: Dict[str, float] = {}
    for k, v in delivery.items():
        if isinstance(v, dict) and v.get("delivery_pct") is not None:
            flat_delivery[k.upper()] = float(v["delivery_pct"])
        elif isinstance(v, (int, float)):
            flat_delivery[k.upper()] = float(v)

    cap_tier_by_sym: Dict[str, str] = {
        s: resolve_cap_tier(
            fundamentals.get(s, {}).get("market_cap_cr"),
            symbol=s,
            configured_tier=fundamentals.get(s, {}).get("configured_cap_tier"),
        )
        for s in all_target_syms
    }

    # Stage 1D: Pre-News Activity Investigation (tightened 3-session buildup)
    pre_news_alerts = scan_pre_news_anomalies(
        daily_map=daily_map,
        existing_symbols=set(best_by_sym.keys()),
        delivery_map=flat_delivery,
        cap_tier_by_symbol=cap_tier_by_sym,
    )
    for alert in pre_news_alerts:
        if not symbols or alert["symbol"] in {s.upper() for s in symbols}:
            best_by_sym[alert["symbol"]] = alert

    # Stage 1E: Multi-Horizon Institutional Footprint & Early Accumulation Detector
    coverage, footprints = scan_universe_footprints(
        daily_map=daily_map,
        indices=indices,
        events_by_symbol=best_by_sym,
        delivery_map=delivery,
        fundamentals=fundamentals,
        deal_summaries=flows.get("deal_analysis", []),
        universe_name=universe_name,
        total_targeted=len(all_target_syms),
        data_source=data_source_label,
        latest_delivery_date=latest_deliv_date,
        cfg=settings,
    )
    fp_by_sym: Dict[str, AccumulationFootprint] = {fp.symbol: fp for fp in footprints}

    # Re-evaluate Global Intelligence Opportunity Discovery Cases with live scanned IBI footprints (Engines 7 & 8)
    gi_payload = flows.get("global_intelligence")
    if isinstance(gi_payload, dict) and gi_payload.get("events") and gi_payload.get("transmission_chains"):
        try:
            from global_intelligence.case_builder import build_opportunity_discovery_cases
            from global_intelligence.storage import persist_processed_intelligence

            validated_cases = build_opportunity_discovery_cases(
                events=gi_payload["events"],
                impacts=gi_payload["transmission_chains"],
                footprints=footprints,
                data_as_of=macro_regime.latest_nse_trade_date,
            )
            gi_payload["discovery_cases"] = validated_cases
            persist_processed_intelligence(
                raw_articles=[],
                events=[],
                impacts=[],
                cases=validated_cases,
            )
        except Exception:
            pass

    # Promote notable participation footprints without filings into candidate review
    interesting_classes = {
        SignalClassification.EARLY_ACCUMULATION,
        SignalClassification.PRE_CATALYST_WATCH,
        SignalClassification.POSSIBLE_ABSORPTION,
        SignalClassification.CONFIRMED_MOMENTUM,
        SignalClassification.LATE_DISCOVERY,
        SignalClassification.DISTRIBUTION_WARNING,
    }
    for fp in footprints:
        if fp.symbol not in best_by_sym and fp.classification in interesting_classes and fp.symbol in daily_map:
            if symbols and fp.symbol not in {s.upper() for s in symbols}:
                continue
            best_by_sym[fp.symbol] = {
                "symbol": fp.symbol,
                "category": "negative_event" if fp.classification == SignalClassification.DISTRIBUTION_WARNING else "pre_news_activity",
                "headline": (
                    f"{fp.classification.value}: {fp.vol_ratio_1d or 'N/A'}x 20D volume, "
                    f"1D {fp.ret_1d_pct if fp.ret_1d_pct is not None else 'N/A'}%, "
                    f"5D {fp.ret_5d_pct if fp.ret_5d_pct is not None else 'N/A'}% (no confirmed filing)"
                ),
                "broadcast_time": f"{fp.latest_date}T15:30:00+05:30",
                "polled_time": datetime.now(IST).isoformat(),
                "verified_exchange_filing": False,
                "source_type": "Participation Detector",
                "source": "Multi-Horizon Footprint Detector",
                "source_url": "",
                "order_value_cr": None,
                "is_recurring": False,
                "sentiment": "negative" if fp.classification == SignalClassification.DISTRIBUTION_WARNING else "uncertain",
                "cap_tier": fp.cap_tier,
            }

    if not best_by_sym:
        return {
            "events": [],
            "decisions": [],
            "summary_df": pd.DataFrame(),
            "saved": {},
            "macro_regime": macro_regime,
            "coverage": coverage,
            "footprints": footprints,
            "reassessed": [],
        }

    if mode == "9am":
        return {
            "events": list(best_by_sym.values()),
            "decisions": [],
            "summary_df": pd.DataFrame(),
            "saved": {},
            "macro_regime": macro_regime,
            "coverage": coverage,
            "footprints": footprints,
            "reassessed": [],
        }

    # Stage 1C -> Stage 2 -> Stage 3 Evidence Checklist & Regime-Gated Judgement
    stage_items = []
    for sym, ev in best_by_sym.items():
        daily_df = daily_map[sym] if sym in daily_map else fetcher.fetch_daily(sym, range_str="1y")
        intra_df = fetcher.fetch_intraday(sym, interval="5m", range_str="5d") if (enable_live and effective_session == "intraday") else None

        if daily_df is None or daily_df.empty or len(daily_df) < 15:
            continue

        deliv_pct = flat_delivery.get(sym)
        cat: CatalystAssessment = evaluate_catalyst_quality(
            ev,
            daily_df=daily_df,
            fundamentals=fundamentals.get(sym),
            delivery_pct=deliv_pct,
            cfg=settings,
        )
        conf = evaluate_market_confirmation(
            symbol=sym,
            daily_df=daily_df,
            intraday_df=intra_df,
            catalyst=cat,
            indices=indices,
            flows=flows,
            delivery_pct=deliv_pct,
            cfg=settings,
            macro_regime=macro_regime,
            footprint=fp_by_sym.get(sym),
            session_type=effective_session,
        )
        plan = build_trade_plan(daily_df, cat, conf, cfg=settings)
        inv = evaluate_investigation_checklist(
            daily_df=daily_df,
            catalyst=cat,
            confirm=conf,
            plan=plan,
            fundamentals=fundamentals.get(sym),
            flows=flows,
            cfg=settings,
        )
        stage_items.append((cat, conf, plan, inv))

    decisions: List[CandidateDecision] = evaluate_and_rank_candidates(
        stage_items,
        cfg=settings,
        macro_regime=macro_regime,
        footprints_by_symbol=fp_by_sym,
    )

    reassessed = reassess_prior_hypotheses(
        priors=priors,
        macro_regime=macro_regime,
        daily_map=daily_map,
        footprints_by_symbol=fp_by_sym,
    )
    follow_through = evaluate_follow_through(priors=priors, daily_map=daily_map)
    if not follow_through:
        hist_recs = load_discovery_history(latest_per_symbol=False)
        if hist_recs:
            follow_through = evaluate_discovery_rollups(hist_recs, daily_map=daily_map)

    briefing = DailyBriefing(
        briefing_date=macro_regime.latest_nse_trade_date,
        macro_regime=macro_regime,
        flows=flows,
        coverage=coverage,
        footprints=footprints,
        decisions=decisions,
        reassessed_hypotheses=reassessed,
        follow_through=follow_through,
        delivery_raw=delivery,
    )

    reporter = ReportGenerator()
    summary_df = reporter.build_summary_dataframe(decisions)
    saved = reporter.save_reports(decisions, prefix="daily_briefing", briefing=briefing)

    # Always append immutable discovery snapshots (T+1/2/3/5/10 & MFE/MAE tracking)
    if decisions or footprints:
        append_discovery_history(
            footprints=footprints,
            decisions=decisions,
            trade_date=macro_regime.latest_nse_trade_date,
        )

    if log_journal and decisions:
        reporter.append_trade_journal(decisions)
        save_prior_hypotheses(footprints, trade_date=macro_regime.latest_nse_trade_date)

    return {
        "events": list(best_by_sym.values()),
        "decisions": decisions,
        "summary_df": summary_df,
        "saved": saved,
        "macro_regime": macro_regime,
        "coverage": coverage,
        "footprints": footprints,
        "reassessed": reassessed,
        "briefing": briefing,
        "data_as_of": macro_regime.data_as_of or macro_regime.latest_nse_trade_date,
        "generated_at": macro_regime.generated_at or macro_regime.report_timestamp,
        "market_session_state": macro_regime.market_session_state,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Prudhvi Reddy – Common Sense Strategy (Daily Briefing & Investigation System)")
    parser.add_argument("--session", choices=["pre_open", "intraday", "post_close", "weekend", "closed"], default=None, help="Report session context (auto-detected by IST trading calendar if omitted).")
    parser.add_argument("--universe", choices=["watchlist", "broad"], default="watchlist", help="Symbol universe mode for scan.")
    parser.add_argument("--mode", choices=["9am", "920am", "full"], default="full", help="Workflow stage to run.")
    parser.add_argument("--symbols", nargs="+", default=None, help="Optional NSE symbols filter.")
    parser.add_argument("--no-live", action="store_true", help="Disable live network filing/RSS/API calls (cache only).")
    parser.add_argument("--log-journal", action="store_true", help="Append run to data/trade_journal.csv and save prior hypotheses.")
    args = parser.parse_args()

    out = run_workflow(
        mode=args.mode,
        symbols=args.symbols,
        enable_live=not args.no_live,
        log_journal=args.log_journal,
        session_type=args.session,
        universe_mode=args.universe,
    )

    mr: MacroRegimeAssessment = out["macro_regime"]  # type: ignore[assignment]
    print(f"=== REGIME GATE: {mr.regime_label.value} | LONG GATE: {mr.regime_gate_status.value} ({mr.latest_nse_trade_date}) ===")

    if args.mode == "9am":
        print("=== 9:00 AM INTELLIGENCE & PRE-NEWS DISCOVERY ===")
        for ev in out["events"]:
            tag = ev.get("source_type", ev.get("source", "Lead"))
            print(f"- {ev['symbol']} [{tag}]: {ev['headline']} (time: {ev['broadcast_time']})")
        return

    decisions: List[CandidateDecision] = out["decisions"]  # type: ignore[assignment]
    summary_df: pd.DataFrame = out["summary_df"]  # type: ignore[assignment]
    if summary_df.empty:
        print("NO QUALIFYING LEADS: Nothing to investigate today.")
        return

    print("=== PRUDHVI REDDY – COMMON SENSE STRATEGY (REGIME-GATED BRIEFING SUMMARY) ===")
    cols = ["Rank", "Stock", "Cap_Tier", "Catalyst_Quality", "Regime_Alignment", "Signal_Classification", "Opening_Stance", "Decision"]
    print(summary_df[cols].to_string(index=False))

    if out["saved"]:
        print("\nSaved outputs:")
        for k, p in out["saved"].items():
            print(f"  [{k}] {p}")


if __name__ == "__main__":
    main()
